---
id: 65
title: Faster orient and sync hooks: skip byte-identical writes, one status per orient
type: chore
version: 0.19.0
status: done
created: 2026-11-26
---

# Plan 65: Faster orient and sync hooks: skip byte-identical writes, one status per orient
> Type: chore · Target: v0.19.0

## 🎯 Target Scope & Boundaries
- **Core objective:** cut the wall time of `orient` (SessionStart hook) and `sync` (Stop hook and every write command) on large projects, with byte-identical output. Profiled on a disposable 1,020-plan consumer snapshot (cProfile, 2026-11-26):
  - `sync` rewrites every plan file's `status:` frontmatter via `core._set_frontmatter` even when the value is unchanged (1,020 `atomic_write` calls, ~0.5 s). Each rewrite changes the file's mtime, which invalidates `parse._CACHE`, so `render_public_changelog` re-parses all 1,020 plans (`parse_plan` 4,080 calls, `declared_paths` 2,040 = two full parses per plan). The three generated files are also rewritten when identical.
  - `orient` calls `sync.status()` three times: `report.orient`, then `sync.next_item`, then `digest.collect` via `orient_digest` (`_progress_map` 3x, ~33 git subprocesses, `forecast` 3x).
- **Out of scope:** any cross-process or on-disk cache; skipping sync based on HEAD or index state (unstaged plan edits must always count); changing selection semantics of `next` (dependencies, waits, claims, ordering); multi-worktree reservation, per-session digest cursors and runner capability preflight (parked as separate ideas).

## 🏗️ Architectural Blueprint
- **Files to create:** `skills/roadmap/scripts/bench_hooks.py` (synthetic N-plan fixture generator + timing harness: cold-process samples, median and p90) or the equivalent under `tests/`; `tests/test_roadmap_hook_perf.py`.
- **Files to modify:** `skills/roadmap/scripts/rmlib/core.py` (`atomic_write` / `_set_frontmatter` skip byte-identical content), `rmlib/sync.py` (`sync` generated-file writes; `next_item` accepts an already-computed status snapshot), `rmlib/report.py` (`orient` passes its snapshot down), `rmlib/digest.py` (`orient_digest` / `_run` accept the snapshot; `collect` already takes `st`).
- **Schema/interface changes:** none on disk. New optional keyword parameters only; standalone `next` and `digest` still load fresh state.
- **Downstream impact:** every consumer project's SessionStart and Stop hooks; fewer mtime changes on plan files (editors and file watchers see less churn). `serve` benefits because its parse cache stops being invalidated by sync.

## ✅ Acceptance
- **Passes when:** running `sync` twice on an unchanged project leaves every plan file, `ROADMAP.md`, `CHANGELOG.md` and `CHANGELOG.internal.md` with the same bytes and the same mtime after the second run (test).
- **Passes when:** an unstaged checkbox tick in a plan file (no commit, no `git add`) is reflected in `status:` frontmatter, `ROADMAP.md` and `status --json` after the next `sync` (test); a frontmatter `status:` that really changes is still written.
- **Passes when:** `orient --json` and standalone `next --json` pick the same item on fixtures with a dependency block, a waiting step and a claimed item (test); `orient` text output is byte-identical to the pre-change output on the synthetic fixture.
- **Passes when:** generated `ROADMAP.md` and both changelogs are byte-identical before and after the change on the 1,020-plan snapshot and the synthetic fixture.
- **Passes when:** the benchmark harness reports, for `orient` and `sync` on a synthetic 1,000-plan fixture, ten cold-process samples each, median and p90 before and after; median improves by at least 15 % for both. Numbers are recorded in this plan's evidence; no claim of faster full sessions from hook timings alone.
- **Passes when:** `pytest tests/ -q` is green.
- **Fails if:** a sync is skipped or short-circuited on git state; digest stamps, drift notices, version-date reconciliation or auto-advance of `currentVersion` change behavior; any new persistent cache file appears.

## 🚶 Step-by-Step Checklist
- [x] Step 1: Benchmark harness on a synthetic 1,000-plan fixture; record baseline median/p90 for `orient` and `sync` -> target: harness runs, baseline numbers in evidence
  > evidence: executor (opus): bench_hooks.py (make/run, 10 cold samples, median+p90, temp HOME). Baseline git-archive HEAD: synthetic 1,000 orient 0.948/1.124 s, sync 1.033/1.462 s; statewide snapshot 1,020 orient 1.326/1.669, sync 1.994/2.885 (median/p90) (2026-11-26)
- [x] Step 2: Skip byte-identical writes in `_set_frontmatter` and the three generated files so the parse cache stays valid within one sync -> target: mtime-preservation and unstaged-edit tests pass; outputs byte-identical
  > evidence: executor (opus): core.write_if_changed + _set_frontmatter byte compare; sync generated files via write_if_changed. Red-first 6 failed on HEAD. Spec pass scout (haiku) MET; verifier (sonnet) CONFIRMED: 16 LF/CRLF/CR/BOM/no-EOL/invalid-UTF8 cases byte-identical old vs new. 11 outputs byte-identical base vs after on synthetic + snapshot (2026-11-26)
- [x] Step 3: `orient` computes `status()` once and passes it to `next_item` and `orient_digest`; standalone commands unchanged -> target: same-item tests pass; orient output byte-identical
  > evidence: executor (opus): orient builds one status() and passes st to next_item, drift_check, orient_digest; standalone next/digest load fresh. test_orient_builds_one_status_snapshot (3 -> 1), same-item tests with dependency/wait/claim. verifier CONFIRMED no shared-payload mutation, digest scope unchanged (2026-11-26)
- [x] Step 4: After-benchmark plus full suite -> target: `pytest tests/ -q` green; median improvement >= 15 % recorded for both commands
  > evidence: after: synthetic sync 0.484/0.610 s (-53%), snapshot sync 0.762/1.119 (-52..-62%); orient 3 alternating 10-sample rounds -19/-22/-19% (0.989->0.798, 0.920->0.721, 0.888->0.716), snapshot -18..-27%. pytest tests/ -q: 1111 passed, 1 skipped. Hook timings only, no full-session claim (2026-11-26)

## ⚖️ Rulings

- **Ruling (2026-11-26, owner):** Orient's 15% bar is judged on alternating A/B rounds (-19 to -22%); one noisy single baseline showed -13%. Accepted. Standalone next still calls status() twice, left as is (fresh-load rule).
