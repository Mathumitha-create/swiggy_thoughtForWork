#!/usr/bin/env bash
set -eu
root=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
cd "$work"
export DEMO=true DATABASE_URL='' GEMINI_API_KEY='' MCP_MODE=mock PYTHONPATH="$root/backend"
"$root/backend/.venv/bin/uvicorn" main:app --host 127.0.0.1 --port 8064 >api.log 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true; wait "$server" 2>/dev/null || true; rm -f "$work/menu.db" "$work/api.log"; rmdir "$work"' EXIT
for _ in {1..50};do
  kill -0 "$server" || exit 1
  if grep -q 'Uvicorn running on' api.log;then break;fi
  sleep .2
done
grep -q 'Uvicorn running on' api.log
cd "$root/frontend"
node tests/workflow.cjs
