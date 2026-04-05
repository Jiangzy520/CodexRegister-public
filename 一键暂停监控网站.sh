#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$PROJECT_DIR/.monitor_5000.pid"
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
    systemctl --user stop "$UNIT_NAME.service" >/dev/null 2>&1 || true
    for _ in $(seq 1 10); do
      if ! systemctl --user is-active "$UNIT_NAME.service" >/dev/null 2>&1; then
        rm -f "$PID_FILE"
        echo "监控网站已暂停"
        notify "监控网站已暂停"
        exit 0
      fi
      sleep 1
    done
  fi
fi

if ! pid="$(find_running_pid)"; then
  rm -f "$PID_FILE"
  echo "监控网站当前没有在运行"
  notify "监控网站当前没有在运行"
  exit 0
fi

kill "$pid" 2>/dev/null || true
for _ in $(seq 1 10); do
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$PID_FILE"
    echo "监控网站已暂停"
    notify "监控网站已暂停"
    exit 0
  fi
  sleep 1
done

kill -9 "$pid" 2>/dev/null || true
rm -f "$PID_FILE"
echo "监控网站已强制暂停"
notify "监控网站已强制暂停"
