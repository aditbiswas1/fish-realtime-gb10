#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
tailscale status --json | python3 -c '
import json, sys, pathlib
status = json.load(sys.stdin)
me = status["Self"]
user = status["User"][str(me["UserID"])]["LoginName"]
host = me["DNSName"].rstrip(".")
if not user or not host:
    sys.exit("No Tailscale owner or DNS name")
pathlib.Path(".runtime/config/tailnet.json").write_text(json.dumps(dict(host=host,user=user)))
print("Private host:", host)
'
if [[ ${1:-} == --configure-only ]]; then exit; fi
if [[ $(tailscale serve status --json) != '{}' ]]; then
  echo "An existing Serve configuration is present. Review with tailscale serve status." >&2
  exit 1
fi
timeout 25 tailscale serve --bg --https=443 http://127.0.0.1:8787
tailscale serve status
