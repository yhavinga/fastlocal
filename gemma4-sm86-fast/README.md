# gemma4-sm86-fast — Custom SM86 CUDA/Triton Kernels & `TP=2` NVLink Recipes for `Gemma-4-31B-it`

Non-invasive `PYTHONPATH` runtime kernel overlay (`nvcc -O3 -arch=sm_86`) and single-user (`N=1`) launcher for **`Gemma-4-31B-it`** (`Intel/gemma-4-31B-it-int4-AutoRound`) on **2× NVIDIA RTX 3090 (`sm_86`, 48 GB GDDR6X, NVLink `NV4`, `280 W`/card)**.

Supports both **`DFlash2-b16`** (`Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16`, 15-token parallel diffusion block drafter) and **Google's official multilingual `gemma-4-31B-it-assistant` (`MTP`)** on `vLLM 0.35.0rc1` (`ghcr.io/syv-ai/hyperqwen-qwen4:latest`).

---

## Highlights (`N=1`, 2× RTX 3090 `TP=2` NVLink @ 280 W/card)

- **168.3 – 180.9 tok/s** on `club-3090` Canonical Narrative (`T=0.0`, `CV = 0.02%`) and **164.4 – 168.7 tok/s** (`T=1.0`)
- **305.6 – 317.1 tok/s** on `club-3090` Canonical Code (`T=0.0`, `CV = 0.03%`) and **291.4 tok/s** (`T=1.0`)
- **306.1 – 328.6 tok/s** on Math with `thinking ON`, **257.9 – 283.4 tok/s** on Python code generation, **503.3 – 633.6 tok/s** on code edits
- **130.3 tok/s** on Dutch prose in `MODE=mtp` (`+76%` over `DFlash2-b16` on non-English prose, with **153K BF16 KV cache**)
- **1,618 tok/s** cold prefill at **78K context** (`48.2 s` vs `75.2 s` stock `TRITON_ATTN`, **-27.0 s**) and **152 ms** warm prefix-cache TTFT at 78K (`514K pf/s`)

> **Hardware transparency note:** Rig runs `2× RTX 3090` with a physical 4-slot NVLink (`NV4`) bridge at `280 W`/card and `gpu_unlock.ko` loaded (unlocking full FP16-accumulate Tensor Core rate on GA102). Single-stream `N=1` decode is memory-bandwidth-bound on GDDR6X (`9501 MHz` `P2`), while long-context prefill benefits from both NVLink and unlocked Tensor Cores.

![Gemma 4 31B IT Single-User Decode Speed Across All Tested Rigs](./gemma4-31b-benchmarks.png)

---

## Custom SM86 Kernel Suite (`custom_kernels/`)

Loaded automatically via `PYTHONPATH=/gemma4/custom_kernels` ([`sitecustomize.py`](./custom_kernels/sitecustomize.py) `MetaPathFinder`, zero overhead on non-vLLM processes, compile-cache-safe via `HQ_GEMMA4_CFG`):

| Kernel / Subsystem | Stock vLLM Bottleneck | Custom SM86 Implementation | Microbenchmark on RTX 3090 |
|---|---|---|---|
| **1. `gemma4_qkv_norm_rope`**<br>([`gemma4_sm86_ops.cu`](./custom_kernels/gemma4_sm86_ops.cu)) | 7 kernel launches + 3 `.contiguous()` copies per layer across 60 target + 5 DFlash2 + 4 MTP layers | 1 warp/head, `__shfl_xor_sync` (**0 shared memory, 0 barriers**), vectorized `bf16x4`/`bf16x8` loads + register RoPE (`D=256` SWA, `D=512` proportional RoPE, and `num_kv_heads=0` Q-only MTP) | SWA `D=256`: **680.5 → 49.0 µs (`13.9×`)**<br>Full `D=512`: **685.3 → 49.5 µs (`13.8×`)**<br>DFlash2: **564.8 → 49.2 µs (`11.5×`)**<br>MTP Q-only: **308.1 → 47.7 µs (`6.5×`)** |
| **2. Cross-layer `post_attn_pre_ff` & `post_ff_res_scale_next_norm`** | 6 separate RMSNorm / residual / `layer_scalar` launches per decoder layer | Templated for `D=5376` (`256` threads × `3 × bf16x8` in registers) and `D=1024` (`128` threads × `1 × bf16x8` for `Gemma4-MTP`), preserving exact pre-norm `aux_hidden_states` for DFlash2 | Chain 1: **271.8 → 48.3 µs (`5.6×`)**<br>Chain 2: **243.5 → 50.7 µs (`4.8×`)**<br>*(`torch.compile` diff = `0.0`)* |
| **3. SM86 Marlin `W4A16` DFlash2 + Dual-Precision `TP=2` `ParallelLMHead`** | `2.54 GB/card` BF16 DFlash2 reads + 2× `1.41 GB/card` BF16 262k `LMHead` + `8.4 MB` NVLink AllGather | Packs 20 DFlash2 projections *after* `_build_fused_kv_buffers()` into **Marlin W4A16 (`GS=32`)** (**frees 2.23 GiB/card**); **Marlin W4 + FlashInfer RadixTopK + 3.8 KB gather** for draft top-16; **INT8 `hq_w8a16` (`SPLIT_K=3`) + 4 KB gather + 1-CTA sparse softcap scatter** for target | BF16 head (`M=15`): **1,710 µs**<br>Draft W4 top-16: **533 µs (`3.21×`)**<br>Target W8 sparse: **1,041 µs (`1.64×`, `2,100×` less NVLink)** |
| **4. `Gemma4-MTP` `TP=2` INT8 Local-Argmax `LMHead`** | `use_ordered_embeddings=false` forced `268 MB` BF16 reads + `524 KB` NVLink AllGather on every MTP draft step | Exact **INT8 `hq_w8a16`** (`100%` top-1 match at `K=1024`) + `get_top_tokens` local argmax + **20-byte NVLink gather** while keeping the 18 L2-resident `1024`-dim projections in fast cuBLAS BF16 | MTP head (`M=1`): **318.9 → 176.3 µs (`1.81×`, `100%` top-1 exact)** |
| **5. Hybrid `FA2 SWA` + O(1) `64 MiB` CUDA Online-Softmax `cuBLAS` `HD=512` Prefill** | 10 `head_dim=512` layers forced all 60 layers onto `TRITON_ATTN`, and `HD=512` spilled registers (`42.6 s` of `75.2 s` 77K prefill) | Zero-copy native **FlashAttention-2** on the 50 `head_dim=256` SWA layers + fixed **`64 MiB` O(1)-VRAM** `[2, 2048, 4096]` `cuBLAS` BF16 BMMs with custom register-resident CUDA `online_softmax_4096_bf16_inplace` & rescale kernels on the 10 `HD=512` layers | SWA 4K@77K: **3.59 → 0.96 ms (`3.7–4.0×`)**<br>HD=512 4K@40K: **222.8 → 96.6 ms (`2.31×`, `0.00000` diff, `72.4 MiB` scratch)** |
| **6. SM86 Triton `hq_sampler` `V=262,144` Fix** | Upstream `hq_sampler.py` asserted `V < (1 << 18)`, crashing on Gemma-4's exact `262,144 == 2^18` vocab whenever `top_k ≤ 32` is sent | Raises `IDX_BITS` from `18` to `19` (`32 + 19 = 51 < 63` `int64` positive bits), keeping the fast 2-pass SM86 Triton `top_k + top_p` sampler active for Gemma-4 | **100% exact** up to token `262,143`, single `~0.5 MiB/row` logit read |

---

## `club-3090` Full Suite Validation (`scripts/report.sh --full` — **6/6 PASS, Exit 0**)

Full redacted triage & benchmark reports generated by `noonghunna/club-3090` (`scripts/report.sh --full`: `verify-full.sh` + `verify-stress.sh` + `soak-test.sh` + `bench.sh` + `bench-agentic.sh` + `concurrency-probe.sh`, zero failures, zero advisories):

| Metric (`club-3090` Harness @ `280 W`/card) | Shipped `club-3090` `vllm/gemma-31b-dual` | **`MODE=dflash` ([Full Report](./club3090_reports/club3090-report-dflash-full.md))** | **`MODE=mtp` ([Full Report](./club3090_reports/club3090-report-mtp-full.md))** |
|---|---:|---:|---:|
| **`report.sh --full` Verdict** | — | **6/6 `PASS` (exit `0`)** | **6/6 `PASS` (exit `0`)** |
| **`bench.sh` Narrative Decode TPS** (`n=5`, `T=0.6, top_p=0.95, top_k=20`) | `52.9 tok/s` | **`166.26 tok/s`** (`max 169.96`, `CV=2.1%`, `31 ms` TTFT) | **`166.38 tok/s`** (`max 174.69`, `CV=5.2%`) |
| **`bench.sh` Code Decode TPS** (`n=5`, `T=0.6, top_p=0.95, top_k=20`) | `71.1 tok/s` | **`288.13 tok/s`** (`max 306.37`, `CV=5.2%`, `33 ms` TTFT) | **`235.57 tok/s`** (`max 246.27`, `CV=3.4%`, `36 ms` TTFT) |
| **`bench.sh` Warm Prefill-10K** (`~10K` cache-busted tok) | — | **`2,414 – 2,437 tok/s`** (`3.96 s` TTFT) | **`2,380 – 2,382 tok/s`** (`4.20 s` TTFT) |
| **`bench.sh` Prefill-90K** (`86,665` cache-busted tok) | — | **`1,505.5 tok/s`** (`57.6 s`, `0 MiB` VRAM leak) | **`1,449.0 tok/s`** (`59.8 s`, `0 MiB` VRAM leak) |
| **`verify-stress.sh` Ceiling Needle Recall** | `32K` (`MML=32768`) | **`97,761 tok`** (`MML=106496`, `Δ 0 MB`, `1,235 MB` free) | **`120,356 tok`** (`MML=131072`, `Δ 0 MB`, `1,417 MB` free) |
| **`soak-test.sh` (`5×5` continuous)** | — | **`100.0%` retention**, `0` errors, `0 MiB` growth | **`100.0%` retention** (`210.2` p50 TPS), `0` errors, `0 MiB` growth |

---

## End-to-End Benchmarks (`N=1`, [`bench_gemma4.py`](./bench_gemma4.py), raw JSONs in [`bench_results/`](./bench_results))

| Arm / Configuration | Step Time | BF16 KV Pool | Canonical Narr `T=0` / `T=1` | Canonical Code `T=0` / `T=1` | Prose NL (`T=0`) | Math (`think`) | Code Edit | 77K Cold / Warm TTFT |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Arm 1A:** `ik_llama.cpp -sm graph` (`Q4_K_M`) | 21.7 ms | 16K (`q8_0`) | 45.2 / 45.1 | 45.3 / 45.3 | 46.0 | 46.1 | 43.8 | — |
| **Arm 2:** `vLLM 0.35` `TP=2` NVLink (no spec) | 14.7 ms | 79K | 67.1 / 66.1 | 67.3 / 66.4 | 68.0 | 67.6 | 64.6 | — |
| **Arm 3:** `vLLM` + Stock Google MTP (`n=4`) | 18.4 ms | 75K | 164.8 / 154.3 | 213.0 / 203.0 | 126.6 | 228.1 | 255.8 | — |
| **Arm 4:** `vLLM` + Stock BF16 `DFlash2-b16` (`n=15`) | 23.5 ms | 50K | 128.4 / 116.8 | 283.0 / 232.7 | 56.2 | 259.5 | 534.3 | — |
| **Arm 5A:** `DFlash2-b16` (`n=15`) + **Custom SM86 Kernels** | 18.7 ms | 107K | 169.9 / 152.7 | **317.1** / 276.9 | 66.9 | **328.6** | **633.6** | — |
| **Arm 5B:** `DFlash2-b16` + **Custom + `ADAPT`/`LOOKUP`** | 17.1–18.7 ms | 106K | **180.9** / **164.4** | 313.3 / 274.6 | 74.0 | 295.1 | 496.3 | `75.2 s` / `269 ms` |
| **Arm 5C:** `DFlash2-b16` + **Custom + `FA2` + `cuBLAS512`** | 18.0 ms | **117K** | **168.3** / 145.2 | **305.6** / **291.4** | 70.2 | **306.1** | **503.3** | **`48.2 s` / `152 ms`** |
| **Arm 6:** **Google MTP + Custom + `FA2` + `ADAPT`/`LOOKUP`** | 16.4–18.0 ms | **153K** | **165.0** / **168.7** | **245.5** / **226.7** | **130.3** | **277.0** | **418.2** | *(`196 ms` warm, `97.9` dec)* |

---

## Quick Start

```bash
# 1. Run standalone numerical & CUDA Graph verification + microbenchmarks inside container
docker run --rm --gpus '"device=0"' \
  -v "$PWD":/gemma4:ro \
  -e PYTHONPATH=/gemma4/custom_kernels \
  --entrypoint python3 ghcr.io/syv-ai/hyperqwen-qwen4:latest \
  /gemma4/custom_kernels/test_kernels.py

# 2. Launch TP=2 NVLink production server (:8030)
MODE=dflash ./run-gemma4-fast.sh        # Default: DFlash2-b16 + Custom SM86 Kernels
MODE=mtp    ./run-gemma4-fast.sh        # Multilingual / Dutch: Google MTP + Custom SM86 Kernels
VISION=1 MML=65536 ./run-gemma4-fast.sh # Multimodal vision enabled
```

## License

Apache-2.0
