---
description: Install timem-core 0.9.0 in a fresh Python environment, check SQLite JSON support and verify that search can prioritize decisions.
---

# Installation

Install **`timem-core`** and import **`timem`**. The [`timem` profiler](https://pypi.org/project/timem/) uses the same import path. Installing both in one environment can overwrite package files. If you already have both, start with a fresh virtual environment.

## Install 0.9.0

The [Quickstart](quickstart.md) uses [timem-core 0.9.0](https://pypi.org/project/timem-core/0.9.0/). You need Python 3.9 or later with SQLite JSON functions. The core package has no required third-party runtime dependencies.

### macOS and Linux

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install timem-core==0.9.0
```

### Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install timem-core==0.9.0
```

## Verify the installation

Save this as `check_timem.py`. It checks SQLite’s JSON support and compares two rankings on the same gateway configuration messages. Run it with `-I` to keep local files and `PYTHONPATH` from masking the installed package.

```python
import sqlite3
from contextlib import closing
from importlib.metadata import version

from timem import Memory, RetrievalPipeline, Stream

with closing(sqlite3.connect(":memory:")) as db:
    assert db.execute("SELECT value FROM json_each('[42]')").fetchone() == (42,)

ops = Stream("ops", "chat", rules=(("Approved:", "decision"), ("Idea:", "open")))
decisions = RetrievalPipeline(ranking="recent", prefer_stages=("decision",))

with Memory(streams=[ops]) as m:
    approved = m.add(
        ["Approved: Gateway timeout 45 s"], stream="ops", at="2026-05-07T12:00:00Z"
    )
    idea = m.add(
        ["Idea: Gateway timeout 60 s"], stream="ops", at="2026-05-07T13:00:00Z"
    )
    assert m.search("Gateway", limit=1)[0].ref == idea
    assert m.search("Gateway", pipeline=decisions, limit=1)[0].ref == approved

print(version("timem-core"), "ready")
```

```sh
python -I check_timem.py
```

```text
0.9.0 ready
```

The first search returns the newer proposal for a 60-second timeout. The `Stream` rules label messages by prefix. With `pipeline=decisions`, the second search prioritizes decisions before applying `limit=1`, so it returns the approved 45-second timeout.

If SQLite reports `no such table: json_each`, use a Python build linked to SQLite with JSON support, then recreate the environment. The check uses the SQLite library loaded by Python, which can differ from the `sqlite3` command on your path.

## Open an existing journal

Back up the SQLite file before switching versions. TiMem 0.9.0 can open 0.8.0 journals directly. If TiMem reports an incompatible format, [replay the original revisions in a new database](../releasing.md#replay-an-older-journal). `rebuild=True` reprocesses records in a compatible database. It cannot migrate the file format.
