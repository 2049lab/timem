---
description: Install TiMem, write two records and read them back as one memory. This runs locally without a model or API key.
---

# Quickstart

## Install TiMem

On macOS or Linux, use Python 3.9 or later. For Windows, see [Installation](install.md).

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install timem-core==0.9.0
```

## Write and read a memory {#run}

Save this as `first_memory.py`. Each call to `add()` records what happened and when.

```python
from timem import Memory

with Memory() as m:
    m.add("Login tests failed", at="2026-05-07T09:00:00Z")
    m.add("Login tests passed", at="2026-05-08T09:00:00Z")

    history = m.memories("Login tests")[0]
    print(history.overview)
    print(history.current.summary)
    assert len(history.episodes) == 2
```

```sh
python first_memory.py
```

```text
2026-05-07 09:00  Login tests failed
2026-05-08 09:00  Login tests passed
Login tests passed
```

The first two lines show the history of the login tests. TiMem groups both records under one subject, with a separate episode for each day. The last line shows the latest supported state. The earlier failure remains in the history.

## Keep data between runs

`Memory()` discards its in-memory database on close. Use `Memory("journal.db")` to save the records in a local SQLite file. Open the same file again to read the history without writing the records a second time.

## Next steps

- [Features](../features.md) covers the types of data you can combine and the ways to retrieve them.
- [Connect records across streams](../guides/cross-stream.md) links a transcript, a screenshot and a log.
- [Memory model](../concepts/memory.md) explains how records become episodes and histories.
