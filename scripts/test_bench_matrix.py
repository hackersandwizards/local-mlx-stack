"""Exercise both benchmark CLIs against a loopback OpenAI mock."""

import json
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def sse(handler, *, usage=True):
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.end_headers()
    for event in (
        {"choices": [{"delta": {"role": "assistant"}}]},
        {"choices": [{"delta": {"reasoning_content": "reason"}}]},
        {"choices": [{"delta": {"content": "answer"}}]},
        *(
            [{"choices": [], "usage": {"prompt_tokens": 30, "completion_tokens": 5}}]
            if usage
            else []
        ),
    ):
        handler.wfile.write(f"data: {json.dumps(event)}\r\n\r\n".encode())
    handler.wfile.write(b"data: [DONE]\r\n\r\n")


@contextmanager
def endpoint(respond):
    requests = []
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            with lock:
                index = len(requests)
                requests.append((self.path, self.headers, body))
            respond(self, index, body)

    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server,
        ThreadPoolExecutor(1) as pool,
    ):
        pool.submit(server.serve_forever, 0.02)
        try:
            yield server.server_port, requests
        finally:
            server.shutdown()


class BenchmarkTest(unittest.TestCase):
    def cli(self, script, port, *flags, ok=True):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / script),
                "mock label",
                str(port),
                "mock model",
                *flags,
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result

    def matrix(self, port, *flags, ok=True):
        return self.cli("bench_matrix.py", port, "--cooldown", "0", *flags, ok=ok)

    def test_cli_rejects_unknown_cases_and_warm_only_without_session(self):
        result = self.matrix(1, "--cases", "short,invented", ok=False)
        self.assertIn("invented", result.stderr)
        result = self.matrix(1, "--warm-only", ok=False)
        self.assertIn("--session-id", result.stderr)

    def test_short_thinking_usage_and_jsonl(self):
        with (
            endpoint(lambda h, i, _: sse(h, usage=i != 5)) as (port, requests),
            tempfile.TemporaryDirectory() as tmp,
        ):
            out = Path(tmp) / "results.jsonl"
            out.write_text('{"previous": true}\n')
            result = self.matrix(
                port,
                "--cases",
                "short,thinking",
                "--runs",
                "1",
                "--api-key",
                "test-key",
                "--out",
                str(out),
            )
            rows = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual(out.read_text(), '{"previous": true}\n' + result.stdout)
        self.assertEqual(len(requests), 6)
        self.assertEqual(
            [r["case"] for r in rows],
            ["code-greedy", "code-sampled", "prose-greedy", "long-8k", "thinking"],
        )
        self.assertIn("| thinking |", result.stderr)
        self.assertEqual(rows[0]["out_tokens"], 5)
        self.assertEqual(rows[0]["prompt_tokens"], 30)
        self.assertEqual(rows[-1]["out_tokens"], 2)
        self.assertEqual(rows[-1]["reasoning_chunks"], 1)
        self.assertIsNone(rows[-1]["prefill_tok_s"])
        self.assertGreater(rows[0]["prefill_tok_s"], 0)
        self.assertGreater(rows[0]["decode_tok_s"], 0)
        self.assertIn("foreign_cpu_pct", rows[0])
        path, headers, body = requests[-1]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer test-key")
        self.assertEqual(body["model"], "mock model")
        self.assertTrue(body["stream"])
        self.assertEqual(body["stream_options"], {"include_usage": True})
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": True})
        self.assertEqual(body["max_tokens"], 1024)
        self.assertEqual(requests[2][2]["top_k"], 20)

    def test_cold_salts_and_warm_prefix_survive_restart(self):
        def prompt(request):
            return request[2]["messages"][0]["content"]

        with endpoint(lambda h, *_: sse(h)) as (port, requests):
            first = self.matrix(
                port,
                "--cases",
                "long,warm",
                "--runs",
                "2",
                "--long-contexts",
                "1000,2000",
                "--session-id",
                "session",
            )
        with endpoint(lambda h, *_: sse(h)) as (port, after_restart):
            second = self.matrix(
                port,
                "--cases",
                "warm",
                "--warm-only",
                "--runs",
                "1",
                "--long-contexts",
                "1000,2000",
                "--session-id",
                "session",
            )
        self.assertEqual(
            [json.loads(s)["case"] for s in first.stdout.splitlines()],
            [
                "cold-1k",
                "cold-1k",
                "cold-2k",
                "cold-2k",
                "warm-prime",
                "warm-hit",
                "warm-hit",
            ],
        )
        cold = [prompt(req).split("\n", 1) for req in requests[:4]]
        self.assertEqual(len({salt for salt, _ in cold}), 4)
        self.assertEqual(cold[0][1], cold[1][1])
        self.assertEqual(cold[2][1], cold[3][1])
        warm = [prompt(req).rsplit("\n\n", 1) for req in requests[4:] + after_restart]
        self.assertEqual(len({prefix for prefix, _ in warm}), 1)
        self.assertEqual(len({suffix for _, suffix in warm}), 4)
        self.assertEqual(len(after_restart), 1)
        self.assertEqual(json.loads(second.stdout)["case"], "warm-hit")
        self.assertEqual(after_restart[0][1]["x-mtplx-session-id"], "session")

    def test_parallel_reaches_each_concurrency_and_aggregates(self):
        barriers = [threading.Barrier(n) for n in (1, 2, 4)]

        def respond(handler, index, _):
            barriers[0 if index == 0 else 1 if index < 3 else 2].wait(timeout=5)
            sse(handler)

        with endpoint(respond) as (port, requests):
            result = self.matrix(port, "--cases", "parallel", "--runs", "1")
        self.assertEqual(len(requests), 7)
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([row["concurrency"] for row in rows], [1, 2, 4])
        for row in rows:
            n = row["concurrency"]
            self.assertEqual(len(row["per_stream_decode_tok_s"]), n)
            self.assertAlmostEqual(row["aggregate_tok_s"] * row["wall_s"], n * 5)
            self.assertGreater(row["max_ttft_s"], 0)

    def test_pi_repairs_fixture_and_counts_malformed_and_unknown_tools(self):
        read = ("read_file", '{"path": "cache.py"}')
        actions = [
            read,
            ("write_file", "{bad json"),
            ("unknown", "{}"),
            ("run_tests", "{}"),
            ("write_file", None),
            ("run_tests", "{}"),
        ]

        def respond(handler, index, body):
            name, arguments = actions[index]
            if arguments is None:
                source = json.loads(body["messages"][2]["content"])["content"]
                arguments = json.dumps(
                    {
                        "path": "cache.py",
                        "content": source.replace(
                            "expires_at < now", "expires_at <= now"
                        ),
                    }
                )
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": str(index),
                        "type": "function",
                        "function": {"name": name, "arguments": arguments},
                    },
                ],
            }
            data = json.dumps({"choices": [{"message": message}]}).encode()
            handler.send_response(200)
            handler.send_header("Content-Type", "application/json")
            handler.end_headers()
            handler.wfile.write(data)

        with endpoint(respond) as (port, requests):
            result = self.cli("pi_sanity.py", port, "--trials", "1")
        row = json.loads(result.stdout)
        self.assertTrue(row["passed"])
        self.assertEqual(row["tool_parse_errors"], 2)
        self.assertEqual(row["tool_calls"], 6)
        self.assertEqual(row["turns"], 6)
        self.assertEqual(
            {tool["function"]["name"] for tool in requests[0][2]["tools"]},
            {"read_file", "write_file", "run_tests"},
        )
        self.assertFalse(
            json.loads(requests[4][2]["messages"][-1]["content"])["passed"]
        )
        self.assertIn("1/1", result.stderr)


if __name__ == "__main__":
    unittest.main()
