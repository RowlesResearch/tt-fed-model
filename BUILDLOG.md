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

## 2026-08-05 — F1 REVISION: cast the TRUE 2006 machine
- Study P4 (prereg 0c7021e, graded 8237a40) proved the submitted F1 was the
  June cut-count approximation, mis-measuring the 2006 model by 0.7–0.85%/yr.
  Executed REVISION_F1TRUE_PLAN.md: replaced F1 (F2_MODE=0) with the
  WatchPoint production state machine — ARMED / RISKOFF / NEUTRAL, 2-bit
  state reg + 5-bit months-since-cycle-start counter (sat 31). Trigger at
  the Nth cut; HIKE exits a risk-off immediately AND re-arms (1983/1985
  fix); otherwise NEUTRAL 18 MONTH strobes after the cycle-START cut
  (2001/2020 fix); NEUTRAL ignores cuts until a hike (1991/2003/2008
  structural rule). Pin map, LOAD_N, and the F2 path untouched — F2
  bit-identity verified over a 20k-event pure-F2 stream (old ref vs new
  ref vs RTL translation).
- Calendar abstraction documented in the reference model: the workbook's
  18*(365/12)-day clock = 18 MONTH strobes from the cycle-start cut.
- Tests: 10 -> 19. Seven directed episode tests from the P4 H4 ledger
  (1983 + 1985 hike-exits at 3 months, 1989->1994 neutral span, 2001
  clock expiry Jul-02, 2008->2015 neutral, 2020 Feb-21 re-entry, 2024
  live NEUTRAL), NEUTRAL-ignores-cuts, riskoff-cuts-don't-restart-clock,
  and the 1500-event soak re-run against the new reference.
- No local simulator on this box (no WSL distro, no iverilog/make):
  validated locally by running the full cocotb suite against a
  mechanical Python translation of the RTL via a cocotb stub (19/19),
  then GitHub Actions as the RTL/GL arbiter.
- Same-edge decision semantics and 1 us settle-past-edge reads carried
  through (chip-one lessons).

## 2026-08-01 — SUBMITTED
- Shuttle TTSKY26c (SKY130). Submission created in the Tiny Tapeout app by owner; confirmation email received 18:11 ("Your project submission to Tiny Tapeout SKY 26c: The Fed Model (F1/F2)").
- Submitted repo state: commit d93b302. 494 cells, ~13% utilization.
- Purchase: 2 tiles + 2 demo boards (owner). Chips ~2027-03-27, delivery ~2027-05-12; shipping-address email watch armed (HUGINN LANE_GH).
- Two decades after the rule was written, it has a tape-out date.
