# Benchmark matrix

Run the same Python 3 clients against either local OpenAI-compatible endpoint. They use only the standard library. Check `uptime`, background CPU and the model reported by `just status` before measuring. Run the clients on the serving host if you want its CPU, memory and GPU readings.

## Throughput and tool calling

Start Splash with `just serve-mac`, or start Strata as described in [Workstation setup](workstation.md). These examples target Splash. For Strata, change the label and use port 8002.

```sh
just bench-matrix mac-qwen4 8001 qwen4-35b-a3b --cases short,long,thinking,parallel,sustained,warm --out mac-matrix.jsonl
just pi-sanity mac-qwen4 8001 qwen4-35b-a3b --out mac-pi.jsonl
```

The matrix emits JSONL to stdout and the optional output file, and a Markdown table to stderr. Compare the same cases with the same `--runs`, `--long-contexts` and `--sustained-seconds`. The default cooldown is 60 seconds between cold long requests. Long prompts are character-calibrated estimates; compare the server-reported prompt length before interpreting prefill throughput. If a server omits completion usage, the script counts streamed chunks instead of tokenizer tokens. Missing telemetry is `null`; Linux GPU probes read `card0`. Set `--server-pid` if listener discovery cannot identify the inference process.

For a short streamed comparison of code, prose and a longer prompt, run `just compare mac-qwen4 8001 qwen4-35b-a3b`.

**Run `pi-sanity` only with a trusted model server, or inside a disposable VM or container.** The test executes model-written Python locally. A temporary directory is not a security sandbox.

## Splash persistent cache after restart

Prime the warm prompt, then stop and restart Splash with the same flags and cache directory. Use the same warm prompt settings and send no other requests before measuring. The matrix CLI requires a `--session-id` for `--warm-only`; Splash reuses the prompt prefix, not this label.

```sh
just bench-matrix mac-qwen4 8001 qwen4-35b-a3b --cases warm --session-id mac-qwen4-bench
# Restart Splash now.
just bench-matrix mac-qwen4-restart 8001 qwen4-35b-a3b --cases warm --warm-only --session-id mac-qwen4-bench --out mac-restart.jsonl
```

The first request measures a possible SSD cache hit without priming. Later requests may also hit the in-memory cache. Check the server logs before attributing a lower time to first token to SSD restore.
