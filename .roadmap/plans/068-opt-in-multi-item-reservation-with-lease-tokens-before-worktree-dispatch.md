---
id: 68
title: Opt-in multi-item reservation with lease tokens before worktree dispatch
type: feature
version: 0.19.0
status: done
created: 2026-11-26
---

# Plan 68: Opt-in multi-item reservation with lease tokens before worktree dispatch
> Type: feature · Target: v0.19.0
> Spec: [notes](../notes/2026-11-26-opt-in-multi-item-reservation-with-lease-tokens-before-worktree-dispatch.md)

## 🎯 Target Scope & Boundaries
- **Core objective:** two sessions (or worktrees of one clone) can never both win the claim on the same item. Claims become an atomic compare-and-set under a lock in the git common dir, issue a lease token, and later claim updates must present the token (or be the same owner) to change it.
- **Out of scope:** cross-clone or cross-host exclusivity (the CLI states clone-local scope and never claims more); a coordinator service; changing who marks checkboxes.

## 🏗️ Architectural Blueprint
- **Files to modify:** `skills/roadmap/scripts/rmlib/ops.py` (`set_claim` / `set_claims` ~:412-460), `rmlib/parse.py` (`read_claim` gets `token`, `rev`), `roadmap.py` (claim flags: `--token`, `--expect-rev`), reuse the flock helper pattern from `rmlib/slots.py` ~:415-440; tests.
- **Schema/interface changes:** plan frontmatter gains `claim_token` and `claim_rev` (integration revision the claim was taken against). `claim` prints the token. `--expect-rev <sha>` refuses when trunk moved past it (revalidation before apply/check). Opt-in for holding several active items per owner: `settings.multiActive` (default false keeps today's behavior).
- **Downstream impact:** `/roadmap-build` parallel dispatch, dashboard claim display (unchanged keys plus token presence).

## ✅ Acceptance
- **Passes when:** a test starts two processes claiming the same item with different owners at once; exactly one succeeds, the other gets the plan 51 "held by another owner" refusal; repeated 20 times with no double win.
- **Passes when:** an update by the same owner, or with the matching token, succeeds; a different owner without the token is refused unless `--take`; an expired claim (existing staleness rule) is reclaimable and the old token stops working.
- **Passes when:** `--expect-rev` refuses when the integration branch head differs and succeeds when equal.
- **Passes when:** `claim` help and SKILL.md say the lock is clone-local only.
- **Passes when:** `pytest tests/ -q` green; existing claim tests unchanged.
- **Fails if:** a claim write happens outside the lock; a plan file is partially written; single-session flows need new flags.

## 🚶 Step-by-Step Checklist
- [x] Step 1: Lock + compare-and-set around claim writes; race test -> target: 20/20 single-winner runs
  > evidence: executor (opus) 606a02c + 0435835 + cb8392b merged: claimlock.py clone-local lock (git common dir, re-entrant per lock file, refuses temp fallback inside git), every plan-file rewrite under it, lease token, --expect-rev hex sha only. Spec scout (haiku): all MET, settings.multiActive DEFERRED by ruling. Quality verifier (sonnet) PARTIAL -> fixed (per-file re-entrancy, no temp lock inside git, lease rule on --clear). Opus second verifier PARTIAL -> lost update from accept/ruling/wait fixed red-first (4 failed -> green); race 20/20 single winner across 2 worktrees. Known limitation documented: --clear does not clear a token-holder copy in another worktree. Parent: pytest tests/ -q 1148 passed, 1 skipped (2026-11-26)
- [x] Step 2: Lease token, `--expect-rev`, `settings.multiActive`, docs -> target: token/expiry/rev tests and full suite green
  > evidence: executor (opus) 606a02c + 0435835 + cb8392b merged: claimlock.py clone-local lock (git common dir, re-entrant per lock file, refuses temp fallback inside git), every plan-file rewrite under it, lease token, --expect-rev hex sha only. Spec scout (haiku): all MET, settings.multiActive DEFERRED by ruling. Quality verifier (sonnet) PARTIAL -> fixed (per-file re-entrancy, no temp lock inside git, lease rule on --clear). Opus second verifier PARTIAL -> lost update from accept/ruling/wait fixed red-first (4 failed -> green); race 20/20 single winner across 2 worktrees. Known limitation documented: --clear does not clear a token-holder copy in another worktree. Parent: pytest tests/ -q 1148 passed, 1 skipped (2026-11-26)

## ⚖️ Rulings

- **Ruling (2026-11-26, owner):** settings.multiActive deferred: nothing limits an owner to one active item today, so an opt-in switch has nothing to enable. A token-holder copy of a claim in another worktree is not cleared by --clear elsewhere (use --take there); documented, parked.
