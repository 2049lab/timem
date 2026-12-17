# Python releases

The distribution is `timem-core`. The Python import stays `from timem import Memory`. The [PyPI project named timem](https://pypi.org/project/timem/) is an unrelated profiler that uses the same import. Use a fresh environment when migrating from the original 0.1.0 checkout or the profiler. Installing both distributions together can overwrite files.

## Install a release

Install the latest version from [PyPI](https://pypi.org/project/timem-core/) in a fresh virtual environment. To pin a specific version, use `python -m pip install timem-core==0.6.0`.

```sh
python -m pip install timem-core
python -c 'from importlib.metadata import version; from timem import Memory; print(version("timem-core"))'
```

For offline installation, download the wheel from [GitHub Releases](https://github.com/2049lab/timem/releases) in advance and run `python -m pip install --no-index ./timem_core-0.6.0-py3-none-any.whl`. Each release includes SHA-256 checksums for the wheel, source distribution and explainer video. The SDK does not bundle the video.

If you prefer to build directly from the release source, install the Git tag with `python -m pip install git+https://github.com/2049lab/timem.git@v0.6.0`.

## Upgrading from 0.5

Back up the database and stop older writers. A 0.5 journal gains a nullable decision column. With the same stream policy, existing data stays available without a model. To turn on model-based grouping for an existing database or change models, open the target user with the desired streams, `model=` and `rebuild=True` once. This reprocesses live sources and can be expensive. Run rebuilds only for users whose evidence the model may process. Previously captured media results are preserved. Explicitly update a source with `want=` to request new recognition. A plain handle can read a model-written journal but cannot append to it unless the policy matches.

## Upgrading from 0.4

Back up the SQLite file, stop older writers and use one SDK version per database. An ordinary journal gains a materialized memory index on each user's first open. Earlier snapshots may require an in-memory reconstruction. Give the first open space and time for indexing. Original revisions remain available.

Custom stream policies now include `want`. Reopen each affected user with the intended stream definitions and `rebuild=True` once. This runs the current stream processors over saved events and can change grouping and past interpretations. Rebuilding does not run recognizers against old attachments. Use a new revision with `want=` to explicitly request analysis of an original.

Use `m.memories()` for persistent histories and `m.recall(question)` for a question-specific selection. The new episode boundaries can differ from earlier releases. Keep source references and cutoffs for citations. The `image` extra is optional.

## Upgrading from 0.3

Version 0.4 removes the `effort` argument from `Memory.recall` and `Context.recall`. Delete the keyword from callers. Passing it raises `TypeError`. Keep using `limit` for the number of segments and `budget` for the length of the overview. Use `recall(topic="harbor")` to restrict a query to a topic. `recall("harbor")` searches across topics.

Back up a persistent journal before upgrading. The first open for each user rebuilds its cue index for both live and retired records. This takes time and disk space proportional to the stored text and leaves source revisions intact. Use one SDK version per database. The index update preserves stored processor output. If a custom processor depends on ranked reads and you want its previous decisions recalculated with the new ranking, reopen with its original streams and `rebuild=True`. This can rerun processors for historical reads too.

## Upgrading from 0.2 to 0.3

Back up the SQLite file before opening it with 0.3. Existing 0.2 sources and processor policies are retained. The first open for each user adds cue entries for existing projections. Access to older observation times can require replay. Use a single SDK version with a given database. To reinterpret all existing messages with the new turn boundaries, explicitly reopen the relevant user with `rebuild=True` and the desired streams. This can change past interpretations.

## Build from a checkout

Use a clean checkout and a dedicated environment. The default build creates a source distribution and builds the wheel from that archive.

```sh
python -m pip install build pytest twine
python -m pytest -q
python -m build
python -m twine check --strict dist/*
```

## Publish to GitHub

Update the version in `pyproject.toml` and the installation links together. After CI passes, push the matching tag on the tested commit, such as `v0.6.0`. The release workflow checks the version, runs the tests, builds both packages and runs every example against the installed wheel outside the checkout. A separate job verifies the checksums and creates the release. Only that job can write repository contents.

## Promote a verified release to PyPI

The [PyPI workflow](https://github.com/2049lab/timem/actions/workflows/pypi.yml) uses the two GitHub release files unchanged. Review the wheel and source hashes against the release and commit them in `.github/pypi.sha256`. Main branch pushes that change the manifest or workflow only verify the download. Normal version tags do not publish to PyPI.

Before the first upload, register a [pending Trusted Publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) for `timem-core` on the intended owner's PyPI account. Use the GitHub owner `2049lab`, repository `timem`, workflow filename `pypi.yml` and environment `pypi`. Existing projects use the corresponding publishing settings on their project page.

To publish, manually run the workflow on main or push a dedicated `pypi-v<version>` tag at the reviewed commit. Only the upload job receives an identity token. After upload a fresh virtual environment installs the exact version from the public PyPI index and checks a memory round trip.
