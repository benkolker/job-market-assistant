// Loaded by the hook together with form.js. Nothing here submits. Every call installs the page guard first.
(() => {
  if (window.__PG) return; window.__PG = true;
  const no = e => { e.preventDefault(); e.stopImmediatePropagation(); window.__PGN = (window.__PGN || 0) + 1; };
  const SUBTXT = /^\s*(submit|apply( now)?$|send|finish|complete|continue|next|review|confirm|agree|accept|i agree|sign)/i;
  const isSub = t => { const b = t && t.closest && t.closest('button,input,a,[role=button]'); return !!b && (b.type === 'submit' || b.type === 'image' || (b.tagName === 'BUTTON' && !b.getAttribute('type') && !!b.form) || SUBTXT.test(b.innerText || b.value || b.getAttribute('aria-label') || '')); };
  const LEGAL = /consent|agree|acknowledg|certif|attest|declar|privacy|terms|signature|e-?sign|under penalty|authori[sz]e .{0,40}(check|investigat|contact)|arbitration|accurate and complete|true and (correct|complete)|captcha|verif(y|ication)|not a robot|human/i;
  const HUMAN = /confirm you.?re (a )?human|verify (that )?you are (a )?human|i.?m not a robot|verification code was sent|security code|press (and|&) hold|unusual traffic|are you a robot|identity verification/i;
  // the user's own mouse click on a submit control opens a 5 minute window, because many sites finish a submission in their own script. Agent has no mouse.
  let mouse = 0; const isHuman = () => Date.now() - mouse < 300000;
  window.addEventListener('click', e => { if (!isSub(e.target)) return; if (e.isTrusted && e.detail > 0) { mouse = Date.now(); return; } if (!isHuman()) no(e); }, true);
  const S0 = HTMLFormElement.prototype.submit, R0 = HTMLFormElement.prototype.requestSubmit;
  HTMLFormElement.prototype.submit = function () { if (isHuman()) return S0.apply(this, arguments); window.__PGN = (window.__PGN || 0) + 1; };
  HTMLFormElement.prototype.requestSubmit = function () { if (isHuman()) return R0.apply(this, arguments); window.__PGN = (window.__PGN || 0) + 1; };
  window.addEventListener('submit', e => { if (!isHuman()) no(e); }, true);
  window.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && isSub(e.target) && !isHuman()) no(e); }, true);
  window.addEventListener('keyup', e => { if ((e.key === 'Enter' || e.key === ' ') && isSub(e.target) && !isHuman()) no(e); }, true);
  const vis = e => !!(e && (e.offsetParent || e.getClientRects().length));
  const txt = e => e ? (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim() : '';
  // visible human check on this page, or ''
  window.HV = () => {
    const fr = [...document.querySelectorAll('iframe')].find(f => /captcha|challenge|turnstile|arkose|funcaptcha|persona|veriff/i.test((f.src || '') + (f.title || '')) && vis(f) && f.getBoundingClientRect().width > 120 && f.getBoundingClientRect().height > 60 && getComputedStyle(f).visibility !== 'hidden' && !f.closest('.grecaptcha-badge'));
    if (fr) return 'challenge frame: ' + (fr.title || fr.src).slice(0, 60);
    const m = (document.body ? document.body.innerText : '').match(HUMAN);
    return m ? 'text: ' + m[0] : '';
  };
  // only words a person wrote for this one field decide whether it is legal/consent; a parent form's text is not used
  window.__legal = (L, v) => LEGAL.test(L || '') || LEGAL.test(String(v || '')) && !/^(yes|no)$/i.test(String(v).trim());
  window.TXT = n => ({ human: HV(), title: document.title, text: txt(document.body).slice(0, Math.min(+n || 3000, 8000)) });
  window.__wrap = () => {
    const raw = window.FF;
    window.FF = async map => {
      const h = HV(); if (h) return JSON.stringify({ stopped: h });
      const F = JSON.parse(FR()), by = {}, left = [], ok = {}; F.forEach(f => by[f.id] = f);
      for (const [k, v] of Object.entries(map)) { const f = by[k]; if (!f || f.type === 'file' || f.type === 'checkbox' || __legal(f.label, v)) left.push(k); else ok[k] = v; }
      const r = JSON.parse(await raw(ok)); r.left_for_ben = left; const h2 = HV(); if (h2) r.stopped = h2; return JSON.stringify(r);
    };
    // Yes/No style buttons and single-choice options inside one labelled field. Never type=submit, never a legal or consent field.
    window.PICK = (q, v) => {
      const h = HV(); if (h) return 'stopped: ' + h;
      const c = [...document.querySelectorAll('[class*=_fieldEntry],.application-question,fieldset,[role=radiogroup]')].filter(x => txt(x.querySelector('label,legend,.application-label') || x).startsWith(q));
      if (c.length !== 1) return 'fields matched: ' + c.length;
      if (__legal(txt(c[0]), v)) return 'left for user';
      const b = [...c[0].querySelectorAll('button[type=button],label')].filter(x => txt(x) === v);
      if (b.length !== 1) return 'options matched: ' + b.length;
      if (b[0].tagName === 'BUTTON' && isSub(b[0])) return 'refused';
      b[0].click(); return 'picked';
    };
  };
})();
