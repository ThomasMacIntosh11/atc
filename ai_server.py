"""Live pilot wording: the game can ask Claude for fresh lines each shift (optional).

server.py hands every /ai/... request to this file.

    GET  /ai/status   is it set up, and what has it used so far
    POST /ai/key      save or remove the Anthropic API key (kept in the macOS Keychain, never in a file)
    POST /ai/fresh    ask Claude for a new batch of lines

Claude is called by tools/ailive.py, run with the Python in .venv-ai (the one that has the
`anthropic` package). Every line it writes is checked by tools/ailines.py before the game
sees it. Without a key or the package, the game simply uses the lines in ai-lines.json.

Spending guards: one request at a time, at most one new batch every GAP seconds (a repeat asked
sooner gets the last batch again, free), and at most MAX_BATCHES per run of the server.
"""
import json
import os
import re
import subprocess
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
SERVICE, ACCOUNT = 'yyz-atc-anthropic-key', 'atc'
KEY_RE = re.compile(r'^sk-ant-[A-Za-z0-9_-]{20,400}$')
GAP = 90
MAX_BATCHES = int(os.environ.get('ATC_AI_MAX_BATCHES', '20'))

lock = threading.Lock()
st = {'batches': 0, 'cost': 0.0, 'last': None, 't': 0.0, 'err': '', 'busy': False, 'seen': {}, 'key': None}


def venv_python():
    for p in (os.path.join(ROOT, '.venv-ai'), os.path.join(os.path.dirname(ROOT), '.venv-ai')):
        exe = os.path.join(p, 'bin', 'python')
        if os.path.isfile(exe):
            return exe
    return None


def get_key():
    k = os.environ.get('ANTHROPIC_API_KEY', '').strip()
    if k:
        return k
    # remember a key once found; while there is none, look again every few seconds, so a key saved
    # in the other version of the game (same Keychain entry) is picked up without a restart
    if st['key'] is None or not st['key'] and time.time() - st.get('kt', 0) > 5:
        st['kt'] = time.time()
        try:
            r = subprocess.run(['security', 'find-generic-password', '-a', ACCOUNT, '-s', SERVICE, '-w'], capture_output=True, timeout=10)
            st['key'] = r.stdout.decode('utf-8', 'replace').strip() if r.returncode == 0 else ''
        except Exception:
            st['key'] = ''
    return st['key']


def set_key(k):
    """Save the key in the login Keychain, or remove it when k is empty. Returns an error text or ''."""
    try:
        subprocess.run(['security', 'delete-generic-password', '-a', ACCOUNT, '-s', SERVICE], capture_output=True, timeout=10)
        if k:
            # through stdin, so the key never shows up in the list of running programs
            r = subprocess.run(['security', '-i'], input=('add-generic-password -a %s -s %s -w %s\n' % (ACCOUNT, SERVICE, k)).encode(),
                               capture_output=True, timeout=10)
            chk = subprocess.run(['security', 'find-generic-password', '-a', ACCOUNT, '-s', SERVICE, '-w'], capture_output=True, timeout=10)
            if r.returncode != 0 or chk.stdout.decode('utf-8', 'replace').strip() != k:
                st['key'] = k       # still usable until the game is closed
                return 'The Keychain would not store the key, so it will be forgotten when the game closes.'
    except Exception:
        st['key'] = k
        return 'The Keychain could not be reached, so the key will be forgotten when the game closes.'
    st['key'] = k
    st['err'] = ''
    return ''


def status():
    return {'sdk': bool(venv_python()), 'key': bool(get_key()), 'batches': st['batches'], 'left': max(0, MAX_BATCHES - st['batches']),
            'cost': round(st['cost'], 4), 'err': st['err'], 'busy': st['busy'],
            'model': os.environ.get('ATC_CLAUDE_MODEL', 'claude-opus-5-6')}


def fresh(apt):
    py, key = venv_python(), get_key()
    if not py:
        return {'error': 'sdk', 'msg': 'The anthropic package is not installed (.venv-ai).'}
    if not key:
        return {'error': 'nokey', 'msg': 'No API key saved.'}
    if not lock.acquire(blocking=False):
        return {'error': 'busy', 'msg': 'A batch is already being written.'}
    try:
        if st['last'] and time.time() - st['t'] < GAP:
            return dict(st['last'], cached=True)
        if st['batches'] >= MAX_BATCHES:
            return {'error': 'limit', 'msg': 'Reached %d batches for this run of the game.' % MAX_BATCHES}
        st['busy'] = True
        env = dict(os.environ, ANTHROPIC_API_KEY=key)
        try:
            r = subprocess.run([py, os.path.join(ROOT, 'tools', 'ailive.py')], input=json.dumps({'apt': apt, 'n': 5, 'have': st['seen']}).encode(),
                               capture_output=True, timeout=300, env=env)
            res = json.loads(r.stdout.decode('utf-8', 'replace').strip().splitlines()[-1])
        except subprocess.TimeoutExpired:
            res = {'error': 'timeout', 'msg': 'Claude took too long to answer.'}
        except Exception:
            res = {'error': 'run', 'msg': 'The line writer did not run.'}
        st['cost'] += float(res.get('cost') or 0)
        if res.get('lines'):
            st['batches'] += 1
            st['t'] = time.time()
            st['last'] = res
            st['err'] = ''
            for k, v in res['lines'].items():
                st['seen'][k] = (st['seen'].get(k, []) + v)[-12:]
        else:
            st['err'] = res.get('msg') or 'No usable lines came back.'
            res.setdefault('error', 'empty')
            res.setdefault('msg', st['err'])
        return res
    finally:
        st['busy'] = False
        lock.release()


def local(h):
    """Only the game's own page may use these: same machine, same address, and for POST a JSON body."""
    port = h.server.server_address[1]
    hosts = {'localhost:%d' % port, '127.0.0.1:%d' % port}
    if h.headers.get('Host', '') not in hosts:
        return False
    o = h.headers.get('Origin')
    if o is not None and o not in {'http://' + x for x in hosts}:
        return False
    return h.command == 'GET' or h.headers.get('Content-Type', '').split(';')[0].strip() == 'application/json'


def handle(h):
    path = h.path.split('?')[0]
    if not local(h):
        return h.reply(403, 'text/plain')
    send = lambda d, code=200: h.reply(code, 'application/json', json.dumps(d).encode())  # noqa: E731
    if h.command == 'GET':
        return send(status()) if path == '/ai/status' else h.reply(404, 'text/plain')
    try:
        q = json.loads(h.rfile.read(min(int(h.headers.get('Content-Length', '0') or 0), 4096)).decode('utf-8') or '{}')
    except Exception:
        return h.reply(400, 'text/plain')
    if path == '/ai/key':
        k = str(q.get('key', '')).strip()
        if k and not KEY_RE.match(k):
            return send({'error': 'format', 'msg': 'That does not look like an Anthropic API key (it starts with sk-ant-).'}, 400)
        warn = set_key(k)
        return send(dict(status(), warn=warn))
    if path == '/ai/fresh':
        return send(fresh(re.sub(r'[^A-Za-z0-9 ,.\'()-]', ' ', str(q.get('apt', '')))[:80]))
    return h.reply(404, 'text/plain')
