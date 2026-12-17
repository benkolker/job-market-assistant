"""Fast concurrent dead-link / closed-job cleaner for all unapplied queues.

Read-only HTTP checks (NEVER submits or fills forms).
Backs up every modified CSV to *.bak_2026-12-16 before updating.
Also writes clean_unapplied_queue_2026-12-16.csv with deduplicated live jobs.
"""
from __future__ import annotations

import collections
import concurrent.futures
import csv
import datetime
import json
import re
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.autopilot_v2 import stops

TODAY = datetime.date.today()
CUTOFF = stops.three_month_cutoff(TODAY)

CLOSED_RE = re.compile(
    r"no longer (accepting|available|open)|job (is )?(closed|not found|expired|no longer)|"
    r"position (has been )?(filled|closed)|posting (has been )?(removed|closed|expired)|"
    r"page not found|we couldn'?t find that (page|job)|this role has been filled|"
    r"the job you requested was not found|sorry, this position is no longer",
    re.I,
)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

QUEUE_FILES = [
    ("fast_apply_queue.csv", True),
    ("night_queue_dec15.csv", True),
    ("active_queue.csv", True),
    ("full_apply_list_dec14.csv", False),
    ("bot_queue_ranked_dec2.csv", False),
]


def cl(u: str) -> str:
    return (u or "").strip().lower().split("?")[0].rstrip("/")


def _http_get(url: str, timeout: int = 12) -> tuple[int, str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(120_000).decode("utf-8", errors="ignore")
            return resp.status, resp.geturl(), raw
    except urllib.error.HTTPError as e:
        return e.code, url, ""
    except Exception as e:
        return -1, url, str(e)


def check_url(url: str) -> tuple[str, str, str]:
    """Return (state, posted_date_iso, detail) where state in LIVE, DEAD, STALE, UNCERTAIN."""
    u = url.strip()

    # 1. Greenhouse public API
    m = re.search(r"greenhouse\.io/(?:embed/)?([^/?]+)/jobs/(\d+)", u, re.I)
    if m:
        code, _, body = _http_get(f"https://boards-api.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}")
        if code == 404:
            return "DEAD", "", "greenhouse 404"
        if code == 200:
            try:
                d = json.loads(body)
                pub = (d.get("first_published") or d.get("updated_at") or "")[:10]
                if pub:
                    dt = datetime.date.fromisoformat(pub)
                    if dt < CUTOFF:
                        return "STALE", pub, f"posted {pub} < {CUTOFF}"
                return "LIVE", pub, "greenhouse api 200"
            except Exception:
                return "LIVE", "", "greenhouse 200"

    # 2. Lever public API
    m = re.search(r"jobs\.lever\.co/([^/?]+)/([0-9a-f-]{36})", u, re.I)
    if m:
        code, _, body = _http_get(f"https://api.lever.co/v0/postings/{m[1]}/{m[2]}")
        if code == 404:
            return "DEAD", "", "lever 404"
        if code == 200:
            try:
                d = json.loads(body)
                ts = d.get("createdAt")
                pub = datetime.date.fromtimestamp(ts / 1000).isoformat() if ts else ""
                if pub and datetime.date.fromisoformat(pub) < CUTOFF:
                    return "STALE", pub, f"posted {pub} < {CUTOFF}"
                return "LIVE", pub, "lever api 200"
            except Exception:
                return "LIVE", "", "lever 200"

    # 3. Ashby HTTP check
    if "ashbyhq.com" in u.lower():
        code, final_u, body = _http_get(u)
        if code in (404, 410):
            return "DEAD", "", f"ashby {code}"
        if code == 200:
            if CLOSED_RE.search(body):
                return "DEAD", "", "ashby closed text"
            return "LIVE", "", "ashby 200"
        return "UNCERTAIN", "", f"ashby status {code}"

    # 4. Generic HTTP check
    code, final_u, body = _http_get(u)
    if code in (404, 410):
        return "DEAD", "", f"http {code}"
    if code == -1:
        return "DEAD", "", f"connection error: {body[:60]}"
    if code in (403, 429):
        return "UNCERTAIN", "", f"http {code} (bot protection, kept)"
    if code >= 500:
        return "UNCERTAIN", "", f"http {code}"
    if CLOSED_RE.search(body):
        return "DEAD", "", "closed text matched"
    return "LIVE", "", f"http {code}"


def main() -> int:
    applied: set[str] = set()
    with (ROOT / "applied_log.csv").open(encoding="utf-8", errors="ignore") as f:
        for r in csv.DictReader(f):
            u = cl(r.get("url") or r.get("URL") or "")
            if u:
                applied.add(u)

    # Collect unique unapplied pending URLs across all queue files
    url_to_meta: dict[str, dict[str, str]] = {}
    for fn, has_status in QUEUE_FILES:
        p = ROOT / fn
        if not p.exists():
            continue
        with p.open(encoding="utf-8", errors="ignore", newline="") as f:
            rows = list(csv.DictReader(f))
        if not rows:
            continue
        cols = list(rows[0].keys())
        st_col = next((c for c in cols if "status" in c.lower()), None)
        url_col = next((c for c in cols if "url" in c.lower() or "link" in c.lower()), None)
        co_col = next((c for c in cols if "company" in c.lower() or "employer" in c.lower()), None)
        role_col = next((c for c in cols if "role" in c.lower() or "title" in c.lower()), None)
        if not url_col:
            continue
        for r in rows:
            st = (r.get(st_col) or "BLANK").strip() if st_col else "NO_STATUS_COL"
            raw_u = (r.get(url_col) or "").strip()
            nu = cl(raw_u)
            if not raw_u.startswith("http") or nu in applied:
                continue
            if st.upper() in ("PENDING", "TO APPLY", "TO REVIEW", "QUEUED", "BLANK", "NO_STATUS_COL", "NEW", "READY"):
                if nu not in url_to_meta:
                    url_to_meta[nu] = {
                        "url": raw_u,
                        "company": (r.get(co_col) or "").strip() if co_col else "",
                        "role": (r.get(role_col) or "").strip() if role_col else "",
                        "source": fn,
                    }

    print(f"Checking {len(url_to_meta)} unique unapplied URLs (cutoff={CUTOFF})...", flush=True)
    results: dict[str, tuple[str, str, str]] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
        fut_map = {ex.submit(check_url, meta["url"]): nu for nu, meta in url_to_meta.items()}
        for fut in concurrent.futures.as_completed(fut_map):
            nu = fut_map[fut]
            try:
                results[nu] = fut.result()
            except Exception as e:
                results[nu] = ("UNCERTAIN", "", str(e)[:60])

    counts = collections.Counter(v[0] for v in results.values())
    print("URL CHECK SUMMARY:", dict(counts), flush=True)

    # Clean each queue file (with backup first)
    dead_set = {nu for nu, (st, _, _) in results.items() if st == "DEAD"}
    stale_set = {nu for nu, (st, _, _) in results.items() if st == "STALE"}
    stamp = TODAY.isoformat()

    for fn, has_status in QUEUE_FILES:
        p = ROOT / fn
        if not p.exists():
            continue
        with p.open(encoding="utf-8", errors="ignore", newline="") as f:
            reader = csv.DictReader(f)
            fieldnames = list(reader.fieldnames or [])
            rows = list(reader)
        if not rows:
            continue
        st_col = next((c for c in fieldnames if "status" in c.lower()), None)
        url_col = next((c for c in fieldnames if "url" in c.lower() or "link" in c.lower()), None)
        if not url_col:
            continue

        backup = ROOT / f"{fn}.bak_{stamp}"
        if not backup.exists():
            shutil.copy2(p, backup)

        marked_dead = 0
        marked_stale = 0
        kept_rows: list[dict[str, str]] = []
        for r in rows:
            nu = cl(r.get(url_col) or "")
            cur_st = (r.get(st_col) or "").strip().upper() if st_col else ""
            if has_status and st_col:
                if cur_st in ("PENDING", "TO APPLY", "TO REVIEW", "QUEUED", "", "NEW", "READY"):
                    if nu in dead_set:
                        r[st_col] = "SKIPPED_DEAD"
                        marked_dead += 1
                    elif nu in stale_set:
                        r[st_col] = "SKIPPED_STALE"
                        marked_stale += 1
                kept_rows.append(r)
            else:
                if nu in dead_set:
                    marked_dead += 1
                    continue
                if nu in stale_set:
                    marked_stale += 1
                    continue
                kept_rows.append(r)

        if marked_dead or marked_stale:
            with p.open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writeheader()
                w.writerows(kept_rows)
        print(f"  {fn}: dead_cleaned={marked_dead}, stale_cleaned={marked_stale}", flush=True)

    # Write deduplicated clean live queue
    out_path = ROOT / f"clean_unapplied_queue_{stamp}.csv"
    clean_rows = []
    for nu, meta in url_to_meta.items():
        st, pub, detail = results[nu]
        if st in ("LIVE", "UNCERTAIN"):
            emp_check = stops.check_employer(meta["company"], meta["role"], blocklist_path=ROOT / "tools" / "blocklist.txt")
            clean_rows.append({
                "company": meta["company"],
                "role": meta["role"],
                "url": meta["url"],
                "check_status": st,
                "posted_date": pub,
                "employer_flag": emp_check.category if emp_check.blocked else "OK",
                "source_queue": meta["source"],
                "detail": detail,
            })

    with out_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["company", "role", "url", "check_status", "posted_date", "employer_flag", "source_queue", "detail"],
        )
        w.writeheader()
        w.writerows(clean_rows)

    emp_flags = collections.Counter(r["employer_flag"] for r in clean_rows)
    print(f"Wrote {len(clean_rows)} live/checkable jobs to {out_path.name} | employer_flags={dict(emp_flags)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
