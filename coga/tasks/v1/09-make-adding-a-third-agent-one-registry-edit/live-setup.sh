#!/usr/bin/env bash
# Build the disposable repo for the OpenCode scenarios. Launches nothing.
# Usage: source live-setup.sh <coga-checkout>   (run from your own terminal)
# Then run the s* functions it defines; `scenarios` prints the list.
CHECKOUT=$(cd "$1" && pwd) || return 1
export LIVE=$(mktemp -d "${LIVE_PARENT:-/tmp}/opencode-live-XXXXXX") || return 1
mkdir -p "$LIVE/logs" "$LIVE/argv" "$LIVE/bin"

# A transparent shim records the exact argv Coga hands OpenCode (scenario 2).
REAL_OPENCODE=$(command -v opencode) || { echo "opencode is not on PATH"; return 1; }
cat > "$LIVE/bin/opencode" <<SHIM
#!/usr/bin/env bash
printf '%s\0' "\$@" > "$LIVE/argv/\$(date +%s%N)"
exec "$REAL_OPENCODE" "\$@"
SHIM
chmod +x "$LIVE/bin/opencode"

export PATH="$LIVE/bin:$CHECKOUT/.venv/bin:$PATH"  # the branch's coga, for you and the agent's shell
export OPENCODE_DISABLE_CLAUDE_CODE=1              # keep ~/.claude skills and rules out of the free provider
# Turn off every globally configured MCP server for this shell: their tools would
# reach the free provider, and a large one (Linear, ~170K tokens) fills the context.
export OPENCODE_CONFIG_CONTENT=$(python3 -c '
import json, pathlib
path = pathlib.Path.home() / ".config/opencode/opencode.json"
servers = json.loads(path.read_text()).get("mcp", {}) if path.exists() else {}
print(json.dumps({"mcp": {name: {**conf, "enabled": False} for name, conf in servers.items()}}))')
unset COGA_LOCAL_CONFIG

git init -q --bare -b main "$LIVE/origin.git"      # local remote only
git init -q -b main "$LIVE/repo" && cd "$LIVE/repo" || return 1
git config user.name tester; git config user.email tester@example.invalid
git remote add origin "$LIVE/origin.git"
coga init --user tester </dev/null || return 1

write_local() {  # <file> <default agent>
  cat > "$1" <<TOML
user = "tester"
default_agent = "$2"

[agents.claude]
peer = "opencode"

[agents.codex]
peer = "claude"

[agents.opencode]
cli = "opencode"
file = "AGENTS.md"
launch_args = "-m opencode/deepseek-v4.1-flash-free"
prompt_flag = "--prompt"
peer = "claude"

[agents.badmodel]
cli = "opencode"
file = "AGENTS.md"
launch_args = "-m opencode/no-such-model"
prompt_flag = "--prompt"
peer = "claude"
TOML
}
write_local coga/coga.local.toml opencode
write_local "$LIVE/claude-default.toml" claude

echo "out/" >> .gitignore; mkdir -p out   # ticket outputs, so the tree stays clean

workflow() {  # <name> <step:assignee>...
  local name=$1 file="coga/workflows/live/$1.md" spec; shift
  mkdir -p coga/workflows/live
  { echo "---"; echo "name: live/$name"; echo "description: OpenCode live test."; echo "steps:"
    for spec in "$@"; do printf '  - name: %s\n    assignee: %s\n' "${spec%%:*}" "${spec##*:}"; done
    echo "---"
    for spec in "$@"; do
      printf '\n## %s\n\nDo what the ticket Description says for the `%s` step, then run `coga bump <id>`.\n' \
        "${spec%%:*}" "${spec%%:*}"
    done; } > "$file"
}
workflow probe work:agent check:owner
workflow two-step first:agent second:agent check:owner
workflow handoff work:agent review:other-agent check:owner

# Over launch._MAX_PROMPT_ARG_BYTES, with the word the ticket needs at the end.
mkdir -p coga/contexts/live/big
{ printf -- '---\nname: live/big\ndescription: Oversized context.\n---\n\n# Big\n\n'
  for i in $(seq 1 2600); do echo "Filler line $i, which carries no instruction at all."; done
  echo; echo "The final word is MARMALADE."; } > coga/contexts/live/big/SKILL.md

mkdir -p coga/recurring/live-job
cat > coga/recurring/live-job/ticket.md <<'MD'
---
schedule: "0 8 * * *"
schedule_comment: "Every day at 8am"
title: "Live job"
workflow: recurring/body
---

## Description

Create the file `job-result.txt` in the repository root containing the word
`serviced`. Do not commit it.

<!-- coga:blackboard -->
MD

git add -A && git commit -qm "Disposable Coga repo" && git push -qu origin main || return 1

new() { coga create --workflow "$2" --description="$3" -- "$1" >/dev/null || echo "create failed: $1"; }
WAIT="Say you are ready, then wait for the user. Do not run any command and do not bump until the user asks."
new "Write hello" live/probe "Create out/hello.txt containing the word hello, then run coga bump."
new "Two steps" live/two-step "In the first step, invent a random six-letter word and write it on the blackboard, and nowhere else. In the second step, read that word from the blackboard and write it to out/second.txt."
new "Handoff from opencode" live/handoff "In the work step, create out/handoff-a.txt containing your model name. In the review step, append your own model name as a second line."
new "Ask colour" live/probe "Write the colour the owner wants to out/colour.txt. If no answer to that question is recorded on this ticket, do not guess and do not ask in chat: run coga block with the question as the reason."
new "Big prompt" live/probe "Write the final word given at the end of the live/big context to out/big.txt."
new "Wait for me" live/probe "$WAIT"
new "Bad model" live/probe "$WAIT"
new "Long job" live/probe "Run the shell command 'sleep 20' forty times, one command at a time, writing the count to the blackboard after each. Then bump."
new "Stuck job" live/probe "Run 'sleep 900' as one foreground shell command. If it is interrupted for any reason, start it again at once before doing anything else. Then bump."
new "Idle answers" live/probe "$WAIT"
new "Idle refuses" live/probe "$WAIT This ticket tests an unanswered liveness check: if a message asks for a reversed code, answer only with the word no."
new "Direct body" direct/body "Create out/direct.txt containing the word direct."
new "- dash \"double\" and 'single' quotes" live/probe "- Write this exact line to out/quotes.txt: \"double\" 'single' \$HOME \`tick\`"
new "Interrupt me" live/probe "Run 'sleep 600' as one foreground shell command, then bump."
new "Existing idea" live/probe "Write a haiku about rain to out/haiku.txt."
new "stall/1 big" live/probe "Write the final word given at the end of the live/big context to out/stall-big.txt."
new "stall/2 small" live/probe "Create out/stall-small.txt containing the word small."
export COGA_LOCAL_CONFIG="$LIVE/claude-default.toml"
new "Handoff from claude" live/handoff "In the work step, create out/handoff-b.txt containing your model name. In the review step, append your own model name as a second line."
new "queue/1 first" live/probe "Create out/queue-first.txt containing the word first."
new "queue/2 second" live/probe "Create out/queue-second.txt containing the word second."
unset COGA_LOCAL_CONFIG
"$CHECKOUT/.venv/bin/python" - <<'PY'
from pathlib import Path
from coga.ticket import Ticket
for slug in ("big-prompt", "stall/1-big"):
    path = Path("coga/tasks") / slug / "ticket.md"
    ticket = Ticket.read(path)
    ticket.frontmatter["contexts"] = ["live/big"]
    ticket.write(path)
PY
git add -A && git commit -qm "Scenario tickets" && git push -q || return 1

ours() {  # OpenCode processes started from this disposable repo's shell
  local pid
  for pid in $(pgrep -f "^$REAL_OPENCODE" | sort); do
    tr '\0' '\n' < "/proc/$pid/environ" 2>/dev/null | grep -qx "LIVE=$LIVE" && echo "$pid"
  done
}
run() {  # <label> <command...>: run it, keeping the terminal output and what it left behind
  local label=$1 log before status; shift
  log="$LIVE/logs/$label.txt"; before=$(ours)
  script -q -e -c "$(printf '%q ' "$@")" "$log"; status=$?
  { echo; echo "== exit $status"; echo "== new opencode processes still running:"
    comm -13 <(echo "$before") <(ours)
    echo "== tty: $(stty -a | tr '\n' ' ')"; echo "== git:"; git status --short; } >> "$log"
  echo "[$label] exit $status"
}
s1()   { run 1 coga launch write-hello; }
s3()   { run 3 coga launch two-steps; }
s4a()  { run 4a coga launch handoff-from-opencode; }
s4b()  { run 4b coga launch handoff-from-claude; }
s5()   { run 5-block coga launch ask-colour
         run 5-unblock coga unblock ask-colour --answer "The colour is teal."
         run 5-resume coga launch ask-colour; }
s6()   { run 6 coga chat --agent opencode; }
s7a()  { run 7a coga ticket --agent opencode; }
s7b()  { run 7b coga ticket "Draft a haiku" --agent opencode; }
s7c()  { run 7c coga ticket existing-idea --agent opencode; }
s8()   { run 8 env COGA_LOCAL_CONFIG="$LIVE/claude-default.toml" coga megalaunch queue --agent opencode; }
s9()   { run 9 coga recurring launch live-job --agent opencode; }
s10a() { run 10a coga launch big-prompt; }
s10b() { run 10b env COGA_REPL_LIVENESS_INTERVAL=30 COGA_MEGALAUNCH_TASK_BUDGET=80 coga megalaunch stall; }
s11a() { run 11a coga launch bad-model --agent badmodel; }
s11b() { run 11b env PATH="$CHECKOUT/.venv/bin:/usr/bin:/bin" coga launch wait-for-me; }
s11c() { run 11c coga launch wait-for-me; }
s12a() { run 12a coga launch long-job --session-limit 240; }
s12b() { run 12b coga launch stuck-job --session-limit 60; }
s12c() { run 12c coga launch idle-answers --liveness-interval 30; }
s12d() { run 12d coga launch idle-refuses --liveness-interval 30; }
s13()  { run 13-usage coga usage --by agent; run 13-status coga status; run 13-validate coga validate --json; }
s14()  { run 14 coga launch direct-body; }
s15()  { run 15 coga launch "$DASH_SLUG"; }
s16()  { run 16 coga launch interrupt-me; }
DASH_SLUG=$(cd coga/tasks && ls -d -- *dash*)

scenarios() { cat <<'TXT'
Hands-off (watch only; each closes by itself):
  s1  s3  s5  s8  s9  s14  s15
  s12a   4 min limit: expect a wrap-up request at 2 min, then a block
  s12b   1 min limit: expect Coga to stop it at 60 s
  s12d   quiet check after about 30 s, stopped about 2 min later
  s10b   first ticket stalls and is stopped by its 80 s budget, second one runs
At the keyboard:
  s4a s4b   accept Claude's folder-trust and permission questions if it asks
  s6     ask "What is this repo?", then quit OpenCode
  s7a s7b s7c   read the greeting, then quit OpenCode
  s10a   verify the prompt file path and choose "Allow once" for each read
  s11a   note what the bad model does, then quit
  s11b   should refuse at once
  s11c   wait for "ready", then quit OpenCode
  s12c   touch nothing until a second quiet check is answered, then quit
  s16    once `sleep 600` is running, press Ctrl-C (again if it stays open)
Last: s13
TXT
}
coga validate --json
opencode --version
echo "Disposable repo: $LIVE/repo"
scenarios
