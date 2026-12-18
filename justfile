# Foreground inference and checks for the macOS client and Linux workstation.
set positional-arguments

MODEL := "qwen4-35b-a3b"
MAC_PACK := "unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M"
MAC_PORT := "8001"
WORKSTATION_PORT := "8002"

[private]
default:
    @just --list

# Enable this clone's Git hooks
[group('setup')]
hooks:
    git config core.hooksPath .githooks

# Serve in the foreground on the current host
[group('server')]
serve:
    @case "$(uname -s)" in \
      Darwin) exec just serve-mac ;; \
      Linux) exec just serve-workstation ;; \
      *) echo "Unsupported OS: $(uname -s)" >&2; exit 1 ;; \
    esac

# Serve the installed Splash model offline on macOS
[group('server')]
serve-mac: (_serve-mac "--offline")

# Fetch the Splash weights on first run, then serve them
[group('setup')]
pull-mac: _serve-mac

[private]
_serve-mac *args:
    exec splash serve --model {{ MAC_PACK }} --served-model-name {{ MODEL }} --announce-served-name --host 127.0.0.1 --port {{ MAC_PORT }} --kv-format nvfp4 --strict-thinking auto --persistent-cache --no-webui "$@"

# Serve Strata in the foreground on Linux when strata.service is stopped
[group('server')]
serve-workstation:
    #!/usr/bin/env bash
    set -eo pipefail
    if systemctl is-active --quiet strata.service; then
      echo 'Strata is already running. For foreground use, first run: sudo systemctl stop strata.service' >&2
      exit 1
    fi
    env_file="$HOME/.config/strata/service.env"
    STRATA_EXTRA_ARGS=()
    if [[ -f "$env_file" ]]; then
      source "$env_file"
    fi
    if (( ${#STRATA_EXTRA_ARGS[@]} == 0 )); then
      STRATA_EXTRA_ARGS=(--parallel 1 --offline)
    fi
    export STRATA_COMPONENTS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/strata/components"
    export STRATA_ENGINE_BACKEND=hip
    exec strata serve "${STRATA_EXTRA_ARGS[@]}" --profile "${STRATA_PROFILE:-{{ MODEL }}}" --host 127.0.0.1 --port {{ WORKSTATION_PORT }}

# Forward Strata to the Mac and Splash to the workstation over SSH
[group('server')]
tunnel host="workstation":
    exec ssh -N -o ControlMaster=no -o ControlPath=none -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L 127.0.0.1:{{ WORKSTATION_PORT }}:127.0.0.1:{{ WORKSTATION_PORT }} -R 127.0.0.1:{{ MAC_PORT }}:127.0.0.1:{{ MAC_PORT }} -- "$1"

# Show both OpenAI endpoints and, on Linux, the Strata system service
[group('check')]
status:
    #!/usr/bin/env bash
    set -euo pipefail
    command -v jq >/dev/null || { echo 'Install jq to run just status.' >&2; exit 1; }
    endpoint() {
      local label="$1" port="$2" response
      if response=$(curl -fsS --max-time 3 "http://127.0.0.1:$port/v1/models" 2>/dev/null); then
        printf '%s: ' "$label"
        jq -er '.data[0] | "\(.id // error("missing served model ID")) (context \(.context_length // .max_model_len // .max_context_length // .max_context // "not reported"))"' <<<"$response"
      else
        printf '%s: (stopped / no tunnel)\n' "$label"
      fi
    }
    result=0
    endpoint 'MacBook · Splash' {{ MAC_PORT }} || result=1
    endpoint 'Workstation · Strata' {{ WORKSTATION_PORT }} || result=1
    if [[ "$(uname -s)" == Linux ]]; then
      printf 'strata.service: '
      systemctl is-active strata.service || true
    fi
    exit "$result"

# Check local binaries, weights or service setup
[group('check')]
doctor:
    #!/usr/bin/env bash
    set -euo pipefail
    fail() { printf '%s\n' "$*" >&2; exit 1; }
    case "$(uname -s)" in
      Darwin)
        command -v splash >/dev/null || fail 'Install Splash 1.8.2 (incoai/tap/splash).'
        version=$(splash --version)
        printf '%s\n' "$version"
        [[ "$version" == 'Splash 1.8.2' ]] || fail 'Expected Splash 1.8.2; check the runtime version.'
        command -v jq >/dev/null || fail 'Install jq: brew install jq'
        model_dir="$HOME/Library/Application Support/Splash/models/{{ MAC_PACK }}"
        targets=("$model_dir"/target/*.gguf)
        [[ -s "$model_dir/model.json" && -s "${targets[0]}" && -s "$model_dir/draft/model.safetensors" ]] || fail 'Qwen4 weights or draft missing; run just pull-mac.'
        for target in "${targets[@]}"; do
          [[ -s "$target" ]] || fail 'Qwen4 target has a missing or empty shard; run just pull-mac.'
        done
        printf 'Installed: %s\n' '{{ MAC_PACK }}'
        ;;
      Linux)
        command -v strata >/dev/null || fail 'Install Strata with the bench installer and add ~/.local/bin to PATH.'
        env_file="$HOME/.config/strata/service.env"
        [[ -r "$env_file" ]] || fail 'Configure ~/.config/strata/service.env; see docs/workstation.md.'
        bash -n "$env_file"
        [[ "$(systemctl show -p LoadState --value strata.service)" == loaded ]] || fail 'Install strata.service with the bench installer.'
        printf 'Found strata, service.env, and strata.service.\n'
        models="${XDG_DATA_HOME:-$HOME/.local/share}/strata/Strata-data/models"
        [[ -d "$models" ]] || fail 'Strata model directory missing; prepare the profile with strata launch.'
        fs_type=$(findmnt -n -o FSTYPE -T "$models") || fail 'Cannot identify the Strata model filesystem; check the mount with findmnt.'
        if [[ "$fs_type" == btrfs ]]; then
          attrs=$(lsattr -d -- "$models")
          [[ "${attrs%% *}" == *m* ]] || fail 'Btrfs model directory still allows compression; see docs/workstation.md for chattr +m.'
          printf 'Btrfs no-compression (m) set on the model directory.\n'
        else
          printf 'Model directory is not on Btrfs; skipped no-compression check.\n'
        fi
        ;;
      *) fail "Unsupported OS: $(uname -s)" ;;
    esac

# Measure end-to-end throughput (override MODEL or PORT in the environment)
[group('check')]
bench:
    scripts/bench.sh

# Measure streamed throughput against one running endpoint
[group('check')]
compare label port model runs="3":
    scripts/compare.py "$@"

# Run the OpenAI throughput and latency matrix
[group('check')]
bench-matrix *args:
    @scripts/bench_matrix.py "$@"

# Test OpenAI tool calling on a small code repair with a trusted model server
[group('check')]
pi-sanity *args:
    @scripts/pi_sanity.py "$@"
