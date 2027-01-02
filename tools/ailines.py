#!/usr/bin/env python3
"""AI-written pilot wording for the ATC game.

ai-lines.json holds many ways for a pilot to say each standard call and readback. The game
picks one on the spot, so nothing ever waits for a model, and fills the {placeholders} with
the real callsign, runway, gate and so on: the wording varies, the facts cannot.

This file is the rule book for those lines. Every line must pass check() before it is used:
placeholders intact, no numbers, the key words present, nothing a pilot would not say.

    python3 tools/ailines.py             check ai-lines.json and count the lines
    python3 tools/ailines.py write       have a local AI model (Ollama) add more lines
    python3 tools/ailines.py try push    show what the local model writes for one call, without saving

The lines that ship with the game were written by Claude. The local models tried so far
(qwen3 8b, gpt-oss 20b) write noticeably less believable radio, so "write" is opt-in.
"""
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BANK_FILE = os.path.join(ROOT, 'ai-lines.json')
OLLAMA = os.environ.get('ATC_AI_URL', 'http://127.0.0.1:11434')
MODEL = os.environ.get('ATC_AI_MODEL', '')      # empty = best one installed
PREFER = ['gpt-oss', 'qwen3', 'llama3', 'gemma3', 'mistral', 'phi4', 'qwen2.5', 'llama']
VERSION = 1
KEEP = 18
BATCH = 8              # lines asked for in one request

# kind: call = a pilot calling the controller, rb = one instruction read back,
#       rmk = a short remark tacked on the end, frame = how a readback and the callsign go together.
# must: every one of these must be in the line, so the meaning cannot drift.
S = {}


def _s(key, kind, base, when, slots='', need='', must=(), n=KEEP, extra=7):
    S[key] = dict(kind=kind, base=base, when=when, slots=slots.split(), need=need.split(), must=list(must), n=n, extra=extra)


_s('push', 'call', '{to}, {cs}, gate {gate} with {atis}, request push',
   'At the gate, doors closed, first call to Ground asking for pushback. {atis} is the letter of the weather broadcast the crew has.',
   'to cs gate atis', 'cs gate', ['push'])
_s('pushdone', 'call', '{to}, {cs}, push complete, request taxi',
   'Pushback is finished, engines running, asking Ground for taxi.', 'to cs', 'cs', ['taxi'])
_s('ready', 'call', '{to}, {cs}, holding short runway {rwy}, ready for departure',
   'At the runway holding point, telling Tower they are ready to go.', 'to cs rwy', 'cs rwy', ['ready'])
_s('cross', 'call', '{cs}, holding short runway {rwy}, request crossing',
   'Taxiing, stopped at a runway that is in the way, asking to cross it.', 'cs rwy', 'cs rwy', ['cross'])
_s('late', 'call', '{to}, {cs}, still holding short runway {rwy}',
   'Has been waiting at the runway a long time and is politely reminding Tower.', 'to cs rwy', 'cs rwy', ['hold|wait'])
_s('waitpush', 'call', '{to}, {cs}, still waiting for push',
   'Asked for pushback minutes ago, heard nothing, reminding Ground.', 'to cs', 'cs', ['push'])
_s('waittaxi', 'call', '{to}, {cs}, still waiting for taxi',
   'Pushed back, asked for taxi minutes ago, heard nothing, reminding Ground.', 'to cs', 'cs', ['taxi'])
_s('clear', 'call', '{to}, {cs}, clear of runway {rwy}, request taxi to gate {gate}',
   'Just landed and turned off the runway, first call to Ground asking for taxi to the gate.', 'to cs rwy gate', 'cs rwy gate', ['clear|off|vacated', 'gate'])
_s('clearon', 'call', '{to}, {cs}, clear of runway {rwy} on {twy}, request taxi to gate {gate}',
   'Just landed and turned off the runway onto taxiway {twy}, first call to Ground asking for taxi to the gate.', 'to cs rwy twy gate', 'cs rwy twy gate', ['clear|off|vacated', 'gate'])
_s('clearg', 'call', '{to}, {cs}, clear of runway {rwy}, request Ground',
   'Just landed and turned off the runway, telling Tower and asking to switch to the Ground frequency.', 'to cs rwy', 'cs rwy', ['clear|off|vacated', 'ground'])
_s('final', 'call', '{to}, {cs}, {n} mile final runway {rwy}',
   'On final approach, {n} miles out, has not been cleared to land yet and is prompting Tower.', 'to cs n rwy', 'cs n rwy', ['final'])
_s('ils', 'call', '{to}, {cs}, ILS runway {rwy}',
   'First call to Tower, established on the ILS approach.', 'to cs rwy', 'to cs rwy', ['ILS|localizer|established|approach'])
_s('checkin', 'call', '{to}, {cs}, level {alt}, information {atis}',
   'First call to Approach, level at an altitude. {atis} is the letter of the weather broadcast the crew has.', 'to cs alt atis', 'to cs alt atis', ['information|with'])
_s('dep', 'call', '{to}, {cs}, through {alt}, request Departure',
   'Just took off, climbing, asking Tower to be switched to the Departure frequency.', 'to cs alt', 'cs', ['departure'])
_s('swg', 'call', '{cs}, switching to Ground {fq}',
   'Landed, telling Tower they are changing to the Ground frequency and signing off. A short goodbye is fine here.', 'cs fq', 'cs', ['ground'], extra=5)
_s('swd', 'call', '{cs}, switching to Departure {fq}',
   'Airborne, telling Tower they are changing to the Departure frequency and signing off. A short goodbye is fine here.', 'cs fq', 'cs', ['departure'], extra=5)

_s('r_land', 'rb', 'cleared to land runway {rwy}', 'Reading back a landing clearance.', 'rwy', 'rwy', ['cleared', 'land'], extra=3)
_s('r_to', 'rb', 'cleared for takeoff runway {rwy}', 'Reading back a takeoff clearance.', 'rwy', 'rwy', ['cleared', 'take'], extra=3)
_s('r_luaw', 'rb', 'lining up and waiting runway {rwy}', 'Reading back "line up and wait".', 'rwy', 'rwy', ['lin(e|ing) up', 'wait'], extra=3)
_s('r_ils', 'rb', 'cleared ILS runway {rwy} approach', 'Reading back an ILS approach clearance.', 'rwy', 'rwy', ['cleared', 'ILS'], extra=3)
_s('r_hdg', 'rb', 'heading {hdg}', 'Reading back a new heading to fly.', 'hdg', 'hdg', ['heading'], extra=3)
_s('r_hdgl', 'rb', 'left heading {hdg}', 'Reading back a left turn to a new heading.', 'hdg', 'hdg', ['left'], extra=3)
_s('r_hdgr', 'rb', 'right heading {hdg}', 'Reading back a right turn to a new heading.', 'hdg', 'hdg', ['right'], extra=3)
_s('r_climb', 'rb', 'climb {alt}', 'Reading back a climb to a new altitude.', 'alt', 'alt', ['climb|up to'], extra=3)
_s('r_desc', 'rb', 'descend {alt}', 'Reading back a descent to a new altitude.', 'alt', 'alt', ['descend|down to'], extra=3)
_s('r_spd', 'rb', 'speed {spd}', 'Reading back a new speed in knots.', 'spd', 'spd', ['speed|knots|slow|back to'], extra=3)
_s('r_push', 'rb', 'pushback approved', 'Reading back approval to push back from the gate.', '', '', ['push'], extra=4)
_s('r_cross', 'rb', 'crossing runway {rwy}', 'Reading back a clearance to taxi across a runway.', 'rwy', 'rwy', ['cross'], extra=3)
_s('r_hold', 'rb', 'holding position', 'Reading back an instruction to stop and hold position while taxiing.', '', '', ['hold|stop'], extra=3)
_s('r_cont', 'rb', 'continuing taxi', 'Reading back an instruction to carry on taxiing after a stop.', '', '', ['taxi|continu'], extra=3)
_s('r_gnd', 'rb', 'Ground {fq}', 'Reading back "contact Ground" with the frequency, after landing.', 'fq', 'fq', ['ground'], extra=3)
_s('r_depf', 'rb', 'Departure {fq}, good day', 'Reading back "contact Departure" with the frequency, after takeoff. A short goodbye is fine here.', 'fq', 'fq', ['departure'], extra=4)
_s('r_exp', 'rb', 'expecting runway {rwy}', 'Reading back which runway to expect.', 'rwy', 'rwy', ['expect'], extra=3)
_s('r_ack', 'rb', 'roger', 'The controller passed on information with nothing to do. A one or two word acknowledgement.', '', '', ['roger|copy|copied|understood|got it|wilco'], extra=2)
_s('r_ackw', 'rb', 'roger, standing by', 'The controller said what will happen later, or that there is a wait. Acknowledging, will wait for the next call.', '', '', ['roger|copy|copied|understood|okay|alright|wilco'], extra=4)
_s('r_ackt', 'rb', 'looking for traffic', 'Airborne, the controller pointed out other traffic. Acknowledging.', '', '', ['traffic|looking|sight'], extra=3)
_s('r_stby', 'rb', 'standing by', 'The controller said "standby". Acknowledging, will wait to be called back.', '', '', ['stand'], extra=3)

_s('frame', 'frame', '{rb}, {cs}',
   'How a pilot wraps a readback with the callsign. {rb} is the instruction read back, {cs} the callsign. Most pilots put the callsign last, some first, some add one small word such as okay or roger.',
   'rb cs', 'rb cs', [], extra=2)

RMK = dict(
    m_push=('asking for pushback', 'ready when you are | no rush | we are running a little behind if you can help'),
    m_taxi=('asking for taxi after pushback', 'whenever you can | no rush | both engines turning'),
    m_ready=('ready for departure at the runway', 'ready to go | we can take an immediate | whenever you are ready'),
    m_clear=('just landed and clear of the runway', 'braking action was good | nice to be on the ground | bit of a bump on short final'),
    m_final=('on final approach or checking in with Tower', 'smooth ride down | light chop on the approach | runway in sight'),
    m_level=('checking in with Approach in the descent', 'smooth ride so far | light chop in the descent | looking for lower when you can'),
    m_wait=('reminding the controller after a long wait', 'any idea how long | just making sure you have not forgotten us | we are burning fuel here'),
    m_bye=('signing off when changing frequency', 'good day | see ya | have a good one | thanks for the help'),
    m_thanks=('thanking the controller at the end of a readback', 'thanks | thank you | appreciate it | much obliged'),
    m_rland=('after reading back a landing clearance', 'runway in sight | bit bumpy out here'),
    m_rto=('after reading back a takeoff clearance', 'rolling | here we go | thanks for the quick turn'),
    m_rtaxi=('after reading back a taxi or pushback instruction', 'thanks for the help | we will take it easy | nice and slow'),
)
for _k, (_w, _b) in RMK.items():
    _s(_k, 'rmk', _b, 'A short remark a pilot adds ' + _w + '.', '', '', [], extra=0)

BAN = re.compile(r'\b(over and out|roger that|copy that|ten four|breaker|mayday|pan pan|emergency|fuel emergency|minimum fuel|'
                 r'morning|afternoon|evening|tonight|night|snow|rain|fog|storm|ice|icing|thunder|windshear|wind shear|go around|going around|unable|negative)\b', re.I)
GREET = re.compile(r'\b(good day|hello|hi there|howdy|g day|greetings)\b', re.I)
FRAME_OK = {'okay', 'alright', 'roger', 'uh', 'and', 'wilco', 'for'}
OK_CHARS = re.compile(r"^[A-Za-z ,'{}-]+$")

COMMON = """- Copy each {placeholder} exactly as written. Use only the placeholders listed, each at most once. Required ones must be in every line.
- Never write a number, runway, gate, taxiway, frequency or station name yourself. Those only come from placeholders.
- Commas are the only punctuation. No full stops, question marks, quotes or brackets.
- Never use: over, out, roger that, copy that, please, sir.
- Every line must be something you could really hear on an airline frequency. If unsure, stay closer to the standard wording."""

RULES = {
    'call': """You are an airline captain with twenty years on the radio, helping make an air traffic control simulator sound real.
Pilots make the same standard call in slightly different ways: a different word order, a word dropped, "we're" or "we are", "request" or "requesting" or "ready for" or "looking for", "with you", "checking in", "clear of" or "off" or "vacated", the station name first or left out.
You get one standard call. Write other ways a real airline pilot would make exactly the same call.

Rules:
- Same call, same request, same facts. Add nothing new. No greetings, no thanks, no time of day, no weather.
- {to} is the station being called and {cs} is the aircraft's own callsign. Say "runway {rwy}" and "gate {gate}", never the placeholder alone.
""" + COMMON + """

Example. Standard call: {to}, {cs}, holding short runway {rwy}, ready for departure
Good lines:
{to}, {cs}, ready at runway {rwy}
{cs}, holding short of runway {rwy}, ready to go
{to}, {cs} is ready, runway {rwy}
and {to}, {cs}, we're ready for departure, runway {rwy}
{to}, {cs}, short of runway {rwy}, ready in sequence
{cs}, ready for takeoff, runway {rwy}
Bad lines:
{cs} at holding short runway {rwy} ready to leave   (nobody says this)
runway {rwy} ready {cs} departure {to}   (word salad)
{to}, {cs}, holding short runway {rwy}, ready for an immediate   (adds something new)""",
    'rb': """You are an airline captain with twenty years on the radio, helping make an air traffic control simulator sound real.
A controller gives an instruction and the pilot reads the key part back. Pilots read the same instruction back in slightly different ways: the runway first or last, a word dropped, "we're cleared", "okay", "down to", "up to", "on the heading".
You get one standard readback. Write other ways a real airline pilot would read back exactly the same instruction.

Rules:
- Same instruction, same meaning, and keep the key words so the readback is still correct. Very short.
- Do not write the callsign. It is added separately. No thanks, no remarks.
""" + COMMON + """

Example. Standard readback: cleared for takeoff runway {rwy}
Good lines:
cleared for takeoff, runway {rwy}
runway {rwy}, cleared for takeoff
cleared for takeoff {rwy}
we're cleared for takeoff, runway {rwy}
{rwy}, cleared for takeoff
cleared takeoff runway {rwy}
Bad lines:
takeoff runway {rwy} cleared   (nobody says this)
runway {rwy} takeoff clearance   (not a readback)
clear to takeoff {rwy}   (wrong word: it is "cleared")""",
    'rmk': """You are an airline captain with twenty years on the radio, helping make an air traffic control simulator sound real.
Now and then a pilot adds a few human words to the end of a call. You get the situation and some examples separated by |. Write more remarks of the same kind, as a pilot would really say them to a controller.

Rules:
- Two to eight words each. Lower case. No punctuation at all.
- A passing comment to the controller. Never a new request and never a report the controller would have to act on.
- No numbers, names, runways or gates. No time of day. No weather beyond bumps or a smooth ride. Nothing about emergencies, fuel or faults.
- Casual and friendly, the way people actually talk: "appreciate the help", "long day for everybody", "nice work out there".
- Not a description of the flight written from outside. Every remark different.""",
    'frame': """Airline pilots wrap a readback with their callsign in a few different ways. {rb} stands for the instruction being read back and {cs} for the callsign.

Rules:
- Every line has {rb} exactly once and {cs} exactly once, with a comma between them.
- At most two other words, and only from: okay, alright, roger, uh, and, wilco, for.
- Most lines put {cs} last. Some put it first.

Good lines:
{rb}, {cs}
{cs}, {rb}
okay, {rb}, {cs}
roger, {rb}, {cs}
and {rb}, {cs}
{rb} for {cs}
alright, {rb}, {cs}""",
}


def check(key, line):
    """Return the cleaned line if it may be used for this transmission, else None."""
    sp = S.get(key)
    if not sp or not isinstance(line, str):
        return None
    t = re.sub(r'\s+', ' ', line.replace('\u2019', "'").replace('.', ' ').replace('!', ' ').replace('?', ' ')).strip(' ,')
    t = re.sub(r'\s+,', ',', t)
    if not t or len(t) > 150 or not OK_CHARS.match(t) or BAN.search(t):
        return None
    found = re.findall(r'\{([^{}]*)\}', t)
    if '{' in re.sub(r'\{[a-z]+\}', '', t) or '}' in re.sub(r'\{[a-z]+\}', '', t):
        return None
    if len(found) != len(set(found)) or any(f not in sp['slots'] for f in found) or any(n not in found for n in sp['need']):
        return None
    plain = re.sub(r'\{[a-z]+\}', ' ', t)
    words = plain.replace(',', ' ').split()
    if sp['kind'] == 'rmk':
        if ',' in t or not 1 <= len(words) <= 9 or GREET.search(t) and key != 'm_bye':
            return None
        return t.lower()
    base_words = re.sub(r'\{[a-z]+\}', ' ', sp['base']).replace(',', ' ').split()
    if len(words) > len(base_words) + sp['extra']:
        return None
    if sp['kind'] == 'call' and key not in ('swg', 'swd') and GREET.search(t):
        return None
    if sp['kind'] == 'rb' and (key != 'r_depf' and GREET.search(t) or re.search(r'\bthank', t, re.I)):
        return None
    if sp['kind'] == 'frame' and (len(words) > 2 or any(w.lower() not in FRAME_OK for w in words) or ',' not in t and ' for ' not in t):
        return None
    for m in sp['must']:
        if not re.search(r'\b(?:' + m + r')', plain, re.I):
            return None
    for a, b in (('rwy', 'runway'), ('gate', 'gate')):      # "runway {rwy}", "gate {gate}": the game's voice needs the word
        if a in found and sp['kind'] != 'rb' and not re.search(r'\b' + b + r'\s+\{' + a + r'\}', t, re.I):
            return None
    return t


def ask(model, key, have, n=BATCH, timeout=180):
    """Ask the model for n more lines for one transmission. Returns the lines that pass the check."""
    sp = S[key]
    if sp['kind'] == 'rmk':
        user = 'Situation: ' + sp['when'] + '\nExamples: ' + sp['base']
    elif sp['kind'] == 'frame':
        user = 'Standard pattern: ' + sp['base']
    else:
        opt = [s for s in sp['slots'] if s not in sp['need']]
        user = ('Situation: ' + sp['when'] + '\nStandard ' + ('call' if sp['kind'] == 'call' else 'readback') + ': ' + sp['base']
                + '\nRequired placeholders: ' + (' '.join('{%s}' % s for s in sp['need']) or 'none')
                + ('\nOptional placeholders: ' + ' '.join('{%s}' % s for s in opt) if opt else ''))
    if have:
        user += '\nAlready written, do not repeat these:\n' + '\n'.join('- ' + h for h in have[-12:])
    user += '\n\nWrite %d more.' % n
    body = dict(model=model, stream=False, think=False,
                messages=[dict(role='system', content=RULES[sp['kind']]), dict(role='user', content=user)],
                format=dict(type='object', properties=dict(lines=dict(type='array', items=dict(type='string'))), required=['lines']),
                options=dict(temperature=0.9, num_predict=2500))
    if model.startswith('gpt-oss'):
        body['think'] = os.environ.get('ATC_AI_THINK', 'medium')
    req = urllib.request.Request(OLLAMA + '/api/chat', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read().decode('utf-8', 'replace'))
    try:
        raw = json.loads(out['message']['content']).get('lines', [])
    except Exception:
        raw = []
    seen = {h.lower() for h in have} | {sp['base'].lower()}
    good = []
    for ln in raw:
        t = check(key, ln)
        if t and t.lower() not in seen:
            seen.add(t.lower())
            good.append(t)
    return good, len(raw)


def pick_model():
    try:
        with urllib.request.urlopen(OLLAMA + '/api/tags', timeout=3) as r:
            names = [m['name'] for m in json.loads(r.read().decode()).get('models', [])]
    except Exception:
        return None
    if MODEL:
        return MODEL if MODEL in names or MODEL + ':latest' in names else None
    for p in PREFER:
        for nm in names:
            if nm.startswith(p):
                return nm
    return names[0] if names else None


def load():
    """Read ai-lines.json. Returns (lines that pass, lines that fail)."""
    good, bad = {k: [] for k in S}, []
    try:
        with open(BANK_FILE, encoding='utf-8') as f:
            d = json.load(f)
    except Exception:
        return good, bad
    for k, arr in (d.get('lines') or {}).items():
        for x in arr:
            t = check(k, x)
            if t and t == x and t not in good[k]:
                good[k].append(t)
            else:
                bad.append((k, x))
    return good, bad


def save(lines, by):
    with open(BANK_FILE, 'w', encoding='utf-8') as f:
        json.dump(dict(version=VERSION, by=by, lines={k: v for k, v in lines.items() if v}), f, indent=1)
        f.write('\n')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'check'
    lines, bad = load()
    if cmd == 'check':
        for k, x in bad:
            print('BAD  %-9s %s' % (k, x))
        print('%d lines for %d of %d calls and readbacks, %d rejected' % (sum(map(len, lines.values())), sum(1 for v in lines.values() if v), len(S), len(bad)))
        missing = [k for k in S if not lines[k]]
        print('nothing yet for: ' + ' '.join(missing) if missing else 'every call and readback has lines')
        sys.exit(1 if bad else 0)
    m = pick_model()
    if not m:
        sys.exit('No local model found. Is Ollama running?')
    if cmd == 'try':
        for k in sys.argv[2:]:
            t0 = time.time()
            good, raw = ask(m, k, lines.get(k, []))
            print('%s  [%s]  %d of %d kept, %.1fs\n  std: %s' % (k, m, len(good), raw, time.time() - t0, S[k]['base']))
            for g in good:
                print('  + ' + g)
    elif cmd == 'write':
        for k in sys.argv[2:] or list(S):
            try:
                good, raw = ask(m, k, lines[k], n=4)
            except Exception as e:
                print('%s: %s' % (k, e))
                continue
            lines[k] += good[:4]
            save(lines, 'Claude, with additions by ' + m)
            print('%-9s +%d' % (k, len(good[:4])))
