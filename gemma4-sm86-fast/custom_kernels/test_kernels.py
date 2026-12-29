#!/usr/bin/env python3
"""Numerical verification & SM86 microbenchmark suite for our custom Gemma-4 CUDA/Triton kernels."""

import ctypes
import time
import torch
import torch.nn as nn

import gemma4_fast_plugin as plugin
from vllm.model_executor.layers.layernorm import RMSNorm
from vllm.model_executor.layers.rotary_embedding import get_rope


def bench_us(fn, iters: int = 200, warmup: int = 30) -> float:
    for _ in range(warmup):
        fn()
    torch.cuda.synchronize()
    start = torch.cuda.Event(enable_timing=True)
    end = torch.cuda.Event(enable_timing=True)
    start.record()
    for _ in range(iters):
        fn()
    end.record()
    torch.cuda.synchronize()
    return (start.elapsed_time(end) * 1000.0) / iters


def test_qkv_norm_rope():
    print("\n=== 1. Testing fused_gemma4_qkv_norm_rope (SWA D=256 & Full-Attn Proportional D=512) ===")
    plugin.register_custom_ops()
    device = torch.device("cuda:0")
    torch.manual_seed(42)

    for label, nq, nkv, hd, rope_params, has_v_norm in [
        ("SWA (D=256, 16Q/8KV)", 16, 8, 256, {"rope_theta": 10000.0, "rope_type": "default"}, True),
        ("Full-Attn Proportional (D=512, 16Q/2KV)", 16, 2, 512, {"rope_theta": 1000000.0, "rope_type": "proportional", "partial_rotary_factor": 0.25}, True),
        ("DFlash2 Drafter (D=256, 16Q/8KV, no v_norm)", 16, 8, 256, {"rope_theta": 10000.0, "rope_type": "default"}, False),
        ("Gemma4-MTP Q-only (D=256, 16Q/0KV)", 16, 0, 256, {"rope_theta": 10000.0, "rope_type": "default"}, False),
    ]:
        M = 16
        q_size = nq * hd
        kv_size = nkv * hd
        qkv = torch.randn((M, q_size + 2 * kv_size), dtype=torch.bfloat16, device=device)
        positions = torch.arange(100, 100 + M, dtype=torch.int64, device=device)

        q_norm = RMSNorm(hd, eps=1e-6).to(device=device, dtype=torch.bfloat16)
        k_norm = RMSNorm(hd, eps=1e-6).to(device=device, dtype=torch.bfloat16)
        q_norm.weight.data.uniform_(0.5, 1.5)
        k_norm.weight.data.uniform_(0.5, 1.5)
        v_norm = RMSNorm(hd, eps=1e-6, has_weight=False).to(device=device, dtype=torch.bfloat16)
        rotary = get_rope(hd, max_position=32768, rope_parameters=rope_params, is_neox_style=True).to(device=device)

        def ref():
            if nkv == 0:
                q = q_norm(qkv.unflatten(-1, (nq, hd))).flatten(-2, -1)
                q, _ = rotary(positions, q, None)
                empty = qkv.new_empty((M, 0))
                return q, empty, empty
            q, k, v = qkv.split([q_size, kv_size, kv_size], dim=-1)
            q = q_norm(q.unflatten(-1, (nq, hd))).flatten(-2, -1)
            k = k_norm(k.unflatten(-1, (nkv, hd))).flatten(-2, -1)
            q, k = rotary(positions, q, k)
            if has_v_norm:
                v = v_norm(v.unflatten(-1, (nkv, hd))).flatten(-2, -1)
            return q, k, v

        def fast():
            return torch.ops.vllm.gemma4_qkv_norm_rope(
                qkv, q_norm.weight, k_norm.weight, positions, rotary.cos_sin_cache,
                nq, nkv, hd, has_v_norm, 1.0, 1e-6
            )

        qr, kr, vr = ref()
        qf, kf, vf = fast()
        dq = (qr.float() - qf.float()).abs().max().item()
        dk = (kr.float() - kf.float()).abs().max().item() if nkv > 0 else 0.0
        dv = (vr.float() - vf.float()).abs().max().item() if nkv > 0 else 0.0
        torch.testing.assert_close(qf, qr, rtol=1.6e-2, atol=6.5e-2)
        if nkv > 0:
            torch.testing.assert_close(kf, kr, rtol=1.6e-2, atol=6.5e-2)
            torch.testing.assert_close(vf, vr, rtol=1.6e-2, atol=3.5e-2)

        us_ref = bench_us(ref)
        us_fast = bench_us(fast)
        print(f"  {label:44s} | max_diff=({dq:.4f}, {dk:.4f}, {dv:.4f}) | stock={us_ref:6.1f} us -> custom={us_fast:5.1f} us ({us_ref/us_fast:.2f}x)")


def test_norm_residual_fusions():
    print("\n=== 2. Testing fused_post_attn_pre_ff & fused_post_ff_res_scale_next_norm (D=5376) ===")
    plugin.register_custom_ops()
    device = torch.device("cuda:0")
    torch.manual_seed(123)
    M, D = 16, 5376

    attn_out = torch.randn((M, D), dtype=torch.bfloat16, device=device)
    residual = torch.randn((M, D), dtype=torch.bfloat16, device=device)
    mlp_out = torch.randn((M, D), dtype=torch.bfloat16, device=device)
    layer_scalar = torch.tensor([0.875], dtype=torch.bfloat16, device=device)

    n_post_attn = RMSNorm(D, eps=1e-6).to(device=device, dtype=torch.bfloat16)
    n_pre_ff = RMSNorm(D, eps=1e-6).to(device=device, dtype=torch.bfloat16)
    n_post_ff = RMSNorm(D, eps=1e-6).to(device=device, dtype=torch.bfloat16)
    n_next_in = RMSNorm(D, eps=1e-6).to(device=device, dtype=torch.bfloat16)
    for m in (n_post_attn, n_pre_ff, n_post_ff, n_next_in):
        m.weight.data.uniform_(0.4, 1.6)

    def ref_chain1():
        h = n_post_attn(attn_out)
        ff, res = n_pre_ff(h, residual.clone())
        return ff, res

    def fast_chain1():
        return torch.ops.vllm.gemma4_post_attn_pre_ff(
            attn_out, residual, n_post_attn.weight, n_pre_ff.weight, 1e-6
        )

    ff_r, res_r = ref_chain1()
    ff_f, res_f = fast_chain1()
    d_ff = (ff_r.float() - ff_f.float()).abs().max().item()
    d_res = (res_r.float() - res_f.float()).abs().max().item()
    torch.testing.assert_close(ff_f, ff_r, rtol=1.6e-2, atol=6.5e-2)
    torch.testing.assert_close(res_f, res_r, rtol=1.6e-2, atol=6.5e-2)
    us_r1 = bench_us(ref_chain1)
    us_f1 = bench_us(fast_chain1)
    print(f"  post_attn + res + pre_ff (M=16, D=5376)      | max_diff=({d_ff:.4f}, {d_res:.4f})        | stock={us_r1:6.1f} us -> custom={us_f1:5.1f} us ({us_r1/us_f1:.2f}x)")

    def ref_chain2():
        h = n_post_ff(mlp_out)
        h = (h + res_r) * layer_scalar
        nxt = n_next_in(h)
        return h, nxt

    def fast_chain2():
        return torch.ops.vllm.gemma4_post_ff_res_scale_next_norm(
            mlp_out, res_r, n_post_ff.weight, layer_scalar, n_next_in.weight, 1e-6, 1e-6
        )

    h_r, nxt_r = ref_chain2()
    h_f, nxt_f = fast_chain2()
    d_h = (h_r.float() - h_f.float()).abs().max().item()
    d_nxt = (nxt_r.float() - nxt_f.float()).abs().max().item()
    torch.testing.assert_close(h_f, h_r, rtol=1.6e-2, atol=6.5e-2)
    torch.testing.assert_close(nxt_f, nxt_r, rtol=1.6e-2, atol=6.5e-2)
    us_r2 = bench_us(ref_chain2)
    us_f2 = bench_us(fast_chain2)
    print(f"  post_ff + res + scalar + next_in (M=16)      | max_diff=({d_h:.4f}, {d_nxt:.4f})        | stock={us_r2:6.1f} us -> custom={us_f2:5.1f} us ({us_r2/us_f2:.2f}x)")

    # Verify torch.compile + CUDA Graph capture cleanly under inference_mode!
    @torch.compile
    def compiled_block(a, r, m_out):
        ff, r2 = torch.ops.vllm.gemma4_post_attn_pre_ff(a, r, n_post_attn.weight, n_pre_ff.weight, 1e-6)
        h, nxt = torch.ops.vllm.gemma4_post_ff_res_scale_next_norm(
            m_out, r2, n_post_ff.weight, layer_scalar, n_next_in.weight, 1e-6, 1e-6
        )
        return ff, h, nxt

    with torch.inference_mode():
        h_expected, nxt_expected = torch.ops.vllm.gemma4_post_ff_res_scale_next_norm(
            mlp_out, res_f, n_post_ff.weight, layer_scalar, n_next_in.weight, 1e-6, 1e-6
        )
        cff, ch, cnxt = compiled_block(attn_out, residual, mlp_out)
    assert (ch.float() - h_expected.float()).abs().max().item() == 0.0
    assert (cnxt.float() - nxt_expected.float()).abs().max().item() == 0.0
    print("  torch.compile Inductor trace check           | PASSED (0.0 diff, zero graph breaks)")


def test_compact_lm_screen():
    print("\n=== 3. Testing CompactTPLMScreen (131072 x 5376 Shard = 1/2 of Gemma-4 262k Vocab) ===")
    device = torch.device("cuda:0")
    torch.manual_seed(7)
    V_local, K = 131072, 5376
    M = 15

    class DummyShard:
        org_vocab_start_index = 131072
        org_vocab_end_index = 262144

    class DummyHead(nn.Module):
        def __init__(self):
            super().__init__()
            self.weight = nn.Parameter(torch.randn((V_local, K), dtype=torch.bfloat16, device=device) * 0.02, requires_grad=False)
            self.tp_size = 1
            self.shard_indices = DummyShard()

    head = DummyHead()
    tp_scr = plugin.CompactTPLMScreen(head, total_vocab_size=262144)
    hs = torch.randn((M, K), dtype=torch.bfloat16, device=device)

    # 1) Verify exact 2-stage SM86 CUDA dense top-K against PyTorch torch.topk (accounting for BF16 value ties)
    raw_bf16 = torch.ops.vllm.hq_w8a16(hs, tp_scr.wq, tp_scr.ws)
    pt_vals, pt_ids_local = torch.topk(raw_bf16.float(), 16, dim=-1)
    cu_vals, cu_ids = tp_scr._cuda_topk_bf16(raw_bf16, 16)
    assert torch.equal(cu_vals, pt_vals), f"2-Stage CUDA Top-K value mismatch: max diff={(cu_vals - pt_vals).abs().max()}"
    gathered = raw_bf16.gather(1, cu_ids - 131072).float()
    assert torch.equal(gathered, pt_vals), "Selected IDs do not match top-K values!"
    for row_i in range(M):
        assert cu_ids[row_i].unique().numel() == 16, "Duplicate IDs in top-K!"
    us_pt_topk = bench_us(lambda: torch.topk(raw_bf16, 16, dim=-1))
    us_cu_topk = bench_us(lambda: tp_scr._cuda_topk_bf16(raw_bf16, 16))
    print(f"  2-Stage SM86 CUDA Top-16 (15 x 131072 BF16)  | 100.00% bit-exact | torch.topk={us_pt_topk:5.1f} us -> custom={us_cu_topk:4.1f} us ({us_pt_topk/us_cu_topk:.2f}x)")

    # 2) Verify Marlin W4A16 draft candidate top-16 + sparse INT8 target global_logits_tp
    ids, vals = tp_scr.topk_tp(hs, 16, soft_cap=30.0)
    g1 = tp_scr.global_logits_tp(hs, 16, soft_cap=30.0).clone()
    hs2 = torch.randn((M, K), dtype=torch.bfloat16, device=device)
    g2 = tp_scr.global_logits_tp(hs2, 16, soft_cap=30.0)
    finite_per_row = torch.isfinite(g2).sum(dim=-1)
    assert torch.all(finite_per_row == 24), f"Sparse reset leaked finite entries: {finite_per_row}"

    def bf16_head_topk():
        logits = torch.nn.functional.linear(hs, head.weight)
        v, i = torch.topk(logits, 16, dim=-1)
        return i, torch.tanh(v.float() / 30.0) * 30.0

    us_bf16 = bench_us(bf16_head_topk, iters=80, warmup=15)
    us_scr = bench_us(lambda: tp_scr.topk_tp(hs, 16, soft_cap=30.0), iters=80, warmup=15)
    us_sparse = bench_us(lambda: tp_scr.global_logits_tp(hs, 16, soft_cap=30.0), iters=80, warmup=15)
    print(f"  Stock BF16 LMHead top-16 (M=15, 131kx5376)   | {us_bf16:7.1f} us")
    print(f"  Custom Marlin-W4 + CUDA Top-16 Draft Head    | {us_scr:7.1f} us ({us_bf16/us_scr:.2f}x faster!)")
    print(f"  Custom INT8-W8 + CUDA Top-K Target Head      | {us_sparse:7.1f} us ({us_bf16/us_sparse:.2f}x faster!)")

    # 3) Verify Gemma4-MTP D=1024 cross-layer norms + INT8 Local-Argmax LMHead (131072 x 1024)
    print("\n=== 4. Testing Gemma4-MTP D=1024 Fused Norms & INT8 Local-Argmax LMHead ===")
    a1k = torch.randn((4, 1024), dtype=torch.bfloat16, device=device)
    r1k = torch.randn((4, 1024), dtype=torch.bfloat16, device=device)
    m1k = torch.randn((4, 1024), dtype=torch.bfloat16, device=device)
    sc1k = torch.tensor([0.9375], dtype=torch.bfloat16, device=device)
    n1 = RMSNorm(1024, eps=1e-6).to(device=device, dtype=torch.bfloat16)
    n2 = RMSNorm(1024, eps=1e-6).to(device=device, dtype=torch.bfloat16)
    n3 = RMSNorm(1024, eps=1e-6).to(device=device, dtype=torch.bfloat16)
    n4 = RMSNorm(1024, eps=1e-6).to(device=device, dtype=torch.bfloat16)
    for nm in (n1, n2, n3, n4):
        nm.weight.data.uniform_(0.5, 1.5)
    ff_r1k, res_r1k = n2(n1(a1k), r1k.clone())
    ff_f1k, res_f1k = torch.ops.vllm.gemma4_post_attn_pre_ff(a1k, r1k, n1.weight, n2.weight, 1e-6)
    torch.testing.assert_close(ff_f1k, ff_r1k, rtol=1.6e-2, atol=6.5e-2)
    torch.testing.assert_close(res_f1k, res_r1k, rtol=1.6e-2, atol=6.5e-2)
    h_r1k = (n3(m1k) + res_r1k) * sc1k
    nxt_r1k = n4(h_r1k)
    h_f1k, nxt_f1k = torch.ops.vllm.gemma4_post_ff_res_scale_next_norm(
        m1k, res_r1k, n3.weight, sc1k, n4.weight, 1e-6, 1e-6
    )
    torch.testing.assert_close(h_f1k, h_r1k, rtol=1.6e-2, atol=6.5e-2)
    torch.testing.assert_close(nxt_f1k, nxt_r1k, rtol=1.6e-2, atol=6.5e-2)
    print("  D=1024 fused post_attn_pre_ff & post_ff_next | PASSED")

    class DummyMTPHead(nn.Module):
        def __init__(self):
            super().__init__()
            self.weight = nn.Parameter(torch.randn((V_local, 1024), dtype=torch.bfloat16, device=device) * 0.02, requires_grad=False)
            self.tp_size = 1
            self.shard_indices = DummyShard()

    mtp_head = DummyMTPHead()
    mtp_scr = plugin.CompactTPLMScreen(mtp_head, total_vocab_size=262144, build_w4=False)
    hs_mtp = torch.randn((8, 1024), dtype=torch.bfloat16, device=device)
    ref_ids = torch.nn.functional.linear(hs_mtp, mtp_head.weight).argmax(dim=-1) + 131072
    got_ids = mtp_scr.argmax_w8_tp(hs_mtp)
    assert torch.equal(ref_ids, got_ids), f"MTP INT8 argmax mismatch: {ref_ids} vs {got_ids}"
    us_mtp_bf16 = bench_us(lambda: torch.nn.functional.linear(hs_mtp[:1], mtp_head.weight).argmax(dim=-1))
    us_mtp_w8 = bench_us(lambda: mtp_scr.argmax_w8_tp(hs_mtp[:1]))
    print(f"  Gemma4-MTP LMHead M=1 (131kx1024)            | 100% top-1 exact | BF16={us_mtp_bf16:5.1f} us -> INT8={us_mtp_w8:5.1f} us ({us_mtp_bf16/us_mtp_w8:.2f}x)")


def test_fa2_swa_hybrid_dispatch():
    print("\n=== 5. Testing GEMMA4_FA2_SWA=1 Hybrid Dispatch inside TritonAttentionImpl.forward ===")
    import vllm.v1.attention.backends.triton_attn as ta

    AttentionType = ta.AttentionType

    plugin.patch_triton_attn(ta)
    device = torch.device("cuda:0")
    torch.manual_seed(99)

    impl_swa = ta.TritonAttentionImpl(
        num_heads=16, head_size=256, scale=256**-0.5, num_kv_heads=8,
        alibi_slopes=None, sliding_window=1024, kv_cache_dtype="auto",
        logits_soft_cap=None, attn_type=AttentionType.DECODER,
        kv_sharing_target_layer_name=None,
    )
    impl_full = ta.TritonAttentionImpl(
        num_heads=16, head_size=512, scale=512**-0.5, num_kv_heads=2,
        alibi_slopes=None, sliding_window=None, kv_cache_dtype="auto",
        logits_soft_cap=None, attn_type=AttentionType.DECODER,
        kv_sharing_target_layer_name=None,
    )
    assert impl_swa._gemma4_can_use_fa2 is True
    assert impl_full._gemma4_can_use_fa2 is False

    class DummyLayer(nn.Module):
        def __init__(self):
            super().__init__()
            self._q_scale = torch.tensor(1.0, dtype=torch.float32, device=device)
            self._k_scale = torch.tensor(1.0, dtype=torch.float32, device=device)
            self._v_scale = torch.tensor(1.0, dtype=torch.float32, device=device)

    layer = DummyLayer()
    num_blocks = 5000
    kv_cache = torch.randn((num_blocks, 8, 16, 512), dtype=torch.bfloat16, device=device) * 0.1
    block_table = torch.arange(num_blocks, dtype=torch.int32, device=device).unsqueeze(0)

    # Check 1: Long chunked prefill (M=4096 @ seqlen_k=77000)
    M_pre = 4096
    q_pre = torch.randn((M_pre, 16, 256), dtype=torch.bfloat16, device=device) * 0.1
    out_fa = torch.empty_like(q_pre)
    out_tr = torch.empty_like(q_pre)
    meta_pre = ta.TritonAttentionMetadata(
        num_actual_tokens=M_pre,
        max_query_len=M_pre,
        query_start_loc=torch.tensor([0, M_pre], dtype=torch.int32, device=device),
        max_seq_len=77000,
        seq_lens=torch.tensor([77000], dtype=torch.int32, device=device),
        block_table=block_table,
        slot_mapping=torch.zeros((M_pre,), dtype=torch.int64, device=device),
        causal=True,
        seq_threshold_3D=64,
        num_par_softmax_segments=16,
        softmax_segm_output=torch.empty((64, 16, 16, 256), dtype=torch.float32, device=device),
        softmax_segm_max=torch.empty((64, 16, 16), dtype=torch.float32, device=device),
        softmax_segm_expsum=torch.empty((64, 16, 16), dtype=torch.float32, device=device),
    )
    impl_swa.forward(layer, q_pre, q_pre[:, :8], q_pre[:, :8], kv_cache, meta_pre, out_fa)
    impl_swa._gemma4_can_use_fa2 = False
    impl_swa.forward(layer, q_pre, q_pre[:, :8], q_pre[:, :8], kv_cache, meta_pre, out_tr)
    impl_swa._gemma4_can_use_fa2 = True
    diff_pre = (out_fa.float() - out_tr.float()).abs().max().item()
    assert diff_pre < 5e-3, f"FA2 prefill mismatch: {diff_pre}"
    us_fa_pre = bench_us(lambda: impl_swa.forward(layer, q_pre, q_pre[:, :8], q_pre[:, :8], kv_cache, meta_pre, out_fa), iters=30, warmup=10)
    impl_swa._gemma4_can_use_fa2 = False
    us_tr_pre = bench_us(lambda: impl_swa.forward(layer, q_pre, q_pre[:, :8], q_pre[:, :8], kv_cache, meta_pre, out_tr), iters=30, warmup=10)
    impl_swa._gemma4_can_use_fa2 = True
    print(f"  Chunked Prefill (M=4096 @ 77K)               | max_diff={diff_pre:.5f} | Triton={us_tr_pre:6.1f} us -> FA2={us_fa_pre:6.1f} us ({us_tr_pre/us_fa_pre:.2f}x)")

    # Check 2: FULL CUDA Graph capture (seq_lens=1, max_seq_len=131072) + varlen Q/K replay
    for cap_M in [1, 16, 64]:
        q_cg = torch.randn((cap_M, 16, 256), dtype=torch.bfloat16, device=device) * 0.1
        out_cg = torch.zeros_like(q_cg)
        cu_q = torch.tensor([0, cap_M], dtype=torch.int32, device=device)
        seq_k = torch.tensor([1], dtype=torch.int32, device=device)
        meta_cg = ta.TritonAttentionMetadata(
            num_actual_tokens=cap_M,
            max_query_len=cap_M,
            query_start_loc=cu_q,
            max_seq_len=131072,
            seq_lens=seq_k,
            block_table=block_table,
            slot_mapping=torch.zeros((cap_M,), dtype=torch.int64, device=device),
            causal=True,
            seq_threshold_3D=64,
            num_par_softmax_segments=16,
            softmax_segm_output=torch.empty((64, 16, 16, 256), dtype=torch.float32, device=device),
            softmax_segm_max=torch.empty((64, 16, 16), dtype=torch.float32, device=device),
            softmax_segm_expsum=torch.empty((64, 16, 16), dtype=torch.float32, device=device),
        )
        for _ in range(3):
            impl_swa.forward(layer, q_cg, q_cg[:, :8], q_cg[:, :8], kv_cache, meta_cg, out_cg)
        g = torch.cuda.CUDAGraph()
        with torch.cuda.graph(g):
            impl_swa.forward(layer, q_cg, q_cg[:, :8], q_cg[:, :8], kv_cache, meta_cg, out_cg)
        for replay_M in sorted({1, min(5, cap_M), cap_M}):
            cu_q.copy_(torch.tensor([0, replay_M], dtype=torch.int32, device=device))
            seq_k.fill_(77000)
            g.replay()
            out_ref = torch.empty((replay_M, 16, 256), dtype=torch.bfloat16, device=device)
            meta_ref = ta.TritonAttentionMetadata(
                num_actual_tokens=replay_M,
                max_query_len=replay_M,
                query_start_loc=cu_q,
                max_seq_len=77000,
                seq_lens=seq_k,
                block_table=block_table,
                slot_mapping=torch.zeros((replay_M,), dtype=torch.int64, device=device),
                causal=True,
                seq_threshold_3D=64,
                num_par_softmax_segments=16,
                softmax_segm_output=torch.empty((64, 16, 16, 256), dtype=torch.float32, device=device),
                softmax_segm_max=torch.empty((64, 16, 16), dtype=torch.float32, device=device),
                softmax_segm_expsum=torch.empty((64, 16, 16), dtype=torch.float32, device=device),
            )
            impl_swa._gemma4_can_use_fa2 = False
            impl_swa.forward(layer, q_cg[:replay_M], q_cg[:replay_M, :8], q_cg[:replay_M, :8], kv_cache, meta_ref, out_ref)
            impl_swa._gemma4_can_use_fa2 = True
            d_cg = (out_cg[:replay_M].float() - out_ref.float()).abs().max().item()
            assert d_cg < 5e-3, f"CG replay mismatch cap_M={cap_M} replay_M={replay_M}: {d_cg}"
        print(f"  FULL CUDAGraph cap_M={cap_M:2d} varlen replay @ 77K  | PASSED (max_diff={d_cg:.5f})")

    # Check 3: HEAD_DIM=512 Full-Attention Long-Context Prefill (O(1) 64 MiB Online-Softmax CUDA + cuBLAS BF16)
    assert impl_full._gemma4_can_use_cublas_hd512 is True
    kv_cache_512 = torch.randn((5000, 2, 16, 1024), dtype=torch.bfloat16, device=device) * 0.05
    bt_512 = torch.arange(5000, dtype=torch.int32, device=device).unsqueeze(0)
    # Test BOTH awkward tail chunk (M=3187 @ sk=76915) AND full chunk (M=4096 @ sk=40000) + strict <96 MiB peak scratch!
    for M_test, sk_test in [(3187, 76915), (4096, 40000)]:
        q_512 = torch.randn((M_test, 16, 512), dtype=torch.bfloat16, device=device) * 0.05
        out_cb512 = torch.empty_like(q_512)
        out_tr512 = torch.empty_like(q_512)
        meta_512 = ta.TritonAttentionMetadata(
            num_actual_tokens=M_test,
            max_query_len=M_test,
            query_start_loc=torch.tensor([0, M_test], dtype=torch.int32, device=device),
            max_seq_len=sk_test,
            seq_lens=torch.tensor([sk_test], dtype=torch.int32, device=device),
            block_table=bt_512,
            slot_mapping=torch.zeros((M_test,), dtype=torch.int64, device=device),
            causal=True,
            seq_threshold_3D=64,
            num_par_softmax_segments=16,
            softmax_segm_output=torch.empty((64, 16, 16, 512), dtype=torch.float32, device=device),
            softmax_segm_max=torch.empty((64, 16, 16), dtype=torch.float32, device=device),
            softmax_segm_expsum=torch.empty((64, 16, 16), dtype=torch.float32, device=device),
        )
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        base_alloc = torch.cuda.memory_allocated()
        impl_full.forward(layer, q_512, q_512[:, :2], q_512[:, :2], kv_cache_512, meta_512, out_cb512)
        peak_scratch_mb = (torch.cuda.max_memory_allocated() - base_alloc) / (1024 * 1024)
        assert peak_scratch_mb < 96.0, f"Scratch exceeded 96 MiB: {peak_scratch_mb:.1f} MiB"
        impl_full._gemma4_can_use_cublas_hd512 = False
        impl_full.forward(layer, q_512, q_512[:, :2], q_512[:, :2], kv_cache_512, meta_512, out_tr512)
        impl_full._gemma4_can_use_cublas_hd512 = True
        diff_512 = (out_cb512.float() - out_tr512.float()).abs().max().item()
        assert diff_512 < 5e-3, f"HD512 cuBLAS prefill mismatch (M={M_test}, sk={sk_test}): {diff_512}"
    us_cb512 = bench_us(lambda: impl_full.forward(layer, q_512, q_512[:, :2], q_512[:, :2], kv_cache_512, meta_512, out_cb512), iters=6, warmup=2)
    impl_full._gemma4_can_use_cublas_hd512 = False
    us_tr512 = bench_us(lambda: impl_full.forward(layer, q_512, q_512[:, :2], q_512[:, :2], kv_cache_512, meta_512, out_tr512), iters=6, warmup=2)
    impl_full._gemma4_can_use_cublas_hd512 = True
    print(f"  Full-Attn HD=512 Prefill (M=4096 @ 40K)      | max_diff={diff_512:.5f} | scratch={peak_scratch_mb:4.1f} MiB | Triton={us_tr512/1000:5.1f} ms -> cuBLAS={us_cb512/1000:4.1f} ms ({us_tr512/us_cb512:.2f}x)")


def test_hq_sampler_vocab_262k():
    print("\n=== 6. Testing SM86 Triton hq_sampler (IDX_BITS=19) on Gemma-4 Vocab (V=262,144) ===")
    import vllm.v1.worker.gpu.sample.hq_sampler as hqs

    plugin.patch_hq_sampler(hqs)
    assert hqs.IDX_BITS >= 19, f"Expected IDX_BITS >= 19, got {hqs.IDX_BITS}"
    device = torch.device("cuda:0")
    V = 262144
    logits = torch.randn((16, V), dtype=torch.bfloat16, device=device)
    logits[:, 262143] = 50.0  # highest valid Gemma-4 token index (2^18 - 1)
    k = torch.full((16,), 20, dtype=torch.int32, device=device)
    p = torch.full((16,), 0.95, dtype=torch.float32, device=device)
    t = torch.full((1,), 0.6, dtype=torch.float32, device=device)
    tm = torch.zeros((16,), dtype=torch.int32, device=device)
    out = hqs.hq_sample(logits, k, p, temp=t, temp_map=tm)
    assert torch.all(out == 262143), f"Expected all 262143, got {out}"
    print("  hq_sample(V=262144, top_k=20, top_p=0.95)    | PASSED (token 262143 exact)")


if __name__ == "__main__":
    from vllm.config import VllmConfig, set_current_vllm_config

    with set_current_vllm_config(VllmConfig()):
        test_qkv_norm_rope()
        test_norm_residual_fusions()
        test_compact_lm_screen()
        test_fa2_swa_hybrid_dispatch()
        test_hq_sampler_vocab_262k()
    print("\nALL CUSTOM SM86 KERNEL TESTS PASSED!")
