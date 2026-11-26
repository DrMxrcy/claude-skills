---
id: 66
title: Per-session digest cursor: one session must not consume another session's unread digest events
type: bug
version: 0.19.0
status: done
created: 2026-11-26
---

# 🐛 Plan 66: Per-session digest cursor: one session must not consume another session's unread digest events
> Type: bug · Target: v0.19.0
> Spec: [notes](../notes/2026-11-26-per-session-digest-cursor-one-session-must-not-consume-another-session-s-unread-digest-events.md)

## 🔍 Symptom & Reproduction
- **Observed:** two linked worktrees of one clone (e.g. `roadmap/54` and `roadmap/56`) share one digest/orient cursor per owner. `orient` in worktree A advances "since last orient", so worktree B's next orient reports nothing new for changes it never showed. Two processes writing the stamp file at once can also drop one entry (read-modify-write without a lock).
- **Expected:** each worktree has its own cursor per owner; concurrent writers never lose another worktree's entry. An optional `ROADMAP_DIGEST_SESSION` environment value namespaces the cursor further for callers that run parallel sessions in one worktree.
- **Repro steps:** `git worktree add ../wt-b`; run `roadmap.py orient` in the main tree, then make a checkbox commit visible to both, run `orient` in the main tree again, then `orient` in `wt-b` — wt-b's "Since last session" is keyed to the main tree's stamp.

## 🩺 Root Cause
- **Culprit:** `skills/roadmap/scripts/rmlib/digest.py` `_stamp_key` = `f"{git rev-parse --show-prefix}::{owner}"`; the stamp file lives in `git rev-parse --git-common-dir`, shared by every linked worktree, and `--show-prefix` is relative to each worktree so it is equal across them. `write_stamp` reads, mutates and replaces the whole file with no lock.
- **Why:** plan 45 meant per-checkout cursors but keyed on the in-repo prefix only.

## 🎯 Scope
- **Ruling (2026-11-26):** cursor identity = worktree (absolute `--show-toplevel`) + prefix + owner, plus `ROADMAP_DIGEST_SESSION` when set. A per-Claude-session default is rejected: a new session id every session would make "since last session" always empty.
- **Out of scope:** cross-clone or cross-host cursors.

## ✅ Acceptance
- **Passes when:** a test with two linked worktrees shows `orient`/`digest --since last` in one does not move the other's stamp; the first run after upgrade in the main worktree still reads its pre-upgrade (legacy-keyed) stamp instead of reporting "no previous run".
- **Passes when:** with `ROADMAP_DIGEST_SESSION=a` and `=b` in one worktree, each keeps its own cursor; unset keeps the per-worktree cursor.
- **Passes when:** concurrent `write_stamp` calls from two processes keep both entries (lock in the git common dir, same flock pattern as `slots.py`).
- **Passes when:** the regression test fails on the old code and passes on the fix; `pytest tests/ -q` green.
- **Fails if:** a stamp is ever written inside the working tree, or `tests/test_roadmap_digest.py` breaks.

## 🛠️ Checklist
- [x] Step 1: Write a reproduction test
  > evidence: executor (opus) commit af36332 merged: digest cursor keyed toplevel::prefix::owner (+ ROADMAP_DIGEST_SESSION), legacy read fallback, write under rmslots._locked(roadmap-digest) in git common dir. Red-first 4 failed (80 entries lost, cross-worktree stamp). Spec pass scout (haiku): all MET. Quality verifier (sonnet): CONFIRMED (caveats: stamp growth unbounded, +2 git calls per read). Parent after merge: pytest digest+cursor+hook_perf 35 passed; full suite in worktree 1063 passed, 1 failed = pre-existing agy test_agy_cli_plugin_validate (plan 61) (2026-11-26)
- [x] Step 2: Apply the fix
  > evidence: executor (opus) commit af36332 merged: digest cursor keyed toplevel::prefix::owner (+ ROADMAP_DIGEST_SESSION), legacy read fallback, write under rmslots._locked(roadmap-digest) in git common dir. Red-first 4 failed (80 entries lost, cross-worktree stamp). Spec pass scout (haiku): all MET. Quality verifier (sonnet): CONFIRMED (caveats: stamp growth unbounded, +2 git calls per read). Parent after merge: pytest digest+cursor+hook_perf 35 passed; full suite in worktree 1063 passed, 1 failed = pre-existing agy test_agy_cli_plugin_validate (plan 61) (2026-11-26)
- [x] Step 3: Verify suite is green
  > evidence: executor (opus) commit af36332 merged: digest cursor keyed toplevel::prefix::owner (+ ROADMAP_DIGEST_SESSION), legacy read fallback, write under rmslots._locked(roadmap-digest) in git common dir. Red-first 4 failed (80 entries lost, cross-worktree stamp). Spec pass scout (haiku): all MET. Quality verifier (sonnet): CONFIRMED (caveats: stamp growth unbounded, +2 git calls per read). Parent after merge: pytest digest+cursor+hook_perf 35 passed; full suite in worktree 1063 passed, 1 failed = pre-existing agy test_agy_cli_plugin_validate (plan 61) (2026-11-26)
