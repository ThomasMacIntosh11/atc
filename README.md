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

## Test version: neural pilot voices

This branch (`real-atc-voices`) swaps the macOS `say` voices for Kokoro, an open-source speech model
that runs on this Mac. Nothing is sent anywhere. It runs on port 8721, so the working game on 8720 is untouched.

- Set up once (about 420 MB, kept in `.venv/` and `neural/models/`, both out of git): `bash neural/setup.sh`
- Play: double-click `Play YYZ ATC.command`, or run `.venv/bin/python server.py` and open http://localhost:8721
- 64 voices: 31 North American, 14 British, and speakers of French, Hindi, Spanish, Portuguese, Italian,
  Japanese and Mandarin reading English, which gives an approximate accent for carriers from those regions.
- Without the setup, the server falls back to the `say` voices.

Real recordings were not used: LiveATC's terms forbid downloading and reusing its audio, and no open
dataset covers Pearson. Kokoro is Apache-2.0; kokoro-onnx is MIT.
