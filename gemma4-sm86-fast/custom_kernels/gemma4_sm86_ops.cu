// Custom SM86 (Ampere RTX 3090) Fused CUDA Kernels for Gemma-4-31B-it + DFlash2-b16
// Compiled with: nvcc -O3 -arch=sm_86 --use_fast_math -Xcompiler -fPIC -shared gemma4_sm86_ops.cu -o libgemma4_sm86_ops.so

#include <cuda_runtime.h>
#include <cuda_bf16.h>
#include <stdint.h>
#include <math.h>

namespace {

__device__ __forceinline__ float warp_reduce_sum(float val) {
    #pragma unroll
    for (int offset = 16; offset > 0; offset >>= 1) {
        val += __shfl_xor_sync(0xffffffff, val, offset);
    }
    return val;
}

__device__ __forceinline__ void warp_reduce_argmax(float& val, int& idx) {
    #pragma unroll
    for (int offset = 16; offset > 0; offset >>= 1) {
        float other_val = __shfl_xor_sync(0xffffffff, val, offset);
        int other_idx = __shfl_xor_sync(0xffffffff, idx, offset);
        if (other_val > val || (other_val == val && other_idx >= 0 && (idx < 0 || other_idx < idx))) {
            val = other_val;
            idx = other_idx;
        }
    }
}

struct alignas(8) bf16x4 {
    __nv_bfloat16 v[4];
};

struct alignas(16) bf16x8 {
    __nv_bfloat16 v[8];
};

// ============================================================================
// 1. Fused Gemma-4 / DFlash2 QKV Split + Per-Head Q/K/V RMSNorm + Neox RoPE
//    1 warp (32 threads) per (token, head), 4 warps (128 threads) per CTA.
//    Zero shared memory, zero __syncthreads(), vectorized 64/128-bit loads.
//    Replaces 7 separate kernel launches + 3 .contiguous() copies per layer!
// ============================================================================
template <int HEAD_DIM>
__global__ void __launch_bounds__(128) gemma4_qkv_norm_rope_kernel(
    const __nv_bfloat16* __restrict__ qkv,
    const __nv_bfloat16* __restrict__ q_norm_w,
    const __nv_bfloat16* __restrict__ k_norm_w,
    const int64_t* __restrict__ positions,
    const void* __restrict__ cos_sin_cache,
    __nv_bfloat16* __restrict__ q_out,
    __nv_bfloat16* __restrict__ k_out,
    __nv_bfloat16* __restrict__ v_out,
    int num_tokens,
    int num_q_heads,
    int num_kv_heads,
    int64_t qkv_row_stride,
    int cache_is_fp32,
    int has_v_norm,
    float v_scale,
    float eps
) {
    constexpr int HALF = HEAD_DIM / 2;
    constexpr int VEC = HALF / 32;  // 2 for D=128, 4 for D=256, 8 for D=512
    static_assert(HEAD_DIM == 128 || HEAD_DIM == 256 || HEAD_DIM == 512, "Unsupported HEAD_DIM");

    const int token_idx = blockIdx.x;
    const int head_idx = blockIdx.y * blockDim.y + threadIdx.y;
    const int total_heads = num_q_heads + 2 * num_kv_heads;
    if (token_idx >= num_tokens || head_idx >= total_heads) return;

    const int lane = threadIdx.x;
    const int lo_offset = lane * VEC;
    const int hi_offset = HALF + lane * VEC;

    const __nv_bfloat16* head_in = qkv + (int64_t)token_idx * qkv_row_stride + (int64_t)head_idx * HEAD_DIM;

    float x_lo[VEC];
    float x_hi[VEC];
    float sum_sq = 0.0f;

    if constexpr (VEC == 2) {
        const __nv_bfloat162 lo2 = *reinterpret_cast<const __nv_bfloat162*>(head_in + lo_offset);
        const __nv_bfloat162 hi2 = *reinterpret_cast<const __nv_bfloat162*>(head_in + hi_offset);
        x_lo[0] = __bfloat162float(lo2.x);
        x_lo[1] = __bfloat162float(lo2.y);
        x_hi[0] = __bfloat162float(hi2.x);
        x_hi[1] = __bfloat162float(hi2.y);
    } else if constexpr (VEC == 4) {
        const bf16x4 lo4 = *reinterpret_cast<const bf16x4*>(head_in + lo_offset);
        const bf16x4 hi4 = *reinterpret_cast<const bf16x4*>(head_in + hi_offset);
        #pragma unroll
        for (int j = 0; j < 4; ++j) {
            x_lo[j] = __bfloat162float(lo4.v[j]);
            x_hi[j] = __bfloat162float(hi4.v[j]);
        }
    } else {
        const bf16x8 lo8 = *reinterpret_cast<const bf16x8*>(head_in + lo_offset);
        const bf16x8 hi8 = *reinterpret_cast<const bf16x8*>(head_in + hi_offset);
        #pragma unroll
        for (int j = 0; j < 8; ++j) {
            x_lo[j] = __bfloat162float(lo8.v[j]);
            x_hi[j] = __bfloat162float(hi8.v[j]);
        }
    }

    const bool is_q = (head_idx < num_q_heads);
    const bool is_k = (!is_q && head_idx < num_q_heads + num_kv_heads);

    if (is_q || is_k || has_v_norm) {
        #pragma unroll
        for (int j = 0; j < VEC; ++j) {
            sum_sq += x_lo[j] * x_lo[j] + x_hi[j] * x_hi[j];
        }
        sum_sq = warp_reduce_sum(sum_sq);
    }
    const float inv_rms = (is_q || is_k || has_v_norm)
        ? rsqrtf(sum_sq * (1.0f / (float)HEAD_DIM) + eps)
        : 1.0f;

    if (is_q || is_k) {
        const __nv_bfloat16* nw = is_q ? q_norm_w : k_norm_w;
        float w_lo[VEC];
        float w_hi[VEC];
        if constexpr (VEC == 2) {
            const __nv_bfloat162 wl = *reinterpret_cast<const __nv_bfloat162*>(nw + lo_offset);
            const __nv_bfloat162 wh = *reinterpret_cast<const __nv_bfloat162*>(nw + hi_offset);
            w_lo[0] = __bfloat162float(wl.x); w_lo[1] = __bfloat162float(wl.y);
            w_hi[0] = __bfloat162float(wh.x); w_hi[1] = __bfloat162float(wh.y);
        } else if constexpr (VEC == 4) {
            const bf16x4 wl = *reinterpret_cast<const bf16x4*>(nw + lo_offset);
            const bf16x4 wh = *reinterpret_cast<const bf16x4*>(nw + hi_offset);
            #pragma unroll
            for (int j = 0; j < 4; ++j) {
                w_lo[j] = __bfloat162float(wl.v[j]);
                w_hi[j] = __bfloat162float(wh.v[j]);
            }
        } else {
            const bf16x8 wl = *reinterpret_cast<const bf16x8*>(nw + lo_offset);
            const bf16x8 wh = *reinterpret_cast<const bf16x8*>(nw + hi_offset);
            #pragma unroll
            for (int j = 0; j < 8; ++j) {
                w_lo[j] = __bfloat162float(wl.v[j]);
                w_hi[j] = __bfloat162float(wh.v[j]);
            }
        }

        // Match vLLM RMSNorm BF16 intermediate rounding before RoPE
        #pragma unroll
        for (int j = 0; j < VEC; ++j) {
            x_lo[j] = __bfloat162float(__float2bfloat16(x_lo[j] * inv_rms * w_lo[j]));
            x_hi[j] = __bfloat162float(__float2bfloat16(x_hi[j] * inv_rms * w_hi[j]));
        }

        const int64_t pos = positions[token_idx];
        float c_val[VEC];
        float s_val[VEC];
        if (cache_is_fp32) {
            const float* cs_row = static_cast<const float*>(cos_sin_cache) + pos * HEAD_DIM;
            #pragma unroll
            for (int j = 0; j < VEC; ++j) {
                c_val[j] = cs_row[lo_offset + j];
                s_val[j] = cs_row[hi_offset + j];
            }
        } else {
            const __nv_bfloat16* cs_row = static_cast<const __nv_bfloat16*>(cos_sin_cache) + pos * HEAD_DIM;
            if constexpr (VEC == 2) {
                const __nv_bfloat162 cl = *reinterpret_cast<const __nv_bfloat162*>(cs_row + lo_offset);
                const __nv_bfloat162 sh = *reinterpret_cast<const __nv_bfloat162*>(cs_row + hi_offset);
                c_val[0] = __bfloat162float(cl.x); c_val[1] = __bfloat162float(cl.y);
                s_val[0] = __bfloat162float(sh.x); s_val[1] = __bfloat162float(sh.y);
            } else if constexpr (VEC == 4) {
                const bf16x4 cl = *reinterpret_cast<const bf16x4*>(cs_row + lo_offset);
                const bf16x4 sh = *reinterpret_cast<const bf16x4*>(cs_row + hi_offset);
                #pragma unroll
                for (int j = 0; j < 4; ++j) {
                    c_val[j] = __bfloat162float(cl.v[j]);
                    s_val[j] = __bfloat162float(sh.v[j]);
                }
            } else {
                const bf16x8 cl = *reinterpret_cast<const bf16x8*>(cs_row + lo_offset);
                const bf16x8 sh = *reinterpret_cast<const bf16x8*>(cs_row + hi_offset);
                #pragma unroll
                for (int j = 0; j < 8; ++j) {
                    c_val[j] = __bfloat162float(cl.v[j]);
                    s_val[j] = __bfloat162float(sh.v[j]);
                }
            }
        }

        __nv_bfloat16* dst = is_q
            ? (q_out + ((int64_t)token_idx * num_q_heads + head_idx) * HEAD_DIM)
            : (k_out + ((int64_t)token_idx * num_kv_heads + (head_idx - num_q_heads)) * HEAD_DIM);

        if constexpr (VEC == 2) {
            __nv_bfloat162 ol, oh;
            ol.x = __float2bfloat16(x_lo[0] * c_val[0] - x_hi[0] * s_val[0]);
            ol.y = __float2bfloat16(x_lo[1] * c_val[1] - x_hi[1] * s_val[1]);
            oh.x = __float2bfloat16(x_hi[0] * c_val[0] + x_lo[0] * s_val[0]);
            oh.y = __float2bfloat16(x_hi[1] * c_val[1] + x_lo[1] * s_val[1]);
            *reinterpret_cast<__nv_bfloat162*>(dst + lo_offset) = ol;
            *reinterpret_cast<__nv_bfloat162*>(dst + hi_offset) = oh;
        } else if constexpr (VEC == 4) {
            bf16x4 ol, oh;
            #pragma unroll
            for (int j = 0; j < 4; ++j) {
                ol.v[j] = __float2bfloat16(x_lo[j] * c_val[j] - x_hi[j] * s_val[j]);
                oh.v[j] = __float2bfloat16(x_hi[j] * c_val[j] + x_lo[j] * s_val[j]);
            }
            *reinterpret_cast<bf16x4*>(dst + lo_offset) = ol;
            *reinterpret_cast<bf16x4*>(dst + hi_offset) = oh;
        } else {
            bf16x8 ol, oh;
            #pragma unroll
            for (int j = 0; j < 8; ++j) {
                ol.v[j] = __float2bfloat16(x_lo[j] * c_val[j] - x_hi[j] * s_val[j]);
                oh.v[j] = __float2bfloat16(x_hi[j] * c_val[j] + x_lo[j] * s_val[j]);
            }
            *reinterpret_cast<bf16x8*>(dst + lo_offset) = ol;
            *reinterpret_cast<bf16x8*>(dst + hi_offset) = oh;
        }
    } else {
        // V head: optional weightless RMSNorm + optional v_scale
        const int v_head = head_idx - num_q_heads - num_kv_heads;
        __nv_bfloat16* dst = v_out + ((int64_t)token_idx * num_kv_heads + v_head) * HEAD_DIM;
        const float scale = inv_rms * v_scale;

        if constexpr (VEC == 2) {
            __nv_bfloat162 ol, oh;
            ol.x = __float2bfloat16(x_lo[0] * scale);
            ol.y = __float2bfloat16(x_lo[1] * scale);
            oh.x = __float2bfloat16(x_hi[0] * scale);
            oh.y = __float2bfloat16(x_hi[1] * scale);
            *reinterpret_cast<__nv_bfloat162*>(dst + lo_offset) = ol;
            *reinterpret_cast<__nv_bfloat162*>(dst + hi_offset) = oh;
        } else if constexpr (VEC == 4) {
            bf16x4 ol, oh;
            #pragma unroll
            for (int j = 0; j < 4; ++j) {
                ol.v[j] = __float2bfloat16(x_lo[j] * scale);
                oh.v[j] = __float2bfloat16(x_hi[j] * scale);
            }
            *reinterpret_cast<bf16x4*>(dst + lo_offset) = ol;
            *reinterpret_cast<bf16x4*>(dst + hi_offset) = oh;
        } else {
            bf16x8 ol, oh;
            #pragma unroll
            for (int j = 0; j < 8; ++j) {
                ol.v[j] = __float2bfloat16(x_lo[j] * scale);
                oh.v[j] = __float2bfloat16(x_hi[j] * scale);
            }
            *reinterpret_cast<bf16x8*>(dst + lo_offset) = ol;
            *reinterpret_cast<bf16x8*>(dst + hi_offset) = oh;
        }
    }
}

// ============================================================================
// 2. Fused Gemma-4 Post-Attention RMSNorm + Residual Add + Pre-FFN RMSNorm
//    Templated for D=5376 (256 threads x 3 bf16x8, target backbone) and
//    D=1024 (128 threads x 1 bf16x8, Gemma4-MTP assistant drafter).
// ============================================================================
template <int D, int THREADS, int CHUNKS>
__global__ void __launch_bounds__(THREADS) gemma4_post_attn_pre_ff_kernel(
    const __nv_bfloat16* __restrict__ attn_out,
    const __nv_bfloat16* __restrict__ residual_in,
    const __nv_bfloat16* __restrict__ w_post_attn,
    const __nv_bfloat16* __restrict__ w_pre_ff,
    __nv_bfloat16* __restrict__ ff_out,
    __nv_bfloat16* __restrict__ res_out,
    float eps
) {
    constexpr int VECS = D / 8;
    constexpr int NW = THREADS / 32;
    __shared__ float smem[NW];

    const int row = blockIdx.x;
    const int tid = threadIdx.x;
    const int warp_id = tid >> 5;
    const int lane = tid & 31;

    const bf16x8* a_row = reinterpret_cast<const bf16x8*>(attn_out + (int64_t)row * D);
    const bf16x8* r_row = reinterpret_cast<const bf16x8*>(residual_in + (int64_t)row * D);
    const bf16x8* w1_vec = reinterpret_cast<const bf16x8*>(w_post_attn);
    const bf16x8* w2_vec = reinterpret_cast<const bf16x8*>(w_pre_ff);
    bf16x8* ff_row = reinterpret_cast<bf16x8*>(ff_out + (int64_t)row * D);
    bf16x8* ro_row = reinterpret_cast<bf16x8*>(res_out + (int64_t)row * D);

    float a_reg[CHUNKS][8];
    float sum_sq1 = 0.0f;

    #pragma unroll
    for (int c = 0; c < CHUNKS; ++c) {
        int idx = tid + c * THREADS;
        if (CHUNKS == 1 || idx < VECS) {
            bf16x8 av = a_row[idx];
            #pragma unroll
            for (int j = 0; j < 8; ++j) {
                float v = __bfloat162float(av.v[j]);
                a_reg[c][j] = v;
                sum_sq1 += v * v;
            }
        }
    }

    sum_sq1 = warp_reduce_sum(sum_sq1);
    if (lane == 0) smem[warp_id] = sum_sq1;
    __syncthreads();
    if (warp_id == 0) {
        float v = (lane < NW) ? smem[lane] : 0.0f;
        v = warp_reduce_sum(v);
        if (lane == 0) smem[0] = rsqrtf(v * (1.0f / (float)D) + eps);
    }
    __syncthreads();
    const float inv_rms1 = smem[0];

    float r_reg[CHUNKS][8];
    float sum_sq2 = 0.0f;

    #pragma unroll
    for (int c = 0; c < CHUNKS; ++c) {
        int idx = tid + c * THREADS;
        if (CHUNKS == 1 || idx < VECS) {
            bf16x8 rv = r_row[idx];
            bf16x8 w1 = w1_vec[idx];
            bf16x8 out_r;
            #pragma unroll
            for (int j = 0; j < 8; ++j) {
                float normed = __bfloat162float(__float2bfloat16(a_reg[c][j] * inv_rms1 * __bfloat162float(w1.v[j])));
                __nv_bfloat16 r_bf = __float2bfloat16(__bfloat162float(rv.v[j]) + normed);
                out_r.v[j] = r_bf;
                float rf = __bfloat162float(r_bf);
                r_reg[c][j] = rf;
                sum_sq2 += rf * rf;
            }
            ro_row[idx] = out_r;
        }
    }

    sum_sq2 = warp_reduce_sum(sum_sq2);
    if (lane == 0) smem[warp_id] = sum_sq2;
    __syncthreads();
    if (warp_id == 0) {
        float v = (lane < NW) ? smem[lane] : 0.0f;
        v = warp_reduce_sum(v);
        if (lane == 0) smem[0] = rsqrtf(v * (1.0f / (float)D) + eps);
    }
    __syncthreads();
    const float inv_rms2 = smem[0];

    #pragma unroll
    for (int c = 0; c < CHUNKS; ++c) {
        int idx = tid + c * THREADS;
        if (CHUNKS == 1 || idx < VECS) {
            bf16x8 w2 = w2_vec[idx];
            bf16x8 out_ff;
            #pragma unroll
            for (int j = 0; j < 8; ++j) {
                out_ff.v[j] = __float2bfloat16(r_reg[c][j] * inv_rms2 * __bfloat162float(w2.v[j]));
            }
            ff_row[idx] = out_ff;
        }
    }
}

// ============================================================================
// 3. Fused Gemma-4 Post-FFN RMSNorm + Residual Add + LayerScalar
//    (+ optional Next-Layer Input RMSNorm / Final Model RMSNorm in registers!)
//    Templated for D=5376 (backbone) and D=1024 (Gemma4-MTP assistant).
// ============================================================================
template <int D, int THREADS, int CHUNKS>
__global__ void __launch_bounds__(THREADS) gemma4_post_ff_res_scale_kernel(
    const __nv_bfloat16* __restrict__ mlp_out,
    const __nv_bfloat16* __restrict__ residual_in,
    const __nv_bfloat16* __restrict__ w_post_ff,
    const void* __restrict__ layer_scalar_ptr,
    const __nv_bfloat16* __restrict__ w_next_norm,  // optional: nullptr if not fused with next norm
    __nv_bfloat16* __restrict__ h_out,
    __nv_bfloat16* __restrict__ next_norm_out,      // optional: nullptr if w_next_norm == nullptr
    int scalar_is_bf16,
    float eps,
    float next_eps
) {
    constexpr int VECS = D / 8;
    constexpr int NW = THREADS / 32;
    __shared__ float smem[NW];

    const int row = blockIdx.x;
    const int tid = threadIdx.x;
    const int warp_id = tid >> 5;
    const int lane = tid & 31;

    const float scalar = scalar_is_bf16
        ? __bfloat162float(*static_cast<const __nv_bfloat16*>(layer_scalar_ptr))
        : (*static_cast<const float*>(layer_scalar_ptr));

    const bf16x8* m_row = reinterpret_cast<const bf16x8*>(mlp_out + (int64_t)row * D);
    const bf16x8* r_row = reinterpret_cast<const bf16x8*>(residual_in + (int64_t)row * D);
    const bf16x8* w1_vec = reinterpret_cast<const bf16x8*>(w_post_ff);
    bf16x8* ho_row = reinterpret_cast<bf16x8*>(h_out + (int64_t)row * D);

    float m_reg[CHUNKS][8];
    float sum_sq1 = 0.0f;

    #pragma unroll
    for (int c = 0; c < CHUNKS; ++c) {
        int idx = tid + c * THREADS;
        if (CHUNKS == 1 || idx < VECS) {
            bf16x8 mv = m_row[idx];
            #pragma unroll
            for (int j = 0; j < 8; ++j) {
                float v = __bfloat162float(mv.v[j]);
                m_reg[c][j] = v;
                sum_sq1 += v * v;
            }
        }
    }

    sum_sq1 = warp_reduce_sum(sum_sq1);
    if (lane == 0) smem[warp_id] = sum_sq1;
    __syncthreads();
    if (warp_id == 0) {
        float v = (lane < NW) ? smem[lane] : 0.0f;
        v = warp_reduce_sum(v);
        if (lane == 0) smem[0] = rsqrtf(v * (1.0f / (float)D) + eps);
    }
    __syncthreads();
    const float inv_rms1 = smem[0];

    float h_reg[CHUNKS][8];
    float sum_sq2 = 0.0f;
    const bool do_next = (w_next_norm != nullptr && next_norm_out != nullptr);

    #pragma unroll
    for (int c = 0; c < CHUNKS; ++c) {
        int idx = tid + c * THREADS;
        if (CHUNKS == 1 || idx < VECS) {
            bf16x8 rv = r_row[idx];
            bf16x8 w1 = w1_vec[idx];
            bf16x8 out_h;
            #pragma unroll
            for (int j = 0; j < 8; ++j) {
                float normed = __bfloat162float(__float2bfloat16(m_reg[c][j] * inv_rms1 * __bfloat162float(w1.v[j])));
                float added = __bfloat162float(__float2bfloat16(normed + __bfloat162float(rv.v[j])));
                __nv_bfloat16 h_bf = __float2bfloat16(added * scalar);
                out_h.v[j] = h_bf;
                if (do_next) {
                    float hf = __bfloat162float(h_bf);
                    h_reg[c][j] = hf;
                    sum_sq2 += hf * hf;
                }
            }
            ho_row[idx] = out_h;
        }
    }

    if (do_next) {
        sum_sq2 = warp_reduce_sum(sum_sq2);
        if (lane == 0) smem[warp_id] = sum_sq2;
        __syncthreads();
        if (warp_id == 0) {
            float v = (lane < NW) ? smem[lane] : 0.0f;
            v = warp_reduce_sum(v);
            if (lane == 0) smem[0] = rsqrtf(v * (1.0f / (float)D) + next_eps);
        }
        __syncthreads();
        const float inv_rms2 = smem[0];

        const bf16x8* w2_vec = reinterpret_cast<const bf16x8*>(w_next_norm);
        bf16x8* no_row = reinterpret_cast<bf16x8*>(next_norm_out + (int64_t)row * D);

        #pragma unroll
        for (int c = 0; c < CHUNKS; ++c) {
            int idx = tid + c * THREADS;
            if (CHUNKS == 1 || idx < VECS) {
                bf16x8 w2 = w2_vec[idx];
                bf16x8 out_n;
                #pragma unroll
                for (int j = 0; j < 8; ++j) {
                    out_n.v[j] = __float2bfloat16(h_reg[c][j] * inv_rms2 * __bfloat162float(w2.v[j]));
                }
                no_row[idx] = out_n;
            }
        }
    }
}

// ============================================================================
// 4. Single-Pass Vectorized Logit Softcapping (cap * tanhf(x / cap))
//    Replaces PyTorch's 3-pass logits.div_(30).tanh_().mul_(30) over 262k vocab
// ============================================================================
__global__ void __launch_bounds__(256) gemma4_fast_softcap_bf16_inplace_kernel(
    __nv_bfloat16* __restrict__ data,
    int64_t num_vec8,
    float cap,
    float inv_cap
) {
    int64_t idx = (int64_t)blockIdx.x * blockDim.x + threadIdx.x;
    const int64_t stride = (int64_t)gridDim.x * blockDim.x;
    bf16x8* vec_data = reinterpret_cast<bf16x8*>(data);

    for (; idx < num_vec8; idx += stride) {
        bf16x8 v = vec_data[idx];
        #pragma unroll
        for (int j = 0; j < 8; ++j) {
            float x = __bfloat162float(v.v[j]);
            v.v[j] = __float2bfloat16(cap * tanhf(x * inv_cap));
        }
        vec_data[idx] = v;
    }
}

// ============================================================================
// 5. Compact L2-Resident Top-K Selection from 4-bit Nibble Screen Survivors
//    Eliminates writing -inf to [M, 131072] (7.8 MB) and sorting [M, 131072]!
// ============================================================================
__global__ void __launch_bounds__(256) gemma4_select_topk_from_compact_f32_kernel(
    float* __restrict__ cand_scores,         // [M, scores_stride], mutable per row m
    const int32_t* __restrict__ cand_ids,    // [V_local]
    const int32_t* __restrict__ cnt_ptr,     // [1] on GPU
    float* __restrict__ out_vals,            // [M, K]
    int64_t* __restrict__ out_ids,           // [M, K]
    int K,
    int64_t scores_stride,
    int64_t vocab_offset,
    int32_t valid_local_vocab
) {
    constexpr int SMEM_CAP = 2048;
    __shared__ float s_val[SMEM_CAP];
    __shared__ int32_t s_id[SMEM_CAP];
    __shared__ float warp_val[8];
    __shared__ int warp_idx[8];

    const int m = blockIdx.x;
    const int tid = threadIdx.x;
    const int warp_id = tid >> 5;
    const int lane = tid & 31;

    const int n = *cnt_ptr;
    float* row_scores = cand_scores + (int64_t)m * scores_stride;

    if (n <= SMEM_CAP) {
        for (int i = tid; i < n; i += 256) {
            int32_t cid = cand_ids[i];
            s_id[i] = cid;
            s_val[i] = (cid >= 0 && cid < valid_local_vocab) ? row_scores[i] : -INFINITY;
        }
        __syncthreads();

        for (int k = 0; k < K; ++k) {
            float best_v = -INFINITY;
            int best_i = -1;
            for (int i = tid; i < n; i += 256) {
                float v = s_val[i];
                if (v > best_v) {
                    best_v = v;
                    best_i = i;
                }
            }
            warp_reduce_argmax(best_v, best_i);
            if (lane == 0) {
                warp_val[warp_id] = best_v;
                warp_idx[warp_id] = best_i;
            }
            __syncthreads();
            if (warp_id == 0) {
                float v = (lane < 8) ? warp_val[lane] : -INFINITY;
                int idx = (lane < 8) ? warp_idx[lane] : -1;
                warp_reduce_argmax(v, idx);
                if (lane == 0) {
                    out_vals[(int64_t)m * K + k] = v;
                    out_ids[(int64_t)m * K + k] = (idx >= 0) ? ((int64_t)s_id[idx] + vocab_offset) : vocab_offset;
                    if (idx >= 0) s_val[idx] = -INFINITY;
                }
            }
            __syncthreads();
        }
    } else {
        // Fallback when surviving candidates > 2048: operate in-place on row_scores in L2
        for (int i = tid; i < n; i += 256) {
            int32_t cid = cand_ids[i];
            if (cid < 0 || cid >= valid_local_vocab) {
                row_scores[i] = -INFINITY;
            }
        }
        __syncthreads();

        for (int k = 0; k < K; ++k) {
            float best_v = -INFINITY;
            int best_i = -1;
            for (int i = tid; i < n; i += 256) {
                float v = row_scores[i];
                if (v > best_v) {
                    best_v = v;
                    best_i = i;
                }
            }
            warp_reduce_argmax(best_v, best_i);
            if (lane == 0) {
                warp_val[warp_id] = best_v;
                warp_idx[warp_id] = best_i;
            }
            __syncthreads();
            if (warp_id == 0) {
                float v = (lane < 8) ? warp_val[lane] : -INFINITY;
                int idx = (lane < 8) ? warp_idx[lane] : -1;
                warp_reduce_argmax(v, idx);
                if (lane == 0) {
                    out_vals[(int64_t)m * K + k] = v;
                    out_ids[(int64_t)m * K + k] = (idx >= 0) ? ((int64_t)cand_ids[idx] + vocab_offset) : vocab_offset;
                    if (idx >= 0) row_scores[idx] = -INFINITY;
                }
            }
            __syncthreads();
        }
    }
}

// ============================================================================
// 6. Sparse Reset & Softcapped Scatter into Persistent [MAXM, 262144] Logits
//    Avoids 8.4 MB memset + 8.4 MB NVLink AllGather on TP=2 target sampling!
// ============================================================================
__global__ void __launch_bounds__(256) gemma4_sparse_reset_scatter_softcap_bf16_kernel(
    __nv_bfloat16* __restrict__ logits_buf,  // [MAXM, vocab_size], pre-filled with -inf
    int64_t* __restrict__ prev_ids,          // [MAXM, max_cols]
    int32_t* __restrict__ prev_counts,       // [MAXM]
    const float* __restrict__ gathered_vals, // [M, num_cols]
    const int64_t* __restrict__ gathered_ids,// [M, num_cols]
    int M,
    int num_cols,
    int max_cols,
    int64_t vocab_size,
    float cap,
    float inv_cap
) {
    const int m = blockIdx.x;
    if (m >= M) return;
    const int tid = threadIdx.x;

    __nv_bfloat16* row_logits = logits_buf + (int64_t)m * vocab_size;
    int64_t* row_prev = prev_ids + (int64_t)m * max_cols;
    const int old_n = prev_counts[m];
    const __nv_bfloat16 ninf = __float2bfloat16(-INFINITY);

    // 1. Reset only the old sparse positions back to -inf
    for (int i = tid; i < old_n; i += blockDim.x) {
        int64_t old_id = row_prev[i];
        if (old_id >= 0 && old_id < vocab_size) {
            row_logits[old_id] = ninf;
        }
    }
    __syncthreads();

    // 2. Softcap & scatter the new TP-gathered top-K candidates
    for (int i = tid; i < num_cols; i += blockDim.x) {
        int64_t gid = gathered_ids[(int64_t)m * num_cols + i];
        float val = gathered_vals[(int64_t)m * num_cols + i];
        row_prev[i] = gid;
        if (gid >= 0 && gid < vocab_size && isfinite(val)) {
            float capped = (cap > 0.0f) ? (cap * tanhf(val * inv_cap)) : val;
            row_logits[gid] = __float2bfloat16(capped);
        }
    }
    if (tid == 0) {
        prev_counts[m] = num_cols;
    }
}

// ============================================================================
// 7. Ultra-Fast 2-Stage Register/Shared-Memory Top-K over [M, V_local] BF16
//    Stage 1: 1 CTA (256 threads) per 1024-token slice (4 registers/thread!)
//    Stage 2: 1 CTA (256 threads) per row reducing 128*K candidates to K!
// ============================================================================
__global__ void __launch_bounds__(256) gemma4_dense_topk_stage1_bf16_kernel(
    const __nv_bfloat16* __restrict__ logits,  // [M, row_stride]
    float* __restrict__ part_vals,             // [M, num_blocks * K]
    int32_t* __restrict__ part_ids,            // [M, num_blocks * K]
    int K,
    int num_blocks,
    int64_t row_stride,
    int32_t valid_local_vocab
) {
    __shared__ float warp_val[8];
    __shared__ int warp_idx[8];
    __shared__ int s_win_idx;

    const int m = blockIdx.x;
    const int b = blockIdx.y;
    const int tid = threadIdx.x;
    const int warp_id = tid >> 5;
    const int lane = tid & 31;

    const int base_col = b * 1024;
    const __nv_bfloat16* row_ptr = logits + (int64_t)m * row_stride;

    int c0 = base_col + tid;
    int c1 = c0 + 256;
    int c2 = c0 + 512;
    int c3 = c0 + 768;

    float v0 = (c0 < valid_local_vocab) ? __bfloat162float(row_ptr[c0]) : -INFINITY;
    float v1 = (c1 < valid_local_vocab) ? __bfloat162float(row_ptr[c1]) : -INFINITY;
    float v2 = (c2 < valid_local_vocab) ? __bfloat162float(row_ptr[c2]) : -INFINITY;
    float v3 = (c3 < valid_local_vocab) ? __bfloat162float(row_ptr[c3]) : -INFINITY;

    const int64_t out_base = ((int64_t)m * num_blocks + b) * K;

    for (int k = 0; k < K; ++k) {
        float best_v = v0;
        int best_i = (v0 > -INFINITY) ? c0 : -1;
        if (v1 > best_v) { best_v = v1; best_i = c1; }
        if (v2 > best_v) { best_v = v2; best_i = c2; }
        if (v3 > best_v) { best_v = v3; best_i = c3; }

        warp_reduce_argmax(best_v, best_i);
        if (lane == 0) {
            warp_val[warp_id] = best_v;
            warp_idx[warp_id] = best_i;
        }
        __syncthreads();
        if (warp_id == 0) {
            float v = (lane < 8) ? warp_val[lane] : -INFINITY;
            int idx = (lane < 8) ? warp_idx[lane] : -1;
            warp_reduce_argmax(v, idx);
            if (lane == 0) {
                part_vals[out_base + k] = v;
                part_ids[out_base + k] = idx;
                s_win_idx = idx;
            }
        }
        __syncthreads();
        int win = s_win_idx;
        if (win < 0) {
            // Remaining entries are all -inf
            if (tid == 0) {
                for (int rem = k + 1; rem < K; ++rem) {
                    part_vals[out_base + rem] = -INFINITY;
                    part_ids[out_base + rem] = 0;
                }
            }
            break;
        }
        if (c0 == win) v0 = -INFINITY;
        if (c1 == win) v1 = -INFINITY;
        if (c2 == win) v2 = -INFINITY;
        if (c3 == win) v3 = -INFINITY;
    }
}

__global__ void __launch_bounds__(256) gemma4_dense_topk_stage2_f32_kernel(
    float* __restrict__ part_vals,       // [M, N_cand]
    const int32_t* __restrict__ part_ids,// [M, N_cand]
    float* __restrict__ out_vals,        // [M, K]
    int64_t* __restrict__ out_ids,       // [M, K]
    int N_cand,
    int K,
    int64_t vocab_offset
) {
    constexpr int SMEM_CAP = 2048;
    __shared__ float s_val[SMEM_CAP];
    __shared__ int32_t s_id[SMEM_CAP];
    __shared__ float warp_val[8];
    __shared__ int warp_idx[8];

    const int m = blockIdx.x;
    const int tid = threadIdx.x;
    const int warp_id = tid >> 5;
    const int lane = tid & 31;

    float* row_vals = part_vals + (int64_t)m * N_cand;
    const int32_t* row_ids = part_ids + (int64_t)m * N_cand;

    if (N_cand <= SMEM_CAP) {
        for (int i = tid; i < N_cand; i += 256) {
            s_val[i] = row_vals[i];
            s_id[i] = row_ids[i];
        }
        __syncthreads();
        for (int k = 0; k < K; ++k) {
            float best_v = -INFINITY;
            int best_i = -1;
            for (int i = tid; i < N_cand; i += 256) {
                float v = s_val[i];
                if (v > best_v) { best_v = v; best_i = i; }
            }
            warp_reduce_argmax(best_v, best_i);
            if (lane == 0) { warp_val[warp_id] = best_v; warp_idx[warp_id] = best_i; }
            __syncthreads();
            if (warp_id == 0) {
                float v = (lane < 8) ? warp_val[lane] : -INFINITY;
                int idx = (lane < 8) ? warp_idx[lane] : -1;
                warp_reduce_argmax(v, idx);
                if (lane == 0) {
                    out_vals[(int64_t)m * K + k] = v;
                    out_ids[(int64_t)m * K + k] = (idx >= 0 && s_id[idx] >= 0) ? ((int64_t)s_id[idx] + vocab_offset) : vocab_offset;
                    if (idx >= 0) s_val[idx] = -INFINITY;
                }
            }
            __syncthreads();
        }
    } else {
        for (int k = 0; k < K; ++k) {
            float best_v = -INFINITY;
            int best_i = -1;
            for (int i = tid; i < N_cand; i += 256) {
                float v = row_vals[i];
                if (v > best_v) { best_v = v; best_i = i; }
            }
            warp_reduce_argmax(best_v, best_i);
            if (lane == 0) { warp_val[warp_id] = best_v; warp_idx[warp_id] = best_i; }
            __syncthreads();
            if (warp_id == 0) {
                float v = (lane < 8) ? warp_val[lane] : -INFINITY;
                int idx = (lane < 8) ? warp_idx[lane] : -1;
                warp_reduce_argmax(v, idx);
                if (lane == 0) {
                    out_vals[(int64_t)m * K + k] = v;
                    out_ids[(int64_t)m * K + k] = (idx >= 0 && row_ids[idx] >= 0) ? ((int64_t)row_ids[idx] + vocab_offset) : vocab_offset;
                    if (idx >= 0) row_vals[idx] = -INFINITY;
                }
            }
            __syncthreads();
        }
    }
}

// ============================================================================
// 8. Online-Softmax + Causal Mask + Rescale Kernels for O(1)-VRAM (64 MiB!)
//    cuBLAS BF16 Long-Context Prefill on Gemma-4 Full-Attention (HEAD_DIM=512)
// ============================================================================
__device__ __forceinline__ float warp_reduce_max_f32(float val) {
    #pragma unroll
    for (int offset = 16; offset > 0; offset >>= 1) {
        val = fmaxf(val, __shfl_xor_sync(0xffffffff, val, offset));
    }
    return val;
}

// Fixed BN_K = 4096 -> 256 threads x 2 bf16x8 (16 elems/thread) in registers!
__global__ void __launch_bounds__(256) gemma4_online_softmax_4096_bf16_inplace_kernel(
    __nv_bfloat16* __restrict__ scores,  // [H_KV, max_rows_per_kv, 4096]
    float* __restrict__ m_prev,          // [H_KV * rows_per_kv]
    float* __restrict__ l_prev,          // [H_KV * rows_per_kv]
    float* __restrict__ alpha_out,       // [H_KV * rows_per_kv]
    int rows_per_kv,                     // qlen * gqa_group
    int max_rows_per_kv,                 // stride between KV heads in scores_buf (BM_Q * G)
    int gqa_group,                       // G = 8
    int valid_ke,                        // active keys in this chunk (<= 4096)
    int ks,                              // global key start of this chunk
    int q_abs_start,                     // global query start of this Q tile
    float scale,
    float softcap,
    float inv_softcap
) {
    __shared__ float smem[8];
    const int linear_row = blockIdx.x;  // 0 .. H_KV * rows_per_kv - 1
    const int kv_h = linear_row / rows_per_kv;
    const int r_in_kv = linear_row - kv_h * rows_per_kv;
    const int q_local = r_in_kv / gqa_group;
    const int q_pos = q_abs_start + q_local;
    const int tid = threadIdx.x;
    const int warp_id = tid >> 5;
    const int lane = tid & 31;

    int row_valid_k = q_pos - ks + 1;
    if (row_valid_k > valid_ke) row_valid_k = valid_ke;
    if (row_valid_k < 0) row_valid_k = 0;

    bf16x8* row_vec = reinterpret_cast<bf16x8*>(
        scores + ((int64_t)kv_h * max_rows_per_kv + r_in_kv) * 4096
    );

    if (row_valid_k == 0) {
        bf16x8 zero8;
        #pragma unroll
        for (int j = 0; j < 8; ++j) zero8.v[j] = __float2bfloat16(0.0f);
        row_vec[tid] = zero8;
        row_vec[tid + 256] = zero8;
        if (tid == 0) alpha_out[linear_row] = 1.0f;
        return;
    }

    float reg_s[2][8];
    float local_max = -INFINITY;

    #pragma unroll
    for (int c = 0; c < 2; ++c) {
        const int v_idx = tid + c * 256;
        const int base_col = v_idx * 8;
        if (base_col < row_valid_k) {
            bf16x8 sv = row_vec[v_idx];
            #pragma unroll
            for (int j = 0; j < 8; ++j) {
                const int col = base_col + j;
                if (col < row_valid_k) {
                    float v = __bfloat162float(sv.v[j]) * scale;
                    if (softcap > 0.0f) {
                        v = softcap * tanhf(v * inv_softcap);
                    }
                    reg_s[c][j] = v;
                    local_max = fmaxf(local_max, v);
                } else {
                    reg_s[c][j] = -INFINITY;
                }
            }
        } else {
            #pragma unroll
            for (int j = 0; j < 8; ++j) reg_s[c][j] = -INFINITY;
        }
    }

    local_max = warp_reduce_max_f32(local_max);
    if (lane == 0) smem[warp_id] = local_max;
    __syncthreads();
    if (warp_id == 0) {
        float v = (lane < 8) ? smem[lane] : -INFINITY;
        v = warp_reduce_max_f32(v);
        if (lane == 0) smem[0] = v;
    }
    __syncthreads();
    const float m_tile = smem[0];
    const float old_m = m_prev[linear_row];
    const float new_m = fmaxf(old_m, m_tile);
    const float alpha = (old_m == -INFINITY) ? 0.0f : expf(old_m - new_m);

    float local_sum = 0.0f;
    #pragma unroll
    for (int c = 0; c < 2; ++c) {
        const int v_idx = tid + c * 256;
        const int base_col = v_idx * 8;
        bf16x8 out_v;
        if (base_col < row_valid_k) {
            #pragma unroll
            for (int j = 0; j < 8; ++j) {
                const int col = base_col + j;
                float p = (col < row_valid_k) ? expf(reg_s[c][j] - new_m) : 0.0f;
                local_sum += p;
                out_v.v[j] = __float2bfloat16(p);
            }
        } else {
            #pragma unroll
            for (int j = 0; j < 8; ++j) out_v.v[j] = __float2bfloat16(0.0f);
        }
        row_vec[v_idx] = out_v;
    }

    local_sum = warp_reduce_sum(local_sum);
    if (lane == 0) smem[warp_id] = local_sum;
    __syncthreads();
    if (warp_id == 0) {
        float v = (lane < 8) ? smem[lane] : 0.0f;
        v = warp_reduce_sum(v);
        if (lane == 0) {
            m_prev[linear_row] = new_m;
            l_prev[linear_row] = l_prev[linear_row] * alpha + v;
            alpha_out[linear_row] = alpha;
        }
    }
}

// Updates acc[kv_h, r, 0..511] = acc * alpha + pv_bf16 (64 threads x 8 elems = 512)
__global__ void __launch_bounds__(64) gemma4_online_acc_update_512_kernel(
    float* __restrict__ acc,               // [H_KV, max_rows_per_kv, 512]
    const __nv_bfloat16* __restrict__ pv,  // [H_KV, max_rows_per_kv, 512]
    const float* __restrict__ alpha,       // [H_KV * rows_per_kv]
    int rows_per_kv,
    int max_rows_per_kv
) {
    const int linear_row = blockIdx.x;
    const int kv_h = linear_row / rows_per_kv;
    const int r_in_kv = linear_row - kv_h * rows_per_kv;
    const int tid = threadIdx.x;  // 0..63 -> 64 * 8 = 512
    const float a = alpha[linear_row];
    const int64_t row_off = ((int64_t)kv_h * max_rows_per_kv + r_in_kv) * 512 + tid * 8;
    float4* acc4 = reinterpret_cast<float4*>(acc + row_off);
    const bf16x8 pv8 = *reinterpret_cast<const bf16x8*>(pv + row_off);

    float4 a0 = acc4[0];
    float4 a1 = acc4[1];
    a0.x = a0.x * a + __bfloat162float(pv8.v[0]);
    a0.y = a0.y * a + __bfloat162float(pv8.v[1]);
    a0.z = a0.z * a + __bfloat162float(pv8.v[2]);
    a0.w = a0.w * a + __bfloat162float(pv8.v[3]);
    a1.x = a1.x * a + __bfloat162float(pv8.v[4]);
    a1.y = a1.y * a + __bfloat162float(pv8.v[5]);
    a1.z = a1.z * a + __bfloat162float(pv8.v[6]);
    a1.w = a1.w * a + __bfloat162float(pv8.v[7]);
    acc4[0] = a0;
    acc4[1] = a1;
}

// Finalizes out_bf16[kv_h, r, 0..511] = (bf16)(acc / l_prev)
__global__ void __launch_bounds__(64) gemma4_online_acc_finalize_512_kernel(
    const float* __restrict__ acc,         // [H_KV, max_rows_per_kv, 512]
    const float* __restrict__ l_prev,      // [H_KV * rows_per_kv]
    __nv_bfloat16* __restrict__ out_bf16,  // [H_KV, max_rows_per_kv, 512]
    int rows_per_kv,
    int max_rows_per_kv
) {
    const int linear_row = blockIdx.x;
    const int kv_h = linear_row / rows_per_kv;
    const int r_in_kv = linear_row - kv_h * rows_per_kv;
    const int tid = threadIdx.x;
    const float inv_l = (l_prev[linear_row] > 0.0f) ? (1.0f / l_prev[linear_row]) : 0.0f;
    const int64_t row_off = ((int64_t)kv_h * max_rows_per_kv + r_in_kv) * 512 + tid * 8;
    const float4* acc4 = reinterpret_cast<const float4*>(acc + row_off);
    float4 a0 = acc4[0];
    float4 a1 = acc4[1];
    bf16x8 out8;
    out8.v[0] = __float2bfloat16(a0.x * inv_l);
    out8.v[1] = __float2bfloat16(a0.y * inv_l);
    out8.v[2] = __float2bfloat16(a0.z * inv_l);
    out8.v[3] = __float2bfloat16(a0.w * inv_l);
    out8.v[4] = __float2bfloat16(a1.x * inv_l);
    out8.v[5] = __float2bfloat16(a1.y * inv_l);
    out8.v[6] = __float2bfloat16(a1.z * inv_l);
    out8.v[7] = __float2bfloat16(a1.w * inv_l);
    *reinterpret_cast<bf16x8*>(out_bf16 + row_off) = out8;
}

}  // namespace

extern "C" {

int launch_gemma4_qkv_norm_rope_bf16(
    const void* qkv,
    const void* q_norm_w,
    const void* k_norm_w,
    const void* positions,
    const void* cos_sin_cache,
    void* q_out,
    void* k_out,
    void* v_out,
    int num_tokens,
    int num_q_heads,
    int num_kv_heads,
    int head_dim,
    int64_t qkv_row_stride,
    int cache_is_fp32,
    int has_v_norm,
    float v_scale,
    float eps,
    void* stream_ptr
) {
    if (num_tokens <= 0) return 0;
    cudaStream_t stream = reinterpret_cast<cudaStream_t>(stream_ptr);
    const int total_heads = num_q_heads + 2 * num_kv_heads;
    dim3 block(32, 4);
    dim3 grid(num_tokens, (total_heads + 3) / 4);

    if (head_dim == 256) {
        gemma4_qkv_norm_rope_kernel<256><<<grid, block, 0, stream>>>(
            static_cast<const __nv_bfloat16*>(qkv),
            static_cast<const __nv_bfloat16*>(q_norm_w),
            static_cast<const __nv_bfloat16*>(k_norm_w),
            static_cast<const int64_t*>(positions),
            cos_sin_cache,
            static_cast<__nv_bfloat16*>(q_out),
            static_cast<__nv_bfloat16*>(k_out),
            static_cast<__nv_bfloat16*>(v_out),
            num_tokens, num_q_heads, num_kv_heads, qkv_row_stride,
            cache_is_fp32, has_v_norm, v_scale, eps
        );
    } else if (head_dim == 512) {
        gemma4_qkv_norm_rope_kernel<512><<<grid, block, 0, stream>>>(
            static_cast<const __nv_bfloat16*>(qkv),
            static_cast<const __nv_bfloat16*>(q_norm_w),
            static_cast<const __nv_bfloat16*>(k_norm_w),
            static_cast<const int64_t*>(positions),
            cos_sin_cache,
            static_cast<__nv_bfloat16*>(q_out),
            static_cast<__nv_bfloat16*>(k_out),
            static_cast<__nv_bfloat16*>(v_out),
            num_tokens, num_q_heads, num_kv_heads, qkv_row_stride,
            cache_is_fp32, has_v_norm, v_scale, eps
        );
    } else if (head_dim == 128) {
        gemma4_qkv_norm_rope_kernel<128><<<grid, block, 0, stream>>>(
            static_cast<const __nv_bfloat16*>(qkv),
            static_cast<const __nv_bfloat16*>(q_norm_w),
            static_cast<const __nv_bfloat16*>(k_norm_w),
            static_cast<const int64_t*>(positions),
            cos_sin_cache,
            static_cast<__nv_bfloat16*>(q_out),
            static_cast<__nv_bfloat16*>(k_out),
            static_cast<__nv_bfloat16*>(v_out),
            num_tokens, num_q_heads, num_kv_heads, qkv_row_stride,
            cache_is_fp32, has_v_norm, v_scale, eps
        );
    } else {
        return -1;
    }
    return 0;
}

int launch_gemma4_post_attn_pre_ff_bf16(
    const void* attn_out,
    const void* residual_in,
    const void* w_post_attn,
    const void* w_pre_ff,
    void* ff_out,
    void* res_out,
    int num_tokens,
    int hidden_dim,
    float eps,
    void* stream_ptr
) {
    if (num_tokens <= 0) return 0;
    cudaStream_t stream = reinterpret_cast<cudaStream_t>(stream_ptr);
    if (hidden_dim == 5376) {
        gemma4_post_attn_pre_ff_kernel<5376, 256, 3><<<num_tokens, 256, 0, stream>>>(
            static_cast<const __nv_bfloat16*>(attn_out),
            static_cast<const __nv_bfloat16*>(residual_in),
            static_cast<const __nv_bfloat16*>(w_post_attn),
            static_cast<const __nv_bfloat16*>(w_pre_ff),
            static_cast<__nv_bfloat16*>(ff_out),
            static_cast<__nv_bfloat16*>(res_out),
            eps
        );
        return 0;
    } else if (hidden_dim == 1024) {
        gemma4_post_attn_pre_ff_kernel<1024, 128, 1><<<num_tokens, 128, 0, stream>>>(
            static_cast<const __nv_bfloat16*>(attn_out),
            static_cast<const __nv_bfloat16*>(residual_in),
            static_cast<const __nv_bfloat16*>(w_post_attn),
            static_cast<const __nv_bfloat16*>(w_pre_ff),
            static_cast<__nv_bfloat16*>(ff_out),
            static_cast<__nv_bfloat16*>(res_out),
            eps
        );
        return 0;
    }
    return -1;
}

int launch_gemma4_post_attn_pre_ff_5376_bf16(
    const void* attn_out,
    const void* residual_in,
    const void* w_post_attn,
    const void* w_pre_ff,
    void* ff_out,
    void* res_out,
    int num_tokens,
    float eps,
    void* stream_ptr
) {
    return launch_gemma4_post_attn_pre_ff_bf16(
        attn_out, residual_in, w_post_attn, w_pre_ff, ff_out, res_out,
        num_tokens, 5376, eps, stream_ptr
    );
}

int launch_gemma4_post_ff_res_scale_bf16(
    const void* mlp_out,
    const void* residual_in,
    const void* w_post_ff,
    const void* layer_scalar_ptr,
    const void* w_next_norm,
    void* h_out,
    void* next_norm_out,
    int num_tokens,
    int hidden_dim,
    int scalar_is_bf16,
    float eps,
    float next_eps,
    void* stream_ptr
) {
    if (num_tokens <= 0) return 0;
    cudaStream_t stream = reinterpret_cast<cudaStream_t>(stream_ptr);
    if (hidden_dim == 5376) {
        gemma4_post_ff_res_scale_kernel<5376, 256, 3><<<num_tokens, 256, 0, stream>>>(
            static_cast<const __nv_bfloat16*>(mlp_out),
            static_cast<const __nv_bfloat16*>(residual_in),
            static_cast<const __nv_bfloat16*>(w_post_ff),
            layer_scalar_ptr,
            static_cast<const __nv_bfloat16*>(w_next_norm),
            static_cast<__nv_bfloat16*>(h_out),
            static_cast<__nv_bfloat16*>(next_norm_out),
            scalar_is_bf16,
            eps,
            next_eps
        );
        return 0;
    } else if (hidden_dim == 1024) {
        gemma4_post_ff_res_scale_kernel<1024, 128, 1><<<num_tokens, 128, 0, stream>>>(
            static_cast<const __nv_bfloat16*>(mlp_out),
            static_cast<const __nv_bfloat16*>(residual_in),
            static_cast<const __nv_bfloat16*>(w_post_ff),
            layer_scalar_ptr,
            static_cast<const __nv_bfloat16*>(w_next_norm),
            static_cast<__nv_bfloat16*>(h_out),
            static_cast<__nv_bfloat16*>(next_norm_out),
            scalar_is_bf16,
            eps,
            next_eps
        );
        return 0;
    }
    return -1;
}

int launch_gemma4_post_ff_res_scale_5376_bf16(
    const void* mlp_out,
    const void* residual_in,
    const void* w_post_ff,
    const void* layer_scalar_ptr,
    const void* w_next_norm,
    void* h_out,
    void* next_norm_out,
    int num_tokens,
    int scalar_is_bf16,
    float eps,
    float next_eps,
    void* stream_ptr
) {
    return launch_gemma4_post_ff_res_scale_bf16(
        mlp_out, residual_in, w_post_ff, layer_scalar_ptr, w_next_norm,
        h_out, next_norm_out, num_tokens, 5376, scalar_is_bf16, eps, next_eps, stream_ptr
    );
}

int launch_gemma4_fast_softcap_bf16_inplace(
    void* data,
    int64_t num_elements,
    float cap,
    void* stream_ptr
) {
    if (num_elements <= 0) return 0;
    if ((num_elements & 7) != 0) return -1;
    cudaStream_t stream = reinterpret_cast<cudaStream_t>(stream_ptr);
    const int64_t num_vec8 = num_elements / 8;
    const int blocks = (int)((num_vec8 + 255) / 256 < 1024 ? (num_vec8 + 255) / 256 : 1024);
    gemma4_fast_softcap_bf16_inplace_kernel<<<blocks, 256, 0, stream>>>(
        static_cast<__nv_bfloat16*>(data),
        num_vec8,
        cap,
        1.0f / cap
    );
    return 0;
}

int launch_gemma4_select_topk_from_compact_f32(
    void* cand_scores,
    const void* cand_ids,
    const void* cnt_ptr,
    void* out_vals,
    void* out_ids,
    int M,
    int K,
    int64_t scores_stride,
    int64_t vocab_offset,
    int32_t valid_local_vocab,
    void* stream_ptr
) {
    if (M <= 0 || K <= 0) return 0;
    cudaStream_t stream = reinterpret_cast<cudaStream_t>(stream_ptr);
    gemma4_select_topk_from_compact_f32_kernel<<<M, 256, 0, stream>>>(
        static_cast<float*>(cand_scores),
        static_cast<const int32_t*>(cand_ids),
        static_cast<const int32_t*>(cnt_ptr),
        static_cast<float*>(out_vals),
        static_cast<int64_t*>(out_ids),
        K,
        scores_stride,
        vocab_offset,
        valid_local_vocab
    );
    return 0;
}

int launch_gemma4_sparse_reset_scatter_softcap_bf16(
    void* logits_buf,
    void* prev_ids,
    void* prev_counts,
    const void* gathered_vals,
    const void* gathered_ids,
    int M,
    int num_cols,
    int max_cols,
    int64_t vocab_size,
    float cap,
    void* stream_ptr
) {
    if (M <= 0 || num_cols <= 0) return 0;
    cudaStream_t stream = reinterpret_cast<cudaStream_t>(stream_ptr);
    const float inv_cap = (cap > 0.0f) ? (1.0f / cap) : 0.0f;
    gemma4_sparse_reset_scatter_softcap_bf16_kernel<<<M, 128, 0, stream>>>(
        static_cast<__nv_bfloat16*>(logits_buf),
        static_cast<int64_t*>(prev_ids),
        static_cast<int32_t*>(prev_counts),
        static_cast<const float*>(gathered_vals),
        static_cast<const int64_t*>(gathered_ids),
        M,
        num_cols,
        max_cols,
        vocab_size,
        cap,
        inv_cap
    );
    return 0;
}

int launch_gemma4_fast_dense_topk_bf16(
    const void* logits,
    void* part_vals,
    void* part_ids,
    void* out_vals,
    void* out_ids,
    int M,
    int K,
    int64_t row_stride,
    int64_t vocab_offset,
    int32_t valid_local_vocab,
    void* stream_ptr
) {
    if (M <= 0 || K <= 0 || valid_local_vocab <= 0) return 0;
    cudaStream_t stream = reinterpret_cast<cudaStream_t>(stream_ptr);
    const int num_blocks = (valid_local_vocab + 1023) / 1024;
    dim3 grid1(M, num_blocks);
    gemma4_dense_topk_stage1_bf16_kernel<<<grid1, 256, 0, stream>>>(
        static_cast<const __nv_bfloat16*>(logits),
        static_cast<float*>(part_vals),
        static_cast<int32_t*>(part_ids),
        K,
        num_blocks,
        row_stride,
        valid_local_vocab
    );
    gemma4_dense_topk_stage2_f32_kernel<<<M, 256, 0, stream>>>(
        static_cast<float*>(part_vals),
        static_cast<const int32_t*>(part_ids),
        static_cast<float*>(out_vals),
        static_cast<int64_t*>(out_ids),
        num_blocks * K,
        K,
        vocab_offset
    );
    return 0;
}

int launch_gemma4_online_softmax_4096_bf16_inplace(
    void* scores,
    void* m_prev,
    void* l_prev,
    void* alpha_out,
    int num_kv_heads,
    int rows_per_kv,
    int max_rows_per_kv,
    int gqa_group,
    int valid_ke,
    int ks,
    int q_abs_start,
    float scale,
    float softcap,
    void* stream_ptr
) {
    const int total_rows = num_kv_heads * rows_per_kv;
    if (total_rows <= 0) return 0;
    cudaStream_t stream = reinterpret_cast<cudaStream_t>(stream_ptr);
    const float inv_cap = (softcap > 0.0f) ? (1.0f / softcap) : 0.0f;
    gemma4_online_softmax_4096_bf16_inplace_kernel<<<total_rows, 256, 0, stream>>>(
        static_cast<__nv_bfloat16*>(scores),
        static_cast<float*>(m_prev),
        static_cast<float*>(l_prev),
        static_cast<float*>(alpha_out),
        rows_per_kv,
        max_rows_per_kv,
        gqa_group,
        valid_ke,
        ks,
        q_abs_start,
        scale,
        softcap,
        inv_cap
    );
    return 0;
}

int launch_gemma4_online_acc_update_512(
    void* acc,
    const void* pv,
    const void* alpha,
    int num_kv_heads,
    int rows_per_kv,
    int max_rows_per_kv,
    void* stream_ptr
) {
    const int total_rows = num_kv_heads * rows_per_kv;
    if (total_rows <= 0) return 0;
    cudaStream_t stream = reinterpret_cast<cudaStream_t>(stream_ptr);
    gemma4_online_acc_update_512_kernel<<<total_rows, 64, 0, stream>>>(
        static_cast<float*>(acc),
        static_cast<const __nv_bfloat16*>(pv),
        static_cast<const float*>(alpha),
        rows_per_kv,
        max_rows_per_kv
    );
    return 0;
}

int launch_gemma4_online_acc_finalize_512(
    const void* acc,
    const void* l_prev,
    void* out_bf16,
    int num_kv_heads,
    int rows_per_kv,
    int max_rows_per_kv,
    void* stream_ptr
) {
    const int total_rows = num_kv_heads * rows_per_kv;
    if (total_rows <= 0) return 0;
    cudaStream_t stream = reinterpret_cast<cudaStream_t>(stream_ptr);
    gemma4_online_acc_finalize_512_kernel<<<total_rows, 64, 0, stream>>>(
        static_cast<const float*>(acc),
        static_cast<const float*>(l_prev),
        static_cast<__nv_bfloat16*>(out_bf16),
        rows_per_kv,
        max_rows_per_kv
    );
    return 0;
}

}  // extern "C"
