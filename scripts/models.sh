#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .runtime/models
export HF_XET_NUM_CONCURRENT_RANGE_GETS=8
hf download ggml-org/Realtime1-Mini-Thinker-GGUF Realtime1-Mini-Thinker-Q4_K_M.gguf mmproj-Realtime1-Mini-Thinker-BF16.gguf mtp-Realtime1-Mini-Thinker-Q4_0.gguf --revision 06902aba731361f593257b4497de1952aa096f28 --local-dir .runtime/models/thinker
hf download fishaudio/realtime1-mini-atd --revision 74fd4dba04ac608d2e1594d04a9fd9281aa30bb9 --local-dir .runtime/models/atd
