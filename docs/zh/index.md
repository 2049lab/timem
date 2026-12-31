---
description: TiMem 是本地运行的 Python 记忆库。它把多条流中的事件按时间串成记忆，让你能从一次判断追溯到原始记录。
---

# TiMem 概览

## 多条流，共享一条时间轴 {#parallel-streams}

**沿一行看输入，沿曲线看引用。** 每行是一条 `Stream`。聊天、构建日志和笔记各自写入。应用定义的 `review` 流每收到一次复核请求，就从其他流读取片段，生成一条带引用的判断。

图中 A 到 F 标记六个事件，旁边的文字是处理后得到的片段。`review` 只回看 `chat` 和 `ci` 的最近十分钟。5 月 7 日的复核引用了启动消息和失败日志，第二天只引用了通过日志。`notes` 中的提醒虽然时间相近，但复核没有读取它。点选日期可以核对两次判断各自的依据。[运行这四条流](concepts/streams.md)

## 从片段到记忆 {#memory-model}

切换到图中的「记忆层次」，同一批记录会按另一种方式排列。每个事件（`Event`）经过处理后可以产生多个片段（`Segment`）。这次每个事件恰好产生一个片段。

TiMem 分别判断两件事。哪些片段记录了**同一次经历**？哪些经历又属于**同一件事**？第一天的启动消息、构建结果和复核属于一次经历（`Episode`）。第二天的复测是另一次经历。两次经历延续同一段 RX17 记忆（`Story`）。文档提醒单独归组。

归到一起的片段不一定互相引用。用 `memories()` 看整段历史，用 `trace()` 核对某个结果实际引用的片段。[记忆模型](concepts/memory.md) · [设计原则](concepts/design.md)

## 读取一段记忆 {#read-a-memory}

TiMem 用 SQLite 存储数据，基础功能无需模型或密钥。用 `Memory` 打开日志，调用 `memories()` 取出记忆。每段记忆都是一个 `Story`，包含历次经历和最近一次有证据支持的状态。

```sh
python -m pip install timem-core==0.9.0
```

```python
from timem import Memory

with Memory() as m:
    m.add("RX17 build failed.", at="2026-05-07T09:00:00Z")
    m.add("RX17 build now passes.", at="2026-05-08T09:00:00Z")

    history, = m.memories("RX17")
    assert len(history.episodes) == 2
    first = history.episodes[0].segments[0]
    assert m.get(first.ref).text == "RX17 build failed."
    print(history.current.summary)
```

```text
RX17 build now passes.
```

如果录音和次日的日志没有共同关键词，可以看[快速开始](start/quickstart.md)，了解一条截图说明怎样把它们联系起来。

## 核心能力 {#core-capabilities}

| 问题 | TiMem 的处理方式 |
| --- | --- |
| 证据分散在多个来源 | 按时间[对齐转写、画面与传感器读数](sequences.md)，保留原始位置。 |
| 上下文放不下全部历史 | [概览保留关键引用](retention.md)，需要细节时再检索原始记录。 |
| 只知道现在的编号 | [沿记录中的线索追溯](features.md)，找到旧编号对应的证据。 |
| 不同问题需要不同的排序 | [让决策优先于建议](retrieval-pipeline.md)，不改变已存的记忆。 |
| 新证据改变了早先的判断 | [回放受影响的观察](concepts/time.md)，也能查询当时已有的证据。 |

记忆归组可能漏连或误连。[评测](evaluation/index.md)分别衡量归组和检索的效果。接入应用时，可查阅 [Python API](reference/index.md)。
