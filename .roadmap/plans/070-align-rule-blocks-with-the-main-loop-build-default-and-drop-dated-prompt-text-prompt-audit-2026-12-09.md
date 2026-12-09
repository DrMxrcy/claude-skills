---
id: 70
title: Align rule blocks with the main-loop build default and drop dated prompt text (prompt-audit 2026-12-09)
type: chore
version: 0.20.0
status: done
created: 2026-12-09
---

# Plan 70: Align rule blocks with the main-loop build default and drop dated prompt text (prompt-audit 2026-12-09)
> Type: chore · Target: v0.20.0

## 🎯 Target Scope & Boundaries
- **Core objective:** quality-build.md and the orchestration policy already make the main loop the default and add a verifier only on high-risk steps, but the rendered rule blocks and the build/next commands still told agents to run executor → scout → verifier on every step. Bring them in line, and remove dated text a /claude-api prompt-audit found: a wrong claim that the Agent tool has no effort parameter, prose asking the session to change its own effort, a long caveman orientation procedure the hook already drives, and an Expo-only "OTA-safety" line in the generic executor.
- **Out of scope:** fleet changes (agents added, removed or re-tiered), the keep-or-fold and eval-gate rules, the T3/orchestrator routing.

## 🏗️ Architectural Blueprint
- **Files to modify:** skills/agent/references/orchestration-policy.md, skills/agent/.claude/agents/executor.md, skills/roadmap/scripts/rmlib/core.py (rules block), commands/roadmap-build.md, commands/roadmap-next.md, rendered CLAUDE.md / AGENTS.md / example / .agents copies, rebuilt agy and codex plugins.
- **Downstream impact:** projects pick the new text up on their next install or `roadmap.py upgrade`.

## ✅ Acceptance
- **Passes when:** no rendered rule block or build/next command assigns a subagent to every step; each says main loop + self spec/quality passes + verifier on high-risk steps.
- **Passes when:** `python3.11 -m pytest -q tests/test_install.py tests/test_install_agent.py` and `scripts/validate_skills.py` are green.
- **Fails if:** the keep-or-fold test, eval gate, safety routing (security-executor) or the never-claim-a-review rule is weakened.

## 🚶 Step-by-Step Checklist
- [x] Step 1: Rewrite the policy, rules block, commands and executor text; re-render copies and plugins -> target: files above
  > evidence: pytest -q tests/test_install.py tests/test_install_agent.py: 52 passed; test_roadmap -k rule/claude/quality/install/render: 14 passed; validate_skills: skills/ ok (2026-12-09)
