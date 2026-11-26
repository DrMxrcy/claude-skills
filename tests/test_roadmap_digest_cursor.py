"""Per-worktree / per-session digest cursor (plan 66).

Two linked worktrees of one clone share the stamp file in the git common dir,
but each keeps its own cursor per owner; ROADMAP_DIGEST_SESSION namespaces it
further; a legacy (prefix::owner) stamp is still read after the upgrade; and
concurrent writers never drop each other's entries."""
import datetime
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skills/roadmap/scripts"))
from rmlib import digest as rmdigest  # noqa: E402
from test_roadmap_digest import _fixture, _git, _now  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent.parent / "skills/roadmap/scripts"
H = datetime.timedelta(hours=1)


def _worktree(repo, tmp_path_factory):
    wt = tmp_path_factory.mktemp("wt") / "w"
    _git(repo, "worktree", "add", "-q", str(wt), "roadmap/4")
    return wt


def test_orient_in_one_worktree_does_not_move_the_others_cursor(
        roadmap, repo, monkeypatch, tmp_path_factory):
    monkeypatch.delenv("ROADMAP_DIGEST_SESSION", raising=False)
    _fixture(roadmap, repo, monkeypatch)
    wt = _worktree(repo, tmp_path_factory)
    main_at = _now() - 5 * H
    rmdigest.write_stamp(repo, "orient", "t", main_at)
    rmdigest.write_stamp(repo, "digest", "t", main_at)
    # The worktree has never oriented: its first run is its own, not main's.
    o = rmdigest.orient_digest(wt, "t")
    assert o is not None and o["label"] != "last session"
    rmdigest.digest(wt, "last", owner="t", record=True)
    assert rmdigest.read_stamp(repo, "orient", "t") == main_at
    assert rmdigest.read_stamp(repo, "digest", "t") == main_at
    assert rmdigest.read_stamp(wt, "orient", "t") > main_at
    assert rmdigest.read_stamp(wt, "digest", "t") > main_at
    # ...and main's next run does not move the worktree's cursor either.
    wt_at = rmdigest.read_stamp(wt, "orient", "t")
    rmdigest.orient_digest(repo, "t")
    assert rmdigest.read_stamp(wt, "orient", "t") == wt_at
    # One shared file in the git common dir, nothing in either working tree.
    assert rmdigest.stamp_path(wt).resolve() == rmdigest.stamp_path(repo).resolve()
    assert _git(wt, "status", "--porcelain", "--ignored") == ""
    assert _git(repo, "status", "--porcelain", "--ignored") == ""


def test_first_run_after_upgrade_reads_the_legacy_stamp(roadmap, repo, monkeypatch):
    monkeypatch.delenv("ROADMAP_DIGEST_SESSION", raising=False)
    _fixture(roadmap, repo, monkeypatch)
    old = _now() - 5 * H
    path = rmdigest.stamp_path(repo)
    path.write_text(json.dumps({"::t": {"orient": rmdigest.iso(old),
                                        "digest": rmdigest.iso(old)}}))
    assert rmdigest.read_stamp(repo, "orient", "t") == old
    o = rmdigest.orient_digest(repo, "t")
    assert o["label"] == "last session" and o["since"] == rmdigest.iso(old)
    since, label = rmdigest.resolve_since(repo, "last", "digest", "t")
    assert label == "last run" and since == old
    # The new run wrote its own key; the legacy entry is left as it was.
    data = json.loads(path.read_text())
    assert data["::t"] == {"orient": rmdigest.iso(old), "digest": rmdigest.iso(old)}
    assert rmdigest.read_stamp(repo, "orient", "t") > old
    assert len(data) == 2


def test_digest_session_env_namespaces_the_cursor(roadmap, repo, monkeypatch):
    _fixture(roadmap, repo, monkeypatch)
    a_at, b_at, wt_at = _now() - 5 * H, _now() - 3 * H, _now() - 1 * H
    monkeypatch.setenv("ROADMAP_DIGEST_SESSION", "a")
    rmdigest.write_stamp(repo, "digest", "t", a_at)
    monkeypatch.setenv("ROADMAP_DIGEST_SESSION", "b")
    rmdigest.write_stamp(repo, "digest", "t", b_at)
    monkeypatch.delenv("ROADMAP_DIGEST_SESSION")
    rmdigest.write_stamp(repo, "digest", "t", wt_at)
    assert rmdigest.read_stamp(repo, "digest", "t") == wt_at
    monkeypatch.setenv("ROADMAP_DIGEST_SESSION", "a")
    assert rmdigest.read_stamp(repo, "digest", "t") == a_at
    monkeypatch.setenv("ROADMAP_DIGEST_SESSION", "b")
    assert rmdigest.read_stamp(repo, "digest", "t") == b_at
    assert len(json.loads(rmdigest.stamp_path(repo).read_text())) == 3


_WRITER = """
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from rmlib import digest as rmdigest
root, tag, n = Path(sys.argv[2]), sys.argv[3], int(sys.argv[4])
for k in range(n):
    rmdigest.write_stamp(root, "digest", f"{tag}-{k}")
"""


def test_concurrent_writers_keep_every_entry(roadmap, repo, monkeypatch):
    monkeypatch.delenv("ROADMAP_DIGEST_SESSION", raising=False)
    _fixture(roadmap, repo, monkeypatch)
    n = 40
    procs = [subprocess.Popen([sys.executable, "-c", _WRITER, str(SCRIPTS),
                               str(repo), tag, str(n)])
             for tag in ("p", "q", "r")]
    assert all(p.wait(timeout=120) == 0 for p in procs)
    data = json.loads(rmdigest.stamp_path(repo).read_text())
    owners = {k.rsplit("::", 1)[-1] for k in data}
    missing = {f"{t}-{k}" for t in ("p", "q", "r") for k in range(n)} - owners
    assert not missing, f"{len(missing)} entries lost"
