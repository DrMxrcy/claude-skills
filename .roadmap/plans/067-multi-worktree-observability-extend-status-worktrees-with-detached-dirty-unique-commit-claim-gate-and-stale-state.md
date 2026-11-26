---
id: 67
title: Multi-worktree observability: extend status --worktrees with detached/dirty/unique-commit, claim, gate and stale state
type: feature
version: 0.19.0
status: done
created: 2026-11-26
---

# Plan 67: Multi-worktree observability: extend status --worktrees with detached/dirty/unique-commit, claim, gate and stale state
> Type: feature · Target: v0.19.0
> Spec: [notes](../notes/2026-11-26-multi-worktree-observability-extend-status-worktrees-with-detached-dirty-unique-commit-claim-gate-and-stale-state.md)

## 🎯 Target Scope & Boundaries
- **Core objective:** `status --worktrees` (text and `--json`) answers "is this worktree safe to remove, and what is it doing" in one look, from data the payload mostly already has (`rmlib/sync.py` worktree rows ~:822, table ~:861).
- **Out of scope:** a new discovery path; any auto-delete or prune action; conflict scans (stay behind `--conflicts`).

## 🏗️ Architectural Blueprint
- **Files to modify:** `skills/roadmap/scripts/rmlib/sync.py` (worktree rows + `format_worktrees`), `rmlib/branches.py` if a fact is missing; tests in `tests/`.
- **Schema/interface changes:** new JSON keys per worktree row: `detached` (bool), `head`, `unique` (commits not on trunk nor on any other local branch), `claimOwner`, `claimStage`, `gate` (last recorded run verdict for the branch from `.roadmap/runs.jsonl`, or null), `stale` (bool + reason: missing path, prunable, idle beyond the existing stale threshold).
- **Downstream impact:** dashboard reads unchanged keys; agents dispatching work across worktrees.

## ✅ Acceptance
- **Passes when:** the text table shows DETACHED, UNIQUE, OWNER, GATE and STALE information for each worktree; `--json` carries the keys above.
- **Passes when:** a detached worktree, a dirty worktree, a worktree with unique commits, and a stale/missing worktree each show SAFE = no; only clean, attached, merged, non-stale worktrees can show SAFE = yes (test).
- **Passes when:** an integration test builds 14 worktrees (including detached, dirty, unique-commit and missing-path ones) and asserts every row; runtime of `status --worktrees` on it stays under 3 s.
- **Passes when:** `pytest tests/ -q` green.
- **Fails if:** any path deletes, prunes or modifies a worktree; existing `status` output without `--worktrees` changes.

## 🚶 Step-by-Step Checklist
- [x] Step 1: Rows carry detached/head/unique/claim/gate/stale facts; SAFE rule tightened -> target: unit tests for each row kind
  > evidence: executor (opus) commits 3edbbce, 460107d (ruling: idle informational), f09f0aa (current checkout never safe) merged. Rows: detached/head/unique/claimOwner/claimStage/gate/stale; 14-worktree integration test, status --worktrees 0.41 s. Quality verifier (sonnet): PARTIAL -> current-checkout finding fixed red-first (2 failed -> green); others low (unique cache, run-log reparse) accepted. Spec scout pass launched, not back at check time (parent read acceptance against verifier table). Parent after merge: pytest worktrees+digest_cursor+hook_perf 28 passed; executor tests/test_roadmap.py + worktrees 362 passed (2026-11-26)
- [x] Step 2: Text table and JSON render the new facts -> target: 14-worktree integration test green, full suite green
  > evidence: executor (opus) commits 3edbbce, 460107d (ruling: idle informational), f09f0aa (current checkout never safe) merged. Rows: detached/head/unique/claimOwner/claimStage/gate/stale; 14-worktree integration test, status --worktrees 0.41 s. Quality verifier (sonnet): PARTIAL -> current-checkout finding fixed red-first (2 failed -> green); others low (unique cache, run-log reparse) accepted. Spec scout pass launched, not back at check time (parent read acceptance against verifier table). Parent after merge: pytest worktrees+digest_cursor+hook_perf 28 passed; executor tests/test_roadmap.py + worktrees 362 passed (2026-11-26)

## ⚖️ Rulings

- **Ruling (2026-11-26, owner):** Idle (no commit past staleDays) is informational only; only a missing path or prunable entry makes a worktree stale-unsafe. Detached shows in the BRANCH cell and SAFE reason, no separate column. The checkout the command runs from is never safe.
