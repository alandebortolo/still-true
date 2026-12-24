# Still True

ContextCon: Remember Everything (YugabyteDB / HackerEarth), theme 1, "One Memory, Every Coding Agent".
Status: plan only. Nothing here is built or measured yet.

## Problem

Shared memory spreads what one agent learned to every agent. It spreads a fact that stopped being true just as well:
the port that moved, the flag that was renamed, the decision that was reversed. In Meko a promoted memory that has gone
stale stays until an owner or maintainer deletes it by hand (docs, "Promote and share").

## Idea

A shared fact carries the command that proves it. Before an agent relies on the fact, the command runs.

- Exit 0: the fact is still true, the agent uses it.
- Exit 1: the fact is false. It is retired for every agent, and the trace says which command disproved it.
- Anything else (timeout, missing tool): unknown. The agent is told so; the fact is kept and flagged, never retired.

## Demo

1. Claude Code learns a fact in a repo and saves it to a Meko datapack with its check.
2. The repo changes.
3. Codex, in another session, asks for the fact. Without checks it follows the stale one and breaks the build. With
   checks the fact is retired, Codex learns the new value, and Claude Code gets the new value next time.

## Measurement

Same tasks, same agents, three arms: no memory, plain Meko, Meko with checks. A set of facts, some made stale by a later
commit. Report: tasks solved, tasks broken by a stale fact, tokens, seconds spent on checks. Publish every run,
including the ones where checks did not help.

## Risks to settle first

- A check is a command from shared memory, so another member of the datapack could run code on your machine. Checks need
  an allow-list and review before the first run. Without that this must not ship.
- Agents may write checks that always pass. Measure how many checks can fail at all.

## Submission checklist (17 Jan 2027, 14:30 BRT on HackerEarth; the landing page says 23:59 PT)

- [ ] Demo video under 5 minutes
- [ ] Presentation
- [ ] Demo link
- [ ] Public repository with setup instructions
- [ ] Meko: conversations, memory, learnings, knowledge base, artifacts, traces (30% of the score)
