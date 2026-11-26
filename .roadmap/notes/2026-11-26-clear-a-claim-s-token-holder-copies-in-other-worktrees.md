# Clear a claim's token-holder copies in other worktrees

Plan 68 limitation: a worker that updates a claim with --token in another worktree writes a lease copy into its own plan file; --clear in the main checkout only clears the local copy, so the other copy blocks other owners until TTL or --take there. Opus review repro: scratchpad v68/ghost.sh.
