"""Still True: check a shared fact against the repository before an agent relies on it.

A fact in shared memory carries a probe, never a command line. Probes:

    exists PATH | missing PATH | contains PATH TEXT | lacks PATH TEXT | run NAME

File probes see only what git tracks, inside the repository, so every teammate gets the same
answer and an untracked secret cannot be read through someone else's memory. `run NAME` executes
the argv the repository itself lists under NAME in a committed .stilltrue.json.
"""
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


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: stilltrue.py '<probe>' [repo]")
    result = check(*sys.argv[1:])
    print(json.dumps(asdict(result)))
    sys.exit({"true": 0, "false": 1}.get(result.verdict, 2))
