# Contributing

Pick the smallest check that exercises your change. The default SDK and the documentation examples work offline after installation. Use fictional records and temporary journals for tests and reports.

## Work on the library

From the repository root on macOS or Linux, create a virtual environment with Python 3.9 or later.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install pytest ruff 'Pillow>=10.4'
python -m pytest -q
ruff check src examples tests benchmarks tools/film
ruff format --check src examples tests benchmarks tools/film
PYTHONPATH=src python examples/evolution.py
```

Start a bug fix with a failing regression test. For changes to grouping or retrieval, report the [relevant benchmark](evaluation/index.md), the data revision, the command and the before-and-after results. A new algorithm can improve recall while introducing false links.

## Work on the docs

The site uses Astro Starlight + Starlight Black with Node.js 24. Run the following commands from the repository root.

```sh
npm ci --prefix docs
npm run dev --prefix docs
```

Open the printed URL under `/timem/`. Each page is Markdown. Keep links relative to the source file. For every new page, add the matching Chinese page under `docs/zh/` and update [navigation](https://github.com/2049lab/timem/blob/main/docs/navigation.mjs). Keep the same routes, navigation order, heading levels, examples, figures and section IDs in both languages. Switching languages should keep the reader in the same section. Keep benchmarks tied to the code and data that produced them.

The header, browser icon and offline viewer share the [TiMem artwork](https://github.com/2049lab/timem/blob/main/tools/film/README.md#timem-logo). Regenerate the assets from the same source as the README and film.

Before opening a pull request, run the link check and test the selected standalone examples against the released package in a fresh Python 3.11 environment.

```sh
npm run build --prefix docs
python3.11 -m venv .venv/docs
.venv/docs/bin/python -m pip install timem-core==0.9.0
.venv/docs/bin/python -I docs/check_examples.py
```

The [Pages workflow](https://github.com/2049lab/timem/actions/workflows/docs.yml) checks pull requests and deploys changes from `main`. Package releases have a [separate workflow](releasing.md).
