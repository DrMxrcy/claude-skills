---
id: 69
title: Plan slugs are uncapped, so stacked follow-up titles can exceed the 255-byte filename limit
type: bug
version: 0.19.0
status: planned
created: 2026-11-26
---

# 🐛 Plan 69: Plan slugs are uncapped, so stacked follow-up titles can exceed the 255-byte filename limit
> Type: bug · Target: v0.19.0

## 🔍 Symptom & Reproduction
- **Observed:** `core.slugify` returns the full title slug. Follow-up items (`release --with-waiting`, `bug`) embed a parent title in their own, so `NNN-<slug>.md` can pass the 255-byte filesystem name limit and `new` fails with `OSError: [Errno 63] File name too long`.
- **Expected:** slugs are capped at 120 characters, cut at a word (hyphen) boundary, never ending in a hyphen; existing plan files keep their names.
- **Repro steps:** `roadmap.py new --type feature --title "<300-character title>"`.

## 🩺 Root Cause
- **Culprit:** `skills/roadmap/scripts/rmlib/core.py` `slugify` has no length cap.
- **Why:** consumer statewide-app hit this and patched its installed copy on 2026-11-02 (commit 1cc76a8798, `SLUG_MAX = 120`); the fix was never upstreamed, so the next install would revert it.

## ✅ Acceptance
- **Passes when:** `slugify` of a 300-character title returns at most 120 characters, cut at the last hyphen inside the cap, with no trailing hyphen; a single 200-character word is hard-cut at 120 (test).
- **Passes when:** titles under 120 characters slugify exactly as before (test); existing plan filenames are never renamed.
- **Passes when:** the regression test fails on the old code and passes on the fix; `pytest tests/ -q` green.
- **Fails if:** any existing plan lookup by file name breaks.

## 🛠️ Checklist
- [ ] Step 1: Write a reproduction test
- [ ] Step 2: Apply the fix
- [ ] Step 3: Verify suite is green
