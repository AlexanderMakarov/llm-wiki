# Flow log — 419-agent-import-freshness (#422)

## fetch-ticket
- Issue: https://github.com/AlexanderMakarov/llm-wiki/issues/422
- Labels: enhancement, self-heal (no bug → /implement-feature)
- State: OPEN; no existing PR or prior spec

## workspace
- BRANCH: feat/422-adapter-staleness
- WT: /home/i4ellendger/code/llm-wiki/.claude/worktrees/feat-422-adapter-staleness
- TMP_VAULT: $WT/.worktree-vault
- MAIN: /home/i4ellendger/code/llm-wiki
- Base: origin/main @ 1b507ea

## specs — /awos:spec
- Decisions: Home is the primary surface (nobody runs `sync --status`); last-import age is the headline signal; sources that load but yield no readable conversation become import errors (quarantine + Home Sync problem); filtered sessions are not a concern; no "quiet N days" alarm.
- Read-only live probe: 0 of ~3,800 in-lookback sources hit the unreadable branch today.
- functional-spec.md Approved (user: "update spec and implement").

## specs — /awos:tech + /awos:tasks
- technical-considerations.md: `sync.adapters` record written by convert_all; Home strip renders from the state sidecar at view time (diverges from the earlier "checked at build" answer — live ages, no foreign agents on demo/CI); pending count CLI-only.
- tasks.md: 4 slices. Next: commit specs, then implement.
