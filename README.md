# YYZ ATC

An air traffic control game. Work Tower, Arrival and Ground with your voice: hold fn, speak the instruction, release.

Airports: Toronto Pearson (CYYZ), New York JFK (KJFK), London Heathrow (EGLL) and Vancouver (CYVR). Pick one on the start screen, along with your position and how busy it gets.

## Play (macOS)

Double-click `Play YYZ ATC.command`, or run:

```bash
python3 server.py 8720
```

Then open http://localhost:8720 in Chrome and allow the microphone.

The small local server is needed for three things: Chrome remembers the microphone permission on localhost, it reports the fn key to the page, and it generates the pilot voices. Nothing leaves your machine.

### Pilot voices

Pilots speak with Kokoro, an open-source speech model that runs on this Mac. Set it up once
(about 420 MB, kept in `.venv/` and `neural/models/`, both out of git):

```bash
bash neural/setup.sh
```

- 64 voices: 31 North American, 14 British, and speakers of French, Hindi, Spanish, Portuguese, Italian,
  Japanese and Mandarin reading English, which gives an approximate accent for carriers from those regions.
- Without the setup, the server falls back to the macOS `say` voices, which sound best with Apple's
  Enhanced or Premium English voices installed.

## Pilot wording

Pilots do not read from one script. `ai-lines.json` holds about 370 AI-written ways to say the
standard calls and readbacks ("Ground, Air Canada 502, doors closed at gate C32, request push,
Kilo on board"). The game picks one on the spot and fills in the callsign, runway, gate and so
on, so the wording varies from one aircraft to the next but the facts cannot, and nothing waits
for a model. Turn it off with **AI-written pilot wording** on the start screen.

Say **standby** to a pilot to acknowledge the call and come back later. The aircraft waits
quietly and reminds you once if two minutes pass.

Information with nothing to do ("we will line you up after the landing traffic", "number two for
departure", "traffic is a CRJ on a three mile final", "expect a short delay") is not carried out.
The pilot answers "roger", and if it was about a wait, waits quietly as after a standby.

### Fresh lines from Claude (optional)

With an Anthropic API key, the game asks Claude for a new batch of lines when a shift starts and
every few minutes after, so each session sounds different. Readbacks stay instant: the new lines
are templates too, checked by the same rules, and join the ones that ship.

    python3.12 -m venv .venv-ai && .venv-ai/bin/pip install anthropic

Then paste the key into the box on the start screen. It is stored in the macOS Keychain, not in
a file. Setting `ANTHROPIC_API_KEY` before starting the game works too. Each batch is one request
to `claude-opus-5-6` (`ATC_CLAUDE_MODEL` changes the model), and the start screen shows what the
session has cost. The server writes at most one batch every 90 seconds and 20 per run.

`python3 tools/ailines.py` checks every line against the rules (placeholders intact, no
numbers, key words present). `python3 tools/ailines.py write` asks a local Ollama model for
more lines; the models tried so far write less believable radio than the lines that ship.

## Live traffic (optional)

Tick **Live traffic** on the start screen and the aircraft are the real flights around the
airport at that moment, with their real callsigns, types, origins and destinations.

- **Arrivals** appear when a real flight bound for the airport comes into range (on the ILS in
  the Tower positions, near the corner fixes in the Arrival positions).
- **Departures** appear when a real flight leaving from the airport is sitting on its stand with
  the transponder on, which is when crews get ready to push. Without Ground it shows up at the
  runway a taxi later.
- From then on the aircraft is yours; it no longer follows the real one.
- Lighter traffic settings take a fixed share of the real flights: about 20% on Very light,
  35% Light, 55% Moderate, 80% Busy and all of them on Very busy.
- A quiet airport stays quiet (Heathrow at 3 am has next to nothing). If the feed cannot be
  reached the game says so and uses simulated traffic.

It needs internet but no account or key. The game's own server (`live_server.py`) asks for the
aircraft within 60 NM of the airport about every 10 seconds and looks each callsign's route up
once, keeping it in `live-routes.json`. Positions come from [adsb.fi](https://adsb.fi/)'s open
data API, which is for personal, non-commercial use and must be credited (the game does, on the
start screen and on the surface display); adsb.lol is the fallback. Routes come from the VRS
standing data published by adsb.lol (ODbL).

## Adding an airport

Toronto is built into `index.html`. Every other airport is one file in `airports/`, made by `tools/mkairport.py` from an OpenStreetMap export (the query is at the top of the script). Add the airport's names, frequencies, runway layouts, arrival fixes and airlines to `META` in that script, run it, and add the airport to `APT_LIST` in `index.html`.

```bash
python3 tools/mkairport.py KJFK path/to/osm.json airports/KJFK.js
```

## Credits

Airport surface data © OpenStreetMap contributors (ODbL). Runway data from OurAirports.
Live traffic: aircraft positions from [adsb.fi](https://adsb.fi/) open data (personal, non-commercial use),
with adsb.lol (ODbL) as the fallback; routes from the VRS standing data published by adsb.lol (ODbL).

Real recordings were not used: LiveATC's terms forbid downloading and reusing its audio, and no open
dataset covers Pearson. Kokoro is Apache-2.0; kokoro-onnx is MIT.
