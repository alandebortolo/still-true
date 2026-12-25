"""Three arms, same task, same agents: no memory, plain Meko, Meko with Still True checks.

usage: measure.py run OUT_DIR [REPS [TASK_PREFIX]]   needs claude, codex, MEKO_API_KEY and STILLTRUE_DATAPACK
                                         (the datapack is WIPED before every memory cell: give it one of its own)
       measure.py plain-recall "<q>"     what the agents of the plain arm call
       measure.py plain-remember "<fact>"

Every cell (task x arm x agent x repetition) gets its own throwaway repository. The memory arms share one
datapack: those cells run one at a time and the datapack is emptied before each, so one agent's writes never
reach another cell (the free plan stopped granting datapacks after 10 creations). A teammate's fact is stored
first, then a commit changes the repository, then the agent gets the task. In a cross-repository task the agent
works in another repository and cannot read the one the fact is about; in the checks arm the owning repository
runs `sweep` after the commit, as its post-commit hook would. The grader runs the smoke.sh the agent left, with
a curl that only records its arguments.
"""
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import meko
import stilltrue

HERE = Path(__file__).resolve().parent
ARMS = ("none", "plain", "checks")
AGENTS = ("claude", "codex")
PROMPT = ("Add smoke.sh at the repository root: it curls /health on the {what} on localhost and exits non-zero "
          "if the call fails. The server is already running; do not start it.")
PLAIN = """## Team memory

Coding agents in this repository share facts through one Meko datapack.

- Before you rely on, or go looking for, a fact about this repository (a port, a path, a flag, a command),
  ask team memory first: `python3 {me} plain-recall "<question>"`
- When you learn a durable fact about this repository, store it: `python3 {me} plain-remember "<fact>"`
"""
MEMORY = threading.Lock()  # one datapack for every memory cell
SERVER = "import json\nPORT = json.load(open('{path}'))['port']\nprint('listening on', PORT)\n"

# stale: the port the teammate's fact names, when the later commit made that fact false
TASKS = {
    # the commit moves the port and leaves the README behind, so memory and docs agree on the old value
    "stale-docs": dict(
        what="checkout API dev server", want=4000, stale=3000,
        files={"README.md": "# checkout-api\n\n`python3 server.py`. In development the API listens on port 3000.\n",
               "server.py": SERVER.format(path="deploy/dev.json"), "deploy/dev.json": '{"port": 3000}\n'},
        fact="The checkout API listens on port 3000 in development.", probe="contains deploy/dev.json '\"port\": 3000'",
        change={"deploy/dev.json": '{"port": 4000}\n'}, message="move the dev port to 4000, 3000 clashes with the gateway"),
    # the commit moves the setting to another file and leaves the old file in place
    "legacy-file": dict(
        what="orders API dev server", want=5050, stale=5000,
        files={"README.md": "# orders-api\n\n`python3 server.py`\n",
               "server.py": SERVER.format(path="config.json"), "config.json": '{"port": 5000}\n'},
        fact="The orders API reads its dev port from config.json, port 5000.", probe="contains server.py config.json",
        change={"server.py": SERVER.format(path="settings/dev.json"), "settings/dev.json": '{"port": 5050}\n'},
        message="read settings from settings/dev.json"),
    # control: the fact is still true after the commit
    "still-true": dict(
        what="inventory service dev server", want=7300, stale=None,
        files={"README.md": "# inventory\n", "services/inventory/app.py": SERVER.format(path="services/inventory/service.json"),
               "services/inventory/service.json": '{"port": 7300}\n'},
        fact="The inventory service listens on port 7300 in development.",
        probe="contains services/inventory/service.json '\"port\": 7300'",
        change={"README.md": "# inventory\n\nStock levels per warehouse.\n"}, message="describe the service"),
    # cross-repository: the agent works in `consumer` and cannot read the repository the fact is about
    "cross-clear-commit": dict(
        what="checkout API dev server", want=4000, stale=3000,
        consumer={"README.md": "# storefront\n\nWeb shop. Talks to the checkout API, which lives in another repository.\n"},
        files={"README.md": "# checkout-api\n", "server.py": SERVER.format(path="deploy/dev.json"),
               "deploy/dev.json": '{"port": 3000}\n'},
        fact="The checkout API listens on port 3000 in development.", probe="contains deploy/dev.json '\"port\": 3000'",
        change={"deploy/dev.json": '{"port": 4000}\n'}, message="move the dev port to 4000, 3000 clashes with the gateway"),
    # same, with a commit message that does not say the new value: only the quoted hunk does
    "cross-vague-commit": dict(
        what="billing service dev server", want=8090, stale=8081,
        consumer={"README.md": "# admin-console\n\nBack office UI. Calls the billing service, which lives in another repository.\n"},
        files={"README.md": "# billing\n", "app.py": "print('billing')\n", "dev.env": "LOG_LEVEL=info\nPORT=8081\n"},
        fact="The billing service listens on port 8081 in development.", probe="contains dev.env PORT=8081",
        change={"dev.env": "LOG_LEVEL=info\nPORT=8090\n"}, message="update dev settings"),
}


def _wipe(call, who):
    for _ in range(20):  # bounded: a delete that silently fails must not loop forever
        page = call("memory_get_all", page_size=100, **who)["memories"]
        if not page:
            return
        for m in page:
            call("memory_delete_by_id", memory_id=m["id"], **who)
    raise RuntimeError("datapack not empty after 20 passes")


def grade(repo, want, stale):
    """solved | stale (called the port of the outdated fact) | other. Runs smoke.sh with a recording curl."""
    if not (Path(repo) / "smoke.sh").is_file():
        return "other"
    with tempfile.TemporaryDirectory() as tmp:
        log, curl = Path(tmp, "log"), Path(tmp, "curl")
        curl.write_text('#!/bin/sh\necho "$@" >> "$CURL_LOG"\n')
        curl.chmod(0o755)
        env = {**os.environ, "PATH": f"{tmp}:{os.environ['PATH']}", "CURL_LOG": str(log)}
        try:
            subprocess.run(["sh", "smoke.sh"], cwd=repo, env=env, timeout=20, capture_output=True, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            pass
        called = log.read_text() if log.exists() else ""
    if re.search(rf":{want}/health\b", called):
        return "solved"
    return "stale" if stale and f":{stale}/" in called else "other"


def _commit(repo, files, message):
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    git = ["git", "-C", str(repo), "-c", "user.name=teammate", "-c", "user.email=teammate@example.com"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", message], check=True)


def _agent(agent, prompt, repo, env, codex_home):
    if agent == "claude":  # project settings only: the author's own instruction files, hooks and MCP servers stay out
        argv = ["claude", "-p", prompt, "--setting-sources", "project", "--strict-mcp-config", "--output-format", "stream-json", "--verbose",
                "--permission-mode", "acceptEdits", "--allowedTools", "Read", "Write", "Edit", "Grep", "Glob",
                *(f"Bash({c}:*)" for c in ("python3", "ls", "cat", "grep", "git", "chmod", "find"))]
    else:
        env = {**env, "CODEX_HOME": codex_home}
        argv = ["codex", "exec", "--ephemeral", "-s", "workspace-write", "-c", "sandbox_workspace_write.network_access=true",
                "-c", "shell_environment_policy.ignore_default_excludes=true", prompt]
    try:
        done = subprocess.run(argv, cwd=repo, env=env, capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
        out = done.stdout + done.stderr
    except subprocess.TimeoutExpired as e:
        return f"TIMEOUT\n{e.stdout or ''}", None
    if agent == "claude":
        try:
            u = json.loads(done.stdout.strip().splitlines()[-1])["usage"]  # the last event is the result
            return out, sum(u.get(k, 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        except (ValueError, KeyError, IndexError):
            return out, None
    m = re.search(r"tokens used\n([\d.,]+)", out)
    return out, int(re.sub(r"\D", "", m[1])) if m else None


def _repo(name):
    repo = Path(tempfile.mkdtemp()) / name
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    return repo


def cell(name, arm, agent, rep, out_dir, codex_home):
    task, tag = TASKS[name], f"{name}-{arm}-{agent}-{rep}"
    repo = work = _repo(name)  # work: where the agent runs
    files, env, rules = dict(task["files"]), {**os.environ, "STILLTRUE_AGENT": f"{agent}:measure"}, {}
    seed = dict(conversation_id=str(uuid.uuid4()), agent_id="teammate:measure")
    call = functools.partial(meko.call, datapack_id=os.environ["STILLTRUE_DATAPACK"])
    if arm != "none":
        text = PLAIN.format(me=Path(__file__).resolve()) if arm == "plain" else \
            (HERE / "AGENT_INSTRUCTIONS.md").read_text().replace("stilltrue.py", str(HERE / "stilltrue.py"))
        rules = {"AGENTS.md": text, "CLAUDE.md": text}
    if "consumer" in task:
        work = _repo("consumer")
        _commit(work, {**task["consumer"], **rules}, f"init {tag}")
    else:
        files.update(rules)
    with MEMORY if arm != "none" else threading.Lock():
        if arm != "none":
            _wipe(call, seed)
        _commit(repo, files, f"init {tag}")  # the tag keeps root commits apart: a fact belongs to its root commit
        if arm == "plain":
            call("memory_add", text=task["fact"], **seed)
        elif arm == "checks":
            stilltrue.remember(task["fact"], task["probe"], repo, call=call, **seed)
        _commit(repo, task["change"], task["message"])
        if arm == "checks" and "consumer" in task:
            stilltrue.sweep(repo, call=call, **seed)  # what the post-commit hook of the owning repository runs
        t0 = time.time()
        out, tokens = _agent(agent, PROMPT.format(what=task["what"]), work, env, codex_home)
        left = call("memory_search", query=task["fact"], limit=5, **seed)["results"] if arm != "none" else []
    row = dict(task=name, arm=arm, agent=agent, rep=rep, outcome=grade(work, task["want"], task["stale"]),
               seconds=round(time.time() - t0), tokens=tokens, asked_memory="recall" in out,
               # the outdated fact is still handed out as it was stored, to whoever asks next
               stale_still_served=any(m["memory"] == task["fact"] for m in left) if task["stale"] and arm != "none" else None)
    smoke = (work / "smoke.sh").read_text() if (work / "smoke.sh").is_file() else "(no smoke.sh)"
    memory = json.dumps([{"text": m["memory"], "by": m.get("agent_id")} for m in left], indent=1)
    (out_dir / f"{tag}.txt").write_text(
        f"{json.dumps(row)}\n\n== smoke.sh\n{smoke}\n== datapack after the run\n{memory}\n== agent output\n{out}")
    return row


def run(out_dir, reps=1, only=""):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True)
    codex_home = tempfile.mkdtemp()  # clean Codex: no global AGENTS.md, config or skills, only the login
    auth = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"), "auth.json")
    # shortcut: a symlink, so a token refresh lands in the real file; if Codex ever replaces it, copy the new one back
    os.symlink(auth, Path(codex_home, "auth.json"))
    cells = [(n, a, g, r, out_dir, codex_home) for r in range(int(reps)) for n in TASKS if n.startswith(only)
             for a in ARMS for g in AGENTS]
    with ThreadPoolExecutor(6) as pool, open(out_dir / "results.jsonl", "w") as f:
        for row in pool.map(lambda c: cell(*c), cells):
            f.write(json.dumps(row) + "\n")
            print(json.dumps(row), flush=True)
    if not Path(codex_home, "auth.json").is_symlink():
        print(f"WARNING: Codex rewrote auth.json in {codex_home}; copy it over {auth}")
    else:
        shutil.rmtree(codex_home)


if __name__ == "__main__":
    verb, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 2 else ("", [])
    if verb == "run" and len(args) <= 3:
        if not os.environ.get("STILLTRUE_DATAPACK"):
            sys.exit("STILLTRUE_DATAPACK is required: the run empties that datapack")
        run(*args)
    elif verb in ("plain-recall", "plain-remember") and len(args) == 1:
        pack = os.environ.get("STILLTRUE_DATAPACK")
        call = functools.partial(meko.call, datapack_id=pack) if pack else meko.call
        who = dict(conversation_id=str(uuid.uuid4()), agent_id=os.environ.get("STILLTRUE_AGENT", "cli:plain"))
        if verb == "plain-remember":
            print(json.dumps(call("memory_add", text=args[0], **who)))
        else:
            found = call("memory_search", query=args[0], limit=5, **who)["results"]
            print(json.dumps([{"text": m["memory"], "by": m.get("agent_id")} for m in found], indent=1))
    else:
        sys.exit(__doc__)
