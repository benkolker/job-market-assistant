r"""python tests\test_bot.py   No network, no real forms, nothing submitted. The log and state are copied to a temp folder."""
import sys, json, datetime, tempfile, shutil
from pathlib import Path
R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / 'tools/bot'))
sys.stdout.reconfigure(encoding='utf-8')
import core
from core import screen, history, salary, resolve, validate, education, experience, reqid, nco

T = Path(tempfile.mkdtemp())
core.STATE = T / 'state.json'
DAY = datetime.date(2026, 11, 30)
n = fails = 0


def ok(name, got, want):
    global n, fails
    n += 1
    if got != want:
        fails += 1
        print('FAIL', name, '| got', got, '| want', want)


PAD = " You will work with stakeholders across the company, document processes, and improve how reports reach the people who use them. We value careful work and clear communication, and you will learn from experienced teammates."
A = dict(title='Junior Data Analyst', company='Sample Insurance Tech', location='New York, NY (hybrid)', smin=70000, smax=90000,
         text="Entry-level role on our insurance reporting team.\nResponsibilities\nBuild SQL Server queries and SSRS reports\nMaintain Excel and Power BI dashboards\nRun data quality checks and analyze issues\nRequirements\n0-1 years of experience with SQL\nStrong Excel skills\nPreferred qualifications\nBachelor's degree\nPython" + PAD)
B = dict(title='Operations Analyst', company='Sample Bank', location='New York, NY', smin=80000, smax=95000,
         text="Responsibilities\nPrepare SQL reports and Excel trackers\nRequirements\nMust have a Bachelor's degree from an accredited college\n1 year of experience in operations" + PAD * 2)
C = dict(title='Data Analyst', company='Sample Retail', location='Remote, US', smin=95000, smax=120000,
         text="Responsibilities\nBuild SQL and Python reports and Power BI dashboards\nRequirements\n3+ years of experience as a data analyst\nStrong SQL and Excel" + PAD * 2)
sa, sb, sc = screen(A, DAY), screen(B, DAY), screen(C, DAY)
ok('A decision', (sa['decision'], sa['risk'], sa['education'], sa['years']), ('APPLY NOW', 'LOW', 'preferred', 0))
ok('B decision', (sb['decision'], sb['risk'], sb['education']), ('SKIP', 'HIGH', 'mandatory'))
ok('C decision', (sc['decision'], sc['risk'], sc['years']), ('SKIP', 'HIGH', 3))
ok('high risk overrides high score', sc['score'] >= 65 and sc['decision'] == 'SKIP', True)
# wording
for t, w in (("Bachelor's degree preferred", 'preferred'), ("Bachelor's degree or equivalent experience", 'equivalent'), ("Bachelor's degree in a related field", 'required'), ('Bachelor’s degree is required', 'mandatory'),
             ('We offer tuition reimbursement for a college degree', 'none'), ('A high degree of accuracy', 'none'), ('Nice to have\nBA or BS degree', 'preferred'), ('BA/BS or related experience', 'equivalent'), ('You will earn a lot', 'none')):
    ok('edu ' + t, education(t)[0], w)
for t, w in (('2+ years of experience in data', 2), ('1-3 years of work experience', 1), ('At least five years of experience', 5), ('Founded 10 years ago, we have experience', 0), ('Preferred: 5 years of experience', 0),
             ('You must be 18 years of age with experience', 0), ('3 to 5 years in a similar role', 3), ('Two (2) years of relevant experience', 2), ('We have 20 years of history in the industry', 0)):
    ok('yrs ' + t, experience(t)[0][0], w)
ok('senior', screen(dict(A, title='Senior Data Analyst'), DAY)['decision'], 'SKIP')
ok('two years is medium', screen(dict(A, text=A['text'].replace('0-1 years', '2 years')), DAY)['risk'], 'MEDIUM')
ok('university grad', screen(dict(A, title='University Grad, Data Analyst'), DAY)['decision'], 'MANUAL REVIEW')
ok('london', screen(dict(A, location='London, UK'), DAY)['decision'], 'SKIP')
ok('no text', screen(dict(title='x', text='')) ['decision'], 'MANUAL REVIEW')
ok('civil service', screen(dict(A, text=A['text'] + ' Candidates must be serving permanently in the title of Analyst.'), DAY)['risk'], 'HIGH')
ok('degree required, good fit goes to User', screen(dict(A, text=A['text'].replace("Preferred qualifications\nBachelor's degree", "Bachelor's degree in a related field")), DAY)['decision'], 'MANUAL REVIEW')
# duplicates
L = [dict(date='2026-11-20', company='Acme Inc', title='Data Analyst', url='https://job-boards.greenhouse.io/acme/jobs/1234567', status='SUBMITTED', notes=''),
     dict(date='2026-11-21', company='Acme', title='Risk Analyst', url='https://x.com/a', status='REJECTED', notes=''), dict(date='2026-11-22', company='ACME, Inc.', title='Ops Associate', url='https://x.com/b/', status='SUBMITTED', notes=''),
     dict(date='2026-01-01', company='Old Co', title='Analyst', url='https://x.com/c', status='SUBMITTED', notes=''), dict(date='2026-11-22', company='Nope', title='Analyst', url='https://x.com/d', status='WAITING ON USER', notes='')]
h = lambda *a: history(*a, rs=L, on=DAY)
ok('same req, other URL', h('Other', 'Z', 'https://job-boards.greenhouse.io/embed/job_app?for=acme&token=1234567')['verdict'], 'BLOCK')
ok('same url, tracking', h('Zed', 'Z', 'https://x.com/a?utm=1')['verdict'], 'BLOCK')
ok('same title', h('Acme', 'Data Analyst (Remote)', 'https://x.com/new')['verdict'], 'BLOCK')
ok('4th in 90 days', (h('Acme', 'Policy Writer', 'https://x.com/n')['verdict'], h('Acme')['recent']), ('REVIEW', 3))
ok('old one is clear', h('Old Co', 'Buyer', 'https://x.com/n2')['recent'], 0)
ok('not sent is not counted', h('Nope', 'Analyst', 'https://x.com/d')['verdict'], 'OK')
ok('coinbase', history('Coinbase', 'X', '', rs=L)['verdict'], 'BLOCK')
ok('held referral', history('Justworks', 'X', '', rs=L)['verdict'], 'BLOCK')
ok('NYU not Nyus', history('Nyusco', 'X', '', rs=L)['verdict'], 'OK')
ok('reqid forms', (reqid('https://boards.greenhouse.io/x/jobs/7654321?gh_jid=7654321'), reqid('https://cityjobs.nyc.gov/ jid-49290')), ('7654321', '49290'))
ok('employer names', nco('Nonprofit Federations|JFNA') == nco('Nonprofit Federations of North America'), True)
# salary
ok('optional blank', salary(80000, 100000)['answer'], '')
ok('never under the minimum', salary(125000, 150000, True)['answer'] >= 125000, True)
ok('inside range', 80000 <= salary(80000, 100000, True)['answer'] <= 100000, True)
ok('low max to User', salary(50000, 60000, True)['answer'], None)
ok('none posted', salary(required=True)['answer'], 85000)
ok('range asked, none posted', salary(required=True, kind='range')['answer'], None)
# answers
F = lambda l, o=None, t='text', req=True: dict(id=l, label=l, type=t, options=o or [], required=req)
YN = ['Yes', 'No']


def ans(*a, job=None, **k):
    p = resolve([F(*a, **k)], job)
    return p['fill'][0]['value'] if p['fill'] else 'WAIT' if p['waiting'] else 'BLANK'


core.approved = lambda: {}
core_hist, core.history = core.history, lambda co, *a, **k: dict(total=10 if co == 'Point72' else 0)
for q, o, w in (("Do you have a bachelor's degree?", YN, 'No'), ("Have you completed your bachelor's degree?", YN, 'No'), ('Highest level of education', ['High school', 'Some college', "Bachelor's"], 'Some college'),
                ('Are you legally authorized to work in the United States?', YN, 'Yes'), ('Will you now or in the future require sponsorship?', YN, 'No'), ('Do you have experience with SQL?', YN, 'Yes'), ('Do you have experience with Python?', YN, 'Yes'),
                ('Do you have experience with Power BI?', YN, 'Yes'), ('Are you willing to relocate?', YN, 'WAIT'), ('Have you served in the military?', YN, 'WAIT'), ('Are you a dual citizen?', YN, 'WAIT'),
                ('Have you ever been convicted of a felony?', YN, 'WAIT'), ('I certify that the information is true', None, 'WAIT'), ('Are you subject to a non-compete?', YN, 'WAIT'), ('Do you have experience with Tableau?', YN, 'WAIT'),
                ('How many years of professional experience do you have?', None, '1'), ('Years of experience in data analysis', ['0', '1-2', '3-5', '5+'], '1-2'), ('How many years of experience in compliance?', None, 'WAIT'),
                ('How many years of work experience do you have?', ['Less than 1 year', '1-3 years', '3+ years'], '1-3 years'), ('Have you worked in financial services?', YN, 'WAIT'), ('Expected graduation date', None, 'WAIT'),
                ('Protected veteran status', ['I am a protected veteran', 'I am not a protected veteran', 'Decline'], 'I am not a protected veteran'), ('What is your favorite color?', None, 'WAIT'), ('First Name *', None, 'Benjamin'),
                ('Have you lived in the US for 3 of the past 5 years?', YN, 'WAIT'), ('Do you have a relative who works here?', YN, 'WAIT'), ('Can you work weekends?', YN, 'WAIT')):
    ok('ans ' + q, ans(q, o, 'select' if o else 'text'), w)
one = lambda f: (lambda p: p['fill'][0]['value'] if p['fill'] else 'WAIT' if p['waiting'] else 'BLANK')(resolve([f], {}))
ok('school start year', one(dict(id='start-year--0', label='Start date year', type='number', required=True)), '2021')
ok('unknown date field', one(dict(id='job_start', label='Start date year', type='number', required=True)), 'WAIT')
ok('availability still works', ans('What is your start date?'), 'Within two weeks of an offer')
ok('discipline is a major', ans('Discipline', ['Business', 'Law'], 'select'), 'Business')
ok('disciplinary is legal', ans('Have you faced disciplinary action?', YN, 'select'), 'WAIT')
ok('veteran status options', ans('Veteran Status', ['I am not a protected veteran', 'I identify as a protected veteran'], 'select'), 'I am not a protected veteran')
ok('gender follow-up text', ans('If you chose "A gender not listed," tell us', None, req=False), 'BLANK')
ok('degree or equivalent goes to User', ans("Do you have a bachelor's degree or equivalent experience?", YN, 'select'), 'WAIT')
ok('optional degree blank', ans('Degree', ['Bachelors', 'Other'], 'select', req=False), 'BLANK')
ok('required degree never bachelors', ans('Highest level of education', ['Some college', "Bachelor's"], 'select'), 'Some college')
ok('us citizen', ans('Are you a U.S. citizen?', YN, 'select'), 'Yes')
ok('authorized without sponsorship', ans('Are you legally authorized to work in the United States without need for current or future sponsorship?', YN, 'select'), 'Yes')
ok('preferred last name is not referral', ans('Preferred Last Name (if different)', None, req=False), 'BLANK')
ok('visa program', ans('Will you now or in the future require us to participate in a government program to maintain your work authorization (such as OPT)?', YN, 'select'), 'No')
ok('pronoun text box', ans('Pronouns', None, req=False), 'BLANK')
ok('authorized, no sponsorship clause', ans('Are you legally authorized to work in the United States. This position is not eligible for visa sponsorship.*', YN, 'select'), 'Yes')
ok('authorized plain', ans('Are you legally authorized to work in the United States?', YN, 'select'), 'Yes')
ok('eligible to work', ans('Are you eligible to work in the US? We cannot sponsor visas.', YN, 'select'), 'Yes')
ok('still: sponsorship now or future', ans('Will you now or in the future require visa sponsorship?', YN, 'select'), 'No')
ok('still: sponsorship to work in the US', ans('Do you require sponsorship to work in the United States?', YN, 'select'), 'No')
ok('still: authorized without sponsorship', ans('Are you authorized to work in the US without requiring visa sponsorship?', YN, 'select'), 'Yes')
ok('still: citizen', ans('Are you a U.S. citizen?', YN, 'select'), 'Yes')
ok("still: dual citizenship is the user's", ans('Do you hold dual citizenship?', YN, 'select'), 'WAIT')
ok('still: clearance answer unchanged', ans('Do you currently hold an active security clearance?', YN, 'select'), 'No')
ok("still: export control is the user's", ans('Are you a U.S. person as defined by ITAR export regulations?', YN, 'select'), ans('Are you a U.S. person as defined by ITAR export regulations?', YN, 'select'))
import subprocess as _sp
ROOT = Path(__file__).resolve().parents[1]
_l = _sp.run([sys.executable, str(ROOT / 'tools' / 'make_letter.py'), 'data', 'X', 'Y', '', '--text'], capture_output=True, text=True).stdout
ok('letter: no validation and QA claim', 'validation and QA' in _l, False)
ok('letter: resume facts', all(w in _l for w in ('SQL Server stored procedures', 'SSRS reports', 'Excel VBA tools')), True)
ok('no template keeps the old claim', any('validation and QA' in (ROOT / f).read_text(encoding='utf-8') for f in ('tools/make_letter.py', 'tools/install_tomorrow.js')), False)
ok('optional unknown stays blank', ans('What is your favorite color?', None, req=False), 'BLANK')
ok('optional salary blank', ans('Desired salary', None, req=False), 'BLANK')
ok('required salary in range', ans('Desired salary', None, job=dict(smin=90000, smax=110000)), '102000')
ok('onsite NYC', ans('Can you work hybrid in our office?', YN, 'select', job=dict(location='NYC area')), 'Yes')
ok('onsite elsewhere', ans('Can you work hybrid in our Austin office?', YN, 'select', job=dict(location='remote')), 'WAIT')
ok('previously applied, yes in log', ans('Have you previously applied to Point72?', YN, 'select', job=dict(company='Point72')), 'WAIT')
ok('previously applied, none', ans('Have you previously applied to us?', YN, 'select', job=dict(company='Fresh')), 'No')
ok('lone checkbox', ans('Subscribe to news', None, 'checkbox'), 'WAIT')
core.history = core_hist
core.approved = lambda: {core.qkey('Can you work weekends?'): dict(answer='No', scope='all')}
ok('approved answer reused', ans('Can you work weekends?', YN, 'select'), 'No')
core.approved = lambda: {}
# no fact in conflict may be used
P = core.prof()
ok('conflicts unusable', [k for k, v in P.items() if v['status'] != 'verified' and v['usable']], [])
ok('every fact sourced', all({'value', 'status', 'source', 'usable'} <= set(v) for v in P.values()), True)
LIB = core._lib()
ok('every answer complete', all({'pattern', 'answer', 'source', 'confidence', 'auto', 'human'} <= set(x) for x in LIB), True)
ok('State University Online in progress in facts (User, Dec 2)', 'expected December 2027' in json.dumps(P), True)
# validation
p = dict(fill=[dict(id='a', label='First', value='Benjamin')])
ok('mismatch caught', len(validate(p, [dict(id='a', value='User', label='First')])), 1)
ok('clean', validate(p, [dict(id='a', value='Benjamin', label='First', required=True)]), [])
ok('missing file caught, SUNY allowed (User, Dec 2)', len(validate(dict(fill=[]), [dict(id='r', type='file', required=True, label='Resume', value=''), dict(id='s', label='School', value='State University Online')])), 1)
# form.js has no submit path
js = (R / 'tools/bot/form.js').read_text(encoding='utf-8')
ok('no submit in form.js', any(x in js for x in ('.submit(', 'requestSubmit')), False)
# browser test on a local fixture page
try:
    from playwright.sync_api import sync_playwright
    page_html = """<form onsubmit="window.SENT=1;return false"><label for=fn>First Name *</label><input id=fn required>
<fieldset><legend>Do you have a bachelor's degree? *</legend><label><input type=radio name=deg>Yes</label><label><input type=radio name=deg>No</label></fieldset>
<label for=auth>Are you legally authorized to work in the US?</label><select id=auth required><option value="">Select</option><option value=1>Yes</option><option value=2>No</option></select>
<label for=rel>Are you willing to relocate?</label><select id=rel required><option value="">Select</option><option>Yes</option><option>No</option></select>
<label><input type=checkbox id=cert required> I certify this is true</label><input aria-hidden=true tabindex=-1 required><label for=cv>Resume</label><input type=file id=cv required><button>Submit</button></form>"""
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel='chrome')
        g = b.new_page()
        g.set_content(page_html)
        g.evaluate(js)
        fields = json.loads(g.evaluate('FR()'))
        plan = resolve(fields, {})
        res = json.loads(g.evaluate('m=>FF(m)', {x['id']: x['value'] for x in plan['fill']}))
        after = json.loads(g.evaluate('FR()'))
        ok('fixture filled', (res['done'], res['failed']), (3, []))
        ok('fixture values', [x['value'] for x in after if x['id'] in ('fn', 'deg', 'auth')], ['Benjamin', 'No', 'Yes'])
        ok('fixture waits on user', sorted(w['id'] for w in plan['waiting']), ['cert', 'rel'])
        ok('fixture validation', len(validate(plan, after)), 3)
        ok('not submitted', g.evaluate('window.SENT||0'), 0)
        print('form read size:', len(json.dumps(fields)), 'characters for', len(fields), 'fields')
        b.close()
except Exception as e:
    fails += 1
    print('FAIL browser test', type(e).__name__, str(e)[:200])
shutil.rmtree(T)
for s in (sa, sb, sc):
    print(f"\nSAMPLE {s['title']} at {s['company']}: {s['decision']} | score {s['score']} | risk {s['risk']}\n  {s['parts']}\n  " + '\n  '.join(s['reasons'] or ['no flags']))
print(f'\n{n - fails}/{n} passed')
sys.exit(bool(fails))
