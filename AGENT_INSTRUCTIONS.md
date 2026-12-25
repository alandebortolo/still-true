## Team memory (Still True)

Coding agents in this repository share facts through one Meko datapack. A shared fact carries a probe that proves it.

- Before you rely on, or go looking for, a fact about this repository (a port, a path, a flag, a command),
  ask team memory first: `python3 stilltrue.py recall "<question>"`
  - `true`: the probe holds right now, use the fact.
  - `retired`: the old value is wrong since the commit named in the text. Read the repository for the current value.
  - `false`: an uncommitted edit of yours contradicts the fact. The team still has the old value.
  - `elsewhere`: a fact of another repository. Its probe cannot run here; that repository retires it on commit
    (`stilltrue.py sweep`), so a live one is the current value as far as the team knows.
  - `unknown`, `unchecked`: nobody verified it. Check for yourself.
- When you learn a durable fact about this repository, or find the value that replaces a retired one, store it:
  `python3 stilltrue.py remember "<fact>" "<probe>"`
  - Probes: `exists PATH`, `missing PATH`, `contains PATH TEXT`, `lacks PATH TEXT`, `run NAME` (a name listed in the
    committed `.stilltrue.json`). Paths are relative to the repository root.
  - Pick the probe that fails the day the fact stops being true. A fact whose probe does not hold now is refused.
- To share a fact with the whole team, never call `memory_promote` yourself: use
  `python3 stilltrue.py promote <memory id>` (the id `remember` printed). It refuses a fact whose probe fails now.
