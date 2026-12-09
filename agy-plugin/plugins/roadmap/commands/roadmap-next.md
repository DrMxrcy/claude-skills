---
description: Build the next unfinished (unblocked) item — quality-first multi-agent
---

Pick up the next piece of roadmap work using the **roadmap** skill.

This is **one item, high quality, then stop** — the ideal unit for focused work.
For a whole version with the same quality gates, use `/roadmap-build <ver> --auto` /
`/roadmap-build <ver> --auto` instead.

## Steps

1. Run `python3 <roadmap.py> next` (or `next --json`). Picks the lowest `order`/id
   unfinished item in the **current version** whose `dependsOn` targets are complete.
2. If `No unfinished unblocked items.`:
   - Version truly done → suggest `/roadmap-review` / `/roadmap-review` then release.
     (The CLI prints this nudge itself; with `settings.autoRelease: "auto"` it cuts the
     release on its own once a next version exists — don't double-release.)
   - Items blocked → show `status`; finish blockers or `next --force` only if the user asks.
   Stop.
3. Build that **single item** with the **same quality-first multi-agent protocol as
   `/roadmap-build` / `/roadmap-build`** (full detail in the skill’s
   `references/quality-build.md`). Work in the main loop; never spawn an unlabeled subagent:

   | Phase | Who | What |
   |---|---|---|
   | Research | parent (codegraph / Read); a `scout` only for a sweep that would bloat context | Map files; read-only |
   | Implement | parent, main loop | TDD for this step only |
   | Spec pass | parent, self-review | Acceptance list → MET / NOT MET / UNVERIFIED |
   | Quality pass | parent, separate pass; one fresh `verifier` only for high-risk steps | Maintainability/tests → fix until ✅ |
   | Verify + check | **Parent only** | Real tests → `check --plan <id> --step <n> --evidence "<command>: <real result>"` → commit code+roadmap |

   Prefer superpowers `subagent-driven-development` when installed. **Parent only** runs
   `roadmap.py`. No parallel implementers on the same tree. Never hand-edit `ROADMAP.md`.
   Work in a branch-per-item worktree when the item should stay isolated (`build <id>
   --worktree` creates `roadmap/<id>-<slug>`). If the item stops with an open decision, record it
   with `handoff --plan <id> --pending "<decision>"` before ending the session.

4. When the item is 100%, **stop** and report — run `/roadmap-next` / `/roadmap-next`
   again for the following item (or switch to `/roadmap-build <ver> --auto` to chain).

**Agent slash names (always cite both — Grok does not load colon forms):**
- Claude: `/roadmap-next` · Grok: **`/roadmap-next`** · Either: `/roadmap next`
- **No `--auto` on next.** One item then stop. To chain: `/roadmap-build <version> --auto`
  or `/roadmap-build <version> --auto`.

**Finding the CLI (`<roadmap.py>`) — do not search for it.**

```bash
for d in .claude .grok .agents .opencode "$HOME/.claude" "$HOME/.grok" "$HOME/.agents" "$HOME/.config/opencode"; do RM="$d/skills/roadmap/scripts/roadmap.py"; [ -f "$RM" ] && break; done
```

Run `python3 "$RM" …` — use `$RM` wherever `<roadmap.py>` appears.
