#!/usr/bin/env python3
"""Run a tool-calling code repair trial; use only with trusted model servers."""

import json
import subprocess
import sys
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path

from bench_matrix import common_parser, emit_jsonl, open_chat, positive_int

CACHE = '''"""A bounded LRU cache with caller-supplied time."""
from collections import OrderedDict


class Cache:
    def __init__(self, capacity, ttl):
        self.capacity = capacity
        self.ttl = ttl
        self.items = OrderedDict()

    def put(self, key, value, now):
        self.items[key] = (value, now + self.ttl)
        self.items.move_to_end(key)
        if len(self.items) > self.capacity:
            self.items.popitem(last=False)

    def get(self, key, now):
        if key not in self.items:
            return None
        value, expires_at = self.items[key]
        if expires_at < now:
            del self.items[key]
            return None
        self.items.move_to_end(key)
        return value
'''

TESTS = """import unittest
from cache import Cache


class CacheTest(unittest.TestCase):
    def test_expiry_boundary(self):
        cache = Cache(capacity=2, ttl=5)
        cache.put("a", 100, now=10)
        self.assertEqual(cache.get("a", now=14), 100)
        self.assertIsNone(cache.get("a", now=15))
        self.assertNotIn("a", cache.items)

    def test_expiry_is_based_on_each_put(self):
        cache = Cache(capacity=2, ttl=5)
        cache.put("b", 200, now=20)
        cache.put("b", 201, now=24)
        self.assertEqual(cache.get("b", now=28), 201)
        self.assertIsNone(cache.get("b", now=29))

    def test_lru_eviction(self):
        cache = Cache(capacity=2, ttl=5)
        cache.put("a", 100, now=1)
        cache.put("b", 200, now=2)
        self.assertEqual(cache.get("a", now=3), 100)
        cache.put("c", 300, now=3)
        self.assertIsNone(cache.get("b", now=3))
        self.assertEqual(cache.get("c", now=3), 300)
"""

TASK = (
    "Fix the LRU/TTL bug in cache.py. Inspect cache.py and test_cache.py with read_file, "
    "write the complete corrected cache.py with write_file, then verify the repair with run_tests. "
    "Keep the public API and eviction behavior unchanged. Do not edit the tests."
)


def tool_spec(name, description, **properties):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    key: {"type": "string", "description": value}
                    for key, value in properties.items()
                },
                "required": list(properties),
                "additionalProperties": False,
            },
        },
    }


TOOLS = [
    tool_spec("read_file", "Read a fixture file", path="cache.py or test_cache.py"),
    tool_spec(
        "write_file",
        "Replace the editable fixture file",
        path="cache.py",
        content="Complete Python source",
    ),
    tool_spec("run_tests", "Run the original unittest suite on the current cache.py"),
]
TOOL_ARGS = {
    tool["function"]["name"]: set(tool["function"]["parameters"]["required"])
    for tool in TOOLS
}


def run_tests(workspace):
    # Use a fresh copy and original tests for every check, including the final verification.
    with tempfile.TemporaryDirectory(prefix="pi-sanity-tests-") as temp:
        scratch = Path(temp)
        (scratch / "cache.py").write_bytes((workspace / "cache.py").read_bytes())
        (scratch / "test_cache.py").write_text(TESTS, encoding="utf-8")
        try:
            result = subprocess.run(
                [sys.executable, "-B", "-m", "unittest"],
                cwd=scratch,
                check=False,
                env={"HOME": temp, "TMPDIR": temp},
                capture_output=True,
                text=True,
                errors="replace",
                timeout=15,
            )
        except subprocess.TimeoutExpired:
            return {"passed": False, "output": "unittest timed out after 15 seconds"}
    return {
        "passed": result.returncode == 0,
        "output": (result.stdout + result.stderr)[-8000:],
    }


def dispatch(workspace, call):
    try:
        function = call["function"]
        name = function["name"]
        args = json.loads(function["arguments"])
        if name not in TOOL_ARGS:
            raise ValueError(f"unknown tool: {name}")
        if (
            not isinstance(args, dict)
            or set(args) != TOOL_ARGS[name]
            or not all(isinstance(v, str) for v in args.values())
        ):
            raise ValueError(f"invalid arguments for {name}")
    except (KeyError, TypeError, ValueError) as error:
        return {"error": str(error)}, True
    if name == "run_tests":
        return run_tests(workspace), False
    if name == "read_file" and args["path"] in ("cache.py", "test_cache.py"):
        return {
            "content": (workspace / args["path"]).read_text(encoding="utf-8")
        }, False
    if name == "write_file" and args["path"] == "cache.py":
        (workspace / "cache.py").write_text(args["content"], encoding="utf-8")
        return {"written": "cache.py"}, False
    return {"error": "path is not allowed for this tool"}, False


def trial(args, number):
    start = time.perf_counter()
    messages = [{"role": "user", "content": TASK}]
    calls = errors = 0
    served_model = None
    with tempfile.TemporaryDirectory(prefix="pi-sanity-") as temp:
        workspace = Path(temp)
        (workspace / "cache.py").write_text(CACHE, encoding="utf-8")
        (workspace / "test_cache.py").write_text(TESTS, encoding="utf-8")
        for turn in range(1, 9):
            body = {
                "messages": messages,
                "tools": TOOLS,
                "tool_choice": "auto",
                "stream": False,
                "temperature": 0.0,
            }
            with open_chat(args, body) as response:
                completion = json.load(response)
            if completion.get("error"):
                raise RuntimeError(f"tool completion error: {completion['error']}")
            served_model = completion.get("model") or served_model
            message = completion["choices"][0]["message"]
            messages.append(message)
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                break
            passed = False
            for call in tool_calls:
                calls += 1
                result, parse_error = dispatch(workspace, call)
                errors += parse_error
                if "written" in result:
                    passed = False
                if "passed" in result:
                    passed = result["passed"]
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": json.dumps(result),
                    }
                )
            if passed:
                break
        verification = run_tests(workspace)
    return {
        "label": args.label,
        "model": args.model,
        "served_model": served_model,
        "trial": number,
        "tool_calls": calls,
        "tool_parse_errors": errors,
        "turns": turn,
        "elapsed_s": time.perf_counter() - start,
        "passed": verification["passed"],
    }


def main():
    parser = common_parser(__doc__)
    parser.add_argument("--trials", type=positive_int, default=3)
    args = parser.parse_args()
    rows = []
    with args.out.open("a", encoding="utf-8") if args.out else nullcontext() as output:
        for number in range(1, args.trials + 1):
            row = trial(args, number)
            rows.append(row)
            emit_jsonl(row, output)
    passed = sum(row["passed"] for row in rows)
    errors = sum(row["tool_parse_errors"] for row in rows)
    print(
        f"{args.label}: {passed}/{args.trials} trials passed; {errors} tool parse errors.",
        file=sys.stderr,
    )


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        IndexError,
        TypeError,
    ) as error:
        sys.exit(f"pi_sanity: {error}")
