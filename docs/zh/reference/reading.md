---
description: 在 timem-core 0.9.0 中读取指定版本、检索可见片段，并按时间顺序组织证据。
---

# 查询与回放 {#reading-memory}

读取指定版本用 `get`，核对修订历史用 `versions`，逐条查找匹配片段用 `search`。需要分组查看时，`recall` 为一次提问收集证据，`memories` 分别返回每段记忆的历史，`timeline` 则按时间范围列出经历。

## 快照规则 {#snapshot-rules}

`as_of` 指定查询的截止时间，包含该时点，默认为当前时间。要读到某个版本，获知该版本的时间和事件结束时间都不能晚于这个时点。下面的事件发生于 08:00，日志在 08:15 收到记录，09:00 收到更正。

```python
from timem import Memory

start = "2025-04-10T08:00:00Z"
seen = "2025-04-10T08:15:00Z"
corrected = "2025-04-10T09:00:00Z"

with Memory(user="ops") as journal:
    first = journal.add("Gateway timeout 30 s", source="cfg-7",
                        at=start, observed_at=seen)
    fixed = journal.update(first, text="Gateway timeout 45 s",
                           observed_at=corrected)

    assert journal.search("timeout", as_of=start) == []
    hit, = journal.search("timeout", as_of=seen)
    assert hit.ref == first
    assert journal.get(first, as_of=corrected).text == "Gateway timeout 30 s"

    story = journal.recall("timeout", as_of=corrected)
    assert story.sources == (fixed,)
    print(story.overview)
    print([e.ref.version for e in journal.versions(first, as_of=corrected)])
```

```text
2025-04-10 08:00  Gateway timeout 45 s
[1, 2]
```

概览显示事件时间。更正后，超时时长从 30 秒变成 45 秒，事件时间仍为 08:00。

- **按版本读取**时，TiMem 单独检查每个指定版本是否符合截止时间的要求。已被新版本取代的旧版本仍可读取。
- **检索和分组读取**时，每份来源只取截止时间前（含该时点）已获知的最新版本。如果最新版本是删除记录，或新版所记录的事件还没结束，整份来源都会隐藏，也不会回退到旧版本。
- **按时间范围筛选**时，只要 `Segment.interval` 与查询范围重叠就算匹配，端点相接也算。即使只查一段长记录中的短片段，也要等整份记录对应的事件结束后才能看到它。

[追溯引用](./types.md#trace-and-locate)时，请保持 `as_of` 和用户不变。历史回放的细节见[重建快照](../snapshots.md)。

## get、versions 和 content {#get-versions-and-content}

```text
get(ref, *, user_id=None, as_of=None) -> Event
versions(ref, *, user_id=None, as_of=None) -> list[Event]
content(ref, *, user_id=None, as_of=None) -> bytes
```

| 方法 | 返回内容 | 找不到时 |
| --- | --- | --- |
| `get` | 指定版本的记录，包括带有 `deleted=True` 的删除记录。 | 抛出 `KeyError` |
| `versions` | 按版本号升序排列的所有可见版本。传入的 `ref.version` 不限制返回版本的上限。 | 返回 `[]` |
| `content` | 写入该版本时通过 `content=` 提供的原始字节。仅提供 URI 或宿主应用的二进制对象 ID 无法读取字节。 | 抛出 `KeyError` |

## search {#search}

```text
search(query="", *, user_id=None, topic=None, stream=None, start=None,
       end=None, as_of=None, limit=20, literal=False, pipeline=None,
       ranking=None, reranker=None) -> list[Segment]
```

默认情况下，查询为空时按来源的结束时间从新到旧列出可见片段。有查询文本时，先在主题、片段文本和各个 `Point` 的文本中查找不区分大小写的子串，命中结果仍按相同顺序排列。如果没有命中，含多个词的查询还可以按线索匹配并排序。设置 `literal=True` 可关闭这一步。

`topic` 和 `stream` 都要求精确匹配。`search("gateway")` 查找文本，`search(topic="gateway")` 筛选标签。没有匹配时返回 `[]`。

## recall {#recall}

```text
recall(query="", *, user_id=None, topic=None, stream=None, as_of=None,
       start=None, end=None, limit=50, gap=timedelta(hours=2),
       budget=None, pipeline=None, ranking=None, reranker=None) -> Story
```

`recall` 先对证据排序，也可能选入相关片段，再按时间顺序列出经历。`limit` 限制选入的片段数。`budget` 限制概览的字符数，默认为 2,000。`episodes` 中的完整证据可以更长。检索结果被截断或概览被缩短时，`truncated` 为真。

`story.passages` 包含摘录及其在来源中的位置。`story.sources` 列出所有入选的来源版本，即使对应的摘录没能放进概览。查询返回的 `Story` 满足 `id == ""` 和 `current is None`。没有匹配时，`episodes == ()` 且 `overview == ""`。

## 排序选项 {#ranking-options}

`search` 和 `recall` 都接受以下三个参数。[配置示例](./index.md)展示了如何只为一次读取替换日志的默认策略。

| 参数 | 作用 |
| --- | --- |
| `pipeline` | 本次调用使用指定的 [`RetrievalPipeline`](./types.md#retrieval-pipeline)，替换实例的默认策略。传入 `RetrievalPipeline()` 即可使用内置默认值。 |
| `ranking` | 只调整基础排序方式，阶段偏好仍然生效。`"default"` 保留检索顺序，`"recent"` 按来源结束时间从新到旧排列，`"fusion"` 使用倒数排名融合（RRF）。 |
| `reranker` | 接受单个 `Segment` 并返回有限数值的评分函数。分数高的排在前面，分数相同则保留原顺序。`reranker` 与 `pipeline.ranker` 只能使用其中一个。 |

例如，`journal.search("timeout", ranking="recent", reranker=lambda hit: hit.status == "ready")` 会优先返回状态为 `ready` 的片段。如果没有设置阶段偏好，同分时较新的片段排在前面。

使用非默认排序、阶段偏好或自定义排序函数时，TiMem 先请求最多 `min(1000, max(64, 3 * limit))` 个候选片段，排序后再按 `limit` 取结果。未进入候选集的旧记录无法通过重排进入结果。`recall` 按排名分配概览的字符预算，再按时间顺序展示入选证据。

如果指定了候选名单，日志只在该范围内查找匹配项。使用自定义排序或候选名单时，`recall` 不会在选定结果后再补入历史片段。`timeline` 和 `memories` 各自沿用原有的排序方式。

## memories {#memories}

```text
memories(query="", *, user_id=None, as_of=None, limit=20) -> list[Story]
```

最多返回 `limit` 段不同的记忆。查询为空时，按每段记忆中最近一份来源的结束时间从新到旧排列。有查询文本时，按证据排名选出记忆。每段记忆还可能包含命中片段前后的其他证据。

用 `story.id` 区分不同的记忆，`story.current` 指向最近一次有依据的经历。待处理、未确认的经历和参考资料都不会取代它。没有符合条件的经历时，`current` 为 `None`。一段记忆超过 1,000 个片段时，只返回其中一部分，并标记 `truncated=True`。没有匹配时返回 `[]`。

## timeline {#timeline}

```text
timeline(*, user_id=None, start=None, end=None, topic=None, stream=None,
         as_of=None, limit=100, gap=timedelta(hours=2)) -> list[Episode]
```

先选出符合条件的最近 `limit` 个**片段**，再将它们按经历分组，从早到晚依次返回。经历数可能少于 `limit`。自定义 `gap` 只改变这次展示时的分组方式，已保存的历史保持不变。没有匹配时返回 `[]`。

## visualize {#visualize}

```text
visualize(*, user_id=None, as_of=None, limit=500) -> str
```

返回一份可独立打开的 HTML 快照，展示最近可见的证据。调用方决定在何处保存或展示。HTML 包含私人日志内容，请按与原日志相同的要求保管。

## 异常 {#errors}

| 异常 | 常见原因 |
| --- | --- |
| `PermissionError` | 指定用户与实例绑定的用户不同，或引用属于其他用户。 |
| `KeyError` | 截至查询时点，无法读取指定版本、已存储的字节或追溯到的引用。 |
| `Conflict` | 片段在上次读取后发生了变化。追溯引用或定位原文前，请重新读取片段。 |
| `TypeError` | 查询文本并非字符串，`pipeline` 类型错误，或 `reranker` 不可调用。 |
| `ValueError` | 排序方式未知、候选 ID 无效、排序函数冲突，或返回的分数不是有限数值。 |
| `ValueError` | 时间戳缺少时区信息，上述方法中的 `limit` 超出 1 到 1,000 的范围，`gap` 为负，或为 `budget` 传入了正整数和 `None` 以外的值。 |

[日志排序源码](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/search.py) · [0.9.0 读取方法源码](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/memory.py) · [记忆构建源码](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/evolution.py)
