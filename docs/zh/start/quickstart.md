---
description: 用 TiMem 把录音、截图和 CI 日志组织成一段记忆，找到没有出现查询词的记录，并定位到原始转写。
---

# 快速开始 {#quickstart}

录音说“结账测试失败”，第二天的 CI 日志说“支付回调检查通过”。两份记录没有共同的关键词。TiMem 凭什么把它们连起来？

把截图说明加进来试试。它同时提到结账测试和支付回调。下面用 Python 在内存中运行一次跨流归组，无需模型、密钥或媒体文件。转写和图注已由调用方提供。

## 安装 TiMem {#install-timem}

macOS 或 Linux 用户请使用 Python 3.9 及以上版本。Windows 用户请看[安装指南](install.md)。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install timem-core==0.9.0
```

## 运行示例 {#run}

保存为 `checkout.py`。先写入录音、一条无关的提醒和第二天的日志。查询一次，再补入第一天的截图说明。没有给任何记录指定主题。

```python
from timem import Memory

with Memory() as m:
    audio = m.add(
        stream="audio", source="run.wav",
        at="2026-05-07T09:00:00Z", end="2026-05-07T09:00:20Z",
        data={"chunks": [
            {"start": 0, "end": 10, "text": "Checkout smoke test started."},
            {"start": 10, "end": 20, "text": "Checkout smoke test failed."},
        ]},
    )
    m.add("Publish the SDK docs.", at="2026-05-07T09:03:00Z")
    log = m.add(
        "Payment callback check now passes (HTTP 200).",
        stream="activity", source="ci.log", at="2026-05-08T09:00:00Z",
    )
    before, = m.memories("checkout")
    print("Before:", [ref.source for ref in before.sources])

    screen = m.add(
        stream="image", source="ci.png", at="2026-05-07T09:05:00Z",
        data={"caption": "Checkout smoke test failed. Payment callback returned HTTP 403."},
    )
    history, = m.memories("checkout")
    print("After:", [ref.source for ref in history.sources])
    print("Episodes:", [episode.phase for episode in history.episodes])

    failed = history.episodes[0].segments[1]
    print("Evidence:", failed.locator, failed.text)
    assert history.sources == (audio, screen, log)
    assert history.current.segments[0].ref == log
    assert m.get(failed.ref).data["chunks"][failed.part]["text"] == failed.text
    assert {s.ref for s in m.search("checkout")} == {audio, screen}
    assert m.recall("checkout").sources == history.sources
```

```sh
python checkout.py
```

```text
Before: ['run.wav']
After: ['run.wav', 'ci.png', 'ci.log']
Episodes: ['started', 'changed']
Evidence: $.chunks[1] @ 10s–20s Checkout smoke test failed.
```

## 为什么多找到了一份日志？ {#why-did-the-log-appear}

截图说明提供了两条线索。`Checkout smoke test` 对应录音，`Payment callback` 对应日志。TiMem 按发生时间重新归组，把 5 月 7 日的失败和 5 月 8 日的回调检查连成两次经历。发布文档的提醒虽然只晚了几分钟，仍然独立保存。

| 调用 | 这次返回的内容 |
| --- | --- |
| `search("checkout")` | 三个含有关键词的片段，来自录音和截图。 |
| `memories("checkout")` | 一段跨越两天的记忆，包含没有写出 checkout 的 CI 日志。 |
| `recall("checkout")` | 为这次提问选出的证据，来自同样三份原件。 |
| `get(failed.ref)` | 录音的原始记录。第二条转写对应第 10–20 秒。 |

`changed` 是分组规则识别出的变化。日志只证实支付回调通过了检查。要确认整条结账流程已经恢复，还需要端到端测试结果。

## 下一步 {#next-steps}

- [记忆模型](../concepts/memory.md)解释片段、经历和记忆之间的关系。
- [设计原则](../concepts/design.md)解释为什么要分开判断“同一次”和“同一件事”。
- [同步数据流](../guides/production.md)把内存示例扩展到可重开的 SQLite 文件。
