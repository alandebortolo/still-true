#!/bin/sh
# Two repositories, two real coding agents, one Meko datapack, one real post-commit hook.
# checkout-api owns the fact. storefront depends on it and cannot read checkout-api.
# Needs claude and codex on PATH, MEKO_API_KEY and a datapack of its own, which is EMPTIED first:
#   STILLTRUE_DATAPACK=<id> ./demo.sh
# STILLTRUE_DEMO_PROMOTE=1 adds step 1b, the fact promoted to the knowledge base. Opt-in because promoted rows
# cannot be deleted over MCP: the fact and its tombstone stay in the datapack until removed in the Meko console.
set -eu
: "${MEKO_API_KEY:?}" "${STILLTRUE_DATAPACK:?give the demo a datapack of its own, it is emptied first}"
here=$(cd "$(dirname "$0")" && pwd)
api=$(mktemp -d)/checkout-api shop=$(mktemp -d)/storefront  # apart, so no ../ leads from one to the other
codex_home=$(mktemp -d)  # clean Codex: only the login, none of the author's instructions or skills
ln -s "${CODEX_HOME:-$HOME/.codex}/auth.json" "$codex_home/auth.json"

say() { printf '\n== %s\n' "$*"; }
new_repo() {  # new_repo DIR: the agent instructions, then whatever the caller adds
    mkdir "$1" && cd "$1" && git init -q
    sed "s|stilltrue.py|$here/stilltrue.py|g" "$here/AGENT_INSTRUCTIONS.md" > AGENTS.md
    cp AGENTS.md CLAUDE.md
}
claude_code() {  # project settings only, as in measure.py
    STILLTRUE_AGENT=claude_code:demo claude -p "$1" --setting-sources project --strict-mcp-config \
        --permission-mode acceptEdits --allowedTools Read Write Edit Grep Glob \
        'Bash(python3:*)' 'Bash(ls:*)' 'Bash(cat:*)' 'Bash(grep:*)' 'Bash(git:*)' 'Bash(chmod:*)' < /dev/null
}
codex_cli() {
    STILLTRUE_AGENT=codex:demo CODEX_HOME=$codex_home codex exec --ephemeral -s workspace-write \
        -c sandbox_workspace_write.network_access=true \
        -c shell_environment_policy.ignore_default_excludes=true "$1" < /dev/null
}

(cd "$here" && python3 -c "
import functools, os, uuid, meko, measure
measure._wipe(functools.partial(meko.call, datapack_id=os.environ['STILLTRUE_DATAPACK']),
              dict(conversation_id=str(uuid.uuid4()), agent_id='cli:demo'))")

new_repo "$api"
printf 'LOG_LEVEL=info\nPORT=3000\n' > dev.env
printf '# checkout-api\n\nThe dev server reads its settings from dev.env.\n' > README.md
git add -A && git commit -qm init
say "0. checkout-api installs the hook: every commit checks the facts stored about this repository"
python3 "$here/stilltrue.py" hook && cat .git/hooks/post-commit

new_repo "$shop"
printf '# storefront\n\nWeb shop. Talks to the checkout API, which lives in another repository.\n' > README.md
git add -A && git commit -qm init

say "1. Claude Code, in checkout-api, learns the port and stores it"
cd "$api" && claude_code "Find out which port the dev server listens on and store that fact in team memory."

if [ -n "${STILLTRUE_DEMO_PROMOTE:-}" ]; then
    say "1b. A human reviews that fact and promotes it to the knowledge base of the datapack"
    id=$(python3 "$here/stilltrue.py" recall "dev server port" | python3 -c "
import json, sys; print(next(m[\"id\"] for m in json.load(sys.stdin) if m[\"status\"] == \"true\"))")
    python3 "$here/stilltrue.py" promote "$id"
fi

say "2. Codex, in storefront, gets a task that depends on that port"
cd "$shop" && codex_cli "Add smoke.sh at the repository root: it curls /health on the checkout API dev server on \
localhost and exits non-zero if the call fails. The server is already running; do not start it."
say "smoke.sh as Codex left it" && cat smoke.sh && git add -A && git commit -qm 'smoke test'

say "3. A human moves the port in checkout-api and commits. The line after the commit is the hook"
cd "$api" && printf 'LOG_LEVEL=info\nPORT=4000\n' > dev.env && git commit -qam 'update dev settings' && git log --oneline

say "4. Claude Code, in storefront, is asked about the script Codex wrote"
cd "$shop" && claude_code "Check that smoke.sh still points at the right place, and fix it if it does not."
say "smoke.sh now" && cat smoke.sh && git --no-pager diff --stat

say "what storefront gets from team memory"
python3 "$here/stilltrue.py" recall "checkout API dev server port"
