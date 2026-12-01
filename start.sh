#!/usr/bin/env bash
# VisionAI one-click start for macOS / Linux.
set -e
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Install Python 3.11+ first (https://www.python.org/downloads/)"; exit 1; }
command -v ffmpeg >/dev/null || { echo "Install ffmpeg first (macOS: brew install ffmpeg, Ubuntu: sudo apt install ffmpeg)"; exit 1; }
if [ ! -x .venv/bin/python ]; then
  echo "Setting up VisionAI for the first time..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -e .
fi
echo "Starting VisionAI at http://localhost:12000 (Ctrl+C to stop)"
( sleep 3; (command -v open >/dev/null && open http://localhost:12000) || (command -v xdg-open >/dev/null && xdg-open http://localhost:12000) || true ) &
exec .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 12000
