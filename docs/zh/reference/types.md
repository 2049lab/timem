---
description: 在 timem-core 0.9.0 中标识来源版本、定位证据，并追溯处理器引用的片段。
---

# 类型与引用

`Ref` 标识来源的一个版本，`Link` 在此基础上加上片段编号，`locator` 指出证据在来源中的具体位置。引用摘录时，请一并保存它的 `link`、`locators` 和读取时使用的截止时间。

## 来源与版本标识 {#identity}

| 类型 | 字段 | 含义 |
| --- | --- | --- |
| `Ref` | `user: str`、`stream: str`、`source: str`、`version: int` | 指向确切的本地版本，可传给 `get` 和 `content`。 |
| `Link` | `ref: Ref`、`part: int` | 指向该版本的一个片段。片段编号从 0 开始。`segment.link` 将版本引用和片段编号组合为 `Link`。 |
| `Event` | `ref`、`at`、`end`、`observed_at`、`text`、`topic`、`uri`、`data`、`deleted` | 日志中的一条记录。`data` 可包含识别结果。`deleted=True` 表示一条删除记录。 |

用户标识、数据流名称、来源标识和主题标签都必须包含至少一个非空白字符，不能含空字符（NUL），也不能使用保留值 `"*"`。返回的时间均为带 UTC 时区信息的 `datetime` 对象。

## Change {#change}

```text
Change(stream, source, revision, at=None, end=None, observed_at=None,
       text="", topic=None, uri=None, data=None, deleted=False,
       content=None, want=())
```

[`ingest`](./journal.md#ingest) 接受 `Change` 或具有相同字段的映射。用户由 `Memory` 实例或调用时的 `user_id` 指定。`revision` 是上游提供的整数修订号，取值范围为 `0 <= revision < 2**63`。

- 写入或修订记录时，`at` 必填。请提供修订后的完整内容，包括需要保留的 `data`、`content` 字节和 `want` 中的识别结果名称。
- 删除记录时，提供 `stream`、`source`、`revision` 和 `deleted=True`，也可以指定 `observed_at`。请省略原记录的内容和事件起止时间。

## 证据 {#evidence}

| 类型 | 主要字段 |
| --- | --- |
| `Segment` | `ref` 和 `part` 标识一个命中片段。`text` 是可检索的描述，`topic` 是可选的分组标签。`status` 取值为 `ready`、`pending` 或 `uncertain`。 |
| `Point` | `segment.points` 中的每一项都通过 `stage`、`text` 和 `locator` 标识一条具体陈述、一次发言或一个测量值。 |
| `Passage` | `link`、`at`、`text`、`locators` 和 `truncated` 描述概览中实际展示的摘录。`locators` 的定位可以比 `segment.locator` 更精确。 |
| `Interpretation` | `model` 和 `state` 记录模型提出的判断。`evidence` 和可选的 `previous` 指向支持该判断的片段。 |

`segment.at` 和 `segment.end` 是整份来源的起止时间。按时间范围筛选时，使用证据本身的时间区间 `segment.interval`。`segment.recording` 是可选的分组标识，用来关联同一次录制的多条媒体轨道。`segment.basis` 列出处理器引用的早期证据链接。

## 经历与记忆 {#episodes-and-stories}

| 类型或字段 | 含义 |
| --- | --- |
| `Episode` | 一组相关的 `segments`，包含 `id`、`topic`、`at`、`end`、`phase` 和可选的 `interpretation`。`summary` 是用于展示的字符串。 |
| `Story.episodes` | 按时间顺序排列的经历。查询结果的 `Story.topic` 优先使用查询文本，其次使用筛选条件中的主题，两者都没有时为空字符串。 |
| `Story.id`、`Story.current` | 记忆标识和最近一次有依据的经历（如有）。[`recall`](./reading.md#recall) 返回的 `Story` 的标识为空字符串，`current` 为 `None`。 |
| `Story.overview`、`Story.passages` | 概览文本和按展示顺序排列的摘录。`highlights` 保存这些摘录的链接。 |
| `Story.sources` | 汇集结果中所有片段的 `Ref`，去重后保留首次出现的顺序。 |
| `Story.truncated` | 在 `recall` 中表示检索结果被截断或概览被缩短，在 `memories` 中表示只返回了部分历史。每条摘录是否被截断，需单独检查 `Passage.truncated`。 |

[查询整理过的文档（英文）](../../knowledge.md)时，返回的页面类型是 `timem.knowledge` 中的 `KnowledgePage`。每页包含 `ref`、`item_id`、`library`、`title`、`text`、`aliases`，以及带有版本信息的 `related` 和 `backlinks` 引用。

## trace 和 locate {#trace-and-locate}

```text
trace(segment, *, user_id=None, as_of=None, limit=20) -> list[Segment]
locate(segment, *, user_id=None, as_of=None) -> dict[str, Any]
```

两个方法都需要传入原始的 `Segment`。要从一条 `Passage` 追溯原文，先在同一个 `Story` 里查找满足 `segment.link == passage.link` 的片段。

```python
from timem import Memory

cutoff = "2025-04-10T08:00:00Z"
turns = [
    {"role": "user", "content": "Which port?"},
    {"role": "assistant", "content": "Use port 8443."},
]

with Memory(user="ops") as journal:
    ref = journal.add(messages=turns, source="review-4",
                      at=cutoff, observed_at=cutoff)
    story = journal.recall("8443", as_of=cutoff)
    passage, = story.passages
    hit, = story.episodes[0].segments
    assert hit.link == passage.link
    assert journal.trace(hit, as_of=cutoff) == [hit]
    assert journal.get(ref, as_of=cutoff).data["messages"] == turns
    print(journal.locate(hit, as_of=cutoff))
    print(passage.locators)
```

```text
{'stream': 'chat', 'source': 'review-4', 'version': 1, 'locator': '$.messages'}
('$.messages[0].content', '$.messages[1].content')
```

`trace` 沿 `basis` 链接按广度优先顺序追溯引用。`limit` 的取值范围为 1 到 1,000，总数包含起始片段。如果没有引用历史证据，就只返回起始片段。找不到链接时会引发 `KeyError`。如果同一链接对应的处理结果发生了变化，则引发 `Conflict`。

`locate` 会在指定快照中核对命中片段。直接写入的记录会返回示例中的本地地址。对于[带类型的导入记录（英文）](../../integrations.md#ingest-typed-items-or-segments)，返回上游的定位信息，包括 `item_id`、`locator`、`path`，以及可用时的 `block` 和 `blob_id`。宿主应用可以据此打开已获授权的原件。内置的 `$.text` 表示事件顶层文本，`$.messages[1].content` 指向 `event.data` 内的第二条消息内容。自定义处理器也可以定义其他定位格式。

## 检索策略 {#retrieval-pipeline}

```text
RetrievalPipeline(recall="hybrid", ranking="default", candidates=None,
                  ranker=None, prefer_stages=())
```

从 `timem` 导入 `RetrievalPipeline` 和 `RankedCandidate`。可为日志设置默认检索策略，也可以[为单次查询指定策略](./reading.md#ranking-options)。[检索预处理段落（英文）](../../retrieval-pipeline.md#prepared-passages)时，可在每次请求中传入策略。

| 字段 | 约定 |
| --- | --- |
| `recall` | `"hybrid"` 允许 `recall` 使用日志配置的相似度评分函数，`"text"` 跳过该函数。两种模式下，`search` 都使用文本检索。 |
| `ranking` | 可选 `"default"`、`"recent"` 或 `"fusion"`。先按此设置排序，再应用阶段偏好。 |
| `prefer_stages` | 按优先级从高到低排列的阶段名，不能重复。一个片段有多个 `Point` 时，取其中匹配优先级最高的阶段。没有匹配阶段的片段排在后面。优先级相同时，保留 `ranking` 的排序结果。 |
| `candidates` | 接受 `(query, visible)` 的回调。返回可见 ID 的有序子集，ID 不得重复。结果为空时，检索结束。 |
| `ranker` | 完成内置排序后调用的函数，接受 `(query, rows)`。按所需顺序返回传入的全部 ID，每个 ID 恰好出现一次。 |

对于日志，`visible` 是只读映射，键是筛选后快照中的全部片段 ID，值是对应的来源版本号字符串。构造映射需要遍历整个筛选范围。每个 ID 都是 `[stream, source, part]` 的 JSON 编码，只在本次读取中有效。候选名单限制匹配范围。排序函数可以通过 `candidate_rank` 获取片段在名单中的位置。

`rows` 是由不可变的 `RankedCandidate` 对象组成的元组。`item` 为 ID，`at` 为 UTC 时间戳字符串，`stages` 列出阶段标签。`candidate_rank`、`text_rank`、`vector_rank` 和 `fusion_rank` 均从 1 开始计数。缺少候选、文本或向量排名时，相应字段为 `None`。日志回调同步执行，不能在回调中再次调用 `Memory`。

`RetrievalPipeline.from_config(mapping)` 接受 `recall`、`ranking` 和 `prefer_stages` 三个内置设置。`RetrievalPipeline.from_json(value)` 接受不超过 1,024 个字符的 JSON 字符串。`pipeline.to_config()` 返回配置映射。如果设置了 `candidates` 或 `ranker` 回调，导出时会引发 `ValueError`。

## 处理器的输入与输出 {#processor-inputs-and-outputs}

| 类型 | 约定 |
| --- | --- |
| [`Stream`（英文）](../../processors.md) | 将数据流名称和输入类型与规则、可选的处理器、读取策略及版本关联起来。 |
| `Processor` | 接受 `(event, context)` 的可调用对象，返回一个 `Finding` 或由多个 `Finding` 组成的可迭代对象。返回空的可迭代对象时，会产生一个待处理片段。 |
| [`Context`（英文）](../../processors.md#read-only-useful-context) | `default()` 执行内置处理逻辑。`history()` 和 `recall()` 依据数据流的读取策略返回较早的 `Hint`。 |
| `Hint` | 只包含 `link`、`at`、`end`、`topic`、`text` 和 `status` 的精简视图。 |
| [`Finding`（英文）](../../processors.md#cite-only-the-evidence-a-finding-uses) | 包含 `text` 和可选的 `topic`、`locator`、`points`、`status`、`citations`、`span`。`span` 用一对以秒为单位的偏移量表示起止位置，从来源的开始时间算起。 |
| [`Recognizer`（英文）](../../media.md) | `Recognizer(version, run, requires=("content",))` 声明生成识别结果所需的输入。 |
| [`Model`（英文）](../../models.md) | `Model(version, generate)` 调用 `generate(prompt, image_bytes_or_none)` 生成文本。 |

`Finding.citations=None` 会引用本次处理器调用读取的所有链接。如需引用其中一部分，请从已读链接中选出所需项，组成元组传入。传入 `()` 表示不引用任何链接。此设置只影响证据展示。所有读取仍受权限控制，并纳入依赖跟踪。

## JSON {#json}

用 `from timem import to_json` 导入日志结果的序列化函数。`to_json(story)` 返回 JSON 字符串，包含 UTC 时间戳、嵌套的证据、`sources`、`current_id` 和每次经历的 `summary`。要重新打开来源，先将 JSON 解码为 `payload`，确认 `sources` 非空，再用 `Ref(**payload["sources"][0])` 重建引用，并选择同一用户。原始字节和 `KnowledgePage` 需要单独处理。

[0.9.0 类型定义与序列化源码](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/model.py) · [处理器上下文源码](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/context.py) · [检索类型源码](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/retrieval.py)
