# YYZ ATC

An air traffic control game. Work Tower, Arrival and Ground with your voice: hold fn, speak the instruction, release.

Airports: Toronto Pearson (CYYZ), New York JFK (KJFK), London Heathrow (EGLL) and Vancouver (CYVR). Pick one on the start screen, along with your position and how busy it gets.

## Play (macOS)

Double-click `Play YYZ ATC.command`, or run:

```bash
python3 server.py 8720
```

Then open http://localhost:8720 in Chrome and allow the microphone.

The small local server is needed for three things: Chrome remembers the microphone permission on localhost, it reports the fn key to the page, and it generates pilot voices with the macOS `say` command. Nothing leaves your machine. Pilots sound best with Apple's Enhanced or Premium English voices installed.

## Adding an airport

Toronto is built into `index.html`. Every other airport is one file in `airports/`, made by `tools/mkairport.py` from an OpenStreetMap export (the query is at the top of the script). Add the airport's names, frequencies, runway layouts, arrival fixes and airlines to `META` in that script, run it, and add the airport to `APT_LIST` in `index.html`.

```bash
python3 tools/mkairport.py KJFK path/to/osm.json airports/KJFK.js
```

## Credits

Airport surface data © OpenStreetMap contributors (ODbL). Runway data from OurAirports.
