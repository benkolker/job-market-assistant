# Job Market Research Assistant

A modular Python and JavaScript automation framework for researching open roles, verifying posting freshness across ATS APIs, scoring job fit, planning form fills, and enforcing deterministic human-in-the-loop safety guardrails.

## Architecture

```
tools/
  posted.py               # ATS freshness checker (Greenhouse, Lever, Ashby public APIs)
  bot/
    core.py               # Job screening, risk scoring, knockout detection, answer planning
    bot.py                # CLI for screening, queueing, form planning, and confirmation logging
    pace.py               # Multi-worker claim locking, pacing, and upload SHA-256 verification
    nosubmit_hook.py      # Safety guard preventing unauthorized submission or consent ticking
    form.js / safe_fill.js / uploadhash.js  # Browser DOM inspection & hash verification helpers
    livefilter.py         # Live posting verification filter
  autopilot_v2/
    adapters.py           # ATS form adapters (Greenhouse, Lever, Ashby, Rippling, Workable)
    pipeline.py           # Grounded answer generation & hallucination verification pipeline
    stops.py              # Deterministic stop-rules (CAPTCHAs, attestations, login walls, blocklists)
    clean_queues.py       # Queue deduplication and hygiene
    rank_queue.py         # Priority scoring and tagging
    ollama_client.py      # Local LLM client interface
  outreach/
    outreach.py           # Company research notes & follow-up draft scheduler (drafts only)
tests/
  test_bot.py             # 123 unit tests for screening, scoring, planning, and guardrails
  test_stops.py           # Deterministic stop-rule verification
  test_pace.py            # Pacing, manifest hashing, and worker state tests
  test_concurrency.py     # Multi-worker claim locking tests
  test_guard.py           # Safety guard tests
  test_nosubmit.py        # Submit-prevention hook tests
```

## Key Engineering Highlights

* **Deterministic Safety Guardrails (`stops.py`, `nosubmit_hook.py`):** Hard-stops and hands control back to the user on CAPTCHAs, MFA/login walls, legal attestations, e-signatures, criminal-history questions, or "no AI" essay prompts. Never invents facts or overrides required fields.
* **ATS Freshness Verification (`posted.py`):** Queries Greenhouse, Lever, and Ashby public feeds to reject stale postings outside a configurable recency window.
* **Upload Integrity (`uploadhash.js`, `pace.py`):** Verifies uploaded resume files against a SHA-256 manifest so outdated resume versions can never be uploaded by mistake.
* **Multi-Worker Claim Locking (`pace.py`):** Coordinates parallel workers with atomic claim tracking to prevent duplicate applications across concurrent runs.
* **Grounded Answer Pipeline (`pipeline.py`):** Separates fact lookup, LLM drafting, and post-generation verification against the candidate's verified profile.

## Quickstart

1. Copy the example config templates and fill in your own details (all personal files are gitignored):
   ```bash
   cp candidate_profile.example.json candidate_profile.json
   cp answer_library.example.json answer_library.json
   cp pace.example.json pace.json
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Check posting freshness for a Greenhouse, Lever, or Ashby URL:
   ```bash
   python tools/posted.py https://boards.greenhouse.io/<company>/jobs/<id>
   ```
4. Run the test suite:
   ```bash
   python tests/test_bot.py
   pytest tests/test_stops.py tests/test_pace.py tests/test_concurrency.py tests/test_guard.py tests/test_nosubmit.py
   ```

## Privacy & Security

This public repository contains only the software framework, example templates, and synthetic test fixtures. No personal resumes, contact details, credentials, or application logs are included.
