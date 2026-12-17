"""Playwright ATS adapters for autopilot_v2.

- Own Playwright code stays in charge (no browser-use / Skyvern / Nanobrowser).
- Reads accessibility tree text first; screenshots only when page text is empty
  (or when saving a hiccup/regression snapshot).
- Closes every tab after submit, skip, or dead link.
"""
from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from . import stops

SUPPORTED_ATS = (
    "greenhouse",
    "lever",
    "ashby",
    "workable",
    "smartrecruiters",
    "icims",
    "workday",
    "handshake",
)


def detect_ats(url: str) -> str:
    host = urlparse(url or "").netloc.lower()
    if "greenhouse.io" in host:
        return "greenhouse"
    if "lever.co" in host:
        return "lever"
    if "ashbyhq.com" in host:
        return "ashby"
    if "workable.com" in host:
        return "workable"
    if "smartrecruiters.com" in host:
        return "smartrecruiters"
    if "icims.com" in host:
        return "icims"
    if "myworkdayjobs.com" in host or "workday.com" in host:
        return "workday"
    if "joinhandshake.com" in host or "handshake" in host:
        return "handshake"
    return "generic"


EXTRACT_FIELDS_JS = r"""() => {
  const fields = [];
  const seenRadio = new Set();
  let idx = 0;
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const labelFor = (el) => {
    const q = el.closest('.application-question, .field, [class*="question"], [class*="Question"], fieldset');
    if (q) {
      const ql = q.querySelector('.application-label, .text, legend, label:not(:has(input[type="radio"])):not(:has(input[type="checkbox"])), h3, h4');
      if (ql && clean(ql.innerText)) return clean(ql.innerText);
    }
    if (el.labels && el.labels[0] && clean(el.labels[0].innerText)) return clean(el.labels[0].innerText);
    const aria = el.getAttribute('aria-label');
    if (aria && clean(aria)) return clean(aria);
    let p = el.parentElement;
    for (let i = 0; i < 5 && p; i++, p = p.parentElement) {
      const l = p.querySelector('label, legend, .application-label');
      if (l && clean(l.innerText) && !l.querySelector('input[type="radio"],input[type="checkbox"]')) return clean(l.innerText);
    }
    return clean(el.placeholder || el.name || el.id || '');
  };
  const root = document.querySelector('form') || document.body;
  root.querySelectorAll('input, textarea, select').forEach(el => {
    const type = (el.tagName === 'TEXTAREA') ? 'textarea' :
                 (el.tagName === 'SELECT') ? 'select' : (el.type || 'text').toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset'].includes(type)) return;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) return;
    if (type === 'radio' && el.name) {
      if (seenRadio.has(el.name)) return;
      seenRadio.add(el.name);
      const group = Array.from(root.querySelectorAll(`input[type="radio"][name="${CSS.escape(el.name)}"]`));
      const opts = group.map(r => clean((r.closest('label') || {}).innerText || r.value)).filter(Boolean);
      const fid = 'apv2_' + (idx++);
      el.setAttribute('data-apv2-id', fid);
      fields.push({
        id: fid,
        type: 'radio',
        label: labelFor(el),
        required: group.some(r => r.required || r.getAttribute('aria-required') === 'true'),
        options: opts
      });
      return;
    }
    const fid = 'apv2_' + (idx++);
    el.setAttribute('data-apv2-id', fid);
    const opts = type === 'select' ? Array.from(el.options).map(o => clean(o.text)).filter(Boolean) : [];
    fields.push({
      id: fid,
      type,
      label: labelFor(el),
      required: Boolean(el.required || el.getAttribute('aria-required') === 'true'),
      options: opts
    });
  });
  return fields;
}"""


@dataclass
class PageSnapshot:
    url: str
    ats: str
    a11y_text: str
    fields: list[dict[str, Any]]
    screenshot_path: str = ""
    site_stop: stops.StopDecision = stops.StopDecision(False)


def wait_for_form_ready(page: Any, url: str, ats: str) -> str:
    """Wait for SPA forms (especially Ashby) to mount; return final URL."""
    if ats == "ashby":
        try:
            page.wait_for_timeout(3500)
        except Exception:
            pass
        # Ashby job links often land on the Overview tab; switch to /application tab if needed
        if "/application" not in url.lower():
            try:
                app_tab = page.locator(
                    'a[href*="/application"], button:has-text("Application"), button:has-text("Apply for this Job")'
                ).first
                if app_tab.is_visible(timeout=3000):
                    app_tab.click(timeout=3000)
                    page.wait_for_timeout(2000)
            except Exception:
                pass
        try:
            page.wait_for_selector("form input, form textarea, form select, input[type='email']", timeout=8000)
        except Exception:
            pass
    elif ats in ("workday", "icims", "workable", "smartrecruiters"):
        try:
            page.wait_for_timeout(2000)
            page.wait_for_selector("input, textarea, select", timeout=8000)
        except Exception:
            pass
    else:
        try:
            page.wait_for_selector("form, input, textarea, select", timeout=5000)
        except Exception:
            pass
    try:
        return page.url or url
    except Exception:
        return url


def capture_page_snapshot(
    page: Any,
    url: str,
    save_dir: Optional[Path] = None,
    slug: str = "page",
    force_screenshot: bool = False,
) -> PageSnapshot:
    """Read accessibility tree text + structured fields; screenshot only if empty or forced."""
    ats = detect_ats(url)
    url = wait_for_form_ready(page, url, ats)
    a11y_text = ""
    try:
        if hasattr(page, "locator"):
            a11y_text = page.locator("body").aria_snapshot(timeout=10000) or ""
    except Exception:
        try:
            a11y_text = page.inner_text("body", timeout=10000) or ""
        except Exception:
            a11y_text = ""

    site_stop = stops.detect_site_stop(a11y_text)
    fields: list[dict[str, Any]] = []
    if not site_stop.blocked:
        try:
            fields = page.evaluate(EXTRACT_FIELDS_JS) or []
        except Exception:
            fields = []

    shot_path = ""
    if save_dir is not None:
        save_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", slug)[:50]
        (save_dir / f"{safe_slug}_{ts}.a11y.txt").write_text(a11y_text, encoding="utf-8")
        (save_dir / f"{safe_slug}_{ts}.fields.json").write_text(
            json.dumps({"url": url, "ats": ats, "fields": fields}, indent=2), encoding="utf-8"
        )
        if force_screenshot or not a11y_text.strip():
            sp = save_dir / f"{safe_slug}_{ts}.png"
            try:
                page.screenshot(path=str(sp), full_page=True)
                shot_path = str(sp)
            except Exception:
                shot_path = ""

    return PageSnapshot(
        url=url,
        ats=ats,
        a11y_text=a11y_text,
        fields=fields,
        screenshot_path=shot_path,
        site_stop=site_stop,
    )
