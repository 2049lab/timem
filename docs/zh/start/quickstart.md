---
description: 安装 TiMem，写入两条记录，再读出一段包含两次经历的记忆。全程在本地运行，无需模型或 API 密钥。
---

# 快速开始 {#quickstart}

## 安装 TiMem {#install-timem}

macOS 或 Linux 用户请使用 Python 3.9 及以上版本。Windows 用户请看[安装指南](install.md)。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install timem-core==0.9.0
```

## 写入和读取记忆 {#run}

将下面的代码保存为 `first_memory.py`。每次调用 `add()` 时，传入内容和发生时间。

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

前两行是登录测试的历史。TiMem 把两条记录归到同一件事下，两天的测试各算一次经历。最后一行是最近一次测试的结果。测试通过后，之前的失败记录仍然可以查到。

## 保存到本地文件 {#keep-data-between-runs}

`Memory()` 使用内存数据库，关闭后数据就会丢失。把它换成 `Memory("journal.db")`，TiMem 就会把记录保存在本地 SQLite 文件中。下次打开同一文件即可查询，无需重复写入。

## 下一步 {#next-steps}

- [核心能力](../features.md)介绍 TiMem 能接入哪些数据、可以怎样检索。
- [关联不同来源的记录](../guides/cross-stream.md)演示如何把录音、截图和日志连起来。
- [记忆模型](../concepts/memory.md)解释记录怎样组成经历和记忆。
