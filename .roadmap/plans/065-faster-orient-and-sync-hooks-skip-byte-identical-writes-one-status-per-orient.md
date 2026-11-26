---
id: 65
title: Faster orient and sync hooks: skip byte-identical writes, one status per orient
type: chore
version: 0.19.0
status: planned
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
- [ ] Step 1: Benchmark harness on a synthetic 1,000-plan fixture; record baseline median/p90 for `orient` and `sync` -> target: harness runs, baseline numbers in evidence
- [ ] Step 2: Skip byte-identical writes in `_set_frontmatter` and the three generated files so the parse cache stays valid within one sync -> target: mtime-preservation and unstaged-edit tests pass; outputs byte-identical
- [ ] Step 3: `orient` computes `status()` once and passes it to `next_item` and `orient_digest`; standalone commands unchanged -> target: same-item tests pass; orient output byte-identical
- [ ] Step 4: After-benchmark plus full suite -> target: `pytest tests/ -q` green; median improvement >= 15 % recorded for both commands
