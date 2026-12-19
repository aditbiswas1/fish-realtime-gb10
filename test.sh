#!/usr/bin/env bash
source "$(dirname "$0")/scripts/env.sh"
if [[ ${1:-} == --interrupt ]]; then
  exec "$R/audio/bin/python" tests/interrupt.py
fi
THINKER_API_KEY=$(get_key)
export THINKER_API_KEY
"$R/audio/bin/python" tests/call.py "$@"
