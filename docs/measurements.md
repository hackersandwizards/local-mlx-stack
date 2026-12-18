# Measurements

## Cross-host matrix: 2026-12-18/19

Splash led the MacBook code, thinking and parallel tests. The selected Strata configuration kept all experts in VRAM and had the shortest measured cold prefill time at ~119K across both hosts. These results apply to the hardware and loads below.

### MacBook Pro: Phase 1 and Stage 1

M3 Max, 64 GB, macOS 27.3. Throughput figures are in tok/s. Parallel throughput is aggregate; cold and warm times are in seconds.

| Runtime and model | Disk | Code greedy / sampled | Prose | Thinking | Parallel 1 / 2 / 4 | pi-sanity |
| --- | ---: | --- | ---: | ---: | --- | --- |
| **Splash 1.8.2**, Qwen4 `UD-Q4_K_M` + DFlash2, `--kv-format nvfp4 --strict-thinking auto`, 1M context | 34.8 GB | **184.7** (178–191) / **171.4** | **154.5** | **137.0** | **170.7 / 268.2 / 340.9** | 3/3, 0 parse errors |
| oMLX 0.8.7, Qwen4 + DFlash2 | 50 GB | 119.0 / 134.0 | — | 99.0 | — / — / 162.1 | 3/3 |
| MTPLX 3.1.0, Qwen4 | 38.3 GB | 114.9 / — | — | 102.6 | — / — / 114.4 | 3/3 |
| MTPLX 3.1.0, Inkling 2 Mini (dropped) | 17.2 GB | — | — | 57.3 | — / — / 88.0 | — |

| Runtime and model | Cold ~30K | Cold ~119K | Warm 119K hit |
| --- | --- | --- | --- |
| **Splash, Qwen4** | 26.5 s, 1,149 tok/s prefill | 123.4 s, 969 tok/s prefill, 87.0 tok/s decode | 3.25 s (0.39–6.11 s), 99.9 tok/s decode |
| oMLX, Qwen4 | — | 125.5 s, 951 tok/s prefill, 58.8 tok/s decode | 1.47 s |
| MTPLX, Qwen4 | — | 349 s, 343 tok/s prefill | SessionBank restart missed (322.5 s) |

- **Splash sustained:** 5 minutes, 77 runs, 121.3 → 131.5 tok/s (+8.4%), 0 thermal warnings and 0 swap growth.
- **Splash Stage 1** (`--persistent-cache --offline`): 5.56 s cold weight load. A 10,403-token prompt hit the persistent SSD cache in **0.114 s** immediately after a server restart (132 MB cache).
- **MTPLX, Inkling 2 Mini:** cold ~182.5K took 982 s (~186 tok/s).

### Workstation: Phase 2

Ryzen 9 9950X3D, 60 GiB RAM, RX 9070 XT 16 GB, CachyOS 7.3.9-2. Runs took place under live agent and test load. Throughput figures are in tok/s.

| Runtime and configuration | Code greedy / sampled | Prose | Thinking | Parallel 1 / 2 / 4 | pi-sanity |
| --- | --- | ---: | ---: | --- | --- |
| **Strata 0.2.34, Compact v2 + DFlash2, 1 slot, 262,144 context** | **174.4 / 140.2** | **171.9** | **141.1** | — | 1/1, 4 tool calls, 0 parse errors, 4.85 s |
| Strata 0.2.34, Compact v2 + DFlash2, 4 slots, 131K context | 111.0 / 95.7 | 110.4 | 103.1 | 120.1 / 142.6 / 156.9 | 3/3 |
| ExL3 / TabbyAPI, 3.65 bpw + DFlash2, 256K, 4 slots | 110.5 / 108.1 | 94.5 | 78.1 | — / — / 163.5 | 3/3 |

| Runtime and configuration | Cold ~30K | Cold ~119K | Warm 119K hit |
| --- | --- | --- | --- |
| **Strata, 1 slot** | **7.95–7.98 s**, 3,748–3,762 tok/s prefill, 129.5–152.5 tok/s decode (29,894 tokens) | **31.7–31.8 s**, 3,753–3,763 tok/s prefill, 143.7–147.3 tok/s decode (119,385 tokens) | **1.53–1.59 s**, 163.0–164.2 tok/s decode |
| Strata, 4 slots | — | 36.0 s, 3,318 tok/s prefill | 2.64 s |
| ExL3 / TabbyAPI | — | 49.7 s, 2,403 tok/s prefill | 0.50 s |

- **Strata, 1 slot (selected):** Long-8K (10,403 tokens) decoded at **173.7 tok/s**, with 0.063 s to first token. All 10,240/10,240 experts were in VRAM, with 1,052 MiB free. VRAM use was 15.47 GiB, host RAM peaked at 18.73 GiB, and disk usage was ~27 GB.
- **Strata, 4 slots:** Experts spilled to RAM (load1 27.4). The 3-minute sustained run went from 109.4 to 120.3 tok/s (+9.9%, 74 °C).
- **Strata without DFlash2**, 4 slots at 131K: Compact measured 62.0 tok/s decode and 2,755 tok/s prefill; Balanced measured 45.7 tok/s decode and 2,009 tok/s prefill.
- **ExL3 / TabbyAPI** (`ghcr.io/parth-thakre/exl3-rdna4:latest`): 85 s startup, 39.6 GB weights and a 23.6 GB image.
- **Radiance 2.10.1** (`stilldeadcode/radiance:2.10.1`, IQ2R V4): failed startup on the RX 9070 XT. No RDNA4 kernel was available for `u2`/`u3` trellis `moe_gemm_q_gated` weights.

## Historical reference

Earlier M3 Max runs used different models and loads and are not directly comparable. On 2026-11-24, Inkling 2 Mini on MTPLX 2.13.3 measured 61.1–66.8 tok/s end to end under ~200% foreign CPU. On 2026-11-20, Inkling 2 Mini on Ollama measured 25.4 and 28.0 tok/s in two quiet runs. On 2026-10-11, MTPLX 2.12.2 measured 27–28 tok/s for Qwen3.8 27B and 94–100 tok/s for Qwen3.6 35B in alternating runs.

See [Benchmark matrix](benchmark-matrix.md) for reproduction commands.
