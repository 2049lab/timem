# Python releases

Install the `timem-core` distribution in a fresh virtual environment. The import
is `timem`. The unrelated [profiler](https://pypi.org/project/timem/) shares that
import path, so installing both distributions together can overwrite files.

```sh
python -m pip install timem-core
python -c 'from timem import Memory; print(Memory.__name__)'
```

Find published packages on [PyPI](https://pypi.org/project/timem-core/). For
offline installs, download the wheel and `SHA256SUMS` from the matching
[GitHub release](https://github.com/2049lab/timem/releases). Check the wheel
digest against the manifest. Install the wheel by passing its path to
`python -m pip install --no-index`. The explainer video is a separate download.

## Replay an older journal

TiMem 0.9.0 reads and writes 0.8.0 journals directly. Back up your SQLite file before upgrading.

Only replay your data if TiMem rejects an older file format with `ValueError`. The SDK
provides no in-place conversion. `rebuild=True` reprocesses a user's saved
inputs within a compatible database. It cannot convert an older file.

1. Stop writers and take a consistent backup. Keep the original application
   environment available while verifying the new journal.
2. Use the upstream feed or the original reader to recover authorized sources.
   Preserve each user's stream, stable source key, revision order, event start
   and end, observation time, original payload, supplied annotations and
   deletion records. Retain authorized media bytes or durable references.
3. Open a **different file** with the intended streams and model policy.
   Replay full [change records](integrations.md) in observation
   order. Keep an increasing revision per source. Supplying only the latest
   state loses the evidence needed for older `as_of` queries.
4. Check current results and historical cutoffs around edits, late inputs and
   deletions. Compare exact originals and timestamps. Rebuild saved links and
   cached answers from the new journal because local references, segmentation
   and grouping can change. Switch readers and writers together.

Keep separate databases for independently revocable material. Logical deletion
preserves history. For an authorization change, block access to the old scope
before replaying only the remaining permitted material.

## Build from a checkout

Use a clean checkout and a dedicated environment. The default build produces
a source distribution and builds the wheel from that archive.

```sh
python -m pip install build pytest twine
python -m pytest -q
python -m build
python -m twine check --strict dist/*
```

## Test the installed wheel

After the build, use a fresh environment outside the checkout. Start with exactly one wheel in `dist/`. This mirrors the [CI example checks](https://github.com/2049lab/timem/blob/main/.github/workflows/ci.yml) and catches files missing from the distribution.

```sh
(
  set -eu
  checkout="$PWD"
  smoke="$(mktemp -d)"
  trap 'rm -rf "$smoke"' EXIT
  python -m venv "$smoke/venv"
  py="$smoke/venv/bin/python"
  "$py" -m pip install --no-index dist/*.whl
  cd "$smoke"
  for example in "$checkout"/examples/*.py; do
    "$py" -I "$example"
  done
)
```

Each example must exit successfully. `-I` ignores `PYTHONPATH` and the user site, so the import comes from the installed package.

## Publish to GitHub

Set the release identifier in `pyproject.toml`. After CI passes, push the
matching `v<version>` tag on the tested commit. The
[release workflow](https://github.com/2049lab/timem/actions/workflows/release.yml) checks the tag, tests the
package and runs the examples against an installed wheel outside the checkout.
A separate job verifies checksums and creates the release.

## Promote a verified release to PyPI

The [PyPI workflow](https://github.com/2049lab/timem/actions/workflows/pypi.yml) reuses the released wheel and
source archive. Review their hashes and commit them in `.github/pypi.sha256`.
A main-branch push touching the manifest or workflow verifies the download.
The ordinary release tag has no PyPI upload step.

Configure [Trusted Publishing](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
for `timem-core` with repository `2049lab/timem`, workflow `pypi.yml` and environment
`pypi`. To publish, manually run the workflow on main or push a dedicated
`pypi-v<version>` tag at the reviewed commit. Only the upload job receives an
identity token. A fresh environment then checks the installed package with
a memory round trip.
