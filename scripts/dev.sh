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

trap cleanup INT TERM EXIT

echo "Starting BaryTwin Backend (FastAPI) on http://${BACKEND_HOST}:${BACKEND_PORT} ..."
(
  cd "${REPO_ROOT}"
  exec "${PYTHON_BIN}" -m uvicorn backend.main:app --host "${BACKEND_HOST}" --port "${BACKEND_PORT}" --reload
) &
BACKEND_PID=$!

echo "Starting BaryTwin Frontend (Vite) on http://127.0.0.1:5173 ..."
(
  cd "${FRONTEND_DIR}"
  exec npm run dev -- --host 127.0.0.1 --port 5173
) &
FRONTEND_PID=$!

echo ""
echo "BaryTwin is running:"
echo "  Frontend UI : http://127.0.0.1:5173"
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
