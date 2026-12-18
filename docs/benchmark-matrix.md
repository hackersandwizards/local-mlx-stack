# Benchmark matrix

Run the same two Python 3 clients on macOS and Linux, against a local OpenAI-compatible server. Neither client needs third-party Python packages. Before a run, check `uptime`, background CPU usage, and the model reported by `/v1/models`. On Linux, run the clients on the server host to capture its CPU, memory, and GPU readings.

## Phase 1: baseline and tool calling

For MTPLX 3.1.0, place `Youssofal/Qwen4-35B-A3B-MTPLX-Optimized-Speed` in `~/.mtplx/models/Youssofal--Qwen4-35B-A3B-MTPLX-Optimized-Speed`. With Inkling stopped, run `just serve-mtplx-qwen4`. On Linux, start the backend configured for your AMD GPU; see [Workstation](workstation.md). Use its actual port and served model ID below.

```sh
just bench-matrix mac-qwen4 8001 qwen4-35b-a3b --cases short,long,thinking,parallel,sustained,warm --session-id mac-qwen4-bench --out mac-matrix.jsonl
just pi-sanity mac-qwen4 8001 qwen4-35b-a3b --out mac-pi.jsonl
```

The matrix emits JSONL to stdout and the optional output file, and a Markdown table to stderr. Compare the same cases across backends with the same `--runs`, `--long-contexts`, and `--sustained-seconds`. The default cooldown is 60 seconds between cold long requests. Long prompts are character-calibrated estimates; compare the server-reported prompt length before interpreting prefill throughput. If a server omits completion usage, throughput is reported using streamed chunks rather than tokenizer counts. A missing telemetry reading is `null`; Linux GPU probes read `card0`. Set `--server-pid` if listener discovery cannot identify the local inference process.

**Run `pi-sanity` only with a trusted model server, or inside a disposable VM or container.** The test executes model-written Python locally. A temporary directory is not a security sandbox.

## Phase 2: persistent warm cache

Finish Phase 1 with the warm case so it is the last workload for that session. Then stop and restart the same MTPLX configuration, keeping its SSD SessionBank directory. Use the same session ID and long-context settings, and do not send other requests for that session first.

```sh
just bench-matrix mac-qwen4-restart 8001 qwen4-35b-a3b --cases warm --warm-only --session-id mac-qwen4-bench --out mac-matrix.jsonl
```

The first request after restart measures a possible persistent cache hit, without a new prime. Subsequent requests may hit in-memory cache too: compare run 1 separately, and check the server's cache diagnostics before attributing a lower TTFT to SSD restore.
