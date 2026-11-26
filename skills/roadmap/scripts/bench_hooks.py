#!/usr/bin/env python3
"""Hook benchmark (plan 65): time `orient` and `sync` — the SessionStart and
Stop hook commands — on a synthetic N-plan project, one cold process per sample.

  python bench_hooks.py make DIR [--plans 1000]
  python bench_hooks.py run --fixture DIR [--script roadmap.py] [--samples 10]
                            [--commands orient,sync] [--json]

`make` builds a git-initialised project (init with the given roadmap.py, then
N plan files written directly — creating them one by one through the CLI would
re-sync after each). `run` copies the fixture to a temp dir per command, does
one untimed warm-up run (so `sync` is measured in its steady state, as the
Stop hook sees it), then times each sample as a fresh process under a temp
HOME. Reports median and p90 (nearest rank) in seconds. Stdlib only, and it
never imports rmlib, so the same harness times a baseline checkout and the
working tree."""
from __future__ import annotations
import argparse
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_SCRIPT = Path(__file__).resolve().parent / "roadmap.py"
VERSIONS = 10                       # 0.1.0 … 0.10.0; the last one is current
STEPS = 5


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _env(home: Path) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("ROADMAP_OWNER", "CLAUDECODE", "GEMINI_CLI")}
    env.update(HOME=str(home), GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="bench", GIT_AUTHOR_EMAIL="b@b.b",
               GIT_COMMITTER_NAME="bench", GIT_COMMITTER_EMAIL="b@b.b")
    return env


def _plan_text(pid: int, version: str, done: int, *, wait: bool = False,
               claim: bool = False) -> str:
    claim_meta = "claim_stage: review\nclaim_owner: someone-else\n" if claim else ""
    steps = []
    for s in range(1, STEPS + 1):
        if wait and s == STEPS:
            steps.append(f"- [~] Step {s}: soak in production -> target: no regressions"
                         " (waiting until 2099-01-01: soak)")
            continue
        box = "x" if s <= done else " "
        steps.append(f"- [{box}] Step {s}: implement part {s} of item {pid} "
                     f"-> target: tests for part {s} pass")
    return f"""---
id: {pid}
title: Synthetic item {pid}
type: feature
version: {version}
status: planned
created: 2026-01-01
{claim_meta}---

# Plan {pid}: Synthetic item {pid}
> Type: feature · Target: v{version}

## 🎯 Target Scope & Boundaries
- **Core objective:** exercise the hook benchmark with a realistic plan body.
- **Out of scope:** anything outside `src/mod_{pid}.py`.

## 🏗️ Architectural Blueprint
- **Files to create:** `src/mod_{pid}.py`, `tests/test_mod_{pid}.py`
- **Files to modify:** `src/core.py`
- **Schema/interface changes:** none.
- **Downstream impact:** none.

## ✅ Acceptance
- **Passes when:** module {pid} answers its query.
- **Passes when:** `pytest tests/test_mod_{pid}.py` is green.
- **Fails if:** `src/core.py` changes behaviour for other modules.

## 🚶 Step-by-Step Checklist
""" + "\n".join(steps) + "\n"


def make_fixture(dest: Path, plans: int, script: Path = DEFAULT_SCRIPT) -> Path:
    """A git repo with `plans` items over VERSIONS versions. Versions below the
    current one are fully done; the current one mixes done, active and planned
    items, plus a dependency block, a waiting step and another owner's claim."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="bench-home-"))
    env = _env(home)
    try:
        subprocess.run(["git", "init", "-q"], cwd=dest, check=True, env=env)
        for k, v in (("commit.gpgsign", "false"), ("tag.gpgsign", "false")):
            _git(dest, "config", k, v)
        subprocess.run([sys.executable, str(script), "init", "--name", "Bench",
                        "--no-claude-md"], cwd=dest, check=True, env=env,
                       capture_output=True)
        cfg_path = dest / ".roadmap" / "config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        per = max(1, math.ceil(plans / VERSIONS))
        items = []
        current = None
        for pid in range(1, plans + 1):
            vi = min((pid - 1) // per, VERSIONS - 1)
            version = f"0.{vi + 1}.0"
            current = version
            fname = f"plans/{pid:04d}-synthetic-item-{pid}.md"
            last = vi == VERSIONS - 1
            k = (pid - 1) % per                       # position in its version
            done = STEPS if not last or k < per * 3 // 10 else \
                (2 if k < per // 2 else 0)
            wait = last and k == per // 2 + 1
            claim = last and k == per // 2 + 2
            text = _plan_text(pid, version, STEPS - 1 if wait else done,
                              wait=wait, claim=claim)
            path = dest / ".roadmap" / fname
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            item = {"id": pid, "slug": f"synthetic-item-{pid}",
                    "title": f"Synthetic item {pid}", "type": "feature",
                    "version": version, "file": fname,
                    "note": f"Module {pid} answers its query faster"}
            if last and k == per * 3 // 10 + 1:       # first open item: blocked
                item["dependsOn"] = [pid + per // 2]
            items.append(item)
        cfg.update(items=items, nextId=plans + 1, currentVersion=current)
        cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        subprocess.run([sys.executable, str(script), "sync"], cwd=dest, check=True,
                       env=env, capture_output=True)
        _git(dest, "add", "-A")
        subprocess.run(["git", "commit", "-q", "-m", "bench fixture"], cwd=dest,
                       check=True, env=env, capture_output=True)
    finally:
        shutil.rmtree(home, ignore_errors=True)
    return dest


def _p90(xs: list[float]) -> float:
    s = sorted(xs)
    return s[max(0, math.ceil(0.9 * len(s)) - 1)]


def time_command(fixture: Path, command: str, samples: int,
                 script: Path = DEFAULT_SCRIPT) -> dict:
    """`samples` cold-process timings of `roadmap.py <command>` on a fresh copy
    of `fixture`, after one untimed warm-up run."""
    work = Path(tempfile.mkdtemp(prefix=f"bench-{command}-"))
    home = work / "home"
    home.mkdir()
    proj = work / "proj"
    shutil.copytree(fixture, proj, symlinks=True)
    env = _env(home)
    argv = [sys.executable, str(script), *command.split()]
    try:
        subprocess.run(argv, cwd=proj, env=env, check=True, capture_output=True)
        runs = []
        for _ in range(samples):
            t0 = time.perf_counter()
            subprocess.run(argv, cwd=proj, env=env, check=True, capture_output=True)
            runs.append(time.perf_counter() - t0)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"command": command, "samples": samples,
            "median": statistics.median(runs), "p90": _p90(runs), "runs": runs}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make", help="build a synthetic fixture")
    mk.add_argument("dir")
    mk.add_argument("--plans", type=int, default=1000)
    mk.add_argument("--script", default=str(DEFAULT_SCRIPT))
    rn = sub.add_parser("run", help="time hook commands on a fixture")
    rn.add_argument("--fixture", required=True)
    rn.add_argument("--script", default=str(DEFAULT_SCRIPT))
    rn.add_argument("--samples", type=int, default=10)
    rn.add_argument("--commands", default="orient,sync")
    rn.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "make":
        print(make_fixture(Path(args.dir), args.plans, Path(args.script)))
        return 0
    rows = [time_command(Path(args.fixture), c.strip(), args.samples, Path(args.script))
            for c in args.commands.split(",") if c.strip()]
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print(f"{'command':<8} {'n':>3} {'median s':>9} {'p90 s':>7}")
        for r in rows:
            print(f"{r['command']:<8} {r['samples']:>3} {r['median']:>9.3f} {r['p90']:>7.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
