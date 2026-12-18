# Workstation setup

The headless CachyOS workstation has a Ryzen 9 9950X3D, 60 GiB RAM and an RX 9070 XT with 16 GB VRAM. It runs Strata 0.2.34 with Control and HIP RX 9070 Engine 0.1.84.

Use Qwen4-35B-A3B Compact v2 (`q4_0-selq4.pack`) with DFlash2, one slot and a 262,144-token context. The API reports `qwen4-35b-a3b` and accepts text only. In this configuration, all 10,240 experts fit in VRAM, with 1,052 MiB free in the measured run.

## Install and configure

Install `just`, `curl` and `jq` on the workstation.

1. From the `bench` checkout, run `linux/bin/bench-install-strata` as your regular user. The installer needs passwordless sudo to configure GPU access and install the unit. Start a new login session if it added you to the `render` group.
2. On Btrfs, set the model directory's no-compression flag before downloading the packs:

   ```sh
   models="${XDG_DATA_HOME:-$HOME/.local/share}/strata/Strata-data/models"
   mkdir -p "$models"
   chattr +m "$models"
   lsattr -d "$models"
   ```

   Look for `m` in the attributes. This keeps PLE direct reads fast. The directory flag affects new files; applying it after download does not rewrite existing compressed packs. Recreate those files under the flagged directory if needed. Skip this step on non-Btrfs filesystems.
3. Run `strata launch` to prepare a saved profile named `qwen4-35b-a3b` for Compact v2 and DFlash2. Remove any stale `mtp: false` key from the run config. Stop the interactive server before starting the service.
4. Set `~/.config/strata/service.env`:

   ```bash
   STRATA_PROFILE=qwen4-35b-a3b
   STRATA_EXTRA_ARGS=(--parallel 1 --offline --max-context 262144)
   ```

   The profile can also be the absolute path to the saved run-config JSON. Treat this file as Bash configuration: both the service and the foreground recipe source it as the unprivileged user.

## Run it

`bench` installs the root-owned `/etc/systemd/system/strata.service` with `ManagedOOMPreference=avoid`. The unit runs Strata as your regular user and binds the API to `127.0.0.1:8002`.

```sh
just doctor
sudo systemctl start strata.service
just status
```

Use `sudo systemctl restart strata.service` after changing the profile or its flags. To start on boot, run `sudo systemctl enable --now strata.service`. See logs with `journalctl -u strata.service -b`.

For foreground diagnosis, stop the unit with `sudo systemctl stop strata.service`, then run `just serve-workstation` or `just serve`. Ctrl-C stops the foreground process. Start the unit again to return to normal service.
