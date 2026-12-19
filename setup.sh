#!/usr/bin/env bash
# Rebuild the local stack on a GB10 running Ubuntu 24.04 with CUDA 13.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
for cmd in git uv hf curl cmake nvcc systemd-run; do
  command -v "$cmd" >/dev/null || { echo "Missing $cmd" >&2; exit 1; }
done
for unit in manager atd gateway lan; do
  if systemctl --user is-active --quiet "fish-voice-$unit"; then
    echo "Stop Fish Voice with ./stop.sh before rebuilding." >&2
    exit 1
  fi
done
chmod 700 .
mkdir -p .runtime/{config,bin,logs,models,src}
chmod 700 .runtime
export UV_HTTP_TIMEOUT=600
fetch_source() {
  local path=.runtime/src/$1
  git init -q "$path"
  if [[ $(git -C "$path" rev-parse HEAD 2>/dev/null || true) != "$3" ]]; then
    git -C "$path" fetch --depth=1 "https://github.com/$2.git" "$3"
    git -C "$path" checkout --detach "$3"
  fi
}
fetch_source fish fishaudio/fish-realtime 062d240559d4446204c5b88ef2ceecc5de17580b
scripts/recipes.sh
scripts/headers.sh
if [[ ! -x .runtime/bin/capyctl ]]; then
  curl -fsSL --retry 4 https://github.com/shardiolabs/keystone/releases/download/v0.3.2/capyctl-0.3.2-linux-aarch64.tar.gz -o .runtime/capy.tar.gz
  echo '3d42ca73667229fcb2216b79afb8d77fca683653de595e1e83da1512e79d29bf  .runtime/capy.tar.gz' | sha256sum -c -
  tar -C .runtime -xzf .runtime/capy.tar.gz --strip-components=1 capyctl-0.3.2-linux-aarch64/bin/capyctl
fi
for env in audio gateway; do
  [[ -x .runtime/$env/bin/python ]] || uv venv --python /usr/bin/python3.12 .runtime/$env
done
uv pip install --python .runtime/audio/bin/python -r scripts/audio.txt
uv pip install --python .runtime/gateway/bin/python -r scripts/gateway.txt
scripts/phonon.sh

(export PATH="$PWD/.runtime/audio/bin:$PATH"; cd web && npm ci --no-audit --no-fund && npm run build)
scripts/llama.sh
scripts/models.sh
scripts/configure.sh
echo "Ready to start with ./start.sh"
