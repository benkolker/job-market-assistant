"""Live re-check of scanned jobs: unapplied, US-remote or NYC, no relocation hub, screen APPLY NOW, <3 years, not intern/part-time.
python tools/bot/livefilter.py full_lever.json [more.json ...]  -> prints and appends to live_batch.tsv"""
import sys, re, json, concurrent.futures as cf
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import core

NYC = re.compile(r'new york|\bnyc\b|manhattan|brooklyn', re.I)
USR = re.compile(r'(remote[^.]{0,40}(united states|\bus\b|\busa\b|u\.s\.|anywhere in the u))|((united states|\bus\b|\busa\b)[^.]{0,20}remote)|^remote', re.I)
FOR = re.compile(r'canada|ontario|toronto|london|united kingdom|\buk\b|india|poland|warsaw|spain|barcelona|tbilisi|gibraltar|philippines|brazil|mexico|germany|ireland|portugal|regional|australia|singapore|latam|emea|apac|international|argentina|colombia|netherlands|france|serbia|romania|ukraine|south africa|nigeria|kenya|pakistan|vietnam|indonesia|japan|korea|dubai|uae|pondicherry', re.I)
HYB = re.compile(r'(hybrid|in[- ]office|on[- ]?site|based in|located in)[^.]{0,60}(san francisco|seattle|austin|denver|boston|cambridge|chicago|los angeles|atlanta|miami|dallas|salt lake|nashville|raleigh|philadelphia|washington|plano|phoenix|houston|minneapolis|portland|san diego|columbus|charlotte|detroit|pittsburgh|baltimore|st\. louis|kansas city|tampa|orlando)', re.I)

R = core.rows()
seen = {x['url'].split('?')[0].rstrip('/') for x in R}
done = set()
out_file = core.ROOT / 'live_batch.tsv'
if out_file.exists():
    done = {l.split('\t')[3].split('?')[0].rstrip('/') for l in out_file.read_text(encoding='utf-8').splitlines() if l.count('\t') >= 3}


def go(r):
    co, ti, url = r[3], r[4], r[5]
    k = url.split('?')[0].rstrip('/')
    if k in seen or k in done:
        return None
    try:
        h = core.history(co, ti, url, rs=R)
        if h['block'] or h['recent'] >= 2:
            return None
        x = core.fetch(url, co)
        t = re.sub(r'\s+', ' ', x.get('text', ''))
        loc = x.get('location') or ''
        if len(t) < 300 or re.search(r'\bintern(ship)?\b|per hour|part[- ]time', (x.get('title') or '') + ' ' + t[:300], re.I):
            return None
        if FOR.search(loc):
            return None
        nyc = NYC.search(loc)
        if not (nyc or USR.search(loc) or USR.search(t)):
            return None
        if HYB.search(t) and not nyc:
            return None
        s = core.screen(x)
        if s['risk'] == 'HIGH' or s['decision'] != 'APPLY NOW':
            return None
        m = re.search(r'(\d)\+?\s*(?:-|–|to)?\s*\d?\+?\s*years', t)
        if m and int(m[1]) >= 3:
            return None
        return (s['score'], co, x.get('title') or ti, url, 'NYC' if nyc else 'US-remote', x.get('smin') or 0, x.get('smax') or 0)
    except Exception:
        return None


C = []
for f in sys.argv[1:]:
    C += [r for r in json.load(open(core.ROOT / f, encoding='utf-8')) if isinstance(r, list) and len(r) >= 6]
with cf.ThreadPoolExecutor(10) as ex:
    res = sorted([z for z in ex.map(go, C) if z], key=lambda z: -z[0])
with open(out_file, 'a', encoding='utf-8') as fh:
    for z in res:
        fh.write('\t'.join(map(str, z)) + '\n')
for z in res:
    print(z[0], '|', z[1], '|', str(z[2])[:50], '|', z[4], '|', z[5], z[6], '|', z[3])
print('checked', len(C), 'good', len(res))
