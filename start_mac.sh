#!/bin/bash
set -e

cd "$(dirname "$0")"
PROJECT_ROOT="$PWD"
BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
    if [ -n "$FRONTEND_PID" ]; then kill "$FRONTEND_PID" 2>/dev/null || true; fi
    if [ -n "$BACKEND_PID" ]; then kill "$BACKEND_PID" 2>/dev/null || true; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

for dependency in python3 node npm curl; do
    if ! command -v "$dependency" >/dev/null; then
        echo "Votecrest requires $dependency." >&2
        exit 1
    fi
done

if command -v lsof >/dev/null; then
    for port in 8000 3000; do
        if lsof -nP -iTCP:"$port" -sTCP:LISTEN; then
            echo "Port $port is already in use. Stop the previous Votecrest process before starting another." >&2
            exit 1
        fi
    done
fi

echo "Starting the Votecrest backend on http://127.0.0.1:8000"
cd "$PROJECT_ROOT/backend"
if [ ! -x ".venv/bin/python" ]; then
    python3 -m venv .venv
fi
.venv/bin/python -m pip install -q -r requirements.txt
.venv/bin/python start_server.py &
BACKEND_PID=$!

ready=0
for ((attempt=0; attempt<90; attempt++)); do
    if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
        echo "The Votecrest backend exited during startup. Check the error above." >&2
        exit 1
    fi
    if curl -fsS --max-time 1 http://127.0.0.1:8000/api/v1/elections >/dev/null 2>&1; then
        ready=1
        break
    fi
    sleep 1
done
if [ "$ready" -ne 1 ]; then
    echo "The Votecrest backend did not serve elections. Check the startup output above." >&2
    exit 1
fi

cd "$PROJECT_ROOT/frontend"
if [ ! -x "node_modules/.bin/vite" ]; then
    npm install
fi

echo "Starting the Votecrest website on http://localhost:3000"
./node_modules/.bin/vite --strictPort &
FRONTEND_PID=$!

frontend_ready=0
for ((attempt=0; attempt<15; attempt++)); do
    if ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
        echo "The Votecrest frontend exited during startup. Check the error above." >&2
        exit 1
    fi
    if curl -fsS --max-time 1 http://localhost:3000/ >/dev/null 2>&1; then
        frontend_ready=1
        break
    fi
    sleep 1
done
if [ "$frontend_ready" -ne 1 ]; then
    echo "The Votecrest frontend did not respond on port 3000." >&2
    exit 1
fi
if command -v open >/dev/null; then open http://localhost:3000 || true; fi
wait "$FRONTEND_PID"
