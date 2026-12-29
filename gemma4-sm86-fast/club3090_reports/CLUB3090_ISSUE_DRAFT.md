# Suggested Title

`[bench] Gemma 4 31B IT (AutoRound INT4) · 2× RTX 3090 NVLink (280W) · vLLM 0.35 + DFlash2 & Google MTP + SM86 CUDA overlay: 166/288 TPS (98K recall) & 166/236 TPS (120K recall), 6/6 PASS`

---

### Rig + bench report — paste contents of `bash scripts/report.sh --full` (or `--bench` if you couldn't run the full chain)

Two complete `bash scripts/report.sh --full` passes (**6/6 stages `PASS`, exit code `0`, 0 advisories**) on **2× RTX 3090 (`TP=2`, `NV4` NVLink, `280 W`/card)** for **`Intel/gemma-4-31B-it-int4-AutoRound`** running on `vLLM 0.35.0rc1` (`ghcr.io/syv-ai/hyperqwen-qwen4`) with an Apache-2.0 runtime SM86 C++/CUDA & Triton kernel overlay ([`yhavinga/fastlocal/gemma4-sm86-fast`](https://github.com/yhavinga/fastlocal/tree/main/gemma4-sm86-fast)):

1. **`MODE=dflash` (`MML=106496`, `Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16`):** **`166.26` narrative / `288.13` code decode TPS** (`max 169.96 / 306.37`), **`2,437 / 1,505.5 tok/s`** 10K/90K prefill, **`97,761`-token** ceiling needle recall (`Δ 0 MB` VRAM, `1,235 MB` free), **`100.0%`** soak retention.
2. **`MODE=mtp` (`MML=131072`, `google/gemma-4-31B-it-assistant`):** **`166.38` narrative / `235.57` code decode TPS** (`max 174.69 / 246.27`), **`2,382 / 1,449.0 tok/s`** 10K/90K prefill, **`120,356`-token** ceiling needle recall (`Δ 0 MB` VRAM, `1,417 MB` free), **`100.0%`** soak retention (`210.18` p50 TPS).

Because each `report.sh --full` output is ~103.5 KB (above GitHub's 65,536-character issue body limit), both full, unedited redacted reports are hosted in-repo (and attached to this issue):
- **Full `MODE=dflash` report (`103,682` chars, exit `0`):** [`club3090-report-dflash-full.md`](https://github.com/yhavinga/fastlocal/blob/main/gemma4-sm86-fast/club3090_reports/club3090-report-dflash-full.md)
- **Full `MODE=mtp` report (`103,340` chars, exit `0`):** [`club3090-report-mtp-full.md`](https://github.com/yhavinga/fastlocal/blob/main/gemma4-sm86-fast/club3090_reports/club3090-report-mtp-full.md)

---

#### Hardware & Config Disclosure (comparability notes)

- **Host:** Bare-metal `ASUS WS Z390 PRO` · `Intel Core i5-9500` (6C/6T) · `31 GiB` DDR4 (`35.9 GB/s` STREAM Triad) · Ubuntu `22.04.5` (`5.15.0-191-generic`).
- **GPUs:** `2× MSI GeForce RTX 3090` (`24,576 MiB`, VBIOS `94.02.42.00.F5` / `.F4`, driver `595.99.02`, CUDA `13.2`), PCIe Gen3 `x16 + x16`.
- **Interconnect:** Physical 4-slot **NVLink bridge (`NV4`, `4 × 14.062 GB/s`/direction)**, `topo -p2p rw OK`, vLLM custom all-reduce **`ENGAGED`**.
- **Power cap:** **`280.00 W`/card** (`66%` of `420 W` VBIOS default). Single-stream `N=1` decode draws `~180–250 W`/card (below cap, `P2` `9501 MHz` GDDR6X); `M=4096` long-context prefill hits the `280 W` cap.
- **Kernel module disclosure (`gpu_unlock.ko`):** `gpu_unlock.ko` is loaded on this host (unlocking full FP16-accumulate Tensor Core rate on GA102). Single-stream `N=1` decode (`--max-num-seqs 1`) is GDDR6X memory-bandwidth and kernel-launch-latency bound, whereas **10K / 90K chunked prefill (`M=4096` GEMMs) materially benefits from `gpu_unlock.ko` + NVLink** — treat the prefill figures accordingly when comparing against stock-driver rigs.
- **Serving scope:** Both `--full` passes ran with `--max-num-seqs 1`, `--gpu-memory-utilization 0.90`, `BF16` KV cache, and `--language-model-only` (`VISION=0`, so `verify-full.sh` `[11/11]` skips cleanly; multimodal `VISION=1` works with the same overlay at reduced `MML`, e.g. `65536`).

#### Pinned Versions

- **`club-3090` harness:** `135f769` (`master`, 2026-12-28)
- **Engine image:** `ghcr.io/syv-ai/hyperqwen-qwen4@sha256:e67f689b904fe730b16a98494c937b72ae4955b19809f0262994509ed923f9d7` (`vLLM v0.35.0rc1.dev241+g3a3294feb`)
- **Target weights:** `Intel/gemma-4-31B-it-int4-AutoRound` (`a428c96a57976947b0f12735f0cf5fcae69019ad`)
- **Drafters:** `Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16` (`MODE=dflash`) · `google/gemma-4-31B-it-assistant` (`MODE=mtp`)
- **SM86 kernel overlay & launcher:** [`yhavinga/fastlocal` (`gemma4-sm86-fast`)](https://github.com/yhavinga/fastlocal/tree/main/gemma4-sm86-fast) (`PYTHONPATH=/gemma4/custom_kernels`)

---

#### Summary Table (`report.sh --full` @ `280 W`/card vs existing `club-3090` Gemma-4-31B rows)

| Metric (`club-3090` canonical harness) | `vllm/gemma-31b-dual` (`2×3090`, v0.24, no spec) | `vllm/gemma-31b-multi-google-qat-w4a16` (`4×3090`, v0.25.1, MTP `n=2`) | **This rig: `MODE=dflash` (`2×3090` NVLink, 106K)** | **This rig: `MODE=mtp` (`2×3090` NVLink, 131K)** |
|---|---:|---:|---:|---:|
| **`report.sh --full` verdict** | — | — | **6/6 `PASS` (exit `0`)** | **6/6 `PASS` (exit `0`)** |
| **BF16 KV pool allocated** | 224K | 262K (`TP=4`) | **`106,879 tok`** (`1.00×` @ `106,496`) | **`140,863 tok`** (`1.07×` @ `131,072`) |
| **Peak VRAM (`GPU0 / GPU1`)** | — | — | `22,891 / 22,868 MiB` (`0 MiB` leak) | `22,709 / 22,686 MiB` (`0 MiB` leak) |
| **`bench.sh` Narrative `decode_TPS`** (`n=5`) | ~59 (`52.9`) | `80.61` | **`166.26`** (`CV=2.1%`, `160.8–170.0`) | **`166.38`** (`CV=5.2%`, `151.9–174.7`) |
| **`bench.sh` Narrative `wall_TPS` / `TTFT`** | — | — | `165.41` / `31 ms` | `161.79` / `32–35 ms` *(1 cold `787 ms`)* |
| **`bench.sh` Code `decode_TPS`** (`n=5`) | `71.1` | `92.34` | **`288.13`** (`CV=5.2%`, `275.5–306.4`) | **`235.57`** (`CV=3.4%`, `225.6–246.3`) |
| **`bench.sh` Code `wall_TPS` / `TTFT`** | — | — | `284.74` / `33 ms` | `233.10` / `36 ms` |
| **`bench.sh` Prefill-10K** (cache-busted) | — | `981 tok/s` | **`2,414–2,437 tok/s`** *(warm; `1,347` cold 1st)* | **`2,380–2,382 tok/s`** *(warm; `1,380` cold 1st)* |
| **`bench.sh` Prefill-90K** (`86,665` tok) | — | `692 tok/s` | **`1,505.5 tok/s`** (`57.6 s`) | **`1,449.0 tok/s`** (`59.8 s`) |
| **`verify-full.sh` `[4/6/7/10]`** | tools OK | tools + MTP `n=2` OK | **tools + streamed tools + thinking + `AL=4.96` PASS** | **tools + streamed tools + thinking + `AL=5.95` PASS** |
| **`verify-stress.sh` ceiling ladder** | — | `257,544 tok` (`TP=4`) | **`97,761 tok`** (`1,466 t/s`, `1,235 MB` free, `Δ 0 MB`) | **`120,356 tok`** (`1,263 t/s`, `1,417 MB` free, `Δ 0 MB`) |
| **`soak-test.sh` (`5×5` continuous)** | — | `100/100` clean | **`25/25` clean, `100.0%` retention, `0 MiB` growth** | **`25/25` clean, `100.0%` retention (`210.2` p50), `0 MiB` growth** |
| **`concurrency-probe.sh` (`N=1`)** | — | — | **`PASS`** (`153.8 tok/s` steady, `1,733 tok/s` pf) | **`PASS`** (`179.9 tok/s` steady, `1,730 tok/s` pf) |

---

#### Verbatim Check Summaries & `bench.sh` Excerpts

<details><summary><b>1. MODE=dflash (MML=106496) — Check summary + bench.sh + verify-stress.sh</b></summary>

```markdown
## Check summary

| Stage | Exit | Verdict | Detail |
|---|---:|---|---|
| verify-full.sh | 0 | PASS | — |
| verify-stress.sh | 0 | PASS | — |
| soak-test.sh | 0 | PASS | — |
| bench.sh | 0 | PASS | — |
| bench-agentic.sh | 0 | PASS | — |
| concurrency-probe.sh | 0 | PASS | — |

**Overall: PASS** — every stage that ran passed. `report.sh` exits 0.
```

```text
[bench] sampler: temperature=0.6  top_p=0.95  top_k=20  min_p=0.0
=== summary [narrative] (n=5) ===
  wall_TPS       mean= 165.41   std=  3.44   CV= 2.1%   min=160.12   max=169.20
  decode_TPS     mean= 166.26   std=  3.51   CV= 2.1%   min=160.77   max=169.96
  TTFT          mean=    31ms  std=    4ms  min=26ms  max=34ms
  n-usable      5/5

=== summary [code] (n=5) ===
  wall_TPS       mean= 284.74   std= 14.24   CV= 5.0%   min=273.04   max=302.16
  decode_TPS     mean= 288.13   std= 15.01   CV= 5.2%   min=275.45   max=306.37
  TTFT          mean=    33ms  std=    6ms  min=26ms  max=38ms
  n-usable      5/5

[bench] prefill-10k run 1/3: 9646 prompt tok, 1346.8 prefill tok/s, ttft 7162ms
[bench] prefill-10k run 2/3: 9646 prompt tok, 2436.8 prefill tok/s, ttft 3959ms
[bench] prefill-10k run 3/3: 10003 prompt tok, 2414.2 prefill tok/s, ttft 4143ms
[bench] prefill-90k run 1/1: 86665 prompt tok, 1505.5 prefill tok/s, ttft 57566ms

========== CAPTURE: VRAM ==========
  idle=45759 MiB  peak=45759 MiB  post=45759 MiB
  leak delta (post - idle) = 0 MiB  (GPU0 22891 MiB · GPU1 22868 MiB)

========== CAPTURE: DRAFT ACCEPTANCE ==========
  fired=57 last=0.077 mean=0.423 min=0.032 max=0.871 accepted=12467 drafted=27541 accept_len_mean=3.726 accept_len_max=7.730

=== Interconnect (three layers) ===
  verdict  : ✓ interconnect: NVLink engaged (custom all-reduce ON)

[verify-stress 8/8] Context ceiling ladder (n_ctx=106496):
  ✓ rung 1/2: target=95K  actual=94K tok (89%)  recalled 'sapphire otter 32'    prefill=1474.0 t/s (64s)  VRAM_free=1235MB
  ✓ rung 2/2: target=97K  actual=97K tok (91%)  recalled 'silver platypus 22'   prefill=1466.4 t/s (67s)  VRAM_free=1235MB
  ✓ ceiling ladder: all 2 rungs passed — fillable to 97761 tok (VRAM: 1235 → 1235 MB, Δ -0 MB, threshold=1024 MB)
```

</details>

<details><summary><b>2. MODE=mtp (MML=131072) — Check summary + bench.sh + verify-stress.sh</b></summary>

```markdown
## Check summary

| Stage | Exit | Verdict | Detail |
|---|---:|---|---|
| verify-full.sh | 0 | PASS | — |
| verify-stress.sh | 0 | PASS | — |
| soak-test.sh | 0 | PASS | — |
| bench.sh | 0 | PASS | — |
| bench-agentic.sh | 0 | PASS | — |
| concurrency-probe.sh | 0 | PASS | — |

**Overall: PASS** — every stage that ran passed. `report.sh` exits 0.
```

```text
[bench] sampler: temperature=0.6  top_p=0.95  top_k=20  min_p=0.0
=== summary [narrative] (n=5) ===
  wall_TPS       mean= 161.79   std= 11.75   CV= 7.3%   min=147.50   max=173.90
  decode_TPS     mean= 166.38   std=  8.63   CV= 5.2%   min=151.85   max=174.69
  TTFT          mean=   183ms  std=  338ms  min=26ms  max=787ms
  n-usable      5/5

=== summary [code] (n=5) ===
  wall_TPS       mean= 233.10   std=  7.79   CV= 3.3%   min=223.22   max=243.47
  decode_TPS     mean= 235.57   std=  7.91   CV= 3.4%   min=225.58   max=246.27
  TTFT          mean=    36ms  std=    5ms  min=26ms  max=39ms
  n-usable      5/5

[bench] prefill-10k run 1/3: 10367 prompt tok, 1379.7 prefill tok/s, ttft 7514ms
[bench] prefill-10k run 2/3: 9997 prompt tok, 2380.1 prefill tok/s, ttft 4200ms
[bench] prefill-10k run 3/3: 9997 prompt tok, 2382.2 prefill tok/s, ttft 4197ms
[bench] prefill-90k run 1/1: 86665 prompt tok, 1449.0 prefill tok/s, ttft 59812ms

========== CAPTURE: VRAM ==========
  idle=45395 MiB  peak=45395 MiB  post=45395 MiB
  leak delta (post - idle) = 0 MiB  (GPU0 22709 MiB · GPU1 22686 MiB)

========== CAPTURE: DRAFT ACCEPTANCE ==========
  fired=58 last=0.333 mean=0.497 min=0.310 max=0.807 accepted=12478 drafted=24626 accept_len_mean=3.940 accept_len_max=13.170

=== Interconnect (three layers) ===
  verdict  : ✓ interconnect: NVLink engaged (custom all-reduce ON)

[verify-stress 8/8] Context ceiling ladder (n_ctx=131072):
  ✓ rung 1/2: target=95K   actual=94K tok (72%)   recalled 'sapphire chinchilla 14'  prefill=1409.8 t/s (67s)  VRAM_free=1417MB
  ✓ rung 2/2: target=120K  actual=120K tok (91%)  recalled 'sapphire narwhal 33'     prefill=1263.1 t/s (95s)  VRAM_free=1417MB
  ✓ ceiling ladder: all 2 rungs passed — fillable to 120356 tok (VRAM: 1417 → 1417 MB, Δ -0 MB, threshold=1024 MB)
```

</details>

---

### Soak-continuous verdict

`PASS — clean (no errors, 0 silent-empty turns, <200 MiB VRAM growth)`

---

### Soak-continuous summary excerpt (optional — paste the `[soak]` block if not in main report)

Both `report.sh --full` passes ran `SOAK_MODE=continuous` (`5` sessions × `5` turns = `25` turns):

| Soak Metric (`5×5` continuous) | `MODE=dflash` (`MML=106496`) | `MODE=mtp` (`MML=131072`) |
|---|---:|---:|
| Sessions / Turns / Request errors | `5` / `25` / **`0`** | `5` / `25` / **`0`** |
| Silent-empty turns (`HTTP 200` + `0` tok) | **`0 / 25 (0.0%)`** | **`0 / 25 (0.0%)`** |
| Max VRAM / Max growth / Oscillation | `45,759 MiB` / **`0 MiB`** / **`0 MiB`** | `45,395 MiB` / **`0 MiB`** / **`0 MiB`** |
| `p50` / `p95` decode TPS (`prom-tpot`) | `138.41` / **`307.01`** | **`210.18`** / `279.63` |
| First-5 vs Last-5 median TPS (**Retention**) | `138.41` → `138.41` (**`100.0%`**) | `210.18` → `210.18` (**`100.0%`**) |
| `p50` / `p95` TTFT | `156 ms` / `4,318 ms` (`1.00x`) | `103 ms` / `4,361 ms` (`1.00x`) |

---

### Notes (optional)

#### 1. Controlled Ablation on the Same Rig (Engine vs Drafter vs SM86 Kernel Overlay)

To isolate how much comes from **stock `vLLM 0.35` (`hyperqwen-qwen4`) + speculative decoding** versus our **custom SM86 C++/CUDA & Triton overlay** (`PYTHONPATH=/gemma4/custom_kernels`, `GEMMA4_FAST=1`), we ran a controlled single-rig ablation (`N=1`, same `280 W` cap, same `Intel/gemma-4-31B-it-int4-AutoRound` weights; raw JSONs in [`bench_results/`](https://github.com/yhavinga/fastlocal/tree/main/gemma4-sm86-fast/bench_results)):

| Arm (same `2× 3090` NVLink rig @ `280 W`) | BF16 KV Pool (`UTIL=0.92`) | Canonical Narr (`T=0`) | Canonical Code (`T=0`) | Dutch Prose (`T=0`) | Math (`thinking ON`) | 78K Cold Prefill / Warm TTFT |
|---|---:|---:|---:|---:|---:|---:|
| **1.** `ik_llama.cpp -sm graph` (`Q4_K_M`, `q8_0` KV) | 16K | `45.2` | `45.3` | `46.0` | `46.1` | — |
| **2.** Stock `vLLM 0.35` `TP=2` (no drafter) | 79K | `67.1` | `67.3` | `68.0` | `67.6` | — |
| **3.** Stock `vLLM 0.35` + **Google MTP (`n=4`, no overlay)** | 75K | **`164.8`** | **`213.0`** | `126.6` | `228.1` | — |
| **4.** Stock `vLLM 0.35` + **BF16 `DFlash2-b16` (`n=15`, no overlay)** | 50K | `128.4` | `283.0` | `56.2` | `259.5` | — |
| **5.** `DFlash2-b16` + **Custom SM86 Overlay (`MODE=dflash`)** | **117K** *(107K @ `0.90`)* | **`168.3–180.9`** | **`305.6–317.1`** | `70.2–74.0` | **`306.1–328.6`** | **`48.2 s` (`1,618 t/s`) / `152 ms`** *(vs `75.2 s` / `269 ms` stock `TRITON_ATTN`)* |
| **6.** Google MTP + **Custom SM86 Overlay (`MODE=mtp`)** | **153K** *(141K @ `0.90`)* | **`165.0`** | **`245.5`** | **`130.3`** | **`277.0`** | `196 ms` warm TTFT |

**Two practical takeaways from the ablation:**
1. **Even without any custom overlay (Arm 3), `TP=2` Google MTP on modern vLLM (`#41745` + `#45588`) is completely viable again on 2× 3090** (`165 / 213 tok/s` vs `~59 tok/s` on `vllm/gemma-31b-dual` v0.24.0 where MTP had to be turned off for tool-calling), and `DFlash2` vs `Google MTP` is a clean workload split: **`DFlash2` wins on English code/math (`~288–317 tok/s`)**, whereas **Google's official `MTP` wins on non-English prose (`130.3 vs 70.2 tok/s` on Dutch) and context capacity (`131K` vs `106K` BF16 KV)**.
2. **What the SM86 custom overlay ([`custom_kernels/`](https://github.com/yhavinga/fastlocal/tree/main/gemma4-sm86-fast/custom_kernels)) adds on top:**
   - **VRAM & `DFlash2` step latency (`23.5 ms → 18.0 ms`, KV pool `50K → 117K`):** Stock `DFlash2-b16` loads unquantized in BF16 (`2.54 GB/card` read every draft step) and hits the unquantized BF16 `262,144 × 5,376` `ParallelLMHead` twice per step (`8.4 MB` NVLink AllGather). The overlay packs `DFlash2`'s 20 projections post-`_build_fused_kv_buffers()` into **SM86 Marlin W4A16 (`GS=32`)** (freeing `2.23 GiB/card`), uses a **Marlin-W4 + FlashInfer RadixTopK + 3.8 KB gather** draft head and an **INT8 `hq_w8a16` + 4 KB gather + 1-CTA sparse softcap** target head (plus an exact INT8 local-argmax + 20-byte gather head for `Gemma4-MTP`).
   - **Warp-shuffle SM86 CUDA norm/RoPE fusions ([`gemma4_sm86_ops.cu`](https://github.com/yhavinga/fastlocal/blob/main/gemma4-sm86-fast/custom_kernels/gemma4_sm86_ops.cu)):** Replaces 7 QKV-norm/RoPE launches + 3 `.contiguous()` copies per layer (`680 µs → 49 µs`) and 6 cross-layer RMSNorm/residual/`layer_scalar` launches (`D=5376` & `D=1024`) across all 60 target + 5 DFlash2 + 4 MTP layers.
   - **Long-context prefill (`75.2 s → 48.2 s` at 78K, `0 MiB` growth up to `120K`):** Gemma-4's 10 `head_dim=512` full-attention layers force vLLM to fall back from FlashAttention to `TRITON_ATTN` on *all 60* layers, and `TRITON_ATTN` spills registers at `HEAD_DIM=512`. The overlay dispatches the 50 `head_dim=256` SWA layers zero-copy to native C++ **`flash_attn_varlen_func` (FA2)** (`3.7–4.0×` faster, FULL CUDA Graph safe) and runs the 10 `head_dim=512` full-attention layers during long prefill through a fixed **`64 MiB` O(1)-VRAM** `[2, 2048, 4096]` `cuBLAS` BF16 BMM + custom CUDA online-softmax loop (`2.31×` faster, `0.00000` max diff).

#### 2. Upstream Bug Found via `bench.sh` (`top_k=20`)

Running `bench.sh` (`temperature=0.6, top_p=0.95, top_k=20`) surfaced an off-by-one assertion in `ghcr.io/syv-ai/hyperqwen-qwen4`'s `vllm/v1/worker/gpu/sample/hq_sampler.py`:
- `hq_sampler.py` defines `IDX_BITS = 18` and asserts `assert V < (1 << IDX_BITS)` (`V < 262,144`), which holds for Qwen4 (`V = 248,320`) but crashes with `AssertionError` on **Gemma-4 (`V = 262,144 == 1 << 18`)** whenever a request sends `0 < top_k <= 32`.
- Raising `hq_sampler.IDX_BITS = 19` (`32 + 19 = 51 < 63` positive `int64` bits in `_keys_top_kernel` / `_pick_kernel`) fixes `V = 262,144` completely while keeping the fast 2-pass SM86 Triton `top_k + top_p` sampler active.

#### 3. Upstream Attribution

- **`syv-ai` (`ghcr.io/syv-ai/hyperqwen-qwen4`)**: vLLM `0.35.0rc1` engine build, `hq_w8a16` / `hq_w4_marlin` quant ops, `hq_sampler` SM86 Triton top-k/top-p sampler, and `HQ_SPEC_ADAPT` / `HQ_SPEC_LOOKUP` speculative decoding runtime.
- **Intel (`Intel/gemma-4-31B-it-int4-AutoRound`)**, **Google (`google/gemma-4-31B-it-assistant` & canonical Gemma-4 template)**, and **Ashlyn4202025 (`gemma-4-31B-it-speculator.dflash2-b16`)** for the target and drafter checkpoints.
- **vLLM maintainers** (`#41745` Gemma-4 MTP, `#45588` ParserEngine streaming tool-call fix), **Dao-AILab (`flash-attn` FA2)**, and **FlashInfer (`radix_topk`)**.

#### 4. Follow-up PR?

Happy to have these land simply as `BENCHMARKS` cross-rig rows, or to follow up with a focused PR under `models/gemma-4-31b/` (e.g. reviving `TP=2` MTP / adding a `DFlash2` compose and/or an opt-in SM86 patch overlay, depending on which engine image pin you prefer for Gemma-4). Let me know what shape is most useful!
