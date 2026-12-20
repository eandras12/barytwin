#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

UVICORN_BIN="${REPO_ROOT}/backend/.venv/bin/uvicorn"
FRONTEND_DIR="${REPO_ROOT}/frontend"
FRONTEND_MODULES="${FRONTEND_DIR}/node_modules"

if [[ ! -x "${UVICORN_BIN}" ]]; then
  echo "Error: Backend virtual environment not found at ${UVICORN_BIN}" >&2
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
  echo "Shutting down TwinForge 3D services..."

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

echo "Starting TwinForge 3D Backend (FastAPI) on http://127.0.0.1:8000 ..."
(
  cd "${REPO_ROOT}"
  exec "${UVICORN_BIN}" backend.main:app --host 127.0.0.1 --port 8000 --reload
) &
BACKEND_PID=$!

echo "Starting TwinForge 3D Frontend (Vite) on http://127.0.0.1:5173 ..."
(
  cd "${FRONTEND_DIR}"
  exec npm run dev -- --host 127.0.0.1 --port 5173
) &
FRONTEND_PID=$!

echo ""
echo "TwinForge 3D is running:"
echo "  Frontend UI : http://127.0.0.1:5173"
echo "  Backend API : http://127.0.0.1:8000"
echo "  OpenAPI Docs: http://127.0.0.1:8000/docs"
echo ""
echo "Press Ctrl+C to stop both services."

# macOS bash 3.2 compatible monitor: exit cleanly if either service terminates
while kill -0 "${BACKEND_PID}" 2>/dev/null && kill -0 "${FRONTEND_PID}" 2>/dev/null; do
  sleep 1
done
echo "One of the TwinForge 3D services exited; shutting down the other..." >&2
exit 1
