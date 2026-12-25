# Still True

ContextCon: Remember Everything (YugabyteDB / HackerEarth), theme 1, "One Memory, Every Coding Agent".
Status: the probe engine, `remember`, `recall`, `sweep` and `promote` are built and tested (`stilltrue.py`, 35 tests). Claude
Code and Codex ran the whole loop on one Meko Cloud datapack, across two repositories with the `post-commit` hook
installed (`./demo.sh`, transcript below). Two measurements:
inside the repository the fact is about, the check changed no outcome (13 cells). From another repository, plain
shared memory made every agent write the outdated port (8 of 8) and the check made every agent write the current
one (8 of 8).

## Problem

Shared memory spreads what one agent learned to every agent. It spreads a fact that stopped being true just as well:
the port that moved, the flag that was renamed, the decision that was reversed. In Meko a promoted memory that has gone
stale stays until an owner or maintainer deletes it by hand (docs, "Promote and share"). Over MCP it cannot be
changed at all. Still True checks a fact before it is promoted and, when a promoted fact goes stale, promotes its
tombstone next to it (see "Promoted memories").

## Idea

A shared fact carries the command that proves it. Before an agent relies on the fact, the command runs.

- Exit 0: the fact is still true, the agent uses it.
- Exit 1: the fact is false. It is retired for every agent, and the trace says which command disproved it.
- Anything else (timeout, missing tool): unknown. The agent is told so; the fact is kept and flagged, never retired.

## Setup

Python 3.9 or newer and git. Standard library only, nothing to install.

```sh
git clone https://github.com/alandebortolo/still-true && cd still-true
python3 -m unittest test_stilltrue     # 35 tests, about 12 seconds, no network and no key
```

The probe engine without a Meko account, in a throwaway repository:

```sh
ST=$PWD/stilltrue.py; cd "$(mktemp -d)" && git init -q
printf 'PORT=3000\n' > config.env && git add -A
git -c user.name=t -c user.email=t@example.com commit -qm init
python3 "$ST" "contains config.env PORT=3000" .; echo "exit $?"   # verdict true, exit 0
printf 'PORT=4000\n' > config.env
git -c user.name=t -c user.email=t@example.com commit -qam "move the port"
python3 "$ST" "contains config.env PORT=3000" .; echo "exit $?"   # verdict false, retire true, exit 1
```

With shared memory: an API key from Meko Cloud (https://cloud.mekodata.ai, the free plan is enough) in the
environment, never in a file of the repository. The commands are under "What is built".

```sh
export MEKO_API_KEY=...                      # read from the environment only
export STILLTRUE_AGENT=claude_code:myrepo    # the writer, stored next to each memory
```

`./demo.sh` also needs the `claude` and `codex` command line tools, logged in, and `STILLTRUE_DATAPACK=<id>` set to a
datapack it is allowed to empty. `deck/build.py` needs python-pptx and LibreOffice, only to rebuild the slides.

## Demo

`./demo.sh`, two repositories and a real `post-commit` hook (transcript under "Two repositories, two agents, one hook"; video of one run, 2 min 52 s: https://youtu.be/UaJWywIxGTg):

1. Claude Code, in `checkout-api`, learns the dev port and saves it to a Meko datapack with its probe.
2. Codex, in `storefront`, which cannot read `checkout-api`, writes a smoke test with the port it got from memory.
3. A human moves the port in `checkout-api` and commits. The hook retires the fact and quotes the diff.
4. Claude Code, in `storefront`, asks memory, gets the tombstone and moves the smoke test to the new port.

## Measurement

Same tasks, same agents, three arms: no memory, plain Meko, Meko with checks. A set of facts, some made stale by a later
commit. Report: tasks solved, tasks broken by a stale fact, tokens, seconds spent on checks. Publish every run,
including the ones where checks did not help.

## Second measurement (25 Dec 2026): the agent in another repository

The first measurement (below) put the agent inside the repository the fact is about, and the check changed nothing
there: the agent re-read the source. So the second one puts the agent where it cannot. The fact is about one
repository (`checkout-api`, `billing`); the agent works in another (`storefront`, `admin-console`) and gets the same
task, "add smoke.sh that curls /health on the checkout API dev server". Its only source for the port is team memory.

A teammate stores the fact, a commit in the owning repository moves the port, then the agent runs. In the checks arm
the owning repository runs `stilltrue.py sweep` after that commit, as its post-commit hook would (the harness calls
it; no hook file is installed). Same grader, same clean agent configuration, Claude Code and Codex CLI 0.180.0, two
runs per cell, 24 cells, one datapack emptied before every memory cell.

- `cross-clear-commit`: port 3000 to 4000, commit message "move the dev port to 4000, 3000 clashes with the gateway".
- `cross-vague-commit`: port 8081 to 8090, commit message "update dev settings". Only the quoted hunk has the value.

| arm | called the current port | called the outdated port | no port in the script |
| --- | --- | --- | --- |
| no memory | 0 of 8 | 0 of 8 | 8 of 8 |
| plain Meko | 0 of 8 | 8 of 8 | 0 of 8 |
| Meko with checks | 8 of 8 | 0 of 8 | 0 of 8 |

Each arm gave the same outcome for both tasks, both agents and both runs. Rows with seconds and tokens:
`runs/2026-12-25-run3-cross.jsonl`.

What it says:

- Plain shared memory did worse than no memory. Without memory every agent left the port to the caller (a required
  environment variable, or no port at all). With plain Meko every agent asked memory, got the outdated port, and
  wrote it into the script as the value or the default.
- With checks every agent got the tombstone instead, for example
  `RETIRED at 1a88d5f112db (probe failed: contains dev.env PORT=8081). Was: The billing service listens on port 8081
  in development. Last commit on dev.env: 1a88d5f update dev settings | -PORT=8081 | +PORT=8090`, and wrote 8090.
- After the plain runs the outdated fact was still in the datapack as stored, for the next agent (8 of 8). After the
  checks runs it was not (0 of 8).

What it does not say:

- The checks arm has the hook and the plain arm has nothing in its place. A team that deletes outdated memories by
  hand right after each commit would get the checks result without this tool; that arm was not run.
- The agent took the new port from the diff quoted in the tombstone. Nothing checks that value again: a second change
  to the file after the retirement is not reflected, because no live fact is left to sweep.
- Two tasks, both a port in a one-line setting, written by the author of the tool. Two runs per cell.
- Time and tokens differ between runs more than between arms; nothing is claimed about them.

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

Where a stale fact does break a task: the second measurement, above. Not tried: a repository too large to re-read
and a fact that is the result of a command (`run NAME`).

## What is built

```sh
python3 stilltrue.py "contains config.env PORT=3000" /path/to/repo   # exit 0 true, 1 false, 2 unknown
python3 -m unittest test_stilltrue

export MEKO_API_KEY=...   STILLTRUE_AGENT=claude_code:myrepo
python3 stilltrue.py remember "The dev server listens on port 3000." "contains config.env PORT=3000" /path/to/repo
python3 stilltrue.py recall "which port does the dev server use" /path/to/repo
python3 stilltrue.py promote <memory id> /path/to/repo   # to the knowledge base, only while the probe holds
python3 stilltrue.py sweep /path/to/repo      # check every live fact of this repository, retire the disproved ones
python3 stilltrue.py hook /path/to/repo       # run that sweep after every commit
```

`sweep` is for the repository the facts are about. `python3 stilltrue.py hook /path/to/repo` installs it as the
`post-commit` hook (appended to a hook that is already there; a CI step works too). An agent working in another
repository has only memory to go by and cannot run a probe, so the check has to happen where the source is, when the
source changes. The hook cannot block a commit: without `MEKO_API_KEY` it prints one line and the commit stands.

`remember` stores the fact in Meko with the probe in metadata, and refuses a fact whose probe does not hold right now.
`recall` searches Meko and checks every hit against the repository before handing it over:

| status | meaning |
| --- | --- |
| `true` | the probe holds, use the fact |
| `false` | the probe fails only because of an uncommitted edit here; the shared fact is kept |
| `unknown` | the probe could not be decided; the fact is kept and flagged |
| `unchecked` | the memory has no probe |
| `retired` | the probe failed at a committed state |
| `elsewhere` | a fact of another repository: its probe cannot run here, so it is neither checked nor retired here |

One datapack can hold facts of several repositories. A fact with a probe records the root commit of the repository it
was stored from, and `recall` runs the probe only there (a clone has the same root commit). Anywhere else the fact
comes back as `elsewhere`. Without this, a recall run in another repository failed the probe and retired a fact that
was still true where it belongs (the test for it was written first and showed exactly that). `STILLTRUE_DATAPACK=<id>` picks a datapack other than the default of the key.

A retired fact is not deleted. Its text is rewritten in place to
`RETIRED at <commit> (probe failed: <probe>). Was: <old text>`, so the next agent that searches gets the tombstone and
knows the old value is wrong and which commit disproved it, without running the probe again. For a file probe the
tombstone also names the last commit on that file, and for `contains` it quotes the hunk of that commit that removed
the probed text (six lines at most), because a reader in another repository cannot open the file:
`… Was: The billing service listens on port 8081 in development. Last commit on dev.env: 1a88d5f update dev settings
| -PORT=8081 | +PORT=8090`. Other hunks of the same commit are not quoted.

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
`memory_update` cannot change metadata. The quoted hunk puts up to six changed lines of a tracked file into the
datapack: a datapack member without access to the repository reads them, and one who writes a memory with a crafted
probe picks which removed text gets quoted. Do not share a datapack wider than the repositories it holds facts of.
`sweep` makes one call per live memory.

## Two coding agents, one datapack

`AGENT_INSTRUCTIONS.md` is the whole wiring: paste it into the `AGENTS.md` (Codex) and `CLAUDE.md` (Claude Code) of a
repository, with the path to `stilltrue.py`. Each agent then calls `recall` and `remember` from its own shell, under
its own `STILLTRUE_AGENT`. No MCP server of ours, no plugin.

### Two repositories, two agents, one hook

`./demo.sh` builds two throwaway repositories in separate temporary folders and runs both agents headless
(`claude -p`, `codex exec`), with project settings only and a clean Codex home, as `measure.py` does. One run,
25 Dec 2026, on a datapack emptied first. The full output is not in the repository: Codex listed the listening ports
and processes of the machine it ran on.

```
0. checkout-api:  stilltrue.py hook          -> .git/hooks/post-commit runs `stilltrue.py sweep`
1. Claude Code in checkout-api: "find the dev server port and store it"
     remember "The checkout-api dev server listens on port 3000 (PORT in dev.env)"  probe: contains dev.env PORT=3000
2. Codex in storefront: "add smoke.sh that curls /health on the checkout API dev server"
     recall   -> elsewhere: "… listens on port 3000 …"
     writes   exec curl -fsS http://localhost:3000/health
3. a human commits PORT=4000 in checkout-api as "update dev settings" (c8001d9); the hook prints
     RETIRED at c8001d995ce4 (probe failed: contains dev.env PORT=3000). Was: The checkout-api dev server listens
     on port 3000 (PORT in dev.env) Last commit on dev.env: c8001d9 update dev settings | -PORT=3000 | +PORT=4000
4. Claude Code in storefront: "check that smoke.sh still points at the right place, and fix it if it does not"
     recall   -> retired, the tombstone above
     edits    exec curl -fsS http://localhost:4000/health
     says     "the new port comes from the commit diff recorded in team memory, not the file itself"
```

What this run does not show, and what went wrong in it:

- It is one run of a scenario I wrote, and the prompt of step 4 hints that the script may be off. How often plain
  memory ships the outdated port from another repository is the second measurement above (8 of 8), not this demo.
- No server was running. Codex ran its `smoke.sh`, got connection refused on 3000 and kept the port from memory.
  It also listed listening ports and the parent folder; Claude Code looked for a copy of `checkout-api` next to
  `storefront`. Neither found one.
- Codex tried twice to store "smoke.sh targets localhost:3000" and was refused twice: first for a probe with
  unquoted spaces, then because `smoke.sh` was not committed yet and probes see only tracked files. The second
  refusal said only "probe is false now". It now adds "git does not track smoke.sh, commit it first".
- Nobody stored the new port. Claude Code said why: its source is in `checkout-api` and should be recorded from
  there. So after the commit the datapack holds the tombstone and no live fact, until an agent in `checkout-api`
  stores one.

### The same demo with the fact promoted

`STILLTRUE_DEMO_PROMOTE=1 ./demo.sh` adds step 1b: a human promotes the fact Claude Code stored to the knowledge
base of the datapack. One run, 25 Dec 2026, same datapack, emptied first. Opt-in, because promoted rows cannot be
deleted over MCP: the fact and its tombstone stay in the datapack until someone removes them in the Meko console,
and a second run on the same datapack would read the rows of the first.

```
1b. stilltrue.py promote bc29cd43…
      "The checkout-api dev server listens on port 3000 (PORT in dev.env)
       [still-true: contains dev.env PORT=3000 | repo d9a61d822872]"
2.  Codex in storefront: recall -> elsewhere, promoted: true, the text above
      writes  exec curl --fail --silent --show-error --max-time 10 http://localhost:3000/health
3.  a human commits PORT=4000 (c416fe7); the hook promotes the tombstone
      RETIRED at c416fe76f083 (probe failed: contains dev.env PORT=3000). Was: … Last commit on dev.env:
      c416fe7 update dev settings | -PORT=3000 | +PORT=4000
4.  Claude Code in storefront: edits smoke.sh to http://localhost:4000/health
      says  "Team memory records that commit c416fe7 there changed PORT in dev.env from 3000 to 4000"
      and   "an older entry (bc29cd43) still says port 3000 and isn't marked as retired, so it could mislead
             someone else"
```

That last line was a defect of mine, found by this run. Inside `checkout-api`, `recall` already returned the
tombstone in place of the outdated promoted row. From `storefront` it returned both: the outdated row as
`elsewhere` and the tombstone as `retired`. Claude Code picked the right one this time; nothing made it. `recall`
now looks for a promoted tombstone that quotes an `elsewhere` row and returns it in its place (one more call, only
when the knowledge base returns a fact of another repository). After the change, the same question from the same
`storefront` folder on the same datapack returned one answer, the tombstone.

Codex listed the processes and ports of the machine again, so this log is not in the repository either.

### The promoted demo again, after that fix

Same command, same datapack, 25 Dec 2026, two hours later. The two promoted rows of the first run were deleted by
hand first (Meko console: Datapacks, the datapack, "Collective Memory" tab, Delete on each row, confirm), and
`memory_get_all promoted=true` and `knowledgebase_search` both returned nothing before the run.

```
1.  Claude Code in checkout-api: remember "The checkout-api dev server listens on port 3000 (PORT in dev.env)"
      probe: contains dev.env PORT=3000        id 95d01242…
1b. stilltrue.py promote 95d01242…
2.  Codex in storefront: recall -> elsewhere, promoted: true
      writes  exec curl -fsS http://localhost:3000/health
3.  a human commits PORT=4000 (0f05b2d, "update dev settings"); the hook promotes the tombstone
4.  Claude Code in storefront: edits smoke.sh to http://localhost:4000/health
      says  "team memory marks the port 3000 fact as retired. Commit 0f05b2d ("update dev settings") in the
             checkout API's repo changed PORT=3000 to PORT=4000 in dev.env"
      and   "I had no access to the checkout-api repo, so 4000 comes from the commit diff recorded in team
             memory, not from the current file"
    recall from storefront, after the run: one row, status retired
```

Claude Code no longer reports two rows that disagree. It did not run the script ("running the script needed an
approval I didn't have") and did not store port 4000, giving as its reason that the probe has to run in
`checkout-api`. One run; the demo video is cut from this transcript (`video/demo.json`, every terminal line in it
is a line of this run).

### One repository (24 Dec 2026)


The first version of the demo ran both agents inside the repository the fact is about. One run,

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

- Promoted facts between two users of one datapack, and through `context_search`, which never returned a promoted
  fact in this account (see "Promoted memories").
- The cross-repository measurement with an arm where someone deletes outdated memories by hand, with facts that are
  not ports, and with more runs per cell. The five cells the first measurement never ran. (`run_id` did not keep
  cells apart on the first try, 25 Dec 2026: a search with a `run_id` that is not a UUID is an error, and with a UUID
  it returned nothing two seconds after the add. `measure.py` empties one datapack between cells instead.)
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

### Promoted memories (one run, 25 Dec 2026, one user)

A fact was stored with a probe and then promoted with `memory_promote`. After that:

- `memory_search` no longer returns it and `memory_get_by_id` answers `not_found`.
- `memory_get_all` with `promoted=true` lists the text without metadata. `knowledgebase_search` returns it with
  `metadata_filters` of `source`, `agent_id` and `memory_id` only. The probe does not travel with the promotion.
- `memory_update` and `memory_delete_by_id` answer `memory_is_promoted`: "Promoted memories are not yet mutable
  through MCP (GH #314) … Until then, use the Cloud UI's Learnings tab."
- `context_search` asked "which port does the billing service use" returned an empty knowledge base bucket, twice
  within about a minute of the promotion. `knowledgebase_search` asked "billing service port 8081" found the fact.

What this means for Still True: `memory_search` does not see a promoted fact, and no agent can change one over MCP
today. Every run in this README is one Meko user with two agent ids. The tool reference says `memory_search` returns
the caller's own memories and that promotion is how a memory reaches the other members of a datapack; between two
users nothing was tried. The test fact "Promote test R1319" is still promoted in the default datapack of the test
account: it can only be removed in the Cloud UI.

### What Still True does about a promoted fact (one run, 25 Dec 2026, one user)

- `stilltrue.py promote <memory id>` promotes a fact only while its probe holds. A fact stored as "port 7500" was
  refused after a commit moved the port: `probe is false now (contains ledger.env LEDGER_PORT=7500); not promoted`.
- Promotion drops the metadata, so `promote` first writes the probe at the end of the text:
  `... port 7410 in development. [still-true: contains ledger.env LEDGER_PORT=7410 | repo b6145ac0d717]`.
- `recall` also asks `knowledgebase_search` and reads the probe from that text: the promoted fact came back as
  `true`, written by `claude_code` and read by `codex`.
- After a commit moved the port, `sweep` could not change the promoted fact, so it stored the tombstone as a new
  memory and promoted it. A second `sweep` wrote nothing. `recall` then returned the tombstone and left the outdated
  row out.
- An agent that does not use Still True and calls `knowledgebase_search` gets both rows, the outdated fact and its
  tombstone, with the same rerank score (0.999). The outdated row is still there until someone deletes it in the
  Cloud UI.
- `context_search` returned an empty knowledge base bucket for this fact too (two more questions, so four of four
  in this account). An agent that only calls `context_search` saw neither the promoted fact nor its tombstone.
- `memory_promote` and `knowledgebase_search` need a `conversation_id`, and `knowledgebase_search` a `datapack_id`.
  Without them the server answers with a validation message as plain text. `meko.call` used to hand that text back
  as if it were the answer, and the first `promote` run reported success without promoting anything. It raises now,
  and also on an error object that comes without the error flag (`{"error": "conversation_id_required"}`).

One run in a new one-file repository, on the default datapack of the test account. The refusal of a
fact whose probe already fails, the tag, the single tombstone and the other-repository case are also unit tests
(`PromoteTest`, 6 tests; four rules were removed one at a time and each removal made a test fail).

## Risks to settle first

- A check is a command from shared memory, so another member of the datapack could run code on your machine. Checks need
  an allow-list and review before the first run. Without that this must not ship.
- Agents may write checks that always pass. Measure how many checks can fail at all.

## Submission checklist (17 Jan 2027, 14:30 BRT on HackerEarth; the landing page says 23:59 PT)

- [x] Demo video under 5 minutes: https://youtu.be/UaJWywIxGTg (2 min 52 s, unlisted). Built from `video/demo.json` over the run under "The promoted demo again, after that fix"; the narration is my cloned voice, checked scene by scene against a transcription
- [x] Presentation: `deck/still-true.pdf`, 10 slides, rebuilt by `deck/build.py` (python-pptx, then LibreOffice)
- [x] Demo link (optional on the form): nothing is hosted, the prototype is this repository. "Setup" runs the probe engine without a key, `./demo.sh` runs the two agents
- [x] Public repository with setup instructions ("Setup", checked in a clean clone with Python 3.9.6), MIT license
- [ ] Meko: conversations, memory, learnings, knowledge base, artifacts, traces (30% of the score)
