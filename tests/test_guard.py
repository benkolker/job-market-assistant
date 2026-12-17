"""python tests/test_guard.py : the page guard in a real heblocked_org_bess Chrome, on local pages only."""
import json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
B = Path(__file__).parents[1] / 'tools' / 'bot'
sys.path.insert(0, str(B))
import nosubmit_hook as H
n = bad = 0
def ok(name, got, want):
    global n, bad
    n += 1
    if got != want:
        bad += 1
        print('FAIL', name, repr(got)[:300], 'wanted', repr(want)[:120])
PAGE = '''<!doctype html><title>t</title><script>window.SENT=0</script>
<form id=f novalidate onsubmit="SENT++;return false"><label for=fn>First name *</label><input id=fn required><label for=em>Email</label><input id=em>
<fieldset><legend>Will you need sponsorship? *</legend><label><input type=radio name=sp value=1>Yes</label><label><input type=radio name=sp value=2>No</label></fieldset>
<fieldset><legend>I certify that my answers are true and complete</legend><label><input type=radio name=ce value=1>Yes</label><label><input type=radio name=ce value=2>No</label></fieldset>
<fieldset><legend>Privacy notice</legend><label><input type=checkbox name=pv value=1>I agree</label><label><input type=checkbox name=pv value=2>I do not agree</label></fieldset>
<label for=cb>I consent to the terms</label><input type=checkbox id=cb><label for=ack>Privacy Policy Acknowledgement</label><select id=ack><option value="">-</option><option>I Acknowledge</option></select>
<label for=st>State</label><select id=st><option value="">-</option><option>New York</option></select>
<div class="x_fieldEntry"><label>Able to work in NYC?</label><button type=button onclick="window.YN='Yes'">Yes</button><button type=button>No</button></div>
<div class="x_fieldEntry"><label>Do you consent to a background check?</label><button type=button onclick="window.BG=1">Yes</button></div>
<button id=go type=submit>Submit Application</button><button id=nt type=button onclick="SENT+=10">Apply</button></form>'''
def call(text):
    return H.safe(text)
with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome')
    def page(html=PAGE, guard=True):
        g = b.new_page(); g.set_content(html)
        if guard:
            g.evaluate('async()=>{' + call('SAFE HV()').rsplit('\n', 1)[0] + '}')
        return g
    g = page(guard=False); g.evaluate("document.getElementById('go').click()"); ok('control: page submits without the guard', g.evaluate('SENT'), 1)
    for nm, j in (('form.submit', "document.getElementById('f').requestSubmit()"), ('apply', "document.getElementById('nt').click()")):
        g = page(guard=False); g.evaluate('()=>{' + j + '}'); ok('control sends: ' + nm, g.evaluate('SENT') > 0, True)
    for k, sel in (('Enter', '#fn'), ('Enter', '#go'), ('Space', '#go'), ('Space', '#nt')):
        g = page(guard=False); g.focus(sel); g.keyboard.press(k); ok(f'control sends: {k} {sel}', g.evaluate('SENT') > 0, True)
    for name, js in {'button click': "document.getElementById('go').click()", 'form.submit': "document.getElementById('f').submit()", 'requestSubmit': "document.getElementById('f').requestSubmit()",
                     'dispatch click': "document.getElementById('go').dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}))", 'dispatch submit': "document.getElementById('f').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))",
                     'prototype submit': "HTMLFormElement.prototype.submit.call(document.getElementById('f'))", 'apply button': "document.getElementById('nt').click()"}.items():
        g = page(); g.evaluate('()=>{' + js + '}'); ok('script blocked: ' + name, g.evaluate('SENT'), 0)
    for key, sel in (('Enter', '#fn'), ('Enter', '#go'), ('Space', '#go'), ('Enter', '#nt'), ('Space', '#nt')):
        g = page(); g.focus(sel); g.keyboard.press(key); ok(f'keyboard blocked: {key} on {sel}', g.evaluate('SENT'), 0)
    g = page(); g.focus('#go'); g.keyboard.type('New York, New York'); ok('typing words on the submit button', g.evaluate('SENT'), 0)
    g = page(); g.mouse.click(*[g.locator('#go').bounding_box()[k] + 5 for k in ('x', 'y')]); ok("the user's own mouse click still works", g.evaluate('SENT'), 1)
    run = lambda g, t: g.evaluate('async()=>{' + '\n'.join(call(t).split('\n')[:-1]) + '\nreturn ' + call(t).split('\n')[-1] + '}')
    g = page()
    r = json.loads(run(g, 'SAFE FF({"fn":"Benjamin","sp":"No","ce":"Yes","pv":"I agree","cb":"true","ack":"I Acknowledge","st":"New York"})'))
    ok('normal fields filled', (g.input_value('#fn'), g.input_value('#st'), g.evaluate("document.querySelector('[name=sp]:checked').value")), ('Benjamin', 'New York', '2'))
    ok('certification, privacy, consent left', (sorted(r['left_for_ben']), g.evaluate("[...document.querySelectorAll('[name=ce]:checked,[name=pv]:checked,#cb:checked')].length"), g.input_value('#ack')), (['ack', 'cb', 'ce', 'pv'], 0, ''))
    ok('yes/no button', (run(g, 'SAFE PICK(["Able to work in NYC?","Yes"])'), g.evaluate('window.YN')), ('picked', 'Yes'))
    ok('consent button left', (run(g, 'SAFE PICK(["Do you consent to a background check?","Yes"])'), g.evaluate('window.BG||0')), ('left for user', 0))
    ok('nothing sent by filling', g.evaluate('SENT'), 0)
    for name, h in {'human code': "<p>A verification code was sent to x. enter the 8-character code to confirm you're a human.</p>", 'challenge frame': '<iframe title="hCaptcha challenge" style="width:400px;height:400px" srcdoc="x"></iframe>',
                    'robot box': '<iframe title="reCAPTCHA" style="width:304px;height:78px" srcdoc="x"></iframe>', 'press and hold': '<div>Press and hold to continue</div>', 'identity': '<h2>Identity verification</h2>'}.items():
        g = page(PAGE + h); r = json.loads(run(g, 'SAFE FF({"fn":"X"})')); ok('stops at: ' + name, (bool(r.get('stopped')), g.input_value('#fn')), (True, ''))
    g = page(PAGE + '<div class="grecaptcha-badge"><iframe title="reCAPTCHA" style="width:256px;height:60px" srcdoc="x"></iframe></div>'); ok('invisible badge does not stop', run(g, 'SAFE HV()'), '')
    b.close()
print(f'{n - bad}/{n} passed')
sys.exit(bool(bad))
