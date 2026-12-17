"""Rank all OK jobs in clean_unapplied_queue_2026-12-16.csv by the user's Master Plan priority."""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "clean_unapplied_queue_2026-12-16.csv"
OUT = ROOT / "ranked_apply_list_2026-12-16.csv"

TARGET_SECTOR = re.compile(
    r"nonprofit|regional|jpro|jfna|federation|hillel|ajc|aipac|birthright|hadassah|jcc|"
    r"wiz|monday\.com|cyberark|check point|fiverr|wix|etoro|global-?e|navan|melio|gong|orca|snyk|hibob",
    re.I,
)
GEOPOL_RISK = re.compile(
    r"geopolit|intelligence|investigat|advisory|policy|diplomat|international|security|"
    r"risk|compliance|sanction|threat|due diligence|research|strategic|think tank|berkman",
    re.I,
)
FINTECH_DATA = re.compile(
    r"fintech|financial|analyst|data|analytics|operations|strategy|business|sql|\bbi\b|reporting|insights|automation|associate",
    re.I,
)
ENTRY_FIT = re.compile(r"\b(junior|entry|associate|analyst|coordinator|fellow|specialist|i|1)\b", re.I)
TOO_SENIOR_OR_SALES = re.compile(
    r"\b(senior|sr\.?|staff|principal|director|vp|vice president|head of|lead|manager|architect|"
    r"account executive|ae|sdr|bdr|sales|recruiter|nurse|physician|attorney|counsel)\b",
    re.I,
)


def main() -> None:
    with SRC.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    scored = []
    for r in rows:
        if r["employer_flag"] != "OK":
            continue
        co = r["company"]
        role = r["role"]
        url = r["url"]
        comb = f"{co} {role} {url}"
        score = 50
        tags = []

        if r["source_queue"] == "manual_ben_dec16":
            score += 45
            tags.append("User priority")
        if TARGET_SECTOR.search(comb):
            score += 25
            tags.append("Target Sector")
        if GEOPOL_RISK.search(comb):
            score += 22
            tags.append("Geopol/Risk/Research")
        if FINTECH_DATA.search(role):
            score += 18
            tags.append("Analyst/Data/Ops")
        if ENTRY_FIT.search(role):
            score += 10
        if TOO_SENIOR_OR_SALES.search(role):
            score -= 35
            tags.append("Senior/Sales")
        if r["check_status"] == "LIVE":
            score += 5
        if r["posted_date"] and r["posted_date"] >= "2026-11-15":
            score += 6
            tags.append("Fresh")

        row_out = dict(r)
        row_out["priority_score"] = score
        row_out["tags"] = ", ".join(tags)
        scored.append(row_out)

    scored.sort(key=lambda x: (-x["priority_score"], x["company"].lower()))

    fns = ["priority_score", "tags", "company", "role", "url", "posted_date", "check_status", "detail"]
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fns, extrasaction="ignore")
        w.writeheader()
        w.writerows(scored)

    print(f"Ranked {len(scored)} OK jobs -> {OUT.name}")
    for i, r in enumerate(scored[:25], 1):
        print(f"{i:2d}. [{r['priority_score']}] {r['company']} - {r['role']} ({r['tags']}) | {r['url']}")


if __name__ == "__main__":
    main()
