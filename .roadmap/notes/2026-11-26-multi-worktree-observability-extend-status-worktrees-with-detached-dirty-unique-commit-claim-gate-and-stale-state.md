# Multi-worktree observability: extend status --worktrees with detached/dirty/unique-commit, claim, gate and stale state

From the 2026-11 consumer handoff: extend the existing status --worktrees (no new discovery path). Show branch or detached state, ownership, dirty and unique commits, item claim, gate state, stale or missing inputs. Detached and stale worktrees must never look safe to auto-delete. Integration fixture: 14 worktrees incl. detached and dirty, two simultaneous sessions.
