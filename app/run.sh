#!/usr/bin/env bash
# Start/stop the Handoff app on Ninja. Uses the designated venv; installs nothing; does not touch cron.
# One process: web server + scheduler inside it.   ./run.sh start | stop | status | test | install-service | uninstall-service
set -u
APP="$(cd "$(dirname "$0")" && pwd)"
OUT="${HANDOFF_OUT:-$HOME/Claude_directories/Outputs/handoff-agent}"
# This machine's own settings (the private address to listen on) live in $OUT/handoff.env, never in the code:
#   HANDOFF_BIND=<tailscale-ip>
# shellcheck disable=SC1091
[ -f "$OUT/handoff.env" ] && . "$OUT/handoff.env"
BIND="${HANDOFF_BIND:-127.0.0.1}"
PORT="${HANDOFF_PORT:-8765}"
mkdir -p "$OUT/run"
# The knowledge folder and the app data are kept apart.
export HANDOFF_ROOT="${HANDOFF_ROOT:-$OUT/folder}" HANDOFF_DATA="${HANDOFF_DATA:-$OUT/data}" HANDOFF_SEED_SAMPLES="${HANDOFF_SEED_SAMPLES:-0}"   # samples only when asked: HANDOFF_SEED_SAMPLES=1 ./run.sh start
# shellcheck disable=SC1091
source "$HOME/.venvs/claude_works/bin/activate"
cd "$APP"
alive() { [ -f "$OUT/run/$1.pid" ] && kill -0 "$(cat "$OUT/run/$1.pid")" 2>/dev/null; }
case "${1:-status}" in
  start)
    alive web || { nohup python -m handoff.server --bind "$BIND" --port "$PORT" >>"$OUT/run/web.log" 2>&1 & echo $! >"$OUT/run/web.pid"; }
    sleep 2; "$0" status ;;
  stop)
    alive web && kill "$(cat "$OUT/run/web.pid")" && echo "stopped web"; rm -f "$OUT/run/web.pid" ;;
  test)              # the checks, on a throwaway copy with stand-ins for every outside service. Touches neither the folder nor the data.
    env -u HANDOFF_ROOT -u HANDOFF_DATA HANDOFF_RULES="${HANDOFF_RULES:-$HANDOFF_ROOT}" python -I -m unittest discover -s tests ;;
  install-service)   # survive reboots; user-level, no root. Needs `loginctl enable-linger $USER` once (may need an admin) for start-at-boot.
    mkdir -p "$HOME/.config/systemd/user" "$HOME/.config/handoff"
    printf 'HANDOFF_BIND=%s\nHANDOFF_PORT=%s\n' "$BIND" "$PORT" >"$HOME/.config/handoff/env"
    cp "$APP/deploy/handoff.service" "$HOME/.config/systemd/user/handoff.service"
    "$0" stop >/dev/null 2>&1
    systemctl --user daemon-reload && systemctl --user enable --now handoff.service && systemctl --user status handoff.service --no-pager | head -5
    echo "For start-at-boot also run once:  sudo loginctl enable-linger $USER" ;;
  uninstall-service)
    systemctl --user disable --now handoff.service; rm -f "$HOME/.config/systemd/user/handoff.service"; systemctl --user daemon-reload; echo removed ;;
  status)
    alive web && echo "web: running (pid $(cat "$OUT/run/web.pid"))" || echo "web: stopped"
    echo "url: http://$BIND:$PORT/   first-run login keys: $OUT/bootstrap-keys.txt (hand out, then delete)" ;;
esac
