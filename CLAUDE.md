# CLAUDE.md

This repository serves one model, Qwen4-35B-A3B, as `qwen4-35b-a3b` on two hosts. The [justfile](justfile) owns foreground serving commands. The `bench` repository owns provisioning, the Strata system unit and the shared client settings.

| Host | Serving contract |
| --- | --- |
| macOS client | Splash 1.8.2, `127.0.0.1:8001`, 1,048,576 tokens, text/image/PDF. Foreground only; no LaunchAgent. |
| Linux workstation | Strata 0.2.34 with Control and HIP RX 9070 Engine 0.1.84, `127.0.0.1:8002`, 262,144 tokens, text only. `strata.service` for normal use; foreground for diagnosis. |

Keep both servers and SSH forwards on loopback. `just tunnel` starts the bidirectional forward on the MacBook with the SSH alias `workstation`. The real destination belongs in untracked `~/.ssh/config.local`.

## Changes and checks

- This repository is public. Do not commit private IPs, hostnames, email addresses, API keys or secrets. Review the staged diff for private details; Betterleaks scans for credentials but does not enforce this whole rule.
- Keep [configuration](docs/configuration.md) and [workstation setup](docs/workstation.md) in sync with their recipe and service defaults. Check with `just --list`, `just --dry-run <recipe>`, `just doctor` and `just status`.
- Keep the cross-platform benchmark scripts usable with the Python standard library. Run `python3 -m unittest discover -s scripts -v`, `ruff check` and `git diff --check`. Enable the staged secret and lint checks with `just hooks`.
- New benchmark claims go in [measurements](docs/measurements.md). Record the runtime flags, context and host load. For comparisons, use the same prompts, settings and cooldown on each backend, and distinguish prefill, decode and end-to-end throughput.
- [Benchmark matrix](docs/benchmark-matrix.md) documents how to reproduce a run. Use `pi-sanity` only with a trusted server or in an isolated environment: it runs model-written code.
