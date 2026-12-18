#!/usr/bin/env python3
"""Streamed tok/s for one OpenAI-compatible server: TTFT, decode tok/s, end-to-end tok/s.

usage: scripts/compare.py <label> <port> <model> [runs]
Four cases per run (code greedy, code sampled, prose greedy, ~8K-token prompt), thinking off,
512 output tokens. Prints one JSON line per case and run.
"""

import functools
import inspect
import json
import os
import sys
import time
import urllib.request

label, port, model = sys.argv[1], sys.argv[2], sys.argv[3]
runs = int(sys.argv[4]) if len(sys.argv) > 4 else 3

CODE = (
    "Write a Python module implementing an LRU cache with TTL expiry: a class with get, put, "
    "delete and a cleanup method, type hints, docstrings, and pytest tests covering expiry and eviction."
)
PROSE = "Write a 400-word technical explanation of how Bloom filters work, with their false-positive math."
LONG = (
    "Summarize what this code does in five bullet points.\n\n"
    + inspect.getsource(functools)[:30000]
)

CASES = [
    ("code-greedy", CODE, 0.0),
    ("code-sampled", CODE, 1.0),
    ("prose-greedy", PROSE, 0.0),
    ("long-8k", LONG, 0.0),
]


def one(prompt, temp):
    body = {
        "model": model,
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": 512,
        "temperature": temp,
        "messages": [{"role": "user", "content": prompt}],
        "enable_thinking": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if temp > 0:
        body.update(top_p=0.95, top_k=20)
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    first = None
    usage = None
    chunks = 0
    reasoning = 0
    with urllib.request.urlopen(req, timeout=900) as r:
        for raw in r:
            line = raw.decode().strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            ev = json.loads(line[5:])
            if ev.get("usage"):
                usage = ev["usage"]
            for c in ev.get("choices") or []:
                d = c.get("delta") or {}
                if d.get("reasoning_content"):
                    reasoning += 1
                if d.get("content") or d.get("reasoning_content"):
                    chunks += 1
                    if first is None:
                        first = time.perf_counter()
    t1 = time.perf_counter()
    out = (usage or {}).get("completion_tokens") or chunks
    inp = (usage or {}).get("prompt_tokens")
    return {
        "label": label,
        "out_tokens": out,
        "prompt_tokens": inp,
        "reasoning_chunks": reasoning,
        "ttft_s": round(first - t0, 3) if first else None,
        "decode_tok_s": round((out - 1) / (t1 - first), 1)
        if first and out > 1
        else None,
        "e2e_tok_s": round(out / (t1 - t0), 1),
    }


one(CODE, 0.0)  # warmup
for i in range(runs):
    for name, prompt, temp in CASES:
        res = one(prompt, temp)
        res.update(case=name, run=i + 1, load1=round(os.getloadavg()[0], 1))
        print(json.dumps(res), flush=True)
