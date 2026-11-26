# Per-session digest cursor: one session must not consume another session's unread digest events

roadmap-digest.json lives in the git common dir and is keyed by roadmap root and owner, so two sessions with the same owner in one worktree share a cursor. Namespace per-worktree derived state and per-session cursors; test that one session cannot consume another's unread events. Atomic replace is not a cross-file transaction.
