---
description: 用 TiMem 的数据流处理器复核两次构建，限定读取范围，并追溯每次复核实际引用的证据。
---

# 数据流与依赖 {#streams-and-dependencies}

RX17 的两次构建属于同一段[记忆](memory.md)。第一次复核引用了构建失败的日志和一条聊天消息。第二天的复核只引用当天的 CI 结果。**归组**把两次构建串在一起，**引用**则说明每次复核用了哪些证据。

## 运行两次构建的示例 {#run}

安装 [timem-core 0.9.0](../start/install.md)，将代码保存为 `rx17.py`，在可写目录下运行 `python rx17.py`。示例时间均为 UTC。脚本使用内存日志，并将私有 HTML 快照写入 `rx17.html`。

```python
from datetime import timedelta
from pathlib import Path

from timem import Finding, Memory, Stream

inputs = ("chat", "ci")


def review(event, ctx):
    recent = [h for h in ctx.history(inputs) if h.text.startswith(event.text + " ")]
    ci = next((h for h in recent if h.link.ref.stream == "ci"), None)
    success = ci and ci.text == f"{event.text} build now passes"
    verdict = "Ready" if success else "Hold"
    return Finding(f"{event.text} {verdict}", citations=tuple(h.link for h in recent))


gate = Stream("review", processor=review, read=inputs, lookback=timedelta(minutes=10))
with Memory(streams=[Stream("ci"), gate]) as m:
    def add(when, stream, text):
        at = f"2026-05-{when}:00Z"
        return m.add(text, stream=stream, source=at, at=at, observed_at=at)

    chat = add("07T09:00", "chat", ["RX17 build started"])
    add("07T09:02", "notes", "Publish the SDK docs")
    failed = add("07T09:04", "ci", "RX17 build failed")
    hold = add("07T09:05", "review", "RX17")
    passed = add("08T09:04", "ci", "RX17 build now passes")
    ready = add("08T09:05", "review", "RX17")

    history, = m.memories("RX17")
    assert [e.phase for e in history.episodes] == ["started", "changed"]
    assert history.sources == (chat, failed, hold, passed, ready)
    assert m.get(hold).text == "RX17"
    assert len(m.memories()) == 2 and len(m.timeline()) == 3
    assert m.recall("RX17", start="2026-05-08T00:00:00Z").sources == (passed, ready)

    for episode, expected in zip(history.episodes, [(hold, failed, chat), (ready, passed)]):
        result = episode.segments[-1]
        trace = m.trace(result)
        assert tuple(s.ref for s in trace) == expected
        cited = ", ".join(s.ref.stream for s in trace[1:])
        print(result.at.date(), episode.phase, result.text, "<-", cited)

    Path("rx17.html").write_text(m.visualize(), encoding="utf-8")
```

```text
2026-05-07 started RX17 Hold <- ci, chat
2026-05-08 changed RX17 Ready <- ci
```

## 复核能读取哪些记录 {#review-context}

每次调用 `add`，都会向指定数据流写入一个**事件**。内置的 `chat` 和 `notes` 流分别处理聊天消息和纯文本。`Stream("ci")` 为构建日志单独定义了一条文本流。写入 `review` 的事件只提供构建标识。TiMem 处理该事件时，由[自定义处理器](../processors.md)给出复核结果。

每次调用处理器时，TiMem 都会提供本次调用专用的**上下文**。`read` 允许处理器跨流读取 `chat` 和 `ci`，`lookback` 将回看范围限定在 10 分钟内。09:05 调用 `ctx.history(inputs)`，会按从新到旧的顺序返回 08:55 起符合条件的记录。记录的结束时间必须严格早于 09:05。09:02 的文档提醒虽然在时间窗口内，但 `notes` 流不在允许读取的范围内。

处理器筛选出指定构建的记录，检查最新一条匹配的 CI 日志，返回一个 `Finding`。只有日志明确表示构建通过时，结果才是 `Ready`。处理器通过链接引用匹配的记录。[`trace`](../reference/types.md#trace-and-locate) 的第一项是复核结果本身，所以打印引用列表时跳过了第一项。

**依赖关系**来自处理器执行的查询。即使某次查询没有命中，TiMem 也会记住查询范围。该范围内的 CI 记录迟到或被更正时，TiMem 可以重新运行复核。写入的事件仍是 `RX17`，变化的是处理器生成的片段。`citations` 只决定展示哪些已读片段作为证据。

## 两次构建为什么能归在一起 {#grouping}

TiMem 根据共同的 RX17 标识和事件时间自动归组，无需指定 `topic`。两次构建相隔一天，因此分成两次[经历](memory.md#how-grouping-works)。第二条 CI 日志中的 `now` 提示状态发生了变化。构建是否通过由复核规则判断，单看 `changed` 阶段无法得出结论。

日志里共有两段记忆、三次经历。文档提醒单独形成一段记忆。`memories("RX17")` 会返回两次构建。若只想查看第二天的记录，调用 `recall` 时传入 [`start`](time.md#filter-the-visible-intervals)。复核的 10 分钟回看范围只对该处理器生效。

## 查看时间线 {#timeline}

在本地打开 `rx17.html`。[`m.visualize()`](../reference/reading.md#visualize) 返回 HTML 字符串，`Path.write_text` 将其写入文件。四条数据流各占一条泳道。选中 **RX17 Ready**，可以看到“引用证据”下只有一条 CI 日志。前一天的记录另列在“同一主线”下。

快照中包含可直接阅读的文本。后续更正或删除日志记录，都不会改变已经导出的文件。
