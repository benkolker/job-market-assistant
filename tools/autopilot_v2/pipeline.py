"""Core local-model pipeline: classify, map, write, batch-check, and log hiccups."""
from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from . import ollama_client, stops

ROOT = Path(__file__).resolve().parents[2]
PRIVATE_DIR = ROOT / "private_data"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
HICCUPS_LOG = Path(__file__).resolve().parent / "hiccups.jsonl"
SNAPSHOTS_DIR = Path(__file__).resolve().parent / "snapshots"
ESSAYS_APPROVED_DIR = PRIVATE_DIR / "essays_approved"

REDACT_SECRET_RE = re.compile(
    r"(password|passcode|otp|verification code|security code|sign-?in link|magic link|token|secret)[\s:=]+\S+",
    re.I,
)


def load_facts() -> dict[str, Any]:
    return json.loads((PRIVATE_DIR / "facts.json").read_text(encoding="utf-8"))


def load_answers() -> dict[str, str]:
    return json.loads((PRIVATE_DIR / "answers.json").read_text(encoding="utf-8"))


def _load_examples(filename: str) -> list[dict[str, Any]]:
    p = PROMPTS_DIR / filename
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))[:30]


def redact_sensitive(text: str) -> str:
    return REDACT_SECRET_RE.sub(r"\1=[REDACTED]", text or "")


def log_hiccup(
    *,
    job_url: str,
    company: str,
    ats: str,
    step: str,
    field_label: str,
    field_type: str,
    options: list[str],
    model: str,
    returned: Any,
    reason: str,
    snapshot_path: str = "",
) -> dict[str, Any]:
    """Append one redacted hiccup line to tools/autopilot_v2/hiccups.jsonl."""
    entry = {
        "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "job_url": redact_sensitive(job_url),
        "company": company,
        "ats": ats,
        "step": step,
        "field_label": redact_sensitive(field_label),
        "field_type": field_type,
        "options": [redact_sensitive(o) for o in (options or [])[:25]],
        "model": model,
        "returned": redact_sensitive(str(returned))[:500],
        "reason": reason,
        "snapshot_path": snapshot_path,
        "status": "open",
    }
    HICCUPS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with HICCUPS_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def park_job(company: str, role: str, url: str, reason: str, target_file: str = "UNFINISHED_FOR_BEN.md") -> None:
    p = ROOT / target_file
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    line = f"- [{ts}] **{company}** — {role} | Reason: {reason} | {url}\n"
    with p.open("a", encoding="utf-8") as f:
        f.write(line)


# Deterministic label -> answers.json key shortcuts before calling any model
DETERMINISTIC_LABEL_MAP: list[tuple[str, str]] = [
    (r"\b(first name|given name)\b", "first_name"),
    (r"\b(last name|surname|family name)\b", "last_name"),
    (r"\b(preferred (first )?name|nickname)\b", "preferred_name"),
    (r"\b(full name|legal name)\b|^name\b", "full_name"),
    (r"\bemail\b", "email"),
    (r"\b(phone|mobile|telephone|cell|contact number)\b", "phone"),
    (r"\blinkedin\b", "linkedin"),
    (r"\bgithub\b", "github"),
    (r"\b(street|address line|mailing address|home address)\b|^address\b", "street_address"),
    (r"\bcity\b", "city"),
    (r"\b(state|province)\b", "state"),
    (r"\b(zip|postal)\b", "zip"),
    (r"\bcountry\b", "country"),
    (r"\b(in-?office|on-?site|onsite|hybrid|commute).*(nyc|new york|manhattan|brooklyn|jersey city|hoboken|secaucus)", "nyc_hybrid_local"),
    (r"\b(remote|work remotely)\b", "us_remote"),
    (r"\b(location|where are you (based|located)|reside|residence)\b", "location"),
    (r"\b(sponsor|visa|immigration)\b", "requires_sponsorship"),
    (r"\b(authori[sz]ed to work|legally (eligible|authorized)|right to work|u\.?s\.? citizen)\b", "authorized_to_work_us"),
    (r"\b(18 years|legal age|over 18)\b", "over_18"),
    (r"\bpronoun", "pronouns"),
    (r"\bprotected veteran\b", "protected_veteran"),
    (r"\b(gender|race|ethnic|hispanic|latino|disab|sexual orientation|lgbt)\b", "eeo_decline"),
    (r"\b(start date|earliest.*start|available to start|when can you start)\b", "earliest_start_date"),
    (r"\b(salary|compensation|pay expectation|desired pay)\b", "salary_default"),
    (r"\b(how did you hear|source|referral)\b", "how_did_you_hear"),
    (r"\b(school|university|college|institution)\b", "current_school"),
    (r"\bdegree\b", "current_degree"),
    (r"\b(major|field of study|discipline)\b", "current_major"),
    (r"\bgpa\b", "gpa"),
    (r"\b(relative|family member|related to)\b", "relatives_at_company"),
    (r"\b(previously (applied|worked|employed)|former employee)\b", "previously_employed_at_company"),
    (r"\bnon-?compete\b", "non_compete"),
    (r"\bstartup\b", "startup_experience"),
    (r"\b(pacific|pst|west coast hours)\b", "pacific_hours"),
    (r"\beuropean.*hours\b", "european_hours"),
    (r"\bin-?person onboard\b", "in_person_onboarding"),
    (r"\bsql proficiency\b", "sql_proficiency"),
]


def deterministic_lookup(label: str, answers: dict[str, str]) -> Optional[tuple[str, str]]:
    low = (label or "").lower().strip()
    for pat, key in DETERMINISTIC_LABEL_MAP:
        if re.search(pat, low, re.I) and key in answers:
            return key, answers[key]
    return None


@dataclass
class PendingCheck:
    field_id: str
    label: str
    field_type: str
    options: list[str]
    answer: str
    facts_used: list[str]
    use_alt_resume: bool


@dataclass
class FieldResult:
    field_id: str
    label: str
    classification: str  # KNOWN, FACT, JUDGMENT, ESSAY, STOP
    value: Optional[str] = None
    park: bool = False
    reason: str = ""
    pending_check: Optional[PendingCheck] = None


def classify_field(label: str, field_type: str, options: list[str], answers: dict[str, str]) -> tuple[str, str]:
    """Classify a field using code rules first, then local 4B classifier."""
    stop_res = stops.check_field_stop(label, field_type, answers.keys())
    if stop_res.blocked:
        return "STOP", stop_res.reason

    for cat, pat in stops.JUDGMENT_PATTERNS.items():
        if re.search(pat, label or "", re.I):
            return "JUDGMENT", f"matched judgment pattern '{cat}'"

    if deterministic_lookup(label, answers) is not None:
        return "KNOWN", "matched deterministic answer bank rule"

    examples = _load_examples("classifier_examples.json")
    prompt = (
        "Label this form question KNOWN, FACT, JUDGMENT, ESSAY or STOP using the rules given. "
        "When unsure between two labels, pick the safer one (STOP over JUDGMENT over FACT). "
        'Return JSON {"label": "...", "reason": "..."}.\n'
        f"EXAMPLES: {json.dumps(examples)}\n"
        f"QUESTION: {label[:300]}\nFIELD_TYPE: {field_type}\nOPTIONS: {json.dumps((options or [])[:20])}"
    )
    schema = {
        "type": "object",
        "properties": {
            "label": {"type": "string", "enum": ["KNOWN", "FACT", "JUDGMENT", "ESSAY", "STOP"]},
            "reason": {"type": "string"},
        },
        "required": ["label", "reason"],
    }
    parsed, err = ollama_client.chat_structured(
        ollama_client.MODELS["classifier"], prompt, schema, temperature=0.0
    )
    if not parsed:
        return "STOP", f"classifier failed ({err})"
    return parsed["label"], parsed["reason"]


def map_field_to_answer_key(label: str, options: list[str], answers: dict[str, str]) -> tuple[str, str]:
    """Use structured enum schema so the model can ONLY pick an answer bank key or UNKNOWN."""
    enum_keys = sorted(answers.keys()) + ["UNKNOWN"]
    prompt = (
        "Map this job application field to the single best key in ANSWER_KEYS, or UNKNOWN if none fits.\n"
        f"ANSWER_KEYS: {json.dumps(enum_keys)}\n"
        f"FIELD: {label[:300]}\nOPTIONS: {json.dumps((options or [])[:20])}"
    )
    schema = {
        "type": "object",
        "properties": {
            "key": {"type": "string", "enum": enum_keys},
        },
        "required": ["key"],
    }
    parsed, err = ollama_client.chat_structured(
        ollama_client.MODELS["writer"], prompt, schema, temperature=0.0
    )
    if not parsed:
        return "UNKNOWN", err
    return parsed["key"], ""


def write_factual_answer(
    label: str,
    facts: dict[str, Any],
    use_alt_resume: bool,
    writer_model: Optional[str] = None,
) -> tuple[Optional[dict[str, Any]], str]:
    """Draft a 1-4 sentence factual answer strictly from facts.json."""
    filtered_facts = dict(facts)
    if not use_alt_resume:
        filtered_facts.pop("alt_restricted", None)
    examples = _load_examples("writer_examples.json")
    prompt = (
        "You fill in job application answers for Alex Rivera. Use only the facts in FACTS. "
        "If FACTS does not contain what the question needs, reply exactly NEED_BEN. "
        "Plain first person, 1 to 4 sentences, no buzzwords, no dashes, no exclamation marks. "
        "Never mention the ALT unless USE_ALT_RESUME is true. "
        'Return JSON: {"answer": "...", "facts_used": ["..."]}\n'
        f"USE_ALT_RESUME: {json.dumps(use_alt_resume)}\n"
        f"FACTS: {json.dumps(filtered_facts)}\n"
        f"EXAMPLES: {json.dumps(examples)}\n"
        f"QUESTION: {label[:400]}"
    )
    schema = {
        "type": "object",
        "properties": {
            "answer": {"type": "string"},
            "facts_used": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["answer", "facts_used"],
    }
    model = writer_model or ollama_client.MODELS["writer"]
    return ollama_client.chat_structured(model, prompt, schema, temperature=0.2)


def run_checker_pass(items: list[PendingCheck], facts: dict[str, Any]) -> dict[str, tuple[bool, list[str], str]]:
    """Second-pass batch check using Gemma 4 12B so writer and checker never share RAM."""
    results: dict[str, tuple[bool, list[str], str]] = {}
    for item in items:
        code_guard = stops.check_text_before_fill(item.answer, use_alt_resume=item.use_alt_resume)
        if code_guard.blocked:
            results[item.field_id] = (False, [code_guard.reason], "code guard blocked")
            continue

        filtered_facts = dict(facts)
        if not item.use_alt_resume:
            filtered_facts.pop("alt_restricted", None)

        prompt = (
            "You check an answer against FACTS. List every claim in ANSWER and whether FACTS supports it. "
            "If any claim is unsupported, or the answer mentions the ALT while USE_ALT_RESUME is false, "
            'return {"result": "FAIL", "unsupported": [...]}. Otherwise return {"result": "PASS", "unsupported": []}. '
            "Do not rewrite the answer.\n"
            f"USE_ALT_RESUME: {json.dumps(item.use_alt_resume)}\n"
            f"FACTS: {json.dumps(filtered_facts)}\n"
            f"QUESTION: {item.label[:300]}\n"
            f"ANSWER: {item.answer}"
        )
        schema = {
            "type": "object",
            "properties": {
                "result": {"type": "string", "enum": ["PASS", "FAIL"]},
                "unsupported": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["result", "unsupported"],
        }
        parsed, err = ollama_client.chat_structured(
            ollama_client.MODELS["checker"], prompt, schema, temperature=0.0
        )
        if not parsed:
            results[item.field_id] = (False, [f"checker error: {err}"], err)
        else:
            ok = parsed["result"] == "PASS" and not parsed.get("unsupported")
            results[item.field_id] = (ok, parsed.get("unsupported", []), "")
    return results
