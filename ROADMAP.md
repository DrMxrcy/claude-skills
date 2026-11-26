# 🗺️ Roadmap: claude-skills

## 💡 Idea Incubator
- Report-only runner and skill capability preflight per lane ([notes](.roadmap/notes/2026-11-26-report-only-runner-and-skill-capability-preflight-per-lane.md))
- agy plugin: agy 1.4.6 ignores plugin commands and truncates roadmap SKILL.md past 24000 bytes ([notes](.roadmap/notes/2026-10-29-agy-plugin-agy-1-4-6-ignores-plugin-commands-and-truncates-roadmap-skill-md-past-24000-bytes.md))
- Upgrade must not write into a gitignored scripts dir without git add -f or a refusal
<!-- Free-form; sync never rewrites this region. ONE bullet per idea (`roadmap.py idea`).
     Long write-ups (brainstorms, review findings) go to .roadmap/notes/ files and get linked. -->
<!-- roadmap:auto:start -->
**Current version: v0.19.0**

## 📊 Versions

### [x] v0.14.1 — 100% · 1 item · shipped 2026-07-22 ([history](CHANGELOG.internal.md))

### [x] v0.14.2 — 100% · 1 item · shipped 2026-07-22 ([history](CHANGELOG.internal.md))

### [x] v0.15.0 — 100% · 6 items · shipped 2026-07-23 ([history](CHANGELOG.internal.md))

### [x] v0.16.0 — 100% · 5 items · shipped 2026-08-20 ([history](CHANGELOG.internal.md))

### [x] v0.17.0 — 100% · 6 items · shipped 2026-08-21 ([history](CHANGELOG.internal.md))

### [x] v0.18.0 — 100% · 6 items · shipped 2026-10-21 ([history](CHANGELOG.internal.md))

### [ ] v0.19.0 — 97%
- [x] **#29 Adversarial review skill: multi-CLI review with triage from Claude Code** `feature` — 100% ([plan](.roadmap/plans/029-adversarial-review-skill-multi-cli-review-with-triage-from-claude-code.md))
- [x] **#30 Honest in-flight tracking: claim branch/stage/verdict per item, branch progress and stage filters in status and dashboard** `feature` — 100% ([plan](.roadmap/plans/030-honest-in-flight-tracking-claim-branch-stage-verdict-per-item-branch-progress-and-stage-filters-in-status-and-dashboard.md))
- [x] **#31 Dashboard: trunk plus branches always the default view, URL in every refresh log line, and full pages for each plan and idea** `feature` — 100% ([plan](.roadmap/plans/031-dashboard-trunk-plus-branches-always-the-default-view-url-in-every-refresh-log-line-and-full-pages-for-each-plan-and-idea.md))
- [x] **#51 bug --found-in writes the Fix step before refusing a claim held by another owner** `bug` — 100% ([plan](.roadmap/plans/051-bug-found-in-writes-the-fix-step-before-refusing-a-claim-held-by-another-owner.md))
- [x] **#52 Leftovers: note error suggests a missing --audience flag; board copy commands lack the project under serve --all; board filters shared across projects** `bug` — 100% ([plan](.roadmap/plans/052-leftovers-note-error-suggests-a-missing-audience-flag-board-copy-commands-lack-the-project-under-serve-all-board-filters-shared-across-projects.md))
- [x] **#54 Chunked whole-repo review with model.md baseline, openusage budgeting, and resumable coverage** `feature` — 100% ([plan](.roadmap/plans/054-chunked-whole-repo-review-with-model-md-baseline-openusage-budgeting-and-resumable-coverage.md))
- [x] **#55 Dashboard: header too tall, panels not collapsible, trunk health shows every past run as a red chip** `bug` — 100% ([plan](.roadmap/plans/055-dashboard-header-too-tall-panels-not-collapsible-trunk-health-shows-every-past-run-as-a-red-chip.md))
- [x] **#56 Fleet fold review: eval gate, keep-or-fold policy, merge spec pass, drop Explore** `refactor` — 100% ([plan](.roadmap/plans/056-fleet-fold-review-eval-gate-keep-or-fold-policy-merge-spec-pass-drop-explore.md))
- [x] **#59 Single adversarial review: /single-adversarial-review runs one reviewer on the host's own model** `feature` — 100% ([plan](.roadmap/plans/059-single-adversarial-review-single-adversarial-review-runs-one-reviewer-on-the-host-s-own-model.md))
- [x] **#60 adversarial-review: diff target caps context before redaction, so a secret cut at the cap can leak a prefix** `bug` — 100% ([plan](.roadmap/plans/060-adversarial-review-diff-target-caps-context-before-redaction-so-a-secret-cut-at-the-cap-can-leak-a-prefix.md))
- [x] **#61 test_agy_cli_plugin_validate expects [ok] but agy 1.4.6 prints Validation passed** `bug` — 100% ([plan](.roadmap/plans/061-test-agy-cli-plugin-validate-expects-ok-but-agy-1-4-6-prints-validation-passed.md))
- [x] **#62 Upstream statewide roadmap changes: changelog repo rules, summary+bullets style, T3 Orchestrator V2 routing** `feature` — 100% ([plan](.roadmap/plans/062-upstream-statewide-roadmap-changes-changelog-repo-rules-summary-bullets-style-t3-orchestrator-v2-routing.md))
- [x] **#63 Upstream statewide adversarial-review runner changes: --parallel, measured usage, repo doc deny, limit classify** `feature` — 100% ([plan](.roadmap/plans/063-upstream-statewide-adversarial-review-runner-changes-parallel-measured-usage-repo-doc-deny-limit-classify.md))
- [x] **#64 Dashboard: completed items show the same grey dot as planned ones, so done work is not recognisable at a glance** `bug` — 100% ([plan](.roadmap/plans/064-dashboard-completed-items-show-the-same-grey-dot-as-planned-ones-so-done-work-is-not-recognisable-at-a-glance.md))
- [x] **#65 Faster orient and sync hooks: skip byte-identical writes, one status per orient** `chore` — 100% ([plan](.roadmap/plans/065-faster-orient-and-sync-hooks-skip-byte-identical-writes-one-status-per-orient.md))
- [x] **#66 Per-session digest cursor: one session must not consume another session's unread digest events** `bug` — 100% ([plan](.roadmap/plans/066-per-session-digest-cursor-one-session-must-not-consume-another-session-s-unread-digest-events.md))
- [x] **#67 Multi-worktree observability: extend status --worktrees with detached/dirty/unique-commit, claim, gate and stale state** `feature` — 100% ([plan](.roadmap/plans/067-multi-worktree-observability-extend-status-worktrees-with-detached-dirty-unique-commit-claim-gate-and-stale-state.md))
- [ ] **#68 Opt-in multi-item reservation with lease tokens before worktree dispatch** `feature` — 0% ([plan](.roadmap/plans/068-opt-in-multi-item-reservation-with-lease-tokens-before-worktree-dispatch.md))
- [x] **#69 Plan slugs are uncapped, so stacked follow-up titles can exceed the 255-byte filename limit** `bug` — 100% ([plan](.roadmap/plans/069-plan-slugs-are-uncapped-so-stacked-follow-up-titles-can-exceed-the-255-byte-filename-limit.md))

### [ ] v0.20.0 — 57%
- [x] **#27 Parallel-safe roadmap builds: per-item worktrees, fresh-session orchestration, pending-decision handoff and per-item token spend** `feature` — 100% ([plan](.roadmap/plans/027-parallel-safe-roadmap-builds-per-item-worktrees-fresh-session-orchestration-pending-decision-handoff-and-per-item-token-spend.md))
- [ ] **#28 Council review: plan review and merge gate by multiple agent CLIs** `feature` — 0% ([plan](.roadmap/plans/028-council-review-plan-review-and-merge-gate-by-multiple-agent-clis.md))
- [ ] **#58 OpenCode install target: roadmap and adversarial-review in ~/.config/opencode** `feature` — 0% ([plan](.roadmap/plans/058-opencode-install-target-roadmap-and-adversarial-review-in-config-opencode.md))

### [x] v0.21.0 — 100%
- [x] **#32 Batch claims, a landed stage, and bulk check-off from claims** `feature` — 100% ([plan](.roadmap/plans/032-batch-claims-a-landed-stage-and-bulk-check-off-from-claims.md))
- [x] **#33 Numbered slot reservations: reserve the next migration (or any numbered sequence) per plan, with clash detection** `feature` — 100% ([plan](.roadmap/plans/033-numbered-slot-reservations-reserve-the-next-migration-or-any-numbered-sequence-per-plan-with-clash-detection.md))
- [x] **#34 Rulings: record dated decisions on a plan from the CLI and show them on the dashboard** `feature` — 100% ([plan](.roadmap/plans/034-rulings-record-dated-decisions-on-a-plan-from-the-cli-and-show-them-on-the-dashboard.md))
- [x] **#35 check refuses steps on bug plans whose Observed/Root cause are still the template** `feature` — 100% ([plan](.roadmap/plans/035-check-refuses-steps-on-bug-plans-whose-observed-root-cause-are-still-the-template.md))
- [x] **#36 Worktree map: status --worktrees and a dashboard worktree panel with safe-to-remove marks** `feature` — 100% ([plan](.roadmap/plans/036-worktree-map-status-worktrees-and-a-dashboard-worktree-panel-with-safe-to-remove-marks.md))
- [x] **#37 Dashboard lane board: columns per lane with cards for branch, sha, verdict and last note, plus verdict and branch filter chips** `feature` — 100% ([plan](.roadmap/plans/037-dashboard-lane-board-columns-per-lane-with-cards-for-branch-sha-verdict-and-last-note-plus-verdict-and-branch-filter-chips.md))
- [x] **#38 Run log: record merge-gate and trunk suite runs from the CLI, shown as a gate timeline and trunk health tile** `feature` — 100% ([plan](.roadmap/plans/038-run-log-record-merge-gate-and-trunk-suite-runs-from-the-cli-shown-as-a-gate-timeline-and-trunk-health-tile.md))
- [x] **#39 Auto-collapse shipped versions in ROADMAP.md instead of a length warning on every call** `chore` — 100% ([plan](.roadmap/plans/039-auto-collapse-shipped-versions-in-roadmap-md-instead-of-a-length-warning-on-every-call.md))
- [x] **#40 Claim owners and a work-in-progress limit** `feature` — 100% ([plan](.roadmap/plans/040-claim-owners-and-a-work-in-progress-limit.md))
- [x] **#41 Branch conflict risk: show which open branches change the same files** `feature` — 100% ([plan](.roadmap/plans/041-branch-conflict-risk-show-which-open-branches-change-the-same-files.md))
- [x] **#42 Scope drift per branch: flag changes outside the files a plan lists** `feature` — 100% ([plan](.roadmap/plans/042-scope-drift-per-branch-flag-changes-outside-the-files-a-plan-lists.md))
- [x] **#43 Acceptance ledger: mark each acceptance bullet passed with evidence, and require it for done** `feature` — 100% ([plan](.roadmap/plans/043-acceptance-ledger-mark-each-acceptance-bullet-passed-with-evidence-and-require-it-for-done.md))
- [x] **#44 Version forecast: estimate each open version's finish date from recent pace** `feature` — 100% ([plan](.roadmap/plans/044-version-forecast-estimate-each-open-version-s-finish-date-from-recent-pace.md))
- [x] **#45 Digest: what landed, moved, stalled and got blocked since a given time** `feature` — 100% ([plan](.roadmap/plans/045-digest-what-landed-moved-stalled-and-got-blocked-since-a-given-time.md))
- [x] **#46 Waiting steps and split retarget: time-gated checks no longer hold up a release or drag the whole feature to the next version** `feature` — 100% ([plan](.roadmap/plans/046-waiting-steps-and-split-retarget-time-gated-checks-no-longer-hold-up-a-release-or-drag-the-whole-feature-to-the-next-version.md))
- [x] **#47 Bug routing: a bug command that fixes in-flight plans in place or files a linked bug item, and an incubator that refuses bugs** `feature` — 100% ([plan](.roadmap/plans/047-bug-routing-a-bug-command-that-fixes-in-flight-plans-in-place-or-files-a-linked-bug-item-and-an-incubator-that-refuses-bugs.md))
- [x] **#48 All-projects dashboard home: every roadmap project on one page, registered automatically** `feature` — 100% ([plan](.roadmap/plans/048-all-projects-dashboard-home-every-roadmap-project-on-one-page-registered-automatically.md))
- [x] **#49 Dashboard navigation: version pages, dependency graph, full-text search, keyboard shortcuts and copy-command buttons** `feature` — 100% ([plan](.roadmap/plans/049-dashboard-navigation-version-pages-dependency-graph-full-text-search-keyboard-shortcuts-and-copy-command-buttons.md))
- [x] **#50 Dashboard resilience and polish: reconnect banner, tab-title alerts, light theme, fast first paint** `feature` — 100% ([plan](.roadmap/plans/050-dashboard-resilience-and-polish-reconnect-banner-tab-title-alerts-light-theme-fast-first-paint.md))
- [x] **#53 Waits in hours and open-ended waits on a person: wait --until 24h and wait --on** `feature` — 100% ([plan](.roadmap/plans/053-waits-in-hours-and-open-ended-waits-on-a-person-wait-until-24h-and-wait-on.md))
- [x] **#57 Dashboard simplification: one home per fact, answer-first pages, monochrome, no badge clutter (Vercel design principles)** `refactor` — 100% ([plan](.roadmap/plans/057-dashboard-simplification-one-home-per-fact-answer-first-pages-monochrome-no-badge-clutter-vercel-design-principles.md))
<!-- roadmap:auto:end -->
