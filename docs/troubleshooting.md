# Troubleshooting

Start with `just doctor` on the host that runs the failing server. Then use `just status` to see which endpoint answers.

| Symptom | Check or fix |
| --- | --- |
| Splash cannot start offline | Run `just pull-mac` and let the target and DFlash2 draft finish downloading. Stop the online run with Ctrl-C before running `just serve-mac`. |
| Strata is inactive or restarting | Check `journalctl -u strata.service -b`. Confirm that `STRATA_PROFILE` in `~/.config/strata/service.env` points to the installed Compact v2 profile. |
| Strata spills experts to RAM | Check for `--parallel 1` and `--max-context 262144`, and check VRAM use by other processes. See [measurements](measurements.md) for the tested configuration. |
| Slow Strata reads from Btrfs | Check the model directory with `just doctor`. If you set `chattr +m` after downloading the packs, follow the [storage setup](workstation.md#install-and-configure) for existing compressed files. |
| A port is already in use | On the Mac, use `lsof -nP -iTCP:8001 -sTCP:LISTEN` or check port 8002 the same way. On Linux, use `ss -ltnp`. Stop only the listener that should be replaced. |
| The other host says `(stopped / no tunnel)` | Run `just status` on the serving host first. If its local endpoint answers, check that `just tunnel` is running on the MacBook and that SSH permits both forwards. |
| SSH cannot resolve `workstation` | Check that `~/.ssh/config` includes the untracked `~/.ssh/config.local` and that the alias is defined there. |
| The client rejects an image or PDF | Select `macbook/qwen4-35b-a3b`. The workstation endpoint accepts text only. |
| A client shows the wrong model or context | Check `just status` and the [client configuration](configuration.md#clients). Both endpoints use the same model ID but have different limits. |

To diagnose a Mac cache miss after restart, use the same prompt and confirm cache reuse in the Splash logs. Keep `--persistent-cache` on and leave the cache directory in place between runs.
