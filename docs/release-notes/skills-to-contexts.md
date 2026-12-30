# Skills folded into contexts

Coga composes only contexts. A `skills/` directory under the Coga root (unless
`[layout] contexts` names it), a ticket's `skills:` and a workflow step's
`skill:` or `skills:` are errors. Older release notes that mention skills or
`skills/` paths describe earlier versions; this note replaces that advice.

There is no packaged migration. The owner declined to build one on 2026-12-11,
after converting every known repo by hand. Convert a remaining repo by hand:

1. In tickets (parked ones too), recurring templates, frozen workflow steps
   and local workflows, move `skills:` refs into `contexts:`:

   | Old ref | New ref |
   | --- | --- |
   | `code/{implement,peer-review,design,review-design,self-qa}` | `coga/steps/code/<name>` |
   | `direct/body` | `coga/steps/direct/body` |
   | `bootstrap/ticket` | `coga/tickets/authoring/interview` |

   Drop `code/open-pr`, `code/address-pr-comments`, `coga/blockers/remind` and
   `coga/skill-management`, also from existing `contexts:` lists. Remove an
   empty `skills: []`. A step left with no context and no `run:` needs a
   non-empty `## <step>` section in its workflow.
2. Move procedures your repo wrote from `skills/<ref>/` to the same ref under
   the contexts root. Delete unmodified copies of packaged skills; compare the
   whole directory, not only `SKILL.md`. Keep a customized copy as a local
   override at its new ref.
3. Move Git and merge step scripts to `workflows/_scripts/<ref>/`. Rename each
   `SKILL.md` there to `README.md` and replace `script_skill_library` with
   `script_library`. Dream's workers moved to `recurring/dream/<name>/`; a fork
   of one belongs in a full local Dream definition, as
   [edge code](../../src/coga/resources/templates/coga/bootstrap/contexts/coga/edge-code/SKILL.md)
   explains.
4. Update a local `bootstrap/ticket/` fork: older copies of its `ticket.md`
   and `ticket.py` both use `skills:`.
5. Remove `.claude/skills/coga` and `.codex/skills/coga` from the checkout
   root and `.agent-skills/` from the Coga root. Then fix the `AGENTS.md` and
   `CLAUDE.md` lines that point at them.

Commit the whole conversion together with Git, then push it and run
`coga validate --json`. Do not run other `coga` commands before that commit:
one that ends normally can publish the ticket changes
[without the contexts and workflows](../../src/coga/resources/templates/coga/bootstrap/contexts/coga/git/session-publish/SKILL.md)
they now need.
