# Changelog

## v0.21.0 — 2026-10-25

### ✨ New
- Move many items through review and merge in one command, and tick them off together once they reach main.
- Plans can reserve the next migration number, so two branches never pick the same one.
- Decisions and owner approvals get recorded on the plan and shown on its page.
- Steps can no longer be checked off on a plan that is still the empty template.
- See every worktree at a glance, which branch it holds, and which ones are safe to clean up.
- A board view on the dashboard shows every item in its column, from planned to done.
- Merge gates and test runs are recorded, so everyone can see what ran, what passed, and how far the trunk is ahead.
- Each claimed item shows who is working on it, and the roadmap warns when too much is in flight at once.
- See which in-flight branches touch the same files, so merge order can be planned before the gate.
- Branches that wander outside their plan get flagged before review.
- Every acceptance line gets its own pass mark and evidence, so done means every line was checked.
- Each open version shows a forecast finish date based on how fast work has been moving.
- A short digest tells you what changed on the roadmap since you last looked.
- Steps that need time to pass, like a week of monitoring, can wait without holding up a release.
- Bugs always land in the right place: fixed inside the plan still being built, or tracked as their own item, never lost among ideas.
- One dashboard page lists every project you use the roadmap in, with no setup.
- Find anything fast: pages per version, a dependency map, search across every plan, and keyboard shortcuts.
- The dashboard reconnects on its own, flags problems in the browser tab, follows your light or dark setting, and opens faster.
- Steps can wait a few hours, or wait on a person such as a tester, with daily reminders until they are done.

### ⚡ Improved
- The roadmap stops warning about file length once shipped versions fold away on their own.
- A calmer dashboard: each fact appears once, pages lead with what matters now, and color only marks real problems.

## v0.20.0 — (in progress)

_Plus behind-the-scenes performance and reliability work._

## v0.19.0 — 2026-11-26

Snappier sessions on big projects: the start-of-session and end-of-session roadmap checks now skip rewriting files that haven't changed, so a 1,000-plan project syncs about twice as fast. Parallel worktrees play nicer too — each keeps its own catch-up history, the worktree list tells you which ones are really safe to clean up, and two sessions can no longer grab the same item at once.

## v0.18.0 — 2026-10-21

A roomier dashboard and a sharper crew. The live roadmap page now has tabs for your plan, your idea incubator, and your changelog. Antigravity joins the list of supported coders with native plugins. Behind the scenes, the review crew got cheaper and more careful: a different model now checks each change at full attention, and every helper gets exactly the tools its job needs. Happy shipping.

## v0.17.0 — 2026-08-21

Trust, but verify: finished steps can now carry proof of the tests that passed, release dates always match when work really wrapped, and your setup stays tidy across every AI coder you use.

## v0.16.0 — 2026-08-20

### ✨ New
- Items now show friendly typed IDs like FEAT-12 and BUG-7 in status and next — and you can reference them either way when marking work done.
- Plan templates now include an Acceptance section so reviews check work against explicit pass/fail criteria.
- Find things faster: filter status by type or version, and search titles, notes, and plans from the CLI.

## v0.15.0 — 2026-07-23

_Plus behind-the-scenes performance and reliability work._

## v0.14.2 — 2026-07-22

### 🐛 Fixed
- Codex starts cleanly without duplicate hook configuration warnings.

## v0.14.1 — 2026-07-22

### 🐛 Fixed
- Roadmap now opens correctly from Codex using its native skill picker.
