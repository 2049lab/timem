---
description: 一条数据流可以读取其他流中较早的记录，生成自己的结果。应用可以限制它能读取哪些来源、回看多久，并记录结果引用了什么。
---

# 数据流与依赖 {#streams-and-dependencies}

每条数据流（`Stream`）负责处理一类输入。写入事件时，TiMem 调用这条流的[处理器](../processors.md)。处理器可以直接提取原文，也可以结合之前的记录生成新的片段。

## 限定能读取的记录 {#review-context}

图中的聊天、测试和笔记各自写入。发布流收到检查请求时，需要查看此前的测试结果。应用给它设置了两个条件。

- `read=("chat", "tests")` 允许读取聊天和测试结果。笔记不在读取范围内。
- `lookback=timedelta(minutes=10)` 只回看十分钟。09:05 发起检查时，其他记录必须已经在 09:05 之前结束。

## 运行四条数据流 {#run}

[安装 TiMem](../start/install.md)，将代码保存为 `release.py`，在可写目录下运行 `python release.py`。脚本使用内存数据库，时间均为 UTC。

```python
from datetime import timedelta
from pathlib import Path

from timem import Finding, Memory, Stream

inputs = ("chat", "tests")


def check_release(event, ctx):
    recent = [s for s in ctx.history(inputs) if s.text.startswith(event.text)]
    latest = next((s for s in recent if s.link.ref.stream == "tests"), None)
    ready = latest and latest.text.endswith("passed")
    status = "ready" if ready else "on hold"
    return Finding(f"{event.text} {status}", citations=tuple(s.link for s in recent))


release = Stream("release", processor=check_release, read=inputs, lookback=timedelta(minutes=10))
with Memory(streams=[Stream("tests"), release]) as m:
    def add(when, stream, text):
        return m.add(text, stream=stream, at=f"2026-05-{when}:00Z")

    add("07T09:00", "chat", ["App release started"])
    add("07T09:02", "notes", "Update the documentation")
    add("07T09:04", "tests", "App release tests failed")
    add("07T09:05", "release", "App release")
    add("08T09:04", "tests", "App release tests passed")
    add("08T09:05", "release", "App release")

    history, = m.memories("App release")
    assert len(history.episodes) == 2
    assert len(m.memories()) == 2 and len(m.timeline()) == 3
    for episode in history.episodes:
        result = episode.segments[-1]
        evidence = m.trace(result)[1:]
        print(result.at.date(), result.text, [s.ref.stream for s in evidence])

    Path("timeline.html").write_text(m.visualize(), encoding="utf-8")
```

```text
2026-05-07 App release on hold ['tests', 'chat']
2026-05-08 App release ready ['tests']
```

`ctx.history()` 按从新到旧的顺序返回记录。这里的发布规则由应用定义。只有最近一次相关测试明确通过时，发布状态才是「可以发布」。

处理器把实际引用的片段写入 `Finding.citations`。[`trace()`](../reference/types.md#trace-and-locate) 返回的第一项是结果本身，所以示例从第二项开始打印引用的来源。

## 读取范围、引用和归组 {#grouping}

| 关系 | 回答的问题 | 图中的结果 |
| --- | --- | --- |
| 读取范围 | 哪些记录的变化可能影响结果 | 每次检查前十分钟内的聊天和测试结果 |
| 引用 | 这次检查实际用了什么 | 第一次用了聊天和测试结果，第二次只用了测试结果 |
| 归组 | 哪些记录说的是同一件事 | 两次检查属于同一段发布历史，文档更新单独归组 |

TiMem 会记住处理器查询过的时间范围。即使查询结果为空，后来补录的测试结果也可能触发重新检查。重新检查时，原始请求不变，处理器生成的片段可以改变。

十分钟的限制只影响单次检查。[记忆归组](memory.md#how-grouping-works)仍然可以把两天的记录联系起来。

## 查看时间线 {#timeline}

在本地打开 `timeline.html`。选中第二天的检查结果，可以看到它只引用了当天的测试记录。第一天的记录显示在同一段历史中。

[`visualize()`](../reference/reading.md#visualize) 导出的 HTML 包含可直接阅读的文本。后续修改数据库时，已导出的文件不会更新。
