---
description: 用事件区间和历史快照区分迟到、更正与逻辑删除，复现指定时点能看到的记录。
---

# 事件时间与观测时间 {#event-time-and-observation-time}

**事件时间**记录事情何时发生，**观测时间**记录何时得知这一版内容。更正报告时，事件发生的时间可以保持不变。

回查历史时，先用 `as_of` 确定截止时点可见的版本，再用 `start` 和 `end` 按事件时间筛选其中的证据。

## 对比历史快照 {#replay}

一次备份在 09:00 UTC 结束。各版报告的事件时间都是 09:00。下表列出在不同截止时点搜索 `"backup"` 的结果。

| `as_of`（UTC） | 报告状态 | 搜索结果 |
| --- | --- | --- |
| 10:00 | 尚未收到 | `[]` |
| 11:00 | 收到初报 | v1 · `Backup succeeded` |
| 12:00 | 收到更正 | v2 · `Backup failed` |
| 13:00 | 已逻辑删除 | `[]` |

## 写入时记录两种时间 {#record-both-clocks}

| 字段 | 含义 | `add()` 的默认值 |
| --- | --- | --- |
| `at` | 事件开始时间 | `observed_at` |
| `end` | 事件结束时间 | `at` |
| `observed_at` | 首次得知这一版内容的时间 | 当前时间 |

[导入上游数据](../guides/production.md)时，除删除记录外，每个 `Change` 都要显式提供 `at`。传入带时区的 `datetime` 或带明确时区偏移的 ISO 时间戳。TiMem 统一返回 UTC 时间。补录旧资料时，如果把 `observed_at` 填成事件发生时间，历史快照就会把这份资料当作当时已知的信息。要保留迟到的事实，应填写实际获知时间。

## 回看更正前后的记录 {#replay-a-correction}

**迟到**指先前缺失的来源现在才到。用 `add()` 写入，保留较早的事件时间。**更正**指修正已有来源的内容，用 `update()`。同一来源的观测时间不能倒退，时间相同时以版本号较高的为准。

下面用 [timem-core 0.9.0](../start/quickstart.md) 完成三次写入，再回看四个时点。时间均为 UTC。

```python
from timem import Memory

def hour(h):
    return f"2025-01-07T{h:02d}:00:00Z"

with Memory() as m:
    v1 = m.add("Backup succeeded", at=hour(9), observed_at=hour(11))
    v2 = m.update(v1, text="Backup failed", observed_at=hour(12))
    v3 = m.delete(v2, observed_at=hour(13))

    assert not m.search("backup", as_of=hour(10))
    assert m.search("backup", as_of=hour(11))[0].ref == v1
    assert m.search("backup", as_of=hour(12), end=hour(9))[0].ref == v2
    assert not m.search("backup", as_of=hour(13))

    assert m.get(v1, as_of=hour(13)).text == "Backup succeeded"
    assert [e.ref for e in m.versions(v1, as_of=hour(13))] == [v1, v2, v3]
```

中午查询时，`end=hour(9)` 限定的是备份时间，因此仍能读到更正后的报告。到了 13:00，普通查询就查不到这份报告了。`delete()` 只追加一条删除记录，旧版本和已保存的原始字节仍然保留。审计时可以用 `get()` 读取指定版本，或用 `versions()` 列出符合两项时间限制的所有版本。

## 快照如何选择版本 {#how-a-snapshot-is-selected}

对每个来源，TiMem 先选出截至 `as_of` 已知的最高版本，再排除已删除的版本和结束时间晚于截止点的事件。`as_of` 默认为当前时间。如果一次更正把事件结束时间移到了截止点之后，该来源就会从这次查询中消失，旧版本也不会重新出现。

录音要等到整段结束后才能查到。如果录音在 09:05 才结束，截止到 09:02 时，连 09:01 的发言也查不到。需要分别可见的观察应拆成独立来源。

## 按片段区间筛选 {#filter-the-visible-intervals}

在 `search()`、`recall()` 和 `timeline()` 中，`start` 与 `end` 从已经可见的片段里筛选时间区间**有交集**的记录，边界也算。只要片段结束时间不早于 `start`，开始时间不晚于 `end`，就符合条件。两个边界都可以单独使用。如果上一段在 09:01 结束、下一段也在 09:01 开始，把两个边界都设为这个时点，会同时查到两段。

`Segment.at` 和 `Segment.end` 是整份来源的起止时间。`Segment.interval` 可以根据转写时间码等偏移量缩小范围。如果偏移量超出来源时长，TiMem 会沿用整份来源的区间，并保留原来的定位信息。因此，写入时要把结束时间设到足以覆盖最后一次采样。

继续阅读[如何在同一时点核对证据](retrieval.md)或[历史快照的实现](../snapshots.md)。
