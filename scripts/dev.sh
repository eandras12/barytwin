#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

PYTHON_BIN="${REPO_ROOT}/backend/.venv/bin/python"
FRONTEND_DIR="${REPO_ROOT}/frontend"
FRONTEND_MODULES="${FRONTEND_DIR}/node_modules"

if [[ -f "${REPO_ROOT}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a
fi

BACKEND_HOST="${BARYTWIN_BACKEND_HOST:-${TWINFORGE_BACKEND_HOST:-127.0.0.1}}"
BACKEND_PORT="${BARYTWIN_BACKEND_PORT:-${TWINFORGE_BACKEND_PORT:-8000}}"

FRONTEND_PORT="${BARYTWIN_FRONTEND_PORT:-5173}"
export VITE_API_BASE_URL="${VITE_API_BASE_URL:-http://${BACKEND_HOST}:${BACKEND_PORT}}"
export BARYTWIN_CORS_ORIGINS="${BARYTWIN_CORS_ORIGINS:-http://localhost:${FRONTEND_PORT},http://127.0.0.1:${FRONTEND_PORT}}"

if [[ ! -x "${PYTHON_BIN}" ]]; then
  echo "Error: Backend virtual environment not found at ${PYTHON_BIN}" >&2
  echo "Set it up with:" >&2
  echo "  python3 -m venv backend/.venv" >&2
  echo "  backend/.venv/bin/pip install -r backend/requirements.txt" >&2
  exit 1
fi

if [[ ! -d "${FRONTEND_MODULES}" ]]; then
  echo "Error: Frontend dependencies not found at ${FRONTEND_MODULES}" >&2
  echo "Install them with:" >&2
  echo "  cd frontend && npm install" >&2
  exit 1
fi

# Fail before starting a second backend or probing an unrelated HTTP server.
"${PYTHON_BIN}" - "${BACKEND_HOST}" "${BACKEND_PORT}" "${FRONTEND_PORT}" <<'PY'
import socket
import sys

host, api, ui = sys.argv[1:]
if not all(p.isdecimal() and 1 <= int(p) <= 65535 for p in (api, ui)) or int(api) == int(ui):
    sys.exit("Choose two distinct ports in the range 1–65535.")
for address, port in ((host, api), ("127.0.0.1", ui)):
    try:
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((address, int(port)))
    except OSError as error:
        sys.exit(f"Cannot bind {address}:{port}: {error}")
PY

BACKEND_PID=""
FRONTEND_PID=""
CLEANING_UP=0

cleanup() {
  if [[ "${CLEANING_UP}" -eq 1 ]]; then
    return
  fi
  CLEANING_UP=1

  echo ""
  echo "Shutting down BaryTwin services..."

  if [[ -n "${FRONTEND_PID}" ]] && kill -0 "${FRONTEND_PID}" 2>/dev/null; then
    pkill -TERM -P "${FRONTEND_PID}" 2>/dev/null || true
    kill "${FRONTEND_PID}" 2>/dev/null || true
  fi
  if [[ -n "${BACKEND_PID}" ]] && kill -0 "${BACKEND_PID}" 2>/dev/null; then
    pkill -TERM -P "${BACKEND_PID}" 2>/dev/null || true
    kill "${BACKEND_PID}" 2>/dev/null || true
  fi

  wait "${FRONTEND_PID}" 2>/dev/null || true
  wait "${BACKEND_PID}" 2>/dev/null || true
  echo "Stopped."
}

trap cleanup EXIT
trap 'exit 0' INT TERM

echo "Starting BaryTwin Backend (FastAPI) on http://${BACKEND_HOST}:${BACKEND_PORT} ..."
(
  cd "${REPO_ROOT}"
  exec "${PYTHON_BIN}" -m uvicorn backend.main:app --host "${BACKEND_HOST}" --port "${BACKEND_PORT}" --reload
) &
BACKEND_PID=$!

echo "Starting BaryTwin Frontend (Vite) on http://127.0.0.1:${FRONTEND_PORT} ..."
(
  cd "${FRONTEND_DIR}"
  exec "${FRONTEND_MODULES}/.bin/vite" --host 127.0.0.1 --port "${FRONTEND_PORT}" --strictPort
) &
FRONTEND_PID=$!

echo ""
# Neither a process ID nor a Vite fallback port demonstrates a working stack.
ready=0
for ((attempt=0; attempt<60; attempt++)); do
  if ! kill -0 "${BACKEND_PID}" 2>/dev/null || ! kill -0 "${FRONTEND_PID}" 2>/dev/null; then
    break
  fi
  if curl -fs --max-time 1 "http://${BACKEND_HOST}:${BACKEND_PORT}/api/health" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"' &&
     curl -fs --max-time 1 "http://127.0.0.1:${FRONTEND_PORT}/" | grep -q '<title>BaryTwin'; then
    ready=1
    break
  fi
  sleep 0.5
done
if [[ "${ready}" != 1 ]]; then
  echo "BaryTwin did not start. Check the service logs and configured ports." >&2
  exit 1
fi
echo "BaryTwin is running:"
echo "  Frontend UI : http://127.0.0.1:${FRONTEND_PORT}"
echo "  Backend API : http://${BACKEND_HOST}:${BACKEND_PORT}"
echo "  OpenAPI Docs: http://${BACKEND_HOST}:${BACKEND_PORT}/docs"
echo ""
echo "Press Ctrl+C to stop both services."

# macOS bash 3.2 compatible monitor: exit cleanly if either service terminates
while kill -0 "${BACKEND_PID}" 2>/dev/null && kill -0 "${FRONTEND_PID}" 2>/dev/null; do
  sleep 1
done
echo "One of the BaryTwin services exited; shutting down the other..." >&2
exit 1
