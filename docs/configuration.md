# Configuration

Both hosts serve `qwen4-35b-a3b` on an OpenAI-compatible API. They use different packs, context limits and input types.

## MacBook: Splash

Splash 1.8.2 serves `unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M` with its default DFlash2 draft, `incoai/Qwen4-35B-A3B-DFlash2`. `just serve-mac` binds to `127.0.0.1:8001` and announces the shared model ID in API responses. The tested M3 Max with 64 GB supports 1,048,576 tokens and accepts text, images and PDFs.

- `just pull-mac` starts Splash online to download the target and draft. Later runs use `--offline`.
- `--kv-format nvfp4` sets the KV format; `--strict-thinking auto` uses the model's automatic thinking policy.
- `--persistent-cache` keeps the SSD prefix cache across restarts, by default at `~/Library/Caches/Splash/prefix-cache`.
- `--no-webui` disables the bundled UI. The API remains available.

The installed model is under `~/Library/Application Support/Splash/models/unsloth/`. `just doctor` checks the Splash version and looks for the installed pack and draft.

## Workstation: Strata

Strata 0.2.34 serves the Compact v2 pack with DFlash2 on `127.0.0.1:8002`. The configured profile accepts text only and runs offline with one slot and a 262,144-token context. See [Workstation setup](workstation.md) for the service and storage settings.

## Clients

Use the same loopback URLs from either host. The remote URL works only while the SSH tunnel and the remote runtime are both up.

| pi model selector | API base URL | Context | Input |
| --- | --- | ---: | --- |
| `workstation/qwen4-35b-a3b` | `http://127.0.0.1:8002/v1` | 262,144 | Text |
| `macbook/qwen4-35b-a3b` | `http://127.0.0.1:8001/v1` | 1,048,576 | Text, image, PDF |

Keep these entries in the shared `bench` config `home/.pi/agent/models.json`. Pi reads them from `~/.pi/agent/models.json`; T3 Code uses them through its Pi provider on the machine where Pi runs. In Zed, use the `openai_compatible` entries in `bench`'s `home/.config/zed/settings.json`. Set the model ID to `qwen4-35b-a3b` for each endpoint and keep each client's context and input settings within that endpoint's limits.

## SSH forwarding

On the MacBook, run `just tunnel` in a separate terminal. The connection maps these loopback listeners:

| SSH option | Listener | Destination |
| --- | --- | --- |
| `-L 127.0.0.1:8002:127.0.0.1:8002` | MacBook port 8002 | Strata on Linux |
| `-R 127.0.0.1:8001:127.0.0.1:8001` | Linux port 8001 | Splash on MacBook |

The SSH config must include your untracked `~/.ssh/config.local` with the `workstation` alias. Use `just tunnel <alias>` if you named it differently. Keep the workstation SSH server's remote forwards loopback-only (`GatewayPorts no`).
