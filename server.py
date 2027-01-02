#!/usr/bin/env python3
"""Local server for the YYZ ATC game.

Serves the game on 127.0.0.1 and streams the state of the fn key to the page
(/fn, server-sent events). Browsers never tell a web page about the fn key, so
the page cannot do "hold fn to talk" on its own. This only reads whether fn is
down; it does not see any other key and needs no special permission.
"""
import ctypes
import http.server
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import wave

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8720
ROOT = os.path.dirname(os.path.abspath(__file__))
# optional: fresh pilot wording from Claude. Loaded by its path, so it is found however the server is started.
_spec = importlib.util.spec_from_file_location('ai_server', os.path.join(ROOT, 'ai_server.py'))
ai_server = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ai_server)
# optional: live traffic, the real aircraft around the airport
_spec = importlib.util.spec_from_file_location('live_server', os.path.join(ROOT, 'live_server.py'))
live_server = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(live_server)
FN_MASK = 0x800000  # kCGEventFlagMaskSecondaryFn

try:
    _cg = ctypes.CDLL('/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices')
    _cg.CGEventSourceFlagsState.restype = ctypes.c_uint64
    _cg.CGEventSourceFlagsState.argtypes = [ctypes.c_int32]

    def fn_down():
        # 1 = hardware state, 0 = combined session state
        return bool((_cg.CGEventSourceFlagsState(1) | _cg.CGEventSourceFlagsState(0)) & FN_MASK)
    FN_OK = True
except Exception:  # not macOS, or framework unavailable
    FN_OK = False

    def fn_down():
        return False

# Pilot voices: the macOS `say` command writes each transmission to a WAV file, so the page
# can run it through a radio filter (browser speech cannot be filtered). Stays on this machine.
# Natural-sounding built-in voices. Apple's downloadable Enhanced / Premium voices are used instead when installed.
SAY_PREF = ['Daniel', 'Samantha', 'Karen', 'Rishi', 'Moira', 'Tessa', 'Aman', 'Tara']


def find_voices():
    try:
        out = subprocess.run(['say', '-v', '?'], capture_output=True, timeout=10).stdout.decode('utf-8', 'replace')
    except Exception:
        return []
    std, hq = [], []
    for line in out.splitlines():
        m = re.match(r'^(.*?)\s+(en_[A-Z]{2})\S*\s+#', line)
        if not m:
            continue
        name = m.group(1).strip()
        best = bool(re.search(r'\((Enhanced|Premium)\)', name))
        if not best and name.split(' (')[0] not in SAY_PREF:
            continue
        lst = hq if best else std
        if name not in [v['name'] for v in lst]:
            lst.append({'name': name, 'lang': m.group(2), 'hq': best})
    # one voice per person: keep Premium over Enhanced of the same name
    prem = {v['name'].split(' (')[0] for v in hq if '(Premium)' in v['name']}
    hq = [v for v in hq if '(Premium)' in v['name'] or v['name'].split(' (')[0] not in prem]
    return hq if len(hq) >= 3 else hq + std


VOICES = find_voices()
VOICE_NAMES = {v['name'] for v in VOICES}
say_slots = threading.Semaphore(4)


def synth(voice, rate, text):
    fd, path = tempfile.mkstemp(suffix='.wav')
    os.close(fd)
    try:
        with say_slots:
            r = subprocess.run(['say', '-v', voice, '-r', str(rate), '-o', path, '--data-format=LEI16@22050', '-f', '-'],
                               input=text.encode('utf-8'), capture_output=True, timeout=12)
        if r.returncode != 0:
            return None
        with open(path, 'rb') as f:
            return f.read()
    except Exception:
        return None
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


# ---- Neural pilot voices -----------------------------------------------------------------
# Kokoro, an open-source speech model, runs on this Mac and replaces the `say` voices when it is
# installed (see neural/setup.sh). Nothing is sent anywhere. Without it, the `say` voices are used.
NEURAL_DIR = os.path.join(ROOT, 'neural', 'models')
# The first letter of a Kokoro voice is the speaker's language; a non-English speaker reading
# English text gives an approximate accent, which the page matches to the airline's home region.
ACCENT = {'a': 'en_US', 'b': 'en_GB', 'e': 'en_ES', 'f': 'en_FR', 'h': 'en_IN', 'i': 'en_IT', 'j': 'en_JP', 'p': 'en_PT', 'z': 'en_CN'}
NEURAL_BASE = ['am_michael', 'am_fenrir', 'am_puck', 'am_echo', 'am_eric', 'am_liam', 'am_onyx',
               'af_heart', 'af_bella', 'af_alloy', 'af_aoede', 'af_kore', 'af_nova', 'af_sarah',
               'bm_george', 'bm_fable', 'bm_lewis', 'bm_daniel', 'bf_emma', 'bf_isabella', 'bf_alice', 'bf_lily',
               'ff_siwis', 'hf_alpha', 'hf_beta', 'hm_omega', 'hm_psi', 'ef_dora', 'em_alex', 'pf_dora', 'pm_alex',
               'if_sara', 'im_nicola', 'jf_alpha', 'jm_kumo', 'zm_yunxi', 'zm_yunjian', 'zm_yunyang', 'zf_xiaoxiao']
# Two voices mixed half and half make a new, stable voice, so no two flights need to share one.
NEURAL_BLENDS = ['am_michael+am_fenrir', 'am_michael+am_puck', 'am_fenrir+am_puck', 'am_michael+am_echo', 'am_michael+am_eric',
                 'am_michael+am_liam', 'am_michael+am_onyx', 'am_fenrir+am_echo', 'am_fenrir+am_eric', 'am_fenrir+am_liam',
                 'am_fenrir+am_onyx', 'am_puck+am_eric', 'am_puck+am_onyx',
                 'af_heart+af_bella', 'af_heart+af_kore', 'af_bella+af_sarah', 'af_nova+af_aoede',
                 'bm_george+bm_fable', 'bm_george+bm_lewis', 'bm_fable+bm_daniel', 'bm_george+bm_daniel', 'bm_lewis+bm_fable',
                 'bf_emma+bf_isabella', 'hm_omega+hm_psi', 'zm_yunxi+zm_yunjian']
neural = {'k': None, 'styles': {}, 'voices': []}
neural_lock = threading.Lock()


def load_neural():
    """Load the model once at start-up. Returns a short status line."""
    model, packs = os.path.join(NEURAL_DIR, 'kokoro-v1.0.onnx'), os.path.join(NEURAL_DIR, 'voices-v1.0.bin')
    if not (os.path.isfile(model) and os.path.isfile(packs)):
        return 'not installed (run neural/setup.sh)'
    try:
        from kokoro_onnx import Kokoro
        k = Kokoro(model, packs)
        have = set(k.get_voices())
        for name in NEURAL_BASE + NEURAL_BLENDS:
            parts = name.split('+')
            if not all(p in have for p in parts):
                continue
            neural['styles'][name] = sum(k.get_voice_style(p) for p in parts) / len(parts)
            neural['voices'].append({'name': name, 'lang': ACCENT.get(name[0], 'en_US'), 'hq': True, 'neural': True,
                                     'sex': 'f' if name[1] == 'f' else 'm'})
        k.create('Radio check.', voice=neural['styles'][neural['voices'][0]['name']], speed=1.2, lang='en-us')  # warm up
        neural['k'] = k
        return '%d voices' % len(neural['voices'])
    except Exception as e:  # wrong Python, missing package, damaged file: fall back to `say`
        neural['k'], neural['voices'] = None, []
        return 'unavailable (%s: %s)' % (type(e).__name__, str(e)[:120])


def synth_neural(voice, rate, text):
    k = neural['k']
    try:
        import numpy as np
        with neural_lock:
            pcm, sr = k.create(text, voice=neural['styles'][voice], speed=max(1.0, min(1.45, rate / 205.0)),
                               lang='en-gb' if voice.startswith('b') else 'en-us')
        pcm = np.asarray(pcm, dtype=np.float32).reshape(-1)
        peak = float(np.abs(pcm).max()) if pcm.size else 0.0
        if peak < 1e-4:
            return None
        out = io.BytesIO()
        with wave.open(out, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(int(sr))
            w.writeframes((pcm / peak * 0.89 * 32767).astype('<i2').tobytes())
        return out.getvalue()
    except Exception:
        return None


cond = threading.Condition()
state = {'down': False, 'seq': 0}


def poll():
    while True:
        cur = fn_down()
        if cur != state['down']:
            with cond:
                state['down'] = cur
                state['seq'] += 1
                cond.notify_all()
            now = time.time()
            if cur:
                state['t'] = now
                print(time.strftime('%H:%M:%S') + ' fn down', flush=True)
            else:
                print(time.strftime('%H:%M:%S') + ' fn up   held %.1fs' % (now - state.get('t', now)), flush=True)
        time.sleep(0.012)


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith('/ai/'):
            return ai_server.handle(self)
        if self.path.startswith('/live/'):
            return live_server.handle(self)
        if self.path.split('?')[0] == '/fn':
            return self.stream()
        if self.path.split('?')[0] == '/voices':
            if neural['k']:
                return self.reply(200, 'application/json', json.dumps(neural['voices']).encode())
            global VOICES, VOICE_NAMES  # re-scan, so newly downloaded voices appear on reload
            VOICES = find_voices() or VOICES
            VOICE_NAMES = {v['name'] for v in VOICES}
            return self.reply(200, 'application/json', json.dumps(VOICES).encode())
        return super().do_GET()

    def reply(self, code, ctype, body=b''):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path.startswith('/ai/'):
            return ai_server.handle(self)
        # the page reports what the speech recogniser heard, so it can be tuned (kept locally only)
        if self.path == '/log':
            body = self.rfile.read(min(int(self.headers.get('Content-Length', '0') or 0), 16384))
            try:
                with open(os.path.join(ROOT, 'voice-log.jsonl'), 'ab') as f:
                    f.write(body.replace(b'\n', b' ') + b'\n')
            except OSError:
                pass
            self.send_response(204)
            self.end_headers()
            return
        if self.path == '/say':
            try:
                q = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length', '0') or 0), 4096)).decode('utf-8'))
                voice, rate = str(q.get('v', '')), max(150, min(380, int(q.get('r', 260))))
                text = re.sub(r'[^A-Za-z0-9 ,.\'?-]', ' ', str(q.get('t', '')))[:400].strip()
            except Exception:
                return self.reply(400, 'text/plain')
            if not text or voice not in (neural['styles'] if neural['k'] else VOICE_NAMES):
                return self.reply(400, 'text/plain')
            wav = synth_neural(voice, rate, text) if neural['k'] else synth(voice, rate, text)
            return self.reply(200, 'audio/wav', wav) if wav else self.reply(500, 'text/plain')
        self.send_error(404)

    def stream(self):
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.end_headers()
        try:
            self.wfile.write(('data: ' + ('hello' if FN_OK else 'nohelper') + '\n\n').encode())
            self.wfile.flush()
            seq = state['seq']
            while True:
                with cond:
                    cond.wait(timeout=8)
                    changed = state['seq'] != seq
                    seq = state['seq']
                    down = state['down']
                self.wfile.write(('data: ' + ('down' if down else 'up') + '\n\n').encode() if changed else b': ping\n\n')
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == '__main__':
    if FN_OK:
        threading.Thread(target=poll, daemon=True).start()
    print('Neural pilot voices: ' + load_neural(), flush=True)
    print('YYZ ATC on http://localhost:%d  (fn key watcher: %s)' % (PORT, 'on' if FN_OK else 'unavailable'), flush=True)
    Server(('127.0.0.1', PORT), Handler).serve_forever()
