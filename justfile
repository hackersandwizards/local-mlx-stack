# One model, one port, one MTPLX server.
export MODEL := "inkling-2-mini"
export REPO := "Youssofal/Inkling-2-Mini-MTPLX-Optimized-Speed"
export PORT := "8001"
SSD_CACHE_MAX := "20GB"
MODEL_DIR := env_var("HOME") + "/.mtplx/models/Youssofal--Inkling-2-Mini-MTPLX-Optimized-Speed"

[private]
default:
    @just --list

# Enable this clone's Git hooks
[group('setup')]
hooks:
    git config core.hooksPath .githooks

# Serve the model in the foreground on 127.0.0.1:{{PORT}}
[group('server')]
serve:
    mtplx quickstart       --model {{REPO}}       --model-id {{MODEL}}       --host 127.0.0.1       --port {{PORT}}       --ssd-session-cache-max-size {{SSD_CACHE_MAX}}       --no-stats-footer       --yes

# Download or update the model pack into ~/.mtplx/models
[group('model')]
pull:
    mkdir -p "$HOME/.mtplx/models" && touch "$HOME/.mtplx/models/.metadata_never_index"
    HF_HUB_DISABLE_XET=1 mtplx pull {{REPO}}

# Measure end-to-end decode throughput against :{{PORT}}
[group('check')]
bench:
    scripts/bench.sh

# Show MTPLX status, cached models, and what answers on :{{PORT}}
[group('server')]
status:
    @mtplx status
    @echo ""
    @mtplx models
    @echo ""
    @curl -sf "http://127.0.0.1:{{PORT}}/v1/models" | jq -r '.data[] | "serving: \(.id) (context \(.context_length))"' 2>/dev/null || echo "serving: (stopped)"

# Stop the MTPLX daemon on :{{PORT}}
[group('server')]
stop:
    mtplx stop --port {{PORT}}

# Check mtplx, llguidance, and the pulled pack's runtime contract
[group('check')]
doctor:
    #!/usr/bin/env bash
    set -euo pipefail
    command -v mtplx >/dev/null || { echo "✗ mtplx missing — run: mise install" >&2; exit 1; }
    echo "✓ $(mtplx --version | head -1)"
    MTPLX_PY=$(mtplx status 2>/dev/null | awk '/^python:/ {print $2}')
    if [[ -z "$MTPLX_PY" ]] || ! "$MTPLX_PY" -c 'import llguidance' 2>/dev/null; then
      echo '✗ llguidance missing — add extras = "server" to pypi:mtplx in ~/.config/mise/config.toml' >&2
      exit 1
    fi
    echo "✓ llguidance"
    if [[ ! -d "{{MODEL_DIR}}" ]]; then
      echo "✗ {{REPO}} not pulled — run: just pull" >&2
      exit 1
    fi
    verdict=$(mtplx inspect --json --no-strict-exit-code "{{MODEL_DIR}}")
    tier=$(jq -r '.compatibility.tier // "unknown"' <<<"$verdict")
    runtime=$(jq -r '.compatibility.runtime_compatibility // "unknown"' <<<"$verdict")
    if [[ "$tier" != "verified" || "$runtime" != "native" ]]; then
      echo "✗ contract check failed: tier=$tier runtime=$runtime" >&2
      exit 1
    fi
    echo "✓ {{MODEL}} ($tier/$runtime)"

# --- Contenders (2026-12-07): Qwen4-35B-A3B and Inkling 2 Mini with DFlash2 drafts ---
OMLX := "/Applications/oMLX.app/Contents/MacOS/omlx-cli"
QWEN4_PACK := "Youssofal--Qwen4-35B-A3B-MTPLX-Optimized-Speed"
QWEN4_DIR := env_var("HOME") + "/.mtplx/models/" + QWEN4_PACK

# Serve the local Qwen4 pack on MTPLX 3.1.0 at :8001, instead of Inkling
[group('contenders')]
serve-mtplx-qwen4:
    mtplx serve --model "{{QWEN4_DIR}}" --model-id qwen4-35b-a3b --host 127.0.0.1 --port {{PORT}} --ssd-session-cache-max-size {{SSD_CACHE_MAX}}

# Serve Qwen4-35B-A3B on Splash (DFlash2 draft chosen automatically) on :8002
[group('contenders')]
serve-splash-qwen4:
    splash serve --model unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M --served-model-name qwen4-35b-a3b --port 8002 --no-webui

# Serve Inkling 2 Mini on Splash (DFlash2 draft chosen automatically) on :8002
[group('contenders')]
serve-splash-inkling:
    splash serve --model unsloth/Inkling-2-Mini-GGUF:UD-Q4_K_M --served-model-name inkling-2-mini --port 8002 --no-webui

# Serve ~/.omlx/models headless on oMLX on :8003 (DFlash2 for Qwen4: just omlx-dflash first)
[group('contenders')]
serve-omlx:
    {{OMLX}} serve --model-dir "$HOME/.omlx/models" --port 8003 --headless

# Qwen4's processor code is byte-identical to Qwen/Qwen4-35B-A3B's own, hence trust_remote_code.
# Turn on DFlash2 for Qwen4 in oMLX's model settings, while oMLX is stopped
[group('contenders')]
omlx-dflash offload="true":
    jq --arg d "$HOME/.omlx/models/Qwen4-35B-A3B-Dflash2" --argjson o {{offload}} '.models["Qwen4-35B-A3B-oQ4e-mtp"] += {dflash_enabled: true, mtp_enabled: false, dflash_draft_model: $d, trust_remote_code: true, qwen4_ple_ssd_offload: $o}' "$HOME/.omlx/model_settings.json" > "$HOME/.omlx/model_settings.json.new" && mv "$HOME/.omlx/model_settings.json.new" "$HOME/.omlx/model_settings.json"

# Streamed tok/s for one running server, e.g. just compare splash-qwen4 8002 qwen4-35b-a3b
[group('check')]
compare label port model runs="3":
    scripts/compare.py {{label}} {{port}} {{model}} {{runs}}

# Run the cross-platform OpenAI throughput and latency matrix
[group('check')]
[positional-arguments]
bench-matrix *args:
    @scripts/bench_matrix.py "$@"

# Test OpenAI tool calling on a small code repair with a trusted model server
[group('check')]
[positional-arguments]
pi-sanity *args:
    @scripts/pi_sanity.py "$@"
