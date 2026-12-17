r"""Job bot CLI. Nothing here submits an application.
  python tools\bot\bot.py screen URL "Company"            fetch + score + duplicate check (or --file posting.txt --title T)
  python tools\bot\bot.py queue jobs.csv [--max 60]        screen a list, write queue.csv (best first)
  python tools\bot\bot.py history "Company" ["Title"] [URL]
  python tools\bot\bot.py plan form.json URL "Company"     answers for a form read by form.js (prints the fill plan)
  python tools\bot\bot.py check form_after.json            compare the filled form with the plan
  python tools\bot\bot.py ready URL "Company" "resume.pdf" review block, state READY FOR USER (refused if problems remain)
  python tools\bot\bot.py confirm URL                      only after User says he submitted it: logs the row
  python tools\bot\bot.py wait URL "Company" "Title" "reason" WAITING ON USER
  python tools\bot\bot.py approve "Question" "Answer" ["Company"]  save the user's answer so it is never asked again
  python tools\bot\bot.py status | report | enrich | tokens
"""
import sys, json, csv, re, datetime, collections, glob, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import core
from core import ROOT, rows, save, fetch, screen, history, resolve, validate, state, reqid, nco, curl

sys.stdout.reconfigure(encoding='utf-8')
COLS = ['req_id', 'salary_range', 'fit_score', 'degree_req', 'experience_req', 'screening_risk', 'salary_answer',
        'rejection_date', 'days_to_rejection', 'rejection_reason', 'employer_count']
PLAN = ROOT / 'current_plan.json'


def jid(url):
    return reqid(url) or curl(url)


def getjob(url, co, args):
    if '--file' in args:
        t = Path(args[args.index('--file') + 1]).read_text(encoding='utf-8')
        return dict(title=args[args.index('--title') + 1] if '--title' in args else '', text=t, location=args[args.index('--loc') + 1] if '--loc' in args else '', url=url, company=co)
    return fetch(url, co)


def do_screen(url, co, args):
    d = getjob(url, co, args)
    if 'error' in d:
        return d, dict(decision='MANUAL REVIEW', risk='UNKNOWN', score=0, reasons=[d['error']], education='unknown', years=0, title='', salary='', location=''), dict(verdict='?', block=[], flags=[])
    s, h = screen(d), history(co, d['title'], url)
    if h['block']:
        s['decision'] = 'SKIP'
        s['reasons'] = ['DUPLICATE OR BLOCKED: ' + '; '.join(h['block'][:3])] + s['reasons']
    elif h['verdict'] == 'REVIEW' and s['decision'] in ('APPLY NOW', 'WORTH APPLYING'):
        s['decision'] = 'MANUAL REVIEW'
        s['reasons'] = h['flags'] + s['reasons']
    return d, s, h


def show(s, h):
    print(f"{s['decision']} | score {s['score']} | risk {s['risk']} | {s.get('company', '')} | {s['title']} | {s['location']} | pay {s['salary'] or 'none posted'}")
    print(f"degree: {s['education']} | years required: {s['years']} | employer applications: {h.get('recent', '?')} in 90 days, {h.get('rejections', '?')} rejected")
    for r in s['reasons'][:8]:
        print(' -', r)


def main(a):
    cmd = a[0]
    if cmd in ('plan', 'check', 'ready', 'confirm', 'wait', 'approve', 'enrich'):
        core.hold()
    if cmd == 'screen':
        d, s, h = do_screen(a[1], a[2] if len(a) > 2 and not a[2].startswith('--') else '', a)
        show(s, h)
        if 'error' not in d:
            st = state()
            st['jobs'][jid(a[1])] = dict(url=a[1], company=s.get('company') or (a[2] if len(a) > 2 else ''), title=s['title'], step='SCREENED', decision=s['decision'], risk=s['risk'], score=s['score'])
            state(dict(current=jid(a[1]), last_step='screen', jobs=st['jobs']))
    elif cmd == 'queue':
        mx = int(a[a.index('--max') + 1]) if '--max' in a else 60
        src = [r for r in rows(ROOT / a[1]) if not re.match(r'APPLIED|SKIPPED|CLOSED', r.get('status', ''))]
        out = []
        for r in src:
            h = history(r['company'], r['title'], r['url'])
            if h['block']:
                continue
            if len(out) >= mx:
                break
            d, s, h = do_screen(r['url'], r['company'], [])
            if 'error' in d:
                out.append(dict(decision='UNREAD', score=0, risk='UNKNOWN', company=r['company'], title=r['title'], url=r['url'], degree='', years='', pay='', why=d['error']))
            else:
                out.append(dict(decision=s['decision'], score=s['score'], risk=s['risk'], company=r['company'], title=s['title'], url=r['url'], degree=s['education'], years=s['years'], pay=s['salary'], why=' / '.join(s['reasons'][:3])))
        order = ['APPLY NOW', 'WORTH APPLYING', 'MANUAL REVIEW', 'UNREAD', 'SKIP']
        out.sort(key=lambda r: (order.index(r['decision']), -r['score']))
        if out:
            save(out, ROOT / 'queue.csv')
        print(collections.Counter(r['decision'] for r in out), '-> queue.csv')
        for r in out[:15]:
            if r['decision'] in order[:3]:
                print(r['decision'], r['score'], r['risk'], '|', r['company'], '|', r['title'])
    elif cmd == 'history':
        h = history(*a[1:4])
        print(json.dumps(h, ensure_ascii=False, indent=1))
    elif cmd == 'plan':
        fields = json.loads(Path(a[1]).read_text(encoding='utf-8'))
        d, s, h = do_screen(a[2], a[3], a)
        job = dict(company=a[3], location=s['location'], smin=d.get('smin', 0), smax=d.get('smax', 0))
        p = resolve(fields, job)
        PLAN.write_text(json.dumps(dict(p, url=a[2], company=a[3]), ensure_ascii=False, indent=1), encoding='utf-8')
        print('FILL', json.dumps({x['id']: x['value'] for x in p['fill']}, ensure_ascii=False))
        for w in p['waiting']:
            print('WAITING ON USER:', w['label'], '| options:', w['options'], '|', w['why'])
        st = state()
        key = jid(a[2])
        st['jobs'].setdefault(key, dict(url=a[2], company=a[3], title=s['title']))
        st['jobs'][key].update(step='PLANNED', filled=len(p['fill']), waiting=[dict(q=w['label'], options=w['options'], why=w['why']) for w in p['waiting']])
        state(dict(current=key, last_step='plan', jobs=st['jobs']))
    elif cmd == 'check':
        p = json.loads(PLAN.read_text(encoding='utf-8'))
        bad = validate(p, json.loads(Path(a[1]).read_text(encoding='utf-8')))
        st = state()
        key = jid(p['url'])
        st['jobs'][key].update(step='CHECKED', problems=bad)
        state(dict(last_step='check', jobs=st['jobs']))
        print('OK' if not bad else '\n'.join('PROBLEM: ' + b for b in bad))
    elif cmd == 'ready':
        url, co, res = a[1], a[2], a[3]
        d, s, h = do_screen(url, co, a)
        st = state()
        j = st['jobs'].get(jid(url), {})
        probs = list(j.get('problems', ['form was not checked'])) + ['unanswered: ' + w['q'] for w in j.get('waiting', [])]
        if h['block']:
            probs += h['block']
        if not (ROOT / 'resumes' / res).exists():
            probs.append('resume file not found: ' + res)
        print('\n'.join([f'Employer: {co}', f"Job title: {s['title'] or j.get('title', '')}", f"Requisition: {jid(url)}", f"Salary: {s['salary'] or 'none posted'}", f"Location: {s['location']}", f"Fit score: {s['score']}", f"Automatic rejection risk: {s['risk']}",
                         f"Education requirement: {s['education']}", f"Experience requirement: {s['years']} years", f'Resume attached: {res}', f"Earlier applications here (90 days): {h.get('recent', '?')}", f"Unanswered questions: {len(j.get('waiting', []))}", 'Potential problems: ' + ('; '.join(probs + s['reasons'][:3]) or 'none')]))
        j.update(url=url, company=co, title=s['title'] or j.get('title', ''), resume=res, step='WAITING ON USER' if probs else 'READY FOR USER', score=s['score'], risk=s['risk'], education=s['education'], years=s['years'], salary=s['salary'])
        st['jobs'][jid(url)] = j
        state(dict(last_step='ready', jobs=st['jobs']))
        print('=>', j['step'])
    elif cmd == 'confirm':
        st = state()
        j = st['jobs'].get(jid(a[1]))
        if not j or j.get('step') != 'READY FOR USER':
            sys.exit('REFUSED: this job is not READY FOR USER')
        h = history(j['company'], j['title'], j['url'])
        if h['block']:
            sys.exit('REFUSED: ' + '; '.join(h['block']))
        rs = rows()
        n = dict.fromkeys(rs[0], '')
        n.update(date=datetime.date.today().isoformat(), company=j['company'], title=j['title'], url=j['url'], resume=j['resume'], status='SUBMITTED', notes='Submitted by user; he confirmed it', req_id=reqid(j['url']), salary_range=j.get('salary', ''), fit_score=j['score'], degree_req=j['education'], experience_req=j['years'], screening_risk=j['risk'])
        save(rs + [n])
        j['step'] = 'SUBMITTED'
        state(dict(last_step='confirm', jobs=st['jobs']))
        print('logged', j['company'], '|', j['title'])
    elif cmd == 'wait':
        st = state()
        j = st['jobs'].setdefault(jid(a[1]), {})
        j.update(url=a[1], company=a[2], title=a[3], step='WAITING ON USER', reason=a[4])
        state(dict(last_step='wait', jobs=st['jobs']))
        print('waiting', a[2])
    elif cmd == 'approve':
        p = ROOT / 'answers_approved.json'
        x = core.approved()
        x[core.qkey(a[1])] = dict(question=a[1], answer=a[2], scope=a[3] if len(a) > 3 else 'all', source='User, ' + datetime.date.today().isoformat())
        p.write_text(json.dumps(x, indent=1, ensure_ascii=False), encoding='utf-8')
        print('saved', len(x))
    elif cmd == 'status':
        st = state()
        for k in ('READY FOR USER', 'WAITING ON USER', 'PLANNED', 'CHECKED'):
            for j in st['jobs'].values():
                if j.get('step') == k:
                    print(k, '|', j['company'], '|', j['title'], '|', j.get('reason', '') or '; '.join(w['q'][:60] for w in j.get('waiting', [])))
        print('log', dict(collections.Counter(r['status'] for r in rows())))
    elif cmd == 'enrich':
        enrich('--nofetch' not in a)
    elif cmd == 'report':
        report()
    elif cmd == 'tokens':
        tokens(a[1:])
    else:
        print(__doc__)


def enrich(do_fetch=True):
    """Adds tracker fields to applied_log.csv. Only fills blanks; never changes existing columns."""
    rs = rows()
    cnt = collections.Counter(nco(r['company']) for r in rs if r['status'] in core.SENT)
    got = 0
    for r in rs:
        for c in COLS:
            r.setdefault(c, '')
        r['req_id'] = r['req_id'] or reqid(r['url'])
        r['employer_count'] = cnt[nco(r['company'])]
        n = r['notes']
        if not r['salary_answer']:
            m = re.search(r'(?:salary|comp|asked|min salary)[^;()]{0,30}?(?:USD )?\$?(\d{2,3},?\d{3}|\d{2,3}k)(?!.{0,3} default range)', n, re.I)
            r['salary_answer'] = m.group(1) if m else ''
        if r['status'] == 'REJECTED' and not r['rejection_date']:
            m = re.findall(r'rejection (?:email )?(?:received )?(?:on )?(2026-\d\d-\d\d|Nov \d{1,2})', n, re.I)
            if m:
                x = m[-1]
                r['rejection_date'] = x if x.startswith('2026') else f'2026-11-{int(x.split()[1]):02d}'
                if 'outside this log' not in n and 'not in this log' not in n and 'apply date unknown' not in n:
                    k = (datetime.date.fromisoformat(r['rejection_date']) - datetime.date.fromisoformat(r['date'])).days
                    r['days_to_rejection'] = k if k >= 0 else ''
        if r['status'] == 'REJECTED':
            r['rejection_reason'] = r['rejection_reason'] or 'not stated'
        if do_fetch and r['status'] in core.SENT and core.ats(r['url']) and not r['fit_score']:
            d = fetch(r['url'], r['company'])
            if 'error' not in d:
                s = screen(d)
                got += 1
                r.update(fit_score=s['score'], degree_req=s['education'], experience_req=s['years'], screening_risk=s['risk'], salary_range=s['salary'])
    save(rs)
    print('rows', len(rs), 'postings read', got)


def rate(g):
    n = len(g)
    k = sum(r['status'] == 'REJECTED' for r in g)
    return f'{k}/{n} ({100 * k // max(n, 1)}%)'


def report():
    rs = [r for r in rows() if r['status'] in core.SENT]
    print('All:', rate(rs))
    for col, name in (('degree_req', 'Degree requirement'), ('screening_risk', 'Screening risk')):
        print('##', name)
        for k in sorted({r[col] for r in rs}):
            print('  ', k or 'posting not readable', rate([r for r in rs if r[col] == k]))
    print('## Years required')
    for lab, fn in (('0 to 1', lambda y: y <= 1), ('2', lambda y: y == 2), ('3+', lambda y: y >= 3)):
        print('  ', lab, rate([r for r in rs if r['experience_req'] != '' and fn(int(r['experience_req']))]))
    print('## Fit score')
    for lo, hi in ((80, 101), (65, 80), (50, 65), (0, 50)):
        print(f'   {lo} to {hi - 1}', rate([r for r in rs if r['fit_score'] != '' and lo <= int(r['fit_score']) < hi]))
    fam = [('data/BI/analytics', r'data|analytics|\bbi\b|insight|reporting'), ('intel/risk/research', r'intelligence|risk|research|threat|fraud|investigat'), ('compliance/AML', r'complian|aml|regulat|kyc|due diligence|surveillance'), ('finance/fund', r'fund|invest|financ|equity|portfolio|credit|market'), ('operations/program', r'operation|program|project|coordinator'), ('customer/support/sales', r'customer|client|support|onboarding|implementation|account|sales|partnership')]
    g = collections.defaultdict(list)
    for r in rs:
        g[next((n for n, rx in fam if re.search(rx, r['title'], re.I)), 'other')].append(r)
    print('## Title family')
    for k, v in sorted(g.items(), key=lambda x: -len(x[1])):
        print('  ', k, rate(v), 'interview/review', sum(r['status'] in ('INTERVIEW', 'IN REVIEW') for r in v))
    g = collections.defaultdict(list)
    for r in rs:
        x = r['resume'].lower()
        k = 'ALT' if 'alt' in x.replace('standard', '') or x.startswith('alt candidate') else 'standard new version' if 'new version' in x else 'unknown' if not x or x == 'unknown' else 'standard other label'
        g[k].append(r)
    print('## Resume label (same file name was reused, so versions are only partly separable)')
    for k, v in g.items():
        print('  ', k, rate(v), 'interview/review', sum(r['status'] in ('INTERVIEW', 'IN REVIEW') for r in v))
    c, rej = collections.Counter(), collections.Counter()
    names = {}
    for r in rs:
        k = nco(r['company'])
        names[k] = r['company']
        c[k] += 1
        rej[k] += r['status'] == 'REJECTED'
    print('## Employers with 3+ applications (rejections)')
    print('  ', ', '.join(f'{names[k]} {v} ({rej[k]})' for k, v in c.most_common() if v >= 3))
    print('## Rejected more than once:', ', '.join(f'{names[k]} {v}' for k, v in rej.most_common() if v > 1))
    d = sorted(int(r['days_to_rejection']) for r in rs if r['days_to_rejection'] not in ('', None))
    print('## Days to rejection (known)', len(d), 'median', d[len(d) // 2] if d else '')
    low = []
    for r in rs:
        m, b = re.match(r'(\d+)-(\d+)', r['salary_range'] or ''), re.sub(r'\D', '', (r['salary_answer'] or '').replace('k', '000'))
        if m and b and int(b) < int(m[1]) and int(b) > 20000:
            low.append(f"{r['company']} | {r['title'][:40]}: asked {b}, posted {m[0]}")
    print('## Salary answers under the posted range', low or 'none found where both are known')


def tokens(a):
    """Measured from the agent transcripts: calls, mean context, and new (uncached) tokens, per session."""
    base = Path.home() / '.local/share/job-market-assistant/logs'
    for p in sorted(base.glob('*.jsonl'), key=os.path.getmtime)[-int(a[0]) if a else -4:]:
        seen = {}
        for l in open(p, encoding='utf-8'):
            if '"usage"' in l:
                try:
                    m = json.loads(l).get('message', {})
                except ValueError:
                    continue
                if m.get('id') and m.get('usage'):
                    seen[m['id']] = m['usage']
        ctx = [u.get('input_tokens', 0) + u.get('cache_read_input_tokens', 0) + u.get('cache_creation_input_tokens', 0) for u in seen.values()]
        ctx = [c for c in ctx if c]
        if ctx:
            new = sum(u.get('input_tokens', 0) + u.get('cache_creation_input_tokens', 0) for u in seen.values())
            print(p.name[:8], 'calls', len(ctx), 'first', ctx[0], 'mean', sum(ctx) // len(ctx), 'max', max(ctx), 'processed', sum(ctx), 'new', new)


if __name__ == '__main__':
    main(sys.argv[1:] or ['help'])
