# OpenCode bug hunt

Scenario numbers are from the ticket's "Scenarios" table. Results are pass,
bug or not run, with a reason for each "not run". The implementing agent ran
the launches in tmux, under nicktoper's exception of 2026-12-26; the keyboard
steps were sent as tmux keystrokes.

## Bugs

### B1: Terminal replies suppress the liveness check and the wrap-up request

- **Outcome:** blocker, fixed here in `de13dd84b`
  (`repl_checks._PROTOCOL`, `_NAVIGATION`). Tests:
  `test_terminal_replies_are_not_a_draft_however_they_are_split`,
  `test_mouse_movement_is_activity_but_not_a_draft` and
  `test_alt_p_then_typing_is_still_a_draft` in `tests/test_repl_checks.py`.
- **Reproduce:** `coga launch <idle ticket> --liveness-interval 30` with
  OpenCode, and leave it idle.
- **Expected:** a liveness check after 30 quiet seconds.
- **Actual:** none in over two minutes, with no terminal output at all.
  OpenCode asks the terminal for its version. The reply,
  `ESC P>|tmux 3.4 ESC \`, was read as a human's unsent draft, which holds
  back every check and wrap-up request for the session. Any agent that sends
  such a query was affected.

### B2: A spinner behind a permission question stops the liveness check

- **Outcome:** not a blocker; ticket
  `bugs/a-spinner-behind-a-question-stops-the-liveness-che`.
- **Reproduce:** scenario 10b without a short ticket budget.
- **Expected:** a check after 30 quiet seconds, then a stop.
- **Actual:** the spinner writes about 1 KB per second, so the session is
  never quiet. The queue goes on only when the ticket budget (one hour by
  default) runs out.

### B3: Coga prints over the agent's exit banner

- **Outcome:** not a blocker; ticket
  `bugs/coga-prints-over-old-text-after-stopping-a-full-sc`.
- **Reproduce:** any scenario where Coga stops OpenCode, for example 1.
- **Expected:** Coga's last lines below the banner.
- **Actual:** they overwrite it, because the "leave alternate screen" code is
  sent twice. The terminal stays usable.

### B4: The missing-CLI error names the wrong config file

- **Outcome:** not a blocker; ticket
  `bugs/missing-agent-cli-error-names-the-wrong-config-fil`.
- **Reproduce:** scenario 11 with `opencode` not on `PATH`.
- **Expected:** the error names `coga.local.toml`, which declares the agent.
- **Actual:** it names `coga.toml`. The refusal itself is correct.

### B5: OpenCode silently falls back on an unknown model

- **Outcome:** non-blocking CLI behaviour, tracked in
  `bugs/opencode-silently-falls-back-on-an-unknown-model`. Peer review reclassified the
  round 1 observation because scenario 11 requires a clear error or warning.
- **Reproduce:** in the disposable repo run `s11a`, which selects
  `badmodel` with `-m opencode/no-such-model`. Check the model under the
  input box and quit. Use only synthetic content.
- **Expected:** a clear warning or refusal before sending the prompt to a
  different model.
- **Actual:** OpenCode silently used its default, Big Pickle. A fallback
  can put the prompt under different data terms.

## Other OpenCode limits

Documented in `coga/configuration`, "Adding another agent":

- "Allow once" covers one read, and a large prompt takes several.
- One Esc does not interrupt a running command, so the wrap-up request waits
  in OpenCode's queue until the command ends.
- The globally configured Linear MCP server alone took about 170K tokens and
  made the first attempt at scenario 1 loop on compaction. `live-setup.sh`
  now turns global MCP servers off for its shell.

## Round 1

- Commit: `73e1f150a`. Scenarios 10b, 12a, 12b and 12c were run again
  with the B1 fix, later committed as `de13dd84b`.
- OpenCode: 1.18.9, `opencode/deepseek-v4.1-flash-free`
- Date: 2026-12-26, Linux

| # | Result | Evidence |
| --- | --- | --- |
| 1 | pass, B3 | `out/hello.txt`; bump by `agent:opencode`; closed by itself in 15 s; no done-signal warning |
| 2 | pass | the `--prompt` argument and `opencode export` text are identical: 10,268 characters, through the `coga-launch:` marker |
| 3 | pass | second session started by itself and wrote the word the first left on the blackboard |
| 4 | pass | OpenCode → Claude and Claude → OpenCode, each credited correctly |
| 5 | pass | blocked with the question; the relaunch wrote "teal" |
| 6 | pass | answered, clean exit |
| 7 | pass | right greeting for no target, a new title and an existing slug |
| 8 | pass | both tickets run in order by OpenCode; correct summary |
| 9 | pass | `job-result.txt` and the serviced period pushed to the local remote |
| 10a | pass | permission question, then the word at the end of the prompt was written |
| 10b | bug B2 | with an 80 s budget the ticket was blocked and the second one completed |
| 11 | bugs B4, B5 | unknown model silently fell back, missing CLI exited 2 with wrong config path, early quit left the ticket unchanged and no process running |
| 12a | pass | handoff on the blackboard, then `coga block` |
| 12b | pass | stopped at 60 s, exit 124, `sleep` gone |
| 12c | bug B1 | after the fix: check answered and the session went on; a refused check stopped it with exit 124 |
| 13 | pass | 9 OpenCode sessions, all `unknown`, zero tokens; validate clean |
| 14 | pass | finished with `coga mark done` |
| 15 | pass | the quoted line arrived unchanged |
| 16 | pass | exit 0, terminal usable, ticket unchanged, `sleep` gone |

## Round 2

- Commit: `de13dd84b`, rebased afterwards to `2bc202b56` with identical `src/`,
  `tests/` and `docs/`.
- OpenCode: 1.18.9, `opencode/deepseek-v4.1-flash-free`
- Date: 2026-12-26, Linux
- **No new bug and no open blocker**, so the hunt stops here.

| # | Result | Evidence |
| --- | --- | --- |
| 1, 3, 5, 8, 14, 15 | pass, B3 | right files and credits, every session closed by itself |
| 2 | pass | sent and received text identical, 10,268 characters |
| 4 | pass | both directions |
| 6, 7 | pass | question answered; the three greetings are right |
| 9 | pass | `job-result.txt` and `serviced_period: 2026-12-26` on the local remote |
| 10a | pass | "Allow always", then the final word was written |
| 10b | known bug B2 | run with an 80 s ticket budget: first ticket blocked, second completed |
| 11 | known bugs B4, B5 | same as round 1 |
| 12a | pass | handoff, then `coga block` |
| 12b | pass | stopped at 60 s, exit 124 |
| 12c | pass | two checks answered in a row; a refused check stopped the session, exit 124 |
| 13 | pass | 10 OpenCode sessions, all `unknown`, zero tokens; validate clean |
| 16 | pass | exit 0, ticket unchanged, no process left |

No session left a process behind or printed the "no done signal" warning. The
disposable repos were deleted after this was written.
