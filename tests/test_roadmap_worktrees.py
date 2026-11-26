"""Multi-worktree observability (plan 67): status --worktrees rows carry
detached / head / unique / claimOwner / claimStage / gate / stale facts, and
SAFE = yes only for clean, attached, merged worktrees whose path exists
(ruling: idle alone is informational, never blocks SAFE)."""
import datetime
import importlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "skills/roadmap/scripts/roadmap.py"
OLD = "2020-01-01T12:00:00+00:00"          # far beyond any stale threshold


@pytest.fixture
def branches(roadmap):
    mod = importlib.import_module("rmlib.branches")
    for name in ("_CACHE", "_WT_LIST", "_DIRTY", "_UNMERGED", "_UNIQUE"):
        getattr(mod, name, {}).clear()
    return mod


@pytest.fixture
def runs(roadmap):
    return importlib.import_module("rmlib.runs")


def _git(repo, *args, env=None):
    full = {**os.environ, **(env or {})}
    return subprocess.run(["git", *args], cwd=repo, check=True, env=full,
                          capture_output=True, text=True).stdout


def _commit(repo, msg, date=None):
    env = {"GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date} if date else None
    _git(repo, "commit", "--allow-empty", "-qm", msg, env=env)


def _by_path(rows):
    return {str(Path(r["path"]).resolve()): r for r in rows}


# ---- step 1: row facts and the tightened SAFE rule -------------------------

@pytest.fixture
def small(repo, tmp_path_factory):
    """main (init dated OLD, then one fresh commit); worktrees:
    merged   - branch at main tip, clean           -> the only safe row
    detached - detached at main tip, clean         -> unsafe: detached
    dirty    - branch at main tip, one file        -> unsafe: dirty
    a / b    - a: main+c1+c2, b: main+c1+c3        -> one unique commit each
    loose    - detached at main + one loose commit -> one unique commit
    idle     - branch at the OLD init commit       -> stale (idle), still safe
    gone     - branch at main tip, dir removed     -> stale (missing path)"""
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    _commit(repo, "init", date=OLD)
    _commit(repo, "fresh")
    _git(repo, "branch", "idle", "main~1")
    for b in ("merged", "dirty", "gone"):
        _git(repo, "branch", b, "main")
    base = tmp_path_factory.mktemp("wt67")
    p = {k: base / k for k in ("merged", "detached", "dirty", "a", "b", "loose",
                               "idle", "gone")}
    for b in ("merged", "dirty", "idle", "gone"):
        _git(repo, "worktree", "add", "-q", str(p[b]), b)
    _git(repo, "worktree", "add", "-q", "--detach", str(p["detached"]), "main")
    _git(repo, "worktree", "add", "-q", "-b", "a", str(p["a"]), "main")
    _commit(p["a"], "c1")
    _commit(p["a"], "c2")
    _git(repo, "worktree", "add", "-q", "-b", "b", str(p["b"]), "a~1")
    _commit(p["b"], "c3")
    _git(repo, "worktree", "add", "-q", "--detach", str(p["loose"]), "main")
    _commit(p["loose"], "loose work")
    (p["dirty"] / "scratch.txt").write_text("x")
    shutil.rmtree(p["gone"])
    return repo, {k: str(v.resolve()) if v.exists() else str(v) for k, v in p.items()}


def _rows(branches, small, **kw):
    repo, paths = small
    rows = _by_path(branches.worktrees(repo, **kw)["rows"])
    return {k: rows[str(Path(v).resolve())] if str(Path(v).resolve()) in rows
            else rows[v] for k, v in paths.items()}


def test_only_clean_attached_merged_fresh_worktree_is_safe(branches, small):
    rows = _rows(branches, small)
    assert {k: r["safe"] for k, r in rows.items()} == {
        "merged": True, "detached": False, "dirty": False, "a": False,
        "b": False, "loose": False, "idle": True, "gone": False}
    assert not any(r["removeCmd"] for k, r in rows.items()
                   if k not in ("merged", "idle"))


def test_detached_worktree_is_never_safe(branches, small):
    x = _rows(branches, small)["detached"]
    assert (x["detached"], x["branch"], x["ahead"], x["unique"]) == (True, None, 0, 0)
    assert x["head"] and len(x["head"]) == 7
    assert x["safe"] is False and "detached" in x["reason"]


def test_unique_counts_commits_on_no_other_branch(branches, small):
    rows = _rows(branches, small)
    # a and b share c1: both are 2 ahead of trunk, but each owns one commit
    assert (rows["a"]["ahead"], rows["a"]["unique"]) == (2, 1)
    assert (rows["b"]["ahead"], rows["b"]["unique"]) == (2, 1)
    assert (rows["loose"]["detached"], rows["loose"]["unique"]) == (True, 1)
    assert rows["merged"]["unique"] == 0 and rows["dirty"]["unique"] == 0


def test_dirty_worktree_is_unsafe(branches, small):
    d = _rows(branches, small)["dirty"]
    assert (d["dirty"], d["safe"], d["stale"]) == (1, False, False)
    assert "1 dirty" in d["reason"]


def test_missing_worktree_is_stale_and_unsafe(branches, small):
    rows = _rows(branches, small)
    gone, fresh = rows["gone"], rows["merged"]
    assert gone["stale"] is True and gone["staleReason"] == "missing path"
    assert gone["safe"] is False and gone["removeCmd"] is None
    assert (fresh["stale"], fresh["staleReason"]) == (False, None)


def test_merged_clean_idle_worktree_is_safe_and_shows_idle(branches, small):
    idle = _rows(branches, small)["idle"]
    assert (idle["merged"], idle["dirty"], idle["detached"]) == (True, 0, False)
    assert idle["stale"] is True and idle["staleReason"].startswith("idle ")
    assert idle["safe"] is True and idle["reason"] is None
    assert idle["removeCmd"] == f"git worktree remove {idle['path']}"
    from rmlib.sync import format_worktrees
    line = next(l for l in format_worktrees(
        {"count": 1, "safe": 1, "warnAt": 20, "over": False,
         "rows": [{**idle, "item": None, "displayId": None, "lane": None,
                   "stage": None, "claimOwner": None, "gate": None}]}
    ).splitlines() if l.rstrip().endswith(idle["path"]))
    assert "idle " in line and "  yes  " in line


def test_current_checkout_is_never_safe(branches, small):
    # run from inside the merged, clean worktree: it must not offer to remove itself
    repo, paths = small
    here = Path(paths["merged"])
    rows = _by_path(branches.worktrees(here)["rows"])
    me = rows[str(here.resolve())]
    assert me["safe"] is False and me["removeCmd"] is None
    assert me["reason"] == "current checkout"
    # a subdirectory of it resolves to the same toplevel
    (here / "sub").mkdir()
    me = _by_path(branches.worktrees(here / "sub")["rows"])[str(here.resolve())]
    assert (me["safe"], me["reason"]) == (False, "current checkout")
    # from the main checkout the same worktree is still safe
    assert _by_path(branches.worktrees(repo)["rows"])[str(here.resolve())]["safe"]


def test_cli_inside_linked_worktree_never_offers_itself(roadmap, branches, runs,
                                                         repo, monkeypatch, capsys,
                                                         tmp_path_factory):
    paths = _fourteen(roadmap, runs, repo, monkeypatch, tmp_path_factory)
    monkeypatch.chdir(paths[1])                  # merged, clean, would be safe
    assert roadmap.main(["status", "--worktrees", "--json"]) == 0
    wt = json.loads(capsys.readouterr().out)["worktrees"]
    me = next(r for r in wt["rows"]
              if Path(r["path"]).exists() and str(Path(r["path"]).resolve()) == paths[1])
    assert (me["safe"], me["reason"], me["removeCmd"]) == (False, "current checkout", None)
    assert roadmap.main(["status", "--worktrees"]) == 0
    out = capsys.readouterr().out
    assert f"git worktree remove {paths[1]}" not in out
    assert "no (current checkout)" in out


def test_idle_threshold_follows_stale_days(branches, small):
    # a threshold no commit date can exceed: idle is no longer stale
    idle = _rows(branches, small, stale_days=100000)["idle"]
    assert (idle["stale"], idle["staleReason"], idle["safe"]) == (False, None, True)


def test_worktree_facts_never_remove_anything(branches, small):
    repo, paths = small
    before = _git(repo, "worktree", "list", "--porcelain")
    refs = _git(repo, "for-each-ref", "refs/heads")
    branches.worktrees(repo)
    assert _git(repo, "worktree", "list", "--porcelain") == before
    assert _git(repo, "for-each-ref", "refs/heads") == refs


# ---- payload: claim owner / stage and gate ---------------------------------

def test_payload_rows_carry_claim_owner_stage_and_gate(roadmap, branches, runs,
                                                       repo, monkeypatch,
                                                       tmp_path_factory):
    monkeypatch.chdir(repo)
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    roadmap.init_project(repo, "P", claude_md=False)
    for t in "ABC":
        roadmap.new_item(repo, "feature", t)
    _git(repo, "add", "-A")
    _commit(repo, "init")
    base = tmp_path_factory.mktemp("wtc")
    for n in (1, 2, 3):
        _git(repo, "worktree", "add", "-q", "-b", f"roadmap/{n}", str(base / f"w{n}"))
    _commit(base / "w1", "work (plan 1)")
    roadmap.set_claim(repo, 1, stage="fixing", owner="alice")
    roadmap.set_claim(repo, 2, owner="bob")
    t0 = datetime.datetime(2026, 11, 1, 12, tzinfo=datetime.timezone.utc)
    runs.append_run(repo, runs.make_record("gate", "gate 1", "pass",
                                           branches=["roadmap/1"], now=t0))
    runs.append_run(repo, runs.make_record(
        "gate", "gate 1 again", "fail", branches=["roadmap/1"],
        now=t0 + datetime.timedelta(hours=1)))
    wt = roadmap.status(repo, worktrees=True)["worktrees"]
    rows = {r["item"]: r for r in wt["rows"]}
    assert (rows[1]["claimOwner"], rows[1]["claimStage"]) == ("alice", "fixing")
    assert rows[1]["stage"] == "fixing"                     # old key kept
    assert (rows[2]["claimOwner"], rows[2]["claimStage"]) == ("bob", None)
    assert (rows[3]["claimOwner"], rows[3]["claimStage"]) == (None, None)
    assert rows[1]["gate"]["result"] == "fail"             # newest run wins
    assert rows[1]["gate"]["label"] == "gate 1 again"
    assert rows[2]["gate"] is None and rows[3]["gate"] is None
    for key in ("detached", "head", "unique", "claimOwner", "claimStage", "gate",
                "stale", "staleReason"):
        assert all(key in r for r in wt["rows"]), key


# ---- step 2: 14-worktree integration --------------------------------------

def _fourteen(roadmap, runs, repo, monkeypatch, tmp_path_factory):
    """Items 1-10; 14 linked worktrees of every kind, two sessions (alice, bob)
    holding claims at once, gate runs recorded for two branches."""
    monkeypatch.chdir(repo)
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    roadmap.init_project(repo, "P", claude_md=False)
    for n in range(10):
        roadmap.new_item(repo, "feature", f"Item {n + 1}")
    _git(repo, "add", "-A")
    _commit(repo, "init", date=OLD)
    _commit(repo, "trunk work")
    base = tmp_path_factory.mktemp("w14")
    p = {n: base / f"w{n:02d}" for n in range(1, 15)}
    add = lambda n, *a: _git(repo, "worktree", "add", "-q", *a)
    add(1, "-b", "roadmap/1", str(p[1]), "main")            # merged, clean
    add(2, "-b", "roadmap/2", str(p[2]), "main")            # merged, clean
    add(3, "-b", "roadmap/3", str(p[3]), "main")            # 2 ahead, 1 unique
    _commit(p[3], "c1 (plan 3)")
    _commit(p[3], "c2 (plan 3)")
    add(4, "-b", "roadmap/4", str(p[4]), "main")            # 1 ahead, dirty
    _commit(p[4], "w (plan 4)")
    (p[4] / "edit.txt").write_text("e")
    add(5, "-b", "roadmap/5", str(p[5]), "main")            # merged, dirty
    (p[5] / "x.txt").write_text("x")
    add(6, "--detach", str(p[6]), "main")                   # detached, clean
    add(7, "--detach", str(p[7]), "main")                   # detached, loose commit
    _commit(p[7], "loose")
    add(8, "-b", "roadmap/6", str(p[8]), "roadmap/3~1")     # stacked: 1 unique
    _commit(p[8], "c3 (plan 6)")
    add(9, "-b", "roadmap/7", str(p[9]), "main")            # missing path
    add(10, "-b", "roadmap/8", str(p[10]), "main")          # locked
    _git(repo, "worktree", "lock", str(p[10]))
    add(11, "-b", "roadmap/9", str(p[11]), "main~1")        # idle (OLD tip)
    add(12, "-b", "chore/tidy", str(p[12]), "main")         # unmatched, merged
    add(13, "-b", "roadmap/10", str(p[13]), "main")         # 1 ahead, bob
    _commit(p[13], "w (plan 10)")
    add(14, "--detach", str(p[14]), "main")                 # detached + dirty
    (p[14] / "d.txt").write_text("d")
    shutil.rmtree(p[9])
    roadmap.set_claim(repo, 3, stage="fixing", owner="alice")
    roadmap.set_claim(repo, 4, stage="review", owner="bob")
    roadmap.set_claim(repo, 10, owner="bob")
    runs.append_run(repo, runs.make_record("gate", "gate 3", "pass",
                                           branches=["roadmap/3"]))
    runs.append_run(repo, runs.make_record("gate", "gate 4", "fail",
                                           branches=["roadmap/4"]))
    return {n: str(v.resolve()) if v.exists() else str(v) for n, v in p.items()}


EXPECT = {   # n: (branch, detached, dirty, ahead, unique, owner, stage, gate, stale, safe)
    1: ("roadmap/1", False, 0, 0, 0, None, None, None, False, True),
    2: ("roadmap/2", False, 0, 0, 0, None, None, None, False, True),
    3: ("roadmap/3", False, 0, 2, 1, "alice", "fixing", "pass", False, False),
    4: ("roadmap/4", False, 1, 1, 1, "bob", "review", "fail", False, False),
    5: ("roadmap/5", False, 1, 0, 0, None, None, None, False, False),
    6: (None, True, 0, 0, 0, None, None, None, False, False),
    7: (None, True, 0, 1, 1, None, None, None, False, False),
    8: ("roadmap/6", False, 0, 2, 1, None, None, None, False, False),
    9: ("roadmap/7", False, None, 0, 0, None, None, None, True, False),
    10: ("roadmap/8", False, 0, 0, 0, None, None, None, False, False),
    11: ("roadmap/9", False, 0, 0, 0, None, None, None, True, True),
    12: ("chore/tidy", False, 0, 0, 0, None, None, None, False, True),
    13: ("roadmap/10", False, 0, 1, 1, "bob", None, None, False, False),
    14: (None, True, 1, 0, 0, None, None, None, False, False),
}


def test_fourteen_worktrees_every_row_and_fast(roadmap, branches, runs, repo,
                                              monkeypatch, capsys,
                                              tmp_path_factory):
    paths = _fourteen(roadmap, runs, repo, monkeypatch, tmp_path_factory)
    before = _git(repo, "worktree", "list", "--porcelain")
    refs = _git(repo, "for-each-ref", "refs/heads")
    for name in ("_CACHE", "_WT_LIST", "_DIRTY", "_UNMERGED", "_UNIQUE"):
        getattr(branches, name, {}).clear()
    t = time.monotonic()
    assert roadmap.main(["status", "--worktrees", "--json"]) == 0
    elapsed = time.monotonic() - t
    print(f"status --worktrees --json on 14 worktrees: {elapsed:.2f}s",
          file=sys.__stderr__)
    assert elapsed < 3.0, f"status --worktrees took {elapsed:.2f}s"
    wt = json.loads(capsys.readouterr().out)["worktrees"]
    assert wt["count"] == 14 and wt["safe"] == 4
    rows = {}
    for r in wt["rows"]:
        key = str(Path(r["path"]).resolve()) if Path(r["path"]).exists() else r["path"]
        rows[next(n for n, v in paths.items() if v == key)] = r
    assert set(rows) == set(EXPECT)
    got = {n: (r["branch"], r["detached"], r["dirty"], r["ahead"], r["unique"],
               r["claimOwner"], r["claimStage"],
               (r["gate"] or {}).get("result"), r["stale"], r["safe"])
           for n, r in rows.items()}
    assert got == EXPECT
    assert rows[9]["staleReason"] == "missing path"
    assert rows[11]["staleReason"].startswith("idle ")
    assert "locked" in rows[10]["reason"] and "detached" in rows[6]["reason"]

    # text table: the new facts in their own columns, removal never run
    t = time.monotonic()
    assert roadmap.main(["status", "--worktrees"]) == 0
    assert time.monotonic() - t < 3.0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "worktrees: 14 linked · 4 safe to remove"
    header = out[1].split()
    for col in ("BRANCH", "UNIQUE", "OWNER", "STAGE", "GATE", "STALE", "SAFE"):
        assert col in header, col
    line = {n: next(l for l in out[2:] if l.rstrip().endswith(v))
            for n, v in paths.items()}
    assert "(detached " in line[6] and "no (detached)" in line[6]
    assert "alice" in line[3] and "pass" in line[3]
    assert "bob" in line[4] and "fail" in line[4]
    assert "missing path" in line[9] and "idle " in line[11]
    assert out[-5].startswith("safe to remove")
    assert {l.strip() for l in out[-4:]} == {
        f"git worktree remove {paths[n]}" for n in (1, 2, 11, 12)}
    assert _git(repo, "worktree", "list", "--porcelain") == before
    assert _git(repo, "for-each-ref", "refs/heads") == refs


def test_plain_status_has_no_worktree_keys(roadmap, branches, runs, repo,
                                           monkeypatch, capsys, tmp_path_factory):
    _fourteen(roadmap, runs, repo, monkeypatch, tmp_path_factory)
    st = roadmap.status(repo)
    assert "worktrees" not in st
    assert roadmap.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "UNIQUE" not in out and "worktrees:" not in out
