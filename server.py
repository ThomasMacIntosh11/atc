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
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8720
ROOT = os.path.dirname(os.path.abspath(__file__))
# optional: fresh pilot wording from Claude. Loaded by its path, so it is found however the server is started.
_spec = importlib.util.spec_from_file_location('ai_server', os.path.join(ROOT, 'ai_server.py'))
ai_server = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ai_server)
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
        if self.path.split('?')[0] == '/fn':
            return self.stream()
        if self.path.split('?')[0] == '/voices':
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
            if voice not in VOICE_NAMES or not text:
                return self.reply(400, 'text/plain')
            wav = synth(voice, rate, text)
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
    print('YYZ ATC on http://localhost:%d  (fn key watcher: %s)' % (PORT, 'on' if FN_OK else 'unavailable'), flush=True)
    Server(('127.0.0.1', PORT), Handler).serve_forever()
