# BUILDLOG — tt_um_rowles_fedmodel

## 2026-08-01 — session 1
- Second die of the pair (chip one: tt-regime-classifier, submission-ready same day).
- Rules sourced from the validated house records: F2 spec (cut events from DFEDTAR/DFEDTARU; cycle resets on hike or 12 months inaction; window = cuts 4-6; trend gate; 12-month stay-out with per-cut clock restart) + the 2006 F1 original (unconditional at 4) + optimized N=6 variant. All three generations in one FSM behind two mode pins.
- Repo created from template via API (Actions auto-enabled, Pages set to workflow via API — zero manual clicks). Metadata gate commit pushed first; full design held until the untouched-template GDS run is green (same discipline as chip one).
- Reference model self-checks: 9 scenario suites pass (F1 exit/resume, hike reset, idle-death, F2 soft-landing skip, F2 honored, clock restart, N=6, tightening, plus soak seeds).
- Carried lessons from chip one baked in from the start: same-edge decision semantics documented in both RTL and model; testbench reads settle 1 us past the edge.
- Byline: Shaun M. Rowles (profile-remediation name standard).
- Hours: ~1. Dollars: $0 (tile purchase pending, owner).

## 2026-08-01 — session 1 (cont.): ALL GREEN FIRST TRY
- Design push: test (RTL+GL) + gds + docs all green on the first run — the
  chip-one lessons (same-edge semantics, settle-past-edge reads) paid off.
- ~13% utilization: the 2006 model is a fraction of the regime classifier's
  footprint. Five registers of judgment, as promised.
- SUBMISSION-READY. Awaiting owner H1 (two tiles) + H4 (both submissions).
