---
description: Install timem-core 0.9.0, check Python and SQLite support and open an existing database.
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

Save this as `check_timem.py`. Run it with `-I` to test the installed package without importing from your working directory.

```python
import sqlite3
from contextlib import closing
from importlib.metadata import version

from timem import Memory

with closing(sqlite3.connect(":memory:")) as db:
    assert db.execute("SELECT value FROM json_each('[42]')").fetchone() == (42,)

with Memory() as m:
    ref = m.add("Installation check")
    assert m.get(ref).text == "Installation check"

print(version("timem-core"), "ready")
```

```sh
python -I check_timem.py
```

```text
0.9.0 ready
```

If SQLite reports `no such table: json_each`, use a Python build linked to SQLite with JSON support, then recreate the environment. The check uses the SQLite library loaded by Python, which can differ from the `sqlite3` command on your path.

## Open an existing journal

Back up the SQLite file before switching versions. TiMem 0.9.0 can open 0.8.0 journals directly. If TiMem reports an incompatible format, [replay the original revisions in a new database](../releasing.md#replay-an-older-journal). `rebuild=True` reprocesses records in a compatible database. It cannot migrate the file format.
