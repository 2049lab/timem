# 定义数据流的处理规则 {#teach-a-stream}

一条数据流对应一类有特定格式、产生节奏和解读方式的材料。可以选择内置类型、添加按字面匹配的阶段规则，或提供可调用对象。不同数据流可以共用同一种类型。

运行 `python -m pip install timem-core` 安装。下面的数据流会在消息到达时标记构建失败。这样，一次查询可以优先返回失败记录，另一次查询则显示最新进展。

```python
from timem import Memory, RetrievalPipeline, Stream

builds = Stream("builds", "chat", rules=(("Failed:", "failure"),))
failures = RetrievalPipeline(prefer_stages=("failure",))
with Memory(streams=[builds]) as m:
    error = m.add(["Failed: RX17 timeout"], stream="builds", at="2025-01-02T12:00:00Z")
    retry = m.add(["Retrying RX17"], stream="builds", at="2025-01-02T12:01:00Z")
    assert m.search("RX17", limit=1)[0].ref == retry
    hit, = m.search("RX17", pipeline=failures, limit=1)
    assert hit.ref == error and hit.points[0].stage == "failure"
```

可复用的设置和 Python 回调见[查询选项](retrieval-pipeline.md)。

## 内置输入格式 {#built-in-input-shapes}

未显式定义时，数据流名称也用作类型。`m.add("a note")` 默认写入类型为 `text` 的 `notes` 流。`m.add(messages=["First turn", "Second turn"])` 默认写入 `chat` 流。输入还可以包含 `uri`、`topic`、`data` 中的 JSON 对象以及事件的时间信息。

| 类型 | `data` 中的结构化输入 | 结果 |
| --- | --- | --- |
| `text` | 通过顶层文本参数传入 | 原文 |
| `chat`、`ai` | `messages` 数组，元素为字符串或发言记录 | 按主题或对话轮次分组的有序证据点 |
| `audio`、`transcript`、`video` | `chunks`，可带 `start` 和 `end`，或 `seconds` | 每条带时间码的发言生成独立片段，含说话人和原始证据点 |
| 任意类型 | `subtitles`、`segments`、`annotations`、`ocr` | 可检索的证据，保留传入的时间码和状态 |
| `audio`、`transcript`、`video` | 未提供分块时传入 `transcript` 字符串 | 传入的转写文本 |
| `image`、`video` | `caption` 字符串 | 传入的图像描述 |
| `document` | `sections` 数组，元素为字符串或发言记录 | 按章节顺序排列的证据点 |
| `sensor` | 标量采样 `samples` 或三轴数据 `xyz`，可选 `hz`、`window`、`threshold` | 采样统计、相邻采样差值或测得的窗口间变化 |
| `activity`、`event` | `name` 字符串 | 传入的事件名称 |
| 无可用结果 | 原始载荷和可选的 URI | 可定位的 `pending` 片段 |

### 从一次观测到持续变化的记忆 {#from-an-observation-to-a-changing-memory}

可以用 `Stream(..., want=...)` 为每条输入指定需要识别的字段。单次写入时传入非空的识别请求会覆盖这一默认设置。每个[识别器](media.md)按声明的顺序接收输入。下例解析一种格式已知的仪表日志。传入的各行都没有主题标签。另一台设备可以直接提供同类读数。

```python
from timem import Memory, Recognizer, Stream

def instrument(line):
    value, unit = line.split()
    return [{"subject": "tank", "name": "depth", "value": int(value), "unit": unit}]

models = {"observations": Recognizer("depth-1", instrument, requires=("text",))}
with Memory(streams=[Stream("meter", want=("observations",))], recognizers=models) as m:
    m.add("23 cm", stream="meter", at="2025-04-01T10:00:00Z")
    reading = m.add("26 cm", stream="meter", at="2025-04-02T10:00:00Z")
    m.add(stream="sensor", at="2025-04-03T10:00:00Z",
          data={"subject": "tank", "name": "depth", "value": 60,
                "unit": "cm", "status": "uncertain"})

    history = m.memories("tank depth")[0]
    assert [e.phase for e in history.episodes] == ["started", "changed", "uncertain"]
    assert history.current.segments[0].ref == reading
```

所有类型都接受列表形式的 `data["observations"]`。每个读数包含非空的 `name`、标量 `value`，还可以包含 `subject`、`unit`、`locator` 和 `status`。`event`、`activity` 和 `sensor` 类型也允许直接传入单个读数。在同一用户下，对象、名称和单位组成精确匹配的键。跟踪不同对象时，请用 `subject` 区分。单位不同的读数分开处理。显示值只要不同就算作变化，必要时请在上游过滤噪声并统一单位。原始日志行和从中提取的读数可以是同一来源下可独立检索的两个片段。

对声明的输入执行可复用的处理时，用识别器。需要结合更早的事件作判断时，用能访问 `ctx` 的处理器。

### 对话与附件 {#conversations-and-attachments}

可以向 `add` 传入字符串列表、消息列表或单个 `{"role": "user", "content": "Ready?"}` 对象。SDK 将各条发言保存在 `event.data["messages"]` 中。其他来源字段可以通过 `data` 传入。修改对话时调用 `m.update(ref, messages=new_turns)`，会替换所有发言并保留这些附加字段。自定义数据流未配置类型且没有顶层文本时，也能识别消息列表。

```python
from timem import Memory

turns = [
    {"role": "user", "content": [
        {"type": "text", "text": "Is this glaze dry?"},
        {"type": "image_url", "image_url": {"url": "file:tile.jpg"}},
    ]},
    {"role": "assistant", "content": "Check the edge first."},
    {"role": "user", "content": "What time does the studio open?"},
]
with Memory() as m:
    ref = m.add(turns, stream="workshop")
    first, = m.search("glaze")
    assert first.points[0].locator == "$.messages[0].content[0].text"
    assert first.points[1].text == "assistant: Check the edge first."
    assert m.search("studio")[0].part != first.part
    attachment = next(s for s in m.search() if s.status == "pending")
    assert attachment.locator == "$.messages[0].content[1]"
    assert m.get(ref).data["messages"] == turns
```

- 每条发言接受 `text` 或 `content`，可选 `speaker` 或 `role`，也可附带 `topic` 和 `stage`。同一来源中，显式标注的主题用于对发言分组。未标主题的发言继承事件主题。两处都没有主题时，`user` 或 `client` 的发言开启一个新片段。未标主题的 `assistant` 和 `tool` 回复跟随该条发言，并在有主题时沿用它的主题。纯字符串保留原始下标。
- 内容数组可以混用字符串和对象。类型为 `text`、`input_text`、`output_text` 或未指定类型的文本部分会成为可检索的证据点。其余各部分分别生成一个待处理片段。通过定位信息和来源引用可取回原始载荷。
- 判断阶段时优先采用显式标注，然后按声明顺序检查不区分大小写的前缀规则，最后检查[内置线索](../../src/timem/processors.py)和问号。未匹配的发言标为 `unknown`。预览包含每个阶段的首个和最新证据点。搜索覆盖所有证据点的文本。
- 以 `$.` 开头的定位符指向原始数据字段，`$.text` 专指顶层文本。自定义定位符可以按需采用页码、帧号或偏移量。用来源引用读取定位符对应的版本。定位符中只有时间码时，不会据此设置证据区间。

对于媒体输入，顶层文本会被视为已有的内容描述。尚未解读内容时，只传入 URI 和元数据。文件保留在原来的位置。外部文件的内容可能变化，仅保存引用无法保留当时的内容。

## 编写处理器 {#write-a-processor}

处理器是一个可调用对象，接收 `Event` 和一个仅在本次调用中有效的 `Context`，返回单个 `Finding` 或可迭代对象。返回空的可迭代对象时，输入保留为待处理状态。用 `ctx.default()` 获取内置处理结果，用 `ctx.guide` 读取可选的指令字符串。只有你编写的代码或[配置好的模型](models.md)会解读这些指令。

```python
from dataclasses import replace
from timem import Memory, Stream

def index_pages(event, ctx):
    for segment in ctx.default():
        yield replace(segment, topic=event.data.get("collection", event.topic))

catalog = Stream("catalog", "document", processor=index_pages)
with Memory(streams=[catalog]) as m:
    m.add(stream="catalog", data={"collection": "prints", "sections": ["Ink", "Paper"]})
    assert len(m.recall(topic="prints").sources) == 1
```

用 `m.recall(topic="prints")` 精确选择该主题下的记录。`m.recall(question)` 的位置参数始终表示文本查询，即使问题与主题名称相同也如此。结合两者就能在指定主题内查找证据，例如 `m.recall("ink", topic="prints")`。

### 定位来源中的证据 {#locate-evidence-within-a-source}

为处理结果指定 `span`，用相对来源起点的秒数表示证据区间。如果只标记一个时刻，两个偏移量取相同值。下例中，仪表在第 3 秒记录到阀门开启。整段记录可见后，读取方就能在日志中找到这一时刻。

```python
from datetime import datetime, timedelta, timezone
from timem import Finding, Memory, Stream

def marker(event, ctx):
    t = event.data["seconds"]
    return Finding(event.data["label"], locator="$.label", span=(t, t))

start = datetime(2025, 4, 1, tzinfo=timezone.utc)
tick = start + timedelta(seconds=3)
end = start + timedelta(seconds=10)
with Memory(streams=[Stream("meter", processor=marker)]) as m:
    m.add(stream="meter", at=start, end=end, observed_at=end,
          data={"seconds": 3, "label": "Valve opened"})
    hit, = m.search("valve", start=tick, end=tick)
    assert hit.interval == (tick, tick)
    assert (hit.at, hit.end) == (start, end)
    assert not m.search("valve", as_of=tick)
```

`Finding.span` 接受两个按起止顺序排列的有限非负数。TiMem 将来源时长范围内的区间换算为 UTC 时间，写入 `Segment.interval`。若未提供区间，或区间超出来源时长，默认使用整份来源的时间范围。查询条件 `start` 和 `end` 选取与查询窗口相交的证据区间，两个端点都算在内。要在 `as_of` 时刻可见，来源必须已经结束，该修订的观测时间也必须已到。详见[带时间码的媒体](sequences.md)和[快照规则](architecture.md)。

重放依赖、重建索引或还原历史时，处理器可能再次运行。请保证相同输入产生相同结果。将开销大的识别工作放进[识别器](media.md)，以便重放时复用已保存的结果。若结果稍后才到，请用上游的完整载荷更新来源，并将 `observed_at` 设为结果可用的时间。

## 只读取必要的上下文 {#read-only-useful-context}

| 表达式 | 读取范围 |
| --- | --- |
| `ctx.history()` | 当前流中更早的片段 |
| `ctx.history("bench", limit=1)` | `bench` 流中符合条件的最新片段 |
| `ctx.history(("crew", "bench"), topic=event.topic)` | 同时读取两条流，若提供主题则按主题精确筛选 |
| `ctx.history("*", within=timedelta(minutes=5))` | 在更短的时间窗口内读取所有获准访问的流 |
| `ctx.recall("glaze", streams="notes")` | 对较早的笔记进行检索，按相关性返回命中 |

设置 `Stream(read=("crew", "bench"))` 后，可以读取这两条流以及当前流。默认只允许读取当前流。`read=("*",)` 明确允许读取该用户的所有流。指定无权访问的流会抛出 `PermissionError`。一次处理过程中，所有调用合计最多查询 8 次，返回的线索总数受 `Stream.limit` 限制（默认 8 条，最多 64 条）。将上限设为零可禁用历史读取。默认回看一天。

两个方法都返回不可变的线索，共用读取策略、时间窗口、调用次数和线索数量上限。`ctx.history()` 按时间从新到旧排列线索。`ctx.recall(question)` 对本地证据排序，可以沿共享线索和引用追溯最多两步。它不会调用应用的 `similarity` 回调。

每条线索包含片段链接、来源的起止时间、主题、状态和片段文本的前 512 个字符，不含原始载荷。使用线索前请先按状态筛选。即使某个处理结果的证据区间较早，也只有在当前输入开始**之前**就已结束的来源才符合条件。最早参与生成结果的事件也必须在请求的时间窗口内开始。读取方必须有权访问上游处理器查询过的每条流，即使某次查询没有命中。上游若曾无限制地查询所有流，下游也必须拥有同样的访问权限。

仅在需要时读取历史。[项目示例](../../examples/story.py)先从聊天中找到需求，才发起第二次查询来查找测试。[惯性测量单元（IMU）示例](../../examples/imu.py)根据信号统计结果判断是否需要查询出行记录。处理器返回后，上下文即失效。

### 只引用处理结果实际使用的证据 {#cite-only-the-evidence-a-finding-uses}

```python
from datetime import datetime, timedelta, timezone
from timem import Finding, Memory, Stream

def inspect(event, ctx):
    matches = ctx.recall("glaze", streams="notes", limit=3)
    for hit in matches:
        if hit.status == "ready" and "still wet" in hit.text:
            return Finding("Wait before packing.", citations=(hit.link,))
    return Finding("Check the tile.", citations=())

review = Stream("review", processor=inspect, read=("notes",))
t = datetime(2025, 1, 1, tzinfo=timezone.utc)
with Memory(streams=[review]) as m:
    wet = m.add("Blue glaze still wet.", at=t)
    m.add("Glaze recipe filed.", at=t + timedelta(minutes=1))
    m.add("Pack the tile?", stream="review", at=t + timedelta(minutes=2))
    decision = m.search(stream="review")[0]
    assert decision.text == "Wait before packing."
    assert [s.ref for s in m.trace(decision)[1:]] == [wet]
    m.update(wet, text="Blue glaze is dry.")
    revised = m.search(stream="review")[0]
    assert revised.text == "Check the tile."
    assert revised.basis == ()
```

省略 `citations` 时，会关联本次调用读取的所有线索。传入由线索的 `.link` 值组成的元组，可以选择用作依据的证据。传入 `()` 表示不引用任何线索。引用处理器未读取的链接会抛出 `ValueError`，并回滚本次写入。每个处理结果都保留自己的直接来源。即使只引用一条线索，权限、回看范围和重新计算的范围仍由全部读取记录决定。

## 查询时为可见文本片段打分 {#score-visible-passages-at-query-time}

传入 `Memory(similarity=compare)`，可以为 SDK 的本地排序增加一项评分依据。下例用字符相似度处理拼写有误的版画技法名称。一份草稿里也出现了同样的拼写错误，主题筛选会在评分前排除这份草稿。

```python
from difflib import SequenceMatcher
from timem import Memory

def compare(query, passages):
    assert set(passages) == {"lithograph", "woodcut"}
    return [SequenceMatcher(None, query, text).ratio() for text in passages]

with Memory(similarity=compare) as m:
    target = m.add("lithograph", topic="prints")
    m.add("woodcut", topic="prints")
    m.add("lithgraph", topic="drafts")
    story = m.recall("lithgraph", topic="prints", limit=1)
    assert story.sources == (target,)
```

默认情况下，查询文本含有非空白字符且存在可见候选项时，`m.recall(question)` 和 `m.memories(question)` 会调用该回调。向 `m.recall` 传入 `pipeline=RetrievalPipeline(recall="text")` 可以在本次读取中跳过相似度评分。日志的 `search` 始终按词法匹配。

回调接收问题和一个候选文本元组，这些文本已经过用户、数据流、主题和时间筛选。请按原顺序为每个片段返回一个有限分数，分数越高表示越相近。无法评分的片段返回 `None`。评分逻辑应独立运行。在此函数内再次调用 `Memory` 会抛出 `RuntimeError`。

回调看到的文本数量可能超过最终结果的 `limit`。评分只覆盖有限的候选集，无法找回候选集之外的片段。若函数将文本发送到外部服务，该服务会同时收到问题和候选片段。请选择有权接收这些数据的服务商。SDK 在导入、重放或执行 `ctx.recall()` 时不会调用此函数。使用本地编码器的示例见 [BGE 指南](bge.md)。

## 修改策略 {#change-a-policy}

每次重新打开用户数据库时，请传入相同的数据流定义。TiMem 会检查配置签名，但不会序列化可调用对象本身，也不会计算它的哈希值。修改处理器后请递增 `Stream.version`。[识别器](media.md)使用自己的版本号管理缓存。用 `Memory(path, streams=updated_streams, rebuild=True)` 重新打开数据库，可以通过一次原子操作替换该用户的派生数据及依赖关系。签名不同的其他实例将拒绝后续操作。重建会按新规则重新解释过往证据，包括历史快照中的证据。
