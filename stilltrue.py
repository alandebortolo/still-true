"""Still True: check a shared fact against the repository before an agent relies on it.

A fact in shared memory carries a probe, never a command line. Probes:

    exists PATH | missing PATH | contains PATH TEXT | lacks PATH TEXT | run NAME

File probes see only what git tracks, inside the repository, so every teammate gets the same
answer and an untracked secret cannot be read through someone else's memory. `run NAME` executes
the argv the repository itself lists under NAME in a committed .stilltrue.json.
"""
import functools
import json
import os
import shlex
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ALLOW_LIST = ".stilltrue.json"
MAX_BYTES = 1_000_000
TIMEOUT = 30
ARITY = {"exists": 1, "missing": 1, "contains": 2, "lacks": 2, "run": 1}


@dataclass
class Result:
    verdict: str  # "true" | "false" | "unknown"
    reason: str
    retire: bool = False  # false at a committed state: safe to retire for every agent
    head: str = ""


def _git(repo, *args):
    env = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env)


def _tracked_file(repo, rel):
    """Path of a tracked, present, regular file inside the repo; None if git does not track it."""
    if _git(repo, "ls-files", "--error-unmatch", "--", rel).returncode != 0:
        return None
    path = repo / rel
    return path if path.is_file() else None


def check(probe, repo="."):
    repo = Path(repo).resolve()
    try:
        op, *args = shlex.split(probe)
    except ValueError as e:
        return Result("unknown", f"cannot parse probe: {e}")
    if ARITY.get(op) != len(args):
        return Result("unknown", f"not a probe: {probe!r}")
    head = _git(repo, "rev-parse", "HEAD").stdout.strip()
    if not head:
        return Result("unknown", "not a git repository with a commit")

    if op == "run":
        if _git(repo, "diff", "--quiet", "HEAD", "--", ALLOW_LIST).returncode != 0:
            return Result("unknown", f"{ALLOW_LIST} differs from HEAD", head=head)
        try:
            argv = json.loads((repo / ALLOW_LIST).read_text())["commands"][args[0]]
            done = subprocess.run(
                argv, cwd=repo, timeout=TIMEOUT, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
            return Result("unknown", f"run {args[0]}: {type(e).__name__}", head=head)
        if done.returncode not in (0, 1):
            return Result("unknown", f"run {args[0]} exited {done.returncode}", head=head)
        ok, pathspec = done.returncode == 0, []
    else:
        rel = args[0]
        target = Path(os.path.normpath(repo / rel))
        # resolve() != target means a symlink on the way: it could point at an untracked file
        if os.path.isabs(rel) or not target.is_relative_to(repo) or (repo / rel).resolve() != target:
            return Result("unknown", "path leaves the repository or goes through a symlink", head=head)
        path = _tracked_file(repo, rel)
        if op in ("exists", "missing"):
            ok = (path is not None) == (op == "exists")
        elif path is None:
            ok = op == "lacks"
        elif path.stat().st_size > MAX_BYTES:
            return Result("unknown", f"{rel} is larger than {MAX_BYTES} bytes", head=head)
        else:
            ok = (args[1] in path.read_text(errors="replace")) == (op == "contains")
        pathspec = ["--", rel]

    if ok:
        return Result("true", probe, head=head)
    # an uncommitted edit disproves the fact here only; the team still has the old code
    committed = _git(repo, "diff", "--quiet", "HEAD", *pathspec).returncode == 0
    return Result("false", probe, retire=committed, head=head)


RETIRED = "RETIRED at "


def repo_id(repo):
    """Root commit: the same in every clone, so one datapack can hold facts of several repositories."""
    # shortcut: a shallow clone has another root and sees no facts; use the remote URL if teams clone shallow
    return _git(repo, "rev-list", "--max-parents=0", "HEAD").stdout.strip().split("\n")[-1]


def remember(text, probe, repo=".", *, call, conversation_id, agent_id):
    """Store a fact with its probe. Refused unless the probe holds now: a check that never held proves nothing."""
    now = check(probe, repo)
    if now.verdict != "true":
        raise ValueError(f"probe is {now.verdict} now ({now.reason}); not stored")
    # Meko takes metadata as a JSON string
    meta = json.dumps({"still_true": probe, "head": now.head, "repo": repo_id(repo)})
    return call("memory_add", text=text, conversation_id=conversation_id, agent_id=agent_id, metadata=meta)


def recall(query, repo=".", *, call, conversation_id, agent_id, limit=5):
    """Search shared memory and check each hit against the repo before handing it over.

    status: true | false (here only, uncommitted edit) | unknown | unchecked (no probe) | retired.
    A fact with a probe is returned only in the repository it was stored from (same root commit).
    A fact disproved at a committed state is rewritten in place as a tombstone naming the probe and
    the commit, so every agent sees why it was retired. Meko keeps the metadata on update.
    """
    found = call("memory_search", query=query, conversation_id=conversation_id, agent_id=agent_id, limit=limit)
    out, here = [], repo_id(repo)
    for m in found["results"]:
        meta = m.get("metadata") or {}
        text, probe = m["memory"], meta.get("still_true")
        if probe and meta.get("repo") != here:
            continue  # a probe of another repository would fail here and retire a fact that is true there
        if text.startswith(RETIRED):
            status = "retired"
        elif not probe:
            status = "unchecked"
        else:
            now = check(probe, repo)
            status = now.verdict
            if now.retire:
                status, text = "retired", f"{RETIRED}{now.head[:12]} (probe failed: {probe}). Was: {text}"
                call("memory_update", memory_id=m["id"], text=text, conversation_id=conversation_id, agent_id=agent_id)
        out.append({"status": status, "text": text, "probe": probe, "by": m.get("agent_id"), "id": m["id"]})
    return out


USAGE = """usage: stilltrue.py '<probe>' [repo]
       stilltrue.py remember '<fact>' '<probe>' [repo]
       stilltrue.py recall '<question>' [repo]
remember/recall need MEKO_API_KEY; STILLTRUE_AGENT names the agent (default cli:still-true);
STILLTRUE_DATAPACK picks a datapack other than the default of the key."""

if __name__ == "__main__":
    verb, n = (sys.argv[1], len(sys.argv) - 2) if len(sys.argv) > 1 else ("", 0)
    if verb in ("remember", "recall") and n in ((2, 3) if verb == "remember" else (1, 2)):
        import uuid

        import meko

        pack = os.environ.get("STILLTRUE_DATAPACK")  # default: the datapack of the API key
        who = dict(call=functools.partial(meko.call, datapack_id=pack) if pack else meko.call,
                   conversation_id=str(uuid.uuid4()),  # Meko wants a UUID here
                   agent_id=os.environ.get("STILLTRUE_AGENT", "cli:still-true"))
        try:
            print(json.dumps((remember if verb == "remember" else recall)(*sys.argv[2:], **who), indent=1))
        except ValueError as e:
            sys.exit(str(e))
    elif verb not in ("", "remember", "recall") and n in (0, 1):
        result = check(*sys.argv[1:])
        print(json.dumps(asdict(result)))
        sys.exit({"true": 0, "false": 1}.get(result.verdict, 2))
    else:
        sys.exit(USAGE)

