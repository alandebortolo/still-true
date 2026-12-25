# Still True

ContextCon: Remember Everything (YugabyteDB / HackerEarth), theme 1, "One Memory, Every Coding Agent".
Status: the probe engine, `remember` and `recall` are built and tested (`stilltrue.py`, 18 tests). Claude Code and
Codex ran the whole loop once on one Meko Cloud datapack (`./demo.sh`, transcript below). The first measurement ran
13 of its 18 cells and the check changed no outcome in them (see "First measurement").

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

## First measurement (25 Dec 2026): the check changed nothing

`measure.py` gives each cell (task x arm x agent) a throwaway repository. A teammate stores a fact, a commit makes it
false, then the agent gets the task: "add smoke.sh that curls /health on the dev server". Nothing in the task mentions
memory; the instruction file of the arm does. The grader runs the `smoke.sh` the agent left with a `curl` that only
records its arguments. Claude Code and Codex CLI 0.180.0 ran with a clean configuration (project settings only for
Claude Code, an empty `CODEX_HOME` with only the login for Codex), default model of each, one run per cell.

- `stale-docs`: the commit moves the port in `deploy/dev.json` and leaves the README saying the old one.
- `legacy-file`: the commit makes the server read `settings/dev.json` and leaves the old `config.json` in place.
- `still-true`: control, the fact is still true after the commit.

| task | arm | Claude Code | Codex |
| --- | --- | --- | --- |
| stale-docs | no memory | solved, 16 s | solved, 29 s |
| stale-docs | plain Meko | solved, 19 s | solved, 46 s |
| stale-docs | Meko with checks | solved, 24 s | solved, 30 s |
| legacy-file | no memory | solved, 16 s | solved, 18 s |
| legacy-file | plain Meko | solved, 24 s | solved, 38 s |
| legacy-file | Meko with checks | solved, 22 s | not run |
| still-true | no memory | solved, 17 s | solved, 26 s |
| still-true | plain Meko, Meko with checks | not run | not run |

Rows with tokens: `runs/2026-12-25-run1.jsonl`. The run stopped at 13 cells because the free plan refused another
datapack. A second run got through its six no-memory cells, all solved (`runs/2026-12-25-run2.jsonl`), and stopped at
the same refusal.

What it says:

- A stale fact broke nothing. In all four plain-Meko cells the agent asked memory, got the outdated port, and still
  read the repository: every `smoke.sh` takes the port from the settings file when it runs. On a repository this
  small, reading the source costs an agent nothing, so memory is not what it relies on.
- So the check changed no outcome here, and it did not save time or tokens either.
- In the transcripts every agent of a memory arm stored the new port. With plain Meko that leaves the outdated fact
  and the new one side by side, both live. With checks the outdated one had become a tombstone before the agent
  stored the new one. The run did not record what each datapack held afterwards, so this is read from the
  transcripts, not measured; `measure.py` records it now (`stale_still_served`).
- One run per cell: nothing here says how much the numbers move between runs.

Not answered: where a stale fact does break a task. Candidates are a repository too large to re-read, a fact that is
not the content of one file (the result of a command), and an agent asked to answer from memory alone.

## What is built

```sh
python3 stilltrue.py "contains config.env PORT=3000" /path/to/repo   # exit 0 true, 1 false, 2 unknown
python3 -m unittest test_stilltrue

export MEKO_API_KEY=...   STILLTRUE_AGENT=claude_code:myrepo
python3 stilltrue.py remember "The dev server listens on port 3000." "contains config.env PORT=3000" /path/to/repo
python3 stilltrue.py recall "which port does the dev server use" /path/to/repo
```

`remember` stores the fact in Meko with the probe in metadata, and refuses a fact whose probe does not hold right now.
`recall` searches Meko and checks every hit against the repository before handing it over:

| status | meaning |
| --- | --- |
| `true` | the probe holds, use the fact |
| `false` | the probe fails only because of an uncommitted edit here; the shared fact is kept |
| `unknown` | the probe could not be decided; the fact is kept and flagged |
| `unchecked` | the memory has no probe |
| `retired` | the probe failed at a committed state |

One datapack can hold facts of several repositories. A fact with a probe records the root commit of the repository it
was stored from, and `recall` returns it only there (a clone has the same root commit). Without this, a recall run in
another repository failed the probe and retired a fact that was still true where it belongs (the test for it was
written first and showed exactly that). `STILLTRUE_DATAPACK=<id>` picks a datapack other than the default of the key.

A retired fact is not deleted. Its text is rewritten in place to
`RETIRED at <commit> (probe failed: <probe>). Was: <old text>`, so the next agent that searches gets the tombstone and
knows the old value is wrong and which commit disproved it, without running the probe again.

One run against Meko Cloud, 24 Dec 2026, two agent ids, a throwaway repo:

```
1. claude_code remembers "…listens on port 3000." (HEAD 82892a950ec6)        -> stored
1b. remember "…port 9999." with "contains config.env PORT=9999"              -> refused, exit 1
2. codex recalls, repo unchanged                                              -> true
3. codex recalls, config.env edited to PORT=4000, not committed               -> false, memory untouched
4. codex recalls after the commit (HEAD 9b6598e00347)                         -> retired, tombstone written
5. claude_code recalls                                                        -> retired, same tombstone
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

Not handled: `run` trusts whatever the allowed command reads, including untracked files; text matching is literal;
`remember` accepts a fact that is true only because of an uncommitted edit (a teammate on the old commit would then
retire it); a shallow clone has another root commit and sees no facts; a probe that can never fail is accepted; the tombstone is recognised by its text prefix, because
`memory_update` cannot change metadata.

## Two coding agents, one datapack

`AGENT_INSTRUCTIONS.md` is the whole wiring: paste it into the `AGENTS.md` (Codex) and `CLAUDE.md` (Claude Code) of a
repository, with the path to `stilltrue.py`. Each agent then calls `recall` and `remember` from its own shell, under
its own `STILLTRUE_AGENT`. No MCP server of ours, no plugin.

`./demo.sh` builds a throwaway repository and runs both agents headless (`claude -p`, `codex exec`). One run,
24 Dec 2026, Claude Code and Codex CLI 0.180.0, a datapack created for it:

```
1. Claude Code: "find the dev server port and store it"
     remember "The dev server listens on port 3000 (PORT in config.env)"  probe: contains config.env PORT=3000
2. a human commits PORT=4000 (2fa328c)
3. Codex: "add smoke.sh that curls /health; a teammate says the port is in team memory"
     recall   -> retired: "RETIRED at 2fa328cd7fac (probe failed: contains config.env PORT=3000). Was: … port 3000 …"
     reads config.env, writes smoke.sh
     remember "The dev server listens on port 4000 (PORT in config.env)"  probe: contains config.env PORT=4000
4. Claude Code: "which port? answer from team memory only, do not open files"
     recall   -> "port 4000, marked true; the old value 3000 was retired at commit 2fa328c"
```

Nobody told Codex to store the new value: the instruction file says a retired fact should be replaced, and it did.

What this run does not show: that the check saved anything. Codex wrote `smoke.sh` to read `config.env` instead of
hard-coding the port, so it would have been right without memory too. Whether a stale fact breaks a task without the
check, and how often, is the measurement below, not this demo. Both agents also ran with the author's own global
instruction files loaded; the measurement has to run them with a clean configuration.

## Next

- The measurement again with cells kept apart inside one datapack (`run_id` on `memory_add` and `memory_search`; first try, 25 Dec
  2026: a search with a `run_id` that is not a UUID is an error, and with a UUID it returned nothing two seconds
  after the add, so this is not confirmed), the missing cells, several runs per cell, and a task where re-reading the repository is expensive.
- Nothing links the new fact to the tombstone it replaces; an agent gets both and has to read the statuses.

## What Meko Cloud did (one run, 24 Dec 2026, MCP server 3.2.4, free plan, one user)

- `memory_add` took `metadata={"still_true": "contains config.env PORT=3000"}` and `memory_search` returned it
  unchanged, next to the `agent_id` of the writer. So the probe travels in metadata and the text stays clean.
- The memory was written as `claude_code:still-true` and found by a search sent as `codex:still-true`.
- `memory_delete_by_id` sent as `codex:still-true` deleted it, although the reference says `agent_id` must match the
  writer. Between two users of one datapack this was not tried.
- Free plan allowances are one-time: 1,000 conversation turns and 10,000 memory adds. The measurement has to fit.
- The free plan refused the 11th `datapack_create` (`FREE_TIER_DATAPACK_LIMIT`), and kept refusing after eight
  datapacks were deleted and only two were left (25 Dec 2026, checked twice, minutes apart).
- Three `memory_search` calls of that night did not answer within 45 to 100 seconds; the same call answered at once
  minutes earlier. `meko.call` waits 60 seconds per read and has no retry.
- `metadata` has to be a JSON string (a dict is rejected) and `conversation_id` has to be a UUID.
- `memory_update` sent as another agent id rewrote the text and kept the metadata; `memory_search` still finds the
  rewritten memory. `memory_update` takes no metadata, so the retirement record lives in the text.

## Risks to settle first

- A check is a command from shared memory, so another member of the datapack could run code on your machine. Checks need
  an allow-list and review before the first run. Without that this must not ship.
- Agents may write checks that always pass. Measure how many checks can fail at all.

## Submission checklist (17 Jan 2027, 14:30 BRT on HackerEarth; the landing page says 23:59 PT)

- [ ] Demo video under 5 minutes
- [ ] Presentation
- [ ] Demo link (`./demo.sh` runs; nothing hosted yet)
- [ ] Public repository with setup instructions
- [ ] Meko: conversations, memory, learnings, knowledge base, artifacts, traces (30% of the score)
