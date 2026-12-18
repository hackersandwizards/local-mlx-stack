# local-mlx-stack

Serve Qwen4-35B-A3B from a MacBook or a headless Linux workstation. Both servers expose the same OpenAI-compatible model ID, `qwen4-35b-a3b`. This repo owns the serving and measurement commands; `bench` installs the workstation service and manages client settings.

| You want | Go to |
| --- | --- |
| Start the model on the MacBook | [MacBook setup](#macbook-setup) |
| Install or manage the Linux service | [Workstation setup](docs/workstation.md) |
| Use either model from either host | [Cross-host access](#cross-host-access) |
| Pick an endpoint in pi, Zed or T3 Code | [Client configuration](docs/configuration.md#clients) |
| See how the two hosts compare | [Measurements](docs/measurements.md) |
| Diagnose an offline endpoint | [Troubleshooting](docs/troubleshooting.md) |

| Host | Runtime | OpenAI base URL | Context | Input |
| --- | --- | --- | ---: | --- |
| MacBook Pro, M3 Max, 64 GB | Splash 1.8.2, on demand | `http://127.0.0.1:8001/v1` | 1,048,576 | Text, image, PDF |
| CachyOS workstation, Ryzen 9 9950X3D, 60 GiB RAM, RX 9070 XT 16 GB | Strata 0.2.34, system service | `http://127.0.0.1:8002/v1` | 262,144 | Text |

## MacBook setup

Install Splash 1.8.2 from the `incoai/tap/splash` Homebrew tap, plus `just`, `curl` and `jq`. Clone this repo and run:

```sh
just pull-mac
```

Once Splash says it is ready, stop it with Ctrl-C. Run `just doctor`, then `just serve` to start offline. Splash runs in the foreground without a LaunchAgent; Ctrl-C stops it.

On Linux, follow [Workstation setup](docs/workstation.md) and use `strata.service` for normal operation. `just serve` runs Strata in the foreground when the service is stopped.

## Cross-host access

Run `just tunnel` on the MacBook. It uses the SSH alias `workstation` from your untracked `~/.ssh/config.local`. Keep that terminal open: local forwarding brings Strata to port 8002 on the MacBook, and reverse forwarding brings Splash to port 8001 on Linux. Both servers and both forwards bind to loopback; either host's own endpoint works without the tunnel.

Run `just status` on either host. Each reachable endpoint should report `qwen4-35b-a3b` and its context length.

## Work on it

- `just` lists the recipes. `just hooks` enables the Git hooks for this clone.
- `just bench` measures end-to-end throughput on the local server. Set `PORT=8002` on the MacBook to measure Strata through the tunnel.
- `just compare`, `just bench-matrix` and `just pi-sanity` run the [benchmark clients](docs/benchmark-matrix.md).
- `python3 -m unittest discover -s scripts -v` checks the benchmark clients against a mock server. See [CLAUDE.md](CLAUDE.md) for repository rules.

## License

[PolyForm Strict 1.0.0](LICENSE), copyright hackers&wizards GmbH. The name hackers&wizards and its logos are not licensed.
