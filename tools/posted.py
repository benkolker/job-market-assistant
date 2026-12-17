"""the user's hard rule (Dec 15, 2026): apply only to jobs posted within the last 3 months. No confirmable date = skip.
Usage: python tools/posted.py URL [URL ...]      (Greenhouse, Lever, Ashby via their public feeds)
In code:  from posted import fresh ; ok, date, why = fresh(url)"""
import datetime, json, re, sys, urllib.request


def cutoff(today=None):
    t = today or datetime.date.today()
    m = t.month - 3
    y = t.year + (m - 1) // 12
    m = (m - 1) % 12 + 1
    d = min(t.day, [31, 29 if y % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return datetime.date(y, m, d)


def _get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'job-check'}), timeout=15) as h:
        return json.load(h)


def posted_date(url):
    """Returns a datetime.date, or None when the site does not state one."""
    try:
        m = re.search(r'greenhouse\.io/(?:embed/)?([^/?]+)/jobs/(\d+)', url)
        if m:
            d = _get(f'https://boards-api.greenhouse.io/v1/boards/{m[1]}/jobs/{m[2]}')
            s = d.get('first_published')
            return datetime.date.fromisoformat(s[:10]) if s else None
        m = re.search(r'jobs\.lever\.co/([^/?]+)/([0-9a-f-]{36})', url)
        if m:
            return datetime.date.fromtimestamp(_get(f'https://api.lever.co/v0/postings/{m[1]}/{m[2]}')['createdAt'] / 1000)
        m = re.search(r'ashbyhq\.com/([^/?]+)/([0-9a-f-]{36})', url)
        if m:
            for j in _get(f'https://api.ashbyhq.com/posting-api/job-board/{m[1]}')['jobs']:
                if j.get('id') == m[2] or m[2] in j.get('jobUrl', ''):
                    s = j.get('publishedAt')
                    return datetime.date.fromisoformat(s[:10]) if s else None
    except Exception:
        return None
    return None


def fresh(url, today=None):
    c = cutoff(today)
    d = posted_date(url)
    if d is None:
        return False, '', 'no posted date I can confirm'
    if d < c:
        return False, d.isoformat(), f'posted {d}, older than {c}'
    return True, d.isoformat(), ''


if __name__ == '__main__':
    for u in sys.argv[1:]:
        print(fresh(u), u)
