# Still True

ContextCon: Remember Everything (YugabyteDB / HackerEarth), theme 1, "One Memory, Every Coding Agent".
Status: the probe engine is built and tested (`stilltrue.py`, 9 tests). The Meko round trip was tried once by hand
(below). `remember` and `recall` are not built and nothing is measured.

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

## What is built

```sh
python3 stilltrue.py "contains config.env PORT=3000" /path/to/repo   # exit 0 true, 1 false, 2 unknown
python3 -m unittest test_stilltrue
```

The first risk below is settled this way: shared memory never carries a command line. It carries a probe.

| Probe | True when |
| --- | --- |
| `exists PATH` / `missing PATH` | git tracks the file and it is there / it is not |
| `contains PATH TEXT` / `lacks PATH TEXT` | the tracked file has the literal text / does not |
| `run NAME` | the argv listed under NAME in the committed `.stilltrue.json` exits 0 |

- File probes see only what git tracks, inside the repository, never through a symlink. An untracked `.env` does not
  exist for a probe, so a teammate cannot read it bit by bit through a memory, and every member gets the same answer.
- `run NAME` takes its argv from `.stilltrue.json` as committed at HEAD. A local edit to that file makes the verdict
  unknown. Exit 0 is true, exit 1 is false, anything else (timeout, missing tool, other exit code) is unknown.
- A fact that is false only because of an uncommitted edit is false here and is not retired: the team still has the
  old code. `retire` is set only when the probe fails against a committed state, and the result names the commit.
- Each of these rules has a test, and removing any one of six of them makes the suite fail (checked by hand,
  24 Dec 2026).

Not handled: `run` trusts whatever the allowed command reads, including untracked files; text matching is literal.

## Next

- `remember` and `recall` commands on top of the engine and `meko.py`, then the three-arm measurement.
- Retirement has to leave a record of the probe and the commit that disproved the fact. Deleting leaves none.

## What Meko Cloud did (one run, 24 Dec 2026, MCP server 3.2.4, free plan, one user)

- `memory_add` took `metadata={"still_true": "contains config.env PORT=3000"}` and `memory_search` returned it
  unchanged, next to the `agent_id` of the writer. So the probe travels in metadata and the text stays clean.
- The memory was written as `claude_code:still-true` and found by a search sent as `codex:still-true`.
- `memory_delete_by_id` sent as `codex:still-true` deleted it, although the reference says `agent_id` must match the
  writer. Between two users of one datapack this was not tried.
- Free plan allowances are one-time: 1,000 conversation turns and 10,000 memory adds. The measurement has to fit.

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
