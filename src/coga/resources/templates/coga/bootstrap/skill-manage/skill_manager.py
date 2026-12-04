"""Coga-managed skill install, update, status, and removal helpers."""

from __future__ import annotations

import re
import shlex
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from coga.config import Config
from coga.github_source import github_owner_repo
from coga.paths import bundled_skills_root, skills_root
from coga.skill import Skill
from coga.text import strip_ansi


# Provenance file the retired `coga skill install-url` wrote beside SKILL.md.
# Nothing reads it any more; `update` deletes a leftover copy (see
# `_remove_legacy_url_provenance`) and `skill-status` names it.
LEGACY_URL_PROVENANCE = ".coga-source.json"
GH_SKILL_REQUIRED = (
    "GitHub CLI 2.90.0+ with `gh skill` is required for this command. "
    "Upgrade `gh`, then verify with `gh skill --help`."
)

Runner = Callable[[Sequence[str], Path | None], subprocess.CompletedProcess[str]]


class SkillManagerError(Exception):
    """Raised for user-facing skill-management failures."""


class GhSkillUnavailableError(SkillManagerError):
    """Raised when `gh skill` is unavailable — gh missing or older than 2.90."""


@dataclass
class SkillResult:
    name: str
    source_type: str
    status: str
    message: str
    changed: bool = False
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class VerificationResult:
    command: str
    returncode: int
    stdout: str = ""
    stderr: str = ""


@dataclass
class SkillUpdateSummary:
    results: list[SkillResult] = field(default_factory=list)
    verification: list[VerificationResult] = field(default_factory=list)
    pr_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for result in self.results:
            counts[result.status] = counts.get(result.status, 0) + 1
        return {
            "counts": counts,
            "results": [asdict(result) for result in self.results],
            "verification": [asdict(result) for result in self.verification],
            "pr_url": self.pr_url,
        }


def install_github_skill(
    cfg: Config,
    source: str,
    skill: str | None = None,
    *,
    runner: Runner | None = None,
) -> SkillResult:
    args = ["install", source]
    if skill:
        args.append(skill)
    args.extend(["--dir", str(skills_root(cfg))])
    run_gh_skill(args, runner=runner)
    name = skill or source
    return SkillResult(
        name=name,
        source_type="github",
        status="installed",
        message=f"installed {name} through gh skill",
        changed=True,
        details={"command": ["gh", "skill", *args]},
    )


def install_local_skill(
    cfg: Config,
    path: Path,
    skill: str | None = None,
    *,
    runner: Runner | None = None,
) -> SkillResult:
    source = path.expanduser().resolve()
    if not source.is_dir():
        raise SkillManagerError(f"Local skill path is not a directory: {source}")
    args = ["install", str(source)]
    if skill:
        args.append(skill)
    args.extend(["--from-local", "--dir", str(skills_root(cfg))])
    run_gh_skill(args, runner=runner)
    name = skill or source.name
    return SkillResult(
        name=name,
        source_type="local",
        status="installed",
        message=f"installed {name} through gh skill --from-local",
        changed=True,
        details={"command": ["gh", "skill", *args]},
    )


def update_skills(
    cfg: Config,
    skill: str | None = None,
    *,
    all_skills: bool = False,
    runner: Runner | None = None,
) -> SkillUpdateSummary:
    if all_skills and skill:
        raise SkillManagerError("Pass either a skill name or --all, not both.")
    if not all_skills and not skill:
        raise SkillManagerError("Pass a skill name, or use --all.")

    summary = SkillUpdateSummary()
    bundled_refs = _bundled_skill_refs(cfg)
    root = skills_root(cfg)
    if all_skills:
        # One row per *installed* GitHub-backed skill. First-party repo skills,
        # `install-local` directories and hand-vendored packs have no update
        # source and emit no row. Bundled refs without `gh skill` metadata
        # also emit no row, even with a repo twin.
        planned: list[tuple[str, Path, str]] = []
        for skill_dir in list_installed_skill_dirs(root):
            ref = _skill_ref_from_path(root, skill_dir)
            legacy = _remove_legacy_url_provenance(ref, skill_dir)
            if legacy is not None:
                summary.results.append(legacy)
            if _managed_update_source(skill_dir, ref, bundled_refs) == "github":
                planned.append((ref, skill_dir, "github"))
        summary.results.extend(_run_planned_updates(cfg, planned, runner=runner))
        return summary

    skill_ref = skill or ""
    target_path = _skill_target(cfg, skill_ref)
    if not target_path.exists() and skill_ref in bundled_refs:
        summary.results.append(_bundled_update_result(skill_ref, installed=False))
        return summary

    target = resolve_installed_skill_dir(cfg, skill_ref)
    legacy = _remove_legacy_url_provenance(skill_ref, target)
    if legacy is not None:
        summary.results.append(legacy)
    source = _managed_update_source(target, skill_ref, bundled_refs)
    if source is None:
        if legacy is None:
            summary.results.append(
                SkillResult(
                    name=skill_ref,
                    source_type="unknown",
                    status="unmanaged",
                    message=(
                        "no managed update source: SKILL.md carries no `gh skill` "
                        "GitHub metadata; reinstall with `coga skill install` to "
                        "enable updates"
                    ),
                )
            )
        return summary
    summary.results.extend(
        _run_planned_updates(cfg, [(skill_ref, target, source)], runner=runner)
    )
    return summary


def _managed_update_source(
    skill_dir: Path, ref: str, bundled_refs: set[str]
) -> str | None:
    """Which updater owns an installed skill: `github`, `bundled`, or None.

    `gh skill` frontmatter wins; a bundled twin is decided by ref, not by
    anything in the directory.
    """
    if gh_skill_repo(skill_dir) is not None:
        return "github"
    if ref in bundled_refs:
        return "bundled"
    return None


def _remove_legacy_url_provenance(ref: str, skill_dir: Path) -> SkillResult | None:
    """Delete a `.coga-source.json` left by the retired `install-url`.

    Coga no longer updates URL-installed skills, so the file is dead metadata
    that would otherwise mislead a reader into thinking the directory is
    managed. The delete is reported as a changed row so it is visible in the
    update output and lands in the `--pr` commit for review.
    """
    path = skill_dir / LEGACY_URL_PROVENANCE
    if not path.is_file():
        return None
    path.unlink()
    return SkillResult(
        name=ref,
        source_type="url",
        status="removed-url-provenance",
        message=(
            f"deleted {LEGACY_URL_PROVENANCE}: Coga no longer installs or "
            "updates skills from URLs, so this skill is now unmanaged; refresh "
            "it by hand or reinstall it with `coga skill install`"
        ),
        changed=True,
        details={"removed_path": str(path)},
    )


def _run_planned_updates(
    cfg: Config,
    planned: Sequence[tuple[str, Path, str]],
    *,
    runner: Runner | None,
) -> list[SkillResult]:
    # Fail loud on a missing `gh skill` before the first update. Nested
    # gh-backed refs are refused without reaching gh.
    if any(source == "github" and "/" not in ref for ref, _dir, source in planned):
        ensure_gh_skill(runner=runner)
    results: list[SkillResult] = []
    for ref, _skill_dir, source in planned:
        if source == "github":
            results.append(_update_gh_backed_skill(cfg, ref, runner=runner))
        else:
            results.append(_bundled_update_result(ref, installed=True))
    return results


def status_skills(cfg: Config) -> list[SkillResult]:
    results: list[SkillResult] = []
    bundled_refs = _bundled_skill_refs(cfg)
    local_refs: set[str] = set()
    for skill_dir in list_installed_skill_dirs(skills_root(cfg)):
        ref = _skill_ref_from_path(skills_root(cfg), skill_dir)
        local_refs.add(ref)
        if gh_skill_repo(skill_dir) is not None:
            result = SkillResult(
                name=ref,
                source_type="github",
                status="delegated",
                message="managed by gh skill metadata",
            )
        else:
            message = "no gh skill metadata"
            if (skill_dir / LEGACY_URL_PROVENANCE).is_file():
                message += (
                    f"; stale {LEGACY_URL_PROVENANCE} from the retired "
                    "install-url is ignored and `coga skill update` deletes it"
                )
            result = SkillResult(
                name=ref,
                source_type="unknown",
                status="unmanaged",
                message=message,
            )
        if ref in bundled_refs:
            result = _local_override_result(result)
        results.append(result)
    for ref in sorted(bundled_refs - local_refs):
        results.append(_bundled_status_result(ref))
    return results


def resolve_installed_skill_dir(cfg: Config, skill_ref: str) -> Path:
    target = _skill_target(cfg, skill_ref)
    if not target.exists():
        raise SkillManagerError(f"Installed skill not found: {skill_ref}")
    if not (target / "SKILL.md").is_file():
        raise SkillManagerError(f"Exact skill path has no SKILL.md: {target}")
    return target


def remove_skill(cfg: Config, skill_ref: str) -> Path:
    target = resolve_installed_skill_dir(cfg, skill_ref)
    if target.is_symlink():
        target.unlink()
    else:
        shutil.rmtree(target)
    return target


def render_update_pr_body(summary: SkillUpdateSummary) -> str:
    lines = [
        "## Summary",
        "",
        "- Ran `coga skill update --all` for Coga-managed skills.",
    ]
    counts = summary.to_dict()["counts"]
    if counts:
        lines.append(
            "- Results: "
            + ", ".join(f"{key}={value}" for key, value in sorted(counts.items()))
        )
    lines.extend(["", "## Skill Results", ""])
    if not summary.results:
        lines.append("- No installed skills found.")
    for result in summary.results:
        lines.append(
            f"- `{result.name}`: {result.status} ({result.source_type}) - {result.message}"
        )
    lines.extend(["", "## Verification", ""])
    if not summary.verification:
        lines.append("- Not run.")
    for result in summary.verification:
        status = "pass" if result.returncode == 0 else f"fail ({result.returncode})"
        lines.append(f"- `{result.command}`: {status}")
    return "\n".join(lines).rstrip() + "\n"


def run_gh_skill(
    args: Sequence[str],
    *,
    runner: Runner | None = None,
    checked: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run `gh skill <args>`; with `check`, a non-zero exit raises.

    `check=False` hands the raw `CompletedProcess` back to a caller that
    classifies gh's exit code and output itself.
    """
    if not checked:
        ensure_gh_skill(runner=runner)
    command = ["gh", "skill", *args]
    result = (runner or run_subprocess)(command, None)
    if check and result.returncode != 0:
        stderr = (result.stderr or result.stdout).strip()
        translated = _translate_gh_skill_error(args, stderr)
        if translated is not None:
            raise SkillManagerError(translated)
        raise SkillManagerError(
            f"`{shlex.join(command)}` failed with exit {result.returncode}:\n"
            f"{stderr}"
        )
    return result


def _translate_gh_skill_error(args: Sequence[str], stderr: str) -> str | None:
    if "must specify a skill name when not running interactively" not in stderr:
        return None
    if len(args) < 2 or args[0] != "install":
        return None
    source = args[1]
    lines = [
        f"`gh skill install {source}` could not pick a skill: `gh` only "
        "auto-picks in interactive mode, and coga always runs it with "
        "captured output.",
        f"Rerun with a skill name: `coga skill install {source} <skill>`.",
    ]
    if "--from-local" in args:
        lines.append(f"List candidates with `ls {source}`.")
    else:
        repo = _github_owner_repo(source)
        if repo is not None:
            lines.append(
                f"List candidates with `gh api repos/{repo}/contents/skills`."
            )
    return "\n".join(lines)


def _github_owner_repo(source: str) -> str | None:
    return github_owner_repo(source)


def ensure_gh_skill(*, runner: Runner | None = None) -> None:
    command = ["gh", "skill", "--help"]
    try:
        result = (runner or run_subprocess)(command, None)
    except FileNotFoundError as exc:
        raise GhSkillUnavailableError(GH_SKILL_REQUIRED) from exc
    if result.returncode != 0:
        output = (result.stderr or result.stdout).strip()
        normalized = output.lower()
        old_gh = (
            'unknown command "skill" for "gh"' in normalized
            or "unknown command: skill" in normalized
        )
        if old_gh:
            # Old gh follows the unknown-command line with its full usage
            # screen; keep only that first line so callers can report it once.
            detail = output.splitlines()[0].strip() if output else ""
            message = f"{GH_SKILL_REQUIRED}\n{detail}" if detail else GH_SKILL_REQUIRED
            raise GhSkillUnavailableError(message)
        message = f"{GH_SKILL_REQUIRED}\n{output}" if output else GH_SKILL_REQUIRED
        raise SkillManagerError(message)


def run_subprocess(
    args: Sequence[str],
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    argv = list(args)
    return subprocess.run(
        argv,
        cwd=cwd,
        text=True, encoding="utf-8",
        capture_output=True,
        check=False,
    )


def list_installed_skill_dirs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    out: list[Path] = []
    for skill_md in sorted(root.rglob("SKILL.md")):
        skill_dir = skill_md.parent
        if any(
            skill_dir != existing and skill_dir.is_relative_to(existing)
            for existing in out
        ):
            continue
        out.append(skill_dir)
    return out


# The frontmatter key `gh skill` injects into an installed SKILL.md and reads
# back to decide whether a skill is updatable (`source.ParseMetadataRepo`).
GH_SKILL_REPO_KEY = "github-repo"

# `gh skill update` has no machine-readable output; these are the exact
# per-skill lines it prints (gh 2.92, `pkg/cmd/skills/update/update.go`), on
# stdout for a success and stderr for everything else. Icons are stripped
# first: gh prefixes warnings with `!`, failures with `X` and pins with `⊘`,
# and adds ANSI colour when forced to a TTY.
_GH_UPDATE_LINE_PREFIX_RE = re.compile(r"^[\s!X✓⊘•]*")


def gh_skill_repo(skill_dir: Path) -> str | None:
    """Return the repository `gh skill` recorded in SKILL.md, or None.

    This is the same test `gh skill update` applies: a skill is GitHub-backed
    exactly when its frontmatter `metadata` carries `github-repo`. A first-party
    skill that merely mentions github.com in its body is not.
    """
    try:
        skill = Skill.load(skill_dir / "SKILL.md")
    except (OSError, ValueError, yaml.YAMLError):
        return None
    meta = skill.frontmatter.get("metadata")
    if not isinstance(meta, dict):
        return None
    repo = meta.get(GH_SKILL_REPO_KEY)
    if not isinstance(repo, str) or not repo.strip():
        return None
    return repo


def _update_gh_backed_skill(
    cfg: Config,
    skill_ref: str,
    *,
    runner: Runner | None = None,
) -> SkillResult:
    """Run `gh skill update` for one skill and report what gh did to it.

    One invocation per skill, not one `--all` for the tree: gh names only the
    skills it changed or failed, never the ones it found current, and when a
    repository's ref does not resolve it warns about the first skill from that
    repository and silently skips the rest. Asking about one skill at a time
    turns every outcome into a line this function can classify. `--all` here
    only suppresses the interactive confirmation. The caller has already
    probed for `gh skill`.
    """
    args = ["update", "--dir", str(skills_root(cfg)), "--all", skill_ref]
    command = ["gh", "skill", *args]
    if "/" in skill_ref:
        # gh reinstalls an updated skill at `--dir/<name>` regardless of where
        # it found it (verified on gh 2.92: `ns/x` is deleted and `x` created,
        # printed as a clean `Updated ns/x`). Refuse before gh moves anything
        # rather than commit a silent rename as a routine update.
        flat = skill_ref.rsplit("/", 1)[-1]
        return SkillResult(
            name=skill_ref,
            source_type="github",
            status="failed",
            message=(
                f"`gh skill update` reinstalls at the root of the skills tree "
                f"and would move `{skill_ref}` to `{flat}`; reinstall it at the "
                f"root before updating"
            ),
            details={"command": command, "returncode": None, "stdout": "", "stderr": ""},
        )
    completed = run_gh_skill(args, runner=runner, checked=True, check=False)
    return classify_gh_update_output(
        skill_ref,
        returncode=completed.returncode,
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
        command=command,
    )


def classify_gh_update_output(
    skill_ref: str,
    *,
    returncode: int,
    stdout: str,
    stderr: str,
    command: Sequence[str],
) -> SkillResult:
    """Turn one `gh skill update <skill>` run into a measured `SkillResult`.

    Statuses use the skill-update job's vocabulary so it buckets them without
    a translation table: `updated`, `unchanged`, `fetch-failed`
    (gh could not resolve, discover, or install the upstream), and
    `skipped-pinned`. Output this function does not recognise is reported as
    `failed` carrying gh's own words, so an unexpected gh change lands under
    follow-up rather than being read as a clean no-op.
    """
    details: dict[str, Any] = {
        "command": list(command),
        "returncode": returncode,
        "stdout": stdout.strip(),
        "stderr": stderr.strip(),
    }

    def result(status: str, message: str, *, changed: bool = False) -> SkillResult:
        return SkillResult(
            name=skill_ref,
            source_type="github",
            status=status,
            message=message,
            changed=changed,
            details=details,
        )

    lines = [
        _GH_UPDATE_LINE_PREFIX_RE.sub("", strip_ansi(raw)).strip()
        for raw in (stdout + "\n" + stderr).splitlines()
    ]
    lines = [line for line in lines if line]
    if f"Updated {skill_ref}" in lines:
        # gh lists the pending change as `<ref> (<repo>) <old> > <new> [<ref>]`
        # before applying it; carry that into the message when present.
        pending = next(
            (line for line in lines if line.startswith(f"{skill_ref} (")), skill_ref
        )
        detail = pending.removeprefix(skill_ref).strip()
        return result("updated", f"updated by gh skill {detail}".strip(), changed=True)
    for line in lines:
        if line.startswith(f"Failed to update {skill_ref}:"):
            reason = line.split(":", 1)[1].strip()
            return result("fetch-failed", f"gh skill could not update it: {reason}")
        if line.startswith(f"Skipping {skill_ref}:"):
            reason = line.split(":", 1)[1].strip()
            return result("fetch-failed", f"gh skill skipped it: {reason}")
        if line.startswith(f"{skill_ref} is pinned to "):
            return result("skipped-pinned", line.removeprefix(f"{skill_ref} ").strip())
    if returncode == 0 and any(line.startswith("All skills are up to date") for line in lines):
        return result("unchanged", "gh skill found it current")
    # `message` renders as one report bullet; the full output is in `details`.
    first_line = lines[0] if lines else "no output"
    if len(lines) > 1:
        first_line += f" (+{len(lines) - 1} more lines in details)"
    return result(
        "failed",
        f"unrecognised `gh skill update` outcome (exit {returncode}): {first_line}",
    )


def _bundled_skill_refs(cfg: Config) -> set[str]:
    return {
        _skill_ref_from_path(bundled_skills_root(cfg), skill_dir)
        for skill_dir in list_installed_skill_dirs(bundled_skills_root(cfg))
    }


def _local_skill_refs(cfg: Config) -> set[str]:
    return {
        _skill_ref_from_path(skills_root(cfg), skill_dir)
        for skill_dir in list_installed_skill_dirs(skills_root(cfg))
    }


def _bundled_status_result(ref: str) -> SkillResult:
    return SkillResult(
        name=ref,
        source_type="bundled",
        status="package-backed",
        message=(
            "bundled with coga; update by upgrading the coga package"
        ),
    )


def _bundled_update_result(ref: str, *, installed: bool) -> SkillResult:
    # An installed twin shadows the packaged copy (`coga skill-status` calls it
    # `local-override`), so a package upgrade would not change the directory
    # this row names; only an uninstalled bundled ref is updated that way.
    if installed:
        message = (
            "repo copy of a package-bundled skill; it shadows the packaged copy "
            "and is maintained in this repo, so `coga skill update` leaves it alone"
        )
    else:
        message = (
            "bundled skill updates come from the coga package; run "
            "`pip install --upgrade coga`"
        )
    return SkillResult(
        name=ref,
        source_type="bundled",
        status="skipped-bundled",
        message=message,
    )


def _local_override_result(result: SkillResult) -> SkillResult:
    details = dict(result.details)
    details["local_status"] = result.status
    details["local_source_type"] = result.source_type
    return SkillResult(
        name=result.name,
        source_type=result.source_type,
        status="local-override",
        message=f"{result.message}; shadows bundled package-backed skill",
        changed=result.changed,
        details=details,
    )


def _skill_target(cfg: Config, skill_ref: str) -> Path:
    ref = _safe_skill_ref(skill_ref)
    return skills_root(cfg).joinpath(*ref.parts)


def _safe_skill_ref(skill_ref: str) -> PurePosixPath:
    cleaned = skill_ref.strip()
    ref = PurePosixPath(cleaned)
    if not cleaned or str(ref) == "." or ref.is_absolute():
        raise SkillManagerError(f"Invalid skill name: {skill_ref!r}")
    if any(part in {"", ".", ".."} for part in ref.parts):
        raise SkillManagerError(f"Invalid skill name: {skill_ref!r}")
    return ref


def _skill_ref_from_path(root: Path, skill_dir: Path) -> str:
    return skill_dir.relative_to(root).as_posix()


