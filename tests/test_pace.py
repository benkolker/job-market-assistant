import sys,json,tempfile,contextlib,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'tools'/'bot'));import core,pace
T=Path(tempfile.mkdtemp());core.history=lambda c,t='',u='',**k:{'block':['dup'] if c=='Dup' else []}
core.rows=lambda *a:[];core.ROOT=T;core.STATE=T/'state.json';(T/'tools').mkdir();(T/'tools'/'blocklist.txt').write_bytes((Path(__file__).parents[1]/'tools'/'blocklist.txt').read_bytes());pace.RUNS,pace.ST,pace.MAN=T/'r.csv',T/'s.json',T/'m.json'
# fixed test config (live pace.json is the user's speed settings; these test the gate mechanics)
pace.CFG=T/'pace.json';pace.CFG.write_text(json.dumps(dict(daily_limit=0,gap_seconds=300,cooldown_every=5,cooldown_seconds=900,min_application_seconds=120,page_load_seconds=6,after_upload_seconds=10,after_fill_seconds=10,max_failure_streak=2,sensitive_needs_review=True)))
f=T/'good.pdf';f.write_bytes(b'good');old=T/'Candidate_Resume.pdf';old.write_bytes(b'old SUNY copy')
n=fails=0;t0=1764572400
def run(a,now):
    o=io.StringIO()
    try:
        with contextlib.redirect_stdout(o): pace.main(a,now)
        return o.getvalue().strip()
    except SystemExit as e: return (o.getvalue()+str(e.code or '')).strip()
def ok(name,got,want):
    global n,fails;n+=1
    if want not in got: fails+=1;print('FAIL',name,got)
run(['manifest',str(f)],t0)
ok('old resume refused',run(['start','u1','A','X',str(old)],t0),'not an approved')
ok('dup refused',run(['start','u1','Dup','X',str(f)],t0),'dup')
ok('start',run(['start','u1','A','X',str(f)],t0),'started')
ok('second start refused',run(['start','u2','B','X',str(f)],t0+500),'still open')
ok('mismatch',run(['upload','u1','00'],t0+5),'MISMATCH')
ok('mismatch blocks ready',run(['ready','u1'],t0+500),'does not match')
run(['upload','u1',pace.sha(f)],t0+5)
(T/'l.json').write_text(json.dumps([{'label':'Are you a U.S. citizen?'},{'label':'LinkedIn'}]))
ok('labels',run(['labels','u1',str(T/'l.json')],t0+20),'citizen')
ok('sensitive blocks',run(['ready','u1'],t0+500),'User must review')
run(['reviewed','u1'],t0+30)
run(['knockout','u1','pass'],t0+31);run(['custom','u1','2','2'],t0+32)
ok('too fast',run(['ready','u1'],t0+60),'wait 60s')
ok('ready',run(['ready','u1'],t0+121),'READY')
ok('ok is refused',run(['finish','u1','ok',''],t0+129),'PREPARED, not submitted')
ok('confirm before prepared refused',run(['confirm','u1','I submitted'],t0+129),'nothing prepared')
ok('prepared',run(['prepared','u1',''],t0+130),'PREPARED')
ok('prepared is not submitted',pace.last_run('u1')['result'],'PREPARED')
ok('confirm needs his words',run(['confirm','u1',''],t0+131),'REFUSED')
ok('gap',run(['start','u2','B','X',str(f)],t0+200),'gap, wait')
ok('after gap',run(['start','u2','B','X',str(f)],t0+431),'started')
ok('fail 1',run(['finish','u2','fail','x'],t0+600),'UPLOAD MISMATCH OR UNCHECKED')
run(['start','u3','C','X',str(f)],t0+1000);run(['finish','u3','verification','code'],t0+1200)

ok('human check does not halt',str(pace.load(pace.ST,{}).get('halt')),'None')
ok('halt needs his words',run(['cleared','u3',''],t0+9000),'REFUSED')
ok('waiting on user recorded',str([j['step'] for j in core.state()['jobs'].values()]),'WAITING ON USER')
ok('cleared',run(['cleared','u3','did the captcha'],t0+9000),'cleared')
ok('not blacklisted',run(['start','u3','C','X',str(f)],t0+9002),'started')
run(['finish','u3','fail','x'],t0+9003)
ok('streak stops',run(['start','u4','D','X',str(f)],t0+19000),'failures in a row')
run(['reset'],t0+9001)
ok('after reset',run(['start','u4','D','X',str(f)],t0+30000),'started')
run(['upload','u4',pace.sha(f)],t0+30003)
ok('not prepared without checks',run(['prepared','u4',''],t0+30200),'knockout questions not passed')
run(['labels','u4',str(T/'l.json')],t0+30201);run(['knockout','u4','pass'],t0+30202);run(['custom','u4','0','0'],t0+30203);run(['prepared','u4',''],t0+30300)
ok('second prepare refused',run(['start','u4','D','X',str(f)],t0+90000),'already PREPARED')
ok('confirm',run(['confirm','u4','submitted it'],t0+30400),'SUBMITTED - USER CONFIRMED')
ok('confirmed cannot restart',run(['start','u4','D','X',str(f)],t0+90000),'already SUBMITTED')
c=dict(pace.load(pace.CFG,{}),daily_limit=20);ok('0 = no limit',str(pace.gate(t0,[],0,dict(c,daily_limit=0),500)),'go')
ok('cooldown',str(pace.gate(t0+400,[t0]*c['cooldown_every'],0,c)),'cooldown')
ok('daily limit',str(pace.gate(t0+9**6,[t0]*c['daily_limit'],0,c)),'daily limit')
ok('log counts',str(pace.gate(t0,[],0,c,c['daily_limit'])),'daily limit')
mk=lambda st,c='Acme':dict(company=c,title='Data Analyst',url='https://job-boards.greenhouse.io/acme/jobs/1234567',status=st,date='2026-11-27')
for nm,rw,co,w in (('rejected ok',['REJECTED'],'Acme','True'),('pending blocked',['REJECTED','SUBMITTED'],'Acme','False'),('never applied',[],'Acme','False'),('limit',['REJECTED'],'Ramp','False'),('cap',['REJECTED'],'Coinbase','False'),('hold',['REJECTED'],'Justworks','False')):
    core.rows=lambda *a,rw=rw,co=co:[mk(x,co) for x in rw]
    ok(nm,str(pace.reapply_ok(co,'Data Analyst',mk('x')['url'])),w)
core.rows=lambda *a:[]
ok('dup without flag',run(['start','u9','Dup','X',str(f)],t0+50000),'dup')
r=list(core.csv.DictReader(open(T/'r.csv')));ok('rows',str([(x['company'],x['result']) for x in r]),"[('A', 'PREPARED'), ('B', 'WAITING ON USER'), ('C', 'BLOCKED'), ('C', 'WAITING ON USER'), ('C', 'WAITING ON USER'), ('D', 'PREPARED'), ('D', 'SUBMITTED - USER CONFIRMED')]")
ok('states',str(sorted({x['result'] for x in r}-set(pace.STATES))),'[]')
print(f'{n-fails}/{n} passed');sys.exit(bool(fails))
