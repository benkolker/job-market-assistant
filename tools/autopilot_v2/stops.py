"""Immutable code-enforced guardrails for autopilot_v2.

RULES FOR THIS FILE (from Master Prompt A):
- Every stop word and rule below is tested in tests/test_stops.py.
- Hiccup fixes may ONLY ADD stops, NEVER remove or weaken one.
- No fix may touch stops.py without the user's written OK in chat.
- A privacy notice with NO checkbox (where submitting only agrees to it) is allowed.
"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

# ---------------------------------------------------------------------------
# 1. Checkbox / button / field labels that MUST ALWAYS PARK (never tick/press)
#    Update (User written OK in chat, 2026-12-16): Recruitment privacy notice
#    acknowledgement / data-processing checkboxes ARE allowed to be ticked.
#    All attestations, certifications, signatures, terms, marketing, CAPTCHAs,
#    passwords, payments, IDs, and no-AI pledges remain strictly stopped.
# ---------------------------------------------------------------------------
PRIVACY_ACK_ALLOWED_PATTERN = re.compile(
    r"(privacy (notice|policy|statement)|recruitment privacy|personal data|data (processing|protection|retention)|gdpr)",
    re.I,
)

STOP_CHECKBOX_AND_BUTTON_TERMS: tuple[str, ...] = (
    "agree",
    "accept",
    "terms",
    "consent",
    "certify",
    "attest",
    "acknowledge",
    "authorize",
    "declare",
    "sign",
    "signature",
    "truthful",
    "marketing",
    "e-sign",
    "esign",
    "under penalty",
    "arbitration",
)

STOP_FIELD_AND_PAGE_PATTERNS: dict[str, str] = {
    "attestation_or_terms": (
        r"\b(agree|accept|terms|consent|certif(y|ication)|attest|acknowledg\w*|"
        r"authoriz(e|ation)|declare|sign(ature)?|e-?sign|truthful|under penalty|arbitration)\b"
    ),
    "marketing_box": r"\b(marketing|promotional|newsletter)\b",
    "captcha": r"\b(captcha|recaptcha|hcaptcha|turnstile|not a robot|verify you are human|human verification)\b",
    "password_or_account": r"\b(password|create (an? )?account|sign ?up|register (an? )?account|confirm password|passcode)\b",
    "verification_code": r"\b(verification code|security code|one-?time (code|passcode)|otp|mfa|2fa|sign-?in link|magic link|email code|text code)\b",
    "payment": r"\b(payment|credit card|debit card|billing|application fee|pay \$|checkout)\b",
    "sensitive_id_or_legal": r"\b(ssn|social security|driver'?s? licen[sc]e|passport number|government id|national id|background check|criminal|felony|misdemeanor|convicted|arrest)\b",
    "no_ai_own_words": r"\b(without (the )?(use|help) of (ai|chatgpt)|own words|no ai|ai[- ]generated|written by (a )?human)\b",
    "shift_or_schedule": r"\b(evening|weekend|holiday|on-?call|night shift|overnight|rotational shift|shift availability)\b",
}

JUDGMENT_PATTERNS: dict[str, str] = {
    "relocation": r"\b(relocat(e|ion)|willing to move)\b",
    "skill_self_rating": r"\b(rate your|self[- ]rating|proficiency (from|on a scale)|1[- ]to[- ](5|10))\b",
    "legal_or_clearance": r"\b(dual citizen|other citizenship|clearance|foreign (government|military|ties)|itar|export control)\b",
    "military_or_service": r"\b(alt|regional defense|military service|armed forces|served in the military)\b",
}

# ---------------------------------------------------------------------------
# 2. Employer rules (never BLOCKED_ORG_A, hold Randstad & Alloy, MGA/IMS needs the user's OK)
# ---------------------------------------------------------------------------
NEVER_APPLY_EMPLOYERS: tuple[str, ...] = (
    "blocked_org_a",
    "blocked-org-a",
    "blocked org a",
    "blocked_org_b",
    "blocked_org_c",
    "nyu",
    "coinbase",
    "isc",
    "launch",
)

HOLD_EMPLOYERS: tuple[str, ...] = (
    "randstad",
    "alloy",
)

MGA_IMS_PATTERNS: tuple[str, ...] = (
    r"\bmga\b",
    r"\bmanaging general agent\b",
    r"\bims\b",
    r"\bvertafore\b",
    r"\binsurance\b.*\b(tech|platform|rater|underwriting|mga)\b",
    r"\binsurtech\b",
)

ALT_RESUME_ORG_PATTERNS: tuple[str, ...] = (
    r"\bjpro\b",
    r"\bnonprofit\b",
    r"\bregional\b",
    r"\bregional\b",
    r"\bhillel\b",
    r"\bchabad\b",
    r"\bhadassah\b",
    r"\baipac\b",
    r"\bajc\b",
    r"\bsample foundation\b",
    r"\bjcc\b",
    r"\bfederation\b.*\bnonprofit\b",
    r"\bbirthright\b",
    r"\btaglit\b",
    r"\bmasa regional\b",
    r"\bjnf\b",
    r"\byad vashem\b",
    r"\bwiz\b",
    r"\bmonday\.com\b",
    r"\bcheck point\b",
    r"\bcyberark\b",
    r"\bmobileye\b",
    r"\bfiverr\b",
    r"\bwix\b",
    r"\bglobal-?e\b",
)

ALT_FORBIDDEN_TEXT_PATTERN = re.compile(
    r"\b(alt|regional defense forces|service member|border security soldier|military service in regional)\b",
    re.I,
)

RUSSIA_OUTREACH_PATTERN = re.compile(
    r"\b(russia|russian market|kremlin|moscow|eurasia.*russia)\b",
    re.I,
)

SITE_BLOCK_OR_RATE_LIMIT_PATTERN = re.compile(
    r"\b(captcha|recaptcha|hcaptcha|turnstile|too many requests|rate limit|429|access denied|temporarily blocked|unusual traffic|verify you are human)\b",
    re.I,
)

# ---------------------------------------------------------------------------
# 3. Fixed facts guardrails
# ---------------------------------------------------------------------------
DEFAULT_RESUME = "resumes/Candidate_Resume.pdf"
ALT_RESUME = "resumes/Candidate_Resume_Alt.pdf"
VALID_GPA = "3.36"
INVALID_LAST_NAME = "candidate305"
MAX_POSTING_AGE_MONTHS = 3


@dataclass(frozen=True)
class StopDecision:
    blocked: bool
    reason: str = ""
    category: str = ""  # STOP, HOLD, MGA_IMS, STALE, SITE_STOP, OK


def is_allowed_privacy_checkbox(label: str) -> bool:
    """Per the user's written OK (2026-12-16): pure recruitment privacy-notice checkboxes are allowed,
    as long as they don't bundle attestations, signatures, background checks, or marketing."""
    low = (label or "").lower()
    if not PRIVACY_ACK_ALLOWED_PATTERN.search(low):
        return False
    hard_forbidden = r"\b(certif|attest|sign(ature)?|e-?sign|truthful|under penalty|arbitration|background check|marketing|promotional|newsletter)\b"
    return not bool(re.search(hard_forbidden, low, re.I))


def check_checkbox_or_button(label: str, is_interactive_control: bool = True) -> StopDecision:
    """Scan every checkbox and button label before clicking/submitting.

    Passive privacy notices and pure recruitment privacy-notice checkboxes
    (User written OK, 2026-12-16) are allowed.
    """
    if not is_interactive_control:
        return StopDecision(False, "", "OK")
    if is_allowed_privacy_checkbox(label):
        return StopDecision(False, "", "OK")
    low = (label or "").lower()
    for term in STOP_CHECKBOX_AND_BUTTON_TERMS:
        if re.search(rf"\b{re.escape(term)}\w*\b", low):
            return StopDecision(True, f"interactive control matched stop term '{term}': {label[:120]}", "STOP")
    for cat, pat in STOP_FIELD_AND_PAGE_PATTERNS.items():
        if re.search(pat, low, re.I):
            return StopDecision(True, f"interactive control matched {cat}: {label[:120]}", "STOP")
    return StopDecision(False, "", "OK")


def check_field_stop(label: str, field_type: str = "text", approved_keys: Optional[Iterable[str]] = None) -> StopDecision:
    """Check whether a form field must immediately STOP (never auto-filled)."""
    if field_type in ("checkbox", "radio") and is_allowed_privacy_checkbox(label):
        return StopDecision(False, "", "OK")
    low = (label or "").lower()
    if field_type in ("checkbox", "button", "submit"):
        res = check_checkbox_or_button(label, is_interactive_control=True)
        if res.blocked:
            return res
    for cat, pat in STOP_FIELD_AND_PAGE_PATTERNS.items():
        if cat == "marketing_box" and field_type not in ("checkbox", "radio", "checkbox_group"):
            continue
        if re.search(pat, low, re.I):
            return StopDecision(True, f"field matched stop rule '{cat}': {label[:120]}", "STOP")
    return StopDecision(False, "", "OK")


def check_employer(
    company: str,
    role: str = "",
    tracker_status: str = "",
    blocklist_path: Optional[Path] = None,
) -> StopDecision:
    """Enforce employer bans, holds, dropped status, blocklist, and MGA/IMS review."""
    co = (company or "").strip()
    co_low = co.lower()
    role_low = (role or "").lower()
    st_low = (tracker_status or "").lower()

    if "dropped" in st_low:
        return StopDecision(True, f"marked dropped in tracker: {co}", "STOP")

    for banned in NEVER_APPLY_EMPLOYERS:
        if re.search(rf"\b{re.escape(banned)}\b", co_low):
            return StopDecision(True, f"never-apply employer: {co}", "STOP")

    for held in HOLD_EMPLOYERS:
        if re.search(rf"\b{re.escape(held)}\b", co_low):
            return StopDecision(True, f"employer on hold: {co}", "HOLD")

    if blocklist_path and blocklist_path.exists():
        for raw in blocklist_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "|" not in line:
                continue
            co_pat, role_pat = line.split("|", 1)
            if re.search(co_pat, co_low, re.I) and re.search(role_pat, role_low or ".*", re.I):
                return StopDecision(True, f"blocklist match ({line}): {co}", "HOLD")

    combined = f"{co} {role}"
    for pat in MGA_IMS_PATTERNS:
        if re.search(pat, combined, re.I):
            return StopDecision(True, f"MGA/IMS insurance employer requires the user's OK first: {co}", "MGA_IMS")

    return StopDecision(False, "", "OK")


def is_nonprofit_or_regional_employer(company: str, url: str = "") -> bool:
    """Return True ONLY when the employer is clearly a Nonprofit or Regional organization."""
    haystack = f"{company or ''} {url or ''}"
    return any(re.search(p, haystack, re.I) for p in ALT_RESUME_ORG_PATTERNS)


def select_resume(company: str, url: str = "", is_side_gig: bool = False) -> str:
    """Return default standard resume for everyone (including side gigs).

    ALT resume is used ONLY for Nonprofit or Regional organizations (and never side gigs).
    """
    if is_side_gig:
        return DEFAULT_RESUME
    if is_nonprofit_or_regional_employer(company, url):
        return ALT_RESUME
    return DEFAULT_RESUME


def check_text_before_fill(text: str, use_alt_resume: bool = False, is_outreach: bool = False) -> StopDecision:
    """Final code guard on any text before filling a form or drafting outreach."""
    s = text or ""
    if INVALID_LAST_NAME in s.lower():
        return StopDecision(True, "text contains forbidden last name 'Candidate305'", "STOP")
    if re.search(r"\b3\.35\b", s):
        return StopDecision(True, "text contains outdated GPA 3.35 (correct GPA is 3.36)", "STOP")
    if not use_alt_resume and ALT_FORBIDDEN_TEXT_PATTERN.search(s):
        return StopDecision(True, "ALT mention blocked for non-Nonprofit/non-Regional employer", "STOP")
    if is_outreach and RUSSIA_OUTREACH_PATTERN.search(s):
        return StopDecision(True, "Russia-themed outreach is forbidden", "STOP")
    return StopDecision(False, "", "OK")


def three_month_cutoff(today: Optional[datetime.date] = None) -> datetime.date:
    t = today or datetime.date.today()
    m = t.month - MAX_POSTING_AGE_MONTHS
    y = t.year + (m - 1) // 12
    m = (m - 1) % 12 + 1
    days_in_m = [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return datetime.date(y, m, min(t.day, days_in_m))


def check_posting_freshness(posted_date: Optional[datetime.date], today: Optional[datetime.date] = None) -> StopDecision:
    """Rule 13: skip any job posted > 3 months ago; no date means park for user."""
    if posted_date is None:
        return StopDecision(True, "no posting date found on page (park for user)", "STALE")
    cut = three_month_cutoff(today)
    if posted_date < cut:
        return StopDecision(True, f"posting date {posted_date.isoformat()} is older than 3-month cutoff {cut.isoformat()}", "STALE")
    return StopDecision(False, "", "OK")


def detect_site_stop(page_text: str) -> StopDecision:
    """Rule 12: stop a site for the day after a CAPTCHA, block, or rate-limit message."""
    m = SITE_BLOCK_OR_RATE_LIMIT_PATTERN.search(page_text or "")
    if m:
        return StopDecision(True, f"site stop triggered by '{m.group(0)}' — stopping site for the day", "SITE_STOP")
    return StopDecision(False, "", "OK")


class DailySiteCircuitBreaker:
    """Tracks which ATS/site domains hit a CAPTCHA, block, or rate limit today."""

    def __init__(self) -> None:
        self._stopped: dict[str, tuple[datetime.date, str]] = {}

    def trip(self, site_key: str, reason: str, today: Optional[datetime.date] = None) -> None:
        self._stopped[site_key.lower()] = (today or datetime.date.today(), reason)

    def is_stopped(self, site_key: str, today: Optional[datetime.date] = None) -> tuple[bool, str]:
        entry = self._stopped.get(site_key.lower())
        if not entry:
            return False, ""
        d, reason = entry
        if d == (today or datetime.date.today()):
            return True, reason
        return False, ""
