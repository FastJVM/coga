#!/usr/bin/env bash
# Build the disposable repo for the OpenCode live test. Launches nothing.
# Usage: source live-setup.sh <coga-checkout>   (run from your own terminal)
CHECKOUT=$(cd "$1" && pwd)
export PATH="$CHECKOUT/.venv/bin:$PATH"      # the branch's coga, for you and the agent's shell
export OPENCODE_DISABLE_CLAUDE_CODE=1        # keep ~/.claude skills and rules out of the free provider
LIVE=$(mktemp -d /tmp/opencode-live-XXXXXX) && cd "$LIVE" || return 1
git init -q -b main .
git config user.name tester; git config user.email tester@example.invalid
coga init --user tester </dev/null
cat > coga/coga.local.toml <<'TOML'
user = "tester"
default_agent = "opencode"

[agents.claude]
peer = "codex"

[agents.codex]
peer = "claude"

[agents.opencode]
cli = "opencode"
file = "AGENTS.md"
launch_args = "-m opencode/deepseek-v4.1-flash-free"
prompt_flag = "--prompt"
peer = "claude"
TOML
mkdir -p coga/workflows/live
cat > coga/workflows/live/probe.md <<'MD'
---
name: live/probe
description: One agent step, then an owner gate, so a launch proves one agent bump.
steps:
  - name: work
    assignee: agent
  - name: check
    assignee: owner
---

## work

Do what the ticket's Description asks, then run `coga bump <id>`.

## check

The owner reads the result.
MD
git add -A && git commit -qm "Disposable Coga repo"
coga create "Write hello" --workflow live/probe \
  --description "Create hello.txt in the repo root containing the word hello, then run coga bump."
coga validate --json
echo "Disposable repo: $LIVE"
