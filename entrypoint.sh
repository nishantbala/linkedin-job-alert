#!/usr/bin/env bash
set -euo pipefail

# Start virtual X display for Option B (noVNC human-in-the-loop verification)
Xvfb :99 -screen 0 1280x800x24 &
sleep 1

# Start VNC server on :5900 (localhost only) and noVNC web proxy on :6080
x11vnc -display :99 -forever -shared -nopw -rfbport 5900 -bg
websockify --web=/usr/share/novnc/ 6080 localhost:5900 &

# Single worker to keep Raspberry Pi RAM usage low
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
