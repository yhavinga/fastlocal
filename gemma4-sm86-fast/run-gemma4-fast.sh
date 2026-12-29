#!/usr/bin/env bash
# Gemma-4-31B-it Ultra-Fast Single-User (N=1) Launcher for z390
# Hardware: 2x unlocked NVIDIA RTX 3090 (sm_86, NVLink NV4, gpu_unlock.ko)
# Engine:   vLLM 0.35.0rc1 (ghcr.io/syv-ai/hyperqwen-qwen4:latest) + Custom SM86 C++/CUDA & Triton Kernels
#
# Modes:
#   MODE=dflash  (default) : Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16 (15-token parallel diffusion
#                            drafter packed to SM86 Marlin W4A16 + TP=2 Marlin-W4/INT8-W8 Dual LMHead +
#                            Custom SM86 Fused QKV-Norm-RoPE & Cross-Layer RMSNorm/Residual/Scalar +
#                            HQ_SPEC_ADAPT + HQ_SPEC_LOOKUP up to 63 tokens/step)
#   MODE=mtp               : Google Official Multilingual gemma-4-31B-it-assistant (MTP) + Custom SM86 Fused
#                            CUDA Kernels + HQ_SPEC_ADAPT(2..8) + HQ_SPEC_LOOKUP(63) — strongest on Dutch prose
#   MODE=base              : No drafter, TP=2 NVLink + Custom SM86 Fused CUDA Kernels
#
# Options:
#   VISION=0     (default) : --language-model-only (saves ~1.5 GiB VRAM & encoder overhead for max KV/speed)
#   VISION=1               : Full multimodal Gemma-4 vision tower enabled alongside speculative decoding
#   MML=131072   (default) : Max context length (up to ~196K in BF16 KV thanks to 50:10 SWA + W4 drafter)
#   SEQS=1       (default) : Single-user N=1 max speed
#   PORT=8030    (default) : Matches z390 LiteLLM (:4001) route `gemma-4-31B-it` -> `:8030/v1`
#
# Usage:
#   ~/run-gemma4.sh                       # Default: MODE=dflash, TP=2 NVLink, 128K ctx, :8030
#   MODE=mtp ~/run-gemma4.sh              # Multilingual (NL/EN) Google MTP + Custom SM86 Kernels + Lookup(63)
#   VISION=1 MML=65536 ~/run-gemma4.sh    # Multimodal vision + DFlash2 + Custom SM86 Kernels
set -euo pipefail

NAME="${CONTAINER_NAME:-vllm-gemma4-fast}"
IMAGE="${IMAGE:-ghcr.io/syv-ai/hyperqwen-qwen4:latest}"
LMMODELS_DIR="${LMMODELS_DIR:-${HOME}/.lmstudio/models}"
GEMMA4_DIR="${GEMMA4_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"

MODEL_PATH="${MODEL_PATH:-/lmmodels/models--Intel--gemma-4-31B-it-int4-AutoRound/snapshots/a428c96a57976947b0f12735f0cf5fcae69019ad}"
DFLASH2_PATH="${DFLASH2_PATH:-/lmmodels/Ashlyn4202025/gemma-4-31B-it-speculator.dflash2-b16}"
MTP_PATH="${MTP_PATH:-/lmmodels/google/gemma-4-31B-it-assistant}"

MODE="${MODE:-dflash}"
VISION="${VISION:-0}"
PORT="${PORT:-8030}"
BIND="${BIND:-0.0.0.0}"
SEQS="${SEQS:-1}"
NBT="${NBT:-4096}"
UTIL="${UTIL:-0.90}"
CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0,1}"

GEMMA4_FAST="${GEMMA4_FAST:-1}"
GEMMA4_CUDA_FUSED="${GEMMA4_CUDA_FUSED:-1}"
GEMMA4_DFLASH_QUANT="${GEMMA4_DFLASH_QUANT:-w4}"
GEMMA4_TP_LM_SCREEN="${GEMMA4_TP_LM_SCREEN:-1}"
GEMMA4_FA2_SWA="${GEMMA4_FA2_SWA:-1}"

SPEC_ARGS=()
SPEC_ENV=()

case "$MODE" in
  dflash|dflash2)
    MML="${MML:-106496}"
    ADAPT="${ADAPT:-0.055:1}"
    LOOKUP="${LOOKUP:-16:15:24}"
    KMAX="${KMAX:-63}"
    if [ "$ADAPT" = "0" ] || [ "$LOOKUP" = "0" ]; then
      KMAX="${K:-15}"
      SPEC_ENV=(-e "HQ_SPEC_ADAPT=${ADAPT}")
    else
      SPEC_ENV=(-e "HQ_SPEC_ADAPT=${ADAPT}" -e "HQ_SPEC_LOOKUP=${LOOKUP}")
    fi
    SPEC_ARGS=(
      --speculative-config
      "{\"method\":\"dflash\",\"model\":\"${DFLASH2_PATH}\",\"num_speculative_tokens\":${KMAX},\"draft_sample_method\":\"probabilistic\",\"attention_backend\":\"FLASH_ATTN\"}"
    )
    ;;
  mtp|assistant|nl)
    MML="${MML:-131072}"
    ADAPT="${ADAPT:-0.09:2}"
    LOOKUP="${LOOKUP:-16:8:24}"
    KMAX="${KMAX:-63}"
    if [ "$ADAPT" = "0" ] || [ "$LOOKUP" = "0" ]; then
      KMAX="${K:-4}"
      SPEC_ENV=(-e "HQ_SPEC_ADAPT=${ADAPT}")
    else
      SPEC_ENV=(-e "HQ_SPEC_ADAPT=${ADAPT}" -e "HQ_SPEC_LOOKUP=${LOOKUP}")
    fi
    SPEC_ARGS=(
      --speculative-config
      "{\"model\":\"${MTP_PATH}\",\"num_speculative_tokens\":${KMAX},\"use_local_argmax_reduction\":true}"
    )
    ;;
  base|none)
    MML="${MML:-131072}"
    SPEC_ENV=(-e "HQ_SPEC_ADAPT=0")
    ;;
  *)
    echo "Unknown MODE='$MODE' (expected: dflash | mtp | base)" >&2
    exit 2
    ;;
esac

MM_ARGS=()
if [ "$VISION" = "1" ]; then
  MM_ARGS=(--limit-mm-per-prompt '{"image":4,"video":0}')
else
  MM_ARGS=(--language-model-only)
fi

# Pause competing full-GPU LLM containers cleanly (preserving their state) so 48 GB VRAM is free for TP=2
for other in hyperqwen-qwen4 vllm-gemma-4-31b-mtp gemma4-fast vllm-gemma4-fast; do
  if [ "$other" != "$NAME" ] && docker ps --format '{{.Names}}' | grep -qx "$other"; then
    echo "Stopping competing GPU container '$other' to free both RTX 3090s..."
    docker stop "$other" >/dev/null
  fi
done

docker rm -f gemma4-fast "$NAME" >/dev/null 2>&1 || true

docker run -d \
  --name "$NAME" \
  --init \
  --gpus all \
  --ipc host \
  --shm-size 16gb \
  --restart unless-stopped \
  -p "${BIND}:${PORT}:8000" \
  -v "${LMMODELS_DIR}:/lmmodels:ro" \
  -v "${GEMMA4_DIR}:/gemma4:ro" \
  -v gemma4-fast-cache:/cache \
  -e "PYTHONPATH=/gemma4/custom_kernels" \
  -e "GEMMA4_FAST=${GEMMA4_FAST}" \
  -e "GEMMA4_CUDA_FUSED=${GEMMA4_CUDA_FUSED}" \
  -e "GEMMA4_DFLASH_QUANT=${GEMMA4_DFLASH_QUANT}" \
  -e "GEMMA4_TP_LM_SCREEN=${GEMMA4_TP_LM_SCREEN}" \
  -e "GEMMA4_FA2_SWA=${GEMMA4_FA2_SWA}" \
  -e "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES}" \
  -e "NCCL_P2P_LEVEL=NVL" \
  -e "PYTORCH_CUDA_ALLOC_CONF=max_split_size_mb:512" \
  -e "HF_HUB_OFFLINE=1" \
  -e "VLLM_LOG_STATS_INTERVAL=2" \
  -e "HQ_DFLASH_W8=0" \
  -e "HQ_LM_SCREEN=1" \
  "${SPEC_ENV[@]}" \
  "$IMAGE" \
  vllm serve "$MODEL_PATH" \
    --served-model-name gemma-4-31B-it gemma-4-31b-autoround gemma-4-31b \
    --host 0.0.0.0 \
    --port 8000 \
    --tensor-parallel-size 2 \
    --dtype bfloat16 \
    --max-model-len "$MML" \
    --max-num-seqs "$SEQS" \
    --max-num-batched-tokens "$NBT" \
    --gpu-memory-utilization "$UTIL" \
    "${MM_ARGS[@]}" \
    --no-enable-extensible-kv-cache \
    --async-scheduling \
    --enable-prefix-caching \
    --chat-template /gemma4/chat_template.jinja \
    --enable-auto-tool-choice \
    --tool-call-parser gemma4 \
    --reasoning-parser gemma4 \
    --compilation-config '{"prefill_cudagraph_capture_token_sizes":[1,2,4,8,16,24,32,48,64,96,128,192,256,384,512,768,1024]}' \
    "${SPEC_ARGS[@]}" \
    "$@"

echo "Started $NAME (MODE=$MODE, VISION=$VISION, TP=2 NVLink, MML=$MML, SEQS=$SEQS, Custom SM86 Kernels=$GEMMA4_FAST)"
echo "Direct API:  http://localhost:${PORT}/v1  (models: gemma-4-31B-it, gemma-4-31b-autoround)"
echo "LiteLLM API: http://localhost:4001/v1     (model:  gemma-4-31B-it)"
echo "Switch back: ~/run-qwen4.sh"
echo "Logs:        docker logs -f $NAME"
