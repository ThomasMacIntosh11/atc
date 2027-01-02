#!/usr/bin/env python3
"""Fresh pilot wording from Claude, for one shift.

Run by ai_server.py with the Python that has the `anthropic` package (.venv-ai). Reads a small
JSON request on stdin, asks Claude for new ways to say every standard call and readback, keeps
only the lines that pass the rule book in ailines.py, and prints JSON on stdout.

The API key comes from the ANTHROPIC_API_KEY environment variable and is never printed.

    echo '{"apt":"Toronto Pearson","n":5}' | .venv-ai/bin/python tools/ailive.py
    .venv-ai/bin/python tools/ailive.py --prompt      show what would be sent, without calling Claude
"""
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ailines  # noqa: E402  the rule book

MODEL = os.environ.get('ATC_CLAUDE_MODEL', 'claude-opus-5-6')
EFFORT = os.environ.get('ATC_CLAUDE_EFFORT', 'medium')
# dollars per million tokens (input, output)
PRICE = {'claude-opus-5-6': (4, 20), 'claude-opus-5-5': (4, 20), 'claude-opus-5': (5, 25), 'claude-opus-4-8': (5, 25),
         'claude-sonnet-5-6': (2, 10), 'claude-sonnet-5-5': (2, 10), 'claude-sonnet-5': (2, 10),
         'claude-haiku-5-5': (0.1, 0.5), 'claude-fable-5-2': (8, 40)}
# models that take the server-side refusal fallback
FALLBACK_OK = {'claude-fable-5-2', 'claude-fable-5-1', 'claude-opus-5-6', 'claude-opus-5-5', 'claude-opus-5',
               'claude-sonnet-5-6', 'claude-sonnet-5-5'}
SKIP = {'frame'}        # only a handful of patterns exist, and they ship with the game

CREWS = ['a laconic veteran who drops every word that can be dropped',
         'a talkative first officer who is enjoying the day',
         'a by-the-book training captain who says everything in full',
         'a tired crew on the last leg of a long duty day',
         'a cheerful regional crew who fly this airport six times a day',
         'a long-haul crew who have not been to this airport in a year',
         'a crew whose first language is not English and who speak a little formally',
         'a dry, understated captain',
         'a brisk crew in a hurry to make their slot',
         'a relaxed freight crew']

SYSTEM = """You are an airline captain with twenty years on the radio. You are helping an air traffic control simulator sound like a real frequency by writing the pilots' side of it.

The simulator has a fixed set of transmissions: calls a pilot makes to the controller, readbacks of an instruction, and short remarks a pilot sometimes adds. Real pilots say each of these in many slightly different ways: a different word order, a word dropped, "we're" or "we are", "request" or "requesting" or "looking for", "with you", "checking in", "clear of" or "off" or "vacated", the station name first or left out. Your job is to write fresh wording for today's shift, so that a player who has heard yesterday's lines hears new ones today.

Each line is a template. The simulator fills the {placeholders} with the real callsign, runway, gate and so on, and a voice reads the result aloud. A computer checks every line and throws away any that break a rule below, so follow them exactly.

Rules for every line
- Copy each {placeholder} exactly as written. Use only the placeholders listed for that transmission, each at most once. The required ones must be in every line.
- Never write a number, runway, gate, taxiway, frequency, airline or station name yourself. Those only come from placeholders.
- Letters, spaces, commas, apostrophes and hyphens only. No digits, full stops, question marks, quotes or brackets.
- Every line must be something you could really hear on an airline frequency. If unsure, stay closer to the standard wording. Never word salad, never something only a simulator would say.
- Never use: over, out, roger that, copy that, please, sir, unable, negative, go around.
- Nothing about the time of day, the weather (beyond bumps or a smooth ride in a remark), fuel, faults or emergencies. The simulator does not model them.
- Do not repeat a line shown as already in use, and do not repeat yourself.

Calls (kind: call)
- Same call, same request, same facts as the standard wording. Add nothing new. No greetings and no thanks, except a short goodbye in the two "switching to" calls.
- {to} is the station being called and {cs} is the aircraft's own callsign.
- Write "runway {rwy}" and "gate {gate}", never the placeholder alone: the voice needs the word.
- At most the number of extra words given for that call, compared with the standard wording.
- Every call must contain its key words, shown as "must say".

Readbacks (kind: rb)
- The key part of the instruction read back. Same meaning, key words kept, very short.
- Do not write the callsign: it is added separately. No thanks and no remarks.
- Examples for "cleared for takeoff runway {rwy}": "runway {rwy}, cleared for takeoff", "cleared takeoff {rwy}", "we're cleared for takeoff, runway {rwy}". Not "takeoff runway {rwy} cleared" and not "clear to takeoff".

Remarks (kind: rmk)
- A few human words tacked on the end of a call: a passing comment to the controller, never a new request and never a report the controller would have to act on.
- One to nine words, lower case, no commas and no punctuation at all, no placeholders.
- Casual, the way people actually talk on the radio: "appreciate the help", "long day for everybody", "nice work out there".

Answer with one JSON object and nothing else: each key is a transmission name and each value is an array of new lines for it."""


def brief(key, sp, have):
    if sp['kind'] == 'rmk':
        s = '%s (rmk)\n  when: %s\n  examples: %s' % (key, sp['when'], sp['base'])
    else:
        base_n = len(re.sub(r'\{[a-z]+\}', ' ', sp['base']).replace(',', ' ').split())
        opt = [x for x in sp['slots'] if x not in sp['need']]
        s = '%s (%s)\n  when: %s\n  standard: %s' % (key, sp['kind'], sp['when'], sp['base'])
        s += '\n  required: ' + (' '.join('{%s}' % x for x in sp['need']) or 'none')
        if opt:
            s += '\n  optional: ' + ' '.join('{%s}' % x for x in opt)
        if sp['must']:
            s += '\n  must say: ' + ' and '.join('"' + m.replace('|', '" or "') + '"' for m in sp['must'])
        s += '\n  at most %d words besides the placeholders' % (base_n + sp['extra'])
    if have:
        s += '\n  already in use: ' + ' | '.join(have)
    return s


def build(req):
    shipped, _ = ailines.load()
    seen = req.get('have') or {}
    n = max(2, min(8, int(req.get('n', 5))))
    keys = [k for k in ailines.S if k not in SKIP]
    have = {}
    for k in keys:
        recent = [x for x in seen.get(k, []) if isinstance(x, str)][-6:]
        pool = shipped.get(k, [])
        have[k] = random.sample(pool, min(6, len(pool))) + recent
    crews = random.sample(CREWS, 3)
    user = ('Airport: %s.\nOn frequency today, among others: %s. Let some of the lines sound like them, and keep the rest plain.\n\n'
            'Write %d new lines for each of these %d transmissions.\n\n' % (str(req.get('apt') or 'a large international airport')[:80], '; '.join(crews), n, len(keys)))
    user += '\n\n'.join(brief(k, ailines.S[k], have[k]) for k in keys)
    return keys, n, user


def main():
    try:
        req = json.loads(sys.stdin.read() or '{}') if '--prompt' not in sys.argv else {}
    except ValueError:
        req = {}
    keys, n, user = build(req)
    if '--prompt' in sys.argv:
        print(SYSTEM + '\n\n=====\n\n' + user)
        return
    import anthropic
    client = anthropic.Anthropic().with_options(timeout=240.0, max_retries=1)
    args = dict(model=MODEL, max_tokens=16000, system=SYSTEM, output_config={'effort': EFFORT},
                messages=[{'role': 'user', 'content': user}])
    try:
        if MODEL in FALLBACK_OK:
            # if a safety filter ever declines, the API re-runs the request on its default fallback model
            resp = client.beta.messages.create(betas=['server-side-fallback-2026-07-01'], fallbacks='default', **args)
        else:
            resp = client.messages.create(**args)
    except anthropic.AuthenticationError:
        return out(error='key', msg='Anthropic did not accept the API key.')
    except anthropic.PermissionDeniedError as e:
        return out(error='denied', msg='The API key is not allowed to use %s. %s' % (MODEL, str(getattr(e, 'message', ''))[:160]))
    except anthropic.RateLimitError:
        return out(error='rate', msg='Anthropic is rate-limiting this key. It will try again later.')
    except anthropic.BadRequestError as e:
        return out(error='request', msg=str(getattr(e, 'message', e))[:240])
    except anthropic.APIStatusError as e:
        return out(error='api', msg='Anthropic returned an error (%s).' % e.status_code)
    except anthropic.APIConnectionError:
        return out(error='net', msg='Could not reach Anthropic. Check the internet connection.')
    usage = dict(input=getattr(resp.usage, 'input_tokens', 0) or 0, output=getattr(resp.usage, 'output_tokens', 0) or 0)
    pin, pout = PRICE.get(resp.model, PRICE.get(MODEL, (0, 0)))
    cost = round((usage['input'] * pin + usage['output'] * pout) / 1e6, 4)
    if resp.stop_reason == 'refusal':
        return out(error='refused', msg='Claude declined to write the lines.', usage=usage, cost=cost)
    text = ''.join(b.text for b in resp.content if b.type == 'text')
    try:
        raw = json.loads(text[text.index('{'):text.rindex('}') + 1])
    except ValueError:
        return out(error='format', msg='The answer could not be read (%s).' % resp.stop_reason, usage=usage, cost=cost)
    shipped, _ = ailines.load()
    lines, asked = {}, 0
    for k in keys:
        arr = raw.get(k) if isinstance(raw, dict) else None
        if not isinstance(arr, list):
            continue
        seen = {x.lower() for x in shipped.get(k, [])} | {ailines.S[k]['base'].lower()}
        for x in arr[:12]:
            asked += 1
            t = ailines.check(k, x)
            if t and t.lower() not in seen:
                seen.add(t.lower())
                lines.setdefault(k, []).append(t)
    out(lines=lines, asked=asked, kept=sum(map(len, lines.values())), usage=usage, cost=cost, model=resp.model)


def out(**k):
    print(json.dumps(k))


if __name__ == '__main__':
    main()
