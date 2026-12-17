"""Pacing, resume-hash and run log. Never opens a browser and never submits. Settings: pace.json. Log: application_runs.csv.
pace.py status | start URL "Company" "Title" resume.pdf | upload URL sha256 | labels URL form.json | reviewed URL
start ... --reapply allows one open repeat of a REJECTED job only.
pace.py knockout URL pass|fail "why" | custom URL done total | ready URL | prepared URL "note" | confirm URL "the user's words" | blocked URL "what" | skipped URL "why"
pace.py cleared URL "the user's words" (User finished the human check) | recover (after a crash)
pace.py finish URL fail|verification "note" (verification = blocked) | reset | manifest file.pdf | dryrun
Order: start, knockout, upload, labels, custom, ready, prepared. STOP: User reviews and submits; only his word allows confirm. One application at a time. Delays are fixed and configurable."""
import sys, json, csv, time, hashlib, datetime, re, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import core
CFG, RUNS, ST, MAN = core.ROOT / 'pace.json', core.ROOT / 'application_runs.csv', core.ROOT / ('pace_state_' + os.environ['PACE_WORKER'] + '.json' if os.environ.get('PACE_WORKER') else 'pace_state.json'), core.ROOT / 'resume_manifest.json'
# User, Dec 4 evening: parallel workers for non-gig jobs. Each worker sets PACE_WORKER=a/b/c (own open job and streak); claims are checked across all workers.
STATES = ('PREPARED', 'WAITING ON USER', 'SUBMITTED - USER CONFIRMED', 'BLOCKED', 'SKIPPED')
COLS = ['date', 'company', 'title', 'platform', 'url', 'resume_file', 'resume_sha256', 'uploaded_sha256', 'upload_matches', 'started', 'finished', 'seconds', 'result', 'warnings', 'knockout', 'custom_questions', 'review_status', 'ben_confirmation']
PLAT = [('greenhouse', 'Greenhouse'), ('ashbyhq', 'Ashby'), ('lever.co', 'Lever'), ('myworkday', 'Workday'), ('smartrecruiters', 'SmartRecruiters'), ('rippling', 'Rippling'), ('icims', 'iCIMS'), ('workable', 'Workable')]
SENS = re.compile(r'citizen|nationalit|clearance|authoriz|sponsor|visa|immigra|convict|criminal|felony|lawsuit|non-?compet|non-?solicit|restrict|agreement|export|\bitar\b|sanction|relative|family member|related to|conflict of interest|political|military|veteran|disab|terminated|background check|certify|attest|declare', re.I)


def load(p, d):
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else d


def put(p, v):
    core.replace(p, json.dumps(v, indent=1))


def sha(f):
    return hashlib.sha256(Path(f).read_bytes()).hexdigest()


def plat(u):
    return next((n for k, n in PLAT if k in u), 'other')


def stamp(t):
    return datetime.datetime.fromtimestamp(t).isoformat(timespec='seconds')


def logged_today(now):
    d = stamp(now)[:10]
    return sum(r['date'] == d and r['status'] in core.SENT for r in core.rows())


def gate(now, fin, streak, c, logged=0):
    """(seconds to wait, reason). 0 = go, -1 = stop. fin = epoch times of today's finished runs."""
    if streak >= c['max_failure_streak']:
        return -1, f"stopped: {streak} failures in a row, look before 'pace.py reset'"
    if c['daily_limit'] and max(len(fin), logged) >= c['daily_limit']:
        return -1, f"daily limit {c['daily_limit']} reached"
    if not fin:
        return 0, 'go'
    cool = len(fin) % c['cooldown_every'] == 0
    left = fin[-1] + c['cooldown_seconds' if cool else 'gap_seconds'] - now
    return (round(left), 'cooldown' if cool else 'gap') if left > 0 else (0, 'go')


NOREAPPLY = re.compile(r'coinbase|capital on tap|moonfare|datadog|maven|taboola|veeva|vestwell|(^|[^a-z])ramp([^a-z]|$)|shiftsmart', re.I)  # employer application limits


def reapply_ok(co, title, url):
    """User, Dec 1: one open repeat is allowed where every earlier application for this job was REJECTED. Holds and employer limits still block."""
    if core.blocked(co, title) or NOREAPPLY.search(co):
        return False
    k, rid, cu, ti = core.nco(co), core.reqid(url), core.curl(url), core.ntitle(title)
    M = [r for r in core.rows() if r['status'] in core.SENT and ((rid and core.reqid(r['url']) == rid) or (cu and core.curl(r['url']) == cu) or (core.nco(r['company']) == k and core.ntitle(r['title']) == ti))]
    return bool(M) and all(r['status'] == 'REJECTED' for r in M)


def today_runs(now, S):
    d = datetime.date.fromtimestamp(now)
    return sorted(t for t in S.get('finishes', []) if datetime.date.fromtimestamp(t) == d)


def runs():
    if not RUNS.exists():
        return []
    with open(RUNS, newline='', encoding='utf-8') as fh:
        return list(csv.DictReader(fh))


def last_run(url):
    return next((r for r in reversed(runs()) if r['url'] == url), None)


def write(o, result, now, c, warn='', confirm=''):
    match = o.get('uploaded') == o['sha256']
    W = [warn] if warn else []
    if not match and result != 'SKIPPED':
        W.append('UPLOAD MISMATCH OR UNCHECKED')
    row = dict(zip(COLS, [stamp(now)[:10], o['company'], o['title'], plat(o['url']), o['url'], o['file'], o['sha256'], o.get('uploaded', ''), 'yes' if match else 'no', stamp(o['start']), stamp(now), round(now - o['start']), result, '; '.join(W), o.get('knockout', 'not checked'), o.get('custom', 'not checked'), 'User reviewed' if o.get('reviewed') else 'waiting for user', confirm]))
    new = not RUNS.exists()
    with open(RUNS, 'a', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, COLS)
        if new:
            w.writeheader()
        w.writerow(row)
        fh.flush()
        os.fsync(fh.fileno())
    return W


def problems(o, now, c):
    if not o:
        return ['no application is open']
    p = []
    if not o.get('uploaded'):
        p.append('no uploaded hash recorded')
    elif o['uploaded'] != o['sha256']:
        p.append('uploaded file does not match the approved resume')
    if 'labels' not in o:
        p.append('form labels not checked')
    elif o['labels'] and c['sensitive_needs_review'] and not o.get('reviewed'):
        p.append('User must review: ' + '; '.join(o['labels']))
    if o.get('knockout', '') != 'pass':
        p.append('knockout questions not passed')
    if not o.get('custom'):
        p.append('custom questions not checked')
    if now - o['start'] < c['min_application_seconds']:
        p.append(f"wait {round(c['min_application_seconds'] - (now - o['start']))}s")
    return p


def key(url):
    return core.reqid(url) or core.curl(url)


def main(a, now=None):
    core.hold()
    now = now or time.time()
    S, c, cmd = load(ST, {}), load(CFG, {}), a[0]
    o = S.get('open')
    if cmd in ('upload', 'labels', 'reviewed', 'knockout', 'custom', 'prepared', 'blocked', 'skipped', 'finish') and (not o or o['url'] != a[1]):
        sys.exit('REFUSED: not the open application')
    if cmd == 'status':
        w, r = gate(now, today_runs(now, S), S.get('streak', 0), c, logged_today(now))
        print(json.dumps(dict(wait=w, reason=r, open=o and o['company'], today=max(len(today_runs(now, S)), logged_today(now)), streak=S.get('streak', 0))))
    elif cmd == 'start':
        if o:
            sys.exit('REFUSED: still open: ' + o['company'])
        if S.get('halt'):
            sys.exit('REFUSED: stopped at a human check on ' + S['halt']['company'] + '. User finishes it, then: cleared URL "his words"')
        prev = last_run(a[1])
        if prev and prev['result'] in ('PREPARED', 'BLOCKED', 'SUBMITTED - USER CONFIRMED') and '--again' not in a:
            sys.exit('REFUSED: already ' + prev['result'] + ' on ' + prev['finished'] + ' (--again only if User asks)')
        w, r = gate(now, today_runs(now, S), S.get('streak', 0), c, logged_today(now))
        if w:
            sys.exit(f'REFUSED: {r}' + (f', wait {w}s' if w > 0 else ''))
        h = core.history(a[2], a[3], a[1])
        if h['block'] and not ('--reapply' in a and reapply_ok(a[2], a[3], a[1])):
            sys.exit('REFUSED: ' + '; '.join(h['block']))
        f = Path(a[4])
        f = f if f.is_absolute() else core.ROOT / f
        d = sha(f)
        if d not in load(MAN, {}):
            sys.exit('REFUSED: not an approved resume file: ' + f.name)
        S.setdefault('claims', {})
        others = {}
        for f2 in core.ROOT.glob('pace_state*.json'):
            if f2 != ST and not f2.name.endswith('.bak_dec4'):
                others.update(load(f2, {}).get('claims', {}))
        if key(a[1]) in others and '--again' not in a:
            sys.exit('REFUSED: another worker claimed this job on ' + stamp(others[key(a[1])]))
        if key(a[1]) in S['claims'] and '--again' not in a:
            sys.exit('REFUSED: this job was already claimed on ' + stamp(S['claims'][key(a[1])]))
        S['claims'][key(a[1])] = now
        S['open'] = dict(url=a[1], company=a[2], title=a[3], file=f.name, sha256=d, start=now)
        put(ST, S)
        print('started', a[2], d[:12])
    elif cmd == 'upload':
        o['uploaded'] = a[2].lower()
        put(ST, S)
        print('match' if o['uploaded'] == o['sha256'] else 'MISMATCH, do not submit')
    elif cmd == 'labels':
        F = json.loads(Path(a[2]).read_text(encoding='utf-8'))
        o['labels'] = [x['label'][:100] for x in F if SENS.search(x.get('label') or '')]
        put(ST, S)
        print('sensitive:', o['labels'])
    elif cmd == 'reviewed':
        o['reviewed'] = True
        put(ST, S)
        print('review by user recorded')
    elif cmd == 'ready':
        p = problems(o if o and o['url'] == a[1] else None, now, c)
        print('NOT READY: ' + ' | '.join(p) if p else 'READY')
        sys.exit(bool(p))
    elif cmd == 'knockout':
        o['knockout'] = 'pass' if a[2] == 'pass' else 'fail: ' + (a[3] if len(a) > 3 else '')
        put(ST, S)
        print(o['knockout'])
    elif cmd == 'custom':
        o['custom'] = f'{a[2]} of {a[3]} answered'
        put(ST, S)
        print(o['custom'])
    elif cmd in ('prepared', 'blocked', 'skipped', 'finish'):
        if cmd == 'finish' and a[2] not in ('fail', 'verification'):
            sys.exit('REFUSED: a filled form is PREPARED, not submitted. Use prepared, then confirm after User says he submitted it')
        if cmd == 'prepared':
            p = problems(o, now, dict(c, sensitive_needs_review=False))
            if p:
                sys.exit('NOT PREPARED: ' + ' | '.join(p))
        ver = cmd == 'finish' and a[2] == 'verification'
        res = dict(prepared='PREPARED', blocked='BLOCKED', skipped='SKIPPED').get(cmd) or ('BLOCKED' if ver else 'WAITING ON USER')
        note = a[-1] if len(a) > (3 if cmd == 'finish' else 2) else ''
        W = write(o, res, now, c, note + ('; human verification step, left to User' if ver else ''))
        if ver:  # User, Dec 4 evening: a human check parks that job for user; the worker keeps going (no global halt)
            st = core.state()
            j = st['jobs'].setdefault(core.reqid(o['url']) or o['url'], {})
            j.update(url=o['url'], company=o['company'], title=o['title'], step='WAITING ON USER', reason='human check: User completes it')
            core.state(dict(jobs=st['jobs']))
        if res in ('BLOCKED', 'WAITING ON USER', 'SKIPPED'):
            S.get('claims', {}).pop(key(o['url']), None)
        S['open'] = None
        S['streak'] = S.get('streak', 0) + 1 if res in ('BLOCKED', 'WAITING ON USER') and not ver else S.get('streak', 0) if ver else 0
        S.setdefault('finishes', []).append(now)
        put(ST, S)
        print(res, '|', '; '.join(W), '| STOP: User reviews and submits' if res == 'PREPARED' else '| STOP' if res == 'BLOCKED' else '')
        if res == 'SKIPPED' or (res == 'BLOCKED' and not ver):
            print('CLOSE THIS TAB NOW (User, Dec 3: a page that is no longer needed gets closed):', o['url'])
        elif res in ('WAITING ON USER', 'BLOCKED'):
            print('KEEP THIS TAB OPEN only if the form is filled and User finishes it there; otherwise close it now:', o['url'])
    elif cmd == 'cleared':
        prev = last_run(a[1])
        if not prev or prev['result'] != 'BLOCKED' or len(a) < 3 or not a[2].strip():
            sys.exit("REFUSED: needs a BLOCKED job and the user's own words")
        prev.update(date=stamp(now)[:10], finished=stamp(now), result='WAITING ON USER', warnings='human check cleared by user: ' + a[2])
        with open(RUNS, 'a', newline='', encoding='utf-8') as fh:
            csv.DictWriter(fh, COLS).writerow(prev)
        if (S.get('halt') or {}).get('url') == a[1]:
            S['halt'] = None
        put(ST, S)
        print('cleared', prev['company'])
    elif cmd == 'recover':
        if not o:
            sys.exit('nothing open')
        write(o, 'WAITING ON USER', now, c, 'interrupted; check the tab, the log and Gmail before preparing again')
        S['open'] = None
        put(ST, S)
        print('interrupted job put on WAITING ON USER:', o['company'], '(needs --again to prepare)')
    elif cmd == 'confirm':
        prev = last_run(a[1])
        if not prev or prev['result'] not in ('PREPARED', 'WAITING ON USER', 'BLOCKED'):
            sys.exit('REFUSED: nothing prepared for this URL')
        if len(a) < 3 or not a[2].strip():
            sys.exit("REFUSED: give the user's own words saying he submitted it")
        prev.update(date=stamp(now)[:10], finished=stamp(now), result='SUBMITTED - USER CONFIRMED', review_status='User submitted', ben_confirmation=a[2])
        with open(RUNS, 'a', newline='', encoding='utf-8') as fh:
            csv.DictWriter(fh, COLS).writerow(prev)
        print('SUBMITTED - USER CONFIRMED', prev['company'])
        print('CLOSE THIS TAB NOW (User, Dec 3: close every tab once it is submitted):', a[1])
    elif cmd == 'reset':
        S['streak'] = 0
        put(ST, S)
        print('reset')
    elif cmd == 'manifest':
        m = load(MAN, {})
        m[sha(a[1])] = Path(a[1]).name
        put(MAN, m)
        print(m)
    elif cmd == 'dryrun':
        t, fin = now, []
        while len(fin) < 60:
            w, r = gate(t, fin, 0, c)
            if w < 0:
                print(r)
                break
            t += w
            print(f'{len(fin) + 1:2d} start +{round((t - now) / 60):4d} min ({r})')
            t += c['min_application_seconds']
            fin.append(t)


if __name__ == '__main__':
    main(sys.argv[1:])
