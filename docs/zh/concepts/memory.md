---
description: 看一次应用发布如何跨越多条数据流和两次经历，再从测试失败的片段定位到转写原文。
---

# 从来源到记忆 {#from-sources-to-memories}

**数据流**按记录来自哪里组织输入。**记忆**把不同时间、不同数据流中与同一件事有关的记录串起来。

上图中，聊天、测试、发布和笔记各占一条流。六条记录组成三次经历，分属两段记忆。

- **第一天**，聊天消息宣布启动发布（A）。随后测试失败（C），发布暂缓（D）。
- **第二天**，复测通过（E），应用可以发布（F）。这是同一段发布记忆中的第二次经历。
- **更新文档的笔记（B）**写在第一天，内容与发布无关，单独形成一段记忆。

[运行完整示例](streams.md)，可以看到两次发布检查各自引用了哪些记录。

| 对象 | 接口 | 含义 |
| --- | --- | --- |
| `Stream` | `Memory(streams=...)` | 有名称的数据流，指定输入格式、处理器和可读取的范围。 |
| `Event` | `get(ref)` | 来源的某个版本，包含时间与原始数据。 |
| `Segment` | `search()` | 来源中可单独检索的片段。 |
| `Episode` | `timeline()` | 描述同一次经历的一组相关片段。 |
| `Story` | `memories()` | 同一件事的历次经历和最近有依据的状态。 |

## 一份来源如何产生多个片段 {#choose-what-can-be-corrected}

图中方括号内是片段编号。每条记录只产生一个片段，编号都是 `0`。如果一段录音包含多句发言，每句都可以单独检索，整段录音仍作为一份**来源**统一更正。

为每份来源指定一个在同一用户、同一条流内稳定的标识。`add()` 返回版本引用 `Ref(user, stream, source, version)`。重试完全相同的输入会拿到当前引用。更正时，把当前引用传给 `update()`。下一次测试则使用新的来源。

## 查看原始证据 {#inspect-the-evidence}

下面用一段 20 秒的录音转写记录首次测试，用一条文本日志记录复测。[安装 TiMem](../start/quickstart.md) 后即可运行，无需音频文件或模型。

```python
from timem import Memory, Stream

with Memory(streams=[Stream("tests", "text")]) as m:
    recording = m.add(
        stream="audio", source="release-check.wav",
        at="2026-05-07T09:00:00Z", end="2026-05-07T09:00:20Z",
        data={"chunks": [
            {"start": 0, "end": 10, "text": "Running the payment test."},
            {"start": 10, "end": 20, "text": "The payment test failed."},
        ]},
    )
    retest = m.add("The payment test now passes.", stream="tests",
                   source="retest.log", at="2026-05-08T09:00:00Z")

    history, = m.memories("payment test")
    first, second = history.episodes
    assert history.sources == (recording, retest)
    assert history.current == second
    assert [s.part for s in first.segments] == [0, 1]

    failure, = m.search("failed")
    assert failure.ref == recording and failure.part == 1
    assert failure.locator == "$.chunks[1] @ 10s–20s"
    assert m.get(failure.ref).data["chunks"][1]["text"] == failure.text
```

第二句提到测试失败。片段从零开始编号，所以它的 `part` 是 `1`。`Link` 把片段编号和来源的版本引用组合起来。`locator` 则指出这句话在转写的第二条，对应录音的第 10 到 20 秒。

## 两次测试为什么能串起来 {#how-grouping-works}

两份来源都提到“payment test”（支付测试），TiMem 据此将它们归入同一段记忆。复测隔了一晚，另算一次经历。默认情况下，间隔不超过两小时的相关观察通常归入同一次经历。根据文字匹配有时会漏掉关联，也可能把无关记录归在一起。

`Memory` 是操作数据库的入口。`memories()` 返回的每个 `Story` 代表一段记忆。`current` 指向最近一次有依据的经历，找不到时为 `None`。待处理、未确认的经历和参考资料都不会取代它。

## 引用证据时保存什么 {#what-to-keep-for-a-citation}

片段的 `ref` 指向直接来源。`basis` 可以引用处理器读过的更早片段。片段归在一起不会自动形成引用。

[补录和更正](time.md)可能改变经历的标识。即使直接来源的版本没变，重新处理也可能改变片段编号。要[核对摘录](retrieval.md)，请保存 `Link`（包含来源版本引用 `Ref`）、定位信息和快照时间。
