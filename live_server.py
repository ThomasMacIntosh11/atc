"""Live traffic: the real aircraft around the airport right now (optional).

server.py hands every /live/... request to this file.

    GET /live/traffic?lat=43.676&lon=-79.629     aircraft within 60 NM, with their routes where known

Positions come from adsb.fi's open data API (personal, non-commercial use; credit adsb.fi), with
adsb.lol (ODbL) as the fallback. Routes (which airport a flight is coming from and going to) come
from the VRS standing data that adsb.lol publishes (ODbL). No key is needed for any of them.

Being a polite client: one position request serves every open page for CACHE seconds, and each
callsign's route is looked up once and remembered in live-routes.json.
"""
import collections
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
UA = {'User-Agent': 'atc-sim-game/1.0'}
RADIUS = 60
CACHE = 8
FEEDS = [('adsb.fi', 'https://opendata.adsb.fi/api/v3/lat/%s/lon/%s/dist/%d'),
         ('adsb.lol', 'https://api.adsb.lol/v2/point/%s/%s/%d')]
ROUTE_URL = 'https://vrs-standing-data.adsb.lol/routes/%s/%s.json'
ROUTE_FILE = os.path.join(ROOT, 'live-routes.json')
AIRLINE_CS = re.compile(r'^[A-Z]{3}\d[0-9A-Z]{0,4}$')

lock = threading.RLock()
snap = {}                       # (lat, lon) -> {'t': time, 'res': result}
routes = {}                     # callsign -> [from_icao, to_icao, from_iata, to_iata], or None when there is no record
todo = collections.deque()
queued = set()
state = {'workers': 0, 'dirty': 0}

try:
    with open(ROUTE_FILE, encoding='utf-8') as _f:
        routes.update({k: v for k, v in json.load(_f).items() if v is None or isinstance(v, list) and len(v) == 4})
except Exception:
    pass


def get(url, timeout):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read(4_000_000).decode('utf-8', 'replace'))


def route_worker():
    try:
        while True:
            with lock:
                if not todo:
                    break
                cs = todo.popleft()
            val, keep = None, True
            try:
                d = get(ROUTE_URL % (cs[:2], cs), 6)
                icao = str(d.get('airport_codes') or '').split('-')
                iata = str(d.get('_airport_codes_iata') or '').split('-')
                if len(icao) >= 2 and all(re.match(r'^[A-Z0-9]{3,4}$', x) for x in icao):
                    if len(iata) != len(icao):
                        iata = icao
                    val = [icao[0], icao[-1], iata[0][:4], iata[-1][:4]]
            except urllib.error.HTTPError as e:
                keep = e.code in (403, 404)         # no record for this callsign: remember that too
            except Exception:
                keep = False                        # network trouble: try again on a later request
            with lock:
                queued.discard(cs)
                if keep:
                    routes[cs] = val
                    state['dirty'] += 1
            time.sleep(0.12)
    finally:
        with lock:
            state['workers'] -= 1
            dirty, state['dirty'] = state['dirty'], 0
            dump = dict(routes) if dirty else None
        if dump is not None:
            try:
                with open(ROUTE_FILE, 'w', encoding='utf-8') as f:
                    json.dump(dump, f, separators=(',', ':'))
            except OSError:
                pass


def want_routes(names):
    with lock:
        for cs in names:
            if cs not in routes and cs not in queued and len(todo) < 400:
                queued.add(cs)
                todo.append(cs)
        start = min(2 - state['workers'], len(todo))
        state['workers'] += max(0, start)
    for _ in range(max(0, start)):
        threading.Thread(target=route_worker, daemon=True).start()


def num(v, d=0.0):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else d


def traffic(lat, lon):
    key = (round(lat, 3), round(lon, 3))
    with lock:
        s = snap.get(key)
        if s and time.time() - s['t'] < CACHE:
            return attach(s['res'])
    raw, src, why = None, '', ''
    for name, url in FEEDS:
        try:
            d = get(url % (key[0], key[1], RADIUS), 8)
            raw = d.get('ac') if isinstance(d.get('ac'), list) else d.get('aircraft')
            if isinstance(raw, list):
                src = name
                break
            raw = None
        except urllib.error.HTTPError as e:
            why = '%s answered %d' % (name, e.code)
        except Exception:
            why = 'could not reach %s' % name
    if raw is None:
        return {'error': 'feed', 'msg': why or 'no live data'}
    out = []
    for a in raw[:1500]:
        if not isinstance(a, dict) or not isinstance(a.get('lat'), (int, float)) or not isinstance(a.get('lon'), (int, float)):
            continue
        cs = str(a.get('flight') or '').strip().upper()
        if not AIRLINE_CS.match(cs) or num(a.get('seen_pos'), 0) > 30:
            continue
        gnd = a.get('alt_baro') == 'ground'
        out.append({'h': str(a.get('hex', ''))[:8], 'cs': cs, 'ty': re.sub(r'[^A-Z0-9]', '', str(a.get('t') or '').upper())[:4],
                    'cat': str(a.get('category') or '')[:2], 'g': 1 if gnd else 0, 'alt': 0 if gnd else int(num(a.get('alt_baro'))),
                    'gs': round(num(a.get('gs')), 1), 'trk': round(num(a.get('track'), num(a.get('true_heading'), -1)), 1),
                    'vr': int(num(a.get('baro_rate'), num(a.get('geom_rate')))), 'lat': round(a['lat'], 5), 'lon': round(a['lon'], 5)})
    res = {'src': src, 'ac': out}
    with lock:
        snap[key] = {'t': time.time(), 'res': res}
        for k in [k for k, v in snap.items() if time.time() - v['t'] > 120]:
            del snap[k]
    # routes are only needed for aircraft that could be arriving here or leaving from here
    want_routes([a['cs'] for a in out if a['g'] or a['alt'] < 20000])
    return attach(res)


def attach(res):
    """Add what is known about each flight's route: rt 1 known, 0 no record, -1 still being looked up."""
    ac = []
    with lock:
        for a in res['ac']:
            b = dict(a)
            if a['cs'] in routes:
                r = routes[a['cs']]
                b['rt'] = 1 if r else 0
                if r:
                    b['from'], b['to'], b['fi'], b['ti'] = r
            else:
                b['rt'] = -1
            ac.append(b)
        pending = len(todo)
    return {'src': res['src'], 'ac': ac, 'pending': pending}


def handle(h):
    port = h.server.server_address[1]
    if h.command != 'GET' or h.headers.get('Host', '') not in ('localhost:%d' % port, '127.0.0.1:%d' % port):
        return h.reply(403, 'text/plain')
    path, _, qs = h.path.partition('?')
    if path != '/live/traffic':
        return h.reply(404, 'text/plain')
    q = dict(p.split('=', 1) for p in qs.split('&') if '=' in p)
    try:
        lat, lon = float(q.get('lat', '')), float(q.get('lon', ''))
        if not (-85 <= lat <= 85 and -180 <= lon <= 180):
            raise ValueError
    except ValueError:
        return h.reply(400, 'text/plain')
    return h.reply(200, 'application/json', json.dumps(traffic(lat, lon), separators=(',', ':')).encode())
