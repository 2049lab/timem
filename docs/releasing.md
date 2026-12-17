# Python releases

The distribution is `timem-core`. The Python import stays `from timem import Memory`. The [PyPI project named timem](https://pypi.org/project/timem/) is an unrelated profiler that uses the same import. Use a fresh environment when migrating from the original 0.1.0 checkout or the profiler. Installing both distributions together can overwrite files.

## Install a release

Copy the wheel URL from [GitHub Releases](https://github.com/2049lab/timem/releases). For version 0.2.0, run the following in a new virtual environment.

```sh
python -m pip install https://github.com/2049lab/timem/releases/download/v0.2.0/timem_core-0.2.0-py3-none-any.whl
python -c 'from importlib.metadata import version; from timem import Memory; print(version("timem-core"))'
```

For offline installation, download the wheel in advance and run `python -m pip install --no-index ./timem_core-0.2.0-py3-none-any.whl`. Each release includes SHA-256 checksums for the wheel, source distribution and explainer video. The SDK does not bundle the video.

If you prefer to build directly from the release source, install the Git tag with `python -m pip install git+https://github.com/2049lab/timem.git@v0.2.0`.

## Build from a checkout

Use a clean checkout and a dedicated environment. The default build creates a source distribution and builds the wheel from that archive.

```sh
python -m pip install build pytest twine
python -m pytest -q
python -m build
python -m twine check --strict dist/*
```

## Publish to GitHub

Update the version in `pyproject.toml` and the installation links together. After CI passes, push the matching tag on the tested commit, such as `v0.2.0`. The release workflow checks the version, runs the tests, builds both packages and runs every example against the installed wheel outside the checkout. A separate job verifies the checksums and creates the release. Only that job can write repository contents.

PyPI publishing is separate. The workflow never uploads packages to an index. Before offering an index install, [confirm ownership of the distribution name](https://docs.pypi.org/project-management/choosing-a-name/) and verify an actual release there.
