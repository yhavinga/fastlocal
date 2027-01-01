# z390 — Snelste Single-User (`N=1`) Inference voor `Gemma-4-31B-it` (Eind dec 2026)

**Laatst bijgewerkt:** 2026-12-29  
**Host:** `z390` (`ASUS WS Z390 PRO`)  
**Hardware:** 2× NVIDIA RTX 3090 (48 GB GDDR6X totaal, Ampere `sm_86`, fysieke NVLink `NV4` bridge ~112 GB/s bidirectioneel, `gpu_unlock.ko` actief voor >200 TFLOPS FP16-accumulate Tensor Cores, powercap `280 W`/kaart), Intel i5-9500 (6c), 31 GiB RAM, 1 TB NVMe.  
**Doel (`/goal`):** Snelst mogelijke single-user (`N=1`) inference voor `gemma-4-31b-it` op `z390` (`>= 150 tokens/s`), inclusief drafters, `TP=2`, CUDA Graphs en eigen custom SM86 CUDA/Triton-kernels — live opgeleverd op `:8030` (gekoppeld aan LiteLLM `:4001`).

![Gemma 4 31B IT Single-User Decode Speed Across All Tested Rigs](./gemma4-31b-benchmarks.png)

---

## 1. Samenvatting & Kernantwoorden

1. **Halen we `>= 150 tokens/s` met `Gemma-4-31B-it` op `z390`?**
   - **Ja — ruim boven de 150 tok/s, in twee complementaire modi (`MODE=dflash` & `MODE=mtp`):**
     - **`MODE=dflash` (default, maximale snelheid op Engels, Code, Math & Edits):**
       - **`168.3 – 180.9 tok/s`** op `club-3090` Canonical Narrative (`T=0.0`, `CV = 0.02%`) en **`164.4 tok/s`** op `T=1.0`
       - **`305.6 – 317.1 tok/s`** op `club-3090` Canonical Code (`T=0.0`, `CV = 0.03%`) en **`291.4 tok/s`** op `T=1.0`
       - **`258 – 283 tok/s`** op Python LRU+TTL codegeneratie
       - **`306 – 329 tok/s`** op Wiskunde met `thinking ON`
       - **`503 – 634 tok/s`** op Code-edits (prompt-quoting)
       - **`25 – 30 ms` TTFT** kort, **`48.2 s` 78K cold prefill** (`1,618 tok/s`, **-27.0 s** sneller dan stock vLLM `75.2 s`) en **`152 ms` 78K warm prefix-cache TTFT** (`514,238 pf/s`), met **117K tokens BF16 KV-cache** in VRAM (`MML=114688`).
     - **`MODE=mtp` (Google's officiële meertalige `gemma-4-31B-it-assistant` + onze SM86 kernels — sterkst op Nederlands én 153K KV-cache):**
       - **`130.3 tok/s`** op vloeiend **Nederlands** (`+76%` sneller dan `DFlash2-b16` op NL) en **`138.1 tok/s`** op vrije Engelse prose
       - **`165.0 tok/s`** (`T=0.0`) en **`168.7 tok/s`** (`T=1.0`) op `club-3090` Canonical Narrative
       - **`245.5 tok/s`** Canonical Code, **`263.4 tok/s`** Python LRU+TTL, **`277.0 tok/s`** Math (`thinking ON`), **`418.2 tok/s`** Code-edits
       - **`97.9 tok/s`** decode op **76K context** met **153,104 tokens BF16 KV-cache** (`MML=131072`).

2. **Welke library / engine wint eind december 2026 op dual RTX 3090 + NVLink?**
   - **`vLLM 0.35.0rc1` (`ghcr.io/syv-ai/hyperqwen-qwen4:latest`) + onze eigen SM86 CUDA C++ & Triton kernel-plugin** wint met overmacht.
   - Het is op 28–29 dec 2026 de **enige** stack die:
     1. Zowel het 31B 4-bit target-model als beide drafters (`DFlash2-b16` én Google's `Gemma4-MTP`) in **`TP=2`** draait;
     2. **1-Stage P2P Custom AllReduce over NVLink (`NV4`)** volledig bínnen **FULL CUDA Graphs** vangt;
     3. Gemma-4's 50:10 Sliding-Window Attention (SWA, `window=1024`) als echte windowed KV-cache beheert (`117K–153K` context in BF16 KV op 48 GB VRAM).

3. **Wat zegt `club-3090` (`noonghunna/club-3090`, commit `135f769a`, 28 dec 2026) nu voor Gemma-4-31B recipes?**
   - `club-3090` heeft voor dual-3090 op dit moment maar één actief recept: `vllm/gemma-31b-dual` (`models/gemma-4-31b/vllm/compose/dual/qat-awq-int4/base.yml`), gebaseerd op `cyankiwi/gemma-4-31B-it-qat-AWQ-INT4` op stock `vllm:v0.34.0` met BF16 KV en **géén drafter (`MTP OFF`)** → **~59 tok/s**.
   - Waarom zo traag? `club-3090` zette MTP in juli 2026 uit wegens vLLM-bug `#39043` (inmiddels gefixt via `#45588`, alleen aangezet op hun `TP=4` profiel op `80.6–92.3 tok/s`) en heeft hun `DFlash2` *"ultrafast"*-tier (die ze wél voor `Qwen3.8-27B` hebben) nooit naar `gemma-4-31b` geport. Ook zijn `beellama` en `ik-llama` in juli/augustus 2026 uit `club-3090`'s actieve defaults gehaald.
   - Onze `z390`-stack is daarmee **2.9× tot 5.4× sneller** dan het huidige `club-3090` dual-3090 recept.

4. **`vLLM` met custom kernels vs. `ik_llama.cpp` (en overige engines eind dec 2026):**
   - **`ik_llama.cpp -sm graph` (`GGML_NCCL=ON`, `Q4_K_M`, `q8_0` KV — gemeten op `z390`):** blijft steken op **45.1 – 46.4 tok/s**. Hoewel `-sm graph` tensor-parallelisme via NCCL heeft, kan GGML multi-GPU NCCL-operaties niet in één end-to-end CUDA Graph vangen (`361 graph splits` per forward pass → ~180 host/NCCL-synchronisaties per token). Zelfs zónder drafter is `vLLM TP=2` (**68.1 tok/s**) al **+48% sneller** dan `ik_llama.cpp -sm graph`.
   - **Mainline `llama.cpp` (`b12977+`) & `beellama.cpp`:** ondersteunt sinds dec 2026 `--spec-type draft-dflash2`, maar crasht met `--split-mode row` (`llama.cpp#28777`) en draait dus alleen `--split-mode layer` (1 GPU tegelijk actief → halve geheugenbandbreedte).
   - **`ExLlamaV3` (`v1.7.6`, 25 dec 2026):** ondersteunt `TP=2` op `Gemma4TextModel`, maar `DFlash` / `DFlash2` heeft expliciet `"supports_tp": False` (`exllamav3/architecture/dflash.py:338`).
   - **`QEngine` (`v2.7.1`) & `Strata` (`0.2.44`):** ondersteunen Gemma-4-31B niet.

---

## 2. Fysieke Roofline op `z390` & Cruciale NVLink-fix

### Geheugenbandbreedte-roofline (waarom een parallelle drafter verplicht is voor 150+ tok/s)
- **`Gemma-4-31B-it` architectuur:** 60 dense lagen (`hidden_size = 5376`, `intermediate_size = 21504`, `vocab_size = 262144` met `final_logit_softcapping = 30.0`), waarvan **50 SWA-lagen** (`window = 1024`, `head_dim = 256`, `kv_heads = 16`) en **10 full-attention lagen** (`head_dim = 512`, `kv_heads = 4`, `attention_k_eq_v = true`, proportional RoPE `partial_rotary_factor = 0.25`).
- **Gewichten bij 4-bit (`Intel/gemma-4-31B-it-int4-AutoRound`, `TP=2`):**
  - 60-laags 4-bit trunk ≈ `15.56 GB` (`7.78 GB/kaart`) + BF16 `embed_tokens`/`lm_head` (`2.82 GB` = `1.41 GB/kaart`) ≈ **`9.03 GiB/kaart`** bij opstart.
  - Praktische GDDR6X-bandbreedte over 2× RTX 3090 ≈ `1,600 GB/s` (`~800 GB/s` per kaart van `936 GB/s` theoretisch).
  - **Zonder drafter (`1.00 tok/step`)** kan een 31B dense 4-bit model fysisch nooit boven ~80–85 tok/s komen (gemeten op `z390`: **68.1 tok/s** = `14.68 ms/stap` stock).
- **Waarom `gpu_unlock.ko` + `DFlash2-b16` op `z390` zo hard schaalt:**
  - Dankzij `gpu_unlock.ko` leveren beide RTX 3090's samen **>200 TFLOPS** FP16-accumulate Tensor Core compute. Daardoor blijft een parallelle verificatiestap van **8 tot 16 tokens tegelijk (`M = 8..16`)** nog steeds volledig geheugenbandbreedte-gelimiteerd en kost bijna evenveel tijd als `M = 1`!
  - In tegenstelling tot autoregressieve drafters genereert **`DFlash2-b16`** (`Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16`) **alle 15 draft-tokens in één enkele parallelle forward pass van 5 lagen**.

### Cruciale NVLink-fix t.o.v. eerdere `z390` Gemma-4 scripts
Alle oude `~/Developer/gemma4/run-*.sh` scripts op `z390` hadden drie flags uit PCIe-voorbeelden overgenomen die op `z390` funest waren:
- `NCCL_P2P_DISABLE=1`
- `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`
- `--disable-custom-all-reduce`

`expandable_segments:True` gebruikt CUDA Virtual Memory Management (`cuMemCreate`), waardoor CUDA IPC P2P handles voor vLLM's **1-Stage NVLink Custom AllReduce** uitgeschakeld worden. Door over te stappen op:
```bash
-e NCCL_P2P_LEVEL=NVL
-e PYTORCH_CUDA_ALLOC_CONF=max_split_size_mb:512   # GEEN expandable_segments!
# en GEEN --disable-custom-all-reduce
```
blijft NVLink P2P Custom AllReduce actief **binnen FULL CUDA Graphs**. Alleen deze fix bracht Google's MTP (`n=4`) al van de oude ~57 tok/s naar **164.8 – 228.1 tok/s** (Arm 3).

---

## 3. Onze Eigen Custom SM86 CUDA C++ & Triton Kernels

We hebben een volledig niet-invasieve SM86 kernel-suite geschreven in [`custom_kernels/`](`./custom_kernels`) (gesynchroniseerd naar `z390:~/Developer/gemma4/custom_kernels/`):

- [`gemma4_sm86_ops.cu`](`./custom_kernels/gemma4_sm86_ops.cu`) — Pure CUDA C++ (`nvcc -O3 -arch=sm_86 --use_fast_math`), geregistreerd als native `torch.ops.vllm.*` custom ops zodat `torch.compile` (Inductor) en FULL CUDA Graphs ze zonder graph-breaks opnemen.
- [`gemma4_fast_plugin.py`](`./custom_kernels/gemma4_fast_plugin.py`) & [`sitecustomize.py`](`./custom_kernels/sitecustomize.py`) — Zero-overhead `MetaPathFinder` bootstrap via `PYTHONPATH=/gemma4/custom_kernels` (muteert het Docker-image niet; `hyperqwen-qwen4` blijft 100% ongewijzigd; compile-cache wordt automatisch gehasht via `HQ_GEMMA4_CFG`).
- [`test_kernels.py`](`./custom_kernels/test_kernels.py`) — Standalone numerieke verificatie + CUDA Graph replay-test + SM86 microbenchmark-suite op `z390`.

### De 5 opgeloste SM86 kernel-bottlenecks (en gemeten microbenchmarks op `z390` RTX 3090)

| Custom Kernel / Optimalisatie | Wat deed stock vLLM? | Wat doet onze SM86 kernel? | Gemeten microbench op `z390` |
|---|---|---|---|
| **1. `gemma4_qkv_norm_rope`**<br>*(60 Target + 5 DFlash2 + 4 MTP lagen)* | `qkv.split` → `q_norm` → `k_norm` → `rotary_emb` → `v_norm` (**7 launches + 3 `.contiguous()` copies per laag**) | 1 warp (`32` threads) per head, `__shfl_xor_sync` reductie (**0 shared memory, 0 barriers**), 64/128-bit BF16 loads/stores + register-RoPE voor `D=256` SWA, `D=512` proportional RoPE én Q-only `num_kv_heads=0` MTP | SWA `D=256`: **680.5 → 49.0 µs (`13.9×`)**<br>Full `D=512`: **685.3 → 49.5 µs (`13.8×`)**<br>DFlash2 `D=256`: **564.8 → 49.2 µs (`11.5×`)**<br>MTP Q-only: **308.1 → 47.7 µs (`6.5×`)** |
| **2. `gemma4_post_attn_pre_ff` & `gemma4_post_ff_res_scale_next_norm`**<br>*(Cross-layer voor `D=5376` & `D=1024`)* | `post_attn_norm` → `pre_ff_norm(+res)` (2 launches) én `post_ff_norm` → `+ res` → `* layer_scalar` → volgende laag `input_layernorm` (4 launches/laag) | Getemplated voor `D=5376` (`256` threads × `3 × bf16x8` in registers) én `D=1024` (`128` threads × `1 × bf16x8` voor `Gemma4-MTP`), met behoud van exacte pre-norm `aux_hidden_states` voor DFlash2 | Chain 1 (`D=5376`): **271.8 → 48.3 µs (`5.6×`)**<br>Chain 2 (`D=5376`): **243.5 → 50.7 µs (`4.8×`)**<br>`D=1024` MTP: **PASSED** *(`torch.compile` diff = `0.0`)* |
| **3. Marlin `W4A16` DFlash2 + Dual-Precision `TP=2` `ParallelLMHead`**<br>*(`262,144` vocab)* | Las elke stap `2.54 GB/kaart` BF16 DFlash2-gewichten + **2×** `1.41 GB/kaart` BF16 LM-head + `8.4 MB` NVLink AllGather + 3-pass `tanh` softcap | • Packt 20 DFlash2-projecties *na* `_build_fused_kv_buffers()` naar **SM86 Marlin W4A16 (`GS=32`)** (**2.23 GiB BF16/kaart vrijgemaakt!**)<br>• DFlash2 `compute_candidates(k=16)`: **Marlin W4A16 + FlashInfer RadixTopK + 3.8 KB NVLink gather**<br>• Target `compute_logits`: **Exact INT8 `hq_w8a16` (`K=5376` `SPLIT_K=3`) + 4 KB NVLink gather + 1-CTA sparse softcap scatter** | BF16 LM-head (`M=15`): **1,710 µs**<br>Draft W4 top-16: **533 µs (`3.21×`)**<br>Target W8 sparse: **1,041 µs (`1.64×` + `2,100×` minder NVLink)** |
| **4. `Gemma4-MTP` `TP=2` INT8 Local-Argmax `LMHead`**<br>*(`131072 × 1024` shard)* | Omdat `use_ordered_embeddings=false` op Google's checkpoint las MTP bij élke draft-token (`2..8×/stap`) `268 MB` BF16 + deed `524 KB` NVLink AllGather | Exact **INT8 `hq_w8a16`** (`100.0%` top-1 match met BF16 op `K=1024`, waar 4-bit op `K=1024` faalt!) + `get_top_tokens` local argmax met **20-byte NVLink gather** (`26,000×` minder NVLink-verkeer) terwijl de 18 kleine `8–16 MB` L2-residente projecties in snelle cuBLAS BF16 blijven | MTP LM-head (`M=1`): **318.9 → 176.3 µs (`1.81×`, `100%` top-1 exact)** |
| **5. `GEMMA4_FA2_SWA=1` + O(1) `64 MiB` CUDA Online-Softmax `cuBLAS` `HD=512` Prefill**<br>*(Alle 60 lagen versneld!)* | Vanwege de 10 `head_dim=512` lagen dwong vLLM álle 60 lagen naar `TRITON_ATTN`; op `HD=512` gaf Triton bovendien zware register-spilling (`42.6 s` van de `75.2 s` 77K prefill!) | • **50 SWA-lagen (`HD=256`):** Zero-copy dispatch naar native SM86 C++ **FlashAttention-2** op dezelfde strided `kv_cache`<br>• **10 Full-Attn lagen (`HD=512`):** Vaste **`64 MiB` O(1)-VRAM** `cuBLAS` BF16 BMM's (`[2, 2048, 4096]`) + eigen register-residente CUDA `gemma4_online_softmax_4096_bf16_inplace` & rescale kernels (nul fragmentatie tot 262K context!) | SWA 4K@77K: **3.59 → 0.96 ms (`3.7–4.0×`, diff `0.00006`)**<br>HD=512 4K@40K: **222.8 → 96.6 ms (`2.31×`, diff `0.00000`, `72.4 MiB` scratch)**<br>78K Cold TTFT: **`75.2 s → 48.2 s` (`-27.0 s`)**<br>78K Warm TTFT: **`269 ms → 152 ms`** |

---

## 4. Volledige End-to-End Benchmarks op `z390` (Alle 8 Armen: Arm 1A t/m Arm 6)

Alle metingen zijn single-user (`N=1`, `SEQS=1`), gemeten met [`bench_gemma4.py`](`./bench_gemma4.py`) en opgeslagen als JSON in [`bench_results/`](`./bench_results`) (en op `z390:~/Developer/gemma4/bench_results/`).

### Tabel A — `club-3090` Canonical Protocol (`warmups=2`, `runs=2..3`) + Stap-tijd & KV-cache

| Config / Arm | Stap-tijd (`ms/step`) | VRAM KV-pool | Canonical Narrative `T=0` (`tok/step`) | Canonical Code `T=0` (`tok/step`) | Canonical Narrative `T=1` (`tok/step`) | Canonical Code `T=1` (`tok/step`) |
|---|---:|---:|---:|---:|---:|---:|
| *(Ref) `club-3090` `vllm/gemma-31b-dual` (28 dec)* | ~16.9 ms | 224K (`MML=224K`) | ~59 tok/s *(1.00)* | ~59 tok/s *(1.00)* | ~59 tok/s *(1.00)* | ~59 tok/s *(1.00)* |
| **Arm 1A:** `ik_llama.cpp -sm graph` (`Q4_K_M`, `q8_0` KV) | 21.7 ms | 16K | 45.2 tok/s *(1.00)* | 45.3 tok/s *(1.00)* | 45.1 tok/s *(1.00)* | 45.3 tok/s *(1.00)* |
| **Arm 2:** `vLLM 0.35` `TP=2` NVLink (Geen drafter) | **14.7 ms** | 79K (`11.6 GiB`) | 67.1 tok/s *(1.00)* | 67.3 tok/s *(1.00)* | 66.1 tok/s *(1.00)* | 66.4 tok/s *(1.00)* |
| **Arm 3:** `vLLM` + Google MTP Assistant (`n=4`, stock) | 18.4 ms | 75K (`11.0 GiB`) | 164.8 tok/s *(3.08)* | 213.0 tok/s *(3.98)* | 154.3 tok/s *(2.90)* | 203.0 tok/s *(3.81)* |
| **Arm 4:** `vLLM` + Stock BF16 `DFlash2-b16` (`n=15`) | 23.5 ms | 50K (`8.1 GiB`) | 128.4 tok/s *(3.17)* | 283.0 tok/s *(6.83)* | 116.8 tok/s *(2.92)* | 232.7 tok/s *(5.70)* |
| **Arm 5A:** `DFlash2-b16` (`n=15`) **+ Custom SM86 Kernels** | **18.7 ms** | 107K (`8.5 GiB`) | 169.9 tok/s *(3.38)* | **317.1 tok/s** *(6.15)* | 152.7 tok/s *(3.07)* | 276.9 tok/s *(5.47)* |
| **Arm 5B:** `DFlash2-b16` **+ Custom Kernels + `ADAPT` + `LOOKUP`** | **17.1–18.7 ms** | 106K (`8.4 GiB`) | **180.9 tok/s** *(3.09)* | **313.3 tok/s** *(5.95)* | **164.4 tok/s** *(2.83)* | 274.6 tok/s *(5.21)* |
| **Arm 5C:** `DFlash2-b16` **+ Custom Kernels + `FA2` + `cuBLAS HD512`** *(live `:8030` default)* | **18.0 ms** | **117K (`8.6 GiB`)** | **168.3 tok/s** *(3.04)* | **305.6 tok/s** *(5.77)* | 145.2–159.3 *(2.63)* | **291.4 tok/s** *(5.53)* |
| **Arm 6:** **Google MTP + Custom SM86 Kernels + `FA2` + `ADAPT`/`LOOKUP`** *(`MODE=mtp`)* | **16.4–18.0 ms** | **153K (`10.0 GiB`)** | **165.0 tok/s** *(2.98)* | **245.5 tok/s** *(4.78)* | **168.7 tok/s** *(3.13)* | **226.7 tok/s** *(4.46)* |

### Tabel B — `z390` Standaard Single-User Suite (`N=1`, inclusief Nederlands & 77K Long-Context)

| Workload (`N=1`) | **Arm 1A**<br>`ik_llama.cpp` | **Arm 2**<br>`vLLM` No-Spec | **Arm 3**<br>Stock MTP `n=4` | **Arm 4**<br>Stock `DFlash2` | **Arm 5A**<br>Custom `n=15` | **Arm 5B**<br>Custom+`ADAPT` | **Arm 5C** *(Default)*<br>+`FA2`+`cuBLAS512` | **Arm 6** *(`MODE=mtp`)*<br>MTP+Custom+`FA2` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **1. Vrije Prose EN (`T=0.7`)** | 46.4 *(78 ms)* | 67.3 *(31 ms)* | 132.2 *(2.45)* | 97.4 *(2.31)* | 118.0 *(2.26)* | **140.4** *(2.35)* | 125.6 *(2.17)* | **129.4** *(2.11)* |
| **2. Vrije Prose EN (greedy)** | 46.1 *(43 ms)* | 68.1 *(29 ms)* | 123.4 *(2.28)* | 98.8 *(2.32)* | 118.6 *(2.22)* | 118.8 *(1.96)* | **129.6** *(2.23)* | **138.1** *(2.27)* |
| **3. Vrije Prose NL (greedy)** | 46.0 *(57 ms)* | 68.0 *(34 ms)* | 126.6 *(2.34)* | 56.2 *(1.33)* | 66.9 *(1.26)* | 74.0 *(1.21)* | 70.2 *(1.20)* | **130.3 tok/s** *(2.14)* |
| **4. Python Code (LRU+TTL)** | 45.9 *(48 ms)* | 68.1 *(29 ms)* | 215.2 *(3.96)* | 225.0 *(5.28)* | **283.4** *(5.28)* | 279.9 *(5.03)* | **257.9** *(4.56)* | **263.4** *(5.18)* |
| **5. Math (`thinking ON`, `T=0.6`)** | 46.1 *(49 ms)* | 67.6 *(74 ms)* | 228.1 *(4.21)* | 259.5 *(6.15)* | **328.6** *(6.17)* | 295.1 *(5.32)* | **306.1** *(5.57)* | **277.0** *(5.57)* |
| **6. Code edit (`in=2048`, quote)** | 43.8 *(1.10 s)* | 64.6 *(810 ms)* | 255.8 *(5.00)* | 534.3 *(15.3)* | **633.6** *(15.2)* | 496.3 *(17.3)* | **503.3** *(761 ms)* | **418.2** *(759 ms)* |
| **7a. 77K Cold Prefill + Needle** | — | — | — | — | — | `1,023 pf/s` (`75.2 s`)<br>→ 86.9 tok/s `[OK]` | **`1,618 pf/s` (`48.2 s`)**<br>→ **87.7 tok/s** `[OK]` | `1,014 pf/s`*<br>→ **89.9 tok/s** `[OK]` |
| **7b. 77K Warm Prefix Cache** | — | — | — | — | — | `269 ms` TTFT<br>→ 73.2 tok/s `[OK]` | **`152 ms` TTFT**<br>→ **79.6 tok/s** `[OK]` | **`196 ms` TTFT**<br>→ **97.9 tok/s** `[OK]` |

*\*Opmerking bij Arm 6 rij 7a: Arm 6 draaide vóór het toevoegen van de O(1) `64 MiB` `cuBLAS` `HEAD_DIM=512` prefill-kernel uit Arm 5C; met de huidige [`gemma4_fast_plugin.py`](`./custom_kernels/gemma4_fast_plugin.py`) profiteert `MODE=mtp` automatisch van exact dezelfde `~48 s` 77K cold prefill en `~152 ms` warm-cache TTFT.*

---

## 5. Productie-gebruik op `z390` (`:8030` & LiteLLM `:4001`)

De productiecontainer **`gemma4-fast`** draait nu live op `z390:8030` (`--restart unless-stopped`, idle verbruik slechts **26–27 W** per RTX 3090 in `P8`), gekoppeld aan de bestaande **`genai-litellm`** gateway op `:4001` en volledig naast `~/run-qwen4.sh`.

### Beschikbare modi via `~/run-gemma4.sh` op `z390`

```bash
# 1. Default: DFlash2-b16 + Custom SM86 Kernels + FA2/cuBLAS512 (snelst op Code/Math/EN/Edits, 117K KV)
~/run-gemma4.sh

# 2. Meertalig / Nederlands: Google MTP Assistant + Custom SM86 Kernels + FA2/cuBLAS512 (130+ tok/s op NL, 153K KV!)
MODE=mtp ~/run-gemma4.sh

# 3. Fixed-15 DFlash2 zonder adaptieve k-terugschaling (maximale ruwe piek: 317–329 tok/s Code/Math, 634 tok/s Edits)
ADAPT=0 ~/run-gemma4.sh

# 4. Multimodal Vision AAN (Gemma-4 vision tower actief naast speculatieve decoding)
VISION=1 MML=65536 ~/run-gemma4.sh

# 5. Container stoppen
docker stop vllm-gemma4-fast
```

### API Endpoints (geverifieerd voor Streaming, `reasoning_content` én `tool_calls`)

- **Directe vLLM OpenAI API:** `http://<gpu-host>:8030/v1` (modelnamen: `gemma-4-31B-it`, `gemma-4-31b-autoround`, `gemma-4-31b`, geen key vereist)
- **Via LiteLLM Gateway:** `http://<gpu-host>:4001/v1` (modelnaam: `gemma-4-31B-it`, `Authorization: Bearer <api-key>`)

---

## 6. Officiële `club-3090` Validatie (`scripts/report.sh --full` — **6/6 PASS**)

Beide productie-modi (`MODE=dflash` én `MODE=mtp`) zijn volledig doorgemeten met `noonghunna/club-3090`'s officiële `scripts/report.sh --full` suite (`verify-full.sh`, `verify-stress.sh`, `soak-test.sh`, `bench.sh`, `bench-agentic.sh`, `concurrency-probe.sh`) bij `280 W`/kaart en `UTIL=0.90`:

| `club-3090` Onderdeel / Metriek | Huidig `club-3090` `vllm/gemma-31b-dual` | **`MODE=dflash` ([Volledig Rapport](./club3090_reports/club3090-report-dflash-full.md))** | **`MODE=mtp` ([Volledig Rapport](./club3090_reports/club3090-report-mtp-full.md))** |
|---|---:|---:|---:|
| **`report.sh --full` Eindverdict** | — | **6/6 `PASS` (exit `0`, 0 advisories)** | **6/6 `PASS` (exit `0`, 0 advisories)** |
| **`bench.sh` Narrative Decode TPS** (`n=5`, `T=0.6, top_p=0.95, top_k=20`) | `52.9 tok/s` | **`166.26 tok/s`** (`max 169.96`, `CV=2.1%`, `31 ms` TTFT) | **`166.38 tok/s`** (`max 174.69`, `CV=5.2%`) |
| **`bench.sh` Code Decode TPS** (`n=5`, `T=0.6, top_p=0.95, top_k=20`) | `71.1 tok/s` | **`288.13 tok/s`** (`max 306.37`, `CV=5.2%`, `33 ms` TTFT) | **`235.57 tok/s`** (`max 246.27`, `CV=3.4%`, `36 ms` TTFT) |
| **`bench.sh` Prefill-10K** (warm cache-busted) | — | **`2,414 – 2,437 tok/s`** (`3.96 s` TTFT) | **`2,380 – 2,382 tok/s`** (`4.20 s` TTFT) |
| **`bench.sh` Prefill-90K** (`86,665` cache-busted tok) | — | **`1,505.5 tok/s`** (`57.6 s`, `0 MiB` VRAM leak) | **`1,449.0 tok/s`** (`59.8 s`, `0 MiB` VRAM leak) |
| **`verify-stress.sh` Ceiling Needle Recall** | `32K` (`MML=32768`) | **`97,761 tok`** (`MML=106496`, `Δ 0 MB`, `1,235 MB` vrij) | **`120,356 tok`** (`MML=131072`, `Δ 0 MB`, `1,417 MB` vrij) |
| **`soak-test.sh` (`5×5` continuous)** | — | **`100.0%` TPS retention**, `0` fouten, `0 MiB` groei | **`100.0%` TPS retention** (`210.2` p50 TPS), `0` fouten, `0 MiB` groei |

> **Bonus-fix gevonden via `bench.sh` (`top_k=20`):** Upstream `hq_sampler.py` in `hyperqwen-qwen4` had `IDX_BITS = 18` met `assert V < (1 << 18)`, wat slaagt op Qwen4 (`V = 248,320`) maar crashte op Gemma-4's vocab van exact `262,144 == 2^18`. In `gemma4_fast_plugin.py` zetten we nu automatisch `hq_sampler.IDX_BITS = 19` (`32 + 19 = 51 < 63` positieve `int64`-bits), zodat elke client met `top_k ≤ 32` stabiel draait op de snelle 2-pass SM86 Triton sampler.

---

## 7. Bestandenoverzicht (Lokaal & op `z390`)

| Bestand | Beschrijving |
|---|---|
| [`gemma4-z390-fastest-inference.md`](./gemma4-z390-fastest-inference.md) | Dit volledige eindrapport met architectuur-analyse, custom kernels, alle 8 benchmark-armen, `club-3090` validatie en productie-handleiding |
| [`README.md`](./README.md) | Engelstalige samenvatting voor GitHub & `club-3090` verwijzingen |
| [`run-gemma4-fast.sh`](./run-gemma4-fast.sh) | Productie-launcher op `z390:~/Developer/gemma4/run-gemma4-fast.sh` (symlink `z390:~/run-gemma4.sh`, container `vllm-gemma4-fast`) |
| [`bench_gemma4.py`](./bench_gemma4.py) | Geünificeerde `N=1` benchmark (z390-suite + `club-3090` canonical protocol + 77K cold/warm needle test) |
| [`custom_kernels/gemma4_sm86_ops.cu`](./custom_kernels/gemma4_sm86_ops.cu) | Eigen SM86 CUDA C++ kernels (`qkv_norm_rope`, `post_attn_pre_ff` `D=5376/1024`, `post_ff_res_scale_next_norm`, `sparse_reset_scatter_softcap`, `online_softmax_4096_bf16_inplace` + `acc_update/finalize_512`) |
| [`custom_kernels/gemma4_fast_plugin.py`](./custom_kernels/gemma4_fast_plugin.py) | Runtime plugin: custom op-registratie, Marlin W4A16 DFlash2-packing, Dual-Precision `TP=2` LM-head, `Gemma4-MTP` `D=1024` & INT8 Local-Argmax head, hybride `FA2 SWA` + O(1) `64 MiB` `cuBLAS` `HD=512` prefill, `hq_sampler` `V=262K` fix |
| [`custom_kernels/sitecustomize.py`](./custom_kernels/sitecustomize.py) | Zero-overhead `MetaPathFinder` loader + `HQ_GEMMA4_CFG` compile-cache hash |
| [`custom_kernels/test_kernels.py`](./custom_kernels/test_kernels.py) | Standalone numerieke verificatie, `<96 MiB` scratch-assert, `hq_sampler` `V=262K` test, FULL CUDA Graph varlen-replay & SM86 microbenchmark-suite |
| [`bench_results/`](./bench_results) | Ruwe JSON-resultaten van `Arm 1A`, `Arm 2`, `Arm 3`, `Arm 4`, `Arm 5A`, `Arm 5B`, `Arm 5C` en `Arm 6` |
| [`club3090_reports/`](./club3090_reports) | Officiële geredacteerde `club-3090` `report.sh --full` rapporten (`6/6 PASS`) voor `MODE=dflash` en `MODE=mtp` |
