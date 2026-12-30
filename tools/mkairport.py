#!/usr/bin/env python3
"""Build airports/<ICAO>.js from an OpenStreetMap (Overpass) export.

  python3 -I tools/mkairport.py <ICAO> <osm.json> <out.js>

The Overpass query that produces the export (bbox = south,west,north,east around the airfield):

  [out:json][timeout:90];
  (way["aeroway"~"^(runway|taxiway|taxilane|apron|terminal|parking_position)$"](BBOX);
   node["aeroway"~"^(holding_position|gate|parking_position)$"](BBOX););
  out geom;

Map data (c) OpenStreetMap contributors, ODbL. Everything that is not on the map (names, frequencies,
runway configurations, arrival fixes, airlines) comes from META below.
Units in the output: 0.001 NM from the airport reference point, magnetic north up.
"""
import json, sys, math, re, collections

AL = {  # callsign table shared by the airports: icao -> (spoken name, lowest flight number, highest, what the mic may hear)
 'ACA': ('Air Canada', 100, 1990, 'air canada|canada'), 'JZA': ('Jazz', 7700, 8990, 'jazz|jas|jass|jaz|chas|chaz|jess|just'),
 'ROU': ('Rouge', 1600, 1899, 'rouge|rooj|ruse|roosh|rush|rouse|luge|rogue'), 'WJA': ('WestJet', 300, 799, 'westjet|west|wesjet|bestjet|west yet'),
 'WEN': ('Encore', 3100, 3499, 'encore|on core|anchor'), 'POE': ('Porter', 200, 499, 'porter|quarter|portor|border|porta'),
 'FLE': ('Flair', 600, 899, 'flair|flare|fleur|player|flyer'), 'PCO': ('Pasco', 500, 799, 'pasco|pascoe|tabasco'),
 'CJT': ('Cargojet', 500, 1990, 'cargojet|cargo'),
 'DAL': ('Delta', 100, 2900, 'delta|delter'), 'EDV': ('Endeavor', 4800, 5400, 'endeavor|endeavour'), 'AAL': ('American', 1, 2800, 'american'),
 'RPA': ('Brickyard', 4400, 4700, 'brickyard'), 'UAL': ('United', 300, 2400, 'united'), 'JBU': ('JetBlue', 1, 2400, 'jetblue|jet blue|jet blew'),
 'ASA': ('Alaska', 100, 1400, 'alaska'), 'HAL': ('Hawaiian', 50, 51, 'hawaiian'), 'FDX': ('FedEx', 150, 1700, 'fedex|fed'), 'UPS': ('UPS', 5, 2900, 'ups'),
 'BAW': ('Speedbird', 1, 999, 'speedbird|speed bird'), 'SHT': ('Shuttle', 2, 99, 'shuttle'), 'VIR': ('Virgin', 1, 450, 'virgin'),
 'EIN': ('Shamrock', 100, 720, 'shamrock'), 'DLH': ('Lufthansa', 400, 999, 'lufthansa'), 'AFR': ('Air France', 6, 1781, 'air france|france|airfrans'),
 'KLM': ('KLM', 601, 1030, 'klm'), 'SAS': ('Scandinavian', 500, 1520, 'scandinavian'), 'SWR': ('Swiss', 14, 339, 'swiss'),
 'IBE': ('Iberia', 3160, 6253, 'iberia'), 'ITY': ('Itarrow', 200, 611, 'itarrow|it arrow'), 'TAP': ('Air Portugal', 201, 1369, 'air portugal|portugal'),
 'FIN': ('Finnair', 5, 1338, 'finnair|fin air'), 'LOT': ('Lot', 6, 286, 'lot|pollot'), 'AUA': ('Austrian', 87, 458, 'austrian'),
 'ICE': ('Iceair', 450, 697, 'iceair|icelandair'), 'THY': ('Turkish', 1, 1986, 'turkish'), 'ELY': ('El Al', 1, 318, 'el al|elal|l l'),
 'UAE': ('Emirates', 1, 242, 'emirates'), 'QTR': ('Qatari', 1, 768, 'qatari|qatar'), 'ETD': ('Etihad', 17, 141, 'etihad'),
 'AIC': ('Air India', 101, 190, 'air india|india'), 'SIA': ('Singapore', 21, 322, 'singapore'), 'CPA': ('Cathay', 250, 899, 'cathay|kathy|cafe'),
 'QFA': ('Qantas', 1, 10, 'qantas|quantas'), 'ANZ': ('New Zealand', 23, 24, 'new zealand'), 'JAL': ('Japan Air', 3, 44, 'japan air|japanair'),
 'ANA': ('All Nippon', 9, 212, 'all nippon|nippon'), 'KAL': ('Korean Air', 71, 908, 'korean'), 'EVA': ('Eva', 9, 36, 'eva|ava'),
 'CAL': ('Dynasty', 31, 32, 'dynasty'), 'CES': ('China Eastern', 581, 582, 'china eastern'), 'CSN': ('China Southern', 329, 330, 'china southern'),
 'PAL': ('Philippine', 116, 119, 'philippine'), 'ETH': ('Ethiopian', 500, 553, 'ethiopian'), 'AMX': ('Aeromexico', 400, 699, 'aeromexico|aero mexico'),
 'CMP': ('Copa', 470, 809, 'copa'), 'AVA': ('Avianca', 20, 255, 'avianca'), 'MSR': ('Egyptair', 777, 986, 'egyptair|egypt air'),
 'RAM': ('Royal Air Maroc', 200, 201, 'royal air maroc|maroc'), 'SAA': ('Springbok', 203, 237, 'springbok'),
}

META = {
 'KJFK': dict(
  name='New York JFK', city='New York', call='Kennedy', twr='Kennedy Tower', app='New York Approach', arp=(40.6398, -73.7789), elev=13, var=13.0,
  fq=dict(twr='119.1', arr='132.4', gnd='121.9', dep='135.9'),
  flows=dict(S=dict(arr=['22L', '22R'], dep=['22R'], wind=[210, 8, 16], p=3), NW=dict(arr=['31R', '31L'], dep=['31L'], wind=[310, 10, 18], p=3),
             N=dict(arr=['04R', '04L'], dep=['04L'], wind=[40, 7, 14], p=2), SE=dict(arr=['13L'], dep=['13R'], wind=[130, 8, 15], p=1, rare=True)),
  fixes=[('LENDY', 300, 'NW'), ('ROBER', 75, 'NE'), ('CAMRN', 215, 'SW'), ('OWENZ', 140, 'SE')], exit=dict(NW=310, NE=60, SW=230, SE=140),
  ql=dict(NW='ORD DTW MSP SEA YYZ BUF ROC SYR CLE PIT YVR HND ICN', SW='LAX SFO LAS PHX DFW IAH ATL CLT MCO TPA MIA FLL DCA RDU BNA MSY AUS SAN DEN SLC MEX CUN',
          NE='BOS YUL YHZ LHR CDG FRA AMS MAD FCO DUB KEF ZRH IST DXB DOH DEL TLV HEL WAW CMN', SE='BDA SJU PUJ SDQ KIN MBJ GRU EZE BOG LIM NAS PTY'),
  near=[('LGA', 40.7772, -73.8726), ('EWR', 40.6925, -74.1687), ('TEB', 40.8501, -74.0608), ('HPN', 41.067, -73.7076), ('ISP', 40.7952, -73.1002)],
  water=[dict(label='ATLANTIC OCEAN', at=(40.42, -73.55), pts=[(40.10, -74.03), (40.30, -73.98), (40.47, -74.00), (40.44, -74.12), (40.48, -74.25), (40.55, -74.12), (40.60, -74.05),
        (40.575, -74.00), (40.565, -73.90), (40.585, -73.80), (40.59, -73.65), (40.60, -73.50), (40.63, -73.25), (40.72, -72.85), (40.80, -72.50), (40.10, -72.50)])],
  airlines=[('DAL', 22, 'ATL:A321/B738 DTW:A320 MSP:A321 SEA:B752 LAX:B763/A321 SFO:B752 LAS:A321 SLC:A321 MCO:B738 MIA:B738 BOS:BCS3 CDG:A333 LHR:B763 AMS:A333 FCO:A333 TLV:A359 HND:A359 GRU:A333'),
            ('JBU', 22, 'BOS:A320/BCS3 MCO:A321/A320 FLL:A321/A320 TPA:A320 LAX:A321 SFO:A321 LAS:A321 SJU:A321/A320 PUJ:A320 SDQ:A321 KIN:A320 MBJ:A320 NAS:A320 BUF:A320 ROC:E295 SYR:E295 LHR:A21N CDG:A21N BDA:BCS3 AUS:A320'),
            ('AAL', 12, 'LAX:A321 SFO:A321 MIA:B738/B77W DFW:B738 CLT:A321 ORD:B738 LHR:B77W MAD:B789 GRU:B77W EZE:B77W'), ('EDV', 6, 'BUF:CRJ9 ROC:CRJ9 SYR:CRJ9 PIT:CRJ9 CLE:CRJ9 RDU:CRJ9 BNA:CRJ9 DCA:CRJ9'),
            ('RPA', 4, 'DCA:E75L PIT:E75L CLE:E75L RDU:E75L BNA:E75L'), ('ASA', 2, 'SEA:B738 SFO:B738 SAN:B738'), ('UAL', 1, 'SFO:B752 LAX:B752'),
            ('BAW', 3, 'LHR:B77W/A35K/B789'), ('VIR', 2, 'LHR:A35K/A333'), ('AFR', 1.5, 'CDG:B77W/A359'), ('DLH', 1.2, 'FRA:B789/A359'), ('KLM', 1, 'AMS:B789/B77W'),
            ('EIN', 1, 'DUB:A333/A21N'), ('IBE', .8, 'MAD:A359/A333'), ('ITY', .8, 'FCO:A359/A333'), ('SWR', .7, 'ZRH:A333/B77W'), ('ICE', .6, 'KEF:B38M/B752'),
            ('FIN', .4, 'HEL:A359'), ('LOT', .5, 'WAW:B789'), ('THY', 1, 'IST:B77W/A359'), ('ELY', .8, 'TLV:B789/B77W'), ('UAE', 1.2, 'DXB:A388/B77W'), ('QTR', .8, 'DOH:A35K/B77W'),
            ('AIC', .5, 'DEL:B77W'), ('RAM', .4, 'CMN:B789'), ('JAL', .5, 'HND:A35K/B77W'), ('ANA', .5, 'HND:B77W'), ('KAL', .7, 'ICN:A388/B77W'), ('ACA', 1, 'YYZ:BCS3/A320 YUL:BCS3 YVR:A321'),
            ('AMX', .7, 'MEX:B789/B38M'), ('AVA', .8, 'BOG:A320/B789'), ('CMP', .6, 'PTY:B738/B38M'), ('FDX', .8, 'DFW:B763 ATL:B763'), ('UPS', .5, 'ORD:B763 ATL:A306')]),
 'EGLL': dict(
  name='London Heathrow', city='London', call='Heathrow', twr='Heathrow Tower', app='Heathrow Director', arp=(51.4706, -0.4619), elev=83, var=-0.5, link=True,
  fq=dict(twr='118.5', arr='119.725', gnd='121.9', dep='119.775'),
  flows=dict(WA=dict(arr=['27L'], dep=['27R'], wind=[250, 8, 18], p=3), WB=dict(arr=['27R'], dep=['27L'], wind=[240, 8, 18], p=3), E=dict(arr=['09L'], dep=['09R'], wind=[70, 6, 12], p=2)),
  fixes=[('BNN', 320, 'NW'), ('LAM', 55, 'NE'), ('OCK', 200, 'SW'), ('BIG', 125, 'SE')], exit=dict(NW=300, NE=50, SW=230, SE=120),
  ql=dict(NW='MAN EDI GLA BFS DUB ORD YYZ JFK BOS LAX SFO SEA YVR KEF ABZ NCL', SW='MAD LIS BCN AGP MIA GRU EZE MEX ATL IAH DFW OPO',
          NE='AMS CPH ARN OSL HEL FRA HAM BER WAW HND ICN PEK', SE='CDG ZRH GVA MUC VIE FCO ATH IST DXB DOH DEL SIN HKG BKK JNB CAI TLV NCE AUH BOM SYD'),
  near=[('LCY', 51.5053, 0.0553), ('LGW', 51.1481, -0.1903), ('LTN', 51.8747, -0.3683), ('STN', 51.885, 0.235), ('NHT', 51.553, -0.418), ('FAB', 51.2758, -0.7763)],
  water=[],
  airlines=[('BAW', 40, 'MAN:A320/A319 EDI:A320/A321 GLA:A320 BFS:A319 ABZ:A319 NCL:A319 DUB:A320 AMS:A320 CDG:A320/A319 FRA:A320 MUC:A320 ZRH:A320 GVA:A320 MAD:A321/A35K BCN:A321 LIS:A320 FCO:A321 ATH:A321 IST:A321 CPH:A320 ARN:A320 OSL:A320 BER:A320 '
                       'JFK:B77W/A35K/B789 BOS:B77W/A35K ORD:B789 LAX:A388/A35K SFO:A388 SEA:B789 YYZ:B77W YVR:A35K MIA:A388 IAH:B77W DFW:B77W ATL:B789 MEX:B789 GRU:B77W EZE:B77W DXB:A35K DOH:B789 DEL:B789 BOM:B77W SIN:A388 HKG:A35K BKK:B789 HND:B77W JNB:A388 CAI:B789 TLV:A35K SYD:B789 NCE:A320 AGP:A321'),
            ('SHT', 5, 'MAN:A319 EDI:A320 GLA:A320 BFS:A319 NCL:A319'), ('VIR', 6, 'JFK:A35K/A333 BOS:A333 LAX:A35K SFO:B789 MIA:A333 ATL:A35K SEA:B789 DEL:B789 BOM:A333 JNB:A35K'),
            ('EIN', 4, 'DUB:A320/A21N'), ('DLH', 3.5, 'FRA:A321/A320 MUC:A321/A320'), ('AFR', 2, 'CDG:A320/A319'), ('KLM', 2.5, 'AMS:B738/E295'), ('SAS', 2, 'CPH:A320/A21N ARN:A320 OSL:A320'),
            ('SWR', 2.5, 'ZRH:A320/BCS3 GVA:BCS3'), ('IBE', 1.5, 'MAD:A321/A320'), ('ITY', 1, 'FCO:A320'), ('TAP', 1.2, 'LIS:A320/A21N OPO:A320'), ('FIN', 1, 'HEL:A359/A321'),
            ('LOT', .8, 'WAW:B738'), ('AUA', 1, 'VIE:A320/A321'), ('ICE', .6, 'KEF:B38M'), ('THY', 1.5, 'IST:A321/B77W/A359'), ('ELY', .6, 'TLV:B789'),
            ('AAL', 3, 'JFK:B77W ORD:B789 DFW:B77W MIA:B77W LAX:B77W'), ('UAL', 2.5, 'ORD:B763 SFO:B77W IAH:B789 LAX:B789'), ('DAL', 1.5, 'JFK:B763 ATL:A333 BOS:A333 SEA:A333'),
            ('ACA', 1.5, 'YYZ:B77W/B789 YVR:B789'), ('UAE', 1.5, 'DXB:A388'), ('QTR', 1.5, 'DOH:A388/A35K/B77W'), ('ETD', .8, 'AUH:A388/B789'), ('AIC', 1.2, 'DEL:B77W/B789 BOM:B789'),
            ('SIA', 1, 'SIN:A388/B77W'), ('CPA', 1, 'HKG:A35K/B77W'), ('QFA', .5, 'SIN:A388 SYD:B789'), ('JAL', .5, 'HND:A35K'), ('ANA', .5, 'HND:B77W'), ('KAL', .5, 'ICN:B77W'),
            ('MSR', .5, 'CAI:B789'), ('SAA', .2, 'JNB:A333'), ('AMX', .3, 'MEX:B789'), ('AVA', .3, 'BOG:B789')]),
 'CYVR': dict(
  name='Vancouver', city='Vancouver', call='Vancouver', twr='Vancouver Tower', app='Vancouver Arrival', arp=(49.1947, -123.1839), elev=14, var=-16.0,
  fq=dict(twr='118.7', arr='128.6', gnd='121.7', dep='126.125'),
  flows=dict(W=dict(arr=['26L', '26R'], dep=['26L'], wind=[270, 8, 16], p=3), E=dict(arr=['08R', '08L'], dep=['08R'], wind=[90, 7, 14], p=2)),
  fixes=[('ELIDI', 290, 'NW'), ('GRIZZ', 65, 'NE'), ('CANUC', 205, 'SW'), ('BOOTH', 120, 'SE')], exit=dict(NW=300, NE=60, SW=220, SE=130),
  ql=dict(NW='YXT YXS YZT YQQ YXY ANC HND NRT ICN PEK PVG HKG TPE MNL', NE='YYC YEG YKA YLW YXE YQR YWG YYZ YOW YUL LHR FRA AMS CDG YXC KEF',
          SE='SEA PDX DEN ORD DFW MSP JFK EWR IAH ATL SLC PHX LAS', SW='YYJ SFO LAX SAN HNL OGG PVR SJD MEX SYD AKL CUN'),
  near=[('YXX', 49.0253, -122.3608), ('YYJ', 48.647, -123.4258), ('BLI', 48.7927, -122.5375), ('YPK', 49.2161, -122.71), ('ZBB', 49.0742, -123.0122)],
  water=[dict(label='STRAIT OF GEORGIA', at=(49.18, -123.55), pts=[(48.97, -123.09), (49.05, -123.15), (49.12, -123.20), (49.20, -123.23), (49.27, -123.265), (49.275, -123.15),
        (49.30, -123.14), (49.325, -123.16), (49.34, -123.26), (49.38, -123.28), (49.47, -123.24), (49.47, -123.50), (49.40, -123.52), (49.46, -123.90), (49.20, -123.95), (49.00, -123.60), (48.85, -123.30), (48.85, -123.09)])],
  airlines=[('ACA', 28, 'YYZ:B789/B77W/A321 YYC:A321/B38M/A320 YEG:A320/BCS3 YUL:A321/B38M YOW:A320 YWG:BCS3 YLW:BCS3 LHR:B77W FRA:B789 HND:B789 NRT:B789 ICN:B789 HKG:B77W PVG:B789 SYD:B77W LAX:A321/B38M SFO:A320/B38M SEA:BCS3 DEN:BCS3 ORD:A320 EWR:B38M HNL:B38M OGG:B38M PVR:A321 CUN:A321 MEX:B38M'),
            ('WJA', 18, 'YYC:B738/B38M/B789 YEG:B738 YYZ:B738/B38M YWG:B738 YLW:B738 YXE:B738 YQR:B738 YOW:B38M LAS:B38M PHX:B738 LAX:B738 HNL:B38M OGG:B738 PVR:B738 SJD:B738 CUN:B738'),
            ('JZA', 10, 'YYJ:DH8D YLW:DH8D/CRJ9 YKA:DH8D YXS:DH8D YXT:DH8D YQQ:DH8D YXC:DH8D YXY:E75L SEA:DH8D PDX:E75L YXE:CRJ9 YQR:CRJ9'), ('WEN', 5, 'YYJ:DH8D YLW:DH8D YKA:DH8D YXS:DH8D YXT:DH8D YQQ:DH8D'),
            ('PCO', 4, 'YYJ:DH8D YQQ:DH8D YZT:DH8D YXC:DH8D'), ('FLE', 4, 'YYC:B38M YEG:B38M YYZ:B38M YWG:B738 LAS:B38M PVR:B38M'), ('POE', 2.5, 'YYZ:E295 YOW:E295 YUL:E295'), ('ROU', 1.5, 'LAS:A320 CUN:A321 PVR:A321'),
            ('UAL', 3, 'SFO:A320/B738 DEN:B738 ORD:A320 IAH:B738 EWR:B738'), ('DAL', 2, 'SEA:E75L MSP:A320 SLC:E75L ATL:B738'), ('AAL', 1.5, 'DFW:B738 PHX:A320 ORD:B738'), ('ASA', 3, 'SEA:E75L/B738 PDX:E75L'),
            ('BAW', 1, 'LHR:A35K/B77W'), ('DLH', .8, 'FRA:B789/A359'), ('KLM', .7, 'AMS:B789'), ('AFR', .6, 'CDG:A359'), ('ICE', .4, 'KEF:B38M'),
            ('CPA', 1.2, 'HKG:A35K/B77W'), ('EVA', 1, 'TPE:B77W/B789'), ('CAL', .8, 'TPE:A359'), ('ANA', .8, 'HND:B789'), ('JAL', .8, 'NRT:B789'), ('KAL', .8, 'ICN:B789/B77W'),
            ('CES', .6, 'PVG:B77W'), ('CSN', .5, 'PEK:B789'), ('PAL', .6, 'MNL:B77W'), ('ANZ', .5, 'AKL:B789'), ('QFA', .3, 'SYD:B789'), ('AMX', .6, 'MEX:B38M'),
            ('FDX', .8, 'ANC:B763 SEA:B752'), ('UPS', .5, 'SEA:B763'), ('CJT', 1.5, 'YYC:B763/B752 YWG:B763 YYZ:B763')]),
}


def main(icao, src, out):
    M = META[icao]
    LAT0, LON0 = M['arp']
    VAR = M['var']

    def ll(lat, lon):
        x = (lon - LON0) * 60 * math.cos(math.radians(LAT0)); y = (lat - LAT0) * 60; a = math.radians(VAR)
        return (x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a))

    def dp(pts, tol):
        if len(pts) < 3: return pts
        (x1, y1), (x2, y2) = pts[0], pts[-1]; dx, dy = x2 - x1, y2 - y1; L = math.hypot(dx, dy) or 1e-9
        best, bi = 0, 0
        for i in range(1, len(pts) - 1):
            d = abs((pts[i][0] - x1) * dy - (pts[i][1] - y1) * dx) / L
            if d > best: best, bi = d, i
        if best <= tol: return [pts[0], pts[-1]]
        return dp(pts[:bi + 1], tol)[:-1] + dp(pts[bi:], tol)

    def enc(pts): return [int(round(v * 1000)) for p in pts for v in p]

    d = json.load(open(src, encoding='utf-8'))
    els = d['elements']
    cnt = collections.Counter()
    for e in els:
        if e['type'] == 'way' and e.get('tags', {}).get('aeroway') in ('taxiway', 'taxilane', 'runway'):
            for g in e.get('geometry', []): cnt[(g['lat'], g['lon'])] += 1
        elif e['type'] == 'node': cnt[(e['lat'], e['lon'])] += 5

    def dpk(geo, tol):
        o = []; seg = []
        for g in geo:
            pt = ll(g['lat'], g['lon']); seg.append(pt)
            if cnt[(g['lat'], g['lon'])] > 1 and len(seg) > 1:
                o += dp(seg, tol)[:-1]; seg = [pt]
        o += dp(seg, tol) if len(seg) > 1 else seg
        return o

    def twref(t):
        r = str(t.get('ref') or t.get('name') or '').strip()
        r = re.sub(r'^taxiway\s+', '', r, flags=re.I)
        m = re.match(r'^link\s*(\d+)$', r, flags=re.I)
        if m: r = 'L' + m.group(1)
        r = r.upper()
        if re.match(r'^[A-Z]{1,2}\d{1,2}[EW]$', r): r = r[:-1]      # N5W / N5E are two halves of N5
        return r if re.match(r'^[A-Z]{1,2}\d{0,2}$', r) else ''

    tw = []; ap = []; tm = []; hp = []; gt = []; seen = set(); rwy = []
    for e in els:
        t = e.get('tags', {}); k = t.get('aeroway')
        if e['type'] == 'node':
            if k == 'holding_position': hp.append([int(round(v * 1000)) for v in ll(e['lat'], e['lon'])])
            if k == 'gate':
                ref = str(t.get('ref', '')).split('/')[0].split(',')[0].strip().upper().replace(' ', '')
                if re.match(r'^[A-Z]?\d{1,3}[A-Z]?$', ref) and ref not in seen:
                    seen.add(ref); gt.append([int(round(v * 1000)) for v in ll(e['lat'], e['lon'])] + [ref])
            continue
        geo = e.get('geometry', [])
        pts = [ll(g['lat'], g['lon']) for g in geo]
        if len(pts) < 2: continue
        if k in ('taxiway', 'taxilane'):
            tw.append([twref(t), enc(dpk(geo, 0.0012))] + ([1] if k == 'taxilane' else []))
        elif k == 'apron': ap.append(enc(dp(pts, 0.003)))
        elif k == 'terminal': tm.append(enc(dp(pts, 0.002)))
        elif k == 'runway': rwy.append((t.get('ref'), [(g['lat'], g['lon']) for g in geo]))

    # runways: join the pieces of one strip (displaced thresholds are separate ways), keep the two far ends
    def dist(a, b): return math.hypot((a[0] - b[0]) * 60, (a[1] - b[1]) * 60 * math.cos(math.radians(LAT0)))
    named = {}
    for ref, g in rwy:
        if ref and re.match(r'^\d\d[LRC]?/\d\d[LRC]?$', ref): named.setdefault(ref, []).extend(g)
    for ref, g in rwy:
        if ref in named: continue
        for n, pts in named.items():           # an unnamed piece that touches a named strip belongs to it
            if any(dist(p, q) < 0.02 for p in (g[0], g[-1]) for q in pts): pts.extend(g); break
    RW = []
    for ref, pts in sorted(named.items()):
        a, b = max(((p, q) for p in pts for q in pts), key=lambda pq: dist(*pq))
        n1, n2 = ref.split('/')
        A, B = ll(*a), ll(*b)
        hdg = math.degrees(math.atan2(B[0] - A[0], B[1] - A[1])) % 360
        want = int(n1[:2]) * 10
        if abs((hdg - want + 180) % 360 - 180) > 90: a, b = b, a; hdg = (hdg + 180) % 360
        RW.append([n1, round(a[0], 6), round(a[1], 6), n2, round(b[0], 6), round(b[1], 6)])
        print('  runway %s/%s magnetic %.1f  length %.2f NM' % (n1, n2, hdg, dist(a, b)))

    airlines = []
    for icao_al, w, routes in M['airlines']:
        say, lo, hi, alias = AL[icao_al]
        airlines.append([icao_al, say, w, lo, hi, alias, routes])
    data = dict(id=icao, code=icao[1:] if icao[0] in 'KC' else icao, name=M['name'], city=M['city'], call=M['call'], twr=M['twr'], app=M['app'],
                arp=dict(lat=LAT0, lon=LON0), elev=M['elev'], var=VAR, link=bool(M.get('link')), rw=RW, fq=M['fq'], flows=M['flows'],
                fixes=[dict(n=n, b=b, q=q) for n, b, q in M['fixes']], exit=M['exit'], ql=M['ql'], near=[list(x) for x in M['near']],
                water=[dict(label=w['label'], at=list(w['at']), pts=[list(p) for p in w['pts']]) for w in M['water']], airlines=airlines,
                surf=dict(tw=tw, ap=ap, tm=tm, hp=hp, gt=gt))
    js = '/* %s airport layout: (c) OpenStreetMap contributors, ODbL. Built by tools/mkairport.py */\nwindow.AIRPORT_DATA=%s;\n' % (icao, json.dumps(data, separators=(',', ':')))
    open(out, 'w', encoding='utf-8').write(js)
    print(icao, len(js), 'bytes', len(tw), 'taxiways', len(hp), 'holds', len(gt), 'gates', 'refs:', ' '.join(sorted(set(t[0] for t in tw if t[0]))))


if __name__ == '__main__':
    main(*sys.argv[1:4])
