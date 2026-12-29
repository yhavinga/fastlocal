# club-3090 rig report

Generated: 2026-12-29 19:54:36 UTC

_Redacted output (paths, host, user, tokens). Re-run with `--no-redact` for full data._

> ⚠️ **Incomplete — running without root.** These fields were skipped:
> - DIMM count / size / configured memory speed
> - PCIe ACS capability state (LnkSta is still accurate)
>
> For a complete report re-run with sudo:
>
> ```bash
> sudo bash scripts/report.sh --full
> ```
>
> Worth doing before filing a CPU-offload issue: memory channels and speed are the
> variables that set throughput on those configs, and they cannot be read without root.

> ⚠️ **GPU power cap active — the throughput numbers in this report are NOT at stock power.**
> - GPU 0 capped to 280 W of 420 W default (66%)
> - GPU 1 capped to 280 W of 420 W default (66%)
>
> Treat every benchmark below as power-limited: it is not comparable to a baseline
> taken at stock power, and a deep cap can look like an engine or speculative-decoding
> regression rather than a power one. Caps commonly survive reboots (a systemd unit or
> startup script running `nvidia-smi -pl`), so a rig can boot capped without anyone
> choosing it for this run. Check and clear before comparing against any baseline:
>
> ```bash
> nvidia-smi --query-gpu=index,power.limit,power.default_limit,enforced.power.limit --format=csv
> ```

## System

- **OS:** Ubuntu 22.04.5 LTS
- **Kernel:** 5.15.0-191-generic
- **Motherboard:** ASUSTeK COMPUTER INC. WS Z390 PRO
- **BIOS:** 0805 (12/27/2019)
- **Environment:** bare metal
- **Locale:** en_US.UTF-8
- **Timezone:** UTC
- **Uptime:** up 36 minutes

## CPU + RAM

- **CPU:** Intel(R) Core(TM) i5-9500 CPU @ 3.00GHz
- **CPU topology:** 1 socket(s) × 6 core(s) = 6 physical, 1 thread(s)/core → 6 logical
- **NUMA nodes:** 1
- **nproc:** 6
- **RAM:** 31Gi total, 21Gi available
- **Swap:** 8.0Gi
- **Memory config:** not collected (needs root) — run `sudo dmidecode -t memory` for DIMM count / size / configured speed
- **Memory bandwidth (measured):** 35.6 GB/s STREAM Triad · 41.7 GB/s read (best with 6 thread(s) on 6 physical core(s); 3 × 256 MiB arrays) — *this*, not the rated MT/s above, is what sets CPU-offload decode throughput
  - ⚠️ The host was busy while measuring (load average 2.39): other work competes for memory bandwidth, so this can read low. Rerun when idle.
- **THP policy:** enabled=madvise · shmem_enabled=never · defrag=madvise
- **THP coverage (Shmem):** n/a — no large Shmem allocation resident (load a model to measure)
- **THP detail:** ShmemPmdMapped 0 kB · AnonHugePages 0 kB
  - _AnonHugePages is the process heap, NOT the experts — it climbs even when the model stays on 4 KiB pages._

## Disk

- **/var/lib/docker:** 377G available, ext4 filesystem

## GPU hardware

- **GPU 0:** NVIDIA GeForce RTX 3090 | 24576 MiB | driver 595.99.02 | VBIOS 94.02.42.00.F5 | persistence=Disabled
  - **Power:** limit=280.00 W (66% of 420.00 W default, max=450.00 W) | current_draw=129.78 W ⚠ **CAPPED BELOW DEFAULT** — throughput on this card is power-limited, not comparable to a stock-power baseline
  - **PCIe:** x16 lanes negotiated (GPU max x16, Gen up to 3) | bus 00000000:03:00.0
- **GPU 1:** NVIDIA GeForce RTX 3090 | 24576 MiB | driver 595.99.02 | VBIOS 94.02.42.00.F4 | persistence=Disabled
  - **Power:** limit=280.00 W (66% of 420.00 W default, max=450.00 W) | current_draw=134.97 W ⚠ **CAPPED BELOW DEFAULT** — throughput on this card is power-limited, not comparable to a stock-power baseline
  - **PCIe:** x16 lanes negotiated (GPU max x16, Gen up to 3) | bus 00000000:04:00.0
- **CUDA Runtime (per driver):** 13.2
- **ECC mode:** [N/A] (3090s don't have ECC; expect N/A)

### NVLink

<details><summary>NVLink link status</summary>

```
GPU 0: NVIDIA GeForce RTX 3090 (UUID: GPU-f67bb480-7ffe-0865-0fb0-9630d5504c16)
	 Link 0: 14.062 GB/s
	 Link 1: 14.062 GB/s
	 Link 2: 14.062 GB/s
	 Link 3: 14.062 GB/s
GPU 1: NVIDIA GeForce RTX 3090 (UUID: GPU-06209174-cc0f-fe8d-824e-3edd4d1be5c2)
	 Link 0: 14.062 GB/s
	 Link 1: 14.062 GB/s
	 Link 2: 14.062 GB/s
	 Link 3: 14.062 GB/s
```

</details>

### Topology

<details><summary>PCIe / GPU topology matrix</summary>

```
	GPU0	GPU1	CPU Affinity	NUMA Affinity	GPU NUMA ID
GPU0	 X 	NV4	0-5	0		N/A
GPU1	NV4	 X 	0-5	0		N/A

Legend:

  X    = Self
  SYS  = Connection traversing PCIe as well as the SMP interconnect between NUMA nodes (e.g., QPI/UPI)
  NODE = Connection traversing PCIe as well as the interconnect between PCIe Host Bridges within a NUMA node
  PHB  = Connection traversing PCIe as well as a PCIe Host Bridge (typically the CPU)
  PXB  = Connection traversing multiple PCIe bridges (without traversing the PCIe Host Bridge)
  PIX  = Connection traversing at most a single PCIe bridge
  NV#  = Connection traversing a bonded set of # NVLinks
```

</details>
<details><summary>GPU peer-access matrix (topo -p2p rw)</summary>

```
 	GPU0	GPU1	
 GPU0	X	OK	
 GPU1	OK	X	

Legend:

  X    = Self
  OK   = Status Ok
  CNS  = Chipset not supported
  GNS  = GPU not supported
  TNS  = Topology not supported
  NS   = Not supported
  U    = Unknown
```

</details>

### PCIe / P2P detail (lspci)

<details><summary>lspci PCIe/P2P detail (LnkSta / ACS / topology)</summary>

```
_Note: sudo unavailable/non-interactive — running lspci without root; ACS capability lines may be incomplete (LnkSta still accurate)._

# lspci -t  (PCIe topology tree)
-[0000:00]-+-00.0
           +-01.0-[01-04]----00.0-[02-04]--+-08.0-[04]--+-00.0
           |                               |            \-00.1
           |                               \-10.0-[03]--+-00.0
           |                                            \-00.1
           +-14.0
           +-14.2
           +-16.0
           +-1b.0-[05]----00.0
           +-1c.0-[06]--
           +-1c.2-[07]----00.0
           +-1c.5-[08]----00.0
           +-1c.7-[09]----00.0
           +-1d.0-[0a]--
           +-1f.0
           +-1f.3
           +-1f.4
           +-1f.5
           \-1f.6

# lspci -vvv -s 0000:03:00.0  (GPU function: LnkCap/LnkSta/ACSCap/ACSCtl)
  (no matching LnkCap/LnkSta/ACSCap/ACSCtl lines)

# lspci -vvv -s 0000:02:10.0  (upstream bridge of 0000:03:00.0: LnkCap/LnkSta/ACSCap/ACSCtl)
  (no matching LnkCap/LnkSta/ACSCap/ACSCtl lines)

# lspci -vvv -s 0000:04:00.0  (GPU function: LnkCap/LnkSta/ACSCap/ACSCtl)
  (no matching LnkCap/LnkSta/ACSCap/ACSCtl lines)

# lspci -vvv -s 0000:02:08.0  (upstream bridge of 0000:04:00.0: LnkCap/LnkSta/ACSCap/ACSCtl)
  (no matching LnkCap/LnkSta/ACSCap/ACSCtl lines)

# lspci -nnk | grep -A3 -i nvidia  (driver binding + device IDs)
03:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3090] [10de:2204] (rev a1)
	Subsystem: Micro-Star International Co., Ltd. [MSI] GA102 [GeForce RTX 3090] [1462:3882]
	Kernel driver in use: nvidia
	Kernel modules: nvidiafb, nouveau, nvidia_drm, nvidia
03:00.1 Audio device [0403]: NVIDIA Corporation GA102 High Definition Audio Controller [10de:1aef] (rev a1)
	Subsystem: Micro-Star International Co., Ltd. [MSI] GA102 High Definition Audio Controller [1462:3882]
	Kernel driver in use: snd_hda_intel
	Kernel modules: snd_hda_intel
04:00.0 VGA compatible controller [0300]: NVIDIA Corporation GA102 [GeForce RTX 3090] [10de:2204] (rev a1)
	Subsystem: Micro-Star International Co., Ltd. [MSI] GA102 [GeForce RTX 3090] [1462:3882]
	Kernel driver in use: nvidia
	Kernel modules: nvidiafb, nouveau, nvidia_drm, nvidia
04:00.1 Audio device [0403]: NVIDIA Corporation GA102 High Definition Audio Controller [10de:1aef] (rev a1)
	Subsystem: Micro-Star International Co., Ltd. [MSI] GA102 High Definition Audio Controller [1462:3882]
	Kernel driver in use: snd_hda_intel
	Kernel modules: snd_hda_intel
```

</details>

### Full nvidia-smi

<details><summary>Full nvidia-smi output</summary>

```
Tue Dec 29 19:54:39 2026       
+-----------------------------------------------------------------------------------------+
| NVIDIA-SMI 595.99.02              Driver Version: 595.99.02      CUDA Version: 13.2     |
+-----------------------------------------+------------------------+----------------------+
| GPU  Name                 Persistence-M | Bus-Id          Disp.A | Volatile Uncorr. ECC |
| Fan  Temp   Perf          Pwr:Usage/Cap |           Memory-Usage | GPU-Util  Compute M. |
|                                         |                        |               MIG M. |
|=========================================+========================+======================|
|   0  NVIDIA GeForce RTX 3090        Off |   00000000:03:00.0 Off |                  N/A |
| 34%   58C    P2            124W /  280W |   21845MiB /  24576MiB |      0%      Default |
|                                         |                        |                  N/A |
+-----------------------------------------+------------------------+----------------------+
|   1  NVIDIA GeForce RTX 3090        Off |   00000000:04:00.0 Off |                  N/A |
| 30%   56C    P2            124W /  280W |   21822MiB /  24576MiB |      0%      Default |
|                                         |                        |                  N/A |
+-----------------------------------------+------------------------+----------------------+

+-----------------------------------------------------------------------------------------+
| Processes:                                                                              |
|  GPU   GI   CI              PID   Type   Process name                        GPU Memory |
|        ID   ID                                                               Usage      |
|=========================================================================================|
|    0   N/A  N/A            1672      G   /usr/lib/xorg/Xorg                        9MiB |
|    0   N/A  N/A            2156      G   /usr/bin/gnome-shell                      8MiB |
|    0   N/A  N/A           21946      C   VLLM::Worker_TP0                      21714MiB |
|    1   N/A  N/A            1672      G   /usr/lib/xorg/Xorg                        4MiB |
|    1   N/A  N/A           21945      C   VLLM::Worker_TP1                      21714MiB |
+-----------------------------------------------------------------------------------------+
```

</details>

## Display / desktop state

- **$DISPLAY:** unset (headless)
- **Display processes running:** Xorg gnome-shell
- **GPU 0 idle VRAM:** 21845 MiB (held by running `vllm-gemma4-fast`)
- **GPU 1 idle VRAM:** 21822 MiB (held by running `vllm-gemma4-fast`)

## Container runtime

- **Docker:** 24.0.2
- **docker compose (v2):** 2.18.1
- **NVIDIA Container Toolkit:** 1.19.0

## Stack version

- **club-3090:** `135f769` (branch: `master`, SHA `135f769`)
- **Cached vLLM images:**
  - tag `v0.23.0` digest `sha256:6d8429e38e3747723ca07ee1b17972e09bb9c51c4032b266f24fb1cc3b22ed8f` (6 months ago)

## Settings

_Every configured setting, its effective value and where it comes from: the shell wins, then `club3090.env`, `secrets.env`, and the repo `.env` last. Secret values are always hidden, with or without `--no-redact`. The same view: `bash scripts/settings.sh show`._

- **Config dir:** `~/.config/club-3090` (not created yet)
- _No settings configured._
Traceback (most recent call last):
  File "/tmp/club-3090/scripts/lib/profiles/estate_cli.py", line 1537, in <module>
    raise SystemExit(main())
  File "/tmp/club-3090/scripts/lib/profiles/estate_cli.py", line 1533, in main
    return int(args.func(args))
  File "/tmp/club-3090/scripts/lib/profiles/estate_cli.py", line 1186, in command_report_state
    profiles = load_profiles()
  File "/tmp/club-3090/scripts/lib/profiles/compat.py", line 1442, in load_profiles
    hardware=_load_dir(root, "hardware", _hardware),
  File "/tmp/club-3090/scripts/lib/profiles/compat.py", line 656, in _load_dir
    data = _load_yaml(path)
  File "/tmp/club-3090/scripts/lib/profiles/compat.py", line 641, in _load_yaml
    data = yaml.safe_load(fh) or {}
  File "/usr/lib/python3/dist-packages/yaml/__init__.py", line 162, in safe_load
    return load(stream, SafeLoader)
  File "/usr/lib/python3/dist-packages/yaml/__init__.py", line 112, in load
    loader = Loader(stream)
  File "/usr/lib/python3/dist-packages/yaml/loader.py", line 34, in __init__
    Reader.__init__(self, stream)
  File "/usr/lib/python3/dist-packages/yaml/reader.py", line 85, in __init__
    self.determine_encoding()
  File "/usr/lib/python3/dist-packages/yaml/reader.py", line 124, in determine_encoding
    self.update_raw()
  File "/usr/lib/python3/dist-packages/yaml/reader.py", line 178, in update_raw
    data = self.stream.read(size)
  File "/usr/lib/python3.10/codecs.py", line 322, in decode
    (result, consumed) = self._buffer_decode(data, self.errors, final)
UnicodeDecodeError: 'utf-8' codec can't decode byte 0xa3 in position 45: invalid start byte

## KV math calibration

- _kv-calc --calibration produced no Overall line; see output below._
- No FAIL rows. kv-calc projections should agree with measured VRAM within the ±1.5 GB error band.
<details><summary>Full kv-calc --calibration output</summary>

```
Traceback (most recent call last):
  File "/tmp/club-3090/tools/kv-calc.py", line 86, in <module>
    PROFILES = _load_profiles_silent()
  File "/tmp/club-3090/tools/kv-calc.py", line 77, in _load_profiles_silent
    return load_profiles()
  File "/tmp/club-3090/scripts/lib/profiles/compat.py", line 1442, in load_profiles
    hardware=_load_dir(root, "hardware", _hardware),
  File "/tmp/club-3090/scripts/lib/profiles/compat.py", line 656, in _load_dir
    data = _load_yaml(path)
  File "/tmp/club-3090/scripts/lib/profiles/compat.py", line 641, in _load_yaml
    data = yaml.safe_load(fh) or {}
  File "/usr/lib/python3/dist-packages/yaml/__init__.py", line 162, in safe_load
    return load(stream, SafeLoader)
  File "/usr/lib/python3/dist-packages/yaml/__init__.py", line 112, in load
    loader = Loader(stream)
  File "/usr/lib/python3/dist-packages/yaml/loader.py", line 34, in __init__
    Reader.__init__(self, stream)
  File "/usr/lib/python3/dist-packages/yaml/reader.py", line 85, in __init__
    self.determine_encoding()
  File "/usr/lib/python3/dist-packages/yaml/reader.py", line 124, in determine_encoding
    self.update_raw()
  File "/usr/lib/python3/dist-packages/yaml/reader.py", line 178, in update_raw
    data = self.stream.read(size)
  File "/usr/lib/python3.10/codecs.py", line 322, in decode
    (result, consumed) = self._buffer_decode(data, self.errors, final)
UnicodeDecodeError: 'utf-8' codec can't decode byte 0xa3 in position 45: invalid start byte
```

</details>

## Quality tooling (benchlocal-cli + sandboxes)

- **benchlocal-cli:** not installed (quality-test.sh needs it — `pip install git+https://github.com/noonghunna/benchlocal-cli.git`, Python 3.11+)
- **Latest quality result:** none found under results/quality/

## Active container

- **Name:** `vllm-gemma4-fast`
- **Engine:** `vllm`
- **Status:** Up 2 minutes
- **Ports:** 0.0.0.0:8030->8000/tcp
- **Image:** `ghcr.io/syv-ai/hyperqwen-qwen4:latest`
- **Image digest:** `sha256:74da156ade3d614a2e81e00430d55cd263ea804bc6e802d38a412cf99028fd72`
- **Build tag (OCI version):** `latest`
- **Upstream commit (OCI revision):** `055c7de4de54e0b7d8e280418fd2f41b078d1908`
- **Upstream source:** https://github.com/syv-ai/HyperQwen

### Container Python / CUDA versions

- **PyTorch:** `torch=2.14.0+cu130 torch_cuda_build=13.0 cudnn=92400`
- **vLLM:** `0.35.0rc1.dev241+g3a3294feb`
- **nvidia-smi inside container:**
  ```
  0, NVIDIA GeForce RTX 3090, 595.99.02
  1, NVIDIA GeForce RTX 3090, 595.99.02
  ```

### Boot log highlights

**Interconnect / P2P engagement:**
```
# engine runtime:
[vllm] AR group=tp:0 backends=CUSTOM,PYNCCL
```

**Interconnect verdict:** ✓ interconnect: NVLink engaged (custom all-reduce ON)

**NVIDIA kernel module:** proprietary (closed) — refuses P2P on GeForce; the open kernel modules (`nvidia-open`, or a patched fork) are what enable it. A `CNS` in `topo -p2p rw` above is this. See docs/PCIE_P2P.md.

**KV / state pool sizing (and EFFECTIVE limits):**
```
(Worker_TP0 pid=62) INFO 12-29 19:53:22 [gpu_worker.py:875] Available KV cache memory: 8.16 GiB
(EngineCore pid=37) INFO 12-29 19:53:22 [kv_cache_utils.py:1218] GPU KV cache size: 106,879 tokens, Maximum concurrency for 106,496 tokens per request: 1.00x
```

**Engine config (CLI flags + engine init):**
```
(APIServer pid=7) INFO 12-29 19:52:07 [startup.py:96] non-default args: {'model_tag': '/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad', 'chat_template': '/gemma4/chat_template.jinja', 'enable_auto_tool_choice': True, 'tool_call_parser': 'gemma4', 'host': '0.0.0.0', 'model': '/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad', 'dtype': 'bfloat16', 'max_model_len': 106496, 'served_model_name': ['gemma-4-31B-it', 'gemma-4-31b-autoround', 'gemma-4-31b'], 'reasoning_parser': 'gemma4', 'tensor_parallel_size': 2, 'gpu_memory_utilization': 0.9, 'enable_extensible_kv_cache': False, 'enable_prefix_caching': True, 'language_model_only': True, 'max_num_batched_tokens': 4096, 'max_num_seqs': 1, 'async_scheduling': True, 'speculative_config': {'method': 'dflash', 'model': '/lmmodels/Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16', 'num_speculative_tokens': 63, 'draft_sample_method': 'probabilistic', 'attention_backend': 'FLASH_ATTN'}, 'compilation_config': {'mode': None, 'debug_dump_path': None, 'cache_dir': '', 'compile_cache_save_format': 'binary', 'backend': 'inductor', 'custom_ops': [], 'ir_enable_torch_wrap': None, 'splitting_ops': None, 'compile_mm_encoder': False, 'cudagraph_mm_encoder': False, 'encoder_cudagraph_token_budgets': [], 'encoder_cudagraph_max_token_budget': 5120, 'encoder_cudagraph_max_vision_items_per_batch': 0, 'encoder_cudagraph_max_frames_per_batch': None, 'cudagraph_decoder_replay': True, 'decoder_replay_cudagraph_capture_sizes': [], 'decoder_replay_trim_threshold': 768, 'compile_sizes': None, 'compile_ranges_endpoints': None, 'inductor_compile_config': {'enable_auto_functionalized_v2': False, 'combo_kernels': True, 'benchmark_combo_kernel': True}, 'inductor_passes': {}, 'cudagraph_mode': None, 'use_breakable_cudagraph': None, 'cudagraph_num_of_warmups': 0, 'cudagraph_capture_sizes': None, 'prefill_cudagraph_capture_token_sizes': [1, 2, 4, 8, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024], 'max_prefill_cudagraph_capture_tokens': None, 'decode_cudagraph_capture_request_sizes': None, 'max_decode_cudagraph_capture_requests': None, 'max_decode_cudagraph_capture_tokens': None, 'cudagraph_copy_inputs': False, 'cudagraph_specialize_lora': True, 'use_inductor_graph_partition': None, 'pass_config': {}, 'max_cudagraph_capture_size': None, 'dynamic_shapes_config': {'type': <DynamicShapesType.BACKED: 'backed'>, 'evaluate_guards': False, 'assume_32_bit_indexing': False}, 'local_cache_dir': None, 'fast_moe_cold_start': None, 'static_all_moe_layers': []}}
(EngineCore pid=37) INFO 12-29 19:52:27 [core.py:158] Initializing a V1 LLM engine (v0.35.0rc1.dev241+g3a3294feb) with config: model='/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad', speculative_config=SpeculativeConfig(method='dflash', model='/lmmodels/Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16', num_spec_tokens=63), tokenizer='/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad', skip_tokenizer_init=False, tokenizer_mode=auto, revision=None, tokenizer_revision=None, trust_remote_code=False, dtype=torch.bfloat16, max_seq_len=106496, download_dir=None, load_format=auto, tensor_parallel_size=2, pipeline_parallel_size=1, data_parallel_size=1, decode_context_parallel_size=1, dcp_comm_backend=ag_rs, disable_custom_all_reduce=False, quantization=inc, quantization_config=None, enforce_eager=False, aux_output_config=AuxOutputConfig(enable_return_routed_experts=False, max_bytes=None, object_key_prefix=None, object_store='mooncake', object_store_extra_config={}), kv_cache_dtype=auto, device_config=cuda, structured_outputs_config=StructuredOutputsConfig(backend='auto', disable_any_whitespace=False, disable_additional_properties=False, reasoning_parser='gemma4', reasoning_parser_plugin='', enable_in_reasoning=False), observability_config=ObservabilityConfig(show_hidden_metrics_for_version=None, otlp_traces_endpoint=None, collect_detailed_traces=None, per_request_spec_decode_metrics='none', kv_cache_metrics=False, kv_cache_metrics_sample=0.01, custom_histogram_buckets=None, cudagraph_metrics=False, enable_layerwise_nvtx_tracing=False, enable_mfu_metrics=False, enable_mm_processor_stats=False, enable_logging_iteration_details=False, jit_monitor_mode='warn', jit_monitor_verbose=False), seed=0, served_model_name=gemma-4-31B-it, enable_prefix_caching=True, enable_chunked_prefill=True, pooler_config=None, compilation_config={'mode': <CompilationMode.VLLM_COMPILE: 3>, 'debug_dump_path': None, 'cache_dir': '', 'compile_cache_save_format': 'binary', 'backend': 'inductor', 'custom_ops': ['none'], 'ir_enable_torch_wrap': True, 'splitting_ops': ['vllm::unified_attention_with_output', 'vllm::unified_mla_attention_with_output', 'vllm::mamba_mixer2', 'vllm::short_conv', 'vllm::zaya_cca', 'vllm::qwen4_exp_ple_short_conv', 'vllm::qwen4_exp_qsa_with_output', 'vllm::qwen4_exp_qsa_prepare_with_output', 'vllm::linear_attention', 'vllm::qwen_gdn_attention_core', 'vllm::qwen_gdn_attention_core_fused_norm_packed', 'vllm::qwen_gdn_attention_core_fused_norm_rocm', 'vllm::gdn_attention_core_xpu', 'vllm::olmo_hybrid_gdn_full_forward', 'vllm::nemotron_shortcut_gdp', 'vllm::nemotron_shortcut_sdsa_indexer', 'vllm::sparse_attn_indexer', 'vllm::rocm_aiter_sparse_attn_indexer', 'vllm::deepseek_v4_attention', 'vllm::hpc_rope_norm_forward', 'vllm::step5_csa_attention', 'vllm::unified_kv_cache_update', 'vllm::unified_mla_kv_cache_update'], 'compile_mm_encoder': False, 'cudagraph_mm_encoder': False, 'encoder_cudagraph_token_budgets': [], 'encoder_cudagraph_max_token_budget': 5120, 'encoder_cudagraph_max_vision_items_per_batch': 0, 'encoder_cudagraph_max_frames_per_batch': None, 'cudagraph_decoder_replay': True, 'decoder_replay_cudagraph_capture_sizes': [], 'decoder_replay_trim_threshold': 768, 'compile_sizes': [], 'compile_ranges_endpoints': [4096], 'inductor_compile_config': {'enable_auto_functionalized_v2': False, 'combo_kernels': True, 'benchmark_combo_kernel': True}, 'inductor_passes': {}, 'cudagraph_mode': <CUDAGraphMode.FULL_AND_PIECEWISE: (2, 1)>, 'use_breakable_cudagraph': False, 'cudagraph_num_of_warmups': 1, 'cudagraph_capture_sizes': [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 24, 25, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024], 'prefill_cudagraph_capture_token_sizes': [1, 2, 4, 8, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024], 'max_prefill_cudagraph_capture_tokens': 1024, 'decode_cudagraph_capture_request_sizes': [1], 'max_decode_cudagraph_capture_requests': 1, 'max_decode_cudagraph_capture_tokens': None, 'cudagraph_copy_inputs': False, 'cudagraph_specialize_lora': True, 'use_inductor_graph_partition': False, 'pass_config': {'fuse_norm_quant': False, 'fuse_act_quant': False, 'fuse_attn_quant': False, 'fuse_allreduce_rms': False, 'enable_qk_norm_rope_fusion': False, 'fuse_rope_kvcache_cat_mla': False, 'fuse_act_padding': False, 'fuse_qk_norm_rope_kvcache': False}, 'max_cudagraph_capture_size': 1024, 'dynamic_shapes_config': {'type': <DynamicShapesType.BACKED: 'backed'>, 'evaluate_guards': False, 'assume_32_bit_indexing': False}, 'local_cache_dir': None, 'fast_moe_cold_start': False, 'static_all_moe_layers': []}, kernel_config=KernelConfig(ir_op_priority=IrOpPriorityConfig(rms_norm=['native'], fused_add_rms_norm=['native'], gelu_and_mul_sparse=['triton', 'native'], rotary_embedding=['native'], rotary_embedding_query_only=['native']), enable_flashinfer_autotune=True, enable_flashinfer_mm_encoder_autotune=False, enable_rocm_segmented_attn_autotune=False, enable_rocm_aiter_gemm_warmup=False, enable_cutedsl_warmup=True, enable_jit_warmup=True, monokernel=False, moe_backend='auto', step5_attention_backend='native', sparse_indexer_topk_backend='auto', flashinfer_sparse_mla_kernel='auto', linear_backend='auto', linear_backend_per_quant=None, rdna_hybrid_w4a16_prefill_dequant='disable', b12x_moe_uncompressed_scales=False)
```


### Full boot log (first 200 lines)

<details><summary>First 200 lines of docker logs</summary>

```
(APIServer pid=7) INFO 12-29 19:52:07 [startup.py:38] 
(APIServer pid=7) INFO 12-29 19:52:07 [startup.py:38]        █     █     █▄   ▄█
(APIServer pid=7) INFO 12-29 19:52:07 [startup.py:38]  ▄▄ ▄█ █     █     █ ▀▄▀ █  version 0.35.0rc1.dev241+g3a3294feb
(APIServer pid=7) INFO 12-29 19:52:07 [startup.py:38]   █▄█▀ █     █     █     █  model   /lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad
(APIServer pid=7) INFO 12-29 19:52:07 [startup.py:38]    ▀▀  ▀▀▀▀▀ ▀▀▀▀▀ ▀     ▀
(APIServer pid=7) INFO 12-29 19:52:07 [startup.py:38] 
(APIServer pid=7) INFO 12-29 19:52:07 [startup.py:96] non-default args: {'model_tag': '/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad', 'chat_template': '/gemma4/chat_template.jinja', 'enable_auto_tool_choice': True, 'tool_call_parser': 'gemma4', 'host': '0.0.0.0', 'model': '/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad', 'dtype': 'bfloat16', 'max_model_len': 106496, 'served_model_name': ['gemma-4-31B-it', 'gemma-4-31b-autoround', 'gemma-4-31b'], 'reasoning_parser': 'gemma4', 'tensor_parallel_size': 2, 'gpu_memory_utilization': 0.9, 'enable_extensible_kv_cache': False, 'enable_prefix_caching': True, 'language_model_only': True, 'max_num_batched_tokens': 4096, 'max_num_seqs': 1, 'async_scheduling': True, 'speculative_config': {'method': 'dflash', 'model': '/lmmodels/Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16', 'num_speculative_tokens': 63, 'draft_sample_method': 'probabilistic', 'attention_backend': 'FLASH_ATTN'}, 'compilation_config': {'mode': None, 'debug_dump_path': None, 'cache_dir': '', 'compile_cache_save_format': 'binary', 'backend': 'inductor', 'custom_ops': [], 'ir_enable_torch_wrap': None, 'splitting_ops': None, 'compile_mm_encoder': False, 'cudagraph_mm_encoder': False, 'encoder_cudagraph_token_budgets': [], 'encoder_cudagraph_max_token_budget': 5120, 'encoder_cudagraph_max_vision_items_per_batch': 0, 'encoder_cudagraph_max_frames_per_batch': None, 'cudagraph_decoder_replay': True, 'decoder_replay_cudagraph_capture_sizes': [], 'decoder_replay_trim_threshold': 768, 'compile_sizes': None, 'compile_ranges_endpoints': None, 'inductor_compile_config': {'enable_auto_functionalized_v2': False, 'combo_kernels': True, 'benchmark_combo_kernel': True}, 'inductor_passes': {}, 'cudagraph_mode': None, 'use_breakable_cudagraph': None, 'cudagraph_num_of_warmups': 0, 'cudagraph_capture_sizes': None, 'prefill_cudagraph_capture_token_sizes': [1, 2, 4, 8, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024], 'max_prefill_cudagraph_capture_tokens': None, 'decode_cudagraph_capture_request_sizes': None, 'max_decode_cudagraph_capture_requests': None, 'max_decode_cudagraph_capture_tokens': None, 'cudagraph_copy_inputs': False, 'cudagraph_specialize_lora': True, 'use_inductor_graph_partition': None, 'pass_config': {}, 'max_cudagraph_capture_size': None, 'dynamic_shapes_config': {'type': <DynamicShapesType.BACKED: 'backed'>, 'evaluate_guards': False, 'assume_32_bit_indexing': False}, 'local_cache_dir': None, 'fast_moe_cold_start': None, 'static_all_moe_layers': []}}
(APIServer pid=7) INFO 12-29 19:52:07 [model.py:792] Resolved architecture: Gemma4ForConditionalGeneration
(APIServer pid=7) INFO 12-29 19:52:07 [model.py:2442] Using max model len 106496
(APIServer pid=7) INFO 12-29 19:52:07 [gemma4_fast_plugin.py:1257] GEMMA4_CUDA_FUSED=1: Activated custom SM86 C++/CUDA fused Gemma4 kernels
(APIServer pid=7) INFO 12-29 19:52:09 [model.py:1048] All limits of multimodal modalities supported by the model are set to 0, running in text-only mode.
(APIServer pid=7) INFO 12-29 19:52:09 [model.py:1105] Disabled mm_prefix attention mode because multimodal inputs are configuration-disabled. Attention backends without mm_prefix support may now be selected.
(APIServer pid=7) INFO 12-29 19:52:10 [model.py:792] Resolved architecture: DFlash2DraftModel
(APIServer pid=7) INFO 12-29 19:52:10 [model.py:2442] Using max model len 262144
(APIServer pid=7) INFO 12-29 19:52:10 [speculative.py:1628] Overriding draft model max model len from 262144 to 106496
(APIServer pid=7) INFO 12-29 19:52:10 [scheduler.py:396] Chunked prefill is enabled with max_num_batched_tokens=4096.
(APIServer pid=7) INFO 12-29 19:52:10 [config.py:644] Gemma4 model has heterogeneous head dimensions {'sliding_attention': 256, 'full_attention': 512}. FA4 is unavailable for this configuration, forcing TRITON_ATTN backend.
(APIServer pid=7) INFO 12-29 19:52:10 [kernel.py:601] Final IR op priority after setting platform defaults: IrOpPriorityConfig(rms_norm=['native'], fused_add_rms_norm=['native'], gelu_and_mul_sparse=['triton', 'native'], rotary_embedding=['native'], rotary_embedding_query_only=['native'])
(APIServer pid=7) WARNING 12-29 19:52:10 [vllm.py:2522] max_num_scheduled_tokens is set to 4096 based on the speculative decoding settings. This may lead to suboptimal performance. Consider increasing max_num_batched_tokens to accommodate the additional draft token slots, or decrease num_speculative_tokens.
(APIServer pid=7) INFO 12-29 19:52:21 [numa_utils.py:576] Automatic NUMA binding unavailable on this host; starting unbound. Enable debug logging for the skip reason.
(EngineCore pid=37) INFO 12-29 19:52:27 [core.py:158] Initializing a V1 LLM engine (v0.35.0rc1.dev241+g3a3294feb) with config: model='/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad', speculative_config=SpeculativeConfig(method='dflash', model='/lmmodels/Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16', num_spec_tokens=63), tokenizer='/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad', skip_tokenizer_init=False, tokenizer_mode=auto, revision=None, tokenizer_revision=None, trust_remote_code=False, dtype=torch.bfloat16, max_seq_len=106496, download_dir=None, load_format=auto, tensor_parallel_size=2, pipeline_parallel_size=1, data_parallel_size=1, decode_context_parallel_size=1, dcp_comm_backend=ag_rs, disable_custom_all_reduce=False, quantization=inc, quantization_config=None, enforce_eager=False, aux_output_config=AuxOutputConfig(enable_return_routed_experts=False, max_bytes=None, object_key_prefix=None, object_store='mooncake', object_store_extra_config={}), kv_cache_dtype=auto, device_config=cuda, structured_outputs_config=StructuredOutputsConfig(backend='auto', disable_any_whitespace=False, disable_additional_properties=False, reasoning_parser='gemma4', reasoning_parser_plugin='', enable_in_reasoning=False), observability_config=ObservabilityConfig(show_hidden_metrics_for_version=None, otlp_traces_endpoint=None, collect_detailed_traces=None, per_request_spec_decode_metrics='none', kv_cache_metrics=False, kv_cache_metrics_sample=0.01, custom_histogram_buckets=None, cudagraph_metrics=False, enable_layerwise_nvtx_tracing=False, enable_mfu_metrics=False, enable_mm_processor_stats=False, enable_logging_iteration_details=False, jit_monitor_mode='warn', jit_monitor_verbose=False), seed=0, served_model_name=gemma-4-31B-it, enable_prefix_caching=True, enable_chunked_prefill=True, pooler_config=None, compilation_config={'mode': <CompilationMode.VLLM_COMPILE: 3>, 'debug_dump_path': None, 'cache_dir': '', 'compile_cache_save_format': 'binary', 'backend': 'inductor', 'custom_ops': ['none'], 'ir_enable_torch_wrap': True, 'splitting_ops': ['vllm::unified_attention_with_output', 'vllm::unified_mla_attention_with_output', 'vllm::mamba_mixer2', 'vllm::short_conv', 'vllm::zaya_cca', 'vllm::qwen4_exp_ple_short_conv', 'vllm::qwen4_exp_qsa_with_output', 'vllm::qwen4_exp_qsa_prepare_with_output', 'vllm::linear_attention', 'vllm::qwen_gdn_attention_core', 'vllm::qwen_gdn_attention_core_fused_norm_packed', 'vllm::qwen_gdn_attention_core_fused_norm_rocm', 'vllm::gdn_attention_core_xpu', 'vllm::olmo_hybrid_gdn_full_forward', 'vllm::nemotron_shortcut_gdp', 'vllm::nemotron_shortcut_sdsa_indexer', 'vllm::sparse_attn_indexer', 'vllm::rocm_aiter_sparse_attn_indexer', 'vllm::deepseek_v4_attention', 'vllm::hpc_rope_norm_forward', 'vllm::step5_csa_attention', 'vllm::unified_kv_cache_update', 'vllm::unified_mla_kv_cache_update'], 'compile_mm_encoder': False, 'cudagraph_mm_encoder': False, 'encoder_cudagraph_token_budgets': [], 'encoder_cudagraph_max_token_budget': 5120, 'encoder_cudagraph_max_vision_items_per_batch': 0, 'encoder_cudagraph_max_frames_per_batch': None, 'cudagraph_decoder_replay': True, 'decoder_replay_cudagraph_capture_sizes': [], 'decoder_replay_trim_threshold': 768, 'compile_sizes': [], 'compile_ranges_endpoints': [4096], 'inductor_compile_config': {'enable_auto_functionalized_v2': False, 'combo_kernels': True, 'benchmark_combo_kernel': True}, 'inductor_passes': {}, 'cudagraph_mode': <CUDAGraphMode.FULL_AND_PIECEWISE: (2, 1)>, 'use_breakable_cudagraph': False, 'cudagraph_num_of_warmups': 1, 'cudagraph_capture_sizes': [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 24, 25, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024], 'prefill_cudagraph_capture_token_sizes': [1, 2, 4, 8, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1024], 'max_prefill_cudagraph_capture_tokens': 1024, 'decode_cudagraph_capture_request_sizes': [1], 'max_decode_cudagraph_capture_requests': 1, 'max_decode_cudagraph_capture_tokens': None, 'cudagraph_copy_inputs': False, 'cudagraph_specialize_lora': True, 'use_inductor_graph_partition': False, 'pass_config': {'fuse_norm_quant': False, 'fuse_act_quant': False, 'fuse_attn_quant': False, 'fuse_allreduce_rms': False, 'enable_qk_norm_rope_fusion': False, 'fuse_rope_kvcache_cat_mla': False, 'fuse_act_padding': False, 'fuse_qk_norm_rope_kvcache': False}, 'max_cudagraph_capture_size': 1024, 'dynamic_shapes_config': {'type': <DynamicShapesType.BACKED: 'backed'>, 'evaluate_guards': False, 'assume_32_bit_indexing': False}, 'local_cache_dir': None, 'fast_moe_cold_start': False, 'static_all_moe_layers': []}, kernel_config=KernelConfig(ir_op_priority=IrOpPriorityConfig(rms_norm=['native'], fused_add_rms_norm=['native'], gelu_and_mul_sparse=['triton', 'native'], rotary_embedding=['native'], rotary_embedding_query_only=['native']), enable_flashinfer_autotune=True, enable_flashinfer_mm_encoder_autotune=False, enable_rocm_segmented_attn_autotune=False, enable_rocm_aiter_gemm_warmup=False, enable_cutedsl_warmup=True, enable_jit_warmup=True, monokernel=False, moe_backend='auto', step5_attention_backend='native', sparse_indexer_topk_backend='auto', flashinfer_sparse_mla_kernel='auto', linear_backend='auto', linear_backend_per_quant=None, rdna_hybrid_w4a16_prefill_dequant='disable', b12x_moe_uncompressed_scales=False)
(EngineCore pid=37) INFO 12-29 19:52:27 [multiproc_executor.py:192] DP group leader: node_rank=0, node_rank_within_dp=0, master_addr=127.0.0.1, mq_connect_ip=<LAN_IP> (local), world_size=2, local_world_size=2
(Worker pid=62) INFO 12-29 19:52:34 [parallel_state.py:1981] world_size=2 rank=0 local_rank=0 distributed_init_method=file:///tmp/vllm_dist_81ee2f4706854abea6e56d8331e1ee88 backend=nccl
(Worker pid=61) INFO 12-29 19:52:34 [parallel_state.py:1981] world_size=2 rank=1 local_rank=1 distributed_init_method=file:///tmp/vllm_dist_81ee2f4706854abea6e56d8331e1ee88 backend=nccl
(Worker pid=62) INFO 12-29 19:52:35 [pynccl.py:148] vLLM is using nccl==2.30.7
(Worker pid=62) WARNING 12-29 19:52:35 [symm_mem.py:71] SymmMemCommunicator: Device capability 8.6 not supported, communicator is not available.
(Worker pid=61) WARNING 12-29 19:52:35 [symm_mem.py:71] SymmMemCommunicator: Device capability 8.6 not supported, communicator is not available.
(Worker pid=62) WARNING 12-29 19:52:35 [flashinfer_all_reduce.py:467] FlashInfer All Reduce is disabled because it is not supported for world_size=2.
(Worker pid=61) WARNING 12-29 19:52:35 [flashinfer_all_reduce.py:467] FlashInfer All Reduce is disabled because it is not supported for world_size=2.
(Worker pid=62) INFO 12-29 19:52:35 [cuda_communicator.py:386] Using ['CUSTOM', 'PYNCCL'] all-reduce backends (in dispatch order) for group 'tp:0' out of potential backends: ['FLASHINFER_PCIE_IPC', 'FLASHINFER', 'NCCL_SYMM_MEM', 'QUICK_REDUCE', 'AITER_CUSTOM', 'CUSTOM', 'SYMM_MEM', 'PYNCCL'].
(Worker pid=62) INFO 12-29 19:52:35 [parallel_state.py:2465] rank 0 in world size 2 is assigned as DP rank 0, PP rank 0, PCP rank 0, TP rank 0, ETP rank 0, EP rank N/A, EPLB rank N/A
(Worker pid=61) INFO 12-29 19:52:35 [cuda.py:240] NVIDIA Confidential Computing not detected via NVML
(Worker pid=62) INFO 12-29 19:52:35 [cuda.py:240] NVIDIA Confidential Computing not detected via NVML
(Worker pid=61) INFO 12-29 19:52:35 [gemma4_fast_plugin.py:1257] GEMMA4_CUDA_FUSED=1: Activated custom SM86 C++/CUDA fused Gemma4 kernels
(Worker pid=62) INFO 12-29 19:52:35 [gemma4_fast_plugin.py:1257] GEMMA4_CUDA_FUSED=1: Activated custom SM86 C++/CUDA fused Gemma4 kernels
(Worker pid=62) INFO 12-29 19:52:37 [hq_spec_lookup.py:404] HQ_SPEC_LOOKUP: a request whose last 16 tokens repeat drafts its own text (4 near the place it had reached, after a break), in the drafter's slots once the text was right against the drafter (greedy requests)
(Worker pid=61) INFO 12-29 19:52:37 [hq_spec_lookup.py:404] HQ_SPEC_LOOKUP: a request whose last 16 tokens repeat drafts its own text (4 near the place it had reached, after a break), in the drafter's slots once the text was right against the drafter (greedy requests)
(Worker_TP0 pid=62) INFO 12-29 19:52:37 [model_runner.py:454] Loading model from scratch...
(Worker_TP0 pid=62) INFO 12-29 19:52:37 [model.py:1105] Disabled mm_prefix attention mode because multimodal inputs are configuration-disabled. Attention backends without mm_prefix support may now be selected.
(Worker_TP1 pid=61) INFO 12-29 19:52:37 [gemma4_fast_plugin.py:1583] GEMMA4_FA2_SWA=1: Enabled native SM86 FlashAttention-2 dispatch for head_size<=256 layers
(Worker_TP0 pid=62) INFO 12-29 19:52:37 [gemma4_fast_plugin.py:1583] GEMMA4_FA2_SWA=1: Enabled native SM86 FlashAttention-2 dispatch for head_size<=256 layers
(Worker_TP0 pid=62) INFO 12-29 19:52:37 [base_loader.py:149] Initializing model took 0.546224 seconds
(Worker_TP0 pid=62) INFO 12-29 19:52:37 [weight_utils.py:1091] Filesystem type for checkpoints: EXT4. Checkpoint size: 17.87 GiB. Available RAM: 24.12 GiB.
(Worker_TP0 pid=62) INFO 12-29 19:52:37 [weight_utils.py:1114] Auto-prefetch is disabled because the filesystem (EXT4) is not a recognized network FS (NFS/Lustre). If you want to force prefetching, start vLLM with --safetensors-load-strategy=prefetch.
Loading safetensors checkpoint shards:   0% Completed | 0/10 [00:00<?, ?it/s]
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.0.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.0.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.0.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.0.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.1.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.1.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.1.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.1.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.2.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.2.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.2.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.2.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.3.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.3.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.3.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.3.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.4.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.4.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.4.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.4.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.5.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.5.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.5.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.5.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.6.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.6.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.6.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.6.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.7.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.7.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.7.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.7.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.8.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.10.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.8.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
Loading safetensors checkpoint shards:  10% Completed | 1/10 [00:00<00:07,  1.18it/s]
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.10.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.10.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.10.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.11.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.11.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.11.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.11.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.12.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.12.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.12.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:38 [utils.py:344] Attempted to load weight layers.12.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.13.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.13.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.13.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.13.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.14.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.14.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.14.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.14.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.15.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.15.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.15.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.15.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.16.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.16.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.16.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.16.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.8.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.8.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.9.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.9.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.9.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
Loading safetensors checkpoint shards:  20% Completed | 2/10 [00:01<00:04,  1.63it/s]
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.9.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.17.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.17.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.17.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.17.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.18.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.18.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.18.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.19.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.18.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.19.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.19.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.20.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.19.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.20.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.20.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.21.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.20.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.21.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.21.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.22.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.21.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.22.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.22.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.23.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.22.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.23.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.23.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.24.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.23.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.24.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.24.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.25.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.24.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
Loading safetensors checkpoint shards:  30% Completed | 3/10 [00:01<00:03,  1.97it/s]
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.25.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.25.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.25.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.26.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.26.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.26.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.27.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.26.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.27.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.27.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.28.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.27.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.28.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.28.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.29.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.28.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.29.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.29.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.30.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.29.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.30.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.30.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.31.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.30.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.31.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.31.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.32.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.31.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.32.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.32.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:39 [utils.py:344] Attempted to load weight layers.32.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.33.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
Loading safetensors checkpoint shards:  40% Completed | 4/10 [00:02<00:02,  2.22it/s]
(Worker_TP0 pid=62) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.33.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.33.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.34.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.33.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.34.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.34.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.35.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.34.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.35.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.35.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.36.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.35.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.36.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.36.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.37.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.36.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP1 pid=61) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.37.mlp.down_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
(Worker_TP0 pid=62) WARNING 12-29 19:52:40 [utils.py:344] Attempted to load weight layers.37.self_attn.o_proj.scales with dtype torch.float16 into parameter with dtype torch.bfloat16
```

</details>

## Engine configuration (resolved)

### Shipped-recipe comparison

- ⚠️ **Unrecognised — not a shipped recipe.** container carries no docker-compose project labels (started by `docker run`, or by hand)
- There is nothing to diff against, so the flags are reported raw. Every value here is the reporter's own configuration, not a club-3090 default.
- **Launch flags extracted from `.Config.Cmd`** (20):

```
--<positional> vllm serve /lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad
--async-scheduling
--chat-template /gemma4/chat_template.jinja
--compilation-config {"prefill_cudagraph_capture_token_sizes":[1,2,4,8,16,24,32,48,64,96,128,192,256,384,512,768,1024]}
--dtype bfloat16
--enable-auto-tool-choice
--enable-prefix-caching
--gpu-memory-utilization 0.90
--host 0.0.0.0
--language-model-only
--max-model-len 106496
--max-num-batched-tokens 4096
--max-num-seqs 1
--no-enable-extensible-kv-cache
--port 8000
--reasoning-parser gemma4
--served-model-name gemma-4-31B-it gemma-4-31b-autoround gemma-4-31b
--speculative-config {"method":"dflash","model":"/lmmodels/Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16","num_speculative_tokens":63,"…
--tensor-parallel-size 2
--tool-call-parser gemma4
```

### Container config (`docker inspect`)

- **Container:** `vllm-gemma4-fast` (state: running, engine kind: `vllm`)
- **Image:** `ghcr.io/syv-ai/hyperqwen-qwen4:latest`
- **Entrypoint:** `bash qwen4/docker-entrypoint.sh`
- **Cmd:**

```
vllm serve /lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad
--served-model-name gemma-4-31B-it gemma-4-31b-autoround gemma-4-31b
--host 0.0.0.0
--port 8000
--tensor-parallel-size 2
--dtype bfloat16
--max-model-len 106496
--max-num-seqs 1
--max-num-batched-tokens 4096
--gpu-memory-utilization 0.90
--language-model-only
--no-enable-extensible-kv-cache
--async-scheduling
--enable-prefix-caching
--chat-template /gemma4/chat_template.jinja
--enable-auto-tool-choice
--tool-call-parser gemma4
--reasoning-parser gemma4
--compilation-config {"prefill_cudagraph_capture_token_sizes":[1,2,4,8,16,24,32,48,64,96,128,192,256,384,512,768,1024]}
--speculative-config {"method":"dflash","model":"/lmmodels/Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16","num_speculative_tokens":63,"draft_sample_method":"probabilistic","attention_backend":"F…
```
- **Env (allowlist — 8 shown, 0 set-but-empty, 20 withheld):** an env var must MATCH the allowlist to print; this holds under `--no-redact` too.

```
CUDA_VISIBLE_DEVICES=0,1
HF_HUB_OFFLINE=1
NCCL_P2P_LEVEL=NVL
NVIDIA_VISIBLE_DEVICES=all
PYTHONPATH=/gemma4/custom_kernels
PYTORCH_CUDA_ALLOC_CONF=max_split_size_mb:512
VLLM_LOG_STATS_INTERVAL=2
VLLM_NO_USAGE_STATS=1
```

### Engine-resolved values (engine's own startup dump)

```
(APIServer pid=7) INFO 12-29 19:52:07 [startup.py:96] non-default args: {'model_tag': '/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad', 'chat_template': '/gemma4/chat_template.jinja', 'enable_auto_tool_choice': True, 'tool_call_parser': 'gem…
(EngineCore pid=37) INFO 12-29 19:52:27 [core.py:158] Initializing a V1 LLM engine (v0.35.0rc1.dev241+g3a3294feb) with config: model='/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad', speculative_config=SpeculativeConfig(method='dflash', mode…
(EngineCore pid=37) INFO 12-29 19:52:44 [utils.py:428] Using LBNHC KV cache layout.
(EngineCore pid=37) INFO 12-29 19:53:22 [kv_cache_utils.py:1218] GPU KV cache size: 106,879 tokens, Maximum concurrency for 106,496 tokens per request: 1.00x
```

_Elided. Re-run with `--engine-args` for the engine's full startup dump._

## Recent failed boot attempts

_No recently-exited vLLM or llama.cpp containers found._

## verify-full.sh output

<details><summary>verify-full output</summary>

```
Running FULL functional test against http://127.0.0.1:8030
  model=gemma-4-31B-it  container=vllm-gemma4-fast  engine=vllm
  thinking-control=enable_thinking  off={"enable_thinking": false}  on={"enable_thinking": true}

[1/11] Server reachable on /v1/models ...
  ✓ server is serving
[2/11] Genesis patches applied ...
  ⊘ not applicable — this container doesn't load Genesis (no Genesis mount, no GENESIS_* setting) (skipped)
[warmup] priming engine (cold cudagraph/JIT, up to 180s, not scored) ...
[warmup] engine warm
[3/11] Basic completion — capital of France ...
  ✓ reply contains 'Paris'
[4/11] Tool calling ...
  ✓ tool_calls[] populated with get_weather
[5/11] Streaming (SSE) ...
  ✓ streamed 12 chunks, 74 chars:  Code has one small flaw, Hours spent searching for it, Fixed by one comma. ...
[6/11] Streaming tool-calls (thinking-on) ...
  ✓ streamed delta.tool_calls (get_weather) + finish_reason=tool_calls, no <tool_call> leak
[7/11] Thinking / reasoning mode ...
  ✓ reasoning 278 chars, content 5 chars (finish=stop)
    reasoning: *   Departure time: 14:35     *   Trip duration: 3 hours and...
    content:   17:48...
[8/11] Thinking ends — an explicit budget is enforced, the slug default reaches requests that send none ...
  ⊘ engine vllm: this step reads QEngine's thinking counters and does not check this engine's budget (scripts/probe-effort-budget.sh checks vLLM and SGLang budgets) (skipped)
[9/11] Output quality / cascade detection (2K-token completion) ...
  ✓ output OK — 8899 chars, variety=0.630, max_line_repeat=0, finish=length
[10/11] MTP acceptance length threshold ...
  ✓ MTP acceptance length = 4.84 (>=2.0 — spec-decode contributing)
[11/11] Vision / multimodal (image ground truth) ...
  ⊘ endpoint is not multimodal ({"message": "At most 0 image(s) may be provided in one prompt. (parameter=image)", "type": "BadRequestError", "param": "image", "code": 400}) (skipped)

All checks passed. Stack is ready for full-functionality use.
```

</details>

## verify-stress.sh output

<details><summary>verify-stress output (7 boundary checks incl. Cliff 2 needle recall)</summary>

```
Running STRESS / boundary test against http://127.0.0.1:8030
  model=gemma-4-31B-it  container=vllm-gemma4-fast  engine=vllm
  This script does the heavy stuff (longctx needle ladder + ~25K-token tool prefill).
  NIAH rungs are a CEILING/ADDRESSABILITY check (salted uniform haystack), not a recall benchmark (#1017).
  For the fast functional smoke (~2 min), use verify-full.sh instead.

[1/8] Long-context needle small rungs (10K / 30K) ...
    ✓   9699 tokens: recalled 'sapphire chinchilla 10' (got: sapphire chinchilla 10 )  prefill=2423.1 t/s (4s)
    ✓  28898 tokens: recalled 'emerald falcon 94' (got: emerald falcon 94 )  prefill=2135.8 t/s (14s)
  ✓ all long-ctx depths recalled secret correctly
[2/8] Tool response prefill OOM (~25K-token mock tool response) ...
  ✓ tool prefill OK — text response (708 chars, finish=stop)
[3/8] IDE-agent one-shot prompt (sys + tool schemas + user request) ...
  ✓ IDE-agent one-shot OK — 21 completion tokens (0 chars), finish=stop
[4/8] Multi-turn agent prompt (sys + tools + 4-turn history) ...
  ✓ multi-turn agent OK
[5/8] LCB-coding shape (LeetCode-style problem + structured plan) ...
  ✓ LCB-coding shape OK
[6/8] Reasoning-heavy (math problem + max_tokens=8192) ...
  ✓ reasoning-heavy OK — 1581 completion tokens
[7/8] Long-context needle large rungs (60K / 90K — Cliff 2 territory) ...
    ✓  57698 tokens: recalled 'amber axolotl 52' (got: amber axolotl 52 )  prefill=1784.4 t/s (32s)
    ✓  89697 tokens: recalled 'sapphire falcon 70' (got: sapphire falcon 70 )  prefill=1518.9 t/s (59s)
  ✓ all long-ctx depths recalled secret correctly
[8/8] Context ceiling ladder (staggered NIAH from ~95000 → ~0.92 × n_ctx) ...
    n_ctx=106496  ladder: 95000 → 97976 (2 rungs)
    calibrated: scale=100 → 6417 tokens (tok/scale_unit=64.17)
    VRAM free (ladder start): 1235 MB
    ✓ rung 1/2: target=95K  actual=94K tok (89%)  recalled 'amber narwhal 57'  prefill=1469.3 t/s (65s)  VRAM_free=1235MB
    ✓ rung 2/2: target=97K  actual=97K tok (91%)  recalled 'turquoise iguana 25'  prefill=1463.2 t/s (67s)  VRAM_free=1235MB

  ✓ ceiling ladder: all 2 rungs passed — fillable to 97762 tok (91% of n_ctx=106496)
    VRAM: 1235 → 1235 MB (Δ -0 MB across ladder, margin threshold=1024 MB)

  boundary checks  6/6 passed  (tool-prefill OOM, agent shapes, reasoning-heavy, VRAM ceiling)
  recall ladder    3/3 passed  (uniform-haystack: ADDRESSABILITY, not retrieval
                     quality — do not quote beside NIAH/RULER scores. #1017)

All stress / boundary checks passed. KV-cache and prefill paths are sound for the deployed config.
```

</details>

## soak-test.sh (SOAK_MODE=continuous) output

<details><summary>soak-test stdout (5-session × 5-turn ramping conversation, ~25 min)</summary>

```
[soak] decode-rate source: ENGINE counter — http://127.0.0.1:8030/metrics vllm:request_time_per_output_token_seconds (computed over the engine's own decode steps; client-side SSE timing is the fallback)
[soak] running soak test against http://127.0.0.1:8030 (model=gemma-4-31B-it, container=vllm-gemma4-fast)
[soak] mode=continuous sessions=5 turns=5 max_growth=200MiB timeout=1800s
[soak] output=results/report-soak-20261229-195931
[soak] session 1/5
[soak]   turn 1/5: status=200 wall=218ms ttft=162ms decode_tps=234.122 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 2/5: status=200 wall=2495ms ttft=2452ms decode_tps=151.986 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 3/5: status=200 wall=3364ms ttft=3204ms decode_tps=82.048 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 4/5: status=200 wall=4699ms ttft=4610ms decode_tps=99.483 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 5/5: status=200 wall=12877ms ttft=9174ms decode_tps=139.774 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak] warm baseline after session 1: 45759 MiB
[soak] session 2/5
[soak]   turn 1/5: status=200 wall=131ms ttft=93ms decode_tps=233.566 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 2/5: status=200 wall=199ms ttft=157ms decode_tps=163.155 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 3/5: status=200 wall=281ms ttft=120ms decode_tps=89.653 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 4/5: status=200 wall=258ms ttft=168ms decode_tps=104.084 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 5/5: status=200 wall=3683ms ttft=153ms decode_tps=136.395 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak] session 3/5
[soak]   turn 1/5: status=200 wall=114ms ttft=75ms decode_tps=306.339 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 2/5: status=200 wall=198ms ttft=156ms decode_tps=163.22 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 3/5: status=200 wall=280ms ttft=120ms decode_tps=89.689 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 4/5: status=200 wall=214ms ttft=169ms decode_tps=133.592 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 5/5: status=200 wall=2878ms ttft=153ms decode_tps=135.596 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak] session 4/5
[soak]   turn 1/5: status=200 wall=113ms ttft=74ms decode_tps=307.388 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 2/5: status=200 wall=200ms ttft=157ms decode_tps=163.394 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 3/5: status=200 wall=280ms ttft=120ms decode_tps=89.523 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 4/5: status=200 wall=258ms ttft=168ms decode_tps=103.845 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 5/5: status=200 wall=3545ms ttft=154ms decode_tps=150.849 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak] session 5/5
[soak]   turn 1/5: status=200 wall=112ms ttft=74ms decode_tps=307.871 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 2/5: status=200 wall=200ms ttft=157ms decode_tps=163.332 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 3/5: status=200 wall=280ms ttft=120ms decode_tps=89.676 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 4/5: status=200 wall=213ms ttft=168ms decode_tps=132.995 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)
[soak]   turn 5/5: status=200 wall=4105ms ttft=154ms decode_tps=141.386 vram=45759MiB (engine-reported: /metrics time_per_output_token_seconds)

[soak] summary
[soak]   verdict              PASS
[soak]   boot_vram_mib        45759
[soak]   max_vram_mib         45759
[soak]   max_growth_mib       0 / 200
[soak]   errors               0
[soak]   silent_empty         0 / 25 (0.0%)
[soak]   p50_decode_tps       139.77
[soak]   decode_basis         25 engine-reported (prom-tpot) of 25
[soak]   p95_ttft_ms          4329
[soak]   tps_retention        100.0%
[soak]   note                 PASS = no failure signal on this sample;
[soak]                        not patch validation (topology alone can
[soak]                        sidestep what overlays target). See
[soak]                        scripts/soak-test.sh --help and docs/CLIFFS.md.
[soak] artifacts: results/report-soak-20261229-195931
```

</details>

**Soak summary** (`results/report-soak-20261229-195931/summary.md`):

# Soak test summary

- Verdict: **PASS**
- Boot VRAM baseline: 45759 MiB
- Max VRAM observed: 45759 MiB
- Max growth observed: 0 MiB
- Sessions completed: 5
- Request errors: 0
- Silent-empty turns (HTTP 200 + 0 completion tokens): 0 / 25 (0.0%)
- Decode-window basis: 25 engine-reported (prom-tpot) of 25 turn(s). The decode percentiles and retention below are computed over the 25 turn(s) carrying a decode figure — that is the denominator; turns without one are excluded rather than counted as zero.

| Metric | Value |
|---|---:|
| p50 decode TPS | 139.77 |
| p95 decode TPS | 307.18 |
| first-5 median TPS | 139.77 |
| last-5 median TPS | 139.77 |
| TPS retention | 100.0% |
| p50 TTFT | 156 ms |
| p95 TTFT | 4329 ms |
| TTFT first/last ratio | 1.00x |
| VRAM oscillation | 0 MiB |

## Recommendation

- Runtime VRAM growth and throughput retention stayed within v1 soak thresholds.

## bench.sh output

<details><summary>bench output (3 warmups + 5 measured per prompt)</summary>

```

========== CONFIG FINGERPRINT ==========
  endpoint       : http://127.0.0.1:8030  (mode=chat)
  model          : gemma-4-31B-it
  serving pid    : 21945 (largest process in container vllm-gemma4-fast)
  log source     : docker
  GPUs measured  : all (2 card(s); the serving process uses every card)
  served ctx     : 106496
  served ctx src : models
capture: KV cache type unavailable (not in argv, /props or the boot log)
  moe-cache cfg  : moe_cache_cap=<unset> RESERVE_MB=<unset> ADMIT_AFTER=<unset> THROTTLE=<unset> MAX_BATCH=<unset> STATS=<unset>
  CPU offload    : not detected (moe-cache captures skipped)

========== SYSTEM RAM ==========
  mem_total_gib=31.3 mem_available_gib=21.7 server_rss_gib=2.8 swap_total_gib=8.0 swap_used_gib=0.2 server_swap_mib=0
  swap check     : PASS (no serving-process pages in swap)
[bench] sampler: temperature=0.6  top_p=0.95  top_k=20  min_p=0.0
[bench] narrative run 1/5: 1000 tok in 6.2s (160.77 decode TPS, ttft 26ms)
[bench] narrative run 2/5: 1000 tok in 6.0s (166.97 decode TPS, ttft 34ms)
[bench] narrative run 3/5: 1000 tok in 5.9s (169.96 decode TPS, ttft 26ms)
[bench] narrative run 4/5: 988 tok in 5.9s (168.26 decode TPS, ttft 34ms)
[bench] narrative run 5/5: 1000 tok in 6.1s (165.34 decode TPS, ttft 34ms)
[bench] code run 1/5: 800 tok in 2.9s (275.45 decode TPS, ttft 26ms)
[bench] code run 2/5: 800 tok in 2.7s (302.49 decode TPS, ttft 38ms)
[bench] code run 3/5: 800 tok in 2.6s (306.37 decode TPS, ttft 36ms)
[bench] code run 4/5: 800 tok in 2.9s (276.89 decode TPS, ttft 37ms)
[bench] code run 5/5: 800 tok in 2.9s (279.46 decode TPS, ttft 26ms)
[bench] capture: tokenizer ratio 1.35 tok/word (haystacks sized by measured tokens, not words)
[bench] prefill-10k run 1/3: 9646 prompt tok, 1346.8 prefill tok/s, ttft 7162ms
[bench] prefill-10k run 2/3: 9646 prompt tok, 2436.8 prefill tok/s, ttft 3959ms
[bench] prefill-10k run 3/3: 10003 prompt tok, 2414.2 prefill tok/s, ttft 4143ms
[bench] prefill-90k run 1/1: 86665 prompt tok, 1505.5 prefill tok/s, ttft 57566ms

========== NARRATIVE (prompt=65 chars, max_tokens=1000) ==========
=== warmups (3) ===
  warm-1     wall=  5.98s  ttft=    27ms  toks=1000  wall_TPS=167.26  decode_TPS=168.03
  warm-2     wall=  6.24s  ttft=    33ms  toks= 976  wall_TPS=156.53  decode_TPS=157.36
  warm-3     wall=  6.38s  ttft=    33ms  toks=1000  wall_TPS=156.65  decode_TPS=157.47

=== measured (5) ===
  run-1      wall=  6.25s  ttft=    26ms  toks=1000  wall_TPS=160.12  decode_TPS=160.77
  run-2      wall=  6.02s  ttft=    34ms  toks=1000  wall_TPS=166.02  decode_TPS=166.97
  run-3      wall=  5.91s  ttft=    26ms  toks=1000  wall_TPS=169.20  decode_TPS=169.96
  run-4      wall=  5.91s  ttft=    34ms  toks= 988  wall_TPS=167.28  decode_TPS=168.26
  run-5      wall=  6.08s  ttft=    34ms  toks=1000  wall_TPS=164.42  decode_TPS=165.34

=== summary [narrative] (n=5) ===
  wall_TPS       mean= 165.41   std=  3.44   CV= 2.1%   min=160.12   max=169.20
  decode_TPS     mean= 166.26   std=  3.51   CV= 2.1%   min=160.77   max=169.96
  TTFT          mean=    31ms  std=    4ms  min=26ms  max=34ms
  n-usable      5/5  (runs with >= 250 tokens, 25% of max_tokens=1000)
  PP tok/s       n/a (engine-log scrape suppressed: prompt is 27 tok (< 1000) - the engine averages prompt throughput over a ~10 s window, and a prompt this short cannot fill one)
                 the trustworthy prefill number is the client-side `prefill tok/s` summary (prompt_tokens/TTFT, cache-busted)

========== CODE (prompt=78 chars, max_tokens=800) ==========
=== warmups (3) ===
  warm-1     wall=  2.95s  ttft=    26ms  toks= 800  wall_TPS=270.94  decode_TPS=273.37
  warm-2     wall=  3.02s  ttft=    26ms  toks= 800  wall_TPS=264.89  decode_TPS=267.22
  warm-3     wall=  2.49s  ttft=    37ms  toks= 800  wall_TPS=320.98  decode_TPS=325.81

=== measured (5) ===
  run-1      wall=  2.93s  ttft=    26ms  toks= 800  wall_TPS=273.04  decode_TPS=275.45
  run-2      wall=  2.68s  ttft=    38ms  toks= 800  wall_TPS=298.20  decode_TPS=302.49
  run-3      wall=  2.65s  ttft=    36ms  toks= 800  wall_TPS=302.16  decode_TPS=306.37
  run-4      wall=  2.93s  ttft=    37ms  toks= 800  wall_TPS=273.37  decode_TPS=276.89
  run-5      wall=  2.89s  ttft=    26ms  toks= 800  wall_TPS=276.96  decode_TPS=279.46

=== summary [code] (n=5) ===
  wall_TPS       mean= 284.74   std= 14.24   CV= 5.0%   min=273.04   max=302.16
  decode_TPS     mean= 288.13   std= 15.01   CV= 5.2%   min=275.45   max=306.37
  TTFT          mean=    33ms  std=    6ms  min=26ms  max=38ms
  n-usable      5/5  (runs with >= 200 tokens, 25% of max_tokens=800)
  PP tok/s       n/a (engine-log scrape suppressed: prompt is 26 tok (< 1000) - the engine averages prompt throughput over a ~10 s window, and a prompt this short cannot fill one)
                 the trustworthy prefill number is the client-side `prefill tok/s` summary (prompt_tokens/TTFT, cache-busted)

========== PREFILL-10K (target=10000 prompt tokens, max_tokens=16 warm-up / 128 measured, cache-busted: fresh haystack per run) ==========
=== warmups (1) ===
  warm-1     wall=  4.12s  ttft=  4077ms  prompt_toks=  9891  PP_tok/s=2425.97
  [calibrated: 9891 tok at request=10000 → measured runs request 10110]

=== measured (3) ===
  run-1      wall=  8.33s  ttft=  7162ms  prompt_toks=  9646  PP_tok/s=1346.82
  run-2      wall=  4.43s  ttft=  3959ms  prompt_toks=  9646  PP_tok/s=2436.75
  run-3      wall=  4.80s  ttft=  4143ms  prompt_toks= 10003  PP_tok/s=2414.19

=== summary [prefill-10k] (n=3) ===
  prefill tok/s  mean=2065.92   std=622.86   CV=30.1%   min=1346.82   max=2436.75
  decode tok/s @ 10k depth mean= 191.69   std= 81.15   CV=42.3%   min=109.40   max=271.65
  TTFT          mean=  5088ms  std= 1799ms  min=3959ms  max=7162ms
  PP tok/s (engine log, windowed — indicative only) mean=4882.73   std=103.38   CV= 2.1%   min=4822.50   max=5002.10

========== PREFILL-90K (target=90000 prompt tokens, max_tokens=16 warm-up / 128 measured, cache-busted: fresh haystack per run) ==========
=== warmups (1) ===
  warm-1     wall= 55.52s  ttft= 55403ms  prompt_toks= 85732  PP_tok/s=1547.42
  [calibrated: 85732 tok at request=90000 → measured runs request 94480]

=== measured (1) ===
  run-1      wall= 59.24s  ttft= 57566ms  prompt_toks= 86665  PP_tok/s=1505.50

=== summary [prefill-90k] (n=1) ===
  prefill tok/s  mean=1505.50   std=  0.00   CV= 0.0%   min=1505.50   max=1505.50
  decode tok/s @ 90k depth mean=  76.25   std=  0.00   CV= 0.0%   min=76.25   max=76.25
  TTFT          mean= 57566ms  std=    0ms  min=57566ms  max=57566ms
  PP tok/s (engine log, windowed — indicative only) mean=43319.10   std=  0.00   CV= 0.0%   min=43319.10   max=43319.10

========== CAPTURE: PCIe ==========
  decode all rx_mean=2000 rx_peak=3391 tx_mean=257 tx_peak=438 sm_mean=98.8 memctl_mean=78.9 samples=85
  decode GPU0 rx_mean=2014 rx_peak=3391 tx_mean=260 tx_peak=438 sm_mean=97.6 memctl_mean=78.2 samples=42
  decode GPU1 rx_mean=1986 rx_peak=2303 tx_mean=254 tx_peak=290 sm_mean=99.9 memctl_mean=79.5 samples=43
  prefill all rx_mean=189 rx_peak=4152 tx_mean=29 tx_peak=515 sm_mean=93.5 memctl_mean=48.1 samples=142
  prefill GPU0 rx_mean=193 rx_peak=4152 tx_mean=29 tx_peak=484 sm_mean=94.1 memctl_mean=48.5 samples=71
  prefill GPU1 rx_mean=185 rx_peak=3553 tx_mean=29 tx_peak=515 sm_mean=93.0 memctl_mean=47.8 samples=71
  note: decode and prefill PCIe traffic differ by ~100x on an offloaded MoE —
        a whole-run mean describes neither. 1 Hz under-reads bursts, so the
        PEAK is reported next to the mean, not instead of it.
  link (sampled under load, best observed):
    GPU0 gen=3/3 width=16/16
    GPU1 gen=3/3 width=16/16
    denominator: ~13391 MB/s practical for a negotiated gen3 x16 link
                 (per-lane raw x width x 0.85; NOT a theoretical peak)
    decode rx peak = 3391 MB/s = 25.3% of that denominator

========== CAPTURE: VRAM ==========
  idle=45759 MiB  peak=45759 MiB  post=45759 MiB
  leak delta (post - idle) = 0 MiB
  GPU0 22891 MiB (post-run)
  GPU1 22868 MiB (post-run)
  component split (MiB):
  CUDA0: total=22891/24576MiB(93%)
  CUDA1: total=22868/24576MiB(93%)
  host CPU busy across the run: 51.7%

========== CAPTURE: DRAFT ACCEPTANCE ==========
  fired=57 last=0.077 mean=0.423 min=0.032 max=0.871 accepted=12467 drafted=27541 accept_len_mean=3.726 accept_len_last=1.500 accept_len_min=1.250 accept_len_max=7.730

========== CAPTURE: ENGINE-SIDE TIMINGS ==========
  no print_timing lines in the log (engine may not emit them at this verbosity)

========== CAPTURE: EXPERT CACHE (moe-cache) ==========
  skipped: no CPU offload detected — nothing for an expert cache to cache.

========== CAPTURE: INTEGRITY ==========
  status: OK
  (no capture-level defect detected — this is NOT a statement about the numbers'
   quality, only that the measurement machinery did its job)
  swap check   : PASS (no serving-process pages in swap)

=== GPU state ===
0, 0 %, 22891 MiB, 24576 MiB, 242.73 W, 65
1, 0 %, 22868 MiB, 24576 MiB, 244.31 W, 61

=== Interconnect (three layers) ===
  layer 1  driver P2P grant : NVLink bridge present (topo -m reports NV#); kernel module: proprietary
  layer 2  NCCL use         : no NCCL_P2P*/NVLINK_MODE in the serving environment (engine default)
  layer 3  engine custom-AR : ENGAGED — engine initialized its custom all-reduce kernel
  verdict  : ✓ interconnect: NVLink engaged (custom all-reduce ON)

=== Last 3 SpecDecoding metrics ===
(APIServer pid=7) INFO 12-29 20:02:03 [metrics.py:136] SpecDecoding metrics: Mean acceptance length: 7.73, Accepted throughput: 36.98 tokens/s, Drafted throughput: 42.47 tokens/s, Accepted: 74 tokens, Drafted: 85 tokens, Verified: 85 tokens, Per-position acceptance rate: 1.000, 1.000, 0.818, 0.818, 0.818, 0.818, 0.545, 0.545, 0.364, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, Avg Draft acceptance rate: 87.1%
(APIServer pid=7) INFO 12-29 20:02:57 [metrics.py:136] SpecDecoding metrics: Mean acceptance length: 2.00, Accepted throughput: 0.50 tokens/s, Drafted throughput: 4.00 tokens/s, Accepted: 1 tokens, Drafted: 8 tokens, Verified: 8 tokens, Per-position acceptance rate: 1.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, Avg Draft acceptance rate: 12.5%
(APIServer pid=7) INFO 12-29 20:03:55 [metrics.py:136] SpecDecoding metrics: Mean acceptance length: 1.50, Accepted throughput: 3.50 tokens/s, Drafted throughput: 45.48 tokens/s, Accepted: 7 tokens, Drafted: 91 tokens, Verified: 91 tokens, Per-position acceptance rate: 0.357, 0.143, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, Avg Draft acceptance rate: 7.7%
```

</details>

## bench-agentic.sh output

<details><summary>bench-agentic output (1 session x 12 default turns, curve-shape estimate; ~8 min estimate)</summary>

```

========================================================================
SESSION 1/1 — 12 turns, context grows to ~29,033 tokens
========================================================================
  Turn  Prompt tok   TTFT ms  Decode TPS  Result chars
  ----- ---------- --------- ----------- -------------
  1            826       414       219.5           307  [engine 158.5 tok/s]
  2          1,028       171       317.7           249  [engine 249.7 tok/s]
  3          1,232       174       388.8           278  [engine 271.4 tok/s]
  4          1,440       177       261.4         8,353  [engine 190.9 tok/s]
  5          4,787      1454       334.0         8,912  [engine 196.9 tok/s]
  6          7,798      1388       179.9         3,106  [engine 111.9 tok/s]
  7          9,178       773       181.8         6,495  [engine 126.7 tok/s]
  8         11,304      1122       290.7         2,576  [engine 146.4 tok/s]
  9         12,643       773       417.3        25,250  [engine 119.8 tok/s]
  10        22,849      5241       228.3        17,397  [engine 127.7 tok/s]
  11        29,735      4002       196.0        21,289  [engine 110.3 tok/s]
  12        38,333      5339       120.9        21,873  [engine 121.1 tok/s]  ⚠ tool-call miss (synthetic result injected)


========================================================================
SUMMARY — multi-turn prefill stress (1 session(s) × 12 turns)
========================================================================
  tool-call misses: 1/12 turns — ramp continued via synthetic results (#255); depth/curve unaffected, but tool-call reliability is degraded at depth on this config.
  Turn  Prompt tok   TTFT ms   σ ms  Decode TPS  Notes
  ----- ---------- --------- ------ -----------  ───────────────────────────────────
  1            826       414      0       219.5  cold-start (compile/warmup — excluded from growth)
  2          1,028       171      0       317.7  warm baseline
  3          1,232       174      0       388.8  
  4          1,440       177      0       261.4  
  5          4,787      1454      0       334.0  ⚠  TTFT 8.5× warm-baseline (O(n)-like growth for this arch_class)
  6          7,798      1388      0       179.9  ⚠  TTFT 8.1× warm-baseline (O(n)-like growth for this arch_class)
  7          9,178       773      0       181.8  ⚠  TTFT 4.5× warm-baseline (O(n)-like growth for this arch_class)
  8         11,304      1122      0       290.7  ⚠  TTFT 6.6× warm-baseline (O(n)-like growth for this arch_class)
  9         12,643       773      0       417.3  ⚠  TTFT 4.5× warm-baseline (O(n)-like growth for this arch_class)
  10        22,849      5241      0       228.3  ⚠  TTFT 30.7× warm-baseline (O(n)-like growth for this arch_class)
  11        29,735      4002      0       196.0  ⚠  TTFT 23.4× warm-baseline (O(n)-like growth for this arch_class)
  12        38,333      5339      0       120.9  ⚠  TTFT 31.3× warm-baseline (O(n)-like growth for this arch_class)

────────────────────────────────────────────────────────────────────────
  TTFT growth by accumulated context (12 turns, 1 sessions):
    Turn 1 (cold):            414 ms TTFT  — compile/warmup, excluded from growth
    Turn 2 (warm base):      171 ms TTFT @ 1,028 prompt tokens
    Turn 12:                 5339 ms TTFT @ 38,333 prompt tokens
    Context grew 37.3×,  TTFT grew 31.3× (warm baseline → last turn)
    ⚠  TTFT grew near-linearly — O(n)-like accumulated-context cost for this cell.
    (Full-context O(n) growth would approach 37.3× with context)

  Note — on vLLM, Qwen3-Next-family (DeltaNet/SSM hybrid) prefix hits are block-
  granular: with prefix caching on, vLLM runs these models in mamba-cache 'align'
  mode and saves the recurrent state only at block boundaries, so the uncached tail
  of each prompt is recomputed. Session 2 replays session 1 only as far as the
  model's earlier replies came out token-identical. Prior single-card 24 GB vLLM
  Qwen3-Next observations saw degradation above ~35K tokens and timeouts around
  ~74K; treat those as informational per-arch_class guideposts. llama.cpp is not
  affected.

=== GPU state ===
0, 100 %, 22891 MiB, 24576 MiB, 278.96 W, 68
1, 100 %, 22868 MiB, 24576 MiB, 278.84 W, 65

=== Last 3 SpecDecoding metrics ===
(APIServer pid=7) INFO 12-29 20:04:15 [metrics.py:136] SpecDecoding metrics: Mean acceptance length: 2.33, Accepted throughput: 2.00 tokens/s, Drafted throughput: 12.00 tokens/s, Accepted: 4 tokens, Drafted: 24 tokens, Verified: 24 tokens, Per-position acceptance rate: 0.667, 0.667, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, Avg Draft acceptance rate: 16.7%
(APIServer pid=7) INFO 12-29 20:04:17 [metrics.py:136] SpecDecoding metrics: Mean acceptance length: 6.40, Accepted throughput: 13.50 tokens/s, Drafted throughput: 73.49 tokens/s, Accepted: 27 tokens, Drafted: 147 tokens, Verified: 147 tokens, Per-position acceptance rate: 1.000, 1.000, 1.000, 0.600, 0.600, 0.600, 0.600, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, Avg Draft acceptance rate: 18.4%
(APIServer pid=7) INFO 12-29 20:04:21 [metrics.py:136] SpecDecoding metrics: Mean acceptance length: 3.87, Accepted throughput: 21.50 tokens/s, Drafted throughput: 53.00 tokens/s, Accepted: 43 tokens, Drafted: 106 tokens, Verified: 106 tokens, Per-position acceptance rate: 0.867, 0.600, 0.533, 0.333, 0.267, 0.200, 0.067, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, 0.000, Avg Draft acceptance rate: 40.6%
```

</details>

## concurrency-probe.sh output

<details><summary>concurrency-probe output (N=1 control + N=2/4 rungs, capped at the served slots; ~5 min estimate)</summary>

```
[concurrency] served slots: 1 (detected: container max-num-seqs)
[concurrency] rung N=2 dropped — above the served slot count (1); it would measure queue wait, not concurrency.
[concurrency] rung N=4 dropped — above the served slot count (1); it would measure queue wait, not concurrency.

───────────────── concurrency rung N=1 ─────────────────
[concurrency-probe] CONCURRENCY=1 (explicit)
[concurrency-probe] URL=http://127.0.0.1:8030 model=gemma-4-31B-it N=1 rounds=3 prompt=256tok gen=256 
[concurrency-probe] sampler: temperature=0.0  top_p=1.0  top_k=0  min_p=0.0  (greedy default -- NOT comparable to bench.sh)

round    done  silent  errors  vram_MB  agg_t/s  per-strm  ttft_ms  pf_t/s  ttft_p95  tps_p05   run/wait pfxhit
[probe] VRAM measured on: GPU 0, 1 (container vllm-gemma4-fast)
    1    1/1        0       0    45759    128.4     147.9      145    1768       145    147.9    1/0       37.5
    2    1/1        0       0    45759    147.9     169.7      147    1741       147    169.7    0/0       37.5
    3    1/1        0       0    45759    135.6     153.9      147    1736       147    153.9    1/0       37.4

=== verdict (N=1) ===
  VRAM: cold 45759 -> warm 45759 MB (pool fill 0 MB, expected) -> final 45759 MB (post-warm growth 0 MB / 200)  peak 45759 MB
  VRAM peak per GPU: GPU 0 22891 MB · GPU 1 22868 MB  (GPU 0, 1 (container vllm-gemma4-fast))
  per-stream decode: 153.9 tok/s (steady) · aggregate 135.6 tok/s (1 streams) · retention 101.9% (min 98%) · floor off
  concurrent prefill: steady TTFT 147 ms (median of 1 streams) · ~1736 tok/s/stream uncached @ 256-tok prompts · agg-prefill ~1736 tok/s
  tail: TTFT p95 147 ms (vs p50 147) · slowest-decile stream 153.9 tok/s (vs median 153.9)
  engine: running 1 · waiting 0 · prefix-cache hit 37.4%
  concurrency 1 @ ~256 tok: PASS — sustained clean
  envelope row: max_num_seqs: 1  validated: { concurrency_soak: '1 @ ~0K, 154 tok/s/stream, 0 MB post-warm', vram_peak_gb: 44.7 }
RESULT N=1 ctx=256 clean=1 pass=1 mps_tps=153.86 agg_tps=135.59 retention=1.019 leak=0 vram_peak=45759 floor_ok=1 ttft_ms=147 pf_tps=1736.1 ttft_p95_ms=147 tps_p05=153.86 running=1 waiting=0 prefix_hit=37.4 cache=cold cached_toks=0 pf_agg=1736.1 vram_gpus=0,1 vram_peak_gpus=0:22891,1:22868 running_max=1 waiting_max=0 queued=0
```

</details>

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

---

_Generated by `bash scripts/report.sh`. Flags: `--verify` (verify-full), `--stress` (verify-stress, incl. the Cliff 2 needles), `--soak` (SOAK_MODE=continuous, catches Cliff 2b), `--bench` (canonical TPS), `--agentic` (multi-turn TTFT/decode curve-shape, ~8 min estimate), `--concurrency` (N=1/2/4 streams, capped at the served slots, ~5 min estimate), `--kv-agentic` (real agent workload for the KV offload tier — needs a slug booted with KV_OFFLOAD_GB, ~15 min estimate on 2x 3090 dual-fast, RAM mode), `--studio` (AI Studio / ComfyUI container log tails — for generation bugs), `--full` (all six, ~48 min estimate). Use `--no-redact` to disable redaction (internal sharing only). Exit code: 0 all-clear · 2 advisory-only · 1 hard failure._
