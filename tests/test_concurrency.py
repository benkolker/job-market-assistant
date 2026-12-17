"""python tests/test_concurrency.py : real separate processes against a throwaway copy. Never touches the real log."""
import csv, json, os, subprocess, sys, tempfile, time
from pathlib import Path
R = Path(__file__).parents[1]
T = Path(tempfile.mkdtemp())
for f in ('pace.json', 'candidate_profile.json', 'answer_library.json'):
    (T / f).write_bytes((R / f).read_bytes())
(T / 'tools').mkdir()
(T / 'tools' / 'blocklist.txt').write_bytes((R / 'tools' / 'blocklist.txt').read_bytes())
COL = 'date,company,title,url,resume,cover letter,status,notes,req_id'.split(',')
with open(T / 'applied_log.csv', 'w', newline='', encoding='utf-8') as h:
    w = csv.DictWriter(h, COL); w.writeheader(); w.writerow(dict.fromkeys(COL, '') | dict(company='Old Co', title='Data Analyst', url='https://job-boards.greenhouse.io/oldco/jobs/1111111', status='SUBMITTED', date='2026-11-27'))
(T / 'r.pdf').write_bytes(b'resume')
ENV = dict(os.environ, JOBBOT_TEST_ROOT=str(T), PYTHONIOENCODING='utf-8')
P = str(R / 'tools' / 'bot' / 'pace.py')
L = str(R / 'tools' / 'bot' / 'l.py')
go = lambda *a: subprocess.Popen([sys.executable, *a], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
out = lambda p: (p.communicate()[0].strip(), p.returncode)
n = bad = 0
def ok(name, cond, info=''):
    global n, bad
    n += 1
    if not cond:
        bad += 1
        print('FAIL', name, info)
rows = lambda: list(csv.DictReader(open(T / 'applied_log.csv', encoding='utf-8-sig')))
fresh = lambda: [(T / x).unlink(missing_ok=True) for x in ('pace_state.json', 'application_runs.csv')]
out(go(P, 'manifest', str(T / 'r.pdf')))
U = lambda i: f'https://job-boards.greenhouse.io/co{i}/jobs/{7000000 + i}'
# 1. eight workers, same URL
r = [out(p) for p in [go(P, 'start', U(1), 'Co1', 'Analyst', str(T / 'r.pdf')) for _ in range(8)]]
ok('same URL: one wins', sum('started' in x[0] for x in r) == 1, r)
# 2. eight workers, different jobs
fresh()
r = [out(p) for p in [go(P, 'start', U(i), f'Co{i}', 'Analyst', str(T / 'r.pdf')) for i in range(10, 18)]]
ok('different jobs: one open at a time', sum('started' in x[0] for x in r) == 1 and sum('still open' in x[0] for x in r) == 7, r)
# 3. same job through a different link
fresh(); out(go(P, 'start', U(20), 'Co20', 'Analyst', str(T / 'r.pdf')))
out(go(P, 'recover'))
r = out(go(P, 'start', 'https://job-boards.greenhouse.io/embed/job_app?for=co20&token=7000020', 'Co20', 'Analyst', str(T / 'r.pdf')))[0]
ok('same job, other link refused', 'already claimed' in r, r)
# 4. crash while preparing, then restart
fresh(); out(go(P, 'start', U(30), 'Co30', 'Analyst', str(T / 'r.pdf')))
r = out(go(P, 'start', U(31), 'Co31', 'Analyst', str(T / 'r.pdf')))[0]
ok('after a crash nothing new starts', 'still open' in r, r)
r = out(go(P, 'recover'))[0]
ok('recover marks it WAITING ON USER', 'WAITING ON USER' in r, r)
ok('interrupted is not prepared or submitted', [x['result'] for x in csv.DictReader(open(T / 'application_runs.csv', encoding='utf-8'))] == ['WAITING ON USER'])
r = out(go(P, 'start', U(30), 'Co30', 'Analyst', str(T / 'r.pdf')))[0]
ok('interrupted job needs --again', 'already claimed' in r, r)
# 5. process killed while holding the lock
p = go('-c', f"import sys,time;sys.path.insert(0,{str(R / 'tools' / 'bot')!r});import core;core.hold();print('held',flush=True);time.sleep(60)")
p.stdout.reblocked_org_bine(); t = time.time()
q = go(P, 'status'); time.sleep(1); ok('second process waits for the lock', q.poll() is None)
p.kill(); p.wait(); x = out(q)
ok('lock is freed by a crash', x[1] == 0 and time.time() - t < 15, x)
# 6. twenty different rows logged at once
r = [out(p) for p in [go(L, f'Log{i}', 'Analyst', U(100 + i), 'x', '--user-confirmed') for i in range(20)]]
ok('20 simultaneous log writes all kept', len(rows()) == 21 and len({x['url'] for x in rows()}) == 21, (len(rows()), [x for x in r if x[1]]))
# 7. eight workers logging the same job
r = [out(p) for p in [go(L, 'Same Co', 'Analyst', U(500), 'x', '--user-confirmed') for _ in range(8)]]
ok('same job logged once', sum(x['company'] == 'Same Co' for x in rows()) == 1, r)
ok('same title at same company refused', 'DUP' in out(go(L, 'Same Co', 'Analyst', U(501), 'x', '--user-confirmed'))[0])
ok('not logged without User', 'REFUSED' in out(go(L, 'New Co', 'Analyst', U(600), 'x'))[0])
# 8. stale write
code = f"import sys;sys.path.insert(0,{str(R / 'tools' / 'bot')!r});import core\nr=core.rows();open(core.LOG,'a',encoding='utf-8').write('2026-12-01,Other,T,,,,WAITING ON USER,,\\n')\ntry:\n core.save(r);print('OVERWROTE')\nexcept RuntimeError as e: print(e)"
ok('stale write refused', 'changed since it was read' in out(go('-c', code))[0])
ok('other writer row survived', any(x['company'] == 'Other' for x in rows()))
# 9. state file never half written
code = f"import sys;sys.path.insert(0,{str(R / 'tools' / 'bot')!r});import core\nfor i in range(40):\n core.hold();s=core.state();s['jobs'][str(i)+sys.argv[1]]={{'x':1}};core.state(dict(jobs=s['jobs']));core.drop()"
[out(p) for p in [go('-c', code, f'w{k}') for k in range(4)]]
ok('160 state updates, none lost', len(json.loads((T / 'BOT_STATE.json').read_text(encoding='utf-8'))['jobs']) == 160)
ok('no temp files left', not list(T.glob('*.tmp')), list(T.glob('*.tmp')))
print(f'{n - bad}/{n} passed')
sys.exit(bool(bad))
