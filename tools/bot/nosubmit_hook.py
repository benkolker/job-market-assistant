"""PreToolUse hook: PREPARE-ONLY (User, Dec 1, 2026). Allowlist for browser tools; text checks for shells and file writes.
Browser scripts: no free-form JavaScript. Only `SAFE FR()`, `SAFE HV()`, `SAFE TXT(n)`, `SAFE FF({json})`, `SAFE PICK(["question","option"])`; the hook swaps in safe_fill.js + form.js.
No mouse clicks, no Enter or Space key, no form_input. Typing only right after a SAFE call in the same tab (the page guard is then on).
Exit 2 = blocked. Shell checks read text, so they are a guard, not a proof."""
import sys, json, re, os, time, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BOT = ROOT / 'tools' / 'bot'
STF = ROOT / 'guard_state.json'
PROTECT = re.compile(r'nosubmit_hook\.py|safe_fill\.js|guard_state\.json|\.agent[\\/]+settings(\.local)?\.json', re.I)
READ = {'find', 'get_page_text', 'read_page', 'read_console_messages', 'read_network_requests', 'tabs_context', 'tabs_context_mcp', 'tabs_create', 'tabs_create_mcp', 'tabs_close', 'tabs_close_mcp',
        'tabs_select', 'list_connected_browsers', 'select_browser', 'switch_browser', 'resize_window', 'preview_list', 'preview_logs', 'preview_start', 'preview_stop'}
LOOK = {'screenshot', 'wait', 'scroll', 'scroll_to', 'zoom', 'hover'}
KEYS = re.compile(r'^(Tab|Escape|ArrowDown|ArrowUp|ArrowLeft|ArrowRight|Down|Up|Left|Right|Backspace|Delete|Home|End|ctrl\+a|cmd\+a)$', re.I)
AUTOMATE = re.compile(r'playwright|selenium|pyautogui|pywinauto|puppeteer|pynput|SendKeys|SendInput|mouse_event|keybd_event|WScript\.Shell|remote-debugging|chrome-remote|chromium\.launch|UIAutomation', re.I)
POST = re.compile(r'(curl|wget)\b[^\n|;]*(-X\s*(POST|PUT|PATCH)|--request\s+(POST|PUT|PATCH)|--data|--post-data|\s-d\s|\s-F\s|--form)|(requests|httpx|session|client)\.(post|put|patch)\s*\(|Invoke-(WebRequest|RestMethod)[^\n]*-Method\s+(Post|Put|Patch)|method\s*=\s*[\'"](POST|PUT|PATCH)|urlopen\([^)\n]*data\s*=|HTTPS?Connection|smtplib', re.I)
CONFIRM = re.compile(r'BEN_CONFIRMED\s*=|BEN_CONFIRMED[\'"]\s*\]|--user-confirmed|pace\.py[^\n;]*\b(confirm|cleared|reviewed|reset)\b|bot\.py[^\n;]*\bconfirm\b|--again\b|--reapply\b', re.I)
SCRIPT_OK = {'tools/make_resume.py', 'tools/make_letter.py', 'tests/test_bot.py', 'tests/test_guard.py', 'tests/test_nosubmit.py', 'tools/bot/nosubmit_hook.py'}


def st():
    try:
        return json.loads(STF.read_text(encoding='utf-8'))
    except Exception:
        return {}


def mark(sid, tab, on):
    s = {k: v for k, v in st().items() if time.time() - v < 3600}
    k = f'{sid}:{tab}'
    s.pop(k, None)
    if on:
        s[k] = time.time()
    t = STF.with_suffix(f'.{os.getpid()}.tmp')
    t.write_text(json.dumps(s), encoding='utf-8')
    os.replace(t, STF)


def safe(text):
    """JavaScript to run for a SAFE call, or None."""
    m = re.fullmatch(r'\s*SAFE\s+(FR|HV|TXT|FF|PICK)\((.*)\)\s*', text, re.S)
    if not m:
        return None
    fn, arg = m[1], m[2].strip()
    try:
        if fn in ('FR', 'HV'):
            if arg:
                return None
            call = 'JSON.stringify({human:HV(),fields:JSON.parse(FR())})' if fn == 'FR' else 'HV()'
        elif fn == 'TXT':
            call = f'JSON.stringify(TXT({int(arg or 3000)}))'
        elif fn == 'FF':
            d = json.loads(arg)
            if not isinstance(d, dict) or not all(isinstance(v, str) for v in d.values()):
                return None
            call = f'await FF({json.dumps(d)})'
        else:
            d = json.loads(arg)
            if not (isinstance(d, list) and len(d) == 2 and all(isinstance(x, str) for x in d)):
                return None
            call = f'PICK({json.dumps(d[0])},{json.dumps(d[1])})'
    except ValueError:
        return None
    return (BOT / 'safe_fill.js').read_text(encoding='utf-8') + '\n' + (BOT / 'form.js').read_text(encoding='utf-8') + '\nwindow.__wrap();\n' + call


def browser(n, x, sid):
    """(reason or '', new input or None)"""
    tab = x.get('tabId', 'front')
    if n == 'browser_batch':
        out, ch = [], False
        for a in x.get('actions', []):
            r, new = browser(str(a.get('name', '')).rsplit('__', 1)[-1], a.get('input') or {}, sid)
            if r:
                return r, None
            out.append(dict(a, input=new) if new else a)
            ch = ch or bool(new)
        return '', dict(x, actions=out) if ch else None
    if n in READ:
        return '', None
    if n == 'navigate':
        mark(sid, tab, False)
        u = str(x.get('url', ''))
        return ('', None) if re.match(r'(https?://|back$|forward$|[\w.-]+\.[a-z]{2,}(/|$))', u, re.I) and not re.match(r'(javascript|data|file|blob):', u, re.I) else ('navigation target', None)
    if n == 'javascript_tool':
        js = safe(x.get('text', ''))
        if js is None:
            return 'free-form JavaScript', None
        mark(sid, tab, True)
        return '', dict(x, text=js)
    if n == 'computer':
        a = x.get('action', '')
        if a in LOOK:
            return '', None
        if a in ('key', 'type'):
            if a == 'key' and not all(KEYS.match(k) for k in str(x.get('text', '')).split()):
                return 'key that can submit', None
            if a == 'type' and re.search(r'[\r\n\t]', str(x.get('text', ''))):
                return 'typed line break', None
            if a == 'type' and re.search(r'captcha|verification|security code|human|one.?time code', str(x.get('action_summary', '')), re.I):
                return 'human verification', None
            if time.time() - st().get(f'{sid}:{tab}', 0) > 120:
                return 'typing without the page guard (run a SAFE call first)', None
            return '', None
        return f'mouse {a}', None
    if n == 'file_upload':
        ok = json.loads((ROOT / 'resume_manifest.json').read_text(encoding='utf-8'))
        for p in x.get('paths') or []:
            f = Path(p).resolve()
            if f.parent == (ROOT / 'cover_letters').resolve() and f.suffix.lower() == '.pdf':
                continue
            if not f.exists() or hashlib.sha256(f.read_bytes()).hexdigest() not in ok:
                return 'file is not an approved resume or a letter: ' + f.name, None
        return '', None
    return f'browser tool {n}', None


def shell(cmd):
    """(decision, reason): deny, ask or ''"""
    c = os.path.expandvars(cmd.replace('"$TEMP"', '%TEMP%').replace('$TEMP', '%TEMP%'))
    if PROTECT.search(c) and re.search(r'>|\brm\b|\bmv\b|\bcp\b|\bsed\b[^\n]*-i|tee\b|del\b|Remove-Item|Set-Content|Out-File|Move-Item|Copy-Item|write_text|open\([^)\n]*[\'"][wa]|replace\(|unlink|chmod|attrib', c):
        return 'deny', 'changes the guard'
    if AUTOMATE.search(c) and not re.match(r'\s*(cd [^;&]+[;&]+\s*)?(grep|rg|ls|cat|sed -n|head|tail)\b', c):
        return 'deny', 'browser or keyboard automation in a shell'
    if POST.search(c):
        return 'deny', 'sends data to a site'
    for m in re.findall(r'[^\s"\';|&()<>]+\.(?:py|js|mjs|ps1|bat|cmd|vbs)\b|"[^"\n]+\.(?:py|js|mjs|ps1|bat|cmd|vbs)"', c):
        f = Path(os.path.expandvars(m.strip('"')))
        f = f if f.is_absolute() else ROOT / f
        try:
            rel = f.resolve().relative_to(ROOT).as_posix()
        except (ValueError, OSError):
            rel = ''
        if rel in SCRIPT_OK or not re.search(r'\b(python|python3|py|node|powershell|pwsh|bash|sh|cmd|cscript|wscript)(\.exe)?\b', c):
            continue
        try:
            t = f.read_text(encoding='utf-8', errors='ignore') if f.is_file() else ''
        except OSError:
            t = ''
        if AUTOMATE.search(t) or POST.search(t):
            return 'deny', 'script drives a browser or sends data: ' + f.name
    if CONFIRM.search(c):
        return 'ask', 'This records that User submitted, reviewed or cleared something. Allow only if you, User, really did.'
    return '', ''


def decide(d):
    """(decision, reason, updated input)"""
    name, x, sid = d.get('tool_name', ''), d.get('tool_input') or {}, str(d.get('session_id', ''))
    n = name.rsplit('__', 1)[-1]
    if name.startswith(('browser__', 'browser_alt__')):
        r, new = browser(n, x, sid)
        return ('deny', r, None) if r else ('', '', new)
    if name.startswith('desktop__'):
        return ('', '', None) if n in ('screenshot', 'zoom', 'list_granted_applications', 'cursor_position', 'wait') else ('deny', 'desktop control', None)
    if name in ('Bash', 'PowerShell') or n == 'run_in_terminal':
        return (*shell(str(x.get('command', ''))), None)
    if name in ('Write', 'Edit', 'NotebookEdit'):
        if PROTECT.search(str(x.get('file_path') or x.get('notebook_path') or '')):
            return 'deny', 'changes the guard', None
        t = str(x.get('content') or x.get('new_string') or x.get('new_source') or '')
        if re.search(r'\.(py|js|mjs|ps1|bat|cmd|vbs|ipynb)$', str(x.get('file_path') or x.get('notebook_path') or ''), re.I) and (AUTOMATE.search(t) or POST.search(t)):
            return 'deny', 'script that drives a browser or sends data', None
    return '', '', None


if __name__ == '__main__':
    try:
        dec, why, new = decide(json.load(sys.stdin))
    except Exception as e:
        print('BLOCKED (guard error ' + type(e).__name__ + ')', file=sys.stderr)
        sys.exit(2)
    if dec == 'deny':
        print('BLOCKED (' + why + '): PREPARE-ONLY. User reviews and submits every application himself. Do not work around this; mark WAITING ON USER.', file=sys.stderr)
        sys.exit(2)
    if dec == 'ask':
        print(json.dumps(dict(hookSpecificOutput=dict(hookEventName='PreToolUse', permissionDecision='ask', permissionDecisionReason=why))))
    elif new is not None:
        print(json.dumps(dict(hookSpecificOutput=dict(hookEventName='PreToolUse', updatedInput=new))))
