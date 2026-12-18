#!/usr/bin/env python3
"""Measure an OpenAI-compatible server; JSONL on stdout, summary on stderr."""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from statistics import median
from threading import Barrier
from urllib.request import Request, urlopen
from uuid import uuid4

SUITES = ("short", "long", "warm", "thinking", "parallel", "sustained")
CODE = (
    "Write a Python module implementing an LRU cache with TTL expiry: a class with get, put, "
    "delete and a cleanup method, type hints, docstrings, and pytest tests covering expiry and eviction."
)
PROSE = "Write a 400-word technical explanation of how Bloom filters work, with their false-positive math."
THINK = (
    "Implement an O(n log n) sweep-line algorithm in Python for computing the union area "
    "of axis-aligned rectangles. Explain your invariant and test touching and nested rectangles."
)
DRM = Path("/sys/class/drm/card0/device")
MIB = 1024**2


def positive_int(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return n


def seconds(value):
    n = float(value)
    if not math.isfinite(n) or n < 0:
        raise argparse.ArgumentTypeError("must be finite and nonnegative")
    return n


def port_number(value):
    n = positive_int(value)
    if n > 65535:
        raise argparse.ArgumentTypeError("must be a valid TCP port")
    return n


def common_parser(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("label")
    parser.add_argument("port", type=port_number)
    parser.add_argument("model")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--api-key", help="optional OpenAI Bearer key")
    parser.add_argument("--out", type=Path, help="also append JSONL to this file")
    return parser


def parse_args(argv=None):
    parser = common_parser(__doc__)
    parser.add_argument("--runs", type=positive_int, default=5)
    parser.add_argument(
        "--cooldown",
        type=seconds,
        default=60,
        help="seconds between cold long requests (default: 60)",
    )
    parser.add_argument(
        "--cases",
        default=None,
        help="all (default) or comma-separated: " + ",".join(SUITES),
    )
    parser.add_argument(
        "--long-contexts",
        default="32000,128000",
        help="comma-separated target token counts",
    )
    parser.add_argument("--sustained-seconds", type=seconds, default=600)
    parser.add_argument("--session-id", help="MTPLX SessionBank session identifier")
    parser.add_argument(
        "--server-pid",
        type=positive_int,
        help="local PID to measure and exclude from foreign CPU",
    )
    parser.add_argument(
        "--warm-only",
        action="store_true",
        help="run warm hits without priming; requires --session-id",
    )
    args = parser.parse_args(argv)
    cases = (args.cases or ("warm" if args.warm_only else "all")).split(",")
    cases = [case.strip() for case in cases]
    if cases == ["all"]:
        cases = SUITES
    for case in cases:
        if case not in SUITES:
            parser.error(f"unknown case: {case!r}")
    args.cases = tuple(dict.fromkeys(cases))
    try:
        args.long_contexts = tuple(
            dict.fromkeys(positive_int(n) for n in args.long_contexts.split(","))
        )
    except (ValueError, argparse.ArgumentTypeError):
        parser.error(
            "--long-contexts must be a comma-separated list of positive integers"
        )
    if args.warm_only and (not args.session_id or args.cases != ("warm",)):
        parser.error("--warm-only requires --session-id and only the warm case")
    if "sustained" in args.cases and not args.sustained_seconds:
        parser.error("--sustained-seconds must be positive for the sustained case")
    return args


def open_chat(args, body, session_id=None):
    host = args.host
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    headers = {"Content-Type": "application/json"}
    if args.api_key:
        headers["Authorization"] = f"Bearer {args.api_key}"
    if session_id:
        headers["x-mtplx-session-id"] = session_id
    request = Request(
        f"http://{host}:{args.port}/v1/chat/completions",
        data=json.dumps({"model": args.model, **body}).encode("utf-8"),
        headers=headers,
    )
    return urlopen(request, timeout=900)


def emit_jsonl(record, output):
    line = json.dumps(record, allow_nan=False)
    print(line, flush=True)
    if output is not None:
        print(line, file=output, flush=True)


def sse_events(response):
    data = []
    for raw in response:
        line = raw.rstrip(b"\r\n")
        if not line and data:
            yield b"\n".join(data)
            data.clear()
        elif line.startswith(b"data:"):
            data.append(line[5:].removeprefix(b" "))
    if data:
        yield b"\n".join(data)


def stream_completion(
    args, prompt, *, max_tokens=512, temperature=0.0, thinking=False, **sampling
):
    body = {
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": [{"role": "user", "content": prompt}],
        "enable_thinking": thinking,
        "chat_template_kwargs": {"enable_thinking": thinking},
        **sampling,
    }
    chunks = content = reasoning = 0
    first = None
    usage = {}
    served_model = None
    t0 = time.perf_counter()
    with open_chat(args, body, args.session_id) as response:
        for data in sse_events(response):
            if data == b"[DONE]":
                break
            event = json.loads(data)
            if event.get("error"):
                raise RuntimeError(f"completion stream error: {event['error']}")
            usage.update(event.get("usage") or {})
            served_model = event.get("model") or served_model
            for choice in event.get("choices") or []:
                delta = choice.get("delta") or {}
                has_content = bool(delta.get("content"))
                has_reasoning = bool(delta.get("reasoning_content"))
                content += has_content
                reasoning += has_reasoning
                if has_content or has_reasoning:
                    chunks += 1
                    if first is None:
                        first = time.perf_counter()
        t1 = time.perf_counter()
    completion_tokens = usage.get("completion_tokens")
    out_tokens = chunks if completion_tokens is None else completion_tokens
    prompt_tokens = usage.get("prompt_tokens")
    ttft = first - t0 if first is not None else None
    decode_time = t1 - first if first is not None else None
    return {
        "served_model": served_model,
        "prompt_tokens": prompt_tokens,
        "out_tokens": out_tokens,
        "out_tokens_source": "chunks" if completion_tokens is None else "usage",
        "content_chunks": content,
        "reasoning_chunks": reasoning,
        "ttft_s": ttft,
        "prefill_tok_s": prompt_tokens / ttft
        if ttft and prompt_tokens is not None
        else None,
        "decode_tok_s": max(0, out_tokens - 1) / decode_time if decode_time else None,
        "e2e_tok_s": out_tokens / (t1 - t0),
    }


def probe_command(*command):
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=3,
        )
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def probe_file(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None


def listening_pid(port):
    listeners = (
        probe_command("lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fp") or ""
    )
    pids = re.findall(r"^p(\d+)$", listeners, re.MULTILINE)
    if not pids and sys.platform.startswith("linux"):
        listeners = probe_command("ss", "-Hltpn", f"sport = :{port}") or ""
        pids = re.findall(r"pid=(\d+)", listeners)
    return int(pids[0]) if pids else None


def numeric_file(path, divisor=1):
    try:
        return int(probe_file(path) or "") / divisor
    except ValueError:
        return None


def pressure(kind):
    stats = probe_file(f"/proc/pressure/{kind}") or ""
    match = re.search(r"^some avg10=(\d+(?:\.\d+)?)", stats, re.MULTILINE)
    return float(match[1]) if match else None


def swap_used_mb():
    if sys.platform == "darwin":
        usage = probe_command("sysctl", "-n", "vm.swapusage") or ""
        match = re.search(r"\bused\s*=\s*(\d+(?:\.\d+)?)\s*([BKMGTP])", usage)
        return (
            float(match[1]) * 1024 ** ("BKMGTP".index(match[2]) - 2) if match else None
        )
    stats = probe_file("/proc/meminfo") or ""
    fields = dict(
        re.findall(r"^(SwapTotal|SwapFree):\s+(\d+)\s+kB", stats, re.MULTILINE)
    )
    return (
        (int(fields["SwapTotal"]) - int(fields["SwapFree"])) / 1024
        if len(fields) == 2
        else None
    )


def telemetry(pid):
    processes = probe_command("ps", "-Ao", "pid,%cpu,comm")
    foreign = []
    for line in (processes or "").splitlines()[1:]:
        fields = line.split(maxsplit=2)
        if len(fields) >= 2:
            try:
                if int(fields[0]) not in (os.getpid(), pid):
                    foreign.append(float(fields[1]))
            except ValueError:
                continue
    rss = probe_command("ps", "-o", "rss=", "-p", str(pid)) if pid else None
    try:
        load1 = os.getloadavg()[0]
    except (OSError, AttributeError):
        load1 = None
    record = {
        "load1": load1,
        "foreign_cpu_pct": sum(sorted(foreign, reverse=True)[:15])
        if processes
        else None,
        "server_rss_mb": int(rss) / 1024 if rss and rss.isdecimal() else None,
        "swap_used_mb": swap_used_mb(),
    }
    if sys.platform.startswith("linux"):
        record.update(
            vram_used_mb=numeric_file(DRM / "mem_info_vram_used", MIB),
            psi_cpu_some10=pressure("cpu"),
            psi_mem_some10=pressure("memory"),
        )
    return record


def thermal_snapshot():
    if sys.platform == "darwin":
        return {"pmset_therm": probe_command("pmset", "-g", "therm")}
    if sys.platform.startswith("linux"):
        try:
            sensors = sorted(DRM.glob("hwmon/hwmon*/temp*_input"))
        except OSError:
            sensors = []
        return {
            "gpu_temp_c": {
                str(path.relative_to(DRM)): numeric_file(path, 1000) for path in sensors
            },
            "gpu_pp_dpm_sclk": probe_file(DRM / "pp_dpm_sclk"),
        }
    return {}


def code_prompt(target_tokens):
    """Produce identical bytes across platforms without a model-specific tokenizer."""
    target_chars = target_tokens * 36 // 10
    lines = []
    size = 0
    index = 0
    while size < target_chars:
        block = (
            f"def validate_{index:05d}(row: dict, limits: dict) -> bool:\n"
            f"    limit = limits.get('group_{index % 97:02d}', {index % 127})\n"
            f"    return row.get('value_{index % 61:02d}', 0) <= limit and bool(row.get('active'))\n\n"
        )
        lines.append(block)
        size += len(block)
        index += 1
    return "".join(lines)[:target_chars].rstrip()


def warm_question(variant):
    return (
        f"Review pass {variant}: explain the validation pattern in the module above. "
        "In your answer, trace a representative call from its input dictionary through the lookup "
        "of the configured limit to the returned Boolean. Describe which defaults are applied when "
        "either dictionary lacks the requested key, how an inactive record affects the result, and "
        "how an unexpected input type might change the behavior. Then describe a small set of tests "
        "that would distinguish a value below its limit from one exactly on the boundary and one above "
        "it. Include one example with missing fields and one example with an explicit false flag. "
        "Keep your explanation focused on the code above; do not propose a new module, repeat the "
        "source, or assume anything about callers that the code does not show."
    )


def parallel_batch(args, concurrency):
    ready = Barrier(concurrency + 1)

    def worker():
        ready.wait()
        return stream_completion(args, CODE)

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(worker) for _ in range(concurrency)]
        start = time.perf_counter()
        ready.wait()
        results = [future.result() for future in futures]
        wall = time.perf_counter() - start
    decode = [row["decode_tok_s"] for row in results]
    return {
        "concurrency": concurrency,
        "wall_s": wall,
        "aggregate_tok_s": sum(row["out_tokens"] for row in results) / wall,
        "per_stream_decode_tok_s": decode,
        "median_decode_tok_s": sample_median(decode),
        "max_ttft_s": max(
            (row["ttft_s"] for row in results if row["ttft_s"] is not None),
            default=None,
        ),
    }


def sample_median(values):
    valid = [value for value in values if value is not None]
    return median(valid) if valid else None


def sustained(args, record):
    start = time.perf_counter()
    samples = []
    while not samples or time.perf_counter() - start < args.sustained_seconds:
        row = stream_completion(args, CODE)
        elapsed = time.perf_counter() - start
        samples.append((elapsed, row["decode_tok_s"]))
        record(
            "sustained",
            run=len(samples),
            elapsed_s=elapsed,
            **row,
            **thermal_snapshot(),
        )
    end = samples[-1][0]
    first = sample_median(rate for elapsed, rate in samples if elapsed <= 60)
    last = sample_median(rate for elapsed, rate in samples if elapsed >= end - 60)
    record(
        "sustained-summary",
        elapsed_s=end,
        completions=len(samples),
        first_minute_median_decode_tok_s=first,
        last_minute_median_decode_tok_s=last,
        change_pct=(last / first - 1) * 100 if first and last is not None else None,
    )


def run_cases(args, record):
    question = "Summarize what this code does in five bullet points.\n\n"
    for suite in args.cases:
        if suite == "short":
            stream_completion(args, CODE)
            short_cases = (
                ("code-greedy", CODE, {}),
                (
                    "code-sampled",
                    CODE,
                    {"temperature": 1.0, "top_p": 0.95, "top_k": 20},
                ),
                ("prose-greedy", PROSE, {}),
                ("long-8k", question + code_prompt(8000), {}),
            )
            for run in range(1, args.runs + 1):
                for name, prompt, sampling in short_cases:
                    record(name, run=run, **stream_completion(args, prompt, **sampling))
        elif suite == "long":
            for context_index, target in enumerate(args.long_contexts):
                base = question + code_prompt(target)
                for run in range(1, args.runs + 1):
                    if (context_index or run > 1) and args.cooldown:
                        time.sleep(args.cooldown)
                    prompt = f"# {uuid4().hex}\n{base}"
                    record(
                        f"cold-{target // 1000}k",
                        run=run,
                        target_context_tokens=target,
                        **stream_completion(args, prompt, max_tokens=128),
                    )
        elif suite == "warm":
            target = max(args.long_contexts)
            prefix = code_prompt(target) + "\n\n"
            if not args.warm_only:
                record(
                    "warm-prime",
                    run=0,
                    target_context_tokens=target,
                    **stream_completion(
                        args, prefix + warm_question("prime"), max_tokens=128
                    ),
                )
            for run in range(1, args.runs + 1):
                variant = f"restart-{run}" if args.warm_only else f"hit-{run}"
                record(
                    "warm-hit",
                    run=run,
                    target_context_tokens=target,
                    **stream_completion(
                        args, prefix + warm_question(variant), max_tokens=128
                    ),
                )
        elif suite == "thinking":
            for run in range(1, args.runs + 1):
                record(
                    "thinking",
                    run=run,
                    **stream_completion(
                        args,
                        THINK,
                        max_tokens=1024,
                        temperature=0.6,
                        top_p=0.95,
                        thinking=True,
                    ),
                )
        elif suite == "parallel":
            for concurrency in (1, 2, 4):
                record("parallel", **parallel_batch(args, concurrency))
        else:
            sustained(args, record)


def summary(rows):
    def cell(values):
        values = [value for value in values if value is not None]
        if not values:
            return "—"
        return f"{median(values):.3f} ({min(values):.3f}–{max(values):.3f})"

    print(
        "\n| Case | N | TTFT (s) | Prefill (tok/s) | Decode (tok/s) | E2E (tok/s) | Aggregate (tok/s) |",
        file=sys.stderr,
    )
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: |", file=sys.stderr)
    for name, records in rows.items():
        fields = (
            "ttft_s",
            "prefill_tok_s",
            "decode_tok_s",
            "e2e_tok_s",
            "aggregate_tok_s",
        )
        aliases = {"ttft_s": "max_ttft_s", "decode_tok_s": "median_decode_tok_s"}
        cells = [
            cell(row.get(field, row.get(aliases.get(field))) for row in records)
            for field in fields
        ]
        print(
            f"| {name} | {len(records)} | " + " | ".join(cells) + " |", file=sys.stderr
        )
    if rows.get("sustained-summary"):
        row = rows["sustained-summary"][0]
        first = cell([row["first_minute_median_decode_tok_s"]])
        last = cell([row["last_minute_median_decode_tok_s"]])
        print(
            f"\nSustained decode (tok/s): first minute {first}; last minute {last}.",
            file=sys.stderr,
        )


def main():
    args = parse_args()
    pid = args.server_pid
    if pid is None and args.host in ("127.0.0.1", "localhost", "::1", "[::1]"):
        pid = listening_pid(args.port)
    rows = defaultdict(list)
    with args.out.open("a", encoding="utf-8") if args.out else nullcontext() as output:

        def record(case, **metrics):
            row = {
                "label": args.label,
                "model": args.model,
                "case": case,
                "server_pid": pid,
                **metrics,
                **telemetry(pid),
            }
            emit_jsonl(row, output)
            name = f"parallel-{row['concurrency']}" if case == "parallel" else case
            rows[name].append(row)

        run_cases(args, record)
    summary(rows)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(f"bench_matrix: {error}")
