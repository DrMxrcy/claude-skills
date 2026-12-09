---
id: 71
title: Harness-audit fixes: caveman hook injects only on a fresh session, reviewer prompt drops grader wording, refreshed review-panel probe, cost line in the build ledger
type: chore
version: 0.20.0
status: done
created: 2026-12-09
---

# Plan 71: Harness-audit fixes
> Type: chore · Target: v0.20.0

## 🎯 Target Scope & Boundaries
- **Core objective:** apply the /claude-api harness-audit findings that need no measurement first. The caveman SessionStart hook re-injected its decision prompt on every resume and compaction, with pressure wording; the adversarial reviewer prompt described a scoring apparatus instead of the requirement; model.md was probed against CLI versions from October; the build ledger records review findings but no cost, so nothing can be judged by cost per completed item.
- **Out of scope:** any effort, timeout or chunk-budget value (those need a measured sweep), the refute quorum, the per-step quality pass.

## ✅ Acceptance
- **Passes when:** the hook prints context only for `source: startup` (or no input) and still applies a project preference on resume and compact.
- **Passes when:** `python3.11 -m pytest -q tests/test_install_agent.py tests/test_adversarial_review.py` is green.
- **Fails if:** the project-preference path stops setting the flag, or the runner refuses model.md.

## 🚶 Step-by-Step Checklist
- [x] Step 1: Hook, reviewer prompt, model.md re-probe, ledger cost line, test for startup-only injection -> target: skills/agent/hooks/caveman-level.sh, skills/adversarial-review/{prompts/adversarial.md,model.md}, skills/roadmap/references/quality-build.md, tests/test_install_agent.py
  > evidence: pytest -q test_install_agent+test_adversarial_review+chunks: 155 passed; validate_skills: skills/ ok; probe_models re-run (no model calls) (2026-12-09)
