---
id: 64
title: Dashboard: completed items show the same grey dot as planned ones, so done work is not recognisable at a glance
type: bug
version: 0.19.0
status: done
created: 2026-11-12
---

# 🐛 Plan 64: Dashboard: completed items show the same grey dot as planned ones, so done work is not recognisable at a glance
> Type: bug · Target: v0.19.0

## 🔍 Symptom & Reproduction
- **Observed:** Plan 57 turned every lane-group dot grey (.dot.lg-done uses --line); done rows in the version list and done step lists carry no green cue, only the progress bar
- **Expected:** A completed item is recognisable without reading its progress bar: its row marker is a green check (`--done`), in light and dark themes. Open, planned and in-flight items keep the neutral marker from plan 57.
- **Repro steps:** `roadmap.py serve`, open the Versions view on a version with done and planned items; both kinds of row start with the same grey dot.

## 🩺 Root Cause
- **Culprit:** `skills/roadmap/scripts/rmlib/dashboard.html`, the plan 57 rule `.dot.lg-done, .dot.lg-plan, .dot.lg-build, .dot.lg-gate, .dot.lg-review { background:var(--line); }`, applied to the `dot lg-*` span built in `itemRow`.
- **Why:** Plan 57 made the view monochrome and moved state into text cues, but a done row gets no text cue (`rowMark` returns null and the lane label shows only for in-flight items), so completion lost its only marker.

## ✅ Acceptance
- **Passes when:** a done item row (lane group `done`, which includes `landed`) renders a check mark coloured `var(--done)` in place of the grey dot, in every list that uses `itemRow`
  > accepted: 2026-11-12 verifier live render (serve + headless Playwright, 63 rows): dot lg-done shows ✓ color rgb(17,99,41) light / rgb(63,185,80) dark, bg transparent; itemRow is the only dot lg-* builder (dashboard.html:929)
- **Passes when:** the marker has a non-colour cue too (a check glyph and an accessible label or title saying done), so it does not rely on green alone
  > accepted: 2026-11-12 dashboard.html:930-933 sets textContent ✓, title done, role img, aria-label done (scout spec pass)
- **Passes when:** rows in the plan, build, gate and review lane groups keep the neutral `var(--line)` dot
  > accepted: 2026-11-12 dashboard.html:591 keeps var(--line) for plan/build/gate/review; live render: dot lg-plan 9x9 bg rgb(208,215,222)
- **Passes when:** a regression test in `tests/test_roadmap_dashboard_polish.py` fails on the old code and passes on the fix
  > accepted: 2026-11-12 executor: before fix 'AssertionError: assert None == var(--done)' 1 failed; after fix pytest tests/test_roadmap_dashboard_polish.py -q: 15 passed
- **Fails if:** any existing dashboard test breaks, or a blocked/hold row loses its current marker

## 🛠️ Checklist
- [x] Step 1: Write a reproduction test
  > evidence: executor (opus) implemented; spec pass scout (haiku): bullets 1-3 MET; quality pass verifier (sonnet): CONFIRMED, live render light+dark, title x=48 for done and plan rows; parent: /opt/homebrew/bin/pytest tests/test_roadmap_dashboard_polish.py -q -> 15 passed (2026-11-12)
- [x] Step 2: Apply the fix
  > evidence: executor (opus) implemented; spec pass scout (haiku): bullets 1-3 MET; quality pass verifier (sonnet): CONFIRMED, live render light+dark, title x=48 for done and plan rows; parent: /opt/homebrew/bin/pytest tests/test_roadmap_dashboard_polish.py -q -> 15 passed (2026-11-12)
- [x] Step 3: Verify suite is green
  > evidence: executor (opus) implemented; spec pass scout (haiku): bullets 1-3 MET; quality pass verifier (sonnet): CONFIRMED, live render light+dark, title x=48 for done and plan rows; parent: /opt/homebrew/bin/pytest tests/test_roadmap_dashboard_polish.py -q -> 15 passed (2026-11-12)
