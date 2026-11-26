"""Plan 65: faster hooks — sync skips byte-identical writes, orient computes one
status snapshot and shares it with next and the digest."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "skills/roadmap/scripts"
sys.path.insert(0, str(SCRIPTS))
from rmlib import core as rmcore  # noqa: E402
from rmlib import digest as rmdigest  # noqa: E402
from rmlib import report as rmreport  # noqa: E402
from rmlib import sync as rmsync  # noqa: E402

GENERATED = ("ROADMAP.md", "CHANGELOG.md", "CHANGELOG.internal.md")
OLD_NS = 1_000_000_000 * 10**9          # 2001-09-09: any rewrite moves past it


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True,
                          capture_output=True, text=True).stdout


def _project(roadmap, repo, monkeypatch, n=4):
    monkeypatch.chdir(repo)
    roadmap.init_project(repo, "P", claude_md=False)
    for i in range(n):
        roadmap.new_item(repo, "feature", f"Item {i + 1}")
    roadmap.check_step(repo, 1, None, all_done=True)        # one done item
    roadmap.check_step(repo, 2, 1)                          # one active item
    return repo


def _tracked(repo):
    plans = sorted((repo / ".roadmap" / "plans").glob("*.md"))
    return [*plans, *(repo / g for g in GENERATED)]


def _age_all(paths):
    for p in paths:
        os.utime(p, ns=(OLD_NS, OLD_NS))


def _snapshot(paths):
    return {str(p): (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}


# --- step 2: byte-identical writes are skipped ---------------------------------

def test_sync_on_unchanged_project_keeps_bytes_and_mtimes(roadmap, repo, monkeypatch):
    _project(roadmap, repo, monkeypatch)
    roadmap.sync(repo)
    paths = _tracked(repo)
    _age_all(paths)
    before = _snapshot(paths)
    roadmap.sync(repo)
    roadmap.sync(repo)
    after = _snapshot(paths)
    changed = [p for p in before if before[p] != after[p]]
    assert changed == []


def test_unstaged_checkbox_tick_is_seen_and_written_by_sync(roadmap, repo, monkeypatch):
    _project(roadmap, repo, monkeypatch)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "baseline")
    path = repo / ".roadmap" / roadmap.read_config(repo)["items"][2]["file"]
    _age_all(_tracked(repo))
    text = path.read_text(encoding="utf-8")
    assert "status: planned" in text
    # Tick step 1 by hand: no commit, no git add, and keep the old mtime so
    # nothing but the bytes says the file changed.
    path.write_text(text.replace("- [ ] Step 1:", "- [x] Step 1:", 1), encoding="utf-8")
    os.utime(path, ns=(OLD_NS, OLD_NS))
    roadmap.sync(repo)
    new = path.read_text(encoding="utf-8")
    assert "status: active" in new                       # a real change is written
    assert path.stat().st_mtime_ns != OLD_NS
    assert "**#3 Item 3** `feature` — 50%" in (repo / "ROADMAP.md").read_text(
        encoding="utf-8")
    assert "M .roadmap/plans/" in _git(repo, "status", "--porcelain").replace("  ", " ")
    assert _git(repo, "diff", "--cached", "--name-only") == ""     # still unstaged
    out = subprocess.run([sys.executable, str(SCRIPTS / "roadmap.py"), "status", "--json"],
                         cwd=repo, check=True, capture_output=True, text=True).stdout
    row = next(i for i in json.loads(out)["items"] if i["id"] == 3)
    assert (row["done"], row["status"]) == (1, "active")


def test_set_frontmatter_writes_only_on_change(tmp_path):
    p = tmp_path / "plan.md"
    p.write_text("---\nid: 1\nstatus: planned\n---\n", encoding="utf-8")
    os.utime(p, ns=(OLD_NS, OLD_NS))
    rmcore._set_frontmatter(p, "status", "planned")
    assert p.stat().st_mtime_ns == OLD_NS
    rmcore._set_frontmatter(p, "status", "done")
    assert p.read_text(encoding="utf-8") == "---\nid: 1\nstatus: done\n---\n"
    assert p.stat().st_mtime_ns != OLD_NS


def test_write_if_changed(tmp_path):
    p = tmp_path / "sub" / "f.md"
    assert rmcore.write_if_changed(p, "a\n") is True          # creates it
    os.utime(p, ns=(OLD_NS, OLD_NS))
    assert rmcore.write_if_changed(p, "a\n") is False
    assert p.stat().st_mtime_ns == OLD_NS
    assert rmcore.write_if_changed(p, "b\n") is True
    assert p.read_text(encoding="utf-8") == "b\n"


# --- step 3: orient computes status once ---------------------------------------

def _count_status(monkeypatch):
    calls = []
    real = rmsync.status

    def counting(*a, **kw):
        calls.append(kw)
        return real(*a, **kw)
    for mod in (rmsync, rmreport, rmdigest):
        if getattr(mod, "status", None) is real:
            monkeypatch.setattr(mod, "status", counting)
    return calls


def test_orient_builds_one_status_snapshot(roadmap, repo, monkeypatch, capsys):
    _project(roadmap, repo, monkeypatch)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "baseline")
    cfg = roadmap.read_config(repo)
    cfg["last_seen_sha"] = "0" * 40           # unknown sha: drift check stays quiet
    roadmap.write_config(repo, cfg)
    calls = _count_status(monkeypatch)
    assert roadmap.main(["orient"]) == 0
    out = capsys.readouterr().out
    assert "Next: FEAT-2" in out and "Since 1d (no previous run)" in out
    assert len(calls) == 1


def test_standalone_next_and_digest_still_load_status(roadmap, repo, monkeypatch, capsys):
    _project(roadmap, repo, monkeypatch)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "baseline")
    calls = _count_status(monkeypatch)
    assert rmsync.next_item(repo, quiet=True)["id"] == 2
    assert len(calls) == 1
    rmdigest.digest(repo, "1d")
    assert len(calls) == 2


def _selection_project(roadmap, repo, monkeypatch, overdue=False):
    """#1 blocked by #4, #2 parked on a waiting step (due when `overdue`), #3
    held by another owner's fresh claim, #4 and #5 free."""
    monkeypatch.chdir(repo)
    roadmap.init_project(repo, "P", claude_md=False)
    for i in range(5):
        roadmap.new_item(repo, "feature", f"Item {i + 1}")
    roadmap.set_depends(repo, 1, [4])
    roadmap.check_step(repo, 2, 1)
    roadmap.wait_step(repo, 2, 2, until="2020-01-01" if overdue else "2099-01-01",
                      reason="soak")
    roadmap.set_claim(repo, 3, stage="review", owner="someone-else")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "baseline")
    return repo


def _cli_json(repo, *args):
    env = {k: v for k, v in os.environ.items()
           if k not in ("ROADMAP_OWNER", "CLAUDECODE", "GEMINI_CLI")}
    out = subprocess.run([sys.executable, str(SCRIPTS / "roadmap.py"), *args, "--json"],
                         cwd=repo, check=True, capture_output=True, text=True,
                         env=env).stdout
    return json.loads(out)


@pytest.mark.parametrize("overdue,want", [(False, 4), (True, 2)])
def test_orient_and_next_pick_the_same_item(roadmap, repo, monkeypatch, overdue, want):
    _selection_project(roadmap, repo, monkeypatch, overdue=overdue)
    nxt = _cli_json(repo, "next")
    orient = _cli_json(repo, "orient")
    assert nxt["id"] == orient["next"]["id"] == want
    assert orient["next"]["blockedBy"] == nxt["blockedBy"] == []
    # In-process: the shared snapshot and a fresh load agree as well.
    st = rmsync.status(repo)
    assert rmsync.next_item(repo, quiet=True, st=st)["id"] == want
    assert rmreport.orient(repo)["next"]["id"] == want


def test_set_frontmatter_missing_key_writes_nothing(tmp_path):
    p = tmp_path / "plan.md"
    p.write_text("---\nid: 1\n---\n", encoding="utf-8")
    os.utime(p, ns=(OLD_NS, OLD_NS))
    rmcore._set_frontmatter(p, "status", "done")
    assert p.read_text(encoding="utf-8") == "---\nid: 1\n---\n"
    assert p.stat().st_mtime_ns == OLD_NS


def test_version_normalization_still_rewrites_plan_and_config(roadmap, repo, monkeypatch):
    _project(roadmap, repo, monkeypatch, n=2)
    cfg = roadmap.read_config(repo)
    cfg["currentVersion"] = "v" + cfg["currentVersion"]
    item = cfg["items"][1]
    item["version"] = "v" + item["version"]
    roadmap.write_config(repo, cfg)
    path = repo / ".roadmap" / item["file"]
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace(f"version: {item['version'][1:]}",
                                 f"version: {item['version']}", 1), encoding="utf-8")
    _age_all([path])
    roadmap.sync(repo)
    cfg = roadmap.read_config(repo)
    assert not cfg["currentVersion"].startswith("v")
    assert not cfg["items"][1]["version"].startswith("v")
    assert f"version: {cfg['items'][1]['version']}\n" in path.read_text(encoding="utf-8")
    assert path.stat().st_mtime_ns != OLD_NS


def test_branch_update_reaches_status_and_orient(roadmap, repo, monkeypatch):
    _project(roadmap, repo, monkeypatch)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "baseline")
    _git(repo, "branch", "-M", "main")
    roadmap.sync(repo)
    assert rmsync.status(repo)["items"][3]["branch"] is None
    _git(repo, "checkout", "-q", "-b", "roadmap/4")
    (repo / "work4.txt").write_text("x\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "work (plan 4)")
    _git(repo, "checkout", "-q", "main")
    roadmap.sync(repo)                       # nothing to write, refs still read
    row = _cli_json(repo, "status")["items"][3]
    assert (row["branch"]["name"], row["lane"]) == ("roadmap/4", "building")
    st = rmsync.status(repo)
    assert st["items"][3]["lane"] == "building"
    assert rmreport.orient(repo)["next"]["id"] == rmsync.next_item(repo, quiet=True)["id"]
