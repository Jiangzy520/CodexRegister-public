#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$PROJECT_DIR/.monitor_5000.pid"
LOG_FILE="$PROJECT_DIR/monitor_web.log"
URL="http://127.0.0.1:5000/"
UNIT_NAME="codex-monitor-web"

notify() {
  if command -v notify-send >/dev/null 2>&1; then
    notify-send "Codex 注册监控" "$1" || true
  fi
}

find_running_pid() {
  local pid cwd cmd

  if [[ -f "$PID_FILE" ]]; then
    pid="$(tr -dc '0-9' < "$PID_FILE" | head -c 20 || true)"
    if [[ -n "${pid:-}" ]] && kill -0 "$pid" 2>/dev/null; then
      cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
      cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
      if [[ "$cwd" == "$PROJECT_DIR" && "$cmd" == *"monitor.py"* ]]; then
        echo "$pid"
        return 0
      fi
    fi
  fi

  for pid in $(lsof -tiTCP:5000 -sTCP:LISTEN 2>/dev/null || true); do
    cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
    cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
    if [[ "$cwd" == "$PROJECT_DIR" && "$cmd" == *"monitor.py"* ]]; then
      echo "$pid"
      return 0
    fi
  done

  return 1
}

if command -v systemctl >/dev/null 2>&1; then
  if systemctl --user is-active "$UNIT_NAME.service" >/dev/null 2>&1; then
    pid="$(systemctl --user show -p MainPID --value "$UNIT_NAME.service" 2>/dev/null || true)"
    if [[ -n "${pid:-}" && "$pid" != "0" ]]; then
      echo "$pid" > "$PID_FILE"
    fi
    echo "监控网站已经在运行"
    notify "监控网站已经在运行"
    xdg-open "$URL" >/dev/null 2>&1 || true
    exit 0
  fi
fi

if pid="$(find_running_pid)"; then
  echo "监控网站已经在运行，PID=$pid"
  notify "监控网站已经在运行"
  xdg-open "$URL" >/dev/null 2>&1 || true
  exit 0
fi

cd "$PROJECT_DIR"
if command -v systemd-run >/dev/null 2>&1; then
  systemctl --user stop "$UNIT_NAME.service" >/dev/null 2>&1 || true
  systemd-run --user --unit="$UNIT_NAME" --collect bash -lc "cd '$PROJECT_DIR' && exec python3 monitor.py >> '$LOG_FILE' 2>&1" >/dev/null
  sleep 1
  pid="$(systemctl --user show -p MainPID --value "$UNIT_NAME.service" 2>/dev/null || true)"
  if [[ -n "${pid:-}" && "$pid" != "0" ]]; then
    echo "$pid" > "$PID_FILE"
  fi
else
  nohup python3 monitor.py >> "$LOG_FILE" 2>&1 < /dev/null &
  pid=$!
  echo "$pid" > "$PID_FILE"
fi

for _ in $(seq 1 15); do
  if curl -fsS "$URL" >/dev/null 2>&1; then
    echo "监控网站启动成功：$URL"
    notify "监控网站已启动"
    xdg-open "$URL" >/dev/null 2>&1 || true
    exit 0
  fi
  sleep 1
done

echo "监控网站可能启动失败，请查看日志：$LOG_FILE"
notify "启动可能失败，请查看日志"
exit 1
