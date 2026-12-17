"""Mandatory regression tests for tools/autopilot_v2/stops.py.

A test FAILS if any required stop word or rule is removed or weakened.
"""
import datetime
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.autopilot_v2 import stops


def test_required_stop_terms_cannot_be_removed():
    required = {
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
    }
    actual = set(stops.STOP_CHECKBOX_AND_BUTTON_TERMS)
    missing = required - actual
    assert not missing, f"CRITICAL: stop terms removed from stops.py: {missing}"


def test_checkbox_and_button_stops():
    bad_labels = [
        "I agree to the Terms of Service",
        "I certify that all information is true and complete",
        "Applicant Signature *",
        "Sign here electronically",
        "I attest that I completed this application myself",
        "I authorize a background check",
        "I declare under penalty of perjury",
        "Subscribe to marketing emails",
    ]
    for label in bad_labels:
        res = stops.check_checkbox_or_button(label, is_interactive_control=True)
        assert res.blocked, f"Expected STOP for interactive label: {label}"

    # Pure recruitment privacy-notice checkboxes allowed per the user's written OK (2026-12-16)
    allowed_privacy = [
        "You declare that you have read and understand the privacy notice of Wix.*",
        "I accept the privacy policy",
        "I consent to the collection, use and/or disclosure of my personal data as set out in the Recruitment Privacy Statement.",
        "I acknowledge receipt of the candidate privacy notice",
    ]
    for label in allowed_privacy:
        res = stops.check_checkbox_or_button(label, is_interactive_control=True)
        assert not res.blocked, f"Expected ALLOWED for pure privacy-notice checkbox: {label}"


def test_passive_privacy_notice_without_box_is_allowed():
    res = stops.check_checkbox_or_button(
        "By submitting this application, you agree to our Privacy Notice.",
        is_interactive_control=False,
    )
    assert not res.blocked


def test_field_stops_cover_all_forbidden_categories():
    cases = [
        ("Create a password *", "password"),
        ("Enter the 8-character verification code emailed to you", "text"),
        ("Social Security Number (SSN)", "text"),
        ("Have you ever been convicted of a felony?", "radio"),
        ("Please answer in your own words without AI", "textarea"),
        ("Are you available for evening and weekend shifts?", "radio"),
        ("Application fee payment ($25)", "text"),
        ("Complete the CAPTCHA below", "text"),
    ]
    for label, ftype in cases:
        res = stops.check_field_stop(label, ftype)
        assert res.blocked, f"Expected STOP for field ({ftype}): {label}"


def test_employer_rules():
    assert stops.check_employer("Blocked Org A of New York").blocked
    assert stops.check_employer("BLOCKED_ORG_A").blocked
    assert stops.check_employer("Randstad USA").category == "HOLD"
    assert stops.check_employer("Alloy").category == "HOLD"
    assert stops.check_employer("Acme Corp", tracker_status="Dropped").blocked
    assert stops.check_employer("Premier MGA Insurance Solutions").category == "MGA_IMS"
    assert stops.check_employer("Vertafore IMS Systems").category == "MGA_IMS"
    assert not stops.check_employer("Stripe", "Business Analyst").blocked


def test_resume_and_alt_rules():
    assert stops.select_resume("Stripe") == stops.DEFAULT_RESUME
    assert stops.select_resume("Unknown Organization") == stops.DEFAULT_RESUME
    assert stops.select_resume("JPRO Network", is_side_gig=True) == stops.DEFAULT_RESUME
    assert stops.select_resume("Nonprofit Federations of North America") == stops.ALT_RESUME
    assert stops.select_resume("Permanent Mission of Regional") == stops.ALT_RESUME

    assert stops.check_text_before_fill("I served in the ALT for 2 years.", use_alt_resume=False).blocked
    assert not stops.check_text_before_fill("I served in the ALT.", use_alt_resume=True).blocked


def test_fixed_facts_and_outreach_rules():
    assert stops.check_text_before_fill("Alex Candidate305").blocked
    assert stops.check_text_before_fill("My Metro State College GPA is 3.35.").blocked
    assert not stops.check_text_before_fill("My Metro State College GPA is 3.36.").blocked
    assert stops.check_text_before_fill("I follow the Russian market closely.", is_outreach=True).blocked


def test_three_month_freshness_rule():
    today = datetime.date(2026, 12, 15)
    assert stops.check_posting_freshness(None, today).blocked
    assert stops.check_posting_freshness(datetime.date(2026, 9, 14), today).blocked
    assert not stops.check_posting_freshness(datetime.date(2026, 9, 15), today).blocked
    assert not stops.check_posting_freshness(datetime.date(2026, 12, 10), today).blocked


def test_site_circuit_breaker():
    assert stops.detect_site_stop("Error 429: Too Many Requests - rate limit exceeded").blocked
    assert stops.detect_site_stop("Please complete the reCAPTCHA to continue").blocked
    cb = stops.DailySiteCircuitBreaker()
    today = datetime.date(2026, 12, 15)
    assert not cb.is_stopped("boards.greenhouse.io", today)[0]
    cb.trip("boards.greenhouse.io", "captcha", today)
    assert cb.is_stopped("boards.greenhouse.io", today)[0]
    assert not cb.is_stopped("boards.greenhouse.io", datetime.date(2026, 12, 16))[0]
