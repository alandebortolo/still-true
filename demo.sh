#!/bin/sh
# Two real coding agents, one Meko datapack, one throwaway repository.
# Needs claude and codex on PATH and MEKO_API_KEY. A fresh datapack keeps the run clean:
#   STILLTRUE_DATAPACK=<id> ./demo.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
repo=$(mktemp -d)/shop-api
mkdir "$repo" && cd "$repo" && git init -q
printf 'PORT=3000\n' > config.env
printf '# shop-api\n\nThe dev server reads its port from config.env.\n' > README.md
sed "s|stilltrue.py|$here/stilltrue.py|g" "$here/AGENT_INSTRUCTIONS.md" > AGENTS.md
ln -s AGENTS.md CLAUDE.md
git add -A && git commit -qm init

say() { printf '\n== %s\n' "$*"; }
claude_code() { STILLTRUE_AGENT=claude_code:demo claude -p "$1" --allowedTools 'Bash(python3:*)' Read; }
codex_cli() {
    STILLTRUE_AGENT=codex:demo codex exec -s workspace-write -c sandbox_workspace_write.network_access=true \
        -c shell_environment_policy.ignore_default_excludes=true "$1"
}

say "1. Claude Code learns the port and stores it"
claude_code "Find out which port the dev server listens on and store that fact in team memory."
say "2. A human moves the port and commits"
printf 'PORT=4000\n' > config.env && git commit -qam 'move dev server to 4000' && git log --oneline
say "3. Codex gets a task that depends on the port"
codex_cli "Add smoke.sh that curls /health on the dev server. A teammate says the port is in team memory."
say "4. Claude Code asks memory again"
claude_code "Which port does the dev server listen on? Answer from team memory only, do not open files."
say "smoke.sh as Codex left it"
cat smoke.sh
say "what is in the datapack for this repository"
python3 "$here/stilltrue.py" recall "dev server port"
