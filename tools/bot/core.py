"""Deterministic core: log, duplicates, posting fetch, screening, salary, answers, validation, state. Never submits anything."""
import csv, json, re, datetime, difflib, urllib.request, html, hashlib, os, time, sys
from pathlib import Path

ROOT = Path(os.environ.get('JOBBOT_TEST_ROOT') or Path(__file__).resolve().parents[2])
LOG, STATE, CACHE = ROOT / 'applied_log.csv', ROOT / 'BOT_STATE.json', ROOT / 'postings_cache'
SENT = {'SUBMITTED', 'REJECTED', 'INTERVIEW', 'IN REVIEW', 'UNCONFIRMED', 'ACTION NEEDED'}
today = datetime.date.today


_lock, _seen = [], {}


def hold(wait=20):
    """One writer at a time. The operating system drops the lock when the process ends, crash included."""
    if _lock:
        return
    import msvcrt
    h = open(ROOT / '.jobbot.lock', 'a+')
    end = time.time() + wait
    while True:
        try:
            h.seek(0)
            msvcrt.locking(h.fileno(), msvcrt.LK_NBLCK, 1)
            _lock.append(h)
            return
        except OSError:
            if time.time() > end:
                sys.exit('REFUSED: another job-search process holds the lock')
            time.sleep(.05)


def drop():
    """Let the lock go before the process ends (only if this call holds it)."""
    import msvcrt
    while _lock:
        h = _lock.pop()
        h.seek(0)
        msvcrt.locking(h.fileno(), msvcrt.LK_UNLCK, 1)
        h.close()


def _sig(p):
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except FileNotFoundError:
        return ''


def replace(p, text):
    """Write the whole file beside the old one, flush it, then swap it in."""
    t = Path(f'{p}.{os.getpid()}.tmp')
    with open(t, 'w', newline='', encoding='utf-8') as h:
        h.write(text)
        h.flush()
        os.fsync(h.fileno())
    for i in range(40):
        try:
            os.replace(t, p)
            return
        except PermissionError:
            time.sleep(.05)
    os.replace(t, p)


def rows(p=LOG):
    _seen[str(p)] = _sig(p)
    with open(p, encoding='utf-8-sig', newline='') as h:
        return list(csv.DictReader(h))


def save(rs, p=LOG):
    """Refuses to write over a change made since rows() was read, so no update is lost."""
    mine = not _lock
    hold()
    try:
        if str(p) in _seen and _seen[str(p)] != _sig(p):
            raise RuntimeError('REFUSED: ' + Path(p).name + ' changed since it was read; read it again')
        k = list(dict.fromkeys(x for r in rs for x in r))
        import io
        b = io.StringIO(newline='')
        w = csv.DictWriter(b, fieldnames=k, restval='')
        w.writeheader()
        w.writerows(rs)
        replace(p, b.getvalue())
        _seen[str(p)] = _sig(p)
    finally:
        if mine:
            drop()


def prof():
    p = ROOT / 'candidate_profile.json'
    if not p.exists():
        p = ROOT / 'candidate_profile.example.json'
    return json.loads(p.read_text(encoding='utf-8'))


def years_data(on=None):
    on = on or today()
    y, m = map(int, prof()['job_42']['value']['start'].split('-'))
    return ((on.year - y) * 12 + on.month - m) // 12


# ---------- identity and duplicates ----------
ALIAS = {'sampleorgnorthamerica': 'sampleorg', 'nychousingpreservationdevelopment': 'nychpd',
         'nychousingpreservationanddevelopment': 'nychpd', 'nycdepthousingpreservationdevelopment': 'nychpd',
         'nycyouthandcommunitydevelopment': 'nycdycd', 'nycdeptyouthcommunitydevelopment': 'nycdycd',
         'nycdeptofyouthcommunitydevelopment': 'nycdycd', 'oscar': 'oscarhealth'}


def nco(c):
    c = c.split('|')[0].lower()
    c = re.sub(r'\(.*?\)', '', c)
    c = re.sub(r'\b(inc|llc|llp|ltd|corp|corporation|company|co|usa|group|holdings|technologies|software)\b', '', c)
    c = re.sub(r'[^a-z0-9]', '', c.replace('department', 'dept'))
    return ALIAS.get(c, c)


def ntitle(t):
    t = re.sub(r'\(.*?\)', '', t.lower())
    t = re.sub(r'\b(hybrid|remote|nyc|new york)\b', '', t)
    return re.sub(r'[^a-z0-9]+', ' ', t).strip()


def curl(u):
    return re.sub(r'/(apply|application)$', '', re.sub(r'[?#].*', '', (u or '').strip().lower()).rstrip('/'))


RID = [r'(?:token|gh_jid)=(\d{6,})', r'greenhouse\.io/\S*?jobs/(\d{6,})', r'smartrecruiters\.com/[^/]+/(\d{10,})',
       r'jid-(\d+)', r'cityjobs\.nyc\.gov/job/(\d{5,7})$', r'builtin\S*/(\d{6,})',
       r'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})', r'workable\.com/\S*?/j/([A-Za-z0-9]{8,})',
       r'myworkdayjobs\.com/\S*_([A-Za-z]*-?\d{4,}(?:-\d+)?)', r'/jobs?/(?:details/)?(\d{5,})']


def reqid(u):
    for rx in RID:
        m = re.search(rx, u or '', re.I)
        if m:
            return m.group(1).lower()
    return ''


def ats(u):
    for k, v in (('greenhouse.io', 'gh'), ('lever.co', 'lever'), ('ashbyhq', 'ashby'), ('smartrecruiters', 'sr')):
        if k in (u or ''):
            return v
    return ''


STOPLIST = [('coinbase', 'Coinbase: application cap reached'), ('blocked_org_c', 'skip (User)'), ('nyu|new york university', 'skip (User)'),
            ('axon', 'wait for user'), ('schonfeld', 'wait for user'), ('blocked_org_b|blocked-org-b', 'skip BLOCKED_ORG_B (User)'),
            ('isc', 'never apply: ISC (User, Dec 3)'), ('launch', 'never apply: Launch (User, Dec 3)')]


def blocked(co, title=''):
    for s, why in STOPLIST:
        if re.search(r'\b(' + s + r')\b', co, re.I):
            return why
    for l in (ROOT / 'tools/blocklist.txt').read_text(encoding='utf-8-sig').splitlines():
        if '|' in l:
            a, b = l.split('|', 1)
            if re.search(a.strip(), co, re.I) and re.search(b.strip() or '.*', title, re.I):
                return 'HOLD (sister referral list)'
    return ''


def history(co, title='', url='', rs=None, on=None, window=90):
    on = on or today()
    rs = rs if rs is not None else rows()
    k, rid, cu = nco(co), reqid(url), curl(url)
    o = dict(company=co, total=0, recent=0, rejections=0, block=[], flags=[], similar=[])
    for r in rs:
        if r['status'] not in SENT:
            continue
        if rid and reqid(r['url']) == rid:
            o['block'].append(f"same requisition {rid}: {r['company']} | {r['title']} ({r['date']})")
        elif cu and curl(r['url']) == cu:
            o['block'].append(f"same URL: {r['company']} | {r['title']} ({r['date']})")
        if nco(r['company']) != k:
            continue
        o['total'] += 1
        o['rejections'] += r['status'] == 'REJECTED'
        try:
            age = (on - datetime.date.fromisoformat(r['date'])).days
        except ValueError:
            age = 0
        o['recent'] += 0 <= age <= window
        if title:
            s = difflib.SequenceMatcher(None, ntitle(title), ntitle(r['title'])).ratio()
            if s == 1:
                o['block'].append(f"same title: {r['title']} ({r['date']}, {r['status']})")
            elif s >= .8:
                o['similar'].append(f"{r['title']} ({s:.2f}, {r['status']})")
    b = blocked(co, title)
    if b:
        o['block'].append(b)
    if o['recent'] >= 3:
        o['flags'].append(f"{o['recent']} applications in {window} days: User must approve before another")
    if o['similar']:
        o['flags'].append('similar title already applied')
    o['block'] = list(dict.fromkeys(o['block']))
    o['verdict'] = 'BLOCK' if o['block'] else 'REVIEW' if o['flags'] else 'OK'
    return o


# ---------- posting fetch (public job-board APIs, no login, cached) ----------
def strip(h):
    h = html.unescape(h or '')
    h = re.sub(r'(?is)<(script|style).*?</\1>', '', h)
    h = re.sub(r'(?i)<(br|/p|/li|/h\d|/div|/ul)[^>]*>', '\n', h)
    t = html.unescape(re.sub(r'<[^>]+>', ' ', h))
    return re.sub(r'\n\s*\n+', '\n', re.sub(r'[ \t\xa0]+', ' ', t)).strip()


def _j(u):
    return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=25).read().decode('utf-8'))


PAY = re.compile(r'\$\s?(\d{2,3}(?:,\d{3})|\d{2,3}k)(?:\.\d+)?\s*(?:USD)?\s*(?:/ ?(?:yr|year))?\s*(?:-|–|—|to|and)\s*(?:USD ?)?\$?\s?(\d{2,3}(?:,\d{3})|\d{2,3}k)', re.I)
_boards = {}


def fetch(url, company=''):
    CACHE.mkdir(exist_ok=True)
    p = CACHE / (hashlib.md5((curl(url) + reqid(url)).encode()).hexdigest() + '.json')
    if p.exists():
        return json.loads(p.read_text(encoding='utf-8'))
    a, d = ats(url), None
    try:
        if a == 'gh':
            m = re.search(r'for=([^&]+)&token=(\d+)', url) or re.search(r'greenhouse\.io/(?!embed)([^/]+)/jobs/(\d+)', url)
            if m:
                j = _j(f'https://boards-api.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}?pay_transparency=true')
                pay = (j.get('pay_input_ranges') or [{}])[0]
                d = dict(title=j['title'], location=j['location']['name'], text=strip(j['content']), smin=(pay.get('min_cents') or 0) // 100, smax=(pay.get('max_cents') or 0) // 100)
        elif a == 'lever':
            m = re.search(r'lever\.co/([^/]+)/([0-9a-f-]{36})', url)
            j = _j(f'https://api.lever.co/v0/postings/{m[1]}/{m[2]}')
            s = j.get('salaryRange') or {}
            body = j.get('description', '') + ''.join(f"<p>{l['text']}</p>{l['content']}" for l in j.get('lists', [])) + j.get('additional', '')
            d = dict(title=j['text'], location=(j.get('categories') or {}).get('location', ''), text=strip(body), smin=s.get('min') or 0, smax=s.get('max') or 0)
        elif a == 'ashby':
            m = re.search(r'ashbyhq\.com/([^/]+)/([0-9a-f-]{36})', url)
            if m[1] not in _boards:
                _boards[m[1]] = _j(f'https://api.ashbyhq.com/posting-api/job-board/{m[1]}?includeCompensation=true')['jobs']
            for j in _boards[m[1]]:
                if j['id'] == m[2]:
                    d = dict(title=j['title'], location=j.get('location', '') + (' remote' if j.get('isRemote') else ''), text=strip(j.get('descriptionHtml', '')), smin=0, smax=0, pay=(j.get('compensation') or {}).get('compensationTierSummary') or '')
        elif a == 'sr':
            m = re.search(r'smartrecruiters\.com/([^/]+)/(\d{10,})', url)
            j = _j(f'https://api.smartrecruiters.com/v1/companies/{m[1]}/postings/{m[2]}')
            sec = j['jobAd']['sections']
            body = ''.join(f"<p>{v.get('title', '')}</p>{v.get('text', '')}" for v in sec.values() if isinstance(v, dict))
            d = dict(title=j['name'], location=j['location'].get('city', ''), text=strip(body), smin=0, smax=0)
    except Exception as e:
        return dict(error=f'{type(e).__name__}: {e}'[:120])
    if not d:
        return dict(error='CLOSED or unsupported site: pass --file posting.txt')
    if not d['smin']:
        s = PAY.search((d.get('pay') or '') + '\n' + d['text'])
        if s:
            v = lambda x: int(x.lower().replace('k', '000').replace(',', ''))
            d['smin'], d['smax'] = v(s[1]), v(s[2])
    d.update(url=url, company=company)
    p.write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')
    return d


# ---------- screening ----------
PREF = re.compile(r'prefer|nice to have|\bplus\b|bonus|ideal|desir|not required|helpful|advantage', re.I)
HEADP = re.compile(r'^(preferred|nice to have|bonus|desired|ideal|pluses)', re.I)
HEADR = re.compile(r'^(minimum|required|requirements|qualifications|must have|what you.ll (need|bring|do)|basic|you have|who you are|about you|responsibilit)', re.I)
EQUIV = re.compile(r'equivalent|or (related|relevant|comparable|commensurate) (work |professional )?experience|in lieu|or experience|and/or|combination of', re.I)
DEG = re.compile(r"bachelor|\bBA/BS\b|\bBS/BA\b|\bB\.[AS]\.|\b(?:BA|BS)\b(?= (?:degree|in|or)\b)|undergraduate degree|college degree|university degree|(?:four|4)[- ]year degree|\bdegree in\b|advanced degree|master.?s degree|baccalaureate", re.I)
NUM = dict(one=1, two=2, three=3, four=4, five=5, six=6, seven=7, eight=8, ten=10)
_n = r'(\d{1,2}|one|two|three|four|five|six|seven|eight|ten)'
YR = re.compile(r'(?<![\d$,.])' + _n + r'\s*(?:\(\d+\))?\s*\+?\s*(?:(?:-|–|—|to|or)\s*' + _n + r'\s*(?:\(\d+\))?\s*\+?)?\s*(?:or more |plus )?\+?\s*(?:years?|yrs)\b', re.I)
NOTEXP = re.compile(r'years? (of age|old)|founded|history|for (over|more than)|past|last \d|in business|anniversar|vest|we.ve|our company|next|lease|residen', re.I)
ISEXP = re.compile(r'experien|work|background|\brole\b|in an?\b|industry|using|with', re.I)


def lines(t):
    sec, out = '', []
    for l in re.split(r'\n|(?<=[a-z\)])\.\s+(?=[A-Z])|;\s|•', t or ''):
        l = l.strip(' -*\t')
        if not l:
            continue
        if len(l) < 70:
            if HEADP.search(l):
                sec = 'pref'
            elif HEADR.search(l):
                sec = 'req'
        out.append((l, sec == 'pref' or bool(PREF.search(l))))
    return out


RANK = dict(none=0, preferred=1, equivalent=2, required=3, mandatory=4)


def education(t):
    best = ('none', '')
    for l, p in lines(t):
        if not DEG.search(l) or re.search(r'degree of (?!bach)|high degree|tuition|reimburse|regardless of', l, re.I):
            continue
        if EQUIV.search(l):
            k = 'equivalent'
        elif p:
            k = 'preferred'
        elif re.search(r'licens|must (have|hold|possess)|is required|mandatory|degree required|conferred', l, re.I):
            k = 'mandatory'
        else:
            k = 'required'
        if RANK[k] > RANK[best[0]]:
            best = (k, l[:160])
    return best


def experience(t):
    """Largest mandatory minimum and largest preferred minimum, each with its line."""
    req, pref = [], []
    for l, p in lines(t):
        for m in YR.finditer(l):
            ctx = l[max(0, m.start() - 40):m.end() + 75]
            if NOTEXP.search(ctx) or not ISEXP.search(ctx):
                continue
            n = NUM.get(m[1].lower()) or int(m[1])
            if n <= 20:
                (pref if p else req).append((n, l[:160]))
    return (max(req) if req else (0, '')), (max(pref) if pref else (0, ''))


ROLE = [(r'data analyst|business intelligence|\bbi\b|reporting|analytics|data (operations|quality|governance|specialist|associate|coordinator)', 30),
        (r'intelligence|risk analyst|research (analyst|associate)|geopolit|security analyst|osint|threat|investigat', 27),
        (r'business analyst|operations analyst|business operations|automation|systems analyst|implementation|process|data', 26),
        (r'program|project (coordinator|analyst)|operations (associate|coordinator|specialist)|policy|coordinator|analyst', 22),
        (r'compliance|onboarding|support specialist|associate', 15)]
LOWROLE = re.compile(r'sales|account (manager|executive)|business development|recruit|accountant|accounting|investment bank|equity research|fund (operations|accounting)|portfolio manage|underwrit|\btax\b|actuar|attorney|paralegal|nurse|\bengineer|brand|events?\b|marketing|private (equity|debt|credit)|trader', re.I)
SENIOR = re.compile(r'\b(senior|sr\.?|lead|manager|director|head|principal|vp|vice president|chief)\b', re.I)
SKILL = {r'\bsql\b': 6, r'ssrs': 4, r'power bi|tableau|looker|dashboard': 4, r'excel\b|spreadsheet': 4, r'python': 3, r'\bvba\b|automat': 2, r'report': 3, r'data (quality|validation|integrity)|\bqa\b|reconcil': 3}
RESP = {r'insurance': 5, r'stakeholder|cross.functional|partner with': 3, r'research': 3, r'coordinat|logistics|schedul': 3, r'document|process improvement|workflow': 3, r'international|geopolit|diplom|government|policy|russian|hebrew': 4, r'analy[sz]': 3, r'integrat|migration|implementation': 3}
LIC = re.compile(r'[^.\n]{0,80}(?:permanent civil service|permanent in the|serving permanently|(?:must|required)[^.\n]{0,40}(?:series (?:7|63|65|66)|bar admission|\bcpa\b)|(?:series (?:7|63|65|66)|\bcpa\b)[^.\n]{0,30}required)[^.\n]{0,60}', re.I)
CLR = re.compile(r'active .{0,20}clearance|(secret|ts/sci) clearance (is )?required|must (hold|possess) .{0,20}clearance', re.I)


def location_ok(loc, t):
    if re.search(r'new york|nyc|manhattan|brooklyn|queens|bronx|jersey city|newark|staten', loc or '', re.I):
        return 5, 'NYC area'
    if re.search(r'remote', loc or '', re.I):
        if re.search(r'canada|europe|emea|uk\b|united kingdom|india|latam|germany|brazil|mexico|apac', loc, re.I) and not re.search(r'\bus\b|usa|united states', loc, re.I):
            return 0, loc
        return 5, 'remote'
    if re.search(r'fully remote|remote[- ](first|position|role)|work remotely', (t or '')[:2500], re.I):
        return 4, 'remote (text)'
    return (2, 'not stated') if not loc else (0, loc)


def screen(d, on=None):
    title, t = d.get('title', ''), d.get('text', '')
    if len(t) < 300:
        return dict(title=title, company=d.get('company', ''), score=0, risk='UNKNOWN', decision='MANUAL REVIEW', reasons=['posting text missing: read it first'], education='unknown', years=0, years_pref=0, location='', salary='', parts={})
    tl, my, reasons = t.lower(), years_data(on), []
    edu, eq = education(t)
    (yr, yq), (yp, _) = experience(t)
    low, sm = LOWROLE.search(title), SENIOR.search(title)
    fit = next((w for rx, w in ROLE if re.search(rx, title, re.I)), 8)
    if low:
        fit = min(fit, 10)
        reasons.append(f'deprioritized role: {low.group(0)}')
    tech = min(20, sum(v for k, v in SKILL.items() if re.search(k, tl)))
    resp = min(20, sum(v for k, v in RESP.items() if re.search(k, tl)))
    sen = 2 if sm else 3 if yr >= 3 else 9 if yr == 2 else 15 if yr == 1 or re.search(r'entry.level|junior|\bjr\b|associate|new grad|early career', title + ' ' + tl[:800], re.I) else 13
    edp = dict(none=10, preferred=10, equivalent=7, required=2, mandatory=0)[edu]
    lp, loc = location_ok(d.get('location'), t)
    score, risk = fit + tech + resp + sen + edp + lp, 0
    if edu in ('required', 'mandatory'):
        risk = 2
        reasons.append(f'degree {edu}: "{eq}"')
    elif edu == 'equivalent':
        risk = 1
        reasons.append(f'degree or equivalent: "{eq}"')
    if yr >= 3:
        risk = 2
        reasons.append(f'{yr}+ years required (verified {my}): "{yq}"')
    elif yr > my:
        risk = max(risk, 1)
        reasons.append(f'{yr} years required (verified {my}): "{yq}"')
    if yp >= 3 and yr < 3:
        reasons.append(f'{yp}+ years preferred, not required')
    if re.search(r'university grad|new grad|recent graduate|campus|summer analyst', title, re.I):
        risk = 2
        reasons.append('new graduate program: check the degree rule')
    if sm:
        risk = 2
        reasons.append(f'senior title: {sm.group(0)}')
    c, m = CLR.search(t), LIC.search(t)
    if c:
        risk = 2
        reasons.append('active clearance: "' + c.group(0)[:80] + '"')
    if m:
        risk = 2
        reasons.append('license or civil service rule: "' + m.group(0).strip()[:140] + '"')
    if lp == 0:
        risk = 2
        reasons.append(f'location: {loc}')
    if d.get('smax') and d['smax'] < 75000:
        reasons.append(f"top of pay ${d['smax']:,} is under the user's $75,000 minimum")
    # User, Dec 7: the Acme Data Consulting client plan is off; MGA and IMS jobs are allowed again (replaces the Dec 4 skip).
    dec = 'APPLY NOW' if score >= 80 else 'WORTH APPLYING' if score >= 65 else 'MANUAL REVIEW' if score >= 50 else 'SKIP'
    if risk == 2:  # high risk overrides the score and never becomes an automatic apply
        dec = 'SKIP' if (sm or yr >= 3 or edu == 'mandatory' or lp == 0 or score < 65) else 'MANUAL REVIEW'
    pay = f"{d['smin']}-{d['smax']}" if d.get('smin') else ''
    return dict(title=title, company=d.get('company', ''), score=score, risk=['LOW', 'MEDIUM', 'HIGH'][risk], decision=dec, education=edu, years=yr, years_pref=yp, location=loc, salary=pay,
                parts=dict(experience=fit, technical=tech, responsibilities=resp, seniority=sen, education=edp, location=lp), reasons=reasons)


# ---------- salary ----------
def salary(smin=0, smax=0, required=False, kind='number'):
    if not required:
        return dict(answer='', action='leave blank (optional)')
    if smin and smax and smin > smax:
        return dict(answer=None, action='WAITING ON USER: posted range looks wrong')
    if smax and smax < 1000:  # hourly rate (User, Dec 4: hourly/contract/part-time remote at $25/hr or more is fine)
        if smax < 25:
            return dict(answer=None, action='SKIP: hourly top under $25/hr')
        lo = max(smin or smax, 25)
        return dict(answer=f'{lo}-{smax}' if kind == 'range' else round(lo + .6 * (smax - lo)), action='hourly, inside posted range')
    if smax and smax < 75000:
        return dict(answer=None, action='WAITING ON USER: posted maximum is under 75,000')
    if smin and smax:
        v = min(smax, max(smin, 75000, int(round((smin + .6 * (smax - smin)) / 1000) * 1000)))
        return dict(answer=f'{max(smin, 75000)}-{smax}' if kind == 'range' else v, action='inside posted range')
    if kind == 'range':
        return dict(answer=None, action='WAITING ON USER: range asked, none posted')
    if smin:
        return dict(answer=max(smin, 85000), action='at or above posted minimum')
    return dict(answer=85000, action="no posted range: the user's default")


# ---------- answers ----------
FIELD = re.compile(r'bank|invest|\baml\b|\bkyc\b|complian|sales|market|manag|\blead|legal|health|fintech|tableau|salesforce|java\b|supervis|customer|\blaw\b|account|product|engineer|machine learning|python|power ?bi|crypto|trading|risk|policy|research|project', re.I)


def _lib():
    p = ROOT / 'answer_library.json'
    if not p.exists():
        p = ROOT / 'answer_library.example.json'
    return json.loads(p.read_text(encoding='utf-8'))


def qkey(L):
    return re.sub(r'[^a-z0-9]+', ' ', L.lower()).strip()


def approved():
    p = ROOT / 'answers_approved.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}


def resolve(fields, job=None):
    """fields: [{id,label,type,options,required,value}] -> {fill, waiting, skipped, ready}. Unknown = waiting, never guessed."""
    lib, ok, job = _lib(), approved(), job or {}
    fill, wait, skip = [], [], []
    for f in fields:
        L = re.sub(r'\s+', ' ', f.get('label', '')).strip(' *')
        opts, req, typ, fid = f.get('options') or [], bool(f.get('required')), f.get('type', 'text'), f.get('id')

        def stop(why):
            (wait if req else skip).append(dict(id=fid, label=L[:200], options=opts[:12], why=why))

        def put(v, why):
            fill.append(dict(id=fid, label=L[:80], value=str(v), why=why))

        if typ == 'file':
            skip.append(dict(id=fid, label=L[:80], options=[], why='resume upload step'))
            continue
        if qkey(L) in ok:
            e = ok[qkey(L)]
            if e.get('scope') in ('', 'all', None) or core_same(e['scope'], job.get('company', '')):
                v = e['answer']
                if opts:
                    o = [x for x in opts if x.strip().lower() == v.strip().lower()]
                    if not o:
                        stop('approved answer is not one of the options')
                        continue
                    v = o[0]
                put(v, 'approved by user')
                continue
        ed = re.match(r'(start|end) date (month|year)', L, re.I)
        if ed:  # education block only (Greenhouse ids look like start-month--0); anything else is work history
            if re.match(r'(start|end)-(month|year)--0$', str(fid or '')):
                v = {('start', 'month'): 'August', ('start', 'year'): '2021', ('end', 'month'): 'May', ('end', 'year'): '2023'}[ed[1].lower(), ed[2].lower()]
                put(v, 'school dates') if not opts or v in opts else stop('school date option missing')
            else:
                stop('date field: confirm which entry it belongs to')
            continue
        if re.search('veteran', L, re.I) and opts:
            o = [x for x in opts if re.search(r'not a protected veteran', x, re.I)]
            if len(o) == 1:
                put(o[0], 'protected_vet')
                continue
        if re.search(r'^if you (chose|answered|selected)', L, re.I):
            stop('follow-up question')
            continue
        A = next((x for x in lib if re.search(x['pattern'], L, re.I)), None)
        if A and A['id'] in ('gender', 'eeo') and not opts:
            stop('demographic text box: blank unless required')
            continue
        if not A:
            stop('no approved answer')
            continue
        i, v = A['id'], A['answer']
        rx = A.get('option')
        if i == 'onsite' and job.get('location') == 'NYC area':
            v, rx = 'Yes', r'^yes\b'
        elif i == 'prev_applied' and job.get('company'):
            n = history(job['company'])['total']
            if n:
                stop(f'log shows {n} earlier applications')
                continue
            v, rx = 'No', r'^no\b'
        elif A['human'] or not A['auto']:
            stop(f"{i}: {A.get('note', 'needs User')}")
            continue
        if typ == 'checkbox' and not opts:
            stop('single checkbox: verify its meaning')
            continue
        if i in ('bachelors', 'highest_ed', 'degree_dd', 'enrolled') and not req:
            skip.append(dict(id=fid, label=L[:80], options=[], why='degree question optional: blank'))
            continue
        if i == 'gpa' and not req:
            skip.append(dict(id=fid, label=L[:80], options=[], why='GPA optional: blank'))
            continue
        if v == '@years_data':
            y = years_data()
            if FIELD.search(L):
                stop(f'years in a specific field; verified data work is {y}')
                continue
            if opts:
                o = []
                for x in opts:
                    n = [int(z) for z in re.findall(r'\d+', x)]
                    if not n:
                        continue
                    if re.search(r'less|under|<', x, re.I):
                        hit = y < n[0]
                    elif re.search(r'\+|more|over', x, re.I):
                        hit = y >= n[0]
                    else:
                        hit = n[0] <= y <= n[-1]
                    if hit:
                        o.append(x)
                if len(o) != 1:
                    stop(f'years options unclear; verified {y}')
                    continue
                put(o[0], 'years')
            else:
                put(y, 'years')
            continue
        if v == '@salary':
            s = salary(job.get('smin', 0), job.get('smax', 0), req, 'range' if re.search(r'\brange\b', L, re.I) and typ != 'number' else 'number')
            if s['answer'] == '':
                skip.append(dict(id=fid, label=L[:80], options=[], why=s['action']))
            elif s['answer'] is None:
                stop(s['action'])
            elif opts:
                stop(f"salary dropdown; target {s['answer']}")
            else:
                put(s['answer'], s['action'])
            continue
        if i == 'finserv' and (opts or typ in ('radio', 'select')):
            stop('finserv yes/no')
            continue
        if opts:
            o = [x for x in opts if x.strip().lower() == str(v).lower()] or [x for x in opts if re.search(rx or '^' + re.escape(str(v)) + '$', x.strip(), re.I)]
            if len(o) != 1:
                stop(f"{i}: {len(o)} options match '{v}'")
                continue
            v = o[0]
        put(v, i)
    return dict(fill=fill, waiting=wait, skipped=skip, ready=not wait)


def core_same(a, b):
    return nco(a) == nco(b)


def validate(plan, fields):
    """fields: the form re-read after filling. Returns a list of problems (empty = clean)."""
    by, bad = {f.get('id'): f for f in fields}, []
    norm = lambda x: re.sub(r'\W', '', str(x or '').lower())
    for x in plan['fill']:
        g = by.get(x['id'])
        if g is None:
            bad.append(f"missing field: {x['label']}")
        elif norm(g.get('value')) != norm(x['value']):
            bad.append(f"{x['label']}: form has '{g.get('value')}', expected '{x['value']}'")
    for f in fields:
        if f.get('required') and not f.get('value'):
            bad.append(('file missing: ' if f.get('type') == 'file' else 'required and empty: ') + f.get('label', '')[:80])
        if f.get('error'):
            bad.append('error: ' + f['error'][:80])
        if re.search(r'ambassador.s bureau', str(f.get('value', '')), re.I):
            bad.append('forbidden text in ' + f.get('label', '')[:50])
    return bad


def state(update=None):
    s = json.loads(STATE.read_text(encoding='utf-8')) if STATE.exists() else dict(current=None, last_step='', browser={}, jobs={}, waiting_on_ben=[], errors=[])
    if update:
        s.update(update)
        s['updated'] = datetime.datetime.now().isoformat(timespec='minutes')
        replace(STATE, json.dumps(s, indent=1, ensure_ascii=False))
    return s
