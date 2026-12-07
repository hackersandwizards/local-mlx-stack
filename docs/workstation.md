# Workstation plan (AMD, not yet delivered)

The same two models on the ordered desktop: AMD Ryzen 9 9950X3D, Radeon RX 9070 XT 16 GB (gfx1201, RDNA4), 64 GB
DDR5-5600, 2 TB NVMe, shipped with Windows 11 Home. Researched 2026-12-07; nothing here is measured on that machine yet.

## What carries over

- **Not the runtimes.** MTPLX, Splash and oMLX are Apple Silicon only (Metal / MLX).
- **The clients do.** pi runs natively on Windows
  ([pi Windows docs](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/windows.md)), and so does
  Zed ([Zed for Windows](https://zed.dev/blog/zed-for-windows-is-here)). Both also run on Linux.
- **The models do.** Qwen4-35B-A3B and Inkling 2 Mini have GGUF builds
  ([unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF),
  [unsloth/Inkling-2-Mini-GGUF](https://huggingface.co/unsloth/Inkling-2-Mini-GGUF)).

## Runtime

**[Strata](https://github.com/Niko1221/Strata)** (MIT), fallback **[llama.cpp](https://github.com/ggml-org/llama.cpp)**.

Strata ships an `rx9070` engine package for Windows and Linux that carries its own HIP runtime: only the AMD driver is
needed, no ROCm install ([AMD_HIP.md](https://github.com/Niko1221/Strata/blob/main/docs/AMD_HIP.md)). It keeps the MoE
experts that do not fit the 16 GB card in RAM with a GPU expert cache, and runs MTP (Qwen4) and DSpark / DFlash 2
(Inkling) speculative decoding. `strata connect pi` writes pi's provider config.

Qwen4 does not fit the card whole: the smallest 4-bit build (`UD-IQ4_XS`) is about 19 GiB, so part of the experts live
in RAM. Inkling fits whole in a ~14-15 GiB build.

## Linux or Windows: the open decision

|                                        |       Qwen4-35B-A3B decode | Source                                                                   |
| -------------------------------------- | -------------------------: | ------------------------------------------------------------------------ |
| Linux, Strata HIP, MTP, `UD-Q4_K_XL`   | 113 tok/s short, 147 agent | [Strata #8299](https://github.com/Niko1221/Strata/pull/8299), 2026-12-06 |
| Windows, Strata HIP, MTP, `UD-IQ4_XS`  |             64 tok/s short | [Strata #8101](https://github.com/Niko1221/Strata/pull/8101), 2026-12-05 |
| Windows, llama.cpp Vulkan, `UD-IQ4_XS` |                  ~24 tok/s | same report                                                              |

Other people's RX 9070 XT, one report each, not our machine. Inkling 2 Mini on Strata Linux: 63 tok/s at 4K
([#8299](https://github.com/Niko1221/Strata/pull/8299)).

Windows costs roughly half the Qwen4 speed: it withholds VRAM for the desktop, and Strata's Qwen4 engine hangs at start
on Windows RX 9070 XT ([#7967](https://github.com/Niko1221/Strata/issues/7967), open on 2026-12-07). Recommendation:
dual-boot Ubuntu LTS beside Windows and serve from Linux.

## Setup once it arrives

1. Decide Linux dual-boot or Windows only. For Linux: shrink the Windows partition, install Ubuntu LTS, keep the
   kernel's `amdgpu` driver. For Windows: install the current AMD Adrenalin driver.
2. Install Strata's terminal:
   - Linux:
     `curl -fsSL https://github.com/Niko1221/Strata/releases/latest/download/install.sh -o install.sh && sh install.sh`
   - Windows (PowerShell): `irm https://github.com/Niko1221/Strata/releases/latest/download/install.ps1 | iex`
3. `strata launch --plan`, then `strata launch` for Qwen4, then for Inkling 2 Mini. Read `strata launch --help` for the
   current family and model names before scripting it.
4. Install pi and Zed. `strata connect pi --check` sends one prompt and one tool call; then `--write`. Mirror the bench
   repo's `~/.pi/agent/settings.json` (local provider only) and the Zed `openai_compatible` block with the address
   Strata prints.
5. Measure with [`scripts/compare.py`](../scripts/compare.py) (`just compare <label> <port> <model>`) on the port Strata
   prints, both models, alternating, with the Mac's numbers beside them.
6. Only if Strata fails: llama.cpp's ROCm or Vulkan release build with MTP / DSpark speculative decoding and expert
   offload to RAM. Read its `--help` for the flags of that build.
