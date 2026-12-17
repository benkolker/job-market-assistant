"""Research + follow-up helper. NEVER sends anything and never scrapes LinkedIn.
  python tools/outreach/outreach.py due [--limit 25] [--min-age 7]    who to follow up with (submitted, no reply), ranked
  python tools/outreach/outreach.py research "Company" [--role "Title"]   public research card -> research/<company>.md
  python tools/outreach/outreach.py draft "Company"                    follow-up drafts (email + LinkedIn note) -> outreach_drafts/
  python tools/outreach/outreach.py log "Company" "Contact" channel status [note]   record what YOU did (sent, replied, no answer)
  python tools/outreach/outreach.py status                              outreach totals
Data: applied_log.csv (read only), outreach_log.csv (written by `draft` and `log`).
Rules (also in BOT_RULES.md): drafts only, you send them; no guessed email addresses; LinkedIn links are for you to open by hand;
max 2 contacts per company; nothing to a company that rejected you; follow-up stages at 7 and 21 days."""
import csv, datetime, html, json, os, re, sys, urllib.parse, urllib.request
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')); os.chdir(ROOT)
TODAY = datetime.date.today()
OUT_LOG = 'outreach_log.csv'
OUT_COLS = ['date', 'company', 'role', 'contact', 'channel', 'status', 'stage', 'note']
UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36'}
STAGES = ((7, 1), (21, 2))      # (days since applying, stage number)
FACT_LINE = os.environ.get('FOLLOWUP_LINE', 'My background is in data and operations work, including SQL and Excel automation.')
FIRST = os.environ.get('FOLLOWUP_NAME', 'User')
nco = lambda c: re.sub(r'[^a-z0-9]', '', re.sub(r'\(.*?\)|\b(inc|llc|llp|ltd|corp|co|group|pc)\b', '', str(c).lower()))
slug = lambda c: re.sub(r'[^a-z0-9]+', '-', str(c).lower()).strip('-')


def log_rows():
    return list(csv.DictReader(open('applied_log.csv', encoding='utf-8-sig')))


def out_rows():
    return list(csv.DictReader(open(OUT_LOG, encoding='utf-8-sig'))) if os.path.exists(OUT_LOG) else []


def add_out(**k):
    new = not os.path.exists(OUT_LOG)
    with open(OUT_LOG, 'a', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, OUT_COLS)
        if new:
            w.writeheader()
        w.writerow({c: k.get(c, '') for c in OUT_COLS})


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def due(limit=25, min_age=7):
    rows, outs = log_rows(), out_rows()
    rejected = {nco(r['company']) for r in rows if r['status'] == 'REJECTED'}
    interview = {nco(r['company']) for r in rows if r['status'] == 'INTERVIEW'}
    contacts = {}
    for o in outs:
        if o['status'] in ('DRAFTED', 'SENT', 'REPLIED', 'NO ANSWER'):
            contacts.setdefault(nco(o['company']), []).append(o)
    res = []
    for r in rows:
        if r['status'] != 'SUBMITTED':
            continue
        k = nco(r['company'])
        if k in rejected or k in interview:
            continue
        try:
            age = (TODAY - datetime.date.fromisoformat(r['date'])).days
        except ValueError:
            continue
        if age < min_age:
            continue
        done = max([int(o['stage'] or 0) for o in contacts.get(k, []) if o['stage'].isdigit()] or [0])
        want = max([s for d, s in STAGES if age >= d] or [0])
        if want <= done:
            continue
        if len({o['contact'] for o in contacts.get(k, [])}) >= 2:
            continue
        res.append((num(r.get('fit_score')), age, want, r))
    res.sort(key=lambda t: (-t[0], -t[1]))
    seen, final = set(), []
    for fit, age, st, r in res:
        if nco(r['company']) in seen:
            continue
        seen.add(nco(r['company'])); final.append((fit, age, st, r))
    print(f'{len(final)} companies due for a follow-up (submitted, no reply, none rejected/interviewing). Showing {min(limit, len(final))}:')
    with open('followup_queue.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f); w.writerow(['company', 'role', 'applied', 'days', 'stage', 'fit', 'url'])
        for fit, age, st, r in final:
            w.writerow([r['company'], r['title'], r['date'], age, st, fit or '', r['url']])
    for fit, age, st, r in final[:limit]:
        print(f"  stage {st} | {age:>3}d | fit {fit or '-':>4} | {r['company'][:30]:30} | {r['title'][:50]}")
    print('Full list: followup_queue.csv')


def get(u, t=15):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=t) as h:
            return h.read().decode('utf-8', 'ignore')
    except Exception:
        return ''


BAD = re.compile(r'linkedin|glassdoor|indeed|facebook|twitter|instagram|youtube|wikipedia|crunchbase|zoominfo|bloomberg|builtin|ziprecruiter|greenhouse|lever\.co|ashbyhq|workday|icims|reddit|pitchbook|yahoo|duckduckgo|google|bing', re.I)


def find_site(company, url=''):
    q = urllib.parse.quote(f'{company} official website')
    t = get('https://html.duckduckgo.com/html/?q=' + q)
    for m in re.finditer(r'uddg=([^"&]+)', t):
        u = urllib.parse.unquote(m[1])
        if u.startswith('http') and not BAD.search(u):
            p = urllib.parse.urlparse(u)
            return f'{p.scheme}://{p.netloc}'
    base = re.sub(r'[^a-z0-9]', '', re.sub(r'\(.*?\)|\b(inc|llc|ltd|corp)\b', '', company.lower()))
    for tld in ('.com', '.io', '.ai', '.co', '.org', '.net'):
        u = f'https://{base}{tld}'
        t = get(u, 8)
        if t and re.search(re.escape(company.split()[0]), re.sub(r'<[^>]+>', ' ', t)[:6000], re.I):
            return u
    return ''


TITLE = r'(?:Chief [A-Z][a-z]+ Officer|CEO|COO|CTO|CFO|VP[^,<\n]{0,40}|Vice President[^,<\n]{0,35}|Head of [A-Z][A-Za-z &]{2,30}|Director[^,<\n]{0,35}|Manager[^,<\n]{0,30}|Lead[^,<\n]{0,25}|Recruiter|Talent[^,<\n]{0,30}|People[^,<\n]{0,30}|Human Resources[^,<\n]{0,20}|HR [A-Z][a-z]+|Founder[^,<\n]{0,20}|Co-Founder[^,<\n]{0,20}|Partner)'
NAME = r'([A-Z][a-z]{1,15}(?: [A-Z]\.)? [A-Z][a-zA-Z\'-]{2,20})'


def people_from(text):
    text = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', text, flags=re.S)
    text = html.unescape(re.sub(r'<[^>]+>', '\n', text))
    text = re.sub(r'[ \t]+', ' ', text)
    out = []
    for m in re.finditer(NAME + r'\s*(?:\n|,|\||-|–|—|:)\s*(?:\n\s*)?' + '(' + TITLE + ')', text):
        n, t = m[1].strip(), re.sub(r'\s+', ' ', m[2]).strip()
        if n.split()[0] in ('Head', 'Chief', 'Vice', 'Senior', 'Our', 'The', 'Meet', 'Join', 'About') or (n, t) in out:
            continue
        out.append((n, t))
    return out[:15]


def research(company, role=''):
    rows = [r for r in log_rows() if nco(r['company']) == nco(company)]
    site = find_site(company)
    people, pages = [], []
    if site:
        for p in ('', '/about', '/about-us', '/team', '/company', '/leadership', '/people', '/our-team', '/careers'):
            t = get(site + p, 10)
            if t:
                found = people_from(t)
                if found:
                    pages.append(site + p)
                    people += [x for x in found if x not in people]
    q = urllib.parse.quote
    li = 'https://www.linkedin.com/search/results/people/?keywords='
    kw = ' '.join(re.findall(r'[A-Za-z]{4,}', role))[:60] if role else ''
    links = [('Recruiters / talent', li + q(f'{company} recruiter OR "talent acquisition"')), ('HR / people team', li + q(f'{company} "people operations" OR "human resources"'))]
    if kw:
        links.append(('Likely hiring team for this role', li + q(f'{company} {kw} manager OR director OR lead')))
    links.append(('People who held a similar job', li + q(f'{company} {kw or "analyst"}')))
    links.append(('Company news (last year)', 'https://www.google.com/search?q=' + q(f'"{company}" news layoffs OR hiring OR funding')))
    links.append(('Glassdoor / reviews', 'https://www.google.com/search?q=' + q(f'{company} interview process reviews')))
    os.makedirs('research', exist_ok=True)
    fn = f'research/{slug(company)}.md'
    L = [f'# {company}', f'Researched {TODAY}. Public sources only. Verify every name yourself before you contact anyone.', '']
    L += ['## Official site', site or 'not found automatically: search the company name yourself', '']
    L += ['## Our history with them']
    L += [f"- {r['date']} | {r['title']} | {r['status']}" for r in rows] or ['- no applications logged']
    L += ['', '## People named on public company pages (verify before use)']
    L += [f'- {n}, {t}' for n, t in people] or ['- none found on the public pages checked']
    if pages:
        L += ['', 'Pages checked: ' + ', '.join(pages)]
    L += ['', '## Search links to open yourself (LinkedIn is never automated)']
    L += [f'- {a}: {b}' for a, b in links]
    L += ['', '## Rules', '- Do not guess email addresses. Use a published address, or connect on LinkedIn with a short note.',
          '- At most 2 contacts per company. Nothing if they rejected you.']
    open(fn, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    print(f'{fn}: site {site or "?"}, {len(people)} people on public pages, {len(rows)} past applications')
    return fn


def draft(company):
    rows = [r for r in log_rows() if nco(r['company']) == nco(company) and r['status'] == 'SUBMITTED']
    if not rows:
        sys.exit('no SUBMITTED application at that company (rejected, interviewing or never applied): no follow-up drafted')
    r = sorted(rows, key=lambda x: x['date'])[0]
    age = (TODAY - datetime.date.fromisoformat(r['date'])).days
    stage = max([s for d, s in STAGES if age >= d] or [1])
    role, when = r['title'], datetime.date.fromisoformat(r['date']).strftime('%B %d').replace(' 0', ' ')
    email_subj = f'Following up: {role}'
    body2 = ('Hi [name],\n\n'
             f'I applied for the {role} role on {when} and wanted to make sure my application reached the right person. '
             f'{FACT_LINE} I am still very interested in the role and would be glad to send anything else that helps.\n\n'
             f'Thank you for your time,\n{FIRST}')
    if stage >= 2:
        body2 = ('Hi [name],\n\n'
                 f'I wanted to check once more on my application for the {role} role (submitted {when}). '
                 'If the position has been filled, no reply is needed. If it is still open, I would welcome a short conversation.\n\n'
                 f'Thank you,\n{FIRST}')
    note = f'Hi [name], I recently applied for the {role} role at {company}. {FACT_LINE} I would value a quick connection.'
    note = note[:295]
    os.makedirs('outreach_drafts', exist_ok=True)
    fn = f'outreach_drafts/{slug(company)}_{TODAY}.md'
    open(fn, 'w', encoding='utf-8').write(f'# {company}: follow-up stage {stage} (applied {r["date"]}, {age} days ago)\nDRAFTS ONLY. You send them. Fill [name] with a person you verified.\n\n'
                                          f'## Email\nSubject: {email_subj}\n\n{body2}\n\n## LinkedIn connection note ({len(note)} chars, limit 300)\n{note}\n')
    add_out(date=TODAY.isoformat(), company=company, role=role, contact='', channel='draft', status='DRAFTED', stage=stage, note=fn)
    print(fn)


def status():
    o = out_rows()
    print(len(o), 'outreach entries')
    from collections import Counter
    print(dict(Counter(x['status'] for x in o)))


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    elif a[0] == 'due':
        lim = int(a[a.index('--limit') + 1]) if '--limit' in a else 25
        mn = int(a[a.index('--min-age') + 1]) if '--min-age' in a else 7
        due(lim, mn)
    elif a[0] == 'research':
        research(a[1], a[a.index('--role') + 1] if '--role' in a else '')
    elif a[0] == 'draft':
        draft(a[1])
    elif a[0] == 'log':
        add_out(date=TODAY.isoformat(), company=a[1], contact=a[2], channel=a[3], status=a[4].upper(), stage=a[6] if len(a) > 6 else '', note=a[5] if len(a) > 5 else '')
        print('logged')
    elif a[0] == 'status':
        status()
    else:
        print(__doc__)
