# YYZ ATC

An air traffic control game set at Toronto Pearson (CYYZ). Work Tower, Arrival and Ground with your voice: hold fn, speak the instruction, release.

## Play (macOS)

Double-click `Play YYZ ATC.command`, or run:

```bash
python3 server.py 8720
```

Then open http://localhost:8720 in Chrome and allow the microphone.

The small local server is needed for three things: Chrome remembers the microphone permission on localhost, it reports the fn key to the page, and it generates pilot voices with the macOS `say` command. Nothing leaves your machine. Pilots sound best with Apple's Enhanced or Premium English voices installed.

## Credits

Airport surface data © OpenStreetMap contributors (ODbL). Runway data from OurAirports.
