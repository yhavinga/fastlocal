# fastlocal

High-throughput single-user (`N=1`) local LLM inference recipes, custom SM86 (RTX 3090) CUDA/Triton kernels, and empirical benchmarks on `2× NVIDIA RTX 3090` (`sm_86` + physical NVLink `NV4`).

## Projects

- **[`gemma4-sm86-fast/`](./gemma4-sm86-fast)** — Custom SM86 CUDA C++ & Triton kernel overlay + dual-mode (`DFlash2-b16` & Google `Gemma4-MTP`) `TP=2` NVLink launcher for **`Gemma-4-31B-it`** (**168–181 tok/s** Canonical Narrative, **306–317 tok/s** Canonical Code, **306–329 tok/s** Math/Thinking, **503–634 tok/s** Code Edits, **1,618 tok/s** 78K cold prefill).
  - English overview: [`gemma4-sm86-fast/README.md`](./gemma4-sm86-fast/README.md)
  - Full Dutch engineering report: [`gemma4-sm86-fast/gemma4-z390-fastest-inference.md`](./gemma4-sm86-fast/gemma4-z390-fastest-inference.md)

## License

Apache-2.0
