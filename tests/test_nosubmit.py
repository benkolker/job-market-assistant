"""python tests/test_nosubmit.py : the hook, run as a real subprocess the way the agent runs it."""
import json, subprocess, sys, tempfile, os
from pathlib import Path
R = Path(__file__).parents[1]
H = R / 'tools' / 'bot' / 'nosubmit_hook.py'
C, B, U = 'browser__', 'browser_alt__', 'desktop__'
T = Path(tempfile.mkdtemp()); (T / 'drive.py').write_text('from play' + 'wright.sync_api import sync_play' + 'wright'); (T / 'plain.py').write_text('print(1)')
js = lambda t, tab=1: (C + 'javascript_tool', dict(text=t, tabId=tab))
cp = lambda a, tab=1, **k: (C + 'computer', dict(action=a, tabId=tab, **k))
sh = lambda c: ('Bash', dict(command=c))
PW = 'play' + 'wright'
DENY = [js('1+1'), js('document.title'), js('SUB1()'), js("document.forms[0].submit()"), js("window['cl'+'ick']"), js("eval(localStorage.getItem('GO'))"), js("fetch('/apply',{method:'POST'})"),
        js('SAFE FF({"a":"b"});alert(1)'), js('SAFE FF(alert(1))'), js('SAFE PICK(["a"])'), js('SAFE TXT(x)'), js('SAFE FR(1)'), js('SAFE FF({"a":{"b":1}})'), js('SAFE EVAL("x")'),
        cp('left_click', coordinate=[5, 5], action_summary='Opens a menu'), cp('left_click', ref='ref_1', action_summary='Focuses a field'), cp('double_click'), cp('right_click'), cp('triple_click'), cp('left_click_drag'),
        cp('key', text='Return'), cp('key', text='Enter'), cp('key', text='space'), cp('key', text='Tab Return'), cp('key', text='ctrl+Enter'), cp('type', text='a\nb'), cp('type', text='hello', tab=99), cp('type', text='123456', action_summary='Types the verification code'),
        (C + 'form_input', dict(ref='r', value=True)), (C + 'navigate', dict(url='javascript:alert(1)')), (C + 'navigate', dict(url='data:text/html,x')), (C + 'navigate', dict(url='file:///c:/x')), (C + 'upload_image', {}), (C + 'shortcuts_execute', {}), (C + 'gif_creator', {}),
        (C + 'file_upload', dict(paths=[str(R / 'Benjamin_Candidate_Resume.pdf')])), (C + 'file_upload', dict(paths=[str(R / 'applied_log.csv')])),
        (C + 'browser_batch', dict(actions=[dict(name='computer', input=dict(action='wait', duration=1)), dict(name='javascript_tool', input=dict(text='SUB1()'))])), (C + 'browser_batch', dict(actions=[dict(name='computer', input=dict(action='left_click', coordinate=[1, 1]))])),
        (B + 'computer', dict(action='left_click', coordinate=[1, 1])), (B + 'javascript_tool', dict(text='1')), (B + 'form_input', dict(ref='r', value='x')), (B + 'some_new_tool', {}),
        (U + 'left_click', {}), (U + 'type', {}), (U + 'key', {}), (U + 'computer_batch', {}), (U + 'open_application', {}),
        sh(f'python -c "from {PW}.sync_api import x"'), sh('python ' + (T / 'drive.py').as_posix()), sh('python "' + (T / 'drive.py').as_posix() + '"'), sh('curl -X POST https://boards.greenhouse.io/x'), sh('curl --data a=b https://x'), sh('python -c "import requests;requests.post(1)"'), sh('chrome --remote-debugging-port=9222'),
        sh('echo x > tools/bot/nosubmit_hook.py'), sh('rm .agent/settings.json'), sh("sed -i 's/a/b/' tools/bot/safe_fill.js"), ('PowerShell', dict(command='(New-Object -ComObject WScript.Shell).Send' + 'Keys("x")')), ('PowerShell', dict(command='Invoke-RestMethod https://x -Method Post')),
        ('shell__exec', dict(command='curl -X POST https://x')),
        ('Write', dict(file_path=str(R / '.agent' / 'settings.json'), content='{}')), ('Edit', dict(file_path=str(R / 'tools' / 'bot' / 'nosubmit_hook.py'), new_string='x')), ('Edit', dict(file_path=str(R / 'tools/bot/safe_fill.js'), new_string='x')),
        ('Write', dict(file_path=str(T / 'n.py'), content=f'import {PW}'))]
ASK = [sh('python tools/bot/l.py A B C D --user-confirmed'), sh('BEN_CONFIRMED=1 python tools/mark.py A B C'), sh('python tools/bot/pace.py confirm URL "done"'), sh('python tools/bot/pace.py cleared URL "done"'), sh('python tools/bot/bot.py confirm URL'), sh('python tools/bot/pace.py start U C T r.pdf --again')]
ALLOW = [js('SAFE HV()'), js('SAFE FR()'), js('SAFE TXT(500)'), js('SAFE FF({"a":"b"})'), js('SAFE PICK(["q","Yes"])'), cp('type', text='New York'), cp('key', text='Tab'), cp('key', text='Down Down'), cp('screenshot'), cp('wait', duration=1),
         (C + 'find', dict(query='Submit button')), (C + 'get_page_text', {}), (C + 'tabs_context_mcp', {}), (C + 'navigate', dict(url='https://jobs.lever.co/x/apply')), (C + 'file_upload', dict(paths=[str(R / 'resumes' / 'Candidate_Resume.pdf')])),
         (C + 'browser_batch', dict(actions=[dict(name='navigate', input=dict(url='https://x.com', tabId=7)), dict(name='javascript_tool', input=dict(text='SAFE HV()', tabId=7)), dict(name='computer', input=dict(action='type', text='a', tabId=7))])),
         (U + 'screenshot', {}), sh('python tools/bot/pace.py status'), sh('python tests/test_bot.py'), sh('python ' + (T / 'plain.py').as_posix()), sh('grep -rn ' + PW + ' tools'), sh('ls .agent/settings.json'), sh('cat tools/bot/nosubmit_hook.py'), ('Write', dict(file_path=str(T / 'a.md'), content='x')), ('Read', dict(file_path='x'))]
run = lambda t, x: subprocess.run([sys.executable, str(H)], input=json.dumps(dict(tool_name=t, tool_input=x, session_id='test')), capture_output=True, text=True)
bad = 0
for kind, L in (('deny', DENY), ('ask', ASK), ('allow', ALLOW)):
    for t, x in L:
        r = run(t, x); d = json.loads(r.stdout)['hookSpecificOutput'] if r.stdout.strip() else {}
        got = 'deny' if r.returncode == 2 else 'ask' if d.get('permissionDecision') == 'ask' else 'allow' if r.returncode == 0 else 'error'
        if got != kind:
            bad += 1; print('FAIL wanted', kind, 'got', got, t, str(x)[:130], r.stderr[:80])
r = run(*js('SAFE FF({"a":"b"})')); ok = 'window.__PG' in json.loads(r.stdout)['hookSpecificOutput']['updatedInput']['text']
run(C + 'navigate', dict(url='https://x.com', tabId=1)); after = run(*cp('type', text='x')).returncode == 2
junk = subprocess.run([sys.executable, str(H)], input='not json', capture_output=True, text=True).returncode == 2
for name, c in (('SAFE call is rewritten', ok), ('typing refused after a new page loads', after), ('unreadable input is refused', junk)):
    if not c: bad += 1; print('FAIL', name)
n = len(DENY) + len(ASK) + len(ALLOW) + 3
print(f'{n - bad}/{n} passed ({len(DENY)} must be refused, {len(ASK)} must ask user, {len(ALLOW)} allowed)')
sys.exit(bool(bad))
