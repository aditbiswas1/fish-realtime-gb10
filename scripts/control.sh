#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
# A transient unit may stay loaded briefly after systemctl stop returns.
wait_unloaded() {
  local state
  for i in {1..120}; do
    state=$(systemctl --user show "$1" --value -p LoadState)
    if [[ "$state" == not-found ]]; then return 0; fi
    sleep .25
  done
  echo "Still waiting for systemd to release $1" >&2
  return 1
}
launch() {
  local unit=fish-voice-$1
  if ! systemctl --user is-active --quiet "$unit"; then
    wait_unloaded "$unit"
    systemd-run --user --unit="$unit" --collect --working-directory="$PWD" \
      --property=TimeoutStopSec=40 --property=KillMode=mixed \
      --property="StandardOutput=append:$R/logs/$1.log" --property=StandardError=inherit \
      "$PWD/scripts/service.sh" "$1"
  fi
}
wait_for() {
  for ((i=0;i<$3;i+=2)); do
    if curl -fsS --max-time 3 "http://127.0.0.1:$2" >/dev/null 2>&1; then return; fi
    if ! systemctl --user is-active --quiet "fish-voice-$1"; then break; fi
    sleep 2
  done
  echo "Check $R/logs/$1.log" >&2
  return 1
}
start_lan() {
  [[ -n "${LAN_IP:-}" ]] || return 0
  if [[ ! -S "$R/gateway.sock" ]]; then
    echo "Restart fish-voice-gateway to create its private socket." >&2
    return 1
  fi
  launch lan
  local cert="$R/lan/caddy/pki/authorities/local/root.crt"
  for i in {1..30}; do
    if [[ -s "$cert" ]] && [[ $(curl --noproxy '*' -s --max-time 3 --cacert "$cert" \
        -o /dev/null -w '%{http_code}' "https://$LAN_IP:9443/") == 401 ]]; then
      cp "$cert" "$R/lan/fish-voice-ca.crt"
      echo "LAN https://$LAN_IP:9443/ (user fish)"
      return 0
    fi
    systemctl --user is-active --quiet fish-voice-lan || break
    sleep 1
  done
  echo "Check $R/logs/lan.log for LAN startup errors." >&2
  return 1
}
thinker() {
  launch manager
  for i in {1..45}; do
    if capyctl list deployments > "$R/config/deployments" 2>/dev/null; then break; fi
    sleep 1
  done
  if grep -q "$MODEL" "$R/config/deployments"; then
    if ! grep "$MODEL" "$R/config/deployments" | grep -q 'ready'; then
      capyctl start deployment "$MODEL" --wait
    fi
  else
    capyctl deploy model --file "$R/config/thinker.yaml" --activate --wait
  fi
}
case "$1" in
 start)
   thinker
   launch atd
   wait_for atd 9300/health 300
   launch gateway
   wait_for gateway 8787/health 60
   start_lan
   curl -fsS http://127.0.0.1:8787/api/ready
   echo "  http://127.0.0.1:8787/" ;;
 lan) start_lan ;;
 thinker) thinker ;;
 atd|gateway) launch "$1" ;;
 stop)
   for unit in lan gateway atd manager; do
     if systemctl --user is-active --quiet "fish-voice-$unit"; then
       if [[ "$unit" == manager ]]; then
         capyctl stop deployment "$MODEL" || echo "Stopping the manager directly." >&2
       fi
       systemctl --user stop "fish-voice-$unit"
       wait_unloaded "fish-voice-$unit"
     fi
   done ;;
 status)
   for unit in manager atd gateway lan; do
     printf '%-10s ' "$unit"
     systemctl --user is-active "fish-voice-$unit" || true
   done
   if systemctl --user is-active --quiet fish-voice-lan; then echo "https://$LAN_IP:9443/"; fi
   curl -fs --max-time 5 http://127.0.0.1:8787/api/ready || echo "Gateway offline"
   echo; free -h ;;
 *) exit 2 ;;
esac
