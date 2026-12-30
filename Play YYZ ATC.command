#!/bin/bash
# TEST VERSION (neural pilot voices). Double-click to play. Uses port 8721, so the working game
# on port 8720 is untouched and both can run at once.
cd "$(dirname "$0")"
PORT=8721
PY=python3
[ -x .venv/bin/python ] && PY=.venv/bin/python   # the neural voices need this Python (see neural/setup.sh)
(sleep 3; open -a "Google Chrome" "http://localhost:$PORT" 2>/dev/null || open "http://localhost:$PORT") &
"$PY" server.py $PORT
