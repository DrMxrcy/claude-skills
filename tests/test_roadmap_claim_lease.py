"""Claim leases (plan 68): claims are a compare-and-set under a clone-local lock
in the git common dir, issue a lease token, and can be pinned to the
integration revision they were taken against."""
import os
import re
import subprocess
import sys
import textwrap

import pytest

from test_roadmap_owners import _age_claim, _as, _plan, _repo

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "skills", "roadmap", "scripts")

# A claimant in its own process. The plan write is slowed down so that, without
# the lock, both processes read "no claim" before either writes (a double win).
_CHILD = textwrap.dedent("""
    import os, sys, time
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    import rmlib.ops as ops
    _write = ops.atomic_write
    def slow(path, text):
        time.sleep(0.12)
        _write(path, text)
    ops.atomic_write = slow
    root, pid, owner, go = Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
    os.chdir(root)
    while not os.path.exists(go):
        time.sleep(0.002)
    try:
        ops.set_claims(root, [pid], stage="review", owner=owner)
    except ValueError as exc:
        print("REFUSED", exc)
        sys.exit(1)
    print("WON")
""")


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True,
                          text=True).stdout.strip()


def _commit_all(repo, msg="c"):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", msg)
    return _git(repo, "rev-parse", "HEAD")


def _lease(roadmap, repo, pid):
    return roadmap.read_claim(_plan(repo, pid), lease=True)


# --- step 1: lock + compare-and-set ------------------------------------------

def test_two_processes_racing_for_one_item_never_both_win(roadmap, repo, monkeypatch,
                                                          tmp_path_factory):
    runs = 20
    _repo(roadmap, repo, monkeypatch, n=runs)
    child = tmp_path_factory.mktemp("child") / "claimant.py"
    child.write_text(_CHILD)
    doubles = []
    for pid in range(1, runs + 1):
        go = child.parent / f"go-{pid}"
        procs = [subprocess.Popen([sys.executable, str(child), SCRIPTS, str(repo),
                                   str(pid), owner, str(go)],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True)
                 for owner in ("alice", "bob")]
        go.write_text("")
        outs = [(p.wait(timeout=60), p.stdout.read()) for p in procs]
        won = [o for rc, o in outs if rc == 0]
        lost = [o for rc, o in outs if rc == 1]
        if len(won) != 1:
            doubles.append((pid, outs))
            continue
        assert len(lost) == 1 and "held by" in lost[0] and "--take" in lost[0], outs
        winner = "alice" if outs[0][0] == 0 else "bob"
        assert roadmap.read_claim(_plan(repo, pid))["owner"] == winner
    assert not doubles, f"{len(doubles)}/{runs} runs had no single winner: {doubles[:2]}"


def test_claim_writes_hold_the_clone_lock(roadmap, repo, monkeypatch):
    """Fails-if guard: every claim write (set, clear, landed) happens inside the
    lock — atomic_write is only ever reached while the lock is held."""
    from rmlib import ops
    _repo(roadmap, repo, monkeypatch, n=2)
    seen = []
    real = ops.atomic_write

    def spy(path, text):
        if "/plans/" in str(path).replace(os.sep, "/"):
            seen.append(ops._claims_lock_depth() > 0)
        real(path, text)
    monkeypatch.setattr(ops, "atomic_write", spy)
    ops.set_claims(repo, [1, 2], stage="review", owner="alice")
    ops.clear_claims(repo, [2], owner="alice")
    assert seen and all(seen), seen


# --- step 2: lease token, expiry, --expect-rev, docs -------------------------

def test_claim_issues_a_token_and_prints_it(roadmap, repo, monkeypatch, capsys):
    _repo(roadmap, repo, monkeypatch)
    assert roadmap.main(["claim", "1", "--stage", "review", "--owner", "alice"]) == 0
    out = capsys.readouterr().out
    lease = _lease(roadmap, repo, 1)
    assert re.fullmatch(r"[0-9a-f]{16,}", lease["token"])
    assert f"token={lease['token']}" in out
    meta = roadmap.parse_plan(_plan(repo, 1))["meta"]
    assert meta["claim_token"] == lease["token"]
    # default read_claim keeps its plan-30/40 keys: no lease fields leak into status
    assert "token" not in roadmap.read_claim(_plan(repo, 1))


def test_same_owner_or_matching_token_updates_others_need_take(roadmap, repo,
                                                               monkeypatch, capsys):
    _repo(roadmap, repo, monkeypatch)
    roadmap.set_claim(repo, 1, stage="review", owner="alice")
    tok = _lease(roadmap, repo, 1)["token"]

    roadmap.set_claim(repo, 1, verdict="PARTIAL", owner="alice")      # no flag needed
    assert _lease(roadmap, repo, 1)["token"] == tok                   # same lease

    roadmap.set_claim(repo, 1, stage="fixing", owner="worker", token=tok)
    lease = _lease(roadmap, repo, 1)
    assert lease["stage"] == "fixing" and lease["owner"] == "alice"   # lease kept
    assert lease["token"] == tok

    with pytest.raises(ValueError, match="held by alice"):
        roadmap.set_claim(repo, 1, stage="gating", owner="bob")
    with pytest.raises(ValueError, match="token"):
        roadmap.set_claim(repo, 1, stage="gating", owner="bob", token="0" * 16)
    assert _lease(roadmap, repo, 1)["stage"] == "fixing"              # untouched

    _as(monkeypatch, "bob")
    capsys.readouterr()
    assert roadmap.main(["claim", "1", "--stage", "gating", "--take"]) == 0
    lease = _lease(roadmap, repo, 1)
    assert lease["owner"] == "bob" and lease["token"] != tok          # re-issued
    assert roadmap.main(["claim", "1", "--stage", "review", "--owner", "alice",
                         "--token", tok]) == 1
    assert "token" in capsys.readouterr().err


def test_expired_claim_is_reclaimable_and_old_token_stops_working(roadmap, repo,
                                                                  monkeypatch):
    _repo(roadmap, repo, monkeypatch)
    roadmap.set_claim(repo, 1, stage="review", owner="alice")
    old = _lease(roadmap, repo, 1)["token"]
    _age_claim(repo, 1, 13)                                  # past the 12h TTL
    roadmap.set_claim(repo, 1, stage="fixing", owner="bob")
    new = _lease(roadmap, repo, 1)
    assert new["owner"] == "bob" and new["token"] and new["token"] != old
    with pytest.raises(ValueError, match="token"):
        roadmap.set_claim(repo, 1, stage="gating", owner="alice", token=old)
    assert _lease(roadmap, repo, 1)["owner"] == "bob"


def test_expect_rev_refuses_when_the_integration_head_moved(roadmap, repo,
                                                            monkeypatch, capsys):
    _repo(roadmap, repo, monkeypatch, n=2)
    head = _commit_all(repo)
    roadmap.set_claim(repo, 1, stage="review", owner="alice", expect_rev=head)
    assert _lease(roadmap, repo, 1)["rev"] == head
    (repo / "x.txt").write_text("x")
    moved = _commit_all(repo, "move trunk")
    assert roadmap.main(["claim", "1", "--stage", "fixing", "--owner", "alice",
                         "--expect-rev", head[:10]]) == 1
    err = capsys.readouterr().err
    assert "moved" in err and moved[:7] in err
    assert _lease(roadmap, repo, 1)["stage"] == "review"           # nothing written
    assert roadmap.main(["claim", "1", "--stage", "fixing", "--owner", "alice",
                         "--expect-rev", moved]) == 0
    assert _lease(roadmap, repo, 1)["rev"] == moved

    # with settings.integrationBranch, the integration branch head is the one checked
    _git(repo, "branch", "integ")
    cfg = roadmap.read_config(repo)
    cfg.setdefault("settings", {})["integrationBranch"] = "integ"
    roadmap.write_config(repo, cfg)
    (repo / "y.txt").write_text("y")
    trunk_only = _commit_all(repo, "trunk only")
    with pytest.raises(ValueError, match="moved"):
        roadmap.set_claim(repo, 2, stage="review", owner="alice", expect_rev=trunk_only)
    roadmap.set_claim(repo, 2, stage="review", owner="alice", expect_rev=moved)
    assert _lease(roadmap, repo, 2)["rev"] == moved


def test_claim_held_in_another_worktree_is_refused(roadmap, repo, monkeypatch,
                                                   tmp_path_factory):
    """Worktrees of one clone share the lock and see each other's claims."""
    _repo(roadmap, repo, monkeypatch)
    _commit_all(repo)
    wt = tmp_path_factory.mktemp("wt") / "w"
    _git(repo, "worktree", "add", "-q", str(wt), "-b", "roadmap/1")
    roadmap.set_claim(repo, 1, stage="review", owner="alice")
    tok = _lease(roadmap, repo, 1)["token"]
    monkeypatch.chdir(wt)
    with pytest.raises(ValueError, match="held by alice"):
        roadmap.set_claim(wt, 1, stage="review", owner="bob")
    roadmap.set_claim(wt, 1, stage="fixing", owner="worker", token=tok)
    lease = _lease(roadmap, wt, 1)
    assert (lease["owner"], lease["token"], lease["stage"]) == ("alice", tok, "fixing")


def test_claim_help_and_skill_state_the_lock_is_clone_local(roadmap, repo):
    out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "roadmap.py"),
                          "claim", "--help"], capture_output=True, text=True).stdout
    assert "clone-local" in " ".join(out.split())
    skill = open(os.path.join(os.path.dirname(SCRIPTS), "SKILL.md"),
                 encoding="utf-8").read()
    assert "clone-local" in skill


# --- review fixes: per-path re-entrancy, no silent temp lock in git, clear lease --

def test_lock_reentrancy_is_per_lock_file(roadmap, repo, monkeypatch, tmp_path_factory):
    """Holding one clone's claim lock must not skip taking another clone's."""
    import fcntl
    from rmlib import ops
    other = tmp_path_factory.mktemp("other")
    subprocess.run(["git", "init", "-q"], cwd=other, check=True)
    lock_b = ops._claims_lock_path(other)
    assert lock_b != ops._claims_lock_path(repo)
    with ops.claims_locked(repo):
        with ops.claims_locked(other):
            assert ops._claims_lock_depth(other) == 1
            with open(lock_b, "a+b") as f:           # really held: a new fd blocks
                with pytest.raises(BlockingIOError):
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert ops._claims_lock_depth(other) == 0 and ops._claims_lock_depth(repo) == 1
    assert ops._claims_lock_depth() == 0


def test_claim_refuses_when_git_common_dir_is_unknown_inside_git(roadmap, repo,
                                                                 monkeypatch):
    from rmlib import claimlock
    _repo(roadmap, repo, monkeypatch)
    monkeypatch.setattr(claimlock, "_git_common_dir", lambda root: None)
    with pytest.raises(ValueError, match="git common dir"):
        roadmap.set_claim(repo, 1, stage="review", owner="alice")
    assert roadmap.read_claim(_plan(repo, 1)) is None


def test_clear_needs_take_or_token_across_worktrees(roadmap, repo, monkeypatch,
                                                    capsys, tmp_path_factory):
    _repo(roadmap, repo, monkeypatch, n=2)
    _commit_all(repo)
    wt = tmp_path_factory.mktemp("wt") / "w"
    _git(repo, "worktree", "add", "-q", str(wt), "-b", "roadmap/1")
    roadmap.set_claim(repo, 1, stage="review", owner="alice")
    tok = _lease(roadmap, repo, 1)["token"]
    with pytest.raises(ValueError, match="held by alice"):
        roadmap.clear_claim(repo, 1, owner="bob")
    with pytest.raises(ValueError, match="token"):
        roadmap.clear_claim(repo, 1, owner="bob", token="0" * 16)
    monkeypatch.chdir(wt)                       # held in the main checkout
    with pytest.raises(ValueError, match="held by alice"):
        roadmap.clear_claim(wt, 1, owner="bob")
    monkeypatch.chdir(repo)
    _as(monkeypatch, "bob")
    capsys.readouterr()
    assert roadmap.main(["claim", "1", "--clear", "--token", tok]) == 0
    assert "claim cleared" in capsys.readouterr().out
    assert roadmap.read_claim(_plan(repo, 1)) is None


def test_token_holder_updates_without_stage_from_another_worktree(roadmap, repo,
                                                                  monkeypatch,
                                                                  tmp_path_factory):
    _repo(roadmap, repo, monkeypatch)
    _commit_all(repo)
    wt = tmp_path_factory.mktemp("wt") / "w"
    _git(repo, "worktree", "add", "-q", str(wt), "-b", "roadmap/1")
    roadmap.set_claim(repo, 1, stage="review", owner="alice")
    tok = _lease(roadmap, repo, 1)["token"]
    monkeypatch.chdir(wt)
    _as(monkeypatch, "worker")                  # default owner, no --owner/--stage
    roadmap.set_claim(wt, 1, verdict="CONFIRMED", token=tok)
    lease = _lease(roadmap, wt, 1)
    assert (lease["owner"], lease["token"], lease["verdict"]) == ("alice", tok,
                                                                  "CONFIRMED")


# --- review fix: every plan-file rewrite holds the claim lock ------------------

_SLOW_OP = textwrap.dedent("""
    import ast, os, sys, time
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    import rmlib.ops as ops
    _write = ops.atomic_write
    def slow(path, text):
        print("writing", flush=True)          # the op has read the plan by now
        time.sleep(0.6)
        _write(path, text)
    ops.atomic_write = slow
    root = Path(sys.argv[2])
    os.chdir(root)
    getattr(ops, sys.argv[3])(root, *ast.literal_eval(sys.argv[4]))
    print("done", flush=True)
""")


@pytest.mark.parametrize("op,args", [("accept", "(1, 1, 'ev')"),
                                     ("add_ruling", "(1, 'decided X')"),
                                     ("wait_step", "(1, 1, '2027-01-01')")])
def test_plan_rewrite_never_erases_a_concurrent_claim(roadmap, repo, monkeypatch,
                                                      tmp_path_factory, op, args):
    _repo(roadmap, repo, monkeypatch)
    child = tmp_path_factory.mktemp("op") / "slow_op.py"
    child.write_text(_SLOW_OP)
    p = subprocess.Popen([sys.executable, str(child), SCRIPTS, str(repo), op, args],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    first = p.stdout.readline()
    assert first.strip() == "writing", first + p.stdout.read()
    roadmap.set_claim(repo, 1, stage="review", owner="alice")   # waits for the op
    rest = p.stdout.read()
    assert p.wait(timeout=60) == 0 and "done" in rest, rest
    assert roadmap.read_claim(_plan(repo, 1))["owner"] == "alice"


def test_expect_rev_takes_only_a_hex_sha(roadmap, repo, monkeypatch):
    _repo(roadmap, repo, monkeypatch)
    _commit_all(repo)
    branch = _git(repo, "branch", "--show-current")
    with pytest.raises(ValueError, match="commit sha"):
        roadmap.set_claim(repo, 1, stage="review", owner="alice", expect_rev=branch)
    assert roadmap.read_claim(_plan(repo, 1)) is None
