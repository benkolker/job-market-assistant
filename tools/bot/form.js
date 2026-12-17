// Compact form reader and filler. No submit function on purpose.
// FR() -> JSON of visible fields: [{id,label,type,options,required,value,error}]
// FF({id:value}) -> fills by field id, returns {done, failed}. Never ticks a lone checkbox, never uploads, never clicks buttons.
(() => {
  const vis = e => !!(e.offsetParent || e.getClientRects().length);
  const txt = e => e ? (e.innerText || e.textContent || '').replace(/\s+/g, ' ').trim() : '';
  const label = e => {
    const l = e.id && document.querySelector(`label[for="${CSS.escape(e.id)}"]`);
    if (l) return txt(l);
    const by = e.getAttribute('aria-labelledby');
    if (by) { const t = by.split(' ').map(i => txt(document.getElementById(i))).join(' ').trim(); if (t) return t; }
    if (e.getAttribute('aria-label')) return e.getAttribute('aria-label');
    if (e.closest('label')) return txt(e.closest('label'));
    const w = e.closest('fieldset,.field,.field-wrapper,[class*=question],[class*=field]');
    return w ? txt(w.querySelector('legend,label')) : '';
  };
  const gl = e => { const aq = e.closest('.application-question,[class*=_fieldEntry]'); if (aq) { const l = aq.querySelector('.application-label,[class*=_heading],label'); if (l) return txt(l); } const s = e.closest('fieldset,[role=radiogroup],[role=group]'); if (!s) return ''; const lg = s.querySelector('legend'); if (lg) return txt(lg); const by = s.getAttribute('aria-labelledby'); return by ? txt(document.getElementById(by)) : s.getAttribute('aria-label') || ''; };
  const err = e => { const i = e.getAttribute('aria-errormessage') || e.getAttribute('aria-describedby') || ''; return e.getAttribute('aria-invalid') === 'true' ? (i.split(' ').map(x => txt(document.getElementById(x))).join(' ').trim() || 'invalid') : ''; };
  const rs = e => { const k = Object.keys(e).find(k => k.startsWith('__reactFiber')); let f = k && e[k]; while (f && !(f.stateNode && typeof f.stateNode.selectOption === 'function')) f = f.return; return f && f.stateNode; };
  const rsOpts = s => { const o = []; const w = a => (a || []).forEach(x => x.options ? w(x.options) : o.push(x)); w(s && s.props.options); return o; };
  const oname = o => String(o.label ?? o.name ?? o.value ?? '');
  const key = (e, i) => e.id || e.name || 'f' + i;
  const all = () => [...document.querySelectorAll('input,select,textarea')].filter(e => !['hidden', 'submit', 'button', 'search'].includes(e.type) && (vis(e) || e.type === 'file' || e.type === 'radio' || e.type === 'checkbox') && !/recaptcha|captcha/i.test(e.id + e.name) && !(e.getAttribute('aria-hidden') === 'true' || (!e.id && e.tabIndex === -1) || /requiredInput/.test(e.className)) && !(e.id || '').startsWith('iti-'));
  window.FR = () => {
    const out = [], seen = new Set();
    all().forEach((e, i) => {
      if (e.type === 'radio' || (e.type === 'checkbox' && e.name && document.getElementsByName(e.name).length > 1)) {
        if (seen.has(e.name)) return; seen.add(e.name);
        const g = [...document.getElementsByName(e.name)];
        out.push({ id: e.name, label: gl(e) || label(e), type: e.type === 'radio' ? 'radio' : 'checks', options: g.map(label), required: g.some(x => x.required || x.getAttribute('aria-required') === 'true') || /\*\s*$/.test(gl(e)), value: g.filter(x => x.checked).map(label).join('; '), error: err(e) });
        return;
      }
      const L = label(e), o = { id: key(e, i), label: L, type: e.tagName === 'SELECT' ? 'select' : e.tagName === 'TEXTAREA' ? 'textarea' : e.type, required: e.required || e.getAttribute('aria-required') === 'true' || /\*\s*$/.test(L), value: e.type === 'checkbox' ? (e.checked ? 'checked' : '') : e.type === 'file' ? [...e.files].map(f => f.name).join() : e.value, error: err(e) };
      if (e.tagName === 'SELECT') { o.options = [...e.options].filter(x => x.value).map(x => txt(x)); o.value = e.value ? txt(e.selectedOptions[0]) : ''; }
      if (e.getAttribute('role') === 'combobox') { const s = rs(e); o.type = 'select'; o.options = rsOpts(s).map(oname).slice(0, 25); const c = e.closest('[class*=control]'); o.value = [...(c ? c.querySelectorAll('[class*=single-value],[class*=multi-value__label]') : [])].map(txt).join('; '); }
      if (e.type === 'file') { const w = e.closest('[class*=file],[class*=upload],fieldset,.field'); if (!o.value && w) { const m = txt(w).match(/[\w .\-()]+\.(pdf|docx?)/i); if (m) o.value = m[0].trim(); } }
      ['options', 'error'].forEach(k => { if (!o[k] || !o[k].length) delete o[k]; });
      out.push(o);
    });
    return JSON.stringify(out);
  };
  window.FF = async map => {
    const done = [], failed = [], sleep = t => new Promise(r => setTimeout(r, t));
    for (const [id, v] of Object.entries(map)) {
      const g = [...document.getElementsByName(id)].filter(x => x.type === 'radio' || x.type === 'checkbox');
      if (g.length > 1) { const m = g.filter(x => label(x).toLowerCase() === String(v).toLowerCase()); if (m.length === 1) { if (!m[0].checked) m[0].click(); done.push(id); } else failed.push(id); continue; }
      const e = document.getElementById(id) || document.getElementsByName(id)[0] || all()[+(/^f(\d+)$/.exec(id) || [])[1]];
      if (!e || e.type === 'checkbox' || e.type === 'file') { failed.push(id); continue; }
      if (e.tagName === 'SELECT') { const m = [...e.options].filter(x => txt(x).toLowerCase() === String(v).toLowerCase()); if (m.length !== 1) { failed.push(id); continue; } e.value = m[0].value; e.dispatchEvent(new Event('change', { bubbles: true })); done.push(id); continue; }
      if (e.getAttribute('role') === 'combobox') { const s = rs(e), m = rsOpts(s).filter(o => oname(o).toLowerCase() === String(v).toLowerCase()); if (m.length !== 1) { failed.push(id); continue; } s.selectOption(m[0]); await sleep(150); done.push(id); continue; }
      const p = e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      e.focus(); Object.getOwnPropertyDescriptor(p, 'value').set.call(e, String(v)); ['input', 'change', 'blur'].forEach(n => e.dispatchEvent(new Event(n, { bubbles: true })));
      (e.value === String(v) ? done : failed).push(id);
    }
    return JSON.stringify({ done: done.length, failed });
  };
})();
