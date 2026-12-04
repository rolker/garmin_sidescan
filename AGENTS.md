# AGENTS.md — garmin_sidescan

Instructions for AI agents working in this repository, including **GitHub
Copilot code review**, which reads this file when reviewing PRs. Start from
the top-level `README.md` and `docs/gcv_protocol.md`.

## Workspace Rules

When this repo is developed inside an agent workspace (such as
[agent_workspace](https://github.com/rolker/agent_workspace)), the workspace
root `AGENTS.md` carries the shared rules (worktree isolation, issue-first
policy, commit conventions, AI signatures). This file adds repo-specific
context only and must not restate or fork them.

## Quality Standard

This is a driver for sonar on boats operating on open water. Robustness is
not optional.

- Fix bugs completely: add the test, handle the edge case, check the
  shutdown path.
- Concerns about error handling, silent failures, stale data, or missing
  validation are not nits — flag them unless the failure mode genuinely
  cannot occur. "Config is under our control" and "pathological input" are
  not blanket dismissals; field configs change under pressure.
- A change includes its consequences: tests, documentation, and dependent
  references update in the same PR.

## Reviewing PRs

- If the PR carries a work plan (`.agent/work-plans/issue-<N>/plan.md` or a
  plan in the PR body), the plan is kept **in sync with the implementation
  as it evolves** — an implementation that matches the current plan text is
  not "plan drift", even if the plan changed after the PR opened.
- Verify claims against source: parameters, topics, services, and message
  types in docs must match the code.

## Review Context — garmin_sidescan

- **Reverse-engineered wire protocol**: the driver speaks the Garmin GCV
  Marine Network protocol (imagery multicast, status/config streams, TCP
  command frames). Byte-level protocol changes need capture or bag evidence;
  `docs/gcv_protocol.md` is the authoritative reference and is updated in
  the same PR.
- **Driver conventions** (learned the hard way): mounting/orientation
  belongs in TF/`frame_id` (`urdf/garmin_sidescan.xacro`), not parameters;
  no vendor trademarks in topic or parameter names; this repo ships
  *generic* launch files, frame descriptions and node defaults —
  vehicle-specific wiring (namespaces, prefixes, addresses, mount
  offsets) lives in the vehicle's own repository.
- **Don't invent message-field semantics**: read the `.msg` definition and
  precedent drivers before mapping protocol fields onto messages.
- **Transmit safety**: transmit is off at startup and on shutdown; a change
  that could leave the sonar pinging needs a test.
- **History**: issue and PR numbers from before the move (in code, docs and
  commits) refer to `rolker/marine_tools`.
