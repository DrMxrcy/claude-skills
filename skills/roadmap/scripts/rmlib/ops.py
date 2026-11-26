"""roadmap operations — the mutating item commands (new/note/audience/depends,
remove/retarget/reorder/merge, release/backfill, promote, import). Top layer:
orchestrates every lower module."""
from __future__ import annotations
import contextlib
import hashlib
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import datetime
from pathlib import Path
from rmlib.core import (
    _norm_version, _render_template, _set_frontmatter, _version_key,
    atomic_write, read_config, roadmap_dir, slugify, write_config)
from rmlib.parse import (
    CLAIM_FIELDS, CLAIM_PREFIX, CLAIM_STAGES, CLAIM_VERDICTS, FRONTMATTER_RE,
    RULING_APPROVAL_TAG, RULINGS_HEADING, RULINGS_SECTION_KEY,
    STEP_RE, WAIT_BOX, _HEADING_RE, _is_fence, _norm_name, _plan_path, count_progress,
    parse_plan, parse_wait_marker, read_claim, required_sections, split_wait_marker,
    template_stubs, wait_marker)
from rmlib.parse import ACCEPT_MARKER_RE, acceptance_bullets, public_bullet  # plan 43
from rmlib.parse import FOUND_HEADING, FOUND_SECTION_KEY, meta_ids  # plan 47
from rmlib.parse import LEASE_FIELDS  # plan 68
from rmlib.changelog import (
    changelog_rules, demote_tells, item_audience, lint_note, status_tells)
from rmlib.sync import (
    _branch_has_work, status, sync, uncut_complete_version)
from rmlib.sync import is_in_flight  # plan 47
from rmlib import branches as rmbranches
from rmlib import owners as rmowners
from rmlib import slots as rmslots  # plan 68: the clone-local lock
from rmlib.report import (
    _record_last_seen_sha)
from rmlib.incubator import (
    INCUBATOR_BULLET_RE, MD_LINK_RE, _incubator_stub, _strip_incubator_placeholder,
    incubator_file, list_incubator_bullets)
from rmlib.incubator import bug_tells  # plan 47


def _auto_release_mode(cfg: dict) -> str:
    """settings.autoRelease: off | nudge (default) | auto. Unknown values → nudge."""
    mode = (cfg.get("settings") or {}).get("autoRelease", "nudge")
    return mode if mode in ("off", "nudge", "auto") else "nudge"


def release_gate(root: Path, target: str | None = None) -> None:
    """Release is part of the roadmap flow: when the current version is 100% but
    uncut, nudge (default) or auto-run `release` per settings.autoRelease.

    `target` is the next version when the caller knows it (e.g. a new item aimed
    at a later version); otherwise the lowest existing version above current is
    used. auto with no discoverable target falls back to a nudge — the CLI never
    invents a version number."""
    cfg = read_config(root)
    mode = _auto_release_mode(cfg)
    if mode == "off":
        return
    done = uncut_complete_version(root, cfg)
    if not done:
        return
    if target is None:
        above = sorted({i["version"] for i in cfg["items"]
                        if _version_key(i["version"]) > _version_key(done)},
                       key=_version_key)
        target = above[0] if above else None
    if mode == "auto" and target:
        release(root, target)
        print(f"auto-release: v{done} complete — released; current version is now "
              f"v{target} (settings.autoRelease=auto)", file=sys.stderr)
        return
    hint = target or "<next>"
    print(f"🎉 v{done} is 100% complete but uncut — cut it: roadmap.py release --version {hint} "
          f'(or set settings.autoRelease to "auto")', file=sys.stderr)


def check_step(root: Path, plan_id: int, step: int | None,
               undo: bool = False, all_done: bool = False,
               evidence: str | None = None, tokens: int | None = None,
               force: bool = False) -> None:
    """_check_step (the plan read-modify-write) under the clone-local claim lock
    (plan 68): completing an item clears its claim, so it must not interleave with
    a concurrent claim write. sync and the release gate run after the lock."""
    with claims_locked(root):
        _check_step(root, plan_id, step, undo=undo, all_done=all_done,
                    evidence=evidence, tokens=tokens, force=force)
    sync(root)
    if not undo:
        _record_last_seen_sha(root)
        release_gate(root)


def _check_step(root: Path, plan_id: int, step: int | None,
                undo: bool = False, all_done: bool = False,
                evidence: str | None = None, tokens: int | None = None,
                force: bool = False) -> None:
    """Flip checklist boxes. `evidence` (ignored on --undo) is recorded under each
    step being checked as a blockquote sub-line — a form STEP_RE can never read as a
    step, so counts and generated output are untouched. `tokens` (optional, >= 0) is
    appended to that same sub-line so spend can be compared per completed step.
    Checking is refused while the plan's required sections are still template text
    (plan 35), and — with settings.requireAcceptance — when the check would complete
    the item while an acceptance criterion is not marked met (plan 43); `force`
    checks anyway and records the override in the evidence line."""
    path = _plan_path(root, plan_id)
    evidence = " ".join(evidence.split()) if evidence else ""
    if tokens is not None and tokens < 0:
        raise ValueError("--tokens must be a non-negative integer")
    cfg = read_config(root)
    if not undo and not evidence and (cfg.get("settings") or {}).get("requireEvidence"):
        raise ValueError(
            f"check refused — settings.requireEvidence is on: pass --evidence "
            f'"<verify command + result>" (e.g. --evidence "pytest -q: 287 passed") '
            f"so plan {plan_id} records how the step was proven done.")
    stubs = []
    if not undo:
        type_ = next((i.get("type") for i in cfg["items"] if i["id"] == plan_id),
                     None) or parse_plan(path)["meta"].get("type", "")
        stubs = template_stubs(path, *required_sections(cfg, type_))
    if stubs and not force:
        raise ValueError(
            f"check refused — plan {plan_id} still has template text in required "
            f"section(s): {', '.join(stubs)} ({path.relative_to(root)}). Fill them in "
            f"(settings.requiredSections lists them per type), or re-run with --force "
            f"to check anyway (recorded in the evidence line).")
    if stubs:
        forced = f"forced past empty template ({', '.join(stubs)})"
        evidence = f"{evidence} · {forced}" if evidence else forced
    done_before, total_before = count_progress(path)
    box = "[ ]" if undo else "[x]"
    hits = []                     # out-indices where a checked step's evidence goes
    out, n, ticked, in_fence, kept_waiting = [], 0, 0, False, 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if _is_fence(line):
            in_fence = not in_fence
            out.append(line)
            continue
        sm = None if in_fence else STEP_RE.match(line)
        # --all-done never touches a waiting step (plan 46): its verification is
        # time-gated, so only an explicit `--step N` may tick it.
        waiting = bool(sm) and sm.group(2) == WAIT_BOX
        hit = sm and (n + 1 == step or (all_done and not waiting))
        if sm:
            n += 1
            kept_waiting += bool(waiting and all_done and not undo)
            if hit and waiting:         # checking (or undoing) ends the wait
                line = f"{sm.group(1)}{box} {split_wait_marker(sm.group(3).strip())[0]}"
            elif hit:
                line = re.sub(r"\[( |x|X)\]", box, line, count=1)
            ticked += STEP_RE.match(line).group(2).lower() == "x"
        out.append(line)
        if hit and not undo:
            hits.append(len(out))
    if step is not None and not all_done and (step < 1 or step > n):
        raise ValueError(f"plan {plan_id} step {step} out of range (1..{n})")
    completes = not undo and n and ticked == n and done_before < total_before
    unaccepted = acceptance_gate(cfg, path, plan_id, force) if completes else ""
    if unaccepted:
        evidence = f"{evidence} · {unaccepted}" if evidence else unaccepted
    spend = f" · tokens: {tokens}" if tokens is not None and evidence and not undo else ""
    stamp = f"  > evidence: {evidence} ({datetime.date.today().isoformat()}){spend}"
    for at in reversed(hits if evidence else []):
        out.insert(at, stamp)
    text = "\n".join(out) + "\n"
    if not undo and n and ticked == n:
        text = _apply_claim(text, None)     # item is done: its in-flight claim ends
    atomic_write(path, text)
    if kept_waiting:
        print(f"note: left {kept_waiting} waiting step(s) of plan {plan_id} unticked — "
              f"tick each once verified: roadmap.py check --plan {plan_id} --step N",
              file=sys.stderr)


def acceptance_gate(cfg: dict, path: Path, plan_id: int, force: bool) -> str:
    """The completion gate (plan 43): with settings.requireAcceptance on, the check
    that would complete an item is refused while any acceptance criterion is not
    marked met (unmarked or failed). Returns "" when the gate passes or is off, or
    the override note to record in the evidence line when `force` bypasses it."""
    if not (cfg.get("settings") or {}).get("requireAcceptance"):
        return ""
    lines = path.read_text(encoding="utf-8").splitlines()
    open_ = [b for b in acceptance_bullets(lines)
             if b["kind"] == "criterion" and b["state"] != "met"]
    if not open_:
        return ""
    if not force:
        listed = "\n".join(
            f"  #{b['n']} [{b['state'] or 'unmarked'}] "
            f"{(b['label'] + ': ') if b['label'] else ''}{b['text']}" for b in open_)
        raise ValueError(
            f"check refused — settings.requireAcceptance is on and this check would "
            f"complete plan {plan_id}, but {len(open_)} acceptance bullet(s) are not "
            f"marked met:\n{listed}\nMark each once verified: roadmap.py accept "
            f'{plan_id} --line N --evidence "<command + result>", or re-run with '
            f"--force (recorded in the evidence line).")
    return f"forced past unaccepted acceptance (#{', #'.join(str(b['n']) for b in open_)})"


def list_acceptance(root: Path, plan_id: int) -> list[dict]:
    """The plan's acceptance bullets with their state (see acceptance_bullets)."""
    lines = _plan_path(root, plan_id).read_text(encoding="utf-8").splitlines()
    return [public_bullet(b) for b in acceptance_bullets(lines)]


def accept(root: Path, plan_id: int, n: int, evidence: str,
           fail: bool = False) -> dict:
    """Mark acceptance bullet `n` met (or failed with `fail`) with `evidence`
    (plan 43): writes `  > accepted: DATE evidence` (or `> failed:`) under the
    bullet, replacing any earlier marker there. `Fails if:` guards are refused.
    Returns the updated bullet."""
    evidence = " ".join((evidence or "").split())
    if not evidence:
        raise ValueError('accept needs --evidence "<verify command + result>"')
    path = _plan_path(root, plan_id)
    lines = path.read_text(encoding="utf-8").splitlines()
    bullets = acceptance_bullets(lines)
    if not bullets:
        raise ValueError(f"plan {plan_id} has no ✅ Acceptance bullets "
                         f"({path.relative_to(root)})")
    if not 1 <= n <= len(bullets):
        raise ValueError(f"plan {plan_id} acceptance bullet {n} out of range "
                         f"(1..{len(bullets)})")
    b = bullets[n - 1]
    if b["kind"] == "guard":
        raise ValueError(f"plan {plan_id} acceptance bullet {n} is a "
                         f"'{b['label']}' guard — guards are not marked")
    span = [ln for ln in lines[b["line"] + 1:b["end"]] if not ACCEPT_MARKER_RE.match(ln)]
    while span and not span[-1].strip():
        span.pop()
    word = "failed" if fail else "accepted"
    marker = f"  > {word}: {datetime.date.today().isoformat()} {evidence}"
    lines[b["line"] + 1:b["end"]] = [*span, marker]
    atomic_write(path, "\n".join(lines) + "\n")
    sync(root)
    return list_acceptance(root, plan_id)[n - 1]


_REL_UNTIL_RE = re.compile(r"^(\d+)\s*([dwh])$", re.IGNORECASE)
_AT_UNTIL_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z$")
UNTIL_AT_FMT = "%Y-%m-%dT%H:%MZ"      # plan 53: an hours wait's due time (UTC)


def parse_until(value: str, today: datetime.date | None = None,
                now: datetime.datetime | None = None) -> str:
    """`2026-10-30` or a relative `7d` / `2w` (from today) → ISO date string.
    Hours (plan 53): `24h` (from `now`, UTC) or an explicit `2026-10-30T14:00Z`
    → a UTC due time `YYYY-MM-DDTHH:MMZ` (to the minute)."""
    today = today or datetime.date.today()
    v = (value or "").strip()
    rel = _REL_UNTIL_RE.match(v)
    if rel and rel.group(2).lower() == "h":
        now = now or datetime.datetime.now(datetime.timezone.utc)
        due = now.astimezone(datetime.timezone.utc) + datetime.timedelta(
            hours=int(rel.group(1)))
        return due.strftime(UNTIL_AT_FMT)
    if rel:
        days = int(rel.group(1)) * (7 if rel.group(2).lower() == "w" else 1)
        return (today + datetime.timedelta(days=days)).isoformat()
    try:
        if _AT_UNTIL_RE.match(v):
            return datetime.datetime.strptime(v, UNTIL_AT_FMT).strftime(UNTIL_AT_FMT)
        return datetime.date.fromisoformat(v).isoformat()
    except ValueError:
        raise ValueError(f"--until {value!r}: use a date (2026-10-30), a UTC time "
                         f"(2026-10-30T14:00Z) or a relative span (24h, 7d, 2w)") from None


def clean_who(on: str) -> str:
    """`wait --on` text (plan 53), whitespace-collapsed. `;` and `:` separate
    the marker's fields, so a name carrying them is refused, as is a blank one."""
    who = " ".join((on or "").split())
    if not who or ";" in who or ":" in who:
        raise ValueError(f"--on {on!r}: name a person or team (no ';' or ':')")
    return who


def wait_step(root: Path, plan_id: int, step: int, until: str | None = None,
              reason: str | None = None, clear: bool = False,
              on: str | None = None) -> dict:
    """Mark checklist step `step` as waiting (plan 46): `- [~] Step N: text
    (waiting until DATE[: reason])`. A waiting step counts as NOT done; the item
    shows lane `waiting` once every other step is ticked, and the step is listed
    as due by orient/next/status from its date. `on` (plan 53) waits on a person
    or team: with no date it is never due or overdue — orient, the digest and
    the dashboard list it as awaiting `on` since today — and with one it is a
    dated wait that also names who. Re-running on a waiting step updates what is
    passed and keeps the rest (date, reason, who; `since` restarts only when who
    changes). `clear` turns it back into an unticked step. A ticked step is
    refused (undo it first). Returns {step, text, until, reason} (+ on, since)."""
    path = _plan_path(root, plan_id)
    reason = " ".join(reason.split()) if reason else None
    if on is not None:
        on = clean_who(on)
    if not clear:
        if not until and not on:
            raise ValueError("wait needs --until <date|24h|7d> or --on <who> (or --clear)")
        until = parse_until(until) if until else None
    out, n, in_fence, found = [], 0, False, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if _is_fence(line):
            in_fence = not in_fence
        sm = None if in_fence or _is_fence(line) else STEP_RE.match(line)
        if sm:
            n += 1
            if n == step:
                text, old = parse_wait_marker(sm.group(3).strip())
                if sm.group(2).lower() == "x":
                    raise ValueError(
                        f"plan {plan_id} step {step} is already checked — undo it "
                        f"first (check --plan {plan_id} --step {step} --undo)")
                was = (old or {}) if sm.group(2) == WAIT_BOX else {}
                if clear:
                    if sm.group(2) != WAIT_BOX:
                        raise ValueError(f"plan {plan_id} step {step} is not waiting")
                    line = f"{sm.group(1)}[ ] {text}"
                    found = {"step": step, "text": text, "until": None, "reason": None}
                else:
                    # re-running keeps what is not passed (plan 46: the reason)
                    until = until or was.get("until")
                    reason = reason if reason is not None else was.get("reason")
                    who = on or was.get("on")
                    since = None
                    if who:
                        since = was.get("since") if who == was.get("on") and \
                            was.get("since") else datetime.date.today().isoformat()
                    line = (f"{sm.group(1)}[{WAIT_BOX}] {text}"
                            f"{wait_marker(until, reason, who, since)}")
                    found = {"step": step, "text": text, "until": until, "reason": reason}
                    if who:
                        found.update(on=who, since=since)
        out.append(line)
    if found is None:
        raise ValueError(f"plan {plan_id} step {step} out of range (1..{n})")
    atomic_write(path, "\n".join(out) + "\n")
    sync(root)
    return found


def _apply_claim(text: str, claim: dict | None) -> str:
    """Return plan `text` with every `claim_*` frontmatter key replaced by `claim`
    (None removes them). Other frontmatter lines and the body are untouched."""
    m = FRONTMATTER_RE.match(text)
    if not m:
        if claim is None:
            return text
        raise ValueError("plan file has no frontmatter block — cannot record a claim")
    keep = [ln for ln in m.group(1).splitlines() if not ln.startswith(CLAIM_PREFIX)]
    if claim:
        keep += [f"{CLAIM_PREFIX}{f}: {claim[f]}" for f in CLAIM_FIELDS + LEASE_FIELDS
                 if claim.get(f)]
    return "---\n" + "\n".join(keep) + "\n---\n" + text[m.end():]


# ---- claim lock + lease (plan 68) -------------------------------------------
# Every claim read-validate-write runs under one exclusive lock in the git common
# dir, shared by every checkout (worktree) of the clone — the rmlib/slots.py lock
# under its own name. Clone-local only: another clone or host is never excluded.
# Re-entrant within a process (bug routing nests set_claim inside its own hold).
_CLAIMS_LOCK_NAME = "roadmap-claims"
_CLAIMS_GUARD = threading.RLock()
_claims_depth: dict[str, int] = {}     # lock file path -> nesting depth


def _git_common_dir(root: Path) -> Path | None:
    """The clone's git common dir (shared by every worktree), or None."""
    try:
        out = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-common-dir"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    common = out.stdout.strip() if out.returncode == 0 else ""
    if not common:
        return None
    d = Path(common)
    return d if d.is_absolute() else (Path(root) / d)


def _claims_lock_path(root: Path) -> Path:
    """The claim lock file: in the git common dir; a temp-dir file keyed by the
    project path outside git. Inside a git checkout whose common dir cannot be
    found, refuse rather than fall back to a lock other worktrees would not share."""
    common = _git_common_dir(root)
    if common is not None:
        return (common / f"{_CLAIMS_LOCK_NAME}.lock").resolve()
    here = Path(root).resolve()
    if any((d / ".git").exists() for d in (here, *here.parents)):
        raise ValueError(f"cannot find the git common dir for {here} (git rev-parse "
                         f"--git-common-dir failed) — refusing to claim without the "
                         f"clone-wide claim lock")
    h = hashlib.md5(str(here).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"{_CLAIMS_LOCK_NAME}-{h}.lock"


@contextlib.contextmanager
def _flock(path: Path):
    with open(path, "a+b") as f:
        try:
            import fcntl
        except ImportError:  # Windows
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            return
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def claims_locked(root: Path):
    """Hold the clone-local claim lock, re-entrant per lock file in this process
    (worktrees of one clone share a file, so nesting across them never deadlocks)."""
    key = str(_claims_lock_path(root))
    with _CLAIMS_GUARD:
        if _claims_depth.get(key):
            _claims_depth[key] += 1
            try:
                yield
            finally:
                _claims_depth[key] -= 1
            return
        with _flock(Path(key)):
            _claims_depth[key] = 1
            try:
                yield
            finally:
                _claims_depth.pop(key, None)


def _claims_lock_depth(root: Path | None = None) -> int:
    """Nesting depth of the claim lock for root (any claim lock when None)."""
    if root is None:
        return max(_claims_depth.values(), default=0)
    return _claims_depth.get(str(_claims_lock_path(root)), 0)


def integration_head(root: Path) -> tuple[str, str] | None:
    """(branch, sha) a claim is taken against: the newest local branch matching
    settings.integrationBranch, else the trunk. None outside git."""
    listed = rmbranches._list_refs(Path(root))
    if not listed:
        return None
    refs = listed[1]
    by = {r["name"]: r for r in refs}
    trunk = rmbranches._pick_trunk(refs, None)
    integ = rmbranches._match_integrations(
        rmbranches.integration_patterns(
            rmbranches._settings(Path(root)).get("integrationBranch")),
        refs, trunk or "")
    if integ:
        name = max(integ, key=lambda n: (rmbranches._when(by[n]["date"]), n))
    elif trunk in by:
        name = trunk
    else:
        return None
    return name, by[name]["sha"]


def _check_expect_rev(root: Path, expect_rev: str) -> str:
    """The integration head sha when it equals `expect_rev`; refuses otherwise."""
    want = (expect_rev or "").strip()
    sha = rmbranches.resolve_commits(root, [want]).get(want) if want else None
    if not sha:
        raise ValueError(f"--expect-rev {want!r} is not a commit in this repository")
    head = integration_head(root)
    if head is None:
        raise ValueError("--expect-rev needs a git repository with a trunk branch")
    name, now = head
    if now != sha:
        raise ValueError(f"{name} moved: now @{now[:7]}, claim expected @{sha[:7]} — "
                         f"revalidate against @{now[:7]} and retry (nothing written)")
    return sha


def _other_checkout_claims(root: Path, path: Path) -> list[dict]:
    """The same plan's claim in every OTHER worktree of this clone (with lease
    fields), so a claim held in one checkout is seen from all of them."""
    try:
        rel = Path(path).resolve().relative_to(Path(root).resolve())
    except (ValueError, OSError):
        return []
    out = []
    for wt in rmslots._worktree_roots(Path(root)):
        other = wt / rel
        try:
            c = read_claim(other, lease=True) if other.exists() else None
        except (OSError, ValueError):
            c = None
        if c:
            out.append(c)
    return out


def _governing_claim(local: dict, others: list[dict], ttl_hours: float) -> dict:
    """The claim whose holder and token decide an update: the most recently
    refreshed claim still held in any checkout, else this checkout's own."""
    held = [c for c in [local, *others] if rmowners.holder(c, ttl_hours)]
    if not held:
        return local
    return max(held, key=lambda c: rmowners.refreshed_at(c))


def _lease_gate(plan_id: int, lease: dict, owner: str | None, token: str | None,
                take: bool, ttl_hours: float) -> tuple[str | None, str | None, bool]:
    """(holder, current token, authorized by token) for an update or clear of
    lease; refuses a token that does not match, or another owner's held claim
    without its token, unless take."""
    held = rmowners.holder(lease, ttl_hours)
    current = lease.get("token")
    by_token = bool(token is not None and current and token.strip() == current)
    if token is not None and not by_token and not take:
        raise ValueError(
            f"#{plan_id}: lease token does not match the current claim"
            + (f" (held by {held})" if held else "")
            + " — it was re-issued or cleared; pass --take to take it over")
    other = None if by_token or held is None or rmowners.same_owner(held, owner) \
        else held
    if other and not take:
        raise ValueError(rmowners.held_message(plan_id, other, lease))
    return held, current, by_token


_KEEP = object()     # _prepare_claim: leave owner/refreshed as they are


def _prepare_claim(root: Path, plan_id: int, stage: str | None = None,
                   verdict: str | None = None, note: str | None = None,
                   branch: str | None = None,
                   landed_sha: str | None = None, owner=_KEEP,
                   take: bool = False, explicit_owner: bool = False,
                   ttl_hours: float | None = None, token: str | None = None,
                   rev: str | None = None) -> tuple[Path, str, dict]:
    """Validate a claim update and return (plan path, new plan text, claim)
    without writing anything — the shared core of set_claim / set_claims, so a
    multi-id claim can validate every item before touching any file.

    `owner` (plan 40): the claimant. A claim held by a different owner (see
    rmlib/owners.py) is refused unless `take`; otherwise the owner is recorded
    and `refreshed` restamped. The default `_KEEP` (claim --landed) neither
    checks nor changes ownership. A new claim needs a stage, or an
    `explicit_owner` (an owner-only claim that holds the item while it builds).

    Lease (plan 68): the claim held in any worktree of the clone governs. A
    `token` matching its lease token authorizes the update whoever runs it (the
    lease keeps its owner and token); a token that does not match is refused
    unless `take`. Without a token the plan-40 owner rule applies. A claim taken
    fresh — no holder, expired, another owner's via --take, or no token yet —
    gets a new token (the old one stops working) and records `rev` (else the
    integration head). Callers hold claims_locked() across prepare + write."""
    if stage is not None:
        stage = stage.strip().lower()
        if stage == "building":
            raise ValueError(
                f"'building' is a derived lane, not a claim stage — an item with a "
                f"branch or (plan N) commits and no claim already shows as building. "
                f"To return to it, drop the claim: roadmap.py claim {plan_id} --clear")
        if stage not in CLAIM_STAGES:
            raise ValueError(f"invalid stage {stage!r} — choose from "
                             f"{', '.join(CLAIM_STAGES)}")
    if verdict is not None:
        verdict = verdict.strip().upper()
        if verdict not in CLAIM_VERDICTS:
            raise ValueError(f"invalid verdict {verdict!r} — choose from "
                             f"{', '.join(CLAIM_VERDICTS)}")
    if branch is not None:
        branch = branch.strip()
        if any(c.isspace() for c in branch):
            raise ValueError(f"invalid branch name {branch!r} (contains whitespace)")
    path = _plan_path(root, plan_id)
    if not path.exists():
        raise ValueError(f"plan file for #{plan_id} is missing ({path.name})")
    done, total = count_progress(path)
    if total and done == total:
        raise ValueError(f"#{plan_id} is done ({done}/{total} steps ticked on trunk) — "
                         f"a done item cannot be claimed")
    claim = read_claim(path, lease=True) or {}
    others = _other_checkout_claims(root, path) if owner is not _KEEP else []
    if ttl_hours is None and owner is not _KEEP:
        ttl_hours = rmowners.claim_ttl_hours(read_config(root))
    # a worker handed a lease held in another worktree may update without --stage
    handed = bool(token) and any(c.get("token") == token.strip()
                                 and rmowners.holder(c, ttl_hours) for c in others)
    if stage is None and not claim and not explicit_owner and not handed:
        raise ValueError(f"#{plan_id} has no claim yet — pass --stage "
                         f"{{{','.join(CLAIM_STAGES)}}} (or --owner NAME to hold it "
                         f"while it builds)")
    if owner is not _KEEP:
        owner = rmowners.clean_owner(owner)
        lease = _governing_claim(claim, others, ttl_hours)
        held, current, by_token = _lease_gate(plan_id, lease, owner, token, take,
                                              ttl_hours)
        if by_token:                    # acting on the lease: it keeps its holder
            owner = rmowners.clean_owner(lease.get("owner"))
        keep = bool(current) and (by_token or (held is not None
                                               and rmowners.same_owner(held, owner)))
        claim["owner"] = owner
        claim["refreshed"] = rmowners.stamp() if owner else None
        if keep:
            claim["token"], claim["rev"] = current, rev or lease.get("rev")
        else:
            head = None if rev else integration_head(root)
            claim["token"] = secrets.token_hex(8)
            claim["rev"] = rev or (head[1] if head else None)
    elif rev:
        claim["rev"] = rev
    if stage is not None:
        claim["stage"] = stage
    if verdict is not None:
        claim["verdict"] = verdict
    if note is not None:
        claim["note"] = " ".join(note.split()) or None
    if branch is not None:
        claim["branch"] = branch or None
    if landed_sha is not None:
        claim["landed_sha"] = landed_sha or None
    if claim.get("stage") != "landed":
        claim["landed_sha"] = None      # a landing sha only means something while landed
    claim["updated"] = datetime.date.today().isoformat()
    text = _apply_claim(path.read_text(encoding="utf-8"), claim)
    return path, text, {f: claim.get(f) for f in CLAIM_FIELDS + LEASE_FIELDS}


def set_claim(root: Path, plan_id: int, stage: str | None = None,
              verdict: str | None = None, note: str | None = None,
              branch: str | None = None, owner: str | None = None,
              take: bool = False, token: str | None = None,
              expect_rev: str | None = None) -> dict:
    """Record (or update in place) an item's in-flight claim: the build-loop stage
    and review verdict git cannot know. Fields not passed keep their prior values;
    `updated` is always restamped. An empty --note/--branch removes that field.
    Refused on a done item — trunk ticks are the only source of done.
    Ownership (plan 40) and leases (plan 68): see set_claims."""
    return set_claims(root, [plan_id], stage=stage, verdict=verdict, note=note,
                      branch=branch, owner=owner, take=take, token=token,
                      expect_rev=expect_rev)[plan_id]


def _unique(ids) -> list[int]:
    return list(dict.fromkeys(int(i) for i in ids))


def set_claims(root: Path, plan_ids, stage: str | None = None,
               verdict: str | None = None, note: str | None = None,
               branch: str | None = None, owner: str | None = None,
               take: bool = False, token: str | None = None,
               expect_rev: str | None = None) -> dict[int, dict]:
    """set_claim for several items with the same options, all-or-nothing: every
    item is validated before any plan file is written, so one bad id (unknown,
    missing plan, done, no claim and no --stage, held by another owner) changes
    none of them.

    Every claim records its owner (plan 40): `owner`, else
    rmowners.default_owner ($ROADMAP_OWNER, git user name, agent name). An item
    held by a different owner is refused unless `take`. An explicit `owner`
    alone may open a claim (owner-only: it holds the item, lane stays derived).

    Plan 68: validation and writes run as one compare-and-set under the
    clone-local claim lock, so two racing claimants never both win. `token`
    (the lease token a claim printed) authorizes an update by anyone;
    `expect_rev` refuses unless the integration head is still that commit."""
    ids = _unique(plan_ids)
    if not ids:
        raise ValueError("claim needs at least one item id")
    explicit = rmowners.clean_owner(owner) is not None
    who = rmowners.clean_owner(owner) if explicit else rmowners.default_owner(root)
    ttl = rmowners.claim_ttl_hours(read_config(root))
    with claims_locked(root):
        rev = _check_expect_rev(root, expect_rev) if expect_rev is not None else None
        prepared = [(pid, *_prepare_claim(root, pid, stage=stage, verdict=verdict,
                                          note=note, branch=branch, owner=who,
                                          take=take, explicit_owner=explicit,
                                          ttl_hours=ttl, token=token, rev=rev))
                    for pid in ids]
        for _, path, text, _ in prepared:
            atomic_write(path, text)
    sync(root)
    return {pid: claim for pid, _, _, claim in prepared}


def claim_landed(root: Path, rev: str, plan_ids=None) -> dict:
    """Move items whose work `rev` (an integration commit or branch) already
    contains to the `landed` stage, recording the resolved commit as
    `claim_landed_sha` — what `check --landed` later tests against trunk.

    Without `plan_ids`: every unfinished item (claimed or discovered) whose
    branch carries unmerged work, at least one `(plan N)` commit for the item,
    and a tip `rev` contains. The tag rule keeps a branch merely cut from the
    integration branch (no work of its own yet) from reading as landed; such
    branches are returned under `untagged` so they can be landed by id.
    With `plan_ids`: exactly those items, all-or-nothing — each must have a
    branch with unmerged work whose tip `rev` contains (tags not required).

    Returns {"sha", "landed": [(id, branch)], "untagged": [(id, branch)]}.
    One status() discovery plus two git calls (resolve, containment)."""
    rev = (rev or "").strip()
    sha = rmbranches.resolve_commits(root, [rev]).get(rev) if rev else None
    if not sha:
        raise ValueError(f"--landed {rev!r} is not a commit in this repository")
    st = status(root)
    rows = {i["id"]: i for i in st["items"]}
    explicit = plan_ids is not None
    ids = _unique(plan_ids) if explicit else list(rows)
    cands: dict[int, dict] = {}
    for pid in ids:
        row = rows.get(pid)
        if row is None:
            raise ValueError(f"no plan with id {pid}")
        b = row.get("branch")
        has_work = row["lane"] != "done" and _branch_has_work(b) and b.get("sha")
        if has_work:
            cands[pid] = b
        elif explicit:
            why = ("is done" if row["lane"] == "done" else
                   "has no branch with unmerged work")
            raise ValueError(f"#{pid} {why} — nothing to land")
    inside = rmbranches.contained(root, sha, [b["sha"] for b in cands.values()])
    if inside is None:
        raise ValueError(f"git could not test which branches {sha[:7]} contains")
    landed, untagged = [], []
    for pid, b in cands.items():
        if b["sha"] not in inside:
            if explicit:
                raise ValueError(f"#{pid}: {b['name']} @{b['sha'][:7]} is not "
                                 f"contained in {sha[:7]} — nothing written")
            continue
        if not explicit and not b.get("taggedCommits"):
            untagged.append((pid, b["name"]))
            continue
        landed.append((pid, b["name"]))
    with claims_locked(root):
        prepared = [_prepare_claim(root, pid, stage="landed", landed_sha=sha)
                    for pid, _ in landed]
        for path, text, _ in prepared:
            atomic_write(path, text)
    if prepared:
        sync(root)
    return {"sha": sha, "landed": landed, "untagged": untagged}


def check_landed(root: Path, evidence: str | None = None,
                 apply: bool = False) -> dict:
    """Tick off items in the `landed` lane whose work trunk now contains.

    An item is ready only when its landing sha (claim_landed_sha, or the
    derived integration tip) is an ancestor of trunk AND, if it still has a
    branch, that branch tip is too — so work added after landing, or a branch
    never merged, can never be ticked. Containment is one `rev-list` call for
    every item. Dry run unless `apply`: then every step of each ready item is
    ticked with evidence naming the sha (check_step, which also clears the
    claim). Returns {"trunk", "ready", "waiting", "ticked", "refused"}; each
    entry is {"id", "displayId", "title", "steps", "sha", "reason"}."""
    st = status(root)
    trunk = st.get("trunk")
    if not trunk:
        raise ValueError("check --landed needs a git repository with a trunk branch")
    rows = [i for i in st["items"] if i["lane"] == "landed"]

    def landing(row: dict) -> str | None:
        claim = row.get("claim") or {}
        if claim.get("stage") == "landed":
            return claim.get("landed_sha")
        return (row.get("branch") or {}).get("landedSha")

    full = rmbranches.resolve_commits(root, [s for s in map(landing, rows) if s])
    tips = [(r.get("branch") or {}).get("sha") for r in rows]
    inside = rmbranches.contained(root, f"refs/heads/{trunk}",
                                  [*filter(None, full.values()), *filter(None, tips)])
    if inside is None:
        raise ValueError(f"git could not test what {trunk} contains — nothing ticked")
    out = {"trunk": trunk, "ready": [], "waiting": [], "ticked": [], "refused": []}
    for row in rows:
        raw = landing(row)
        sha = full.get(raw) if raw else None
        tip = (row.get("branch") or {}).get("sha")
        entry = {"id": row["id"], "displayId": row["displayId"], "title": row["title"],
                 "steps": row["total"], "sha": sha, "reason": ""}
        if not raw:
            entry["reason"] = (f"no landing sha recorded — record it with: roadmap.py "
                               f"claim {row['id']} --landed <sha>")
        elif not sha:
            entry["reason"] = f"landing sha {raw!r} is not a commit in this repository"
        elif sha not in inside:
            entry["reason"] = f"landed @{sha[:7]}, not in {trunk} yet"
        elif tip and tip not in inside:
            entry["reason"] = (f"{row['branch']['name']} @{tip[:7]} has work "
                               f"{trunk} lacks (moved past its landing)")
        if entry["reason"]:
            out["waiting"].append(entry)
            continue
        out["ready"].append(entry)
    if not apply:
        return out
    note = " ".join(evidence.split()) if evidence else ""
    for entry in out["ready"]:
        text = f"landed in {trunk} @{entry['sha'][:7]}"
        try:
            check_step(root, entry["id"], None, all_done=True,
                       evidence=f"{note} · {text}" if note else text)
        except ValueError as exc:      # another gate (e.g. evidence rules) refused it
            out["refused"].append({**entry, "reason": str(exc)})
            continue
        out["ticked"].append({**entry, "reason": text})
    return out


def clear_claim(root: Path, plan_id: int, owner: str | None = None,
                take: bool = False, token: str | None = None) -> bool:
    """Remove an item's claim (its lane reverts to the derived one). Allowed on done
    items. Returns False when there was nothing to clear."""
    return clear_claims(root, [plan_id], owner=owner, take=take, token=token)[plan_id]


def clear_claims(root: Path, plan_ids, owner: str | None = None,
                 take: bool = False, token: str | None = None) -> dict[int, bool]:
    """clear_claim for several items, all-or-nothing: every id must resolve to an
    existing plan file, and none may be held by another owner (plan 40; `take`
    overrides), before any claim is removed. {id: cleared?}.
    Plan 68: same lease rule as set_claims — the claim held in any worktree of
    the clone governs, and its token lets another owner clear it."""
    ids = _unique(plan_ids)
    who = rmowners.clean_owner(owner) or rmowners.default_owner(root)
    ttl = rmowners.claim_ttl_hours(read_config(root))
    with claims_locked(root):           # plan 68: check + remove as one step
        paths = {}
        for pid in ids:
            path = _plan_path(root, pid)
            if not path.exists():
                raise ValueError(f"plan file for #{pid} is missing ({path.name})")
            lease = _governing_claim(read_claim(path, lease=True) or {},
                                     _other_checkout_claims(root, path), ttl)
            _lease_gate(pid, lease, who, token, take, ttl)
            paths[pid] = path
        out = {}
        for pid, path in paths.items():
            text = path.read_text(encoding="utf-8")
            new = _apply_claim(text, None)
            out[pid] = new != text
            if out[pid]:
                atomic_write(path, new)
    if any(out.values()):
        sync(root)
    return out


def _ruling_insert_at(lines: list[str],
                      key: str = RULINGS_SECTION_KEY) -> int | None:
    """Index to insert a new ruling bullet at: just past the last non-blank line
    of the plan's `## ... Rulings` section (or the `##` section whose normalized
    heading is `key`), or None when it has no such section.
    Fenced code is never read as a heading."""
    in_fence, start = False, None
    for i, line in enumerate(lines):
        if _is_fence(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        hm = _HEADING_RE.match(line)
        if not hm:
            continue
        if start is not None and len(hm.group(1)) <= 2:
            end = i
            break
        if start is None and len(hm.group(1)) == 2 \
                and _norm_name(hm.group(2)) == key:
            start = i
    else:
        end = len(lines)
    if start is None:
        return None
    last = start
    for j in range(start + 1, end):
        if lines[j].strip():
            last = j
    return last + 1


def add_ruling(root: Path, plan_id: int, text: str, by: str = "owner",
               approval: bool = False) -> str:
    """Append a dated ruling bullet to the plan body under `## ⚖️ Rulings` (the
    section is created at the end of the file when missing) and return the line.
    Append-only: rulings are never edited or removed from here. Touches only the
    plan file — never the changelog, config, or ROADMAP.md (a ruling is a
    decision record, not progress or a release note)."""
    text = " ".join((text or "").split())
    if not text:
        raise ValueError("ruling text is empty")
    by = " ".join((by or "").split())
    if not by:
        raise ValueError("ruling author (--by) is empty")
    if any(c in by for c in "*(),:[]"):
        raise ValueError(f"invalid ruling author {by!r} — use a plain name "
                         f"(no * ( ) , : [ ])")
    path = _plan_path(root, plan_id)
    if not path.exists():
        raise ValueError(f"plan file for #{plan_id} is missing ({path.name})")
    tags = [datetime.date.today().isoformat(), by] + ([RULING_APPROVAL_TAG]
                                                       if approval else [])
    bullet = f"- **Ruling ({', '.join(tags)}):** {text}"
    lines = path.read_text(encoding="utf-8").splitlines()
    at = _ruling_insert_at(lines)
    if at is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", RULINGS_HEADING, "", bullet]
    else:
        lines.insert(at, bullet)
    atomic_write(path, "\n".join(lines) + "\n")
    return bullet


TEMPLATE_BY_TYPE = {"feature": "feature-plan.md", "chore": "feature-plan.md",
                    "bug": "bug-investigation.md", "refactor": "refactor-debt.md"}


def _refuse_status_note(item: dict, note: str, force: bool) -> None:
    """Refuse (ValueError) a note that would render PUBLIC but is structurally a
    status/progress dump. `item` may be a candidate dict (new item / new note applied) —
    audience is judged with the candidate note so auto-demoted items pass through
    untouched (they render internal anyway)."""
    if force or not note or item_audience(item) != "public":
        return
    tells = status_tells(note)
    if tells:
        raise ValueError(
            f"note refused — this reads like a status/progress dump, not a release note "
            f"({', '.join(tells)}). CHANGELOG.md is pasted into the App Store \"What's New\": "
            f"write ONE plain sentence of user benefit — no dates, step numbers, version "
            f"refs, file paths, issue refs, or ALL-CAPS status words. Progress notes belong "
            f"in the plan file, not the changelog. Alternatively mark the item internal "
            f"(roadmap audience --plan {item.get('id', '<id>')} --to internal) or re-run "
            f"with --force if this text really should ship to end users.")


def _refuse_unclassified_note(item: dict, note: str, force: bool) -> None:
    """Refuse (ValueError) saving a note on an item with no explicit audience. Fail-closed
    defaults mean the text would silently land internal-only — force the classification
    decision at the moment the text is written instead."""
    if force or not note or item.get("audience") in ("public", "internal"):
        return
    pid = item.get("id", "<id>")
    raise ValueError(
        f"note refused — #{pid} has no explicit audience, so this text would silently land "
        f"in the internal changelog only. Decide where it ships first: run "
        f"roadmap audience --plan {pid} --to public|internal, then "
        f"set the note. --force keeps it unclassified (renders internal-only).")


def _refuse_public_note_demote_tells(item: dict, note: str, force: bool,
                                     allow: list[str] | None = None) -> None:
    """Refuse (ValueError) a note that would render PUBLIC while the note/title trips a
    high-confidence demote tell — wrong-audience text must not ship to end users."""
    if force or not note or item_audience(item) != "public":
        return
    tells = demote_tells(f"{note} {item.get('title', '')}", allow)
    if tells:
        raise ValueError(
            f"note refused — this reads like wrong-audience work ({', '.join(tells)}). "
            f"CHANGELOG.md is pasted into the App Store \"What's New\" and ships to end "
            f"users; admin/compliance/security-disclosure/dev-surface text belongs in the "
            f"internal changelog. Rephrase in plain benefit language, mark the item internal "
            f"(roadmap audience --plan {item.get('id', '<id>')} --to internal), or re-run "
            f"with --force if this text really should ship.")


def _refuse_public_demote_tells(item: dict, force: bool,
                                allow: list[str] | None = None) -> None:
    """Refuse (ValueError) EXPLICITLY setting audience=public on an item whose note/title
    trips a high-confidence demote tell (admin/compliance/plumbing/dev-surface)."""
    if force:
        return
    tells = demote_tells(f"{item.get('note', '')} {item.get('title', '')}", allow)
    if tells:
        raise ValueError(
            f"public audience refused — this item reads like wrong-audience work "
            f"({', '.join(tells)}). CHANGELOG.md is pasted into the App Store \"What's New\" "
            f"and ships to end users; admin/compliance/dev-surface work belongs in the "
            f"internal changelog. Keep it internal, or re-run with --force if it genuinely "
            f"is user-facing.")


def new_item(root: Path, type_: str, title: str, version: str | None = None,
             note: str = "", audience: str | None = None, force: bool = False) -> Path:
    if type_ not in TEMPLATE_BY_TYPE:
        raise ValueError(f"unknown type {type_!r}; choose from {sorted(TEMPLATE_BY_TYPE)}")
    cfg = read_config(root)
    item_id = cfg["nextId"]
    candidate = {"id": item_id, "title": title, "type": type_,
                 "note": note, "audience": audience}
    _refuse_unclassified_note(candidate, note, force)
    _refuse_status_note(candidate, note, force)
    allow = changelog_rules(cfg)["allow"]
    _refuse_public_note_demote_tells(candidate, note, force, allow)
    if audience == "public":
        _refuse_public_demote_tells({"title": title, "note": note}, force, allow)
    version = _norm_version(version or cfg["currentVersion"])
    slug = slugify(title)
    if not slug:
        raise ValueError(f"title {title!r} produces an empty slug; use alphanumeric characters")
    fname = f"plans/{item_id:03d}-{slug}.md"
    path = roadmap_dir(root) / fname
    atomic_write(path, _render_template(
        TEMPLATE_BY_TYPE[type_], ID=item_id, TITLE=title, TYPE=type_,
        VERSION=version, DATE=datetime.date.today().isoformat()))
    cfg["nextId"] += 1
    item = {"id": item_id, "slug": slug, "title": title,
            "type": type_, "version": version, "file": fname}
    if note:
        item["note"] = note            # user-facing changelog line (optional)
    if audience in ("public", "internal"):
        item["audience"] = audience    # else falls back to DEFAULT_AUDIENCE by type
    cfg["items"].append(item)
    write_config(root, cfg)
    sync(root)
    if _version_key(version) > _version_key(cfg["currentVersion"]):
        release_gate(root, target=version)
    return path


def set_note(root: Path, plan_id: int, text: str, force: bool = False) -> None:
    """Set an item's user-facing changelog note, then re-render. A note that would render
    PUBLIC but is structurally a status dump (dates, step/version refs, paths, shouted
    status words) is REFUSED unless --force; softer internal wording only warns."""
    cfg = read_config(root)
    for item in cfg["items"]:
        if item["id"] == plan_id:
            candidate = {**item, "note": text}
            _refuse_unclassified_note(candidate, text, force)
            _refuse_status_note(candidate, text, force)
            _refuse_public_note_demote_tells(candidate, text, force,
                                             changelog_rules(cfg)["allow"])
            item["note"] = text
            write_config(root, cfg)
            if item_audience(item) == "public":
                tells = lint_note(text, **changelog_rules(cfg))
                if tells:
                    print(f"warning: #{plan_id} note reads internal ({', '.join(tells)}); "
                          f"CHANGELOG.md is user-facing. Rephrase in plain benefit language, "
                          f"or mark it internal: roadmap audience --plan {plan_id} --to internal",
                          file=sys.stderr)
            sync(root)
            return
    raise ValueError(f"no plan with id {plan_id}")


def set_release_summary(root: Path, version: str, text: str | None = None,
                        clear: bool = False, force: bool = False) -> None:
    """Set (or clear) a version's public release-notes blurb. When a version has a blurb,
    the PUBLIC changelog renders it INSTEAD of per-item bullets — the blurb is the App
    Store "What's New" text; per-item detail stays in CHANGELOG.internal.md. Same
    status-dump gate as item notes (--force overrides); softer wording only warns."""
    version = _norm_version(version)
    cfg = read_config(root)
    summaries = cfg.setdefault("releaseNotes", {})
    if clear:
        summaries.pop(version, None)
        write_config(root, cfg)
        sync(root)
        return
    if text is None:
        raise ValueError("pass --text (or --clear to remove the summary)")
    known = {i["version"] for i in cfg["items"]}
    if version not in known and version not in summaries:
        raise ValueError(f"no items target version {version} "
                         f"(known: {', '.join(sorted(known, key=_version_key))})")
    if not force:
        tells = status_tells(text)
        if tells:
            raise ValueError(
                f"summary refused — reads like a status/progress dump, not release notes "
                f"({', '.join(tells)}). The blurb ships verbatim to end users: keep it a "
                f"short, warm 'What's New' — no dates, step numbers, version refs, paths, "
                f"issue refs, or ALL-CAPS status words (the version header is added for "
                f"you). Re-run with --force if the text really should ship as-is.")
    summaries[version] = text.strip()
    write_config(root, cfg)
    tells = lint_note(text, **changelog_rules(cfg))
    if tells:
        print(f"warning: v{version} summary has internal-sounding wording "
              f"({', '.join(tells)}); it ships verbatim to end users — consider rephrasing.",
              file=sys.stderr)
    sync(root)


def set_audience(root: Path, plan_id: int, audience: str, force: bool = False) -> None:
    """Set an item's changelog audience ('public' | 'internal'), then re-render both files."""
    if audience not in ("public", "internal"):
        raise ValueError("audience must be 'public' or 'internal'")
    cfg = read_config(root)
    for item in cfg["items"]:
        if item["id"] == plan_id:
            if audience == "public":
                _refuse_public_demote_tells(item, force, changelog_rules(cfg)["allow"])
            item["audience"] = audience
            write_config(root, cfg)
            sync(root)
            return
    raise ValueError(f"no plan with id {plan_id}")


def set_depends(root: Path, plan_id: int, on: list[int], clear: bool = False) -> None:
    """Set (or clear) an item's `dependsOn` list. Consumed by `next` (skips blocked),
    `build` (warns), /roadmap-reevaluate, and retargeted by merge/remove."""
    cfg = read_config(root)
    by_id = {i["id"]: i for i in cfg["items"]}
    if plan_id not in by_id:
        raise ValueError(f"no plan with id {plan_id}")
    if clear:
        by_id[plan_id].pop("dependsOn", None)
        write_config(root, cfg)
        return
    if plan_id in on:
        raise ValueError(f"plan #{plan_id} cannot depend on itself")
    for d in on:
        if d not in by_id:
            raise ValueError(f"no plan with id {d}")
    # Reject trivial cycles (self already handled; A→B→A via one hop of existing edges)
    for d in on:
        if plan_id in (by_id[d].get("dependsOn") or []):
            raise ValueError(f"dependency cycle: #{plan_id} ↔ #{d}")
    by_id[plan_id]["dependsOn"] = list(dict.fromkeys(on))
    write_config(root, cfg)


def remove_item(root: Path, plan_id: int) -> None:
    """Remove a tracked item: archive its plan file, drop it from the registry, clear any
    dependency that pointed at it, and demote it to the Idea Incubator. Reversible."""
    cfg = read_config(root)
    by_id = {i["id"]: i for i in cfg["items"]}
    if plan_id not in by_id:
        raise ValueError(f"no plan with id {plan_id}")
    item = by_id[plan_id]
    dependents = [i["id"] for i in cfg["items"] if plan_id in (i.get("dependsOn") or [])]
    if dependents:
        print(f"Warning: #{dependents} depended on #{plan_id}; clearing that link.",
              file=sys.stderr)
    src = roadmap_dir(root) / item["file"]
    archived = None
    if src.exists():
        dest = roadmap_dir(root) / "archive" / Path(item["file"]).name
        atomic_write(dest, src.read_text(encoding="utf-8"))
        src.unlink()
        archived = str(dest.relative_to(root))
    cfg["items"] = [i for i in cfg["items"] if i["id"] != plan_id]
    for i in cfg["items"]:
        deps = i.get("dependsOn")
        if deps and plan_id in deps:
            new = [d for d in deps if d != plan_id]
            if new:
                i["dependsOn"] = new
            else:
                i.pop("dependsOn", None)
    write_config(root, cfg)
    _incubator_stub(root, plan_id, item["title"], archived)
    sync(root)


def retarget(root: Path, to: str, from_versions: list[str] | None = None,
             plan_ids: list[int] | None = None, split: bool = False) -> list[dict]:
    """Re-stamp existing items onto version `to`. Select either by source versions
    (`from_versions`) or by item ids (`plan_ids`) — exactly one. Used to consolidate work
    spread across versions (e.g. fold v1.0.0–v1.6.0 into a single v1.0.0 on a release branch).
    Leaves currentVersion untouched; the git branch is the caller's workflow.

    `split` (plan 46, ids only): instead of moving the item, keep its ticked steps
    where they are — the item completes in its own version — and move every open
    step (waiting ones included) into a new linked follow-up item in `to`.
    Returns the follow-up items created (empty for a plain retarget)."""
    if bool(from_versions) == bool(plan_ids):
        raise ValueError("pass exactly one of from_versions / plan_ids")
    to = _norm_version(to)
    if split:
        return _split_retarget(root, to, from_versions, plan_ids)
    cfg = read_config(root)
    by_id = {i["id"]: i for i in cfg["items"]}
    if plan_ids:
        for pid in plan_ids:
            if pid not in by_id:
                raise ValueError(f"no plan with id {pid}")
        selected = [by_id[pid] for pid in plan_ids]
    else:
        wanted = {_norm_version(v) for v in from_versions}
        present = {i["version"] for i in cfg["items"]}
        for v in wanted - present:
            print(f"Warning: no items in version {v}; skipping.", file=sys.stderr)
        selected = [i for i in cfg["items"] if i["version"] in wanted]
    if not selected:
        raise ValueError("retarget selected no items")
    for item in selected:
        item["version"] = to
        path = roadmap_dir(root) / item["file"]
        if path.exists():
            _set_frontmatter(path, "version", to)
    write_config(root, cfg)
    sync(root)
    return []


def _split_retarget(root: Path, to: str, from_versions: list[str] | None,
                    plan_ids: list[int] | None) -> list[dict]:
    if from_versions:
        raise ValueError("--split works on item ids (--plan), not --from versions")
    by_id = {i["id"]: i for i in read_config(root)["items"]}
    plans = []
    for pid in dict.fromkeys(plan_ids):       # validate all before writing any
        if pid not in by_id:
            raise ValueError(f"no plan with id {pid}")
        path = roadmap_dir(root) / by_id[pid]["file"]
        steps = parse_plan(path)["steps"] if path.exists() else []
        open_ = [n for n, (done, _) in enumerate(steps, 1) if not done]
        if not open_:
            raise ValueError(f"#{pid} has no open steps — nothing to split off")
        if len(open_) == len(steps):
            raise ValueError(f"#{pid} has no ticked steps — nothing would stay in "
                             f"v{by_id[pid]['version']}; use a plain retarget")
        plans.append((pid, open_))
    made = []
    for pid, open_ in plans:
        made.append(create_follow_up(
            root, pid, open_, to,
            why=(f"#{pid} was split by `retarget --split`: its ticked steps complete "
                 f"it in v{by_id[pid]['version']}, the open ones moved here"),
            suffix="remaining steps"))
    sync(root)
    return made


def reorder(root: Path, version: str, ids: list[int]) -> None:
    """Set explicit display/build order for items within a version."""
    version = _norm_version(version)
    cfg = read_config(root)
    in_version = {i["id"] for i in cfg["items"] if i["version"] == version}
    stray = [i for i in ids if i not in in_version]
    if stray:
        raise ValueError(f"id(s) {stray} are not in version {version}")
    pos = {iid: n for n, iid in enumerate(ids)}
    for item in cfg["items"]:
        if item["id"] in pos:
            item["order"] = pos[item["id"]]
    write_config(root, cfg)
    sync(root)


def merge_items(root: Path, keep_id: int, source_ids: list[int]) -> None:
    """Combine `source_ids` into `keep_id`: append their checklist steps to the keeper's
    plan, delete the source plans, drop them from the registry, and retarget any
    dependency that pointed at a source to the keeper. Used to dedupe/consolidate."""
    if keep_id in source_ids:
        raise ValueError(f"keeper #{keep_id} cannot be in the sources")
    if len(set(source_ids)) != len(source_ids):
        raise ValueError("duplicate source ids")
    cfg = read_config(root)
    by_id = {i["id"]: i for i in cfg["items"]}
    for iid in [keep_id, *source_ids]:
        if iid not in by_id:
            raise ValueError(f"no plan with id {iid}")
    keep_path = roadmap_dir(root) / by_id[keep_id]["file"]
    appended = []
    for sid in source_ids:
        src = by_id[sid]
        sp = roadmap_dir(root) / src["file"]
        if sp.exists():
            plan = parse_plan(sp)
            waits = plan.get("waiting") or {}
            appended.append(f"\n## Merged from #{sid} {src['title']}\n")
            appended += [
                f"- [{WAIT_BOX}] {txt}{wait_marker(**waits[n])}"
                if n in waits else f"- [{'x' if done else ' '}] {txt}"
                for n, (done, txt) in enumerate(plan["steps"], 1)]
            sp.unlink()
    if appended:
        atomic_write(keep_path, keep_path.read_text(encoding="utf-8").rstrip()
                     + "\n" + "\n".join(appended) + "\n")
    drop = set(source_ids)
    cfg["items"] = [i for i in cfg["items"] if i["id"] not in drop]
    for item in cfg["items"]:                       # retarget dependencies to the keeper
        deps = item.get("dependsOn")
        if deps:
            new = [keep_id if d in drop else d for d in deps]
            new = [d for d in dict.fromkeys(new) if d != item["id"]]
            if new:
                item["dependsOn"] = new
            else:
                item.pop("dependsOn", None)
    write_config(root, cfg)
    sync(root)


# ---- follow-up items (plan 46) ------------------------------------------------
# A follow-up item carries steps split off an item — waiting steps when a version
# ships `release --with-waiting`, or every open step on `retarget --split` — so
# the original completes in its version and only the leftover work moves. Linked
# both ways: config `followUpOf` / `followUps` (+ `follow_up_of` / `follow_ups`
# frontmatter), and each moved step leaves a `↪ Moved to follow-up #N` line.
_EVIDENCE_LINE_RE = re.compile(r"^\s*>\s*evidence:")
_STEP_NO_RE = re.compile(r"^Step\s+\d+\s*:", re.IGNORECASE)


def _put_frontmatter(text: str, key: str, value: str) -> str:
    """`text` with frontmatter `key` set to `value` (replaced, else appended)."""
    m = FRONTMATTER_RE.match(text)
    if not m:
        return text
    lines = [ln for ln in m.group(1).splitlines()
             if ln.partition(":")[0].strip() != key]
    return "---\n" + "\n".join([*lines, f"{key}: {value}"]) + "\n---\n" + text[m.end():]


def _follow_up_body(item_id: int, title: str, type_: str, version: str, src: dict,
                    why: str, steps: list[str]) -> str:
    src_link = f"[plan]({Path(src['file']).name})"
    lines = [
        "---", f"id: {item_id}", f"title: {title}", f"type: {type_}",
        f"version: {version}", "status: planned",
        f"created: {datetime.date.today().isoformat()}", f"follow_up_of: {src['id']}",
        "---", "", f"# Plan {item_id}: {title}",
        f"> Type: {type_} · Target: v{version} · Follow-up of #{src['id']}", "",
        "## 🎯 Target Scope & Boundaries",
        f"- **Core objective:** {why}. Finish the step(s) carried over from "
        f"#{src['id']} {src['title']} ({src_link}); that plan's spec defines them.",
    ]
    if type_ == "bug":               # keep the bug template gate satisfied
        lines += [f"- **Observed:** carried over from #{src['id']} — see its {src_link}.",
                  "", "## 🩺 Root Cause",
                  f"- **Culprit:** identified in #{src['id']} — see its {src_link}."]
    lines += [
        "- **Out of scope:** anything #" + str(src["id"]) + " already shipped.", "",
        "## ✅ Acceptance",
        f"- **Passes when:** every step below is verified as #{src['id']}'s plan "
        f"specifies.",
        "- **Fails if:** a step is ticked before its verification actually ran.", "",
        "## 🚶 Step-by-Step Checklist", *steps]
    return "\n".join(lines) + "\n"


def create_follow_up(root: Path, plan_id: int, steps: list[int], version: str,
                     why: str, suffix: str) -> dict:
    """Move checklist `steps` (1-based) of item `plan_id` into a new follow-up
    item `Follow-up: <title> — <suffix>` in `version`. Each moved step (with its
    evidence lines, waiting marker kept) is renumbered in the new plan; the
    original keeps a `↪ Moved to follow-up #N` line in its place. Writes both
    plans and the config; the caller syncs. Returns the new config item."""
    cfg = read_config(root)
    by_id = {i["id"]: i for i in cfg["items"]}
    if plan_id not in by_id:
        raise ValueError(f"no plan with id {plan_id}")
    src = by_id[plan_id]
    src_path = roadmap_dir(root) / src["file"]
    wanted = set(steps)
    if not wanted:
        raise ValueError("no steps to move into a follow-up")
    version = _norm_version(version)
    new_id = cfg["nextId"]
    title = f"Follow-up: {src['title']} — {suffix}"
    slug = slugify(title)
    fname = f"plans/{new_id:03d}-{slug}.md"
    out, moved, n, in_fence, carrying = [], [], 0, False, False
    for line in src_path.read_text(encoding="utf-8").splitlines():
        if _is_fence(line):
            in_fence = not in_fence
        sm = None if in_fence or _is_fence(line) else STEP_RE.match(line)
        if sm:
            n += 1
            carrying = n in wanted
            if carrying:
                if sm.group(2).lower() == "x":
                    raise ValueError(f"plan {plan_id} step {n} is checked — only open "
                                     f"steps move to a follow-up")
                body = sm.group(3).strip()
                plain = split_wait_marker(body)[0] if sm.group(2) == WAIT_BOX else body
                k = len([m for m in moved if STEP_RE.match(m)]) + 1
                numbered = _STEP_NO_RE.sub(f"Step {k}:", body, count=1) \
                    if _STEP_NO_RE.match(body) else f"Step {k}: {body}"
                moved.append(f"- [{sm.group(2)}] {numbered}")
                out.append(f"{sm.group(1)}↪ Moved to follow-up #{new_id} "
                           f"(v{version}): {plain}")
                continue
        elif carrying and _EVIDENCE_LINE_RE.match(line):
            moved.append(line)
            continue
        elif carrying and line.strip():
            carrying = False
        out.append(line)
    missing = sorted(wanted - set(range(1, n + 1)))
    if missing:
        raise ValueError(f"plan {plan_id} has no step(s) {missing} (1..{n})")
    src_text = "\n".join(out) + "\n"
    left = [m.group(2) for m in map(STEP_RE.match, out) if m]
    if left and all(b.lower() == "x" for b in left):
        src_text = _apply_claim(src_text, None)   # original is done: claim ends
    follow_ups = [*(src.get("followUps") or []), new_id]
    src_text = _put_frontmatter(src_text, "follow_ups",
                                ", ".join(str(x) for x in follow_ups))
    atomic_write(roadmap_dir(root) / fname, _follow_up_body(
        new_id, title, src["type"], version, src, why, moved))
    atomic_write(src_path, src_text)
    src["followUps"] = follow_ups
    item = {"id": new_id, "slug": slug, "title": title, "type": src["type"],
            "version": version, "file": fname, "followUpOf": plan_id}
    cfg["items"].append(item)
    cfg["nextId"] = new_id + 1
    write_config(root, cfg)
    return item


def _incomplete_items(root: Path, version: str) -> list[dict]:
    out = []
    for item in read_config(root)["items"]:
        if item["version"] == version:
            p = roadmap_dir(root) / item["file"]
            done, total = count_progress(p) if p.exists() else (0, 0)
            if not (total > 0 and done == total):
                out.append(item)
    return out


def backfill_changelog(root: Path) -> None:
    """For each version lacking a recorded date, adopt its matching git tag's commit date
    (git tag v<ver>). Versions without a tag stay undated. Then re-sync to re-render."""
    cfg = read_config(root)
    version_dates = cfg.setdefault("versionDates", {})
    changed = False
    for version in {i["version"] for i in cfg["items"]}:
        if version in version_dates:
            continue
        out = subprocess.run(["git", "log", "-1", "--format=%cs", f"v{version}"],
                             cwd=str(root), capture_output=True, text=True)
        if out.returncode == 0 and out.stdout.strip():
            version_dates[version] = out.stdout.strip()
            changed = True
    if changed:
        write_config(root, cfg)
    sync(root)


def _own_source_version_file(root: Path) -> Path | None:
    """The skill's own VERSION file, but only when `root` is the repo that CONTAINS
    the running scripts (i.e. we are releasing the roadmap skill's own source).

    Only the exact source layout `<root>/skills/roadmap` counts — an installed copy
    under `<root>/.claude/skills/roadmap` (what install.sh creates inside a consumer
    project) is inside `root` but must never be written. Symlinks resolve first, so
    a linked CLI or linked skill dir in a foreign project also gets nothing."""
    skill = Path(__file__).resolve().parent.parent.parent   # skills/roadmap/
    if skill != root.resolve() / "skills" / "roadmap":
        return None
    if not (skill / "VERSION").exists():
        return None
    return skill / "VERSION"


def _waiting_only(root: Path, items: list[dict]) -> tuple[list, list]:
    """Split incomplete `items` into (waiting-only, other). Waiting-only: at least
    one step ticked and every open step is a waiting step (plan 46) — the work
    shipped, only time-gated verification is left. Entries are (item, open step
    numbers, {step: waiting info})."""
    waiting, other = [], []
    for item in items:
        path = roadmap_dir(root) / item["file"]
        plan = parse_plan(path) if path.exists() else {"steps": [], "waiting": {}}
        waits = plan.get("waiting") or {}
        open_ = [n for n, (done, _) in enumerate(plan["steps"], 1) if not done]
        if open_ and len(open_) < len(plan["steps"]) and all(n in waits for n in open_):
            waiting.append((item, open_, waits))
        else:
            other.append(item)
    return waiting, other


def _wait_desc(item: dict, open_: list[int], waits: dict) -> str:
    def one(n: int) -> str:
        w = waits[n]
        bits = ([f"waiting until {w['until']}"] if w.get("until") else []) + \
            ([f"awaiting {w['on']}"] if w.get("on") else [])          # plan 53
        if not bits:
            return f"#{item['id']} step {n}"
        return (f"#{item['id']} step {n} ({', '.join(bits)}"
                + (f": {w['reason']}" if w.get("reason") else "") + ")")
    return ", ".join(one(n) for n in open_)


def release(root: Path, version: str, tag: bool = False, force: bool = False,
            with_waiting: bool = False) -> list[dict]:
    """Cut the current version and make `version` current. `with_waiting` (plan
    46): items whose only open steps are waiting steps ship as complete — each
    one's waiting steps move into a linked follow-up item in `version`. Returns
    the follow-up items created."""
    version = _norm_version(version)
    cfg = read_config(root)
    outgoing = cfg["currentVersion"]
    incomplete = _incomplete_items(root, outgoing)
    waiting, other = _waiting_only(root, incomplete)
    hint = ""
    if waiting:
        hint = (f" Waiting steps: {'; '.join(_wait_desc(*w) for w in waiting)} — ship "
                f"them as follow-ups in v{version} with --with-waiting.")
    if other and not force:
        names = ", ".join(f"#{i['id']} {i['title']}" for i in other)
        raise ValueError(
            f"v{outgoing} still has incomplete items: {names}. "
            f"Finish them (see /roadmap-review) or pass --force.{hint}")
    if waiting and not with_waiting and not force:
        raise ValueError(
            f"v{outgoing} is done except for waiting steps: "
            f"{'; '.join(_wait_desc(*w) for w in waiting)}. Release with --with-waiting "
            f"to ship those items now and move each waiting step into a follow-up "
            f"item in v{version}, or verify and check them first.")
    made = []
    if with_waiting:
        for item, open_, waits in waiting:
            reason = next((waits[n]["reason"] for n in open_ if waits[n].get("reason")),
                          None)
            who = next((waits[n]["on"] for n in open_ if waits[n].get("on")), None)
            fu = create_follow_up(
                root, item["id"], open_, version,
                why=(f"v{outgoing} shipped #{item['id']} with these step(s) still "
                     f"waiting on time-gated verification"
                     + (f" or on {who}" if who else "")),       # plan 53: --on waits
                suffix=f"verify after {reason or 'wait'}" if reason or not who
                else f"awaiting {who}")
            made.append(fu)
            print(f"#{item['id']}: shipped in v{outgoing}; "
                  f"{_wait_desc(item, open_, waits)} → follow-up #{fu['id']} in v{version}")
        if made:
            sync(root)              # originals are complete now: date the version
            cfg = read_config(root)
    cfg["currentVersion"] = version
    write_config(root, cfg)
    sync(root)
    vf = _own_source_version_file(root)
    if vf:                                  # releasing the roadmap skill's own repo
        atomic_write(vf, f"{outgoing}\n")
        print(f"skill source: {vf.relative_to(root.resolve())} set to {outgoing} "
              f"(the version just cut)")
    if tag or cfg["settings"].get("gitTagOnRelease"):
        result = subprocess.run(["git", "tag", f"v{version}"], cwd=str(root), check=False)
        if result.returncode != 0:
            print(f"Warning: 'git tag v{version}' failed (exit {result.returncode}); "
                  "version recorded in config but not tagged.", file=sys.stderr)
    return made


def promote_idea(root: Path, *, match: str | None = None, index: int | None = None,
                 type_: str | None = None, version: str | None = None,
                 note: str = "", audience: str | None = None,
                 force: bool = False) -> Path:
    """Lift one Idea Incubator bullet into a tracked plan item and remove that bullet.

    Select by 1-based --index or by --match substring against the bullet title.
    Exactly one selector required when multiple bullets exist; a single bullet can be
    promoted with no selector. With no `type_`, a bullet that reads like a bug
    report (incubator.bug_tells, plan 47) becomes a `bug` item, else a `feature`.
    """
    if match and index is not None:
        raise ValueError("pass only one of --match / --index")
    _strip_incubator_placeholder(root)
    bullets = list_incubator_bullets(root)
    if not bullets:
        raise ValueError("Idea Incubator is empty — nothing to promote")
    chosen = None
    if index is not None:
        if index < 1 or index > len(bullets):
            raise ValueError(f"--index {index} out of range (1..{len(bullets)})")
        chosen = bullets[index - 1]
    elif match:
        hits = [b for b in bullets if match.lower() in b["title"].lower()
                or match.lower() in b["body"].lower()]
        if not hits:
            raise ValueError(f"no incubator bullet matches {match!r}")
        if len(hits) > 1:
            raise ValueError(
                f"{len(hits)} bullets match {match!r}; use a tighter --match or --index")
        chosen = hits[0]
    elif len(bullets) == 1:
        chosen = bullets[0]
    else:
        listing = "\n".join(f"  {i}. {b['title']}" for i, b in enumerate(bullets, 1))
        raise ValueError(
            f"multiple incubator bullets — pass --index N or --match TEXT:\n{listing}")

    title = chosen["title"]
    if type_ is None:
        type_ = "bug" if bug_tells(title) else "feature"
    path = new_item(root, type_, title, version=version, note=note, audience=audience,
                    force=force)

    # The bullet's notes file (from `idea --body`) is the plan's spec — link it from the
    # plan header instead of dragging the link text through the title/slug/filename.
    link = MD_LINK_RE.search(chosen["body"])
    if link:
        rel = os.path.relpath(root / link.group(1), path.parent)
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        for i, ln in enumerate(lines):
            if ln.startswith("> Type: "):
                lines.insert(i + 1, f"> Spec: [notes]({rel})\n")
                break
        atomic_write(path, "".join(lines))

    # Remove only the chosen bullet from the incubator (free-form region).
    rm = incubator_file(root)
    text = rm.read_text(encoding="utf-8")
    new_lines, removed = [], False
    target = chosen["line"].rstrip("\n")
    for line in text.splitlines(keepends=True):
        if not removed and line.rstrip("\n") == target:
            removed = True
            continue
        if not removed and chosen["body"] in line and INCUBATOR_BULLET_RE.match(
                line.rstrip("\n")):
            removed = True
            continue
        new_lines.append(line)
    atomic_write(rm, "".join(new_lines))
    return path


# ---- bug routing (plan 47) ------------------------------------------------------
def _upsert_meta(text: str, key: str, value: str) -> str:
    """Plan `text` with frontmatter `key: value` set (replaced, else appended)."""
    m = FRONTMATTER_RE.match(text)
    if not m:
        raise ValueError("plan file has no frontmatter block")
    lines = [ln for ln in m.group(1).splitlines()
             if ln.partition(":")[0].strip() != key]
    return "---\n" + "\n".join(lines + [f"{key}: {value}"]) + "\n---\n" + text[m.end():]


def _append_fix_step(text: str, title: str, target: str, observed: str) -> tuple[str, int]:
    """Plan `text` with an unchecked `Step N: Fix: <title> -> target: <target>` after
    its last checklist step (and that step's evidence/continuation lines), plus a
    dated bullet under `## 🐞 Found during build` (created at the end when
    missing). Returns (new text, N)."""
    lines = text.splitlines()
    last, n, in_fence = None, 0, False
    for i, line in enumerate(lines):
        if _is_fence(line):
            in_fence = not in_fence
            continue
        if not in_fence and STEP_RE.match(line):
            last, n = i, n + 1
    n += 1
    if last is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", "## 🛠️ Checklist", f"- [ ] Step {n}: Fix: {title} -> target: {target}"]
    else:
        indent = len(lines[last]) - len(lines[last].lstrip())
        at = last + 1
        while at < len(lines) and lines[at].strip() \
                and len(lines[at]) - len(lines[at].lstrip()) > indent \
                and not STEP_RE.match(lines[at]):
            at += 1
        prefix = STEP_RE.match(lines[last]).group(1).lstrip()   # top level, same marker
        lines.insert(at, f"{prefix}[ ] Step {n}: Fix: {title} -> target: {target}")
    bullet = f"- Step {n}: {title} ({datetime.date.today().isoformat()})"
    if observed:
        bullet += f" — observed: {observed}"
    at = _ruling_insert_at(lines, FOUND_SECTION_KEY)
    if at is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", FOUND_HEADING, "", bullet]
    else:
        lines.insert(at, bullet)
    return "\n".join(lines) + "\n", n


def file_bug(root: Path, title: str, found_in: int | None = None,
             observed: str | None = None, version: str | None = None,
             target: str | None = None, owner: str | None = None,
             take: bool = False) -> dict:
    """Route a bug by where it lives (plan 47) — never into the Idea Incubator.

    In-flight origin (`found_in` not done, with a branch or claim — or trunk-active,
    some steps ticked): append `Step N: Fix: <title>` to its plan, note it under
    `## 🐞 Found during build`, and set its claim stage to `fixing` (verdict and
    other claim fields kept). A not-yet-started origin gets the step but no claim.
    No new item either way.
    Shipped origin (done) or no `found_in`: a new `bug` item through new_item (bug
    template, id, config, ROADMAP.md row) in `version` or the current one, with
    Observed pre-filled and `foundIn` / `bugsFound` frontmatter linking both plans.

    Returns {"route": "fix-step"|"new-item", "id", "path", ...}."""
    title = " ".join((title or "").split())
    if not title:
        raise ValueError("bug title must not be empty")
    observed = " ".join((observed or "").split())
    target = " ".join((target or "").split()) or "TBD"
    origin = None
    if found_in is not None:
        origin = next((i for i in status(root)["items"] if i["id"] == found_in), None)
        if origin is None:
            raise ValueError(f"no item #{found_in} (--found-in)")
        path = roadmap_dir(root) / origin["file"]
        if not path.exists():
            raise ValueError(f"plan file for #{found_in} is missing ({path.name})")
    if origin is not None and origin["lane"] != "done":
        claimed = is_in_flight(origin) or origin["status"] == "active"
        with claims_locked(root):       # plan 68: read, check and write as one step
            text, n = _append_fix_step(path.read_text(encoding="utf-8"), title,
                                       target, observed)
            if claimed:
                # bug 51: run the hold check before any write (set_claim re-checks)
                explicit = rmowners.clean_owner(owner) is not None
                who = (rmowners.clean_owner(owner) if explicit
                       else rmowners.default_owner(root))
                _prepare_claim(root, found_in, stage="fixing", owner=who, take=take,
                               explicit_owner=explicit)
            atomic_write(path, text)
            if claimed:
                set_claim(root, found_in, stage="fixing", owner=owner,
                          take=take)  # syncs
        if not claimed:
            sync(root)
        return {"route": "fix-step", "id": found_in, "path": path, "step": n,
                "claim": "fixing" if claimed else None,
                "ignoredVersion": version if version else None}
    path = new_item(root, "bug", title, version=version)
    cfg = read_config(root)
    new_id = cfg["nextId"] - 1
    text = path.read_text(encoding="utf-8")
    if observed:
        text = re.sub(r"(?m)^(\s*[-*+]\s+\*\*Observed:\*\*)[ \t]*$",
                      lambda m: f"{m.group(1)} {observed}", text, count=1)
    if origin is not None:
        text = _upsert_meta(text, "foundIn", str(found_in))
        opath = roadmap_dir(root) / origin["file"]
        otext = opath.read_text(encoding="utf-8")
        ids = meta_ids(parse_plan(opath)["meta"], "bugsFound")
        atomic_write(opath, _upsert_meta(otext, "bugsFound",
                                         ", ".join(str(i) for i in _unique(ids + [new_id]))))
    atomic_write(path, text)
    return {"route": "new-item", "id": new_id, "path": path, "foundIn": found_in}


def import_file(root: Path, src: Path) -> list[Path]:
    extracted = []
    in_fence = False
    for line in src.read_text(encoding="utf-8").splitlines():
        if _is_fence(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        sm = STEP_RE.match(line)
        if sm:
            extracted.append((sm.group(2).lower() == "x", sm.group(3).strip()))
    if not extracted:
        return []
    title = src.stem.replace("_", " ").replace("-", " ").title()
    path = new_item(root, "feature", f"Imported: {title}")
    text = path.read_text(encoding="utf-8")
    checklist = "\n".join(f"- [{'x' if done else ' '}] {txt}" for done, txt in extracted)
    new_text, n = re.subn(r"(## .*Checklist.*\n)(?:.*\n?)*",
                          lambda m: m.group(1) + checklist + "\n", text, count=1)
    if n == 0:
        raise ValueError("plan template has no Checklist section to populate")
    atomic_write(path, new_text)
    sync(root)
    return [path]
