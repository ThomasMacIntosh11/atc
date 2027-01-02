#!/bin/bash
# Double-click to play. Serves the game on localhost (so Chrome remembers the microphone
# permission), watches the fn key for push-to-talk and runs the pilot voices.
cd "$(dirname "$0")"
PORT=8720
[ "$(basename "$PWD")" = test-version ] && PORT=8721   # the sandbox copy runs beside the game
PY=python3
[ -x .venv/bin/python ] && PY=.venv/bin/python   # the neural voices need this Python (see neural/setup.sh)
(sleep 3; open -a "Google Chrome" "http://localhost:$PORT" 2>/dev/null || open "http://localhost:$PORT") &
"$PY" server.py $PORT
