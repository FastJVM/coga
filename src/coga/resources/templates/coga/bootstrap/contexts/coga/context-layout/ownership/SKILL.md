---
name: coga/context-layout/ownership
description: Which files a Coga checkout owns — the source-repo test, per-file exclusion of Coga-owned copies in a client repo, and routing of Coga-owned claims upstream.
---

## Repo identity

A repo-wide scan, such as Dream's, runs in two kinds of checkout, and what
the repo owns differs between them. A checkout is the **Coga source repo** when
`<checkout-root>/src/coga/resources/templates/coga/` is a directory, and a
**client repo** otherwise. That is the whole test: a filesystem fact, not a
config key, so it cannot drift from the tree it describes. A fork or vendored
copy of the Coga source genuinely owns those files, so classifying it as a
source repo is correct, not a false positive.

A scan evaluates the test once per run and records the verdict; Dream's
[scan protocol](https://github.com/FastJVM/coga/blob/main/src/coga/resources/templates/coga/recurring/dream/scan/scan-protocol.md)
writes it into each phase's index.

## Rule A — path ownership in a client repo

A client repo's `coga/` tree mixes the client's own knowledge with files the
installed Coga package placed there (`coga init` copies only scaffolds;
shipped definitions resolve from the package, and a
`coga/recurring/<name>/ticket.md` marked `<!-- coga:recurring-state -->` is
the repo's own state carrier, never Coga prose): copies of the shipped
`coga/recurring/*/ticket.md` templates, `coga/workflows/*` files and
`coga/contexts/coga/**` topics. Those files are
Coga's explanation of itself, not the client's; every claim they make about
`src/coga/*.py` is uncheckable in a checkout that has no `src/coga/`, and a
finding against one would route a proposal PR at a repo that does not own the
code. Excluding `coga/` wholesale is wrong too, because that is also where the
client's own contexts, workflows, and tasks live.

The rule is therefore **per file, not per directory**: the owned set is every
repo-relative path the *installed* package owns, derived from its
`templates/coga` tree with two counterpart mappings (the default-layout form
of the package/live counterpart mapping) —
`templates/coga/<rel>` → `coga/<rel>`, and
`templates/coga/bootstrap/<contexts|workflows>/<rel>` →
`coga/<contexts|workflows>/<rel>`. The installed package is the
manifest, so the exclusion updates itself whenever Coga ships a new template.
Excluding `coga/workflows/code/with-review.md` must not exclude a client's own
sibling under `coga/workflows/code/`.

The block below derives the set. It must run under the interpreter that backs
the active `coga` — the ambient `python3` usually cannot import `coga` — so
locate that interpreter first:

```sh
COGA_PY=$(python3 -c 'from pathlib import Path; from shutil import which; print(Path(which("coga")).resolve().parent / "python")')
"$COGA_PY" - <<'PY'
import sys
from importlib.resources import files
from pathlib import Path

root = Path(str(files("coga.resources").joinpath("templates", "coga")))
if not root.is_dir():
    sys.exit(f"no packaged template tree at {root}")
BUNDLED = {"contexts", "workflows"}
SKIP = {".coga", ".venv", ".claude", ".codex", "__pycache__"}
# Packaged seeds the client owns after install: hand-edited or runtime state.
CARVE_OUTS = {
    "coga/coga.toml", "coga/log.md", "coga/context.md", "coga/.gitignore",
    "coga/.gitattributes", "coga/contexts/.gitignore",
}
owned = set()
for path in sorted(root.rglob("*")):
    if not path.is_file():
        continue
    parts = path.relative_to(root).parts
    if set(parts) & SKIP or parts[0] == "tasks":
        continue
    owned.add(Path("coga").joinpath(*parts).as_posix())
    if len(parts) > 2 and parts[0] == "bootstrap" and parts[1] in BUNDLED:
        owned.add(Path("coga").joinpath(*parts[1:]).as_posix())
owned -= CARVE_OUTS
if not owned:
    sys.exit("derived an empty owned set; refusing to treat that as a result")
print("\n".join(sorted(owned)))
PY
```

Everything under `coga/tasks/` is carved out along with the listed seeds: a
period task copied from a shipped recurring template is the client's own run
record. The block prints one owned path per line and exits non-zero when the
package cannot be imported or the set comes out empty. **A non-zero exit is a
failed scan, never an empty owned set**: do not launch shards, record the
phase as `partial` with the block's stderr and a `human-needed` line in the run
summary, and stop the phase there.

In a client repo a scan subtracts the owned set from its corpus before
reading; most of the set will not exist in the client tree, and only the
paths that do are subtracted. Rule A produces no findings: it only removes
noise. In the Coga source repo Rule A is not applied.

## Rule B — source-of-truth ownership

Rule A cannot catch everything, because a client-owned file can still make a
claim that only Coga's implementation can settle: a `src/coga/` symbol, a CLI
flag or exit contract, a packaged template's wording. In a client repo that
claim is not checkable against the client's own code and is **not a local
finding**. A scan that reaches such a Coga-owned conclusion from an in-corpus
client file still records the finding, marked `owner: coga`; Dream routes it
to the client checkout's append-only `coga/upstream-coga.md`, which the Coga repo's `recurring/upstream-coga` job
sweeps and turns into real tickets there. An `owner: coga` finding never
proposes a local edit — no proposal PR, no ticket, no context change in
the client repo. In the Coga source repo every Coga-owned file is in the
corpus, so no `owner: coga` finding arises there.
