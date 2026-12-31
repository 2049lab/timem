---
description: 从一份带版本的来源出发，查看 TiMem 如何组织片段、经历和记忆，并回到原文核对证据。
---

# 从来源到记忆 {#from-sources-to-memories}

**数据流（`Stream`）**组织输入，**记忆（`Story`）**组织事情的经过。一条流中的记录可以分属许多件事，同一件事也可以横跨多条流。这两种组织方式相互独立。

| 对象 | 接口 | 含义 |
| --- | --- | --- |
| `Stream` | `Memory(streams=...)` | 指定流的名称、输入格式、处理器和可回看的范围。 |
| `Event` | `get(ref)` | 流中某个来源的一个版本，带有时间与原始数据。 |
| `Segment` | `search()` | 可独立检索的片段。每个片段都指向一个直接来源。 |
| `Episode` | `timeline()` | 描述同一次经历的一组相关片段，可以跨流。 |
| `Story` | `memories()` | 同一件事按时间展开的历次经历，包含最近有依据的状态。 |

上图中，A 到 F 代表按时间顺序到达的六个事件，方括号内是片段编号。A、C、D 来自三条流，组成一次经历。E、F 是次日复测。B 记录了另一件事。可以[运行这段代码](streams.md)，对比同一组数据按流、按经历和按记忆读取的结果。

## 一份来源如何产生多个片段 {#choose-what-can-be-corrected}

一份录音可能包含多句独立的发言。下面用内置的 `audio` 流读取现成转写，用默认的 `notes` 流处理纯文本。**来源（source）**标识一份可以单独更正的输入。给它一个在同一用户、同一条流内稳定的标识，方便重试和更正。

`add()` 返回指向具体版本的 `Ref(user, stream, source, version)`。用同一标识重试完全相同的输入，会拿到当前版本的引用。要更正报告，把当前引用传给 `update()`。下一次检查即使结果相同，也要用新的来源标识。

## 查看原始证据 {#inspect-the-evidence}

本例使用 [timem-core 0.9.0](../start/quickstart.md)。调用方直接提供转写，无需音频文件或模型。

```python
from timem import Memory

with Memory() as m:
    audio = m.add(
        stream="audio", source="run-17",
        at="2025-01-07T09:00:00Z", end="2025-01-07T09:00:20Z",
        data={"chunks": [
            {"start": 0, "end": 10, "text": "RX17 build check started."},
            {"start": 10, "end": 20, "text": "RX17 build check passed."},
        ]},
    )
    note = m.add("RX17 build check failed.", source="run-18",
                 at="2025-01-08T09:00:00Z")

    history, = m.memories("RX17")
    first, second = history.episodes
    assert [s.part for s in first.segments] == [0, 1]
    assert history.sources == (audio, note)
    assert history.current == second

    result = first.segments[1]
    assert result.ref == audio
    assert m.get(result.ref).data["chunks"][1]["text"] == result.text
```

处理器把两句转写分别转成可检索的**片段（Segment）**。它们指向同一版来源，用从 0 开始的 `part` 区分。第二个片段的 `locator` 是 `$.chunks[1] @ 10s–20s`。`Link` 由版本引用和片段编号组成，`locator` 则说明去原件的哪个位置核对。本例中，每句转写恰好生成一个片段，所以 `part` 与数组下标相同。

## 两次检查为什么能串起来 {#how-grouping-works}

一次**经历（Episode）**包含同一事件的相关片段。默认情况下，相隔两小时以内的相关观察通常归为一次经历。第二天的检查另算一次，但两条流里都出现了 RX17 和相似的描述，TiMem 据此把两次检查归入同一段**记忆**。这类规则可能漏掉关联，也可能把无关记录归在一起。

`Memory` 是操作数据库的入口。`memories()` 返回的每个 `Story` 代表一段记忆。`current` 指向结果中最近一次有依据的经历，找不到时为 `None`。待处理、未确认的经历和参考资料都不会取代它。

## 引用证据时保存什么 {#what-to-keep-for-a-citation}

每个片段的 `ref` 都指向一版直接来源。处理器读过的更早片段还可以出现在 `basis` 中。片段归入同一次经历，或者匹配相同的词，都不会自动形成引用。

[迟到的记录和更正](time.md)可能使经历拆分或合并，相关标识也可能改变。要保留原件的确切版本，保存 `Ref`。要[核对某条摘录](retrieval.md)，还要保存 `Link`、定位信息和查询时的截止时间。即使原件版本没变，重新处理也可能改变片段编号。
