#!/bin/bash
# Double-click to play. Serves the game on localhost (so Chrome remembers the microphone
# permission) and watches the fn key for push-to-talk.
cd "$(dirname "$0")"
PORT=8720
(sleep 1; open -a "Google Chrome" "http://localhost:$PORT" 2>/dev/null || open "http://localhost:$PORT") &
python3 server.py $PORT
