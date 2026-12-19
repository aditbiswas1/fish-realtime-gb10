#!/usr/bin/env bash
# Source from a project script.
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export R="$PWD/.runtime"
export PATH="$R/bin:$R/audio/bin:$HOME/.local/bin:/usr/local/cuda/bin:$PATH"
export CUDA_HOME=/usr/local/cuda
export CPATH="$R/headers/usr/include/python3.12:$R/headers/usr/include${CPATH:+:$CPATH}"
export XDG_CONFIG_HOME="$R/config"
export CAPYCTL_STATE_DIR="$R/state"
export CAPYCTL_INFERENCE_ADDR=127.0.0.1:8443
export CAPYCTL_MODELS_ROOT="$R/models"
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export OMP_NUM_THREADS=4
export MODEL=fish-realtime1-mini-thinker-q4km-mtp-gb10
export PYTHONPATH="$R/src/fish/realtime"
export LLAMA="$R/src/llama/build/bin/llama-server"
get_key() {
  sed -n 's/^api_key: //p' "$CAPYCTL_STATE_DIR/identity/credentials"
}

unset LAN_IP LAN_NET
if [[ -f "$R/lan/address" ]]; then
  export LAN_IP
  LAN_IP=$(cat "$R/lan/address")
  export LAN_NET="${LAN_IP%.*}.0/24"
fi
