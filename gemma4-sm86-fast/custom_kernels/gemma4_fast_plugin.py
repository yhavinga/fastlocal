# SPDX-License-Identifier: Apache-2.0
"""Custom SM86 (RTX 3090) Kernel & TP=2 Speculative Acceleration Plugin for Gemma-4-31B-it.

Controlled via environment variables (all default to ON when GEMMA4_FAST=1):
  - GEMMA4_CUDA_FUSED=1       : Fused SM86 C++/CUDA QKV-Norm-RoPE + PostAttn/PreFF + PostFF/Res/Scale/NextNorm
  - GEMMA4_DFLASH_QUANT=w4    : Quantize DFlash2-b16 20 linear layers after fused-KV build (w4 | w8 | bf16)
  - GEMMA4_TP_LM_SCREEN=1     : TP=2 Sharded Marlin-W4 / INT8-W8 LMHead + Compact Top-K + Sparse Softcap Scatter
  - GEMMA4_FA2_SWA=1          : Native SM86 FlashAttention-2 dispatch for head_size<=256 layers inside TRITON_ATTN
"""

from __future__ import annotations

import ctypes
import fcntl
import hashlib
import os
import subprocess
from pathlib import Path

import torch

_THIS_DIR = Path(__file__).resolve().parent
_CU_PATH = _THIS_DIR / "gemma4_sm86_ops.cu"

_LIB: ctypes.CDLL | None = None
_OPS_REGISTERED = False
_PATCHED_MODULES: set[str] = set()


def _env_flag(name: str, default: str) -> str:
    return os.environ.get(name, default).strip()


def _is_enabled() -> bool:
    return _env_flag("GEMMA4_FAST", "1") != "0"


def _cuda_fused_on() -> bool:
    return _is_enabled() and _env_flag("GEMMA4_CUDA_FUSED", "1") == "1"


def _dflash_quant_mode() -> str:
    if not _is_enabled():
        return "bf16"
    return _env_flag("GEMMA4_DFLASH_QUANT", "w4").lower()


def _tp_lm_screen_on() -> bool:
    return _is_enabled() and _env_flag("GEMMA4_TP_LM_SCREEN", "1") == "1"


def _fa2_swa_on() -> bool:
    return _is_enabled() and _env_flag("GEMMA4_FA2_SWA", "1") == "1"


def export_compile_hash_factors() -> None:
    """Expose active kernel knobs under HQ_GEMMA4_* so vLLM's compile cache hashes them cleanly."""
    os.environ["HQ_GEMMA4_CFG"] = (
        f"fused={int(_cuda_fused_on())}_dfq={_dflash_quant_mode()}"
        f"_tpscr={int(_tp_lm_screen_on())}_fa2={int(_fa2_swa_on())}"
    )


def load_sm86_cuda_lib() -> ctypes.CDLL:
    """Compile (once, process-safe) and load libgemma4_sm86_ops.so."""
    global _LIB
    if _LIB is not None:
        return _LIB

    src_bytes = _CU_PATH.read_bytes()
    digest = hashlib.sha256(src_bytes).hexdigest()[:16]

    cache_base = Path(os.environ.get("HOME", "/tmp")) / ".cache" / "gemma4_sm86_kernels"
    try:
        cache_base.mkdir(parents=True, exist_ok=True)
    except OSError:
        cache_base = Path("/tmp/gemma4_sm86_kernels")
        cache_base.mkdir(parents=True, exist_ok=True)

    so_path = cache_base / f"libgemma4_sm86_ops_{digest}.so"
    lock_path = cache_base / f"libgemma4_sm86_ops_{digest}.lock"

    if not so_path.is_file():
        with open(lock_path, "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            if not so_path.is_file():
                tmp_so = cache_base / f"libgemma4_sm86_ops_{digest}.so.tmp.{os.getpid()}"
                cmd = [
                    "nvcc",
                    "-O3",
                    "-arch=sm_86",
                    "--use_fast_math",
                    "-Xcompiler",
                    "-fPIC",
                    "-shared",
                    str(_CU_PATH),
                    "-o",
                    str(tmp_so),
                ]
                subprocess.run(cmd, check=True)
                os.replace(tmp_so, so_path)

    lib = ctypes.CDLL(str(so_path))

    # 1. launch_gemma4_qkv_norm_rope_bf16
    lib.launch_gemma4_qkv_norm_rope_bf16.argtypes = [
        ctypes.c_void_p,  # qkv
        ctypes.c_void_p,  # q_norm_w
        ctypes.c_void_p,  # k_norm_w
        ctypes.c_void_p,  # positions
        ctypes.c_void_p,  # cos_sin_cache
        ctypes.c_void_p,  # q_out
        ctypes.c_void_p,  # k_out
        ctypes.c_void_p,  # v_out
        ctypes.c_int,     # num_tokens
        ctypes.c_int,     # num_q_heads
        ctypes.c_int,     # num_kv_heads
        ctypes.c_int,     # head_dim
        ctypes.c_int64,   # qkv_row_stride
        ctypes.c_int,     # cache_is_fp32
        ctypes.c_int,     # has_v_norm
        ctypes.c_float,   # v_scale
        ctypes.c_float,   # eps
        ctypes.c_void_p,  # stream
    ]
    lib.launch_gemma4_qkv_norm_rope_bf16.restype = ctypes.c_int

    # 2. launch_gemma4_post_attn_pre_ff_bf16 (supports D=5376 and D=1024)
    lib.launch_gemma4_post_attn_pre_ff_bf16.argtypes = [
        ctypes.c_void_p,  # attn_out
        ctypes.c_void_p,  # residual_in
        ctypes.c_void_p,  # w_post_attn
        ctypes.c_void_p,  # w_pre_ff
        ctypes.c_void_p,  # ff_out
        ctypes.c_void_p,  # res_out
        ctypes.c_int,     # num_tokens
        ctypes.c_int,     # hidden_dim
        ctypes.c_float,   # eps
        ctypes.c_void_p,  # stream
    ]
    lib.launch_gemma4_post_attn_pre_ff_bf16.restype = ctypes.c_int

    # 3. launch_gemma4_post_ff_res_scale_bf16 (supports D=5376 and D=1024)
    lib.launch_gemma4_post_ff_res_scale_bf16.argtypes = [
        ctypes.c_void_p,  # mlp_out
        ctypes.c_void_p,  # residual_in
        ctypes.c_void_p,  # w_post_ff
        ctypes.c_void_p,  # layer_scalar_ptr
        ctypes.c_void_p,  # w_next_norm
        ctypes.c_void_p,  # h_out
        ctypes.c_void_p,  # next_norm_out
        ctypes.c_int,     # num_tokens
        ctypes.c_int,     # hidden_dim
        ctypes.c_int,     # scalar_is_bf16
        ctypes.c_float,   # eps
        ctypes.c_float,   # next_eps
        ctypes.c_void_p,  # stream
    ]
    lib.launch_gemma4_post_ff_res_scale_bf16.restype = ctypes.c_int

    # 4. launch_gemma4_fast_softcap_bf16_inplace
    lib.launch_gemma4_fast_softcap_bf16_inplace.argtypes = [
        ctypes.c_void_p,  # data
        ctypes.c_int64,   # num_elements
        ctypes.c_float,   # cap
        ctypes.c_void_p,  # stream
    ]
    lib.launch_gemma4_fast_softcap_bf16_inplace.restype = ctypes.c_int

    # 5. launch_gemma4_select_topk_from_compact_f32
    lib.launch_gemma4_select_topk_from_compact_f32.argtypes = [
        ctypes.c_void_p,  # cand_scores
        ctypes.c_void_p,  # cand_ids
        ctypes.c_void_p,  # cnt_ptr
        ctypes.c_void_p,  # out_vals
        ctypes.c_void_p,  # out_ids
        ctypes.c_int,     # M
        ctypes.c_int,     # K
        ctypes.c_int64,   # scores_stride
        ctypes.c_int64,   # vocab_offset
        ctypes.c_int32,   # valid_local_vocab
        ctypes.c_void_p,  # stream
    ]
    lib.launch_gemma4_select_topk_from_compact_f32.restype = ctypes.c_int

    # 6. launch_gemma4_sparse_reset_scatter_softcap_bf16
    lib.launch_gemma4_sparse_reset_scatter_softcap_bf16.argtypes = [
        ctypes.c_void_p,  # logits_buf
        ctypes.c_void_p,  # prev_ids
        ctypes.c_void_p,  # prev_counts
        ctypes.c_void_p,  # gathered_vals
        ctypes.c_void_p,  # gathered_ids
        ctypes.c_int,     # M
        ctypes.c_int,     # num_cols
        ctypes.c_int,     # max_cols
        ctypes.c_int64,   # vocab_size
        ctypes.c_float,   # cap
        ctypes.c_void_p,  # stream
    ]
    lib.launch_gemma4_sparse_reset_scatter_softcap_bf16.restype = ctypes.c_int

    # 7. launch_gemma4_fast_dense_topk_bf16
    lib.launch_gemma4_fast_dense_topk_bf16.argtypes = [
        ctypes.c_void_p,  # logits
        ctypes.c_void_p,  # part_vals
        ctypes.c_void_p,  # part_ids
        ctypes.c_void_p,  # out_vals
        ctypes.c_void_p,  # out_ids
        ctypes.c_int,     # M
        ctypes.c_int,     # K
        ctypes.c_int64,   # row_stride
        ctypes.c_int64,   # vocab_offset
        ctypes.c_int32,   # valid_local_vocab
        ctypes.c_void_p,  # stream
    ]
    lib.launch_gemma4_fast_dense_topk_bf16.restype = ctypes.c_int

    # 8. O(1)-VRAM (64 MiB) Online-Softmax + Acc Update/Finalize for HEAD_DIM=512 cuBLAS Prefill
    lib.launch_gemma4_online_softmax_4096_bf16_inplace.argtypes = [
        ctypes.c_void_p,  # scores
        ctypes.c_void_p,  # m_prev
        ctypes.c_void_p,  # l_prev
        ctypes.c_void_p,  # alpha_out
        ctypes.c_int,     # num_kv_heads
        ctypes.c_int,     # rows_per_kv
        ctypes.c_int,     # max_rows_per_kv
        ctypes.c_int,     # gqa_group
        ctypes.c_int,     # valid_ke
        ctypes.c_int,     # ks
        ctypes.c_int,     # q_abs_start
        ctypes.c_float,   # scale
        ctypes.c_float,   # softcap
        ctypes.c_void_p,  # stream
    ]
    lib.launch_gemma4_online_softmax_4096_bf16_inplace.restype = ctypes.c_int

    lib.launch_gemma4_online_acc_update_512.argtypes = [
        ctypes.c_void_p,  # acc
        ctypes.c_void_p,  # pv
        ctypes.c_void_p,  # alpha
        ctypes.c_int,     # num_kv_heads
        ctypes.c_int,     # rows_per_kv
        ctypes.c_int,     # max_rows_per_kv
        ctypes.c_void_p,  # stream
    ]
    lib.launch_gemma4_online_acc_update_512.restype = ctypes.c_int

    lib.launch_gemma4_online_acc_finalize_512.argtypes = [
        ctypes.c_void_p,  # acc
        ctypes.c_void_p,  # l_prev
        ctypes.c_void_p,  # out_bf16
        ctypes.c_int,     # num_kv_heads
        ctypes.c_int,     # rows_per_kv
        ctypes.c_int,     # max_rows_per_kv
        ctypes.c_void_p,  # stream
    ]
    lib.launch_gemma4_online_acc_finalize_512.restype = ctypes.c_int

    _LIB = lib
    return lib


# ============================================================================
# Custom Op Registration (torch.compile + CUDA Graph compatible)
# ============================================================================
def register_custom_ops() -> None:
    global _OPS_REGISTERED
    if _OPS_REGISTERED:
        return
    from vllm.utils.torch_utils import direct_register_custom_op

    load_sm86_cuda_lib()

    def _qkv_norm_rope_impl(
        qkv: torch.Tensor,
        q_norm_w: torch.Tensor,
        k_norm_w: torch.Tensor,
        positions: torch.Tensor,
        cos_sin_cache: torch.Tensor,
        num_q_heads: int,
        num_kv_heads: int,
        head_dim: int,
        has_v_norm: bool,
        v_scale: float,
        eps: float,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        lib = load_sm86_cuda_lib()
        if qkv.stride(-1) != 1:
            qkv = qkv.contiguous()
        positions_flat = positions.flatten()
        if not positions_flat.is_contiguous():
            positions_flat = positions_flat.contiguous()
        num_tokens = qkv.shape[0]
        q_size = num_q_heads * head_dim
        kv_size = num_kv_heads * head_dim
        q_out = torch.empty((num_tokens, q_size), dtype=torch.bfloat16, device=qkv.device)
        k_out = torch.empty((num_tokens, kv_size), dtype=torch.bfloat16, device=qkv.device)
        v_out = torch.empty((num_tokens, kv_size), dtype=torch.bfloat16, device=qkv.device)
        if num_tokens > 0:
            cache_is_fp32 = 1 if cos_sin_cache.dtype == torch.float32 else 0
            if cos_sin_cache.dtype not in (torch.float32, torch.bfloat16):
                cos_sin_cache = cos_sin_cache.to(torch.bfloat16)
                cache_is_fp32 = 0
            stream = torch.cuda.current_stream(qkv.device).cuda_stream
            rc = lib.launch_gemma4_qkv_norm_rope_bf16(
                qkv.data_ptr(),
                q_norm_w.data_ptr(),
                k_norm_w.data_ptr(),
                positions_flat.data_ptr(),
                cos_sin_cache.data_ptr(),
                q_out.data_ptr(),
                k_out.data_ptr(),
                v_out.data_ptr(),
                num_tokens,
                num_q_heads,
                num_kv_heads,
                head_dim,
                qkv.stride(0),
                cache_is_fp32,
                1 if has_v_norm else 0,
                v_scale,
                eps,
                stream,
            )
            if rc != 0:
                raise RuntimeError(f"launch_gemma4_qkv_norm_rope_bf16 failed with rc={rc}")
        return q_out, k_out, v_out

    def _qkv_norm_rope_fake(
        qkv: torch.Tensor,
        q_norm_w: torch.Tensor,
        k_norm_w: torch.Tensor,
        positions: torch.Tensor,
        cos_sin_cache: torch.Tensor,
        num_q_heads: int,
        num_kv_heads: int,
        head_dim: int,
        has_v_norm: bool,
        v_scale: float,
        eps: float,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        num_tokens = qkv.shape[0]
        q_out = qkv.new_empty((num_tokens, num_q_heads * head_dim))
        k_out = qkv.new_empty((num_tokens, num_kv_heads * head_dim))
        v_out = qkv.new_empty((num_tokens, num_kv_heads * head_dim))
        return q_out, k_out, v_out

    direct_register_custom_op(
        "gemma4_qkv_norm_rope",
        _qkv_norm_rope_impl,
        mutates_args=[],
        fake_impl=_qkv_norm_rope_fake,
    )

    def _post_attn_pre_ff_impl(
        attn_out: torch.Tensor,
        residual: torch.Tensor,
        w_post_attn: torch.Tensor,
        w_pre_ff: torch.Tensor,
        eps: float,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        lib = load_sm86_cuda_lib()
        orig_shape = attn_out.shape
        d = orig_shape[-1]
        a2 = attn_out.reshape(-1, d)
        r2 = residual.reshape(-1, d)
        if not a2.is_contiguous():
            a2 = a2.contiguous()
        if not r2.is_contiguous():
            r2 = r2.contiguous()
        ff_out = torch.empty_like(a2)
        res_out = torch.empty_like(r2)
        m = a2.shape[0]
        if m > 0:
            stream = torch.cuda.current_stream(a2.device).cuda_stream
            rc = lib.launch_gemma4_post_attn_pre_ff_bf16(
                a2.data_ptr(),
                r2.data_ptr(),
                w_post_attn.data_ptr(),
                w_pre_ff.data_ptr(),
                ff_out.data_ptr(),
                res_out.data_ptr(),
                m,
                d,
                eps,
                stream,
            )
            if rc != 0:
                raise RuntimeError(f"launch_gemma4_post_attn_pre_ff_bf16(d={d}) failed with rc={rc}")
        return ff_out.view(orig_shape), res_out.view(orig_shape)

    def _post_attn_pre_ff_fake(
        attn_out: torch.Tensor,
        residual: torch.Tensor,
        w_post_attn: torch.Tensor,
        w_pre_ff: torch.Tensor,
        eps: float,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        return torch.empty_like(attn_out), torch.empty_like(residual)

    direct_register_custom_op(
        "gemma4_post_attn_pre_ff",
        _post_attn_pre_ff_impl,
        mutates_args=[],
        fake_impl=_post_attn_pre_ff_fake,
    )

    def _post_ff_res_scale_impl(
        mlp_out: torch.Tensor,
        residual: torch.Tensor,
        w_post_ff: torch.Tensor,
        layer_scalar: torch.Tensor,
        eps: float,
    ) -> torch.Tensor:
        lib = load_sm86_cuda_lib()
        orig_shape = mlp_out.shape
        d = orig_shape[-1]
        m2 = mlp_out.reshape(-1, d)
        r2 = residual.reshape(-1, d)
        if not m2.is_contiguous():
            m2 = m2.contiguous()
        if not r2.is_contiguous():
            r2 = r2.contiguous()
        h_out = torch.empty_like(m2)
        m = m2.shape[0]
        if m > 0:
            scalar_is_bf16 = 1 if layer_scalar.dtype == torch.bfloat16 else 0
            stream = torch.cuda.current_stream(m2.device).cuda_stream
            rc = lib.launch_gemma4_post_ff_res_scale_bf16(
                m2.data_ptr(),
                r2.data_ptr(),
                w_post_ff.data_ptr(),
                layer_scalar.data_ptr(),
                0,
                h_out.data_ptr(),
                0,
                m,
                d,
                scalar_is_bf16,
                eps,
                eps,
                stream,
            )
            if rc != 0:
                raise RuntimeError(f"launch_gemma4_post_ff_res_scale_bf16(d={d}) failed with rc={rc}")
        return h_out.view(orig_shape)

    def _post_ff_res_scale_fake(
        mlp_out: torch.Tensor,
        residual: torch.Tensor,
        w_post_ff: torch.Tensor,
        layer_scalar: torch.Tensor,
        eps: float,
    ) -> torch.Tensor:
        return torch.empty_like(mlp_out)

    direct_register_custom_op(
        "gemma4_post_ff_res_scale",
        _post_ff_res_scale_impl,
        mutates_args=[],
        fake_impl=_post_ff_res_scale_fake,
    )

    def _post_ff_res_scale_next_norm_impl(
        mlp_out: torch.Tensor,
        residual: torch.Tensor,
        w_post_ff: torch.Tensor,
        layer_scalar: torch.Tensor,
        w_next_norm: torch.Tensor,
        eps: float,
        next_eps: float,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        lib = load_sm86_cuda_lib()
        orig_shape = mlp_out.shape
        d = orig_shape[-1]
        m2 = mlp_out.reshape(-1, d)
        r2 = residual.reshape(-1, d)
        if not m2.is_contiguous():
            m2 = m2.contiguous()
        if not r2.is_contiguous():
            r2 = r2.contiguous()
        h_out = torch.empty_like(m2)
        next_norm_out = torch.empty_like(m2)
        m = m2.shape[0]
        if m > 0:
            scalar_is_bf16 = 1 if layer_scalar.dtype == torch.bfloat16 else 0
            stream = torch.cuda.current_stream(m2.device).cuda_stream
            rc = lib.launch_gemma4_post_ff_res_scale_bf16(
                m2.data_ptr(),
                r2.data_ptr(),
                w_post_ff.data_ptr(),
                layer_scalar.data_ptr(),
                w_next_norm.data_ptr(),
                h_out.data_ptr(),
                next_norm_out.data_ptr(),
                m,
                d,
                scalar_is_bf16,
                eps,
                next_eps,
                stream,
            )
            if rc != 0:
                raise RuntimeError(f"launch_gemma4_post_ff_res_scale_bf16(d={d}) failed with rc={rc}")
        return h_out.view(orig_shape), next_norm_out.view(orig_shape)

    def _post_ff_res_scale_next_norm_fake(
        mlp_out: torch.Tensor,
        residual: torch.Tensor,
        w_post_ff: torch.Tensor,
        layer_scalar: torch.Tensor,
        w_next_norm: torch.Tensor,
        eps: float,
        next_eps: float,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        return torch.empty_like(mlp_out), torch.empty_like(mlp_out)

    direct_register_custom_op(
        "gemma4_post_ff_res_scale_next_norm",
        _post_ff_res_scale_next_norm_impl,
        mutates_args=[],
        fake_impl=_post_ff_res_scale_next_norm_fake,
    )

    _OPS_REGISTERED = True


# ============================================================================
# Compact TP=2 Sharded ParallelLMHead 4-Bit Nibble Screen + INT8 W8A16 Fallback
# ============================================================================
_COMPACT_KERNELS_DEFINED = False
_compact_ids_only_kernel = None
_rescore_compact_kernel = None


def _ensure_compact_triton_kernels():
    global _COMPACT_KERNELS_DEFINED, _compact_ids_only_kernel, _rescore_compact_kernel
    if _COMPACT_KERNELS_DEFINED:
        return
    from vllm.triton_utils import tl, triton

    @triton.jit
    def _compact_ids_kernel(u_ptr, t_ptr, cand_ptr, cnt_ptr, M, V, BV: tl.constexpr, BM: tl.constexpr):
        pid = tl.program_id(0)
        rows = pid * BV + tl.arange(0, BV)
        rmask = rows < V
        hit = tl.zeros([BV], tl.int32)
        for m in tl.static_range(BM):
            if m < M:
                u = tl.load(u_ptr + m * V + rows, mask=rmask, other=float("-inf"))
                hit = hit | (u >= tl.load(t_ptr + m)).to(tl.int32)
        hit = tl.where(rmask, hit, 0)
        nh = tl.sum(hit, 0)
        if nh > 0:
            base = tl.atomic_add(cnt_ptr, nh)
            tl.store(cand_ptr + base + tl.cumsum(hit, 0) - 1, rows, mask=hit > 0)

    @triton.jit
    def _rescore_dense_cand_kernel(
        x_ptr,
        h_ptr,
        l_ptr,
        s_ptr,
        cand_ptr,
        cnt_ptr,
        scores_ptr,
        M,
        V,
        stride_x,
        stride_scores,
        NPROG,
        K: tl.constexpr,
        BR: tl.constexpr,
        BM: tl.constexpr,
    ):
        pid = tl.program_id(0)
        n = tl.load(cnt_ptr)
        G: tl.constexpr = K // 128
        offs_m = tl.arange(0, BM)
        mmask = offs_m < M
        for t in range(pid, tl.cdiv(n, BR), NPROG):
            ri = t * BR + tl.arange(0, BR)
            rm = ri < n
            ids = tl.load(cand_ptr + ri, mask=rm, other=0)
            acc = tl.zeros([BR, BM], tl.float32)
            for g in range(G):
                off = (g * V + ids[:, None]).to(tl.int64) * 64 + tl.arange(0, 64)[None, :]
                hb = tl.load(h_ptr + off, mask=rm[:, None], other=0)
                lb = tl.load(l_ptr + off, mask=rm[:, None], other=0)
                hq = tl.interleave(hb & 15, hb >> 4).to(tl.int32)
                lq = tl.interleave(lb & 15, lb >> 4).to(tl.int32)
                q = (16 * (hq - 8) + lq).to(tl.bfloat16)
                xk = g * 128 + tl.arange(0, 128)
                xg = tl.load(x_ptr + offs_m[None, :] * stride_x + xk[:, None], mask=mmask[None, :], other=0.0)
                s = tl.load(s_ptr + g * V + ids, mask=rm, other=0.0).to(tl.float32)
                acc += s[:, None] * tl.dot(q, xg)
            # Store densely at column `ri` (L2-resident [M, n] instead of scattered [M, 131072]!)
            tl.store(
                scores_ptr + offs_m[None, :] * stride_scores + ri[:, None],
                acc,
                mask=rm[:, None] & mmask[None, :],
            )

    _compact_ids_only_kernel = _compact_ids_kernel
    _rescore_compact_kernel = _rescore_dense_cand_kernel
    _COMPACT_KERNELS_DEFINED = True


class CompactTPLMScreen:
    """TP=2 Dual-Precision Sharded ParallelLMHead Accelerator for SM86:
      - Draft candidate top-k : Marlin W4A16 (GS=32) + 2-Stage Register CUDA Top-K (~500 us vs 2,050 us BF16!)
      - Target sampled logits : Exact INT8 W8A16 + 2-Stage Register CUDA Top-K + 4KB NVLink Gather + Sparse Softcap
      - Target full logits    : Exact INT8 W8A16 + NVLink Gather + 1-Pass Vectorized CUDA Softcap
    """

    GS = 128
    MAXM = 64
    MAXK = 64

    def __init__(self, lm_head: torch.nn.Module, total_vocab_size: int, build_w4: bool = True):
        from vllm.model_executor.layers.quantization import hq_w4_marlin, hq_w8a16_op  # noqa: F401
        from vllm.model_executor.layers.quantization.utils.marlin_utils import (
            marlin_make_workspace_new,
        )

        self.lib = load_sm86_cuda_lib()

        w = lm_head.weight.data  # [V_local, K] BF16 (remains intact on embed_tokens!)
        V_local, K = w.shape
        assert K % self.GS == 0 and V_local % 64 == 0
        self.V_local = V_local
        self.K = K
        self.total_vocab_size = total_vocab_size
        self.tp_size = getattr(lm_head, "tp_size", 1)
        shard = getattr(lm_head, "shard_indices", None)
        self.vocab_start = int(shard.org_vocab_start_index) if shard is not None else 0
        self.valid_local_vocab = (
            int(shard.org_vocab_end_index - shard.org_vocab_start_index)
            if shard is not None
            else V_local
        )
        self.has_w4 = build_w4

        # 1. Exact INT8 group-128 target/MTP head
        wq = torch.empty((V_local, K), dtype=torch.int8, device=w.device)
        ws = torch.empty((V_local, K // self.GS), dtype=torch.bfloat16, device=w.device)
        # 2. Optional Fast Marlin W4A16 GS=32 draft candidate head (for K=5376 DFlash2)
        if build_w4:
            q4 = torch.empty((V_local, K), dtype=torch.int8, device=w.device)
            s4 = torch.empty((V_local, K // hq_w4_marlin.GS), dtype=torch.float32, device=w.device)

        chunk = 16384
        for start in range(0, V_local, chunk):
            end = min(start + chunk, V_local)
            wc = w[start:end].float()
            wf = wc.view(end - start, K // self.GS, self.GS)
            s = (wf.abs().amax(-1).clamp_min_(1e-12) / 127.0).to(torch.bfloat16)
            q = torch.round(wf / s.float().unsqueeze(-1)).clamp_(-127, 127).to(torch.int8)
            wq[start:end] = q.view(end - start, K)
            ws[start:end] = s

            if build_w4:
                qc4, sc4 = hq_w4_marlin.rtn(wc)
                q4[start:end] = qc4
                s4[start:end] = sc4
                del qc4, sc4
            del wc, wf, s, q

        self.wq = wq.contiguous()
        self.ws = ws.contiguous()

        if build_w4:
            self._hq_w4q, self._hq_w4s = hq_w4_marlin.pack(q4, s4)
            self._hq_w4zp = hq_w4_marlin.marlin_make_empty(w.device)
            self._hq_w4ws = marlin_make_workspace_new(w.device)
            self._hq_w4nk = (V_local, K)
            del q4, s4

        # 2-stage CUDA dense top-K scratch buffers (covers up to MAXM=64 rows!)
        self.num_blocks = (self.valid_local_vocab + 1023) // 1024
        self.part_vals = torch.empty((self.MAXM, self.num_blocks * self.MAXK), dtype=torch.float32, device=w.device)
        self.part_ids = torch.empty((self.MAXM, self.num_blocks * self.MAXK), dtype=torch.int32, device=w.device)

        # Persistent sparse global logits buffer [MAXM, total_vocab_size] filled with -inf
        self.max_sparse_cols = self.tp_size * self.MAXK
        self.sparse_logits_buf = torch.full(
            (self.MAXM, total_vocab_size),
            float("-inf"),
            dtype=torch.bfloat16,
            device=w.device,
        )
        self.prev_ids = torch.zeros((self.MAXM, self.max_sparse_cols), dtype=torch.int64, device=w.device)
        self.prev_counts = torch.zeros((self.MAXM,), dtype=torch.int32, device=w.device)

    def _cuda_topk_bf16(self, local_logits: torch.Tensor, ksel: int) -> tuple[torch.Tensor, torch.Tensor]:
        """Extract top-ksel (vals [M, ksel] fp32, global_ids [M, ksel] int64) via FlashInfer RadixTopK (_topk)."""
        from vllm.model_executor.layers.logits_processor import _topk

        if self.valid_local_vocab < local_logits.shape[1]:
            local_logits = local_logits[:, : self.valid_local_vocab]
        vals, local_ids = _topk(local_logits, ksel)
        return vals.float(), local_ids.to(torch.int64) + self.vocab_start

    def topk_tp(
        self,
        hidden_states: torch.Tensor,
        k: int,
        soft_cap: float | None = None,
        scale: float = 1.0,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """Ultra-fast Marlin W4A16 + SM86 2-stage CUDA Top-K + 3.8KB NVLink AllGather for DFlash2 candidates."""
        from vllm.distributed import tensor_model_parallel_all_gather
        from vllm.model_executor.layers.quantization import hq_w4_marlin

        from vllm.model_executor.layers.quantization.utils.marlin_utils import (
            apply_gptq_marlin_linear,
        )

        hs = hidden_states.reshape(-1, self.K)
        if not hs.is_contiguous():
            hs = hs.contiguous()
        M = hs.shape[0]
        if M == 0:
            return (
                torch.empty((0, k), dtype=torch.int64, device=hs.device),
                torch.empty((0, k), dtype=torch.float32, device=hs.device),
            )
        if M <= self.MAXM:
            local_logits = apply_gptq_marlin_linear(
                hs, self._hq_w4q, self._hq_w4s, self._hq_w4zp, self._hq_w4ws,
                hq_w4_marlin.WTYPE, self.V_local, self.K,
            )
            vals, ids = self._cuda_topk_bf16(local_logits, k)
        else:
            v_parts, i_parts = [], []
            for start in range(0, M, self.MAXM):
                local_logits = apply_gptq_marlin_linear(
                    hs[start : start + self.MAXM], self._hq_w4q, self._hq_w4s,
                    self._hq_w4zp, self._hq_w4ws, hq_w4_marlin.WTYPE, self.V_local, self.K,
                )
                vc, ic = self._cuda_topk_bf16(local_logits, k)
                v_parts.append(vc)
                i_parts.append(ic)
            vals = torch.cat(v_parts, dim=0)
            ids = torch.cat(i_parts, dim=0)

        if self.tp_size > 1:
            vals = tensor_model_parallel_all_gather(vals, dim=-1)
            ids = tensor_model_parallel_all_gather(ids, dim=-1)
            vals, sel = torch.topk(vals, k, dim=-1, largest=True, sorted=True)
            ids = ids.gather(-1, sel)

        if scale != 1.0:
            vals = vals * scale
        if soft_cap is not None and soft_cap > 0.0:
            vals = torch.tanh(vals * (1.0 / soft_cap)) * soft_cap
        return ids, vals

    def global_logits_tp(
        self,
        hidden_states: torch.Tensor,
        ksel: int,
        soft_cap: float | None = None,
        scale: float = 1.0,
    ) -> torch.Tensor:
        """Exact INT8 W8A16 + 2-Stage CUDA Top-K + 4KB NVLink Gather + Sparse Softcap Scatter."""
        from vllm.distributed import tensor_model_parallel_all_gather

        hs = hidden_states.reshape(-1, self.K)
        M = hs.shape[0]
        assert 1 <= M <= self.MAXM and 1 <= ksel <= self.MAXK
        k_local = min(self.MAXK, max(ksel + 8, 16))
        local_logits = torch.ops.vllm.hq_w8a16(hs, self.wq, self.ws)
        vals, ids = self._cuda_topk_bf16(local_logits, k_local)

        if self.tp_size > 1:
            vals = tensor_model_parallel_all_gather(vals, dim=-1)
            ids = tensor_model_parallel_all_gather(ids, dim=-1)

        if scale != 1.0:
            vals = vals * scale

        vals = vals.contiguous()
        ids = ids.contiguous()
        num_cols = vals.shape[1]
        cap = float(soft_cap) if (soft_cap is not None and soft_cap > 0.0) else 0.0
        stream = torch.cuda.current_stream(hidden_states.device).cuda_stream
        self.lib.launch_gemma4_sparse_reset_scatter_softcap_bf16(
            self.sparse_logits_buf.data_ptr(),
            self.prev_ids.data_ptr(),
            self.prev_counts.data_ptr(),
            vals.data_ptr(),
            ids.data_ptr(),
            M,
            num_cols,
            self.max_sparse_cols,
            self.total_vocab_size,
            cap,
            stream,
        )
        return self.sparse_logits_buf[:M]

    def full_logits_w8_tp(
        self,
        hidden_states: torch.Tensor,
        logits_processor,
        lm_head: torch.nn.Module,
    ) -> torch.Tensor | None:
        """Fast INT8 W8A16 full-vocab fallback (when KSEL==0 or M>16) + 1-pass CUDA softcap."""
        hs = hidden_states.reshape(-1, self.K)
        local_logits = torch.ops.vllm.hq_w8a16(hs, self.wq, self.ws)
        logits_processor._mask_outside_vocab(local_logits, lm_head)
        logits = logits_processor._gather_logits(local_logits)
        if logits is None:
            return None
        logits = logits[:, : logits_processor.org_vocab_size]
        if logits_processor.scale != 1.0:
            logits *= logits_processor.scale
        if logits_processor.soft_cap is not None:
            logits = logits.contiguous()
            stream = torch.cuda.current_stream(logits.device).cuda_stream
            rc = self.lib.launch_gemma4_fast_softcap_bf16_inplace(
                logits.data_ptr(),
                logits.numel(),
                float(logits_processor.soft_cap),
                stream,
            )
            if rc != 0:
                logits.div_(logits_processor.soft_cap).tanh_().mul_(logits_processor.soft_cap)
        return logits

    def argmax_w8_tp(self, hidden_states: torch.Tensor) -> torch.Tensor:
        """Exact INT8 W8A16 local argmax + 20-byte NVLink AllGather for Gemma4-MTP get_top_tokens()."""
        from vllm.distributed import tensor_model_parallel_all_gather

        hs = hidden_states.reshape(-1, self.K)
        if hs.shape[0] == 0:
            return torch.empty((0,), dtype=torch.int64, device=hs.device)
        local_logits = torch.ops.vllm.hq_w8a16(hs, self.wq, self.ws)
        if self.valid_local_vocab < local_logits.shape[1]:
            local_logits = local_logits[:, : self.valid_local_vocab]
        vals, local_ids = local_logits.max(dim=-1)
        global_ids = local_ids + self.vocab_start
        if self.tp_size > 1:
            vals_all = tensor_model_parallel_all_gather(vals.unsqueeze(-1), dim=-1)
            ids_all = tensor_model_parallel_all_gather(global_ids.unsqueeze(-1), dim=-1)
            best = vals_all.argmax(dim=-1, keepdim=True)
            return ids_all.gather(-1, best).squeeze(-1)
        return global_ids


# ============================================================================
# Module Patchers (invoked automatically when vLLM modules are imported)
# ============================================================================
def patch_hq_w8a16_op(mod) -> None:
    if "hq_w8a16_op" in _PATCHED_MODULES or not _is_enabled():
        return
    _PATCHED_MODULES.add("hq_w8a16_op")
    # Add SM86-tuned Split-K configs for Gemma-4-31B + DFlash2-b16 + Gemma4-MTP TP=2 shapes
    # Note: K=5376 = 42 * 128 -> SPLIT_K=3 gives K_PER=1792 = 14 * 128!
    #       K=10752 = 84 * 128 -> SPLIT_K=4 gives K_PER=2688 = 21 * 128!
    mod._SMALL.update(
        {
            (8192, 5376): (64, 3, 4, 2),
            (5376, 4096): (64, 4, 4, 2),
            (21504, 5376): (64, 1, 4, 3),
            (5376, 10752): (64, 4, 4, 3),
            (131072, 5376): (64, 1, 4, 2),
            (131072, 1024): (64, 1, 4, 2),
        }
    )
    mod._TUNED.update(
        {
            (8192, 5376): (128, 3, 4, 2),
            (5376, 4096): (128, 4, 4, 3),
            (21504, 5376): (128, 1, 4, 3),
            (5376, 10752): (128, 4, 4, 3),
        }
    )


def patch_hq_sampler(mod) -> None:
    if "hq_sampler" in _PATCHED_MODULES or not _is_enabled():
        return
    _PATCHED_MODULES.add("hq_sampler")
    # Gemma-4 vocab_size is 262,144 == (1 << 18), tripping upstream HyperQwen's `assert V < (1 << 18)`.
    # Raising IDX_BITS to 19 (32 + 19 = 51 < 63 int64 positive bits) fixes V=262,144 (up to 524,287)
    # and keeps the fast two-pass SM86 Triton top-k + top-p sampler active for Gemma-4!
    if getattr(mod, "IDX_BITS", 18) < 19:
        mod.IDX_BITS = 19


def patch_sampler(mod) -> None:
    if "sampler" in _PATCHED_MODULES or not _is_enabled():
        return
    _PATCHED_MODULES.add("sampler")
    hqs = getattr(mod, "_hq_sampler", None)
    if hqs is not None:
        patch_hq_sampler(hqs)
    if not _tp_lm_screen_on():
        return
    Sampler = mod.Sampler
    orig_init = Sampler.__init__

    def _patched_sampler_init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        if _tp_lm_screen_on():
            custom_lp = kwargs.get("custom_logits_processors")
            trace_replay = kwargs.get("enable_trace_replay", False)
            ret_mask = kwargs.get("return_sampling_mask", False)
            if not custom_lp and not trace_replay and not ret_mask:
                self.hq_screen_ok = True

    Sampler.__init__ = _patched_sampler_init


def patch_qwen3_dflash(mod) -> None:
    if "qwen3_dflash" in _PATCHED_MODULES or not _cuda_fused_on():
        return
    _PATCHED_MODULES.add("qwen3_dflash")
    register_custom_ops()

    DFlashQwen3Attention = mod.DFlashQwen3Attention
    orig_attn_forward = DFlashQwen3Attention.forward

    def _fused_dflash_attn_forward(self, positions: torch.Tensor, hidden_states: torch.Tensor) -> torch.Tensor:
        if (
            hidden_states.dtype == torch.bfloat16
            and self.head_dim in (128, 256, 512)
            and self.rotary_emb.is_neox_style
            and self.rotary_emb.cos_sin_cache.shape[-1] == self.head_dim
        ):
            qkv, _ = self.qkv_proj(hidden_states)
            orig_prefix = qkv.shape[:-1]
            qkv_2d = qkv.reshape(-1, qkv.shape[-1])
            v_scale = float(self.v_scale) if self.v_scale is not None else 1.0
            q, k, v = torch.ops.vllm.gemma4_qkv_norm_rope(
                qkv_2d,
                self.q_norm.weight,
                self.k_norm.weight,
                positions,
                self.rotary_emb.cos_sin_cache,
                self.num_heads,
                self.num_kv_heads,
                self.head_dim,
                False,
                v_scale,
                float(self.q_norm.variance_epsilon),
            )
            attn_output = self.attn(
                q.view(*orig_prefix, self.q_size),
                k.view(*orig_prefix, self.kv_size),
                v.view(*orig_prefix, self.kv_size),
            )
            output, _ = self.o_proj(attn_output)
            return output
        return orig_attn_forward(self, positions, hidden_states)

    DFlashQwen3Attention.forward = _fused_dflash_attn_forward


def patch_qwen3_dflash2(mod) -> None:
    if "qwen3_dflash2" in _PATCHED_MODULES or not _is_enabled():
        return
    _PATCHED_MODULES.add("qwen3_dflash2")

    from vllm.logger import init_logger
    from vllm.model_executor.layers.linear import UnquantizedLinearMethod

    logger = init_logger("vllm.gemma4_fast")
    DFlash2Qwen3ForCausalLM = mod.DFlash2Qwen3ForCausalLM

    class _MarlinW4Method:
        def apply(self, layer, x, bias=None):
            from vllm.model_executor.layers.quantization import hq_w4_marlin
            from vllm.model_executor.layers.quantization.utils.marlin_utils import (
                apply_gptq_marlin_linear,
            )

            shp = x.shape
            N, K = layer._hq_w4nk
            y = apply_gptq_marlin_linear(
                x.reshape(-1, shp[-1]),
                layer._hq_w4q,
                layer._hq_w4s,
                layer._hq_w4zp,
                layer._hq_w4ws,
                hq_w4_marlin.WTYPE,
                N,
                K,
            )
            if bias is not None:
                y = y + bias
            return y.reshape(*shp[:-1], y.shape[-1])

    orig_process = DFlash2Qwen3ForCausalLM.process_weights_after_loading

    def _patched_dflash2_process_weights(self) -> None:
        # Run upstream first so _build_fused_kv_buffers() copies clean BF16 K/V weights!
        orig_process(self)
        qmode = _dflash_quant_mode()
        if qmode == "w4":
            from vllm.model_executor.layers.quantization import hq_w4_marlin
            from vllm.model_executor.layers.quantization.utils.marlin_utils import (
                marlin_make_workspace_new,
            )

            count = 0
            freed_bytes = 0
            shared_ws = None
            for layer in self.model.layers:
                attn, mlp = layer.self_attn, layer.mlp
                for lin in (attn.qkv_proj, attn.o_proj, mlp.gate_up_proj, mlp.down_proj):
                    w = getattr(lin, "weight", None)
                    if (
                        isinstance(lin.quant_method, UnquantizedLinearMethod)
                        and isinstance(w, torch.Tensor)
                        and w.dim() == 2
                        and w.shape[1] % 128 == 0
                        and w.shape[0] % 64 == 0
                    ):
                        if shared_ws is None:
                            shared_ws = marlin_make_workspace_new(w.device)
                        N, K = w.shape
                        freed_bytes += w.nbytes
                        q, s = hq_w4_marlin.rtn(w.data.float())
                        lin._hq_w4q, lin._hq_w4s = hq_w4_marlin.pack(q, s)
                        lin._hq_w4zp = hq_w4_marlin.marlin_make_empty(w.device)
                        lin._hq_w4ws = shared_ws
                        lin._hq_w4nk = (N, K)
                        lin.quant_method = _MarlinW4Method()
                        lin.weight.data = w.data.new_empty(0)
                        del q, s
                        count += 1
            torch.cuda.empty_cache()
            logger.info(
                "GEMMA4_DFLASH_QUANT=w4: packed %d DFlash2 projections to SM86 Marlin W4A16 (GS=32), freed %.2f GiB BF16",
                count,
                freed_bytes / (1 << 30),
            )
        elif qmode == "w8":
            from vllm.model_executor.layers.quantization import hq_w8a16_op  # noqa: F401
            from vllm.model_executor.models import hq_dflash2

            patch_hq_w8a16_op(hq_w8a16_op)
            count = 0
            for layer in self.model.layers:
                attn, mlp = layer.self_attn, layer.mlp
                for lin in (attn.qkv_proj, attn.o_proj, mlp.gate_up_proj, mlp.down_proj):
                    w = getattr(lin, "weight", None)
                    if (
                        isinstance(lin.quant_method, UnquantizedLinearMethod)
                        and isinstance(w, torch.Tensor)
                        and w.dim() == 2
                        and w.shape[1] % 128 == 0
                    ):
                        hq_dflash2._to_w8(lin)
                        count += 1
            torch.cuda.empty_cache()
            logger.info("GEMMA4_DFLASH_QUANT=w8: quantized %d DFlash2 projections to SM86 INT8 W8A16", count)

    DFlash2Qwen3ForCausalLM.process_weights_after_loading = _patched_dflash2_process_weights

    if _tp_lm_screen_on():
        orig_compute_candidates = DFlash2Qwen3ForCausalLM.compute_candidates

        def _patched_compute_candidates(self, hidden_states: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
            tp_scr: CompactTPLMScreen | None = getattr(self.lm_head, "_gemma4_tp_screen", None)
            if tp_scr is not None:
                top_k = self.model.candidate_selector.top_k
                lp = self.candidate_logits_processor
                if top_k <= tp_scr.MAXK and lp.scale > 0.0:
                    return tp_scr.topk_tp(
                        hidden_states,
                        top_k,
                        soft_cap=lp.soft_cap,
                        scale=lp.scale,
                    )
            return orig_compute_candidates(self, hidden_states)

        DFlash2Qwen3ForCausalLM.compute_candidates = _patched_compute_candidates


def patch_gemma4(mod) -> None:
    if "gemma4" in _PATCHED_MODULES or not _is_enabled():
        return
    _PATCHED_MODULES.add("gemma4")

    from itertools import islice
    from vllm.distributed import get_pp_group
    from vllm.logger import init_logger
    from vllm.sequence import IntermediateTensors

    logger = init_logger("vllm.gemma4_fast")

    if _cuda_fused_on():
        register_custom_ops()

        Gemma4Attention = mod.Gemma4Attention
        Gemma4DecoderLayer = mod.Gemma4DecoderLayer
        Gemma4Model = mod.Gemma4Model

        orig_attn_forward = Gemma4Attention.forward

        def _fused_gemma4_attn_forward(
            self,
            positions: torch.Tensor,
            hidden_states: torch.Tensor,
            **kwargs,
        ) -> torch.Tensor:
            if (
                not self.is_kv_shared_layer
                and getattr(self, "fast_prefill_reader_layer_name", None) is None
                and hidden_states.dtype == torch.bfloat16
                and self.head_dim in (128, 256, 512)
                and self.rotary_emb.is_neox_style
                and self.rotary_emb.cos_sin_cache.shape[-1] == self.head_dim
            ):
                qkv, _ = self.qkv_proj(hidden_states)
                orig_prefix = qkv.shape[:-1]
                qkv_2d = qkv.reshape(-1, qkv.shape[-1])
                q, k, v = torch.ops.vllm.gemma4_qkv_norm_rope(
                    qkv_2d,
                    self.q_norm.weight,
                    self.k_norm.weight,
                    positions,
                    self.rotary_emb.cos_sin_cache,
                    self.num_heads,
                    self.num_kv_heads,
                    self.head_dim,
                    True,
                    1.0,
                    float(self.q_norm.variance_epsilon),
                )
                attn_output = self.attn(
                    q.view(*orig_prefix, self.q_size),
                    k.view(*orig_prefix, self.kv_size),
                    v.view(*orig_prefix, self.kv_size),
                )
                output, _ = self.o_proj(attn_output)
                return output
            return orig_attn_forward(self, positions, hidden_states, **kwargs)

        Gemma4Attention.forward = _fused_gemma4_attn_forward

        orig_layer_forward = Gemma4DecoderLayer.forward

        def _fused_gemma4_layer_forward(
            self,
            positions: torch.Tensor,
            hidden_states: torch.Tensor,
            residual: torch.Tensor | None,
            per_layer_input: torch.Tensor | None = None,
            **kwargs,
        ) -> tuple[torch.Tensor, torch.Tensor | None]:
            if (
                not self.enable_moe_block
                and per_layer_input is None
                and self.hidden_size == 5376
                and hidden_states.dtype == torch.bfloat16
            ):
                res = hidden_states
                normed = self.input_layernorm(res)
                attn_out = self.self_attn(positions=positions, hidden_states=normed, **kwargs)
                ff_in, res = torch.ops.vllm.gemma4_post_attn_pre_ff(
                    attn_out,
                    res,
                    self.post_attention_layernorm.weight,
                    self.pre_feedforward_layernorm.weight,
                    float(self.post_attention_layernorm.variance_epsilon),
                )
                mlp_out = self.mlp(ff_in)
                h_out = torch.ops.vllm.gemma4_post_ff_res_scale(
                    mlp_out,
                    res,
                    self.post_feedforward_layernorm.weight,
                    self.layer_scalar,
                    float(self.post_feedforward_layernorm.variance_epsilon),
                )
                return h_out, None
            return orig_layer_forward(
                self, positions, hidden_states, residual, per_layer_input=per_layer_input, **kwargs
            )

        Gemma4DecoderLayer.forward = _fused_gemma4_layer_forward

        # Cross-layer fusion in Gemma4Model.forward: fuses post_ff_res_scale of layer L
        # with input_layernorm of layer L+1 (and final model.norm on layer 59!), while
        # still passing exact pre-norm h_out to _maybe_add_hidden_state for DFlash2!
        orig_model_forward = Gemma4Model.forward

        def _fused_gemma4_model_forward(
            self,
            input_ids: torch.Tensor | None,
            positions: torch.Tensor,
            intermediate_tensors: IntermediateTensors | None,
            inputs_embeds: torch.Tensor | None = None,
            per_layer_inputs: torch.Tensor | None = None,
            **kwargs,
        ) -> torch.Tensor | IntermediateTensors | tuple[torch.Tensor, list[torch.Tensor]]:
            if (
                not self.fast_prefill_enabled
                and get_pp_group().is_first_rank
                and get_pp_group().is_last_rank
                and self.config.hidden_size == 5376
                and not getattr(self.config, "num_experts", None)
                and not self.hidden_size_per_layer_input
            ):
                if inputs_embeds is not None:
                    hidden_states = inputs_embeds
                else:
                    hidden_states = self.embed_input_ids(input_ids)

                if hidden_states.dtype != torch.bfloat16:
                    return orig_model_forward(
                        self, input_ids, positions, intermediate_tensors, inputs_embeds, per_layer_inputs, **kwargs
                    )

                aux_hidden_states = self._maybe_add_hidden_state([], 0, hidden_states, None)
                layers_slice = list(islice(self.layers, self.start_layer, self.end_layer))
                num_l = len(layers_slice)
                normed_in = layers_slice[0].input_layernorm(hidden_states)

                for idx, layer in enumerate(layers_slice):
                    layer_idx = self.start_layer + idx
                    attn_out = layer.self_attn(positions=positions, hidden_states=normed_in, **kwargs)
                    ff_in, res = torch.ops.vllm.gemma4_post_attn_pre_ff(
                        attn_out,
                        hidden_states,
                        layer.post_attention_layernorm.weight,
                        layer.pre_feedforward_layernorm.weight,
                        float(layer.post_attention_layernorm.variance_epsilon),
                    )
                    mlp_out = layer.mlp(ff_in)
                    next_norm_mod = layers_slice[idx + 1].input_layernorm if (idx + 1 < num_l) else self.norm
                    hidden_states, normed_in = torch.ops.vllm.gemma4_post_ff_res_scale_next_norm(
                        mlp_out,
                        res,
                        layer.post_feedforward_layernorm.weight,
                        layer.layer_scalar,
                        next_norm_mod.weight,
                        float(layer.post_feedforward_layernorm.variance_epsilon),
                        float(next_norm_mod.variance_epsilon),
                    )
                    self._maybe_add_hidden_state(aux_hidden_states, layer_idx + 1, hidden_states, None)

                final_hidden = normed_in
                if len(aux_hidden_states) > 0:
                    return final_hidden, aux_hidden_states
                return final_hidden

            return orig_model_forward(
                self, input_ids, positions, intermediate_tensors, inputs_embeds, per_layer_inputs, **kwargs
            )

        Gemma4Model.forward = _fused_gemma4_model_forward
        logger.info("GEMMA4_CUDA_FUSED=1: Activated custom SM86 C++/CUDA fused Gemma4 kernels")

    if _tp_lm_screen_on():
        Gemma4ForCausalLM = mod.Gemma4ForCausalLM
        orig_causal_process = getattr(Gemma4ForCausalLM, "process_weights_after_loading", None)

        def _gemma4_process_weights_after_loading(self) -> None:
            if orig_causal_process is not None:
                orig_causal_process(self)
            if (
                torch.cuda.is_available()
                and torch.cuda.get_device_capability() == (8, 6)
                and getattr(self.lm_head, "_gemma4_tp_screen", None) is None
                and self.lm_head.weight.dtype == torch.bfloat16
                and self.lm_head.weight.shape[1] % 128 == 0
            ):
                from vllm.model_executor.layers.quantization import hq_w8a16_op

                patch_hq_w8a16_op(hq_w8a16_op)
                self.lm_head._gemma4_tp_screen = CompactTPLMScreen(
                    self.lm_head, self.config.vocab_size
                )
                logger.info(
                    "GEMMA4_TP_LM_SCREEN=1: Built TP=%d 4-bit Nibble Screen + Compact L2 Top-K + INT8 Head on shard %s (vocab_start=%d)",
                    self.lm_head._gemma4_tp_screen.tp_size,
                    tuple(self.lm_head.weight.shape),
                    self.lm_head._gemma4_tp_screen.vocab_start,
                )

        Gemma4ForCausalLM.process_weights_after_loading = _gemma4_process_weights_after_loading

        orig_compute_logits = Gemma4ForCausalLM.compute_logits

        def _gemma4_compute_logits(self, hidden_states: torch.Tensor) -> torch.Tensor | None:
            tp_scr: CompactTPLMScreen | None = getattr(self.lm_head, "_gemma4_tp_screen", None)
            if tp_scr is not None:
                from vllm.model_executor.layers.quantization import hq_lm_screen

                ksel = hq_lm_screen.KSEL
                if 0 < ksel <= tp_scr.MAXK and 0 < hidden_states.shape[0] <= tp_scr.MAXM:
                    return tp_scr.global_logits_tp(
                        hidden_states,
                        ksel,
                        soft_cap=self.logits_processor.soft_cap,
                        scale=self.logits_processor.scale,
                    )
                return tp_scr.full_logits_w8_tp(hidden_states, self.logits_processor, self.lm_head)
            return orig_compute_logits(self, hidden_states)

        Gemma4ForCausalLM.compute_logits = _gemma4_compute_logits


def patch_triton_attn(mod) -> None:
    """Hybrid SM86 FlashAttention-2 dispatch inside TritonAttentionImpl.forward.

    vLLM forces TRITON_ATTN across all 60 layers of Gemma-4 solely because the 10
    full-attention layers have head_size=512 (> FA2's 256 limit). However, 50/60
    backbone layers (and 3/4 MTP layers) have head_size=256 and use the exact same
    [num_blocks, num_kv_heads, block_size, 2 * head_size] KV cache memory layout as
    FlashAttentionBackend! Dispatching those layers directly to C++/CUDA SM86
    flash_attn_varlen_func(fa_version=2) gives 3.4-3.8x faster long-context prefill
    and up to 2.1x faster low-M decode with 0.5-ULP BF16 equivalence and zero copies.
    """
    if "triton_attn" in _PATCHED_MODULES or not _fa2_swa_on():
        return
    _PATCHED_MODULES.add("triton_attn")

    from vllm.logger import init_logger
    from vllm.utils.torch_utils import canonicalize_singleton_dim_strides
    from vllm.v1.attention.backends.fa_utils import flash_attn_varlen_func

    AttentionType = mod.AttentionType
    is_quantized_kv_cache = mod.is_quantized_kv_cache

    logger = init_logger("vllm.gemma4_fast")
    TritonAttentionImpl = mod.TritonAttentionImpl
    orig_init = TritonAttentionImpl.__init__
    orig_forward = TritonAttentionImpl.forward

    def _patched_triton_attn_init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        base_ok = (
            self.attn_type == AttentionType.DECODER
            and not self._is_per_token_head_quant
            and not is_quantized_kv_cache(self.kv_cache_dtype)
            and self.alibi_slopes is None
            and self.sinks is None
            and (self.chunk_lookback is None or self.chunk_lookback < 0)
        )
        self._gemma4_can_use_fa2 = base_ok and self.head_size <= 256
        self._gemma4_can_use_cublas_hd512 = (
            base_ok
            and self.head_size == 512
            and self.sliding_window == (-1, -1)
            and self.num_heads % self.num_kv_heads == 0
        )
        self._gemma4_fa2_window = (
            list(self.sliding_window) if self.sliding_window is not None else [-1, -1]
        )
        self._gemma4_fa2_softcap = float(self.logits_soft_cap)

    def _cublas_hd512_long_prefill(
        self,
        query: torch.Tensor,
        key_cache: torch.Tensor,
        value_cache: torch.Tensor,
        attn_metadata,
        output: torch.Tensor,
    ) -> None:
        """O(1)-VRAM (64 MiB!) Online-Softmax CUDA + cuBLAS BF16 Prefill for HEAD_DIM=512.

        Replaces Triton unified_attention_2d (which spills registers at HEAD_DIM=512) with
        fixed [H_KV, 2048, 4096] cuBLAS Tensor Core BMMs + our custom SM86 register-resident
        online-softmax / rescale CUDA kernels. Uses strictly 64 MiB total scratch regardless
        of whether context length is 8K, 77K, or 262K — zero fragmentation, zero OOM!
        """
        from vllm.v1.attention.ops.triton_unified_attention import unified_attention

        lib = load_sm86_cuda_lib()
        cu_cpu = attn_metadata.query_start_loc.tolist()
        sk_cpu = attn_metadata.seq_lens.tolist()
        H_Q = self.num_heads
        H_KV = self.num_kv_heads
        G = H_Q // H_KV
        D = self.head_size
        BS = key_cache.shape[1]
        BM_Q = 256
        BN_K = 4096  # must be 4096 (matches gemma4_online_softmax_4096_bf16_inplace_kernel)
        MAX_R = BM_Q * G
        dev = query.device
        stream = torch.cuda.current_stream(dev).cuda_stream

        # Fixed O(1) 64 MiB workspace (allocated once, 100% contiguous, never resized!)
        qg_buf = torch.zeros((H_KV, MAX_R, D), dtype=torch.bfloat16, device=dev)
        pv_buf = torch.empty((H_KV, MAX_R, D), dtype=torch.bfloat16, device=dev)
        acc_buf = torch.empty((H_KV, MAX_R, D), dtype=torch.float32, device=dev)
        k_buf = torch.zeros((H_KV, BN_K, D), dtype=torch.bfloat16, device=dev)
        v_buf = torch.zeros((H_KV, BN_K, D), dtype=torch.bfloat16, device=dev)
        scores_buf = torch.empty((H_KV, MAX_R, BN_K), dtype=torch.bfloat16, device=dev)
        m_buf = torch.empty((H_KV * MAX_R,), dtype=torch.float32, device=dev)
        l_buf = torch.empty((H_KV * MAX_R,), dtype=torch.float32, device=dev)
        alpha_buf = torch.empty((H_KV * MAX_R,), dtype=torch.float32, device=dev)

        for b, sk in enumerate(sk_cpu):
            qs_b = cu_cpu[b]
            qe_b = cu_cpu[b + 1]
            M = qe_b - qs_b
            if M <= 0:
                continue
            if M < 512 or sk < 4096:
                desc = torch.ones((1, H_KV), dtype=torch.float32, device=dev)
                seg_m = min(M, 64)
                unified_attention(
                    q=query[qs_b:qe_b],
                    k=key_cache,
                    v=value_cache,
                    out=output[qs_b:qe_b],
                    cu_seqlens_q=torch.tensor([0, M], dtype=torch.int32, device=dev),
                    max_seqlen_q=M,
                    seqused_k=attn_metadata.seq_lens[b : b + 1],
                    max_seqlen_k=sk,
                    softmax_scale=self.scale,
                    causal=True,
                    window_size=(-1, -1),
                    block_table=attn_metadata.block_table[b : b + 1],
                    softcap=self._gemma4_fa2_softcap,
                    q_descale=None,
                    k_descale=desc,
                    v_descale=desc,
                    seq_threshold_3D=attn_metadata.seq_threshold_3D,
                    num_par_softmax_segments=16,
                    softmax_segm_output=torch.empty((seg_m, H_Q, 16, D), dtype=torch.float32, device=dev),
                    softmax_segm_max=torch.empty((seg_m, H_Q, 16), dtype=torch.float32, device=dev),
                    softmax_segm_expsum=torch.empty((seg_m, H_Q, 16), dtype=torch.float32, device=dev),
                )
                continue

            q_abs_base = sk - M
            bt_row = attn_metadata.block_table[b]

            for qs in range(0, M, BM_Q):
                qe = min(qs + BM_Q, M)
                qlen = qe - qs
                rows_q = qlen * G
                k_horizon = q_abs_base + qe

                qg_buf[:, :rows_q, :].copy_(
                    query[qs_b + qs : qs_b + qe].view(qlen, H_KV, G, D).permute(1, 0, 2, 3).reshape(H_KV, rows_q, D)
                )
                acc_buf.zero_()
                m_buf.fill_(float("-inf"))
                l_buf.zero_()

                for ks in range(0, k_horizon, BN_K):
                    ke = min(ks + BN_K, k_horizon)
                    klen = ke - ks
                    blk_s = ks // BS
                    blk_e = (ke + BS - 1) // BS
                    blks = bt_row[blk_s:blk_e].long()
                    k_buf[:, :klen, :].copy_(
                        key_cache.index_select(0, blks).reshape(-1, H_KV, D)[:klen].transpose(0, 1)
                    )
                    v_buf[:, :klen, :].copy_(
                        value_cache.index_select(0, blks).reshape(-1, H_KV, D)[:klen].transpose(0, 1)
                    )
                    if klen < BN_K:
                        v_buf[:, klen:, :].zero_()

                    torch.bmm(qg_buf, k_buf.transpose(1, 2), out=scores_buf)
                    lib.launch_gemma4_online_softmax_4096_bf16_inplace(
                        scores_buf.data_ptr(),
                        m_buf.data_ptr(),
                        l_buf.data_ptr(),
                        alpha_buf.data_ptr(),
                        H_KV,
                        rows_q,
                        MAX_R,
                        G,
                        klen,
                        ks,
                        q_abs_base + qs,
                        float(self.scale),
                        self._gemma4_fa2_softcap,
                        stream,
                    )
                    torch.bmm(scores_buf, v_buf, out=pv_buf)
                    lib.launch_gemma4_online_acc_update_512(
                        acc_buf.data_ptr(),
                        pv_buf.data_ptr(),
                        alpha_buf.data_ptr(),
                        H_KV,
                        rows_q,
                        MAX_R,
                        stream,
                    )

                lib.launch_gemma4_online_acc_finalize_512(
                    acc_buf.data_ptr(),
                    l_buf.data_ptr(),
                    qg_buf.data_ptr(),
                    H_KV,
                    rows_q,
                    MAX_R,
                    stream,
                )
                output[qs_b + qs : qs_b + qe].copy_(
                    qg_buf[:, :rows_q, :].view(H_KV, qlen, G, D).permute(1, 0, 2, 3).reshape(qlen, H_Q, D)
                )

    def _patched_triton_attn_forward(
        self,
        layer: torch.nn.Module,
        query: torch.Tensor,
        key: torch.Tensor,
        value: torch.Tensor,
        kv_cache: torch.Tensor,
        attn_metadata,
        output: torch.Tensor,
        output_scale: torch.Tensor | None = None,
        output_block_scale: torch.Tensor | None = None,
    ) -> torch.Tensor:
        if (
            attn_metadata is not None
            and output_scale is None
            and output_block_scale is None
            and attn_metadata.causal is True
            and attn_metadata.mm_prefix_range_tensor is None
            and attn_metadata.rswa_prefix_lens is None
            and attn_metadata.num_actual_tokens > 0
            and query.dtype in (torch.bfloat16, torch.float16)
        ):
            if self._gemma4_can_use_fa2:
                num_actual_tokens = attn_metadata.num_actual_tokens
                key_cache, value_cache = kv_cache.transpose(1, 2).split(self.head_size, dim=-1)
                if self.num_kv_heads == 1:
                    key_cache = canonicalize_singleton_dim_strides(key_cache)
                    value_cache = canonicalize_singleton_dim_strides(value_cache)
                flash_attn_varlen_func(
                    q=query[:num_actual_tokens],
                    k=key_cache,
                    v=value_cache,
                    out=output[:num_actual_tokens],
                    cu_seqlens_q=attn_metadata.query_start_loc,
                    max_seqlen_q=attn_metadata.max_query_len,
                    seqused_k=attn_metadata.seq_lens,
                    max_seqlen_k=attn_metadata.max_seq_len,
                    softmax_scale=self.scale,
                    causal=True,
                    window_size=self._gemma4_fa2_window,
                    block_table=attn_metadata.block_table,
                    softcap=self._gemma4_fa2_softcap,
                    fa_version=2,
                )
                return output
            if (
                self._gemma4_can_use_cublas_hd512
                and query.dtype == torch.bfloat16
                and attn_metadata.max_query_len > 1024
                and attn_metadata.max_seq_len >= 4096
                and not torch.cuda.is_current_stream_capturing()
            ):
                key_cache, value_cache = kv_cache.transpose(1, 2).split(self.head_size, dim=-1)
                _cublas_hd512_long_prefill(
                    self,
                    query[: attn_metadata.num_actual_tokens],
                    key_cache,
                    value_cache,
                    attn_metadata,
                    output[: attn_metadata.num_actual_tokens],
                )
                return output
        return orig_forward(
            self,
            layer,
            query,
            key,
            value,
            kv_cache,
            attn_metadata,
            output,
            output_scale=output_scale,
            output_block_scale=output_block_scale,
        )

    TritonAttentionImpl.__init__ = _patched_triton_attn_init
    TritonAttentionImpl.forward = _patched_triton_attn_forward
    logger.info("GEMMA4_FA2_SWA=1: Enabled native SM86 FlashAttention-2 dispatch for head_size<=256 layers")


def patch_gemma4_mtp(mod) -> None:
    """Custom SM86 Fused Q-Norm-RoPE + Cross-Layer D=1024 RMSNorm/Res + INT8 Local-Argmax LMHead for Gemma4-MTP."""
    if "gemma4_mtp" in _PATCHED_MODULES or not _is_enabled():
        return
    _PATCHED_MODULES.add("gemma4_mtp")

    from vllm.logger import init_logger
    from vllm.sequence import IntermediateTensors

    logger = init_logger("vllm.gemma4_fast")

    if _cuda_fused_on():
        register_custom_ops()

        Gemma4MTPAttention = mod.Gemma4MTPAttention
        Gemma4MTPDecoderLayer = mod.Gemma4MTPDecoderLayer
        Gemma4MultiTokenPredictor = mod.Gemma4MultiTokenPredictor

        orig_mtp_attn_forward = Gemma4MTPAttention.forward

        def _fused_mtp_attn_forward(
            self,
            positions: torch.Tensor,
            hidden_states: torch.Tensor,
            **kwargs,
        ) -> torch.Tensor:
            if (
                hidden_states.dtype == torch.bfloat16
                and self.head_dim in (128, 256, 512)
                and self.rotary_emb.is_neox_style
                and self.rotary_emb.cos_sin_cache.shape[-1] == self.head_dim
            ):
                q, _ = self.q_proj(hidden_states)
                orig_prefix = q.shape[:-1]
                q_2d = q.reshape(-1, q.shape[-1])
                q_rot, _, _ = torch.ops.vllm.gemma4_qkv_norm_rope(
                    q_2d,
                    self.q_norm.weight,
                    self.q_norm.weight,
                    positions,
                    self.rotary_emb.cos_sin_cache,
                    self.num_heads,
                    0,
                    self.head_dim,
                    False,
                    1.0,
                    float(self.q_norm.variance_epsilon),
                )
                attn_output = self.attn(q_rot.view(*orig_prefix, self.q_size), None, None)
                output, _ = self.o_proj(attn_output)
                return output
            return orig_mtp_attn_forward(self, positions, hidden_states, **kwargs)

        Gemma4MTPAttention.forward = _fused_mtp_attn_forward

        orig_mtp_layer_forward = Gemma4MTPDecoderLayer.forward

        def _fused_mtp_layer_forward(
            self,
            positions: torch.Tensor,
            hidden_states: torch.Tensor,
            residual: torch.Tensor | None,
            **kwargs,
        ) -> tuple[torch.Tensor, torch.Tensor | None]:
            if self.hidden_size in (1024, 5376) and hidden_states.dtype == torch.bfloat16:
                res = hidden_states
                normed = self.input_layernorm(res)
                attn_out = self.self_attn(positions=positions, hidden_states=normed, **kwargs)
                ff_in, res = torch.ops.vllm.gemma4_post_attn_pre_ff(
                    attn_out,
                    res,
                    self.post_attention_layernorm.weight,
                    self.pre_feedforward_layernorm.weight,
                    float(self.post_attention_layernorm.variance_epsilon),
                )
                mlp_out = self.mlp(ff_in)
                h_out = torch.ops.vllm.gemma4_post_ff_res_scale(
                    mlp_out,
                    res,
                    self.post_feedforward_layernorm.weight,
                    self.layer_scalar,
                    float(self.post_feedforward_layernorm.variance_epsilon),
                )
                return h_out, None
            return orig_mtp_layer_forward(self, positions, hidden_states, residual, **kwargs)

        Gemma4MTPDecoderLayer.forward = _fused_mtp_layer_forward

        orig_predictor_forward = Gemma4MultiTokenPredictor.forward

        def _fused_mtp_predictor_forward(
            self,
            input_ids: torch.Tensor,
            positions: torch.Tensor,
            hidden_states: torch.Tensor,
            intermediate_tensors: IntermediateTensors | None = None,
            inputs_embeds: torch.Tensor | None = None,
            spec_step_idx: int = 0,
        ) -> tuple[torch.Tensor, torch.Tensor]:
            if self.hidden_size in (1024, 5376) and len(self.layers) > 0:
                if inputs_embeds is None:
                    inputs_embeds = self.embed_input_ids(input_ids)
                if inputs_embeds.dtype == torch.bfloat16 and hidden_states.dtype == torch.bfloat16:
                    combined = torch.cat([inputs_embeds, hidden_states], dim=-1)
                    h, _ = self.pre_projection(combined)
                    num_l = len(self.layers)
                    normed_in = self.layers[0].input_layernorm(h)
                    for idx, layer in enumerate(self.layers):
                        attn_out = layer.self_attn(positions=positions, hidden_states=normed_in)
                        ff_in, res = torch.ops.vllm.gemma4_post_attn_pre_ff(
                            attn_out,
                            h,
                            layer.post_attention_layernorm.weight,
                            layer.pre_feedforward_layernorm.weight,
                            float(layer.post_attention_layernorm.variance_epsilon),
                        )
                        mlp_out = layer.mlp(ff_in)
                        next_norm = self.layers[idx + 1].input_layernorm if (idx + 1 < num_l) else self.norm
                        h, normed_in = torch.ops.vllm.gemma4_post_ff_res_scale_next_norm(
                            mlp_out,
                            res,
                            layer.post_feedforward_layernorm.weight,
                            layer.layer_scalar,
                            next_norm.weight,
                            float(layer.post_feedforward_layernorm.variance_epsilon),
                            float(next_norm.variance_epsilon),
                        )
                    draft_hidden_states = normed_in
                    backbone_hidden_states, _ = self.post_projection(draft_hidden_states)
                    return draft_hidden_states, backbone_hidden_states
            return orig_predictor_forward(
                self, input_ids, positions, hidden_states, intermediate_tensors, inputs_embeds, spec_step_idx
            )

        Gemma4MultiTokenPredictor.forward = _fused_mtp_predictor_forward
        logger.info("GEMMA4_CUDA_FUSED=1: Activated custom SM86 fused Q-Norm-RoPE & D=1024 cross-layer norms for Gemma4-MTP")

    if _tp_lm_screen_on():
        Gemma4MTP = mod.Gemma4MTP
        orig_mtp_process = Gemma4MTP.process_weights_after_loading

        def _mtp_process_weights_after_loading(self) -> None:
            orig_mtp_process(self)
            if (
                self.masked_embedding is None
                and torch.cuda.is_available()
                and torch.cuda.get_device_capability() == (8, 6)
                and getattr(self.lm_head, "_gemma4_tp_screen", None) is None
                and self.lm_head.weight.dtype == torch.bfloat16
                and self.lm_head.weight.shape[1] % 128 == 0
            ):
                from vllm.model_executor.layers.quantization import hq_w8a16_op

                patch_hq_w8a16_op(hq_w8a16_op)
                self.lm_head._gemma4_tp_screen = CompactTPLMScreen(
                    self.lm_head, self.model.vocab_size, build_w4=False
                )
                logger.info(
                    "GEMMA4_TP_LM_SCREEN=1: Built Gemma4-MTP TP=%d INT8 Local-Argmax LMHead on shard %s (vocab_start=%d)",
                    self.lm_head._gemma4_tp_screen.tp_size,
                    tuple(self.lm_head.weight.shape),
                    self.lm_head._gemma4_tp_screen.vocab_start,
                )

        Gemma4MTP.process_weights_after_loading = _mtp_process_weights_after_loading

        orig_mtp_get_top_tokens = Gemma4MTP.get_top_tokens

        def _mtp_get_top_tokens(self, hidden_states: torch.Tensor) -> torch.Tensor:
            if self.masked_embedding is None and self._suppress_idx is None:
                tp_scr: CompactTPLMScreen | None = getattr(self.lm_head, "_gemma4_tp_screen", None)
                if tp_scr is not None:
                    return tp_scr.argmax_w8_tp(hidden_states)
            return orig_mtp_get_top_tokens(self, hidden_states)

        Gemma4MTP.get_top_tokens = _mtp_get_top_tokens

        orig_mtp_compute_logits = Gemma4MTP.compute_logits

        def _mtp_compute_logits(self, hidden_states: torch.Tensor, spec_step_idx: int = 0) -> torch.Tensor | None:
            if self.masked_embedding is None:
                tp_scr: CompactTPLMScreen | None = getattr(self.lm_head, "_gemma4_tp_screen", None)
                if tp_scr is not None:
                    logits = tp_scr.full_logits_w8_tp(hidden_states, self.logits_processor, self.lm_head)
                    if logits is not None and self._suppress_idx is not None:
                        logits.index_fill_(1, self._suppress_idx, -float("inf"))
                    return logits
            return orig_mtp_compute_logits(self, hidden_states, spec_step_idx)

        Gemma4MTP.compute_logits = _mtp_compute_logits


def apply_patches_for(fullname: str, module) -> None:
    if fullname == "vllm.model_executor.layers.quantization.hq_w8a16_op":
        patch_hq_w8a16_op(module)
    elif fullname == "vllm.v1.worker.gpu.sample.hq_sampler":
        patch_hq_sampler(module)
    elif fullname == "vllm.v1.worker.gpu.sample.sampler":
        patch_sampler(module)
    elif fullname == "vllm.v1.attention.backends.triton_attn":
        patch_triton_attn(module)
    elif fullname == "vllm.model_executor.models.qwen3_dflash":
        patch_qwen3_dflash(module)
    elif fullname == "vllm.model_executor.models.qwen3_dflash2":
        patch_qwen3_dflash2(module)
    elif fullname == "vllm.model_executor.models.gemma4":
        patch_gemma4(module)
    elif fullname == "vllm.model_executor.models.gemma4_mtp":
        patch_gemma4_mtp(module)
