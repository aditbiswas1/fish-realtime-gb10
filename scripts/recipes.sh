#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
rev=c0e453e9b8630b12ba1be6d8148ab826128c4b3b
file=llamacpp/fish-realtime1-mini-thinker-gb10/deployment-mtp-q4-k1.yaml
dest=".runtime/config/recipes/$file"
mkdir -p "$(dirname "$dest")"
curl -fsSL --retry 4 "https://raw.githubusercontent.com/shardiolabs/recipes/$rev/$file" -o "$dest"
