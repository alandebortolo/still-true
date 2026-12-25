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
import re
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
    untracked = op != "run" and path is None and (repo / rel).exists()
    why = f"; git does not track {rel}, commit it first" if untracked else ""
    return Result("false", probe + why, retire=committed, head=head)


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


def _tombstone(repo, head, probe, text):
    """What replaces a disproved fact. A reader in another repository cannot open the file, so the tombstone
    names the commit that last touched it and, for `contains`, quotes the hunk that removed the probed text."""
    stone = f"{RETIRED}{head[:12]} (probe failed: {probe}). Was: {text}"
    op, *args = shlex.split(probe)
    if op == "run":
        return stone
    log = _git(repo, "log", "-1", "--format=%h %s", "-p", "-U0", "--", args[0]).stdout.splitlines()
    if not log:
        return stone
    stone += f" Last commit on {args[0]}: {log[0]}"
    if op == "contains":  # only that hunk: the rest of the commit stays in the repository
        hunks = "\n".join(log[1:]).split("\n@@")[1:]
        for hunk in hunks:
            lines = [ln[:200] for ln in hunk.splitlines()[1:] if ln[:1] in "+-"]
            if any(ln[0] == "-" and args[1] in ln for ln in lines):
                return stone + " | " + " | ".join(lines[:6])
    return stone


def _retire(m_id, text, probe, head, repo, call, who):
    text = _tombstone(repo, head, probe, text)
    call("memory_update", memory_id=m_id, text=text, **who)
    return text


# Promotion drops the metadata, so a promoted fact carries its probe at the end of the text.
TAG = re.compile(r" \[still-true: (.+) \| repo ([0-9a-f]{12})\]$")


def promote(memory_id, repo=".", *, call, conversation_id, agent_id):
    """Promote a fact to the knowledge base of the datapack. Refused unless its probe holds now.

    A promoted memory cannot be updated or deleted over MCP, so this is the last moment the fact can be
    stopped, and the probe is written into the text first: that is all a later check will have.
    """
    who = dict(conversation_id=conversation_id, agent_id=agent_id)
    m = call("memory_get_by_id", memory_id=memory_id, **who)
    meta, here = m.get("metadata") or {}, repo_id(repo)
    probe = meta.get("still_true")
    if not probe or meta.get("repo") != here:
        raise ValueError(f"memory {memory_id} has no probe for this repository; not promoted")
    now = check(probe, repo)
    if now.verdict != "true":
        raise ValueError(f"probe is {now.verdict} now ({now.reason}); not promoted")
    text = f"{m['memory']} [still-true: {probe} | repo {here[:12]}]"
    call("memory_update", memory_id=memory_id, text=text, **who)
    got = call("memory_promote", memory_ids=[memory_id], **who)
    if memory_id not in got["inserted_ids"]:
        raise ValueError(f"Meko did not promote {memory_id}: {got}")
    return {"id": memory_id, "text": text}


def _promoted(call, who):
    rows, page = [], 1
    while True:
        got = call("memory_get_all", promoted=True, page=page, page_size=100, **who)
        rows += got["promoted_memories"]
        if page >= got.get("total_pages", 1):
            return rows
        page += 1


def _retire_promoted(text, probe, head, repo, call, who, rows=None):
    """The outdated promoted memory cannot be changed, so the correction is a second promoted memory: the
    tombstone. Returns (tombstone, written now); nothing is written when a tombstone already quotes the fact."""
    for r in _promoted(call, who) if rows is None else rows:
        if r["data"].startswith(RETIRED) and text in r["data"]:
            return r["data"], False
    stone = _tombstone(repo, head, probe, text)
    new = call("memory_add", text=stone, **who)
    call("memory_promote", memory_ids=[new["results"][0]["id"]], **who)
    return stone, True


def _status(text, probe, same_repo, repo, retire):
    """(status, text) of one hit. `retire(now)` writes the tombstone and returns its text."""
    if text.startswith(RETIRED):
        return "retired", text
    if not probe:
        return "unchecked", text
    if not same_repo:
        return "elsewhere", text  # the probe would fail here and retire a fact that is true where it belongs
    now = check(probe, repo)
    return ("retired", retire(now)) if now.retire else (now.verdict, text)


def recall(query, repo=".", *, call, conversation_id, agent_id, limit=5):
    """Search shared memory and the knowledge base, and check each hit against the repo before handing it over.

    status: true | false (here only, uncommitted edit) | unknown | unchecked (no probe) | retired |
    elsewhere (a fact of another repository: its probe cannot run here, so it is neither checked nor retired).
    A fact disproved at a committed state is rewritten in place as a tombstone naming the probe and
    the commit, so every agent sees why it was retired. Meko keeps the metadata on update.
    A promoted fact cannot be rewritten: its tombstone is promoted next to it and returned in its place,
    also to a reader in another repository, who cannot run the probe but can read the tombstone.
    """
    who = dict(conversation_id=conversation_id, agent_id=agent_id)
    out, here, rows = [], repo_id(repo), None
    for m in call("memory_search", query=query, limit=limit, **who)["results"]:
        meta = m.get("metadata") or {}
        probe = meta.get("still_true")
        status, text = _status(m["memory"], probe, meta.get("repo") == here, repo,
                               lambda now: _retire(m["id"], m["memory"], probe, now.head, repo, call, who))
        out.append({"status": status, "text": text, "probe": probe, "by": m.get("agent_id"), "id": m["id"]})
    # shortcut: the tag is read from the chunk, so a fact long enough to be split in chunks shows as unchecked
    for hit in call("knowledgebase_search", query=query, limit=limit, **who)["results"]:
        tag, src = TAG.search(hit["chunk_text"]), hit.get("metadata_filters") or {}
        probe = tag and tag[1]
        status, text = _status(hit["chunk_text"], probe, bool(tag) and tag[2] == here[:12], repo,
                               lambda now: _retire_promoted(hit["chunk_text"], probe, now.head, repo, call, who)[0])
        if status == "elsewhere":  # its own repository may have retired it since: the row never changes
            rows = _promoted(call, who) if rows is None else rows
            text = next((r["data"] for r in rows if r["data"].startswith(RETIRED) and text in r["data"]), text)
            status = "retired" if text.startswith(RETIRED) else status
        if all(o["text"] != text for o in out):  # the outdated row and its tombstone both match: one answer
            out.append({"status": status, "text": text, "probe": probe, "by": src.get("agent_id"),
                        "id": src.get("memory_id"), "promoted": True})
    return out


def sweep(repo=".", *, call, conversation_id, agent_id):
    """Check every live fact of this repository and retire the ones a commit disproved.

    For a post-commit hook or CI of the repository the facts are about: an agent working somewhere else
    has only memory to go by and cannot run the probe, so the check has to happen where the source is.
    """
    who = dict(conversation_id=conversation_id, agent_id=agent_id)
    out, here, page = [], repo_id(repo), 1
    while True:
        got = call("memory_get_all", page=page, page_size=100, **who)
        for m in got["memories"]:
            if m["data"].startswith(RETIRED):
                continue
            # shortcut: the list has no metadata, so one more call per live memory; batch it past a few hundred facts
            meta = call("memory_get_by_id", memory_id=m["id"], **who).get("metadata") or {}
            probe = meta.get("still_true")
            if not probe or meta.get("repo") != here:
                continue
            now = check(probe, repo)
            if now.retire:
                out.append({"id": m["id"], "text": _retire(m["id"], m["data"], probe, now.head, repo, call, who)})
        if page >= got.get("total_pages", 1):
            break
        page += 1
    rows = _promoted(call, who)
    for r in rows:
        tag = TAG.search(r["data"])
        if r["data"].startswith(RETIRED) or not tag or tag[2] != here[:12]:
            continue
        now = check(tag[1], repo)
        if now.retire:
            text, written = _retire_promoted(r["data"], tag[1], now.head, repo, call, who, rows)
            if written:
                out.append({"id": r["id"], "text": text})
    return out


def install_hook(repo="."):
    """Make `git commit` in this repository run `sweep`. Returns the path of the post-commit hook."""
    hook = (Path(repo) / _git(repo, "rev-parse", "--git-path", "hooks/post-commit").stdout.strip()).resolve()
    line = f"python3 {shlex.quote(str(Path(__file__).resolve()))} sweep\n"
    # shortcut: appended, so a hook that ends in `exec` or `exit` never reaches it; put the line first in that case
    old = hook.read_text() if hook.exists() else "#!/bin/sh\n"
    if line not in old:
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text(old + ("" if old.endswith("\n") else "\n") + line)
        hook.chmod(0o755)
    return str(hook)


USAGE = """usage: stilltrue.py '<probe>' [repo]

       stilltrue.py remember '<fact>' '<probe>' [repo]
       stilltrue.py recall '<question>' [repo]
       stilltrue.py promote <memory id> [repo]   (to the knowledge base, only while the probe holds)
       stilltrue.py sweep [repo]          (post-commit hook or CI of the repository the facts are about)
       stilltrue.py hook [repo]           (install that post-commit hook)
remember/recall/sweep need MEKO_API_KEY; STILLTRUE_AGENT names the agent (default cli:still-true);
STILLTRUE_DATAPACK picks a datapack other than the default of the key."""
VERBS = {"remember": (remember, (2, 3)), "recall": (recall, (1, 2)), "sweep": (sweep, (0, 1)),
         "promote": (promote, (1, 2))}

if __name__ == "__main__":
    verb, n = (sys.argv[1], len(sys.argv) - 2) if len(sys.argv) > 1 else ("", 0)
    if verb == "hook" and n in (0, 1):
        print(install_hook(*sys.argv[2:]))
    elif verb in VERBS and n in VERBS[verb][1]:
        if "MEKO_API_KEY" not in os.environ:
            sys.exit("still true: MEKO_API_KEY is not set, team memory was not checked")
        import uuid

        import meko

        who = dict(conversation_id=str(uuid.uuid4()),  # Meko wants a UUID here
                   agent_id=os.environ.get("STILLTRUE_AGENT", "cli:still-true"))
        # knowledgebase_search has no default datapack, so the datapack of the API key is looked up
        pack = (os.environ.get("STILLTRUE_DATAPACK")
                or meko.call("memory_get_all", page=1, page_size=1, **who)["criteria"]["datapack_id"])
        who["call"] = functools.partial(meko.call, datapack_id=pack)
        try:
            print(json.dumps(VERBS[verb][0](*sys.argv[2:], **who), indent=1))
        except ValueError as e:
            sys.exit(str(e))
    elif verb and verb not in VERBS and n in (0, 1):
        result = check(*sys.argv[1:])
        print(json.dumps(asdict(result)))
        sys.exit({"true": 0, "false": 1}.get(result.verdict, 2))
    else:
        sys.exit(USAGE)

