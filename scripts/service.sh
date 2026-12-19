#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
case "$1" in
  manager) exec capyctl start standalone --listen 127.0.0.1:8443 --models-root "$R/models" ;;
  atd) exec "$R/audio/bin/python" -m atd_server.server --host 127.0.0.1 --port 9300 --max-sessions 4 --model "$R/models/atd" ;;
  lan)
    export XDG_DATA_HOME="$R/lan" LAN_HASH
    test -n "${LAN_IP:-}" && test -s "$R/lan/password" || exit 1
    LAN_HASH=$("$R/bin/caddy" hash-password --algorithm argon2id < "$R/lan/password")
    exec "$R/bin/caddy" run --config "$PWD/scripts/Caddyfile" --adapter caddyfile ;;
  gateway)
    THINKER_API_KEY=$(get_key)
    test -n "$THINKER_API_KEY"
    export THINKER_API_KEY
    exec "$R/gateway/bin/python" scripts/gateway.py --max-sessions 4 --thinker-url http://127.0.0.1:8443/v1 \
      --thinker-model "$MODEL" --server-parses ;;
  *) exit 2 ;;
esac
