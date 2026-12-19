#!/usr/bin/env bash
# Provision the local Caddy instance and the owner-only sign-in file.
source "$(dirname "$0")/env.sh"
if [[ ${1:-} == --disable ]]; then
  if systemctl --user is-active --quiet fish-voice-lan; then
    systemctl --user stop fish-voice-lan
  fi
  if [[ -f "$R/lan/address" ]]; then mv "$R/lan/address" "$R/lan/address.disabled"; fi
  echo "LAN access disabled. Existing credentials and CA retained."
  exit 0
fi
if systemctl --user is-active --quiet fish-voice-lan; then
  echo "LAN access is active. Use ./scripts/lan.sh --disable before changing its address." >&2
  exit 1
fi
mkdir -p "$R/lan"
chmod 700 "$R/lan"
if [[ ! -x "$R/bin/caddy" ]]; then
  curl -4 --http1.1 -fsSL --retry 3 --connect-timeout 15 --max-time 240 \
    https://github.com/caddyserver/caddy/releases/download/v2.11.9/caddy_2.11.9_linux_arm64.tar.gz \
    -o "$R/lan/caddy.tar.gz"
  echo "5e377cff994fc9362a6fcf695c53f226cfca3a3ef85bd3a3687cf252d6310165  $R/lan/caddy.tar.gz" | sha256sum -c -
  tar -xzf "$R/lan/caddy.tar.gz" -C "$R/bin" caddy
fi
ip_address=${1:-${LAN_IP:-}}
if [[ -z "$ip_address" ]]; then
  echo "Usage: ./scripts/lan.sh SPARK_LAN_IP" >&2
  exit 1
fi
python3 - "$ip_address" <<'PY'
from ipaddress import IPv4Address, IPv4Network
import json, pathlib, secrets, subprocess, sys
ip = IPv4Address(sys.argv[1])
nets = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
if not any(ip in IPv4Network(n) for n in nets):
    sys.exit("Use an RFC 1918 IPv4 address.")
interfaces = json.loads(subprocess.check_output(["ip", "-j", "-4", "addr", "show", "up"]))
if not any(a["local"] == str(ip) and a["prefixlen"] == 24 for i in interfaces for a in i["addr_info"]):
    sys.exit("Choose an active LAN address with a /24 subnet.")
root = pathlib.Path(".runtime/lan")
password = root / "password"
if not password.exists():
    with password.open("x") as f:
        print(secrets.token_urlsafe(18), file=f)
password.chmod(0o600)
if not password.read_text().strip():
    sys.exit("Missing LAN password")
(root / "address").write_text(str(ip)+"\n")
PY
echo "LAN configured for https://$ip_address:9443/ (user fish)."
echo "Private password file: $R/lan/password"
echo "Run ./start.sh with the updated gateway to start LAN access."
