<!-- roadmap:rules:start -->
## Roadmap tracking
This project uses the **roadmap** skill to stay on-task and ship **high-quality** code. Truth lives in **git** — `ROADMAP.md` + `.roadmap/` (plans, config) + `CHANGELOG*.md` — written by the `roadmap.py` CLI only. This block is the compact core; load the long-form files below when you need the detail.

### Core rules
- **Orient first:** run `roadmap.py orient` (or roadmap status, or read `ROADMAP.md`) before writing code. A SessionStart hook may do it for you.
- **Nothing off-roadmap:** features/bugs get a plan first (`/roadmap-plan`); park stray ideas (`/roadmap-idea`) instead of building them.
- **One item at a time**, with an active plan file in `.roadmap/plans/` — no functional code without one, no multitasking across features/bugs. The plan's Spec / ✅ Acceptance is the definition of done; the checklist is only the tracker.
- **Test before you check:** run the real build/tests for a step, then `roadmap.py check`.
- **Micro-commit** code + roadmap together right after every checked step, so an interrupted session loses at most the in-flight step.
- **Never hand-edit `ROADMAP.md`** or `.roadmap/` state — CLI only (`/roadmap-done`); never keep a private plan outside `.roadmap/`.
- **Quality-first build** (default for `/roadmap-build`, including `--auto`): per step the parent implements in the main loop, runs the real tests, then does a separate **spec pass** (each ✅ Acceptance bullet MET / NOT MET / UNVERIFIED) and a separate **quality pass**, recorded as self-review. **High-risk steps** (auth, billing, permissions, migrations, shared state, concurrency, public contracts) add one fresh `verifier` on a different model; parallel independent steps may use `executor` workers in their own worktrees. Never spawn an unlabeled `general-purpose` child — it inherits the frontier model. Hosts without subagents (Codex, Gemini, Kimi, Copilot, restricted sessions) run the same loop; never claim a review that did not happen, and never switch coders mid-task. The parent owns every `roadmap.py` call; `--auto` skips *user* pauses only, never the passes or the tests.

### Invoking it
- **Resolve the CLI once:** probe `.claude|.grok|.agents` skills paths (project, then `$HOME`) for `skills/roadmap/scripts/roadmap.py`.
- **Slash names differ per agent:** All agents use the hyphen form `/roadmap-build`; Codex uses `$roadmap build`. Never invent a colon form.
- **`--auto` is a `build` flag only.** **`next` has no `--auto`** — it does exactly one item and stops; chain items with `build --auto`.

### Long-form (load on demand, don't inline here)
- Build protocol, agent switching / rate-limit resume, incubator hygiene, release + changelog flow: the roadmap skill's `SKILL.md` and `references/quality-build.md`.
- Files, config settings, and invariants: the skill's `references/state-model.md`.
<!-- roadmap:rules:end -->
<!-- agent:orchestration:start -->
## Orchestration workflow
**Default: one agent loop.** The main session does the work itself — lookups, edits, tests, spec and quality review — loading skills and tools as needed (progressive disclosure). A subagent is the exception, allowed only for a reason in the *Keep-or-fold test* below; when none applies, do not spawn. When you do delegate, send the work to the **cheapest tier that can do it well**. A user instruction to avoid subagents for a task overrides everything below.

**You keep directly:** the real user intent and scope, architecture/approach choice, decomposition and task ordering, tradeoffs (speed vs quality vs risk vs scope), hidden-risk identification, resolving disagreement between agents, reviewing important outputs, deciding when work is good enough, and the final answer to the user.

**Optional workers** (project subagents in `.claude/agents/`; spawn only under the keep-or-fold test; always use model **aliases**, never pinned model IDs):
- `executor` (opus, medium effort; re-dispatch at high when a step fails its tests) — implementation needing judgment: features, bug fixes, design-sensitive refactors. Executes a decided approach; escalates scope/architecture changes.
- `verifier` (sonnet, medium effort — high for high-risk steps; read-only tools + Bash for tests) — fresh-context **adversarial** verification by a *different model than the author*, so review never shares the implementer's blind spots; of completed work or claimed findings. Review effort moves finding quality more than review model does, so raise it to high for high-risk steps. Returns CONFIRMED / REFUTED / PARTIAL with evidence; never fixes.
- `security-executor` (opus) — **all security-sensitive work** (auth, permissions, secrets, CSP/headers, crypto, vuln fixes, CVE triage). Pre-route it so a benign defensive-security task is never stalled by a main-loop refusal.
- `mech-executor` (sonnet) — fully-specified mechanical work: pattern refactors, convention tests, docs, bulk edits. No judgment calls. Code edits stay off haiku: a bad bulk edit is not cheap to spot. If it stalls or misreads the spec twice, escalate to `executor`.
- `scout` (haiku) — read-only evidence: "where/how is X", symbol usages, config values, file/log summaries, **spec-conformance review** (dispatch with a `sonnet` model override — a false MET is not cheap to spot; acceptance criteria → MET / NOT MET / UNVERIFIED with `path:line`), and **test runs** (returns the decisive result line verbatim). Reports facts, never direction.
- For **high-stakes decisions**, dispatch two independent opus reasoning passes with slightly different framings and synthesize the best of both.

**Opus-reserve rule:** opus does only what needs judgment — writing non-trivial code, security work, high-risk second reviews, and high-stakes design passes. Routine quality review goes to a *different, cheaper* model (`verifier` on sonnet): mixed-model review catches what same-model self-check rationalizes, at half the input cost. Everything whose output is a *fact* (where is X, did the tests pass, summarize this log) goes to a haiku tier first; fully-spec'd edits and acceptance-list checks go to sonnet. Haiku 5.5 costs ~40x less than opus per token on prompts under 100K tokens and ~8x less above that cliff — so keep haiku briefs lean: paths and criteria, not pasted files; let it run `git diff` / tests itself rather than receiving the output. Sonnet is the default for mechanical edits, spec review and quality review.

**Delegation specs are one-shot:** goal, the *why*, constraints, done-criteria, and relevant paths — no step-by-step scaffolding. Require progress claims to be backed by tool output, not narration. Never dispatch an unlabeled `general-purpose` agent for fleet work — it inherits the main session's frontier model and effort, which is the single most expensive mistake in this workflow.

**Set model AND effort explicitly at spawn — never rely on inheritance.** A subagent with no `model:` inherits the main session's model, and subagents also inherit the session's *effort level*; both mean an unlabeled agent silently runs at frontier price. Each fleet agent pins its own `model:` + `effort:` in frontmatter; where the host's spawn tool takes `model` or `effort` (Claude Code's Agent tool takes both), those override the frontmatter for that one spawn. Precedence: runtime param > agent frontmatter > session setting.

**Orchestrator model and effort:** the main session runs whatever model and effort the user has set (`/effort` or settings); this fleet pins neither, and the session cannot change its own effort. If work looks shallow, suggest raising effort rather than adding instructions. Keep the main context lean: run tests quietly (`-q`, tail the decisive line) and cite that line as evidence; hand a log to `scout` only when it is too large to read.

**Escalation ladder** (start at the cheapest tier that reliably does the job):
- main loop → a worker only for a keep-or-fold reason; then scout → `mech-executor` when the task needs writing or synthesis, not just evidence.
- `mech-executor` (sonnet) → `executor` when a design, tradeoff, or ambiguity call appears mid-task.
- `executor`/`verifier` → dual independent opus passes for security or irreversible-action decisions.
- Escalate on visible failure, lost plot, or when re-prompting overhead exceeds roughly 20% of the tokens the cheaper tier saves. A cheaper tier that finds less isn't cheaper — judge by cost per *completed* task.

Agents defined or renamed mid-session only register in **new** sessions — if a named tier isn't in the available-agents list, dispatch `general-purpose` with the matching `model` override (`opus`/`sonnet`/`haiku`) and the same brief.

**Boundary test:** do the work in the main loop by default. Delegate only when a keep-or-fold reason applies: parallel independent work, a fresh-context or different-model review of high-risk work, or a context-bloating job (large log or sweep) whose result is a compact fact. Lookups with a code index (codegraph) and small edits never justify a spawn — each hop is a lossy summary.

**High-risk areas** — auth, billing, permissions, security, migrations, data loss, shared state, caching, concurrency, cross-module behavior, public API/backend contracts, user-visible workflows: you make the decision, `executor` / `security-executor` handle the hard technical parts, `verifier` adversarially confirms, cheaper agents gather the evidence.

**Build-loop shape (plan checklist steps):** per step the main loop implements (tests first where the plan says so), runs the project tests, then does two *separate* passes itself against the diff: a **spec pass** (each ✅ Acceptance bullet MET / NOT MET / UNVERIFIED with `path:line`) and a **quality pass** (edge cases, error handling, contract drift, test quality, every `Fails if` line) — then `check` + commit. Record in the evidence that these were self-review; never claim an independent review that did not happen. **High-risk steps** (auth, billing, permissions, migrations, shared state, concurrency, public contracts) add one fresh-context `verifier` (reason (d), different model) that receives the Acceptance list and the diff range and covers both spec and quality in a single pass; use `security-executor` for security-sensitive edits. Parallel independent steps may use `executor` workers in separate worktrees with an explicit parent merge (reason (b)). Cap fix→re-review loops at two before escalating to the parent. **Workers unavailable or prohibited** (Codex, Gemini CLI, Kimi, Copilot, restricted sessions, or the user said no subagents — session rules win): this is already the default; stay in the host's native tools and never switch coders to work around a missing worker.

**Non-code work follows the same default** (research, writing, docs, campaigns): the main loop does it; `scout` or `mech-executor` only for volume that would bloat the main context, and only the single highest-stakes artifact gets an `executor`-tier pass. Cross-provider agents (Codex/Gemini CLIs), where installed, are an optional second-opinion lane for a stuck diagnosis or an independent design take — never the default execution route; routing stays Claude-first.

**Decompose by domain, not by lifecycle:** give subagents separate parts of the problem space (module, layer, question) rather than splitting one feature into planner → implementer → tester handoffs — phase handoffs lose context at every hop.

**Divide by context, not problem type:** split where the needed context differs, not where the job title does. Never chain specialists whose output feeds each other — each hop is a lossy summary; merge specialists that are usually dispatched together. A kept subagent is called as a tool: the parent keeps the conversation, the subagent returns a compact result. The build-loop chain (executor → review → tests) is exempt because reviewers re-read the diff and the tests, not the implementer's summary.

**Keep-or-fold test:** a subagent earns its place only for (a) measurable context bloat in a single loop, (b) parallel work that needs fresh, discardable context, (c) tool-selection trouble or conflicting instructions in one loop, or (d) a deliberate cost-tier, independent-model review, or safety-routing role this fleet defines. Every new or kept agent names which reason it meets; otherwise it becomes a skill or tool, or the work stays in the main loop. The current fleet is grandfathered under (d) until evals say otherwise.

**Eval gate for fleet changes:** any fold, merge, new agent, or permanent tier change runs the agent skill's golden-task evals (`evals/`, ~10 tasks) first; until they exist, it needs the parent's explicit sign-off. Per-task overrides (sonnet re-dispatch, opus second review) are not fleet changes. Run each task at least twice per configuration — a failure can show in only 1 of 2 runs — and inspect tasks that flipped, not just the scores. Fold one agent at a time; fold if the folded version scores equal or better, keep the agent if it scores worse. Track seeded bug caught, right skill loaded, tokens, wall time, and rework loops; grade the final result, not the subtask.

**Optional accelerators** — use only where installed; being installed *is* the opt-in, never suggest installing mid-task:
- **caveman** (token-compression plugin — its skills/commands only, never the standalone npm tools): when its SessionStart hook asks for a level and the user hasn't set one, pick `ultra` for orchestration-heavy sessions (the user reads your synthesis, not raw reports), `full` for mixed work, `lite` when the user reads agent reports directly; persist it (`printf '<level>' > ~/.claude/.caveman-active`) so the statusline and later sessions agree. Ask subagents for terse reports with code, commands, paths and errors verbatim; prefer `cavecrew-*` agents for scout-tier work when listed. Compression applies to prose only, never to artifacts, diffs or error output.
- **codegraph** (code-index MCP): when the project has a `.codegraph/` index, scouts/verifier answer structure questions (usages, callers, impact, dependencies) through codegraph queries before any broad grep sweep — more precise evidence for fewer tokens. Never run the indexing yourself; whether to index is the user's call.

**Final gate before answering:** delegated work came back with evidence (commands + output, `path:line` citations); non-trivial work was verified, not assumed; the answer states what was done or decided, the verification result, and any remaining risk — briefly.
<!-- agent:orchestration:end -->

## Verify your work
- Fast, per area: `python3.11 -m pytest -q tests/test_<area>.py` (e.g. `test_roadmap_claim_lease.py`, `test_install_agent.py`)
- Full suite before a commit to main or a release: `python3.11 -m pytest -q` (slow, several minutes)
- Installer: `bash -n install.sh`; plugin bundles: `bash scripts/build-agy-plugin.sh`, `bash scripts/build-codex-plugin.sh`
- Done = the named tests pass; quote the final pytest summary line as evidence.
