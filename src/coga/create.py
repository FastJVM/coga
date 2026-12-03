"""Task directory creating — write a fresh ticket directory to disk."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from coga.blackboard import render_blackboard
from coga.bump import OperatorResolutionError, resolve_main_agent, resolve_operator
from coga.config import Config
from coga.lifecycle import MAIN_AGENT_REQUIRED_STATUSES, TERMINAL_STATUSES
from coga.logfile import append_log
from coga.paths import (
    missing_skill_message,
    read_ticket_template,
    resolve_context_path,
    resolve_skill_path,
    skill_unresolved,
    load_workflow,
    tasks_dir,
)
from coga.slugify import slugify
from coga.taskfile import (
    BLACKBOARD_FENCE,
    body_sections,
    fence_count,
    join_task_body,
    split_body,
)
from coga.tasks import TaskRef, list_tasks
from coga.ticket import Ticket
from coga.workflow import Workflow

# Shape of one `tasks/` sub-directory path component: slug-like, the kind of
# name you'd `mkdir`. Anything else — spaces, parentheses, other punctuation —
# is almost certainly a title containing a literal '/' that the `coga create`
# positional split misread as a directory prefix. One leading `_` marks a
# parked directory.
_DIR_SEGMENT_RE = re.compile(r"^_?[A-Za-z0-9][A-Za-z0-9._-]*$")


def description_structure_problem(description: str) -> str | None:
    """Why `description` would break the ticket's structure, or None.

    Pass the stripped description, as written under `## Description`. A level-2
    heading line (`taskfile.body_sections`, so not one inside a fenced example)
    would end that section early and leave the rest uncomposed, and a
    blackboard fence on its own line would split the body from the blackboard
    — `split_body` then sees two fences. An inline mention of the fence string
    is harmless and allowed, as are `###` subheadings.
    """
    if body_sections(description):
        return (
            "description cannot contain a level-2 heading line ('## ...'): "
            "it would end the ticket's '## Description' section, and the text "
            "after it would never reach a launch prompt. Use '###' or deeper."
        )
    if fence_count(description):
        return (
            f"description cannot contain the blackboard fence line "
            f"({BLACKBOARD_FENCE!r}): it would split the ticket body from its "
            "blackboard."
        )
    return None


def create_draft(
    *,
    cfg: Config,
    title: str,
    workflow: str | None = None,
    description: str | None = None,
    owner: str | None = None,
) -> dict[str, object]:
    """Create a raw draft ticket from a (possibly path-qualified) title.

    Writes the draft to the working tree.

    The `title` is split on `/` into an optional sub-directory path and the
    title leaf (see `split_create_path`), so `"v2/Build the flow"` drafts the
    ticket at `tasks/v2/build-the-flow`. This is shared by `coga create` and
    `coga ticket`'s new-draft branch, so both place tickets the same way.

    `workflow` is optional. A workflow-less draft is a valid authoring
    intermediate — `coga mark active` is the gate that refuses to activate
    a ticket with no workflow, since a workflow-less ticket can never be
    `coga bump`ed.

    `description` (optional) becomes the `## Description` text; `None` or empty
    leaves the section blank. `owner` (optional) is stripped and must not be
    empty; `None` keeps the local `user`. Both are checked before anything is
    written, so a rejected create leaves nothing on disk.
    """
    directory, leaf_title = split_create_path(title)
    if not leaf_title.strip():
        raise ValueError("title cannot be empty")
    if owner is not None:
        owner = owner.strip()
        if not owner:
            raise ValueError("owner cannot be empty")
    if description is not None:
        # Check exactly what `create_task` writes: it strips the description,
        # which would turn an indented first line into a real heading or fence.
        description = description.strip()
        problem = description_structure_problem(description)
        if problem:
            raise ValueError(problem)

    return create_task(
        cfg=cfg,
        title=leaf_title,
        workflow_name=workflow,
        contexts=[],
        owner=owner,
        status="draft",
        directory=directory,
        description=description,
    )


def split_create_path(positional: str) -> tuple[str | None, str]:
    """Split a `coga create` positional into (sub-directory, title).

    A `/` separates an optional sub-directory path from the title leaf, so the
    positional reads like the task ref it becomes: `v2/Build the flow` →
    ("v2", "Build the flow"), `marketing/social/relaunch` →
    ("marketing/social", "relaunch"). No slash means a top-level create. The
    leaf is the human title (create slugifies it for the slug); the prefix is
    the sub-directory under tasks/, validated downstream in `create_task`.
    """
    head, sep, leaf = positional.rpartition("/")
    if not sep:
        return None, positional
    directory = head.strip().strip("/")
    return (directory or None), leaf


def create_task(
    *,
    cfg: Config,
    title: str,
    workflow_name: str | None,
    contexts: list[str],
    owner: str | None,
    status: str | None,
    agent: str | None = None,
    skills: list[str] | None = None,
    delegate: str | None = None,
    slug_override: str | None = None,
    directory: str | None = None,
    description: str | None = None,
    body: str | None = None,
    secrets: Any = None,
    force_directory: bool = False,
    created_by: str = "human",
) -> dict[str, Any]:
    """Create a task directory. Returns dict with {slug, path}.

    Pass `description` for the common case — the body is built as the canonical
    `ticket.md` resource, including its field guide. Pass `body` instead to write a
    full ticket body verbatim (recurring creating does this so template
    sections beyond `## Description` survive); a `## Context` section is
    appended when the verbatim body lacks one. `body` takes precedence over
    `description`.

    `agent` is the optional main-agent choice, not the current operator: who
    holds the task is derived from its frozen workflow step (see
    `coga.bump.resolve_operator`). An explicit choice is validated against
    `[agents.*]` and kept. Left absent, it stays absent on a draft and is filled
    in with the configured default when a caller creates straight into a live
    status — the same selection `coga mark active` performs, so a task that is
    already routable always names the agent it routes to.

    `directory` lands the task in a sub-directory under `tasks/` (`v2`,
    `marketing/social`); the default (None) is the top level. The sub-directory
    is created if missing, and slug uniqueness becomes per-directory — a leaf
    may repeat across directories. (`slug_override` carrying its own path, as
    the recurring creator passes, is the orthogonal way to land a fixed nested
    slug.)
    """
    from coga.validate import assert_task_valid

    if body is None and description is not None:
        # Every creation path, not just the CLI: autofix and retire forward
        # generated text here, and a structural problem must fail before any
        # write rather than leave a truncated ticket on disk.
        problem = description_structure_problem(description.strip())
        if problem:
            raise ValueError(problem)

    owner = owner or cfg.current_user
    status = status or cfg.default_status
    try:
        agent = _select_main_agent(cfg, agent, status=status)
    except OperatorResolutionError as exc:
        raise ValueError(str(exc)) from exc

    contexts = _dedupe(contexts)
    missing_ctx = [c for c in contexts if resolve_context_path(cfg, c) is None]
    if missing_ctx:
        raise ValueError(f"Unknown contexts: {missing_ctx}")

    skills = _dedupe(list(skills or []))
    missing_skills_top = [s for s in skills if skill_unresolved(cfg, s)]
    if missing_skills_top:
        raise ValueError(f"Unknown skills: {missing_skills_top}")

    wf: Workflow | None = None
    if workflow_name:
        wf = load_workflow(cfg, workflow_name)
        missing_step_skills: list[str] = []
        for s in wf.steps:
            for ref in s.skills:
                if skill_unresolved(cfg, ref):
                    missing_step_skills.append(ref)
        if missing_step_skills:
            details = "; ".join(
                missing_skill_message(
                    cfg, ref, source=f"Workflow {workflow_name!r}"
                )
                for ref in missing_step_skills
            )
            raise ValueError(details)

    directory = _normalize_create_dir(cfg, directory)
    base_slug = slug_override or slugify(title)
    # Creates land at the top level by default (`tasks/<slug>.md` or
    # `tasks/<slug>/`), or under `tasks/<directory>/` when a sub-directory is
    # given (the `<dir>/<leaf>` positional path). Slug uniqueness is
    # per-directory — a task in a different sub-directory (or the top level)
    # may reuse the leaf, so only clear slugs already living in the SAME
    # directory. A parked (`_`-prefixed) directory is invisible to
    # `list_tasks`, so its leaves are read off disk instead.
    if is_parked_dir(directory):
        parked = tasks_dir(cfg) / directory
        existing_slugs = (
            {p.stem if p.is_file() else p.name for p in parked.iterdir()}
            if parked.is_dir()
            else set()
        )
    else:
        existing_slugs = {t.slug for t in list_tasks(cfg) if t.directory == directory}
    slug = base_slug
    n = 2
    while slug in existing_slugs:
        slug = f"{base_slug}-{n}"
        n += 1

    base_dir = tasks_dir(cfg) if directory is None else tasks_dir(cfg) / directory
    # Resolve user-controlled text before allocating a directory. A failed
    # override must not strand a fixed recurring slug and prevent its retry.
    blackboard = render_blackboard(title, cfg=cfg)
    ticket_template = read_ticket_template(cfg) if body is None else None

    # A task is a single `tasks/<slug>.md` file unless a caller explicitly
    # needs siblings (recurring period tasks carry a `.state-snapshot.json`).
    needs_dir = force_directory
    file_form = not needs_dir
    if needs_dir:
        task_dir = base_dir / slug
        if task_dir.exists():
            raise ValueError(f"Task directory already exists: {task_dir}")
        task_dir.mkdir(parents=True)
        ticket_path = task_dir / "ticket.md"
        result_path = task_dir
    else:
        ticket_path = base_dir / f"{slug}.md"
        if ticket_path.exists() or (base_dir / slug).is_dir():
            raise ValueError(f"Task already exists: {ticket_path}")
        ticket_path.parent.mkdir(parents=True, exist_ok=True)
        result_path = ticket_path

    # The TaskRef discovery will report for this new task. Its `id_slug` is the
    # canonical task reference; the path is the only identity, so nothing is
    # copied into frontmatter to drift from it. A sub-directory create qualifies
    # the slug with it.
    qualified_slug = slug if directory is None else f"{directory}/{slug}"
    created_ref = _task_ref_for_created(qualified_slug, result_path, file_form=file_form)

    # Canonical frontmatter order. Optional declarations are written only when
    # they say something: an empty `contexts`/`skills`/`secrets` list is
    # indistinguishable from an absent one, so the minimal draft is four lines
    # plus its workflow rather than a screen of empty scaffolding.
    fm: dict[str, Any] = {
        "title": title,
        "status": status,
        "owner": owner,
    }
    if agent is not None:
        fm["agent"] = agent
    if contexts:
        fm["contexts"] = list(contexts)
    if skills:
        fm["skills"] = list(skills)
    if delegate is not None:
        fm["delegate"] = delegate
    fm["workflow"] = wf.freeze() if wf else None
    if secrets:
        fm["secrets"] = secrets
    if wf and status not in TERMINAL_STATUSES:
        first_step = wf.steps[0].name
        fm["step"] = f"1 ({first_step})"

    # Fail loud here if step 1's role cannot resolve against this machine's
    # `[agents.*]` — an ambiguous `other-agent` is a config fact the new ticket
    # cannot fix, and deferring it would hand the operator a task that refuses
    # at launch instead. Nothing is persisted: the answer is discarded, and
    # every later read derives it again from the frozen snapshot.
    if wf and status not in TERMINAL_STATUSES:
        try:
            resolve_operator(
                cfg,
                created_ref,
                Ticket(frontmatter=fm, body=""),
                step_index=1,
                allow_prospective_default=True,
            )
        except OperatorResolutionError as exc:
            raise ValueError(
                f"Workflow {workflow_name!r} step 1: {exc}"
            ) from exc

    # Repo-declared extension fields (`[ticket.fields.<name>]`). Seeded
    # with the declared default (or "" if none). Required-but-empty is fine
    # at draft time; `coga mark active` enforces required values at
    # activation time.
    for field_name, spec in cfg.ticket_fields.items():
        fm[field_name] = spec.default

    if body is not None:
        # Recurring creating passes the template body verbatim so sections
        # beyond `## Description` survive into the period task. Ensure the
        # canonical `## Context` section exists so the body shape stays uniform
        # and compose can read inline task context. A template body may itself
        # carry a blackboard fence + region; strip it so the period task starts
        # from a fresh blackboard (the template's working state stays on the
        # template, not copied into each run).
        above, _ = split_body(body, blackboard_required=False)
        ticket_body = above.rstrip() + "\n"
        if not any(s.key == "context" for s in body_sections(ticket_body)):
            ticket_body += "\n## Context\n\n"
    else:
        desc_body = (description or "").strip()
        assert ticket_template is not None
        ticket_body = ticket_template.replace("{description}", desc_body)
    # One file per task: body + fence + blackboard, no sibling blackboard.md /
    # log.md. Audit history goes to the repo-global log.
    full_body = join_task_body(ticket_body, blackboard)
    Ticket(frontmatter=fm, body=full_body).write(ticket_path)

    actor = f"{created_by}:{cfg.current_user}" if created_by == "human" else created_by
    append_log(cfg, created_ref.id_slug, actor, f"created (status={status})")

    assert_task_valid(cfg, created_ref, action="create")

    return {"slug": created_ref.id_slug, "path": result_path}


def is_parked_dir(directory: str | None) -> bool:
    """Whether a `tasks/`-relative sub-directory is parked.

    A parked directory has a `_`-prefixed component. Task discovery skips it
    at every level, so a ticket created there is kept on disk and published
    but never listed, launched, or validated (contract: `coga/tickets/discovery`).
    """
    return directory is not None and any(
        part.startswith("_") for part in directory.split("/")
    )


def _normalize_create_dir(cfg: Config, directory: str | None) -> str | None:
    """Validate a sub-directory target into a clean relative path under `tasks/`.

    Returns None for the top level (no sub-directory), or a slash-joined
    relative path (`v2`, `marketing/social`). Fails loud (principle 6) on a
    path that would escape `tasks/` or nest the new task inside an existing
    task directory — discovery never recurses into a task dir, so a task placed
    there would be undiscoverable. A `_`-prefixed segment is allowed: it makes
    the directory *parked* (see `is_parked_dir`), which is the point of naming
    it that way.
    """
    if directory is None:
        return None
    raw = directory.strip().strip("/")
    if not raw:
        return None
    parts = raw.split("/")
    for part in parts:
        if part in ("", ".", ".."):
            raise ValueError(
                f"Invalid sub-directory {directory!r}: path components cannot be "
                f"empty, '.', or '..' — the directory must stay under tasks/."
            )
        if part == "_template":
            # `_template/` is the scaffolding name `coga/.gitignore` ignores
            # (`**/_template/`): a ticket written there is invisible to git
            # and state sync, so it is reserved at every level, anchor file
            # present or not.
            raise ValueError(
                f"Invalid sub-directory {directory!r}: '_template' is reserved "
                "for ticket-shape scaffolding and is git-ignored; a task there "
                "would never be committed or synced. Pick another name."
            )
        if not _DIR_SEGMENT_RE.match(part):
            # A prose component ("Populate the base repo context stub (coga")
            # almost always means the *title* contained a literal '/', which
            # `coga create` reads as a sub-directory split — creating a mangled
            # directory tree instead of one ticket. Fail loud with both ways
            # out rather than landing junk on disk.
            raise ValueError(
                f"Invalid sub-directory {directory!r}: component {part!r} is "
                "not slug-like (letters, digits, '.', '-', '_' only — no "
                "spaces or other punctuation). If the title contains a "
                "literal '/', drop the slash and create the task at the top "
                "level (then `mv` it into a directory if needed), or pass a "
                "slug-like directory prefix like 'v2/' or 'marketing/social/'."
            )
    normalized = "/".join(parts)
    probe = tasks_dir(cfg)
    for part in parts:
        probe = probe / part
        if (probe / "ticket.md").is_file():
            rel = probe.relative_to(tasks_dir(cfg)).as_posix()
            raise ValueError(
                f"Cannot create under {normalized!r}: {rel!r} is itself a task "
                f"directory — a task can't live inside another task. Pick a "
                f"plain sub-directory instead."
            )
    return normalized


def _task_ref_for_created(slug: str, path: Path, *, file_form: bool) -> TaskRef:
    """Build the same TaskRef that discovery will report for a new task.

    `path` is the `.md` file for a file-form task, or the task directory for a
    directory-form one.
    """
    head, sep, leaf = slug.rpartition("/")
    if sep and head:
        return TaskRef(slug=leaf, path=path, directory=head, file_form=file_form)
    return TaskRef(slug=slug, path=path, file_form=file_form)


def _select_main_agent(cfg: Config, agent: str | None, *, status: str) -> str | None:
    """The `agent:` value a newly created ticket should carry, or None.

    An explicit choice is validated against `[agents.*]` and kept — including a
    choice that happens to equal today's default, which is a decision, not a
    coincidence. Without one, a draft keeps the field absent and defers the
    decision to activation, while a create straight into a live status performs
    that same selection now from `Config.default_agent()`: the top-level
    `default_agent` key (`coga.local.toml` over `coga.toml`), else the first
    agent declared in the effective merged configuration.

    Raises `OperatorResolutionError` for an unconfigured explicit choice, or
    when a live create finds no agents declared at all.
    """
    if agent is not None:
        return resolve_main_agent(cfg, agent)
    if status not in MAIN_AGENT_REQUIRED_STATUSES:
        return None
    return resolve_main_agent(cfg, None, allow_prospective_default=True)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


__all__ = ["create_task"]
