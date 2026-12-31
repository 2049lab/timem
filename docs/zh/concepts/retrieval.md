---
description: 按任务选择搜索、召回或记忆查询，沿摘录核对原始版本，并识别被省略的证据。
---

# 搜索、召回与记忆 {#search-recall-and-memories}

对同一用户指定相同的 `as_of`，三种查询读取的是同一份[历史快照](time.md)。按任务选择需要的返回类型。

## 选哪种查询 {#choose-a-read}

| 任务 | 调用与返回类型 | 默认 `limit` |
| --- | --- | --- |
| 查找命中的原文片段 | `search("RX17")` → `list[Segment]` | 20 个片段 |
| 跨记忆收集回答一个问题所需的证据 | `recall("RX17")` → `Story` | 分组前选 50 个片段 |
| 跟进同一件事的多次经历 | `memories("RX17")` → `list[Story]` | 20 段记忆 |

默认情况下，**搜索**先做不区分大小写的子串匹配，最近的命中排在前面。多个词连在一起搜不到时，TiMem 可能按各个词的直接命中情况排序。只要连续原文就传 `literal=True`。要精确限定主题，传 `topic=`。

**召回**按相关性选择证据，可能带回相邻发言等上下文，再按事件时间排列摘录。即使碰巧只涉及一段记忆，这次提问得到的 `Story` 也没有记忆标识，`current` 为 `None`。

**记忆查询**按命中的证据给整段记忆排序，省略查询词时按最近时间排序。打开一段记忆后，还可以看到其中没有出现查询词的其他经历。关于 `current` 的含义，见[经历与记忆](memory.md)。

## 调整排序 {#rank-results}

假设写入时已将获批的变更标为 `decision`。从 `timem` 导入 `RetrievalPipeline`，设置 `policy = RetrievalPipeline(ranking="recent", prefer_stages=("decision",))`。调用 `m.search("RX17", pipeline=policy, limit=1)` 时，包含决策的片段会排在更新的建议之前。若有多条决策，优先返回来源结束时间最晚的那条。

- `Memory(pipeline=policy)` 为 `search()` 和 `recall()` 设置默认策略。单次查询传入 `pipeline=` 会替换整套策略，传入 `ranking=` 只调整基础排序。`timeline()` 和 `memories()` 保留各自的顺序。
- 重排前最多取 `min(1000, max(64, 3 * limit))` 个候选片段，排好后再按 `limit` 截取。未入选的片段无法靠调高优先级排到前面。阶段偏好作用于整个片段，引用前要核对具体发言。
- `recall()` 优先为排名靠前的证据分配摘录字数，展示时按事件时间排列。调整[排序策略](../retrieval-pipeline.md#query-options)无需重建索引。

## 回到原文核对摘录 {#check-the-excerpt-against-the-original}

概览限制为 50 个字符，文字在 `Retry…` 处截断。要知道重试时该改哪项设置，可以沿着摘录的引用回查原文。全程保持用户和 `as_of` 一致。

`Passage` → `Link(ref, part)` → `get(ref, as_of=cutoff)` → `Event`

```python
from timem import Memory

cutoff = "2025-01-07T12:00:00Z"
with Memory() as m:
    m.add("RX17 build check failed. Retry with cache disabled.",
          source="run-17", at="2025-01-07T09:00:00Z", observed_at=cutoff)

    hit, = m.search("RX17", literal=True, as_of=cutoff)
    answer = m.recall("RX17", budget=50, as_of=cutoff)
    history, = m.memories("RX17", as_of=cutoff)
    assert answer.current is None
    assert history.current.segments == (hit,)

    excerpt, = answer.passages
    assert excerpt.link == hit.link
    assert excerpt.locators == ("$.text",)
    assert answer.overview.endswith("Retry…")
    assert excerpt.truncated and "disabled" not in excerpt.text
    original = m.get(excerpt.link.ref, as_of=cutoff)
    assert original.text.endswith("cache disabled.")
    assert m.locate(hit, as_of=cutoff)["locator"] == "$.text"
    assert m.trace(hit, as_of=cutoff) == [hit]
```

`answer.passages` 中的每个 `Passage` 都包含展示的文字、对应时间、片段链接和实际展示内容的定位信息。`answer.highlights` 按概览顺序列出这些链接。`answer.sources` 则列出去重后的所有入选来源版本，即使某个片段没能放进概览，也会算在内。

拿到片段后，用 [`locate()`](../reference/types.md#trace-and-locate) 获取它在来源中的位置。`trace()` 从命中片段本身出发，沿着处理器记录的引用往回查。这里的报告没有引用其他资料，所以只返回它自己。检索时找到的相关片段不会自动成为引用。

## 哪些内容可能没显示 {#know-what-can-be-missing}

- `limit` 的取值范围是 1 到 1,000。`memories()` 返回的每段记忆最多包含 1,000 个片段，`truncated` 表示是否有片段被省略。
- `recall()` 的 `budget` 默认是 2,000 个字符，只限制 `overview` 的长度，显示的日期和分隔符也计入其中。整个 `Story` 可以大得多。采样、舍弃命中或缩短摘录都可能使它的 `truncated` 为真。
- 要判断某一条摘录是否被截短，看 `passage.truncated`。即使整个结果的 `truncated` 为假，也不能据此认定相关记录已全部找齐。

参数和返回类型见[读取 API](../reference/reading.md)。
