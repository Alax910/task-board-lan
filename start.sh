#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8787}"
PY_BIN="$(command -v python3 || command -v python || true)"
if [ -z "$PY_BIN" ]; then
  echo "未检测到 Python 3，请先安装 Python 3.8+"
  exit 1
fi

echo "正在启动 DOSO Robotics 事项进展看板 (http://0.0.0.0:${PORT}) ..."
exec "$PY_BIN" -u server.py
