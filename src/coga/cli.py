"""Coga CLI entry point."""

from __future__ import annotations

from coga.argv import command_help_requested

import importlib
import os
import shlex
import signal
import sys

import typer
from typer.core import TyperCommand, TyperGroup

from coga.aliases import (
    BUILTIN_COMMANDS as _BUILTIN_COMMANDS,
    DEFAULT_ALIASES as _DEFAULT_ALIASES,
    validate_aliases as _validate_aliases,
)
from coga.config import Config, ConfigError, find_repo_root, load_config


def _print_version_and_exit(value: bool) -> None:
    if not value:
        return
    from importlib.metadata import PackageNotFoundError, version as _pkg_version

    try:
        pkg = _pkg_version("coga")
    except PackageNotFoundError:
        pkg = "unknown"
    typer.echo(f"coga {pkg}")
    raise typer.Exit()


# Built-in command → (module, attribute, extra `app.command` settings). A
# `typer.Typer` attribute is a command group. Modules import on first use so
# `coga <command>` loads only that command's dependencies; listing them all
# (top-level `--help`, an unknown command) imports everything.
#
# Help lists plain commands, then alias placeholders, then groups — the
# order eager Typer registration produced.
_GROUP_COMMANDS = ("mark", "recurring", "secret")
_LAZY_COMMANDS: dict[str, tuple[str, str, dict[str, object]]] = {
    "init": ("coga.commands.init", "init", {}),
    "uninstall": ("coga.commands.uninstall", "uninstall", {}),
    "create": ("coga.commands.create", "create", {}),
    "launch": ("coga.commands.launch", "launch", {}),
    "bump": ("coga.commands.bump", "bump", {}),
    "block": ("coga.commands.block", "block", {}),
    "owner": ("coga.commands.owner", "owner", {}),
    "delete": ("coga.commands.delete", "delete", {}),
    "validate": ("coga.commands.validate", "validate", {}),
    "sync": ("coga.commands.sync", "sync", {}),
    "mark": ("coga.commands.mark", "app", {}),
    "recurring": ("coga.commands.recurring", "app", {}),
    "secret": ("coga.commands.secret", "app", {}),
    "run": (
        "coga.commands.run",
        "run",
        {
            "context_settings": {
                "ignore_unknown_options": True,
                "allow_extra_args": True,
            },
        },
    ),
}


def _load_command(name: str) -> TyperCommand | TyperGroup:
    module_name, attribute, settings = _LAZY_COMMANDS[name]
    target = getattr(importlib.import_module(module_name), attribute)
    if isinstance(target, typer.Typer):
        command: TyperCommand | TyperGroup = typer.main.get_group(target)
    else:
        holder = typer.Typer(add_completion=False)
        holder.command(name, **settings)(target)
        command = typer.main.get_command(holder)
    command.name = name
    return command


class _LazyGroup(TyperGroup):
    """Root group that builds built-in commands on demand; alias placeholders
    stay eagerly registered and list after the built-ins."""

    def list_commands(self, ctx: typer.Context) -> list[str]:
        commands = [n for n in _LAZY_COMMANDS if n not in _GROUP_COMMANDS]
        aliases = [n for n in self.commands if n not in _LAZY_COMMANDS]
        return [*commands, *aliases, *_GROUP_COMMANDS]

    def get_command(
        self, ctx: typer.Context, cmd_name: str
    ) -> TyperCommand | TyperGroup | None:
        if cmd_name not in self.commands and cmd_name in _LAZY_COMMANDS:
            self.commands[cmd_name] = _load_command(cmd_name)
        return self.commands.get(cmd_name)

    def resolve_command(
        self, ctx: typer.Context, args: list[str]
    ) -> tuple[str | None, TyperCommand | TyperGroup | None, list[str]]:
        if args and args[0] in {"launch", "recurring"}:
            from coga.session_limits import check_limit_environment

            try:
                check_limit_environment()
            except ConfigError as exc:
                ctx.fail(str(exc))
        if args[:1] == ["launch"]:
            for arg in args[1:]:
                if arg == "--":
                    break
                flag = arg.partition("=")[0]
                replacement = {"--idle-timeout": "--liveness-interval", "--max-session": "--session-limit"}
                if flag in replacement:
                    ctx.fail(f"{flag} was replaced by {replacement[flag]}")
        if args and args[0] not in self.commands and args[0] not in _LAZY_COMMANDS:
            # Typer's "Did you mean" draws on loaded commands only.
            for name in _LAZY_COMMANDS:
                self.get_command(ctx, name)
        return super().resolve_command(ctx, args)


app = typer.Typer(
    name="coga",
    help="Organize agent work in markdown.",
    no_args_is_help=True,
    add_completion=False,
    cls=_LazyGroup,
)


@app.callback()
def _root(
    version: bool = typer.Option(
        False,
        "--version",
        callback=_print_version_and_exit,
        is_eager=True,
        help="Print the coga version.",
    ),
) -> None:
    """Organize agent work in markdown."""


def _read_only_launch_requested(argv: list[str]) -> bool:
    """Select dispatch effects before any target/config-dependent launch work.

    Alias expansion has already produced the same argv as a direct launch.
    Operands after the CLI separator cannot change invocation policy.
    """
    options = argv[2:argv.index("--") if "--" in argv else len(argv)]
    return argv[1:2] == ["launch"] and "--read-only" in options


def _needs_no_config(args: list[str]) -> bool:
    """Whether this invocation reads neither aliases nor config: `--version`,
    or `--help` under a built-in command (alias names cannot shadow one).
    Neither sweeps state. Top-level `--help` still loads config to list the
    repo's `[aliases]`."""
    if args[:1] == ["--version"]:
        return True
    return (
        bool(args)
        and args[0] in _BUILTIN_COMMANDS
        and command_help_requested(args)
    )


def _register_alias_placeholder(name: str, expansion: str) -> None:
    """Register a no-op Typer command for `--help` discoverability.

    The actual dispatch happens via argv rewriting in `main()` before
    Typer ever sees the alias name; this placeholder exists so the alias
    appears in `coga --help` output.
    """

    @app.command(
        name,
        help=f"Alias → coga {expansion}",
        context_settings={"ignore_unknown_options": True, "allow_extra_args": True},
    )
    def _placeholder(  # pragma: no cover — never invoked; argv rewriting wins
        ctx: typer.Context,
    ) -> None:
        raise RuntimeError(
            f"alias {name!r} placeholder invoked — argv rewriting should have intercepted"
        )


def _restore_default_sigpipe() -> None:
    """Behave like a standard Unix filter when output is piped to a consumer
    that closes early (`coga status | head`).

    Python sets SIGPIPE to SIG_IGN and turns a write to a closed pipe into a
    `BrokenPipeError`; when that surfaces during the interpreter's
    shutdown-time stdout flush, CPython exits 120 with a noisy
    "Exception ignored" traceback instead of dying quietly. Restoring the
    default disposition makes the process terminate on SIGPIPE the way `cat`
    and `grep` do. It also fixes the well-known SIG_IGN-inheritance footgun for
    the many `git`/`gh` subprocesses coga spawns. Guarded for platforms
    without SIGPIPE (Windows).
    """
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)


def _run_app(cfg: Config | None = None) -> None:
    """Dispatch to Typer, reporting a malformed tasks tree without a traceback.

    Discovery raises `TaskLayoutError` (file-form tickets, a duplicate slug)
    from deep inside any command that lists or resolves tasks. Every front
    door reports it the same way: the message, which names the offending
    paths and the fix, on stderr, and exit 2.
    """
    from coga.tasks import TaskLayoutError

    try:
        app()
    except TaskLayoutError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        sys.exit(2)
    except Exception as exc:
        if cfg is not None:
            _log_crash(cfg, exc)
        raise


# The log ref of a crash event: a crash belongs to the invocation, not to a
# ticket, so it always goes to the session log.
CRASH_LOG_REF = "coga"


def _log_crash(cfg: Config, exc: BaseException) -> None:
    """Write an uncaught exception's traceback to the session log.

    One event, `crashed: coga <command>` followed by the capped traceback, so
    `recurring/autofix` finds the crash in the logs. It runs before the session
    exit publishes them. A repo with no loadable configuration has no log to
    write to; a failed write is reported and never replaces the crash itself.
    """
    import traceback

    from coga.config import launch_secret_values
    from coga.logfile import append_session_log
    from coga.slack_response import redact_slack_webhook_credentials
    from coga.text import TRACEBACK_LIMIT, cap_tail, redact_values

    label = "coga"
    if len(sys.argv) > 1 and sys.argv[1] in _BUILTIN_COMMANDS:
        label += " " + sys.argv[1]
    trace = "".join(traceback.format_exception(exc)).strip()
    trace = redact_slack_webhook_credentials(redact_values(trace, launch_secret_values(os.environ)))
    message = f"crashed: {label}\n{cap_tail(trace, TRACEBACK_LIMIT)}"
    try:
        append_session_log(cfg, CRASH_LOG_REF, "system", message)
    except OSError as log_exc:
        print(f"coga: could not log the crash: {log_exc}", file=sys.stderr)


def main() -> None:
    """Console-script entry point. Loads config, registers aliases, dispatches."""
    if os.name == "nt":
        # Windows console I/O already supports Unicode, but pipes otherwise
        # inherit the ANSI code page (often cp1252), even for `coga --help`.
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
    _restore_default_sigpipe()
    invoked_command = sys.argv[1] if len(sys.argv) > 1 else None
    recurring_all_invoked = (
        invoked_command == "recurring" and "--all" in sys.argv[2:]
    )
    # `coga init` (fresh or `--update`) is the create/recovery command — it
    # must run even when the current config is missing, legacy, or broken,
    # since repairing exactly that is often why it's invoked. A stale CLI plus
    # a migrated `coga.toml` would otherwise deadlock: the update that fixes
    # the CLI can't run because the stale CLI rejects the new config first.
    # `uninstall` shares this leniency: a broken/legacy config is itself a
    # reason to remove Coga, so it must not be blocked by config load failure.
    init_invoked = invoked_command in ("init", "uninstall")
    if _needs_no_config(sys.argv[1:]):
        _run_app()
        return
    # Eager alias discovery tolerates a missing `user`
    # (a teammate's fresh clone has no gitignored `coga.local.toml` yet).
    # Otherwise `coga`, `coga --help`, and every `<command> --help` would die
    # before Typer even parses them. Commands that act as someone still load
    # strictly in their own bodies and fail there with the actionable message.
    try:
        find_repo_root()
        cfg = load_config(require_user=False)
    except ConfigError as exc:
        msg = str(exc)
        if "No coga.toml found" in msg:
            help_invoked = command_help_requested(sys.argv[1:])
            known_command = (
                invoked_command in _BUILTIN_COMMANDS
                or invoked_command in _DEFAULT_ALIASES
            )
            if (
                known_command
                and not init_invoked
                and not recurring_all_invoked
                and not help_invoked
            ):
                typer.secho(
                    f"{msg}\nTo adopt an existing project, go to the project's "
                    "git root and run `coga init --user NAME`.",
                    fg=typer.colors.RED,
                    err=True,
                )
                sys.exit(2)
            cfg = None
        elif command_help_requested(sys.argv[1:]):
            cfg = None
        elif init_invoked or recurring_all_invoked:
            prefix = (
                f"Note: ignoring config error so `{sys.argv[1]}` can run"
                if init_invoked
                else "Note: ignoring current config error so the cross-repo "
                "recurring sweep can run"
            )
            typer.secho(
                f"{prefix} — {msg}",
                fg=typer.colors.YELLOW,
                err=True,
            )
            cfg = None
        else:
            typer.secho(msg, fg=typer.colors.RED, err=True)
            sys.exit(2)

    if invoked_command == "uninstall":
        if cfg and "uninstall" in cfg.aliases:
            print(
                "coga: ignoring legacy alias 'uninstall' from coga.toml "
                "('uninstall' is now a built-in command — remove the line "
                "under [aliases]).",
                file=sys.stderr,
            )
        _run_app()
        return

    user_aliases = cfg.aliases if cfg else {}
    aliases = {**_DEFAULT_ALIASES, **user_aliases}
    try:
        _validate_aliases(aliases)
    except ConfigError as exc:
        if init_invoked or recurring_all_invoked:
            prefix = (
                f"Note: ignoring config error so `{sys.argv[1]}` can run"
                if init_invoked
                else "Note: ignoring current config error so the cross-repo "
                "recurring sweep can run"
            )
            typer.secho(
                f"{prefix} — {exc}",
                fg=typer.colors.YELLOW,
                err=True,
            )
            cfg = None
            aliases = dict(_DEFAULT_ALIASES)
        else:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            sys.exit(2)
    for name, expansion in aliases.items():
        _register_alias_placeholder(name, expansion)

    if len(sys.argv) > 1 and sys.argv[1] in aliases:
        name = sys.argv[1]
        expansion = aliases[name]
        expanded = shlex.split(expansion)
        rest = sys.argv[2:]
        full = expanded + rest
        typer.secho(f"→ coga {' '.join(full)}", fg=typer.colors.BLUE, err=True)
        sys.argv = [sys.argv[0]] + full

    if _read_only_launch_requested(sys.argv):
        _run_app()
        return

    from coga.repl_supervisor import deferred_done_marker

    with deferred_done_marker():
        _run_with_session(cfg)


def _session_exit_wanted(argv: list[str], cfg: object) -> bool:
    """Whether this invocation runs the session exit when it ends.

    The one place for the exclusions: no config, `init`, help or version, a
    read-only launch, recurring work (including argument errors before the
    runner starts), `uninstall`, and `sync` with no argument (it runs the exit
    itself). Whether the process is outermost is checked separately
    (`coga.session.begin_session`).
    """
    if cfg is None or len(argv) < 2:
        return False
    args = argv[2:] if argv[1] == "--" else argv[1:]
    if not args:
        return False
    command = args[0]
    if command in ("init", "uninstall", "--version", "--help", "-h"):
        return False
    if command_help_requested(args) or _read_only_launch_requested(argv):
        return False
    if command == "recurring":
        return False
    if command == "run":
        recipe = args[2:3] if args[1:2] == ["--"] else args[1:2]
        return recipe != ["recurring-scan"]
    if command == "sync" and not [a for a in args[1:] if not a.startswith("-")]:
        return False
    return True


def _run_with_session(cfg: Config | None) -> None:
    """Dispatch, then run the session exit when this process owns the session.

    The hook runs after a normal return, `SystemExit`, or any other exception.
    The hook reports its own failure and leaves the command's exit code intact.
    """
    from coga.session import begin_session, run_session_exit

    owns = begin_session(cfg) if cfg is not None else False
    if not (owns and _session_exit_wanted(sys.argv, cfg)):
        _run_app(cfg)
        return
    try:
        _run_app(cfg)
    finally:
        run_session_exit(cfg)


if __name__ == "__main__":
    main()
