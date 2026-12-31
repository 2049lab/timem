---
description: 在独立的 Python 环境安装 timem-core 0.9.0，检查 SQLite 的 JSON 支持，验证决策优先的检索策略。
---

# 安装 {#installation}

安装包名是 **`timem-core`**，Python 导入名是 **`timem`**。另一个同名的[性能分析工具 `timem`](https://pypi.org/project/timem/) 使用相同的导入路径。混装可能覆盖文件。如果已经混装，请新建虚拟环境。

## 安装 0.9.0 {#install-090}

[快速上手](quickstart.md)使用 [timem-core 0.9.0](https://pypi.org/project/timem-core/0.9.0/)。请使用 Python 3.9 及以上版本，并确保 Python 加载的 SQLite 支持 JSON 函数。基础包运行时无需安装第三方依赖。

### macOS 和 Linux {#macos-and-linux}

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install timem-core==0.9.0
```

### Windows PowerShell {#windows-powershell}

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install timem-core==0.9.0
```

## 验证安装 {#verify-the-installation}

将以下代码保存为 `check_timem.py`。脚本先检查 SQLite 的 JSON 支持，再用同一组网关配置消息对比两种排序。使用 `-I` 运行，避免当前目录下的源码或 `PYTHONPATH` 干扰导入。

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

默认搜索先返回 13:00 提出的 60 秒超时建议。`Stream` 根据消息前缀标记决策和建议。传入 `pipeline=decisions` 后，搜索会把决策排在前面，再按 `limit=1` 取第一条，因而返回 12:00 批准的 45 秒设置。

如果报错 `no such table: json_each`，请换用带有 SQLite JSON 支持的 Python，再重新创建虚拟环境。Python 实际加载的 SQLite 库可能与命令行的 `sqlite3` 版本不同。

## 打开已有日志 {#open-an-existing-journal}

升级前先备份 SQLite 文件。0.9.0 可以直接读写 0.8.0 创建的日志。如果 TiMem 提示格式不兼容，请[在新数据库中按顺序回放原始记录及其修订](../releasing.md#replay-an-older-journal)。`rebuild=True` 只能在格式兼容的数据库中重新处理记录，无法迁移文件格式。
