---
title: Handle gh not being installed by default
status: canceled
owner: zach
created: 2026-11-30 21:59
workflow:
  name: code/design-then-implement
  enter: git/ticket-enter
  exit: git/ticket-exit
  steps:
  - name: design
    contexts:
    - coga/steps/code/design
    assignee: agent
  - name: evaluate-design
    contexts:
    - coga/steps/code/review-design
    assignee: other-agent
  - name: review-design
    assignee: owner
  - name: implement
    contexts:
    - coga/steps/code/implement
    assignee: agent
    requires: branch
  - name: peer-review
    contexts:
    - coga/steps/code/peer-review
    assignee: other-agent
  - name: open-pr
    assignee: agent
    requires: pr
  - name: review
    contexts:
    - coga/steps/code/address-pr-comments
    assignee: owner
agent: claude
contexts:
- coga/init
- coga-dev/microkernel
---

## Description

`coga init` should get `gh` onto the machine when it is missing, on every
platform (macOS, Windows, Linux): offer to install it, and install it on a
yes. Getting `gh` is the first step of every install. Today the offer works
only when init finds a known package manager. `init._package_manager` tries
`brew` on macOS, `winget` on Windows, and apt-get, dnf, pacman or brew on
Linux. `init._offer_install` returns False when none is found, and also when
sudo is needed but missing. The clearest case is a fresh Mac, which has no
Homebrew. In those cases the user falls through to a yellow "Optional tools
not on PATH" warning. Give `init` a route to `gh` that works on all three
platforms without a package manager, and present `gh` as needed rather than
as one more optional tool.

Order of routes when `gh` is missing:

1. **A package manager is present.** Keep today's offer (`brew`, `winget`,
   or `apt-get`/`dnf`/`pacman` with sudo).
2. **That install fails, or no package manager is usable.** Ask again and
   fall back to the package-manager-free route. Package-manager failures
   include a non-zero exit, a missing package (older Debian/Ubuntu or RHEL
   without GitHub's repo), sudo missing or refused, and `gh` still not on
   `PATH` afterwards.
3. **Everything fails or the user declines.** Show the plain "`gh` is
   needed" message with the install link.

A "no" at any prompt ends the chain. Never ask twice for the same route.

Done when: on each of macOS, Windows and Linux, interactive `coga init` on
a machine with no usable package manager and no `gh` asks to install `gh` and, on a yes, installs a working `gh`. Success means
`gh` resolves on the current process's `PATH`, and init then offers
`gh auth login` as it already does. An install that only becomes visible in
a new shell must say so explicitly, using `_offer_install`'s existing note. Declining, a failed install, or a
non-interactive init prints a clear "`gh` is needed for PR workflows, install
it from https://cli.github.com" message, not the "optional tools" heading.
`init` still never fails because `gh` is missing. `tests/test_init.py`
covers the no-package-manager path for each platform, and the fallback
after a failed package-manager install, through an injectable install seam.
No test touches the network. The `coga/init` topic describes the new
behaviour.

### Owner direction

- Zach on 2026-11-04: "install it if it's not there! or ask the user". The
  default is to install, behind the same yes/no confirm `_offer_install`
  already uses (default yes). Nothing installs without a yes.
- Zach on 2026-10-21: `gh` is required and should be installed, offered
  through `coga init` if that is the way to do it.
- "Required" means *presented* as needed. It does not mean `required_at_init`.
  `git` is the only tool that stops init, and a user who never opens PRs must
  still be able to init. Every `gh` consumer already enforces it at the point
  of use. Ask the owner before turning a missing `gh` into an init failure.
- Zach on 2026-11-12, at `review-design`: approved the resolutions of the
  evaluator's four must-fix findings and the four open questions now written
  into *Design decisions*, acceptance criteria and *Proposed shape*. Zach
  also wants to hand-test the change in VMware VMs (see the VM criterion).

### Design decisions

This section answers the "open for the design step" questions. The owner
approves it at `review-design`.

- **Mechanism: download the official release archive.** The route needs no
  package manager and no sudo. Bootstrapping Homebrew is rejected: it needs
  sudo and the Xcode CLT, and takes minutes, which is out of proportion
  (see *Out of scope*). The documented link is the final fallback.
- **Asset per platform.** Use the archive, never the installer:
  - macOS: `gh_<v>_macOS_{arm64,amd64}.zip`. The universal `.pkg` needs
    `installer` and sudo.
  - Windows: `gh_<v>_windows_{amd64,arm64}.zip`. The `.msi` needs elevation.
  - Linux: `gh_<v>_linux_{amd64,arm64}.tar.gz`. The `.deb` and `.rpm` need
    root.

  Each archive is self-contained, and only the one binary is copied out
  (layout under *Context*).
- **Architecture.** Map `platform.machine()` lowercased: `x86_64`/`amd64` →
  `amd64`, `arm64`/`aarch64` → `arm64`. Anything else (i386, armv6/7)
  makes the route unavailable, with no prompt. Under Rosetta, x86_64 Python
  reports `x86_64` and gets the amd64 build, which runs. That is acceptable.
- **Trust: pin the version and SHA-256 digests in the package.** Do not
  resolve "latest".
  - A digest shipped in the coga wheel anchors integrity in coga's own
    release (PyPI). A checksums file fetched from the same GitHub release
    would prove only transport integrity.
  - Pinning needs no API call, so there is no rate limit and no `latest`
    redirect to follow.
  - Tests are deterministic.
  - Cost: the pinned `gh` ages between coga releases. Initial pin: 2.103.3,
    with digests under *Context*.
  - Updating: `gh` prints its own "new release available" notice. The user
    updates by re-downloading from https://cli.github.com, or by installing a
    package manager. `coga init` installs only when `gh` is missing and never
    upgrades it. The `coga/init` topic says so.
- **Install directory: plan, never create, before consent.** Planning the
  destination (`plan_install_dir()`) writes nothing. It returns the first
  eligible candidate. A candidate is eligible when it is on `PATH` (reuse
  `_on_path`), is not a system directory (below), and either exists as a
  writable directory (`os.access(W_OK)`) or does not exist yet and its
  nearest existing ancestor is a writable directory. Candidates, in order:
  1. The parent of the unresolved `shutil.which("coga")`. This is the
     directory the user already runs coga from: uv tool's and pipx's
     `~/.local/bin` (`%USERPROFILE%\.local\bin` on Windows). Skip it when
     coga runs from a virtualenv (`sys.prefix != sys.base_prefix`) *and* the
     directory is inside `sys.prefix`, so a project `.venv/bin` or editable
     checkout never receives `gh`. uv tool and pipx place the shim outside
     the tool venv, so they pass.
  2. `Path.home() / ".local" / "bin"` on all three platforms.
  3. `Path.home() / "bin"`, POSIX only.

  **System directories are never eligible**, even when the coga shim lives
  there. A candidate is a system directory unless it resolves inside
  `Path.home()`. This excludes `/usr/local/bin`, `/opt/homebrew/bin`,
  `/usr/bin`, `Program Files` and `WindowsApps`.

  If no candidate qualifies, the plan is `~/.local/bin`, marked as expected
  off-`PATH`. It is eligible only if it exists writable or its nearest
  existing ancestor is writable. Otherwise the route is unavailable, with no
  prompt.

  The directory is created (`mkdir(parents=True, exist_ok=True)`) only
  after the user says yes *and* the digest verifies. Whether the install is
  `INSTALLED` or `OFF_PATH` is decided afterwards from
  `shutil.which("gh")`, not from the plan. A missing `~/.local/bin` that is
  already listed on `PATH` therefore ends as `INSTALLED`, and the
  `gh auth login` offer follows.
- **Exclusive atomic publication.** Never use `os.replace`, which overwrites.
  Write the binary to a temp file in the destination directory
  (`tempfile.mkstemp(dir=...)`), flush and `fsync`, chmod 0755 on POSIX,
  then publish with an operation that fails if the destination exists:
  - POSIX: `os.link(tmp, dest)`, then unlink the temp file;
  - Windows: `os.rename(tmp, dest)`, which raises `FileExistsError` when
    `dest` exists.

  A destination that exists in any form, including a symlink or a dangling
  symlink (`os.path.lexists`), is never followed or replaced. A
  `FileExistsError` at publication, even when the earlier check saw nothing,
  removes the temp file and reports "`<dest>` already exists, not
  overwritten" (`FAILED`). Any other `OSError` from `os.link` (for example a
  filesystem without hard links) removes the temp file and is `FAILED` with
  its reason. The temp file is removed on every failure path.
- **"No `gh` package" means the manifest, not the distro.** The package
  manager route is skipped, and the download becomes the *first* prompt,
  only when it is unusable before running anything: no manager found, no
  `gh` recipe for that manager in `dependencies.DEPENDENCIES` (static
  check), or root needed with no `sudo`. When the distro's configured
  repositories lack `gh` (older Debian/Ubuntu, RHEL without GitHub's repo),
  the manager exits non-zero. That is a package-manager *failure*, followed
  by the second offer. No availability preflight (`apt-cache`, `dnf info`).
- **Placement: a co-versioned part of `init`'s contract.** `init` is not in
  `coga-dev/microkernel`'s open-placement table. The new code earns its
  package home under rule 2 (reviewed, co-versioned command contract): the
  pinned `gh` version and SHA-256 table is the integrity anchor *because* it
  ships in coga's own release. An edge copy using only stable CLI and
  filesystem interfaces could be swapped or drift independently of the
  wheel and would lose that guarantee. So the pin table and the download
  route stay in the package as `src/coga/gh_release.py`, imported only by
  `commands/init.py`. It is not shared infra, and the spec no longer cites
  `agent_cli_setup.py` as precedent. The `coga-dev/microkernel` topic needs
  no change.
- **Pin maintenance.** The pin is bumped by hand at each coga release, and
  sooner for a `gh` security release. Re-verify all six digests against
  `gh_<v>_checksums.txt`. The `coga/init` topic and the module docstring say so.
- **Off-`PATH` fallback: install anyway.** Owner-approved: a working binary
  plus "add this directory to PATH" beats a link alone.
- **Shown before the confirm.** The exact URL
  (`https://github.com/cli/cli/releases/download/v<v>/<asset>`), the pinned
  SHA-256, and the destination file path. When the destination is the
  off-`PATH` fallback, also say that it is not on `PATH` yet.
- **Gatekeeper (macOS): non-issue.** Quarantine (`com.apple.quarantine`) is
  set only by apps that opt in, such as browsers. Bytes written by urllib and
  `zipfile` carry none, so Gatekeeper never assesses the binary. gh's
  release binaries are also Developer-ID signed, which Apple Silicon's
  signature requirement needs.
- **SmartScreen (Windows): non-issue.** SmartScreen keys on the
  Mark-of-the-Web (`Zone.Identifier` stream), which browsers and Attachment
  Manager add. A file written by Python has none. `gh.exe` is also
  Authenticode-signed by GitHub.
- **Fresh-Mac `git` stub.** The `gh` offer is never reached with a stub
  `git`. `_require_init_tools` passes because `shutil.which` finds
  `/usr/bin/git`. But `_do_init` then calls `_require_git_work_tree`,
  `_host_ignores_coga` and `_check_git_identity` before
  `_offer_optional_tools`. Each of these either needs a repo the user created
  with `git init` (which triggers the CLT install) or runs `git` and hits
  the stub. The README's macOS Git note (`xcode-select --install`)
  already covers this. Better stub detection is not part of this ticket.
- **Linux with a package manager but no sudo.** `_offer_install` gives up
  without prompting. The new chain treats that as "package manager
  unavailable" and offers the download.

### Acceptance criteria

- [ ] Interactive init, `gh` missing, with a usable package manager: the
      package-manager offer is unchanged (same "Will run: …" line and
      confirm). A yes that leaves `gh` on `PATH` ends the chain, and
      `_offer_gh_login` runs as today.
- [ ] If that install exits non-zero, or leaves `gh` off `PATH`, init asks
      once more and offers the release download. It never repeats the
      package-manager prompt.
- [ ] No package manager, a manager with no `gh` recipe in
      `dependencies.DEPENDENCIES`, or root needed with no `sudo`: the
      *first* prompt is the release download, on darwin, win32 and linux
      alike. A distro whose repositories lack `gh` makes the manager exit
      non-zero, which follows the failure path above (two prompts).
- [ ] Declining the package-manager offer ends the chain: the download is
      never offered and the downloader is never called.
- [ ] The download prompt prints the URL, the pinned SHA-256 and the
      destination path before the confirm (default from `dep.offer_install`,
      that is yes).
- [ ] On a yes, init downloads the asset for the platform and architecture,
      verifies the pinned SHA-256 before writing anything, and copies only
      the `gh` binary into the chosen directory, creating that directory
      only now. Publication is atomic and exclusive (see *Exclusive atomic
      publication*): a temp file in the same directory, then `os.link`
      (POSIX) or `os.rename` (Windows). It never uses `os.replace`. On POSIX
      the file is mode 0755. An existing destination, including a symlink
      or one created after the initial check, is never overwritten; init
      reports it and the temp file is removed.
- [ ] Declining, or any failure before publication, leaves the filesystem
      unchanged: no destination directory is created and no file is
      written.
- [ ] On success `shutil.which("gh")` resolves, and the existing
      `_offer_gh_login` offer follows.
- [ ] `INSTALLED` versus `OFF_PATH` is decided by `shutil.which("gh")`
      after the write, not by the plan.
- [ ] No system directory (anything not inside `Path.home()`) is ever
      chosen, even when the coga shim lives there.
- [ ] Installed into the off-`PATH` fallback: init says so explicitly,
      naming the path and asking the user to add the directory to `PATH`.
      It reuses the existing "not on PATH yet — open a new shell" note,
      factored out of `_offer_install`. It prints no "needed" message and
      does not fall back further.
- [ ] A "no" at any prompt ends the chain.
- [ ] Declining, every route failing (download error, checksum mismatch,
      binary missing from the archive, unsupported architecture, no
      writable directory), or a non-interactive init prints
      ``"`gh` is needed for PR workflows, install it from https://cli.github.com"``
      to stderr. The output no longer contains
      "Optional tools not on PATH".
- [ ] A download or checksum failure prints its own one-line reason
      (yellow, stderr) before that message. No traceback.
- [ ] `coga init` never exits non-zero because `gh` is missing.
      `test_dep_check_ignores_missing_gh` still passes.
- [ ] `git`'s behaviour in `_require_init_tools` is unchanged: same offer,
      and a missing tool still exits 2.
- [ ] `op`'s note (`_note_missing_op`) and its never-offered behaviour are
      unchanged.
- [ ] `dependencies.DEPENDENCIES`'s `gh.purpose` presents `gh` as needed for
      PR workflows, still not enforced at init.
- [ ] `tests/test_init.py` covers, through a monkeypatched download seam
      with no network:
      - no-package-manager → download → success, parametrized over darwin,
        win32 and linux. Each test builds an in-memory archive in that
        platform's layout and patches the pinned digest to match.
      - package-manager install fails (non-zero exit) → download offered →
        success.
      - package-manager install succeeds but `gh` is still off `PATH` →
        download offered.
      - download declined → "needed" message, nothing written.
      - checksum mismatch → nothing written, "needed" message.
      - existing file at the destination → not overwritten.
      - destination (regular file, and separately a dangling symlink)
        created after the plan but before publication → not overwritten,
        temp file removed, "needed" message.
      - fallback directory off `PATH` → explicit note, no "needed" message.
      - declining with a nonexistent fallback directory → the directory is
        still absent afterwards.
      - nonexistent `~/.local/bin` already listed on `PATH` → created after
        the yes, outcome `INSTALLED`, `gh auth login` offered.
      - install-directory choice: the coga-shim directory wins, a venv
        `bin` inside `sys.prefix` is skipped, then `~/.local/bin`; a
        writable coga-shim directory outside the home (for example
        `/usr/local/bin`) is skipped.
      - download raising (`URLError`/`OSError`) → one-line reason, "needed"
        message, no traceback.
      - archive with the binary missing, or duplicated → `FAILED`, nothing
        written.
      - Linux manager needing root with no `sudo` → download is the first
        prompt; `sudo` refused (non-zero exit) → second offer.
      - package-manager offer declined → download never offered.
      - asset selection for each supported `(platform, machine)` pair, plus
        an unsupported one.
      - the pin table has a 64-hex digest for every supported pair.

      Existing `test_dep_check_*` assertions on "Optional tools not on PATH"
      / "gh: install from" move to the new message. Preflight tests that
      patch `_offer_install` (notably
      `test_init_offers_optional_tools_once_preflight_passes`) are updated
      to the new `_offer_gh` seam and stay green, as does
      `test_init_offers_nothing_when_preflight_fails`.
- [ ] The `coga/init` topic (package copy only; it has no live twin)
      describes the new chain, the download route, the pinned version and
      how to update `gh`. `tests/test_packaging.py` passes.
- [ ] `docs/contexts/coga-dev/codebase/SKILL.md` lists the new module next
      to `dependencies.py`.
- [ ] `python -m pytest` passes.
- [ ] **Owner VM walk (hand test, before merge).** Zach runs the branch in
      VMware VMs, installing coga from the branch commit (never PyPI) and
      recording the SHA. Native Windows (`coga-win11-walk`, from the
      `bare + tools` snapshot, no `gh`, winget removed or `gh` not
      installable through it) is the minimum. Add macOS or a Linux guest
      when one is available. Check: the prompt renders as specified (URL,
      digest, destination), a yes yields a working `gh --version` in the
      same process and a new shell, `gh auth login` is offered, and a
      decline prints the "needed" line. The `implement` agent writes the
      exact walk script on the blackboard. The result is recorded there
      too. Mocked-platform unit tests do not count as native verification.

### Proposed shape

1. **New module `src/coga/gh_release.py`.** It is the co-versioned part of
   `init`'s contract (see *Placement* above), imported only by
   `commands/init.py`. It is not shared infra and is not a new command.
   Contents:
   - `GH_VERSION = "2.103.3"` and
     `GH_ASSET_SHA256: dict[tuple[str, str], str]`, keyed by
     `(os, arch)` with os ∈ {`macOS`, `windows`, `linux`} and
     arch ∈ {`amd64`, `arm64`}.
   - `release_asset(platform: str, machine: str) -> ReleaseAsset | None`, a
     frozen dataclass with `name`, `url`, `sha256` and `binary` (`gh` or
     `gh.exe`). Pure function, so tests call it directly.
   - `download(url: str) -> bytes`, the injectable network seam: urllib with
     a timeout and a size cap. Tests monkeypatch
     `coga.gh_release.download`.
   - `extract_binary(archive: bytes, asset: ReleaseAsset) -> bytes`. It
     reads the single member whose last two path parts are
     `("bin", asset.binary)`, using `zipfile` for `.zip` and `tarfile` for
     `.tar.gz` (a regular-file member only). It never extracts the whole
     archive, and raises if the match count is not exactly one.
   - `plan_install_dir() -> InstallPlan | None`, with `directory` and
     `expected_on_path`. Pure apart from reading the filesystem and
     environment, and never creating anything. It follows the rule above.
     Import `_on_path` from init, or move it here and re-export it. Prefer
     moving it, since this module would be its second user.
   - `publish_binary(directory: Path, name: str, data: bytes) -> Path`. It
     creates the directory, writes the temp file and publishes exclusively
     (`os.link` / `os.rename`). It raises `FileExistsError` for an existing
     destination and always removes the temp file on failure.
2. **`src/coga/commands/init.py`.**
   - Add a small `InstallOutcome` enum: `INSTALLED`, `OFF_PATH`, `DECLINED`,
     `FAILED`, `UNAVAILABLE`.
   - Split `_offer_install` into `_install_with_manager(dep, manager) ->
     InstallOutcome` and the existing `_offer_install(dep, manager) -> bool`
     wrapper, which `_require_init_tools` keeps using unchanged for `git`.
     A not-on-`PATH` result after a successful package-manager run stays
     `FAILED` for this purpose and still prints today's note.
   - `_offer_gh_release(dep) -> InstallOutcome` runs the download route:
     resolve the asset and plan the directory (`UNAVAILABLE` without a
     prompt), print the URL, digest and destination, confirm, then
     download, verify, extract, and publish with `publish_binary`. Classify
     the result with `shutil.which("gh")`. Catch `OSError`/`URLError`/archive errors
     into `FAILED` with a one-line reason.
   - `_offer_gh(dep) -> InstallOutcome` chains the two routes as the ticket
     orders them. A `DECLINED` from either ends the chain.
   - `_offer_optional_tools` calls `_offer_gh` for `gh`, since `gh` is the
     only dependency with `offer_install` set. When the outcome is not
     `INSTALLED`/`OFF_PATH`, or when non-interactive, it prints the "needed"
     line instead of the "Optional tools" block. Keep the call to
     `_offer_gh_login` and `_note_missing_op`. Update the docstrings.
3. **`src/coga/dependencies.py`.** Reword `gh`'s `purpose`: needed for PR
   workflows, offered at init, enforced at the point of use, init still
   proceeds without it. Leave `packages` unchanged.
4. **Tests.** Extend the `_interactive` helper in `tests/test_init.py`:
   - a `fail_install` option (non-zero exit for package-manager argv);
   - a `which` that also reports `coga`;
   - a `tmp_path` home via `monkeypatch.setenv("HOME"/"USERPROFILE")`, so
     `Path.home()` lands in the test dir.

   Add the cases listed in the acceptance criteria.
5. **Docs.** Update the `coga/init` topic's external-CLI paragraph
   (package copy at
   `src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md`):
   - `gh` is needed for PR workflows, init offers it, init never fails
     without it;
   - the install order: the package-manager route, then the release
     download (pinned version, verified digest, destination rule, no sudo),
     then the link;
   - one sentence on updating a downloaded `gh`.

   Add the module line in `coga-dev/codebase`.

### Out of scope

- Bootstrapping Homebrew or any package manager. That needs its own ticket
  if wanted.
- Editing shell profiles or the Windows user `PATH` to add the fallback
  directory. Init only tells the user.
- Upgrading an existing `gh`, or any `coga` command to manage `gh`
  versions.
- Making a missing `gh` fail init. That needs the owner, per *Owner
  direction*.
- Detecting the macOS `/usr/bin/git` stub.
- Downloading `git`, `op` or agent CLIs. `agent_cli_setup` is untouched.
- 32-bit and armv6 assets.
- The README install section, which belongs to `v1/17`.
- Automating the bump of the pinned `gh` version.

## Context

### Current code

The functions below are in `src/coga/commands/init.py` unless named
otherwise. Cite them by symbol; line numbers drift.

- `_offer_optional_tools`:
  - offers every missing non-`required_at_init` dependency whose
    `offer_install` is not None. Today that is only `gh`.
  - then calls `_offer_gh_login`.
  - prints any tool still missing under "Optional tools not on PATH (init
    continues without them):". That heading is the message to replace for
    `gh`.
- `_package_manager` returns the first available entry from a per-platform
  candidate list. On darwin the list is `["brew"]`.
- `_offer_install(dep, manager)`:
  - returns False when `manager` is None or not in `dep.packages`;
  - otherwise prints "Will run: <argv>" and confirms with
    `default=dep.offer_install`;
  - runs the command and re-checks `PATH`, printing a "not on PATH yet — open
    a new shell" note.
  - A new install route should reuse this confirm/verify shape rather than
    fork it.
- `dependencies.DEPENDENCIES` holds the `gh` entry:
  - `offer_install=True`, `install="https://cli.github.com"`;
  - `packages` for brew, apt-get, dnf, pacman and winget;
  - a `purpose` string saying it is "Not required at init". Update that
    wording if the positioning changes.
- `PACKAGE_MANAGERS` and `NEEDS_ROOT` hold the per-manager argv prefixes and
  the managers that need sudo.
- The `gh` tests in `tests/test_init.py` are the `test_dep_check_*` family.
  They monkeypatch `shutil.which`, `sys.platform` and the confirm. Extend
  them.

### `op` half already landed

`v1/25-position-op-as-optional` is done. `op` now has `offer_install=None`,
is never offered, and is kept out of the `_offer_optional_tools` list.
`_note_missing_op` prints its own note. Leave that wording and behaviour
intact.

### Docs to update in the same PR

- The `coga/install` topic was retired on 2026-11-04 (`8a88b5ada`,
  v1/26) after this design was written; its init-offer facts moved to
  `coga/init`. The owner is now
  `src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md`
  (package only; `docs/contexts/coga/` no longer exists). Its external-CLI
  paragraph ("Offers default to yes, use the machine's package manager …
  missing `gh` warns") describes today's behaviour and must be updated.
- The README install section is out of scope.
  `v1/17-separate-installing-coga-from-installing-its-depen` owns the README's
  required/optional dependency split and will cite this ticket's outcome.

### `gh` release facts (checked 2026-11-04 against v2.103.3)

- Asset URL: `https://github.com/cli/cli/releases/download/v2.103.3/<asset>`.
  The checksums file is `gh_2.103.3_checksums.txt` in the same release.
  `https://github.com/cli/cli/releases/latest` redirects to the newest tag.
  Use it only when bumping the pin by hand.
- Archive layouts:
  - macOS zip: `gh_<v>_macOS_<arch>/bin/gh`, plus `LICENSE` and
    `share/man/...`.
  - Linux tar.gz: `gh_<v>_linux_<arch>/bin/gh`, same layout.
  - Windows zip: `bin/gh.exe` and `LICENSE` at the archive root, with no
    top directory.

  Match the member by its trailing `bin/<binary>`, not by the full path.
  `zipfile` does not restore exec bits, so chmod the file explicitly.
- SHA-256 for the initial pin, from `gh_2.103.3_checksums.txt`:
  - `gh_2.103.3_macOS_amd64.zip` —
    `a2f86418f4350ae6e9ec60d5000bdf7665728436946a97fc27fe50e6ae752682`
  - `gh_2.103.3_macOS_arm64.zip` —
    `d700207eae9ae98fe2b89535c2c087c07823d4628c56364695a5a07ef311c062`
  - `gh_2.103.3_linux_amd64.tar.gz` —
    `4c806978ffce1cec70853302a56d70ac6da4f19bae7adca4e1a8ab00633dd91d`
  - `gh_2.103.3_linux_arm64.tar.gz` —
    `ee32df2323c8847f5fac6cb6b4b69ca75828e9329a8f22f677021f7b3306ce63`
  - `gh_2.103.3_windows_amd64.zip` —
    `98d0cfa794721665d7973dd728c78aff7bd836d58f10f6d7a03568eccb0a22e0`
  - `gh_2.103.3_windows_arm64.zip` —
    `197211c98687d7770ac331fe8a3b6c198c389108c1536cdbedf659fe4703e484`

  The macOS arm64, Linux amd64 and Windows amd64 digests were re-verified
  by downloading those archives. Re-check all six against the checksums file
  when implementing.
- Existing helpers to reuse rather than fork:
  - `coga.commands.init._on_path(directory)`, the PATH-membership test.
  - `coga.commands.update.running_cli_location()`, which shows uv tool and
    pipx detection from the unresolved `sys.executable`. It is reference
    only, because the install directory keys on `shutil.which("coga")`.
  - `coga.skill_manager.download_url()`, the plain urllib fetch pattern
    (30s timeout, no size cap). `gh_release.download` should add a cap.
- `_do_init` order: `_require_init_tools`, `_require_git_work_tree`,
  `_host_ignores_coga`, `_check_git_identity`, then later
  `_offer_optional_tools`, then `_offer_agent_cli`. The `gh` chain runs where
  `_offer_optional_tools` does today, after every precondition and before
  the first write. `test_init_offers_nothing_when_preflight_fails` pins that
  ordering. Keep it green.

### Why

This is finding 8 of the macOS/Windows install test. Owner reversal on
2026-09-30: users read a missing `gh` as a broken, unprofessional install and
churn.

<!-- Ticket guide — keep this comment when filling in or updating the ticket.
It documents field shapes; these are examples, not values to copy into every
ticket. Omit optional fields and sections until needed. Editing rules come
from the base prompt; body regions from coga/tickets; blackboard conventions
(superseded designs, draft cleanup, oversized notes) from coga/blackboard.
Write requirements under ### subheadings of Description or Context; any other
level-two heading above the fence does not reach the launch prompt.

FRONTMATTER
The real values are in this ticket's YAML header. Required ordinary-ticket
keys are title, status, owner, and workflow. A minimal draft has workflow: null.

    title: Fix retry diagnostics           # What the work is called; identity comes from the file path.
    status: draft                          # CLI state: draft, active, in_progress, paused, blocked, done, canceled.
    owner: human-name                      # Accountable human; receives notifications and owner gates.
    agent: codex                           # Optional configured main agent; activation supplies the default if absent.
    contexts:                              # Optional facts to include in every launch; attach only what is needed.
      - service/retries
    skills:                                # Optional ticket-wide procedures, in addition to workflow step skills.
      - infra/testing-conventions
    workflow: code/with-review             # Draft reference or null; live tickets have the frozen mapping below.
    secrets:                               # Optional environment names mapped to references, never credentials.
      - API_TOKEN: env:LOCAL_API_TOKEN
      - SERVICE_KEY: op://automation-vault/service/api-key

The agent choice is not the current operator or the ticket interviewer.
Omit empty contexts, skills, and secrets lists. Each secrets entry has exactly
one unique name (no COGA_ prefix); env: reads the operator's environment and
op:// reads a 1Password item at launch, exposing the value under the left-hand
name. An unavailable reference prevents launch. Never put a literal secret here.

A workflow must be selected before activation. Creation with --workflow, or
activation of a draft reference, freezes its steps. CLI transitions manage step;
do not rewrite a live snapshot or advance it by editing YAML. Frozen example:

    workflow:
      name: code/with-review                # Selected workflow name.
      steps:
        - name: implement                  # Ordered step name.
          skills:                          # Optional procedures for this step; plural, never skill.
            - code/implement
          assignee: agent                  # Role: owner, agent, or other-agent (the configured peer).
          requires: branch                 # Optional completion gate: branch or pr.
    step: 1 (implement)                    # One-based position plus name; CLI removes this on completion.

An omitted step assignee inherits the previous role; the first defaults to
owner. The current step determines who holds the ticket. There is no top-level
assignment field. Removed keys slug, human, assignee, and watchers are invalid.
There is no execution-mode field: a sibling ticket.py supplies a script phase.

Repo extensions are string fields declared under [ticket.fields.<name>] in
coga.toml: description explains the field, values restricts its choices,
default seeds it, and required prevents activation while it is empty. Actual
values live below the extensions marker comment in the YAML header. Preserve
them; do not invent extension fields or change their definitions in config.

Machine-owned fields: delegate freezes a recurring parent's bootstrap/<name>
target; period_generation identifies its materialized run. Both belong only on
period tasks directly under tasks/recurring/. launch_generation is megalaunch's
session claim. Preserve these fields; do not add or clear them yourself.

BLACKBOARD (BELOW THE FENCE)
Keep current decisions and their reasons, verification, next actions, and
blockers here. Update current values in place instead of appending stale copies.

Optional ## Dev: branch: <name> when created; pr: <full /pull/ URL> when opened;
worktree: <path> only for a sandbox clone. One field per line, notes on separate
lines, omit unknown values. For multiple owned branches, the first branch is
the workflow branch.

Optional ## PR: one fenced YAML mapping of PR-preparation receipts (title,
author, head/base OIDs, review depth, files, review, checks). Record only actual
implementation and evidence, never placeholders; coga/pr-publication/
preparation owns the fields and the publishing workflow the review rules.

Optional ## Blockers and ## Blocker reminders are CLI-maintained. Preserve
blocker IDs, timestamps, actor names, resolved answers, and reminder fingerprints
with last_reminded timestamps; use lifecycle commands to block or resolve them.

Recurring parents (coga/recurring/<name>/ticket.md) take schedule and related
template settings owned by coga/recurring/templates; do not add them to an
ordinary ticket.
-->

Previous ref: `marketing/fix-installer/handle-gh-not-being-installed-by-default` (renamed 2026-10-27); earlier audit lines retain that ref.

<!-- coga:blackboard -->
## Dev

pr: https://github.com/FastJVM/coga/pull/1228
branch: coga/v1-18-handle-gh-not-being-installed-by-default-815280
remote: origin
base: main


The blackboard is a notepad to be written to often as the human and agent works through a task.

## Implement handoff (2026-11-12)

Implemented on the branch as one commit, `ce778b95e` (rebased onto
`origin/main` `5e9d1fb51`, which added only state commits), and pushed. No PR
yet. The owner VM walk was outstanding at this handoff and later passed as
recorded below.

What changed:

- **New `src/coga/gh_release.py`**, imported only by `commands/init.py`. It
  holds the `GH_VERSION` pin and the `GH_ASSET_SHA256` table, plus
  `release_asset` / `host_asset`, the `download` seam (60 s timeout, 64 MB
  cap, `User-Agent: coga-init`), `verify`, `extract_binary`,
  `plan_install_dir`, `publish_binary` and `on_path`. `on_path` moved here
  from `init._on_path`, which had no remaining caller in init.
- **`init.py`.** Adds `InstallOutcome`. `_install_with_manager` is the old
  `_offer_install` body returning an outcome, and `_offer_install` is now a
  bool wrapper (`git` path unchanged). Also adds `_offer_gh` (the chain),
  `_offer_gh_release`, `_note_not_on_path` (factored-out note, with a variant
  that names the path) and `GH_NEEDED_MESSAGE`. `_offer_optional_tools` now
  handles `gh` explicitly.
- **`dependencies.py`.** The `gh` purpose now starts "needed for PR
  workflows", so the prompt reads "`gh` is not installed (needed for PR
  workflows)."
- **Docs.** `coga/init` (package copy) has a new **`gh`** paragraph covering
  the chain, the download route, the pin and how to update `gh`.
  `coga-dev/codebase` lists the module.

Decisions within the spec:

- **Existing file at the destination.** If one is already at the planned
  destination (for example a `gh` in an off-PATH `~/.local/bin`), init
  reports "`<dest>` already exists, not overwritten." *before* prompting or
  downloading. The outcome is `FAILED` and the "needed" line follows.
  `publish_binary` re-checks and publishes exclusively, so the race is still
  covered.
- **Home directory itself is excluded.** It is never eligible, only strict
  descendants of it.
- **Exclusive publish keys on the real OS.** `os.link` vs `os.rename`, and
  the chmod, are chosen by `os.name`, not by `sys.platform`, so tests that
  mock `sys.platform="win32"` on Linux still get an exclusive publish.
- **After a package-manager install that leaves `gh` off PATH**, today's
  "open a new shell" note prints and then the download is offered, as
  specified.

Verification (exact receipts in `## PR`):

- Full suite on `b3ecc0cc1`, the pre-rebase commit of the same change:
  **4880 passed, 33 skipped, 2 failed**.
  - The 2 failures also fail on an untouched export of `origin/main`, so this
    change did not cause them:
    - `test_config.py::test_layout_contexts_cyclic_root_rejected`
    - `test_edge_distribution.py::test_documented_legacy_adoption_preserves_state_and_reconciles_callers`
  - They are probably caused by the sandbox. They are not investigated or
    fixed here.
- After the rebase, `tests/test_init.py tests/test_packaging.py` on
  `ce778b95e`: 246 passed.
- **Native Linux (WSL2) real-network smoke** on the uncommitted tree that
  became `b3ecc0cc1`:
  - `host_asset()`, then `download`, `verify` and `extract_binary`, then
    `publish_binary` into a scratch directory.
  - Result: mode 0755, and `gh version 2.103.3 (2026-10-26)` ran.
  - A second publish raised `FileExistsError`.
- **Real Windows amd64 and macOS arm64 archives** downloaded, verified and
  extracted. The binaries carry PE (`MZ`) and Mach-O magic. They were not
  executed (no native host).
- All six pinned digests re-checked against `gh_2.103.3_checksums.txt` on
  2026-11-12: all match.

Known sandbox note: `git push -u` pushed, but could not write upstream
tracking (`.git/config.lock` is the sandbox's `/dev/null` mount). This does
no harm.

## Owner VM walk script (Windows, `coga-win11-walk`)

Restore `bare + tools`. PowerShell as `walker`. Record each output on this
blackboard under *Walk result*.

1. Install prerequisites as in the v1/20 walk:
   - `winget install --id Git.Git -e`, then reopen PowerShell;
   - uv via the ByPass form.
   - Set a Git identity. Init's identity precondition runs before the `gh`
     offer, and the 2026-11-12 walk stopped there first:
     `git config --global user.name "walker"` and
     `git config --global user.email "walker@example.com"`.
   - Confirm `gh` is absent: `Get-Command gh` must fail.
2. Install coga from the branch commit (record the SHA; never PyPI):
   `uv tool install --python 3.13 "git+https://github.com/FastJVM/coga@ce778b95e842b4722d20ef81c330cb9f2963b4b7"`.
   Then `coga --help`, and `(Get-Command coga).Source`, which is expected to
   be `$HOME\.local\bin\coga.exe`.
3. Hide winget from init *in this shell only*. Declining the winget offer
   would end the chain, so winget must be off `PATH` to reach the download.
   `$env:PATH = ($env:PATH -split ';' | Where-Object { $_ -notlike '*WindowsApps*' }) -join ';'`
   Check: `Get-Command winget` fails and `Get-Command coga` still resolves.
4. **Decline case.**
   - Run `mkdir $HOME\walk-a; cd $HOME\walk-a; git init`, then
     `coga init --user walker`.
   - Expect the first prompt to be the download, with no "Will run: winget".
     It should show:
     - "`gh` is not installed (needed for PR workflows).";
     - URL `…/v2.103.3/gh_2.103.3_windows_amd64.zip`;
     - SHA-256 `98d0cfa7…a22e0`;
     - Install `C:\Users\walker\.local\bin\gh.exe`.
   - Answer `n`. Expect the yellow line "`gh` is needed for PR workflows,
     install it from https://cli.github.com", no "Optional tools" heading,
     and init completing (exit 0).
   - `Test-Path $HOME\.local\bin\gh.exe` must be False.
5. **Install case.**
   - Run `mkdir $HOME\walk-b; cd $HOME\walk-b; git init`, then
     `coga init --user walker`.
   - Same prompt. Answer `y`. Expect "Installed `gh` 2.103.3 to
     C:\Users\walker\.local\bin\gh.exe."
   - Then expect "`gh` is installed but not logged in…" with the
     `gh auth login` offer. Answer `n` (or `y` to try it).
   - Init completes.
6. In the same shell, `gh --version` should print 2.103.3. Open a **new**
   PowerShell and run `gh --version` again. Check that no SmartScreen or
   "unknown publisher" dialog appeared.
7. Optional: in a fresh shell with winget visible, on a `bare + tools`
   restore, check that the winget offer ("Will run: winget install --id
   GitHub.cli -e") is unchanged. Decline it to keep the VM clean, and expect
   no download offer to follow.

### Walk result (2026-11-12, Zach, Windows `coga-win11-walk`)

Walked from `bare + tools`. coga was installed with `uv tool install
--python 3.13 git+…@ce778b95e842b4722d20ef81c330cb9f2963b4b7`, and the shim
is at `C:\Users\walker\.local\bin\coga.exe`. Winget was hidden from
`PATH` in the walk shell.

- **Script gap.** The first `coga init` stopped at the Git identity
  precondition before any `gh` offer, and nothing was written. After
  `git config --global user.name/email`, the walk continued in the same
  repo. Step 1 now includes those lines.
- **Decline (`walk-a`): passed.**
  - The yellow "`gh` is needed for PR workflows, install it from
    https://cli.github.com" line appeared, with no "Optional tools" heading
    (confirmed by Zach).
  - Init completed and `Test-Path $HOME\.local\bin\gh.exe` was False.
- **Install (`walk-b`): passed.** The first prompt was the download, with no
  winget line. It showed:
  - "`gh` is not installed (needed for PR workflows).";
  - the `gh_2.103.3_windows_amd64.zip` URL;
  - SHA-256 `98d0cfa7…a22e0`;
  - Install `C:\Users\walker\.local\bin\gh.exe`.

  After `y`, init printed "Installed `gh` 2.103.3 to
  C:\Users\walker\.local\bin\gh.exe.", then "`gh` is installed but not
  logged in to GitHub." with the `gh auth login` offer. Init committed
  `coga/` (`e8c1fc16ee0f`).
- **`gh --version`: passed.** It printed `gh version 2.103.3 (2026-10-26)`
  both in the same shell and in a new PowerShell window. No SmartScreen
  dialog was reported.
- **Unrelated output, not this ticket:**
  - "Skipped Claude Code / Codex skill wiring … exists but isn't a
    directory" is the known Windows symlink finding (v1/31 finding 8,
    v1/46).
  - `control_branch = "master"` was pinned because Git on Windows defaults
    to `master`; that is correct behaviour.
- **Not walked:** the optional step 7 (winget path unchanged) and a macOS or
  Linux guest.

macOS or Linux guest, if available: same flow. On macOS without Homebrew the
download is the first prompt, and the destination should be
`~/.local/bin/gh` (off PATH unless `~/.local/bin` is listed: expect the "add
… to PATH" note instead of the login offer).

## Peer review (2026-11-12)

Direct Codex review **completed** on final head
`b09530a49b0e6a1c6e7f2834f98a2456f191cedf` against merge base
`9ffc18b97621ff72990157cceaf2372b15658667` after rebasing onto current
`origin/main`.

- Reviewed the complete diff, focusing on the pinned-download trust boundary,
  archive selection/extraction, install-directory eligibility, exclusive
  publication races, prompt routing, failure handling, tests and owning docs.
- Found one must-fix: an `OSError` starting a discovered package manager could
  escape, making init fail instead of trying the release route. Zach approved
  the focused fix. Commit `b09530a49` catches that error only in `_offer_gh`,
  reports it, falls back, and adds a `PermissionError` regression test plus
  the corresponding `coga/init` contract update. The existing `git` path is
  unchanged.
- Re-reviewed the final combined diff after the fix. No unresolved findings.
- The human-facing terminal path is covered by Zach's recorded native Windows
  VM walk above: the URL, digest, destination, decline message, successful
  install, login offer, same-shell/new-shell execution and absence of a
  SmartScreen dialog were observed. This review did not repeat the optional
  winget-present walk or add a native macOS run.
- Final full suite: `4890 passed, 33 skipped` in 444.44 seconds.

## PR

```yaml
title: Install gh from a pinned release when package managers fail
author: claude
author_evidence: >-
  Implement session ran as Claude Code on claude-opus-5-5 (coga launch
  14b03df6-19e7-48fc-a33f-71610f4e2554). Codex authored the focused
  peer-review fix in b09530a49 after Zach approved it.
head: b09530a49b0e6a1c6e7f2834f98a2456f191cedf
base: 9ffc18b97621ff72990157cceaf2372b15658667
depth: deep
rationale: >-
  This adds a network download and binary installation into the user's home,
  protected by a release pin and exclusive publication. The final suite and
  native Windows walk passed, but the security-sensitive download and
  filesystem boundary still merits close inspection; native macOS was not
  walked.
implementation: >-
  Adds src/coga/gh_release.py (pinned gh 2.103.3 version and SHA-256 table,
  asset selection, capped download seam, digest verification, single-member
  extraction, a non-creating install-directory plan, and exclusive
  publication via os.link or os.rename). init's _offer_optional_tools now
  runs _offer_gh, which tries the unchanged package-manager offer first and
  then the release download (first prompt when no manager is usable, second
  after a manager failure). A gh still missing prints the plain "needed"
  line instead of the "Optional tools" heading. Init still never fails
  without gh. Peer review also made package-manager execution errors fall
  back to the release route while leaving the git installer unchanged.
deviations: >-
  An existing file at the planned destination is reported before prompting
  or downloading, rather than only at publication; publication still
  re-checks exclusively. The home directory itself is not an eligible
  install directory. init._on_path moved to gh_release.on_path because init
  no longer used it.
limitations: >-
  The owner walked native Windows only; native macOS, a Linux guest and the
  optional winget-present path were not walked. Native Linux was exercised
  against the real release; Windows and macOS archives were verified and
  extracted, but only the Windows binary was executed natively.
files:
  src/coga/gh_release.py: >-
    New co-versioned module holding the pin table and the release-download
    route.
  src/coga/commands/init.py: >-
    The InstallOutcome enum, the manager/release chain, the "needed" message,
    the factored not-on-PATH note, the manager-execution fallback, and
    _on_path removed.
  src/coga/dependencies.py: >-
    The gh purpose is presented as needed for PR workflows; the module
    docstring names the release route.
  tests/test_init.py: >-
    Release-route, plan, asset and pin tests, the _interactive helper
    extended, the manager-execution regression, and the old assertions and
    preflight seams moved to the new message and _offer_gh.
  src/coga/resources/templates/coga/bootstrap/contexts/coga/init/SKILL.md: >-
    The coga/init topic describes the gh chain, execution-failure fallback,
    release download, pin and updating gh.
  docs/contexts/coga-dev/codebase/SKILL.md: >-
    Lists gh_release.py next to dependencies.py.
review:
  reviewer: codex
  kind: self
  status: passed
  head: b09530a49b0e6a1c6e7f2834f98a2456f191cedf
  base: 9ffc18b97621ff72990157cceaf2372b15658667
  detail: >-
    Codex completed an independent direct review of Claude's implementation,
    found the package-manager execution-error gap, and applied the approved
    focused fix. Codex then self-reviewed that fix and the final combined
    diff; no unresolved findings remain. Recorded as self because the final
    head contains reviewer-authored code.
checks:
  - command: python -m pytest -q -p no:cacheprovider
    status: passed
    head: b09530a49b0e6a1c6e7f2834f98a2456f191cedf
    base: 9ffc18b97621ff72990157cceaf2372b15658667
    detail: >-
      4890 passed and 33 skipped in 444.44 seconds after the peer-review fix.
  - command: Owner VMware walk (Windows coga-win11-walk, from bare + tools)
    status: passed
    head: ce778b95e842b4722d20ef81c330cb9f2963b4b7
    base: 5e9d1fb5172a606942aad27105ccff14e1e5b973
    detail: >-
      2026-11-12, Zach. With winget hidden, the download was the first
      prompt and showed the URL, digest and destination. Declining printed
      the needed line with no Optional tools heading, wrote no gh.exe, and
      init completed. Accepting installed gh 2.103.3 into
      ~\.local\bin, offered gh auth login, and gh --version worked in the
      same shell and in a new one. Not walked yet: macOS, Linux, and the
      winget-unchanged check.
```

## Design status

Design written 2026-11-04 (design step), evaluated the same day (four
must-fix findings), and **approved by Zach at `review-design` on
2026-11-12** with the resolutions below folded into the spec. Implemented
2026-11-12 (see *Implement handoff*).

## Owner decisions (2026-11-12, review-design)

Open questions, answered:

1. **Pin versus latest:** pin. Bumped by hand at each coga release, sooner
   for a `gh` security release; re-verify all six digests then.
2. **Off-`PATH` fallback:** install anyway and tell the user to add the
   directory to `PATH`.
3. **Placement:** `src/coga/gh_release.py`, justified under microkernel
   rule 2 (the pin table is the integrity anchor only because it is
   co-versioned with the wheel), not by the `agent_cli_setup` precedent.
4. **macOS `git` stub detection:** separate follow-up ticket, not this one.
   Filed 2026-11-12 at open-pr as draft
   `detect-the-macos-git-stub-before-init-s-git-precon`.

Evaluator must-fix dispositions (all accepted; see *Design decisions*):

1. Exclusive publication: temp file, then `os.link` (POSIX) /
   `os.rename` (Windows); never `os.replace`; symlinks count as existing;
   race test added.
2. `plan_install_dir()` never creates; creation after yes + digest;
   `INSTALLED`/`OFF_PATH` from `shutil.which("gh")`; the two requested tests
   added.
3. "No `gh` package" means no manifest recipe (download first); distro
   repositories lacking `gh` is a manager failure (second offer); no
   preflight.
4. Placement rationale rewritten as above.

Optional recommendations: system directories excluded (outside
`Path.home()`) with a test; extra failure tests and the preflight-test
update added to the criteria; `coga/init` (the retired `coga/install`'s
successor, see below) and `coga-dev/microkernel` attached as contexts. The `op` drift in `coga/init` /
`coga-dev/current-direction` stays out of scope.

**Docs target moved:** `coga/install` was retired on 2026-11-04 by v1/26
(`8a88b5ada`); the spec now targets `coga/init` (package copy only). The
`op` drift the evaluator flagged was already fixed by that commit.

**Owner hand test:** Zach wants to walk the branch in VMware (Windows
`coga-win11-walk` at minimum) to see how the prompts render and whether
the install works. That is an acceptance criterion; `implement` leaves a
walk script here.

## Evaluator review

Reviewed 2026-11-04 against `main` / `origin/main` at
`33ca7d6dfe08e18eb22cab3f560a901e15dc3fc4`.
**Verdict: not ready for implementation until the four findings below are
resolved by the owner.** The archive approach is feasible; this is design
feedback, not approval or an implementation review.

### Must fix before implementation

1. **Specify an atomic write that cannot overwrite another install.**
   Acceptance criteria require both `os.replace` and never overwriting an
   existing destination. `os.replace` deliberately replaces existing files;
   an absence check before it cannot protect a file created between that
   check and publication. A temporary-directory probe reproduced that loss.
   Specify exclusive final publication, including the treatment of symlinks,
   and test a destination created after the initial check. Otherwise a
   second init or another installer can lose its binary despite satisfying
   the proposed existing-file test. Evidence: ticket Acceptance criteria
   (atomic write / existing destination) and
   [Python's `os.replace` contract](https://docs.python.org/3.11/library/os.html#os.replace).

2. **Separate directory planning from creation and determine actual PATH
   membership.** Design decisions / Install directory says to create the
   fallback, while Proposed shape calls `install_dir()` before confirming.
   That conflicts with the declined-download criterion's "nothing written"
   and the requirement to verify the digest before writing. Also, a missing
   `~/.local/bin` can already be listed on `PATH`: rejecting it for not
   existing, then creating it and unconditionally reporting `OFF_PATH`, is
   incorrect. The current `src/coga/commands/init.py::_on_path` returns true
   for this case both before and after creation (verified in a scratch
   directory). Plan the destination without mutation, create it after
   consent and verification, and classify the completed install from actual
   PATH visibility so the authentication offer follows when usable. Add
   cases for declining with a nonexistent fallback and for creating a
   previously nonexistent directory already on `PATH`.

3. **Resolve the conflicting first-prompt rule for a missing distro
   package.** Description / Order of routes puts an unavailable distro
   package among package-manager failures, followed by a second download
   offer. Acceptance criteria instead says a "manager without a `gh`
   package" makes the download the first prompt. Current
   `src/coga/commands/init.py::_package_manager` checks executable presence,
   and `_offer_install` checks only the static recipe in
   `src/coga/dependencies.py::DEPENDENCIES`; every listed manager has a `gh`
   recipe. Neither detects an absent package in the machine's configured
   repositories before attempting installation. Distinguish a missing
   manifest recipe from a package-manager install failure and align the
   criterion with the two-offer chain, or explicitly specify a package
   availability preflight. The implementer currently has to choose between
   incompatible prompt sequences.

4. **Resolve the core-placement rationale before prescribing the new
   module.** Proposed shape explicitly calls `gh_release.py` single-consumer
   implementation and cites `agent_cli_setup.py` as precedent. That precedent
   has two real consumers: `src/coga/commands/init.py::_offer_agent_cli` and
   `src/coga/launch.py`'s missing-agent offer. The rule in
   `docs/contexts/coga-dev/microkernel/SKILL.md` / The microkernel rule
   instead requires shared infrastructure or a reviewed command contract
   naming a package-private invariant or transaction. Merely serving init,
   moving a PATH helper, or keeping `init.py` short is not that rationale.
   Resolve Open Questions item 3 in the spec with the applicable contract
   justification or an explicitly reviewed placement decision; moving the
   same single-consumer logic inside `init.py` alone does not answer it.

### Optional recommendations and owner decisions

- Turn "system directories are never written" into explicit eligibility
  rules and tests. A writable coga-shim parent can be `/usr/local/bin`;
  writability and PATH membership alone do not enforce the stated exclusion.
- Strengthen failure tests around the new seam: download exceptions, missing
  or duplicate archive members, missing/refused sudo, and a manager decline
  that never reaches the downloader. Update both preflight tests that patch
  `_offer_install`, particularly
  `tests/test_init.py::test_init_offers_optional_tools_once_preflight_passes`,
  when gh stops using that wrapper. Mocked platform names verify routing and
  archive handling; record actual macOS/Windows execution evidence separately
  before claiming their native binary execution is verified.
- Resolve the existing pin/update-cadence and off-PATH policy questions at
  owner review, making any exception to the Description's PATH-based success
  definition explicit. The Git-stub follow-up can remain separate. The
  ticket currently attaches no contexts; `coga/install` and
  `coga-dev/microkernel` would help carry these contracts into implementation.
- Related summaries already drift: `coga/init` still says init offers `op`,
  and `coga-dev/current-direction` repeats that claim. When updating the
  install owner, consider correcting these summaries and linking its
  dependency policy, without duplicating the new installer specification.

### Verification and scope

- The live body uses the required `## Description` / `## Context` regions;
  its acceptance criteria, shape and exclusions are composed `###` sections.
  The frozen `code/design-then-implement` workflow correctly hands this
  evaluator step to the owner's `review-design` gate. No branch or PR is
  recorded for this ticket; the checkout is clean control before this review.
- All six ticket digests match the official
  [v2.103.3 checksum file](https://github.com/cli/cli/releases/download/v2.103.3/gh_2.103.3_checksums.txt).
  The pinned release's
  [build definition](https://github.com/cli/cli/blob/v2.103.3/.goreleaser.yml)
  confirms the selected architectures, archive formats and wrapped versus
  unwrapped layouts. This was metadata verification, not six native runs.
- `PYTHONPATH=/home/n/Code/coga/src .venv/bin/python -m pytest tests/test_init.py -k 'dep_check or preflight' -q`
  passed: **24 passed, 126 deselected**. No new implementation exists to test;
  the full suite was not run for this blackboard-only review.
- The install topic, init topic and evaluator skill match their package
  owners byte-for-byte. Reviewed the manifest, install/auth functions,
  preflight order, test fakes, packaging rules and workflow definition.
  Scratch probes confirmed the two filesystem findings above.
- Fetched and reconciled with current `origin/main` before recording the
  review. Ticket body, lifecycle fields, source, docs and existing blackboard
  sections are unchanged by the review edit. Next action: one `coga bump`
  to owner review; no implementation, feature branch or PR was produced.
