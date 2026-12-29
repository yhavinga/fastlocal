# SPDX-License-Identifier: Apache-2.0
"""Zero-overhead MetaPathFinder bootstrap for Gemma-4-31B SM86 custom kernels.

Activated when PYTHONPATH includes this directory and GEMMA4_FAST != 0.
Subprocesses that never import vLLM pay 0 ms overhead.
"""

import importlib.abc
import importlib.machinery
import os
import sys

_TARGETS = {
    "vllm.model_executor.layers.quantization.hq_w8a16_op",
    "vllm.v1.worker.gpu.sample.hq_sampler",
    "vllm.v1.worker.gpu.sample.sampler",
    "vllm.v1.attention.backends.triton_attn",
    "vllm.model_executor.models.qwen3_dflash",
    "vllm.model_executor.models.qwen3_dflash2",
    "vllm.model_executor.models.gemma4",
    "vllm.model_executor.models.gemma4_mtp",
}


class _PostImportLoader(importlib.abc.Loader):
    def __init__(self, orig_loader: importlib.abc.Loader, fullname: str):
        self._orig = orig_loader
        self._fullname = fullname

    def create_module(self, spec):
        if hasattr(self._orig, "create_module"):
            return self._orig.create_module(spec)
        return None

    def exec_module(self, module):
        self._orig.exec_module(module)
        import gemma4_fast_plugin

        gemma4_fast_plugin.apply_patches_for(self._fullname, module)


class _Gemma4FastFinder(importlib.abc.MetaPathFinder):
    def __init__(self):
        self._active: set[str] = set()

    def find_spec(self, fullname, path, target=None):
        if fullname not in _TARGETS or fullname in self._active:
            return None
        self._active.add(fullname)
        try:
            for finder in sys.meta_path:
                if finder is self:
                    continue
                find_spec = getattr(finder, "find_spec", None)
                if find_spec is None:
                    continue
                spec = find_spec(fullname, path, target)
                if spec is not None and spec.loader is not None:
                    spec.loader = _PostImportLoader(spec.loader, fullname)
                    return spec
            return None
        finally:
            self._active.discard(fullname)


if os.environ.get("GEMMA4_FAST", "1").strip() != "0":
    # Mirror kernel config into HQ_GEMMA4_CFG before vllm.envs is imported so compile cache hashes it
    fused = 1 if os.environ.get("GEMMA4_CUDA_FUSED", "1").strip() == "1" else 0
    dfq = os.environ.get("GEMMA4_DFLASH_QUANT", "w4").strip().lower()
    tpscr = 1 if os.environ.get("GEMMA4_TP_LM_SCREEN", "1").strip() == "1" else 0
    fa2 = 1 if os.environ.get("GEMMA4_FA2_SWA", "1").strip() == "1" else 0
    os.environ["HQ_GEMMA4_CFG"] = f"fused={fused}_dfq={dfq}_tpscr={tpscr}_fa2={fa2}"
    sys.meta_path.insert(0, _Gemma4FastFinder())
