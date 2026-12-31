# 接入应用 {#connect-an-application}

安装 `timem-core` 发行包后，导入 `timem`。由应用管理身份、权限、上游游标和媒体文件。将已获授权的数据逐页传给限定了用户范围的 `Memory` 句柄。若使用旧版 SQLite 存储格式，请[在新数据库中重放原始数据流](releasing.md)。

```python
import json
from timem import Change, Memory, Ref, to_json

with Memory(user="reader") as m:
    page = [Change("notes", "n4", revision=7, at="2024-03-05T16:45:00Z",
                   text="Check the microphone.", topic="concert", uri="archive:notes/n4/7")]
    refs = m.ingest(page)
    assert m.ingest(page) == refs
    result = json.loads(to_json(m.recall("concert")))
    source = Ref(**result["sources"][0])
    assert m.get(source).uri == "archive:notes/n4/7"
    m.ingest([Change("notes", "n4", revision=8, deleted=True)])
    assert not m.search()
```

## 从一段对话开始 {#start-with-a-conversation}

如果只有一个授权范围，打开文件时就绑定用户。共享服务也可以为每个线程使用一个连接，每次操作都传入已验证的用户身份。

```python
from timem import Memory

with Memory() as m:
    turns = [{"role": "user", "content": "The new studio opens on Sunday."}]
    ref = m.add(turns, user_id="blue", source="turn-1")
    story = m.recall("When does the studio open?", user_id="blue", budget=350)
    assert story.sources == (ref,)
    assert not m.search("studio", user_id="green")
    assert m.get(ref, user_id="blue").data["messages"] == turns
```

在共享句柄上调用方法时，如果省略 `user_id`，就会使用默认日志。引用不会自动选择用户。用 `user=` 打开的句柄会拒绝切换用户。这些机制用于划分用户数据，宿主应用仍须验证身份。读取时按数据流过滤，无法撤回处理器已经获取的信息。面向不同受众时，请使用独立的数据库或可信的隔离策略。

## 导入带类型的条目或片段 {#ingest-typed-items-or-segments}

如果应用已经生成片段，可直接传入已获授权的一页片段。每个上游数据流只使用一种表示形式。若同一页同时包含片段和原始条目，TiMem 只为片段中的各条记录建立索引，并用匹配的原始条目还原精确的媒体时间和文件的 blob ID。

```python
from timem import Memory

def read_page(host, user, query):
    with Memory(user=user) as m:
        page = host.segments(user, page_size=50)
        m.ingest(page)
        return [(hit.text, m.locate(hit)) for hit in m.search(query)]
```

导入原始条目时，使用 `m.ingest(host.items(user), blobs=approved_bytes)`。仅在本地处理需要原始字节时，才提供从 blob ID 到字节的映射。也可以使用 `m.locate(hit)` 返回的 `blob_id`，由宿主应用检查权限后按需读取对应的二进制对象。分页导入期间保持数据库打开，每成功导入一页再推进宿主应用的游标。

`kind/subtype` 组合用作数据流名称。带类型的输入支持以下八种组合。自定义数据流仍可接收普通日志变更。

| 数据流 | 条目载荷 | 证据 |
| --- | --- | --- |
| `conversation/transcript.ambient` | `messages[]`，含 ID、时间戳和内容块 | 逐条发言，带角色和消息 ID |
| `conversation/agent.session` | 消息结构同上 | 主对话中的各轮发言，排除工具和系统消息 |
| `document/note` | 有序的 `content[]` 和可选的 `attachments[]` | 混排的文字和媒体，带内容块位置 |
| `document/doc` | 有序内容，可附标题或作者 | 参考资料的各节，长文或分节文本带字符偏移量 |
| `media/image` | 单个 `ref` 或 `files` 数组 | 描述和图片位置，若有 blob ID 也一并保留 |
| `media/audio` | 录音和可选的 `transcript` | 文本或带时间标记的发言 |
| `media/video` | 录像和可选的 `script` | 文本或带原始时间码的镜头 |
| `media/file` | 文件引用和 MIME 类型 | 提取的参考文本及其在来源中的位置 |

条目包含 `item_id`、`occurred_at`、`kind`、`subtype` 和 `payload`。媒体载荷还需将子类型填入 `media_type`。请使用包含 `blob_id` 或 `url` 的 `ref`。转写稿或视频脚本可以包含 `text`，也可以包含 `segments` 数组，其中每个对象都有 `text` 和 `time_ms: [start, end]`。优先采用已有的描述和转写稿。如果提供了原始字节，TiMem 会调用已注册的 `caption`、`transcript`、`script` 或 `file_text` 识别器，以返回的文本补齐缺失结果。UTF-8 文本文件可在本地解码。其他无法解析的内容块保持待处理状态。以这种方式传入的 blob 原始字节由宿主应用保管，TiMem 只持久化其摘要和派生的观测结果。TiMem 不会访问这些 URL。如需由 SDK 管理原件，请使用 `Change(content=...)`。

预处理好的片段包含 `segment_id`、`kind`、`subtype` 和 `entries[]`。每条记录包含 `at`、可选的 `end_at`、有序的 `content` 块、`source.item_id` 和可选的 `source.locator`。记录的时间戳可能经过取整。若需精确到毫秒的绝对时间，请通过 `{"segments": segments, "items": originals}` 传入版本匹配的片段和原始条目。两种方式都保留文件内偏移量。没有文件引用的纯文本摘录只能定位到条目 ID。要还原 blob ID，请一并提供匹配且已获授权的文件条目。每条记录在自身结束时整体可见。TiMem 会忽略整个片段的摘要，以免较早的发言泄露后续内容。

文档和文件类参考资料仍可搜索，并标记为 `[reference]`。它们不能替代个人记忆中 `current` 指向的经历，也不会自动加入历史上下文提示词。自定义处理器可以显式查阅这些资料。

**标识与变更。** 请保存返回的引用。每条消息、每条预处理记录以及其他各类原始条目都各有一个引用。在同一数据流内，所属应用、条目和来源定位信息共同标识一份来源。缺少定位信息时，片段序号和记录下标必须保持稳定。若分段方式改变，必须显式删除已停用的键。使用上游条目版本，或在导入时传入 `revision=`，两者都没有时默认为 1。请将 `observed_at=` 设为观测结果实际可用的时间，尤其要注意迟到的数据。否则，TiMem 会依次尝试该行的观测时间、更新时间和创建时间，最后使用导入时间。重试时必须传入相同的字节。对每份已移除的来源，发送 `Change(ref.stream, ref.source, revision, deleted=True)`。部分数据页中缺少某条记录不代表将其删除。

[查看一张迟到的照片如何经历三次修订](../../examples/observations.py)，比较撤回前后的历史记录。

## 日志变更约定 {#journal-change-contract}

- 传入 `Change` 对象或包含相同字段的字典。每个上游条目使用一对稳定的 `stream` 和 `source`，用户由句柄指定。每条记录都会完整替换上一版，省略的元数据会被清空。
- `revision` 必须是小于 2⁶³ 的非负整数，在同一来源内递增，允许跳号。不同账号使用不同的键。若上游没有修订号，由连接器按顺序分配，并在重试时沿用原编号。
- `at` 记录事件发生的时间。设置 `end` 时要覆盖最后一轮发言或最后一个采样点。`observed_at` 默认为整页导入的时间。如果知道该修订实际可用的时间，请显式传入。
- `ingest` 按输入顺序为每条输入返回一个引用。控制分页大小，确保内存足以容纳整页。导入成功后再推进游标。日志、导入回执和所有受影响的投影一同提交。处理器抛出异常时会全部回滚，但外部副作用无法回滚。
- 即使已有后续编辑，重放已知修订且内容相同，仍会返回该修订原来的引用。修订号升高而内容不变时，会复用本地版本。收到从未导入过的旧修订、重试内容冲突或试图覆盖本地编辑时，会引发 `Conflict`。每个键只由一个写入方维护。
- 移除来源时，显式发送删除标记。部分数据页中缺失的行不受影响。已删除的键仍被保留，之前的原件和导入回执也仍在磁盘上。若撤销授权时必须物理删除数据，请使用可单独销毁的隔离数据库，并依照应用的保留策略处置。

## 决定原始资料的存放位置 {#decide-where-the-raw-material-lives}

宿主应用可以提供稳定的 URI 和已获授权的观测结果，无需在 TiMem 中保存原始副本。也可以通过 `content=` 传入字节，按版本保存原件。使用 `m.content(ref, as_of=...)` 读取指定版本。SDK 不会自行访问任意地址。请将字节与 JSON 分开存放。`to_json` 可序列化 SDK 结果，无法编码含二进制内容的输入变更。

```python
from timem import Change, Memory

clip = Change("audio", "session-7", 1, at="2025-01-01T08:00:00Z",
              end="2025-01-01T08:01:11Z", uri="archive:session-7",
              data={"chunks": [{"speaker": "A", "seconds": 32, "text": "Turn left."}]},
              want=("transcript", "acoustic"))
with Memory(user="guide") as m:
    ref, = m.ingest([clip])
    assert m.get(ref).data["pending"] == {"acoustic": "unavailable"}
    turn = m.search("left")[0]
    assert turn.ref == ref
    assert (turn.interval[0] - turn.at).total_seconds() == 32
    assert turn.interval[0] == turn.interval[1]
```

转写稿已存在，但缺少波形，无法测量电平。`turn.at` 和 `turn.end` 覆盖整个来源。`turn.interval` 标出这句话在事件时间轴上的位置。此处只有起始时间，因此区间两端相同。若某段发言持续两秒，处理器可返回 `Finding(..., span=(32, 34))`。偏移量相对于 `event.at`，单位为秒。

同一份录制文件中的另一条轨道可以使用完全相同的 `uri`，同时保留独立的来源键。证据时间对齐时，符合条件的轨道可在 `timeline` 和 `recall` 中配对。请使用稳定且不含凭据的录制标识。每份来源各自提供时间信息，访问仍需授权。[查看可运行的示例](sequences.md)。

若宿主应用稍后才授权访问原件，请发送修订号更高的完整变更，其中包含已获授权的原始字节和已有转写稿。宿主应用负责管理身份、权限、保留期限和授权撤销。每个可独立撤销授权的范围应使用单独的数据库。分组时会使用该用户的全部已授权日志。单靠数据流过滤，无法阻止同一文件的其他使用者访问某个数据源。

## 保留每帧各自的时间 {#keep-each-frame-on-its-own-clock}

同一次拍摄中的两帧可能相隔 71 秒。为每条上游记录指定稳定的 `source`，并各自创建一条 `Change`。将可能变化的分组信息放入 `data`。已有的图片描述通过 `text` 传入，这样图片处理器就能直接建立索引，无需打开文件或重新识别。

```python
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from timem import Change, Memory

start = datetime(2025, 5, 3, 8, tzinfo=timezone.utc)

def frame(key, offset, caption):
    at = start + timedelta(seconds=offset)
    return Change("image", key, 1, at=at, observed_at=at + timedelta(seconds=2),
                  text=caption, uri=f"media:{key}", data={"group": "harbor"})

early = frame("f31", 0, "Empty pier.")
late = frame("f32", 71, "A canoe arrives.")
with Memory(user="reader") as m:
    first, second = m.ingest([early, late])
    minute = start + timedelta(minutes=1)
    assert [s.ref for s in m.search(as_of=minute)] == [first]
    assert [s.ref for s in m.search(start=minute)] == [second]

    correction = replace(late, revision=2, observed_at=start + timedelta(minutes=5),
                         text="A kayak arrives.", data={"group": "kayaks"})
    revised, = m.ingest([correction])
    assert m.search(as_of=start + timedelta(minutes=2))[0].ref == second
    assert m.search("kayak")[0].ref == revised
    assert m.get(revised).at == m.get(second).at
```

本例中，每帧的描述在拍摄两秒后可用。请按实际数据流中的可用时间设置 `observed_at`。`as_of` 限定当时已经知道的内容，`start` 则按拍摄时间筛选事件。对于持续时间较长的来源，`start` 和 `end` 按证据区间筛选。同一 `Event` 的所有处理结果都遵循相同的可见时间边界。到 `as_of` 为止，整个来源必须已经结束，且该修订必须已被观测到。`locator` 指向原件中的具体位置。即使多帧共用一个录制 URI，要单独发布或更正某一帧，也应将它作为独立来源。

发送 `deleted=True` 后，旧修订仍会保留，供历史查询使用。`get` 仍能读取旧修订。历史截止时间只用于时间过滤，无法检查权限。撤销访问权限时，请先停止为受影响的范围提供服务，隔离其日志，丢弃派生投影和缓存的回答，再用其余已获授权的原件在新数据库中重建。附件、备份和导出文件应遵循相同的保留策略。

## 返回证据 {#return-evidence}

`to_json` 将 Story 对象、时间线、搜索结果、追溯结果和指定版本的事件编码为带 UTC 时间戳的 JSON 字符串。Story 包含概览、来源引用和各次经历。模型提示词空间有限时，只发送 `story.overview`。概览的字符预算不限制完整序列化结果的长度。请保留引用，方便通过身份验证的调用方进一步查看详情。片段保留了发言的定位信息和依赖链接。先用 `m.trace(segment)` 追溯更早的证据，再用 `m.get(ref)` 打开原件。查询历史时，最初的读取和后续两次回查都应传入相同的 `as_of`。

请将 `memories()` 返回的 `story.highlights` 视为可变长度的列表。它的长度随历史记录规模呈对数增长。每个 `Link` 标识一个修订及其中的一个片段。先在返回的片段中找到对应项，再打开原件。较晚收到的待确认报告可以与最近一次已确认的经历同时可见。

```python
from timem import Memory

with Memory(user="reader") as m:
    key = {"subject": "Gallery", "name": "door"}
    confirmed = m.add(stream="sensor", data={**key, "value": "locked"})
    m.add(stream="sensor", data={**key, "value": "open", "status": "uncertain"})
    story = m.memories()[0]
    assert story.current.segments[-1].ref == confirmed
    parts = {s.link: s for ep in story.episodes for s in ep.segments}
    for link in story.highlights:
        segment = parts[link]
        print(segment.interval, segment.locator, m.get(link.ref).data["value"])
```

概览会保留开头、最新两份报告、最近一次已确认的观测和最近一次已确认的变更。[较早的链接按类型和数量分组](architecture.md)。一页历史记录最多容纳 1,000 个片段，其中包括重点摘录对应的片段。所有原件仍可通过 `recall(question)` 搜索。返回结果中的 `highlights` 标识针对该问题、在指定字符预算内选出的摘录。

用 `episode.phase` 展示一段历史何时开始（`started`）、延续（`continued`）或发生变化（`changed`）。待处理或尚不确定的经历仍然可见。如果有证据支持的经历，`story.current` 指向其中最近的一次。一个问题可能涉及多段历史，因此 `recall` 不设置 `current`。

如果启用了可选模型且模型参与了处理，`episode.interpretation` 中可能包含它的判断。有证据支持的 `same` 判断可以将相隔很久的记录归入同一次经历。`continued` 表示同一段历史中较晚发生的另一次经历。`ongoing` 保留常规的时间判断规则。模型也可能提出 `changed` 或 `uncertain`。展示结果时，请以已存储的阶段和链接指向的原件为依据。

本地 Python 工作进程可以将这些字符串直接写给宿主进程。只向调用方提供其有权读取的结果，摘要也可能包含敏感文本。解析引用前必须检查访问权限。`Ref` 仅标识一个修订，本身不授予任何权限。

运行[连接器示例](../../examples/connector.py)，查看迟到的试音记录如何改变决定、如何安全地重试旧数据页，以及移除来源后如何撤回证据。自定义解码器和读取策略见[处理器](processors.md)。

## 试用 Swift 宿主应用 {#try-a-swift-host}

安装 wheel 包后，在源码检出目录中运行工作进程，通过管道将输出传给[一个简短的 Foundation 读取程序](../../examples/Trace.swift)。

```sh
python examples/connector.py | swift examples/Trace.swift
```

工作进程输出一条 JSON 追溯记录。宿主应用解码复核结果，按用户、数据流、来源、版本**以及片段编号**匹配证据。输出指向麦克风检查的第二个本地版本。上游编辑编号为 8。这两个数字各有用途。

对于支持后台同步的应用，每个授权范围保留一个本地工作进程。按自然边界切分长对话和长录音，为每一段指定各自的起止时间。对于存放在外部的媒体，传入稳定的引用。逐页为变更建立索引，事务成功后再持久化该页的游标。若授权被撤销，先停止对外提供受影响的索引，再用其余已获授权的来源重建。

## 检索预处理好的段落 {#search-already-prepared-passages}

如果应用已经提供带日期的证据，且每份来源都有稳定的 ID、修订号和有序段落，可使用 `timem.passages.PassageIndex`。为每位所有者单独打开一个索引。每次来源快照变化时，都向 `sync` 提供完整的可见修订映射。加载器只需为新增或变化的修订返回 `Source`。只要文本、顺序、日期或来源映射发生变化，就必须更新修订号。未列出的来源会从索引中移除。搜索会返回原始序列中的位置，因此应用可以直接解析引用，无需另存一份日志或按文本匹配。

```python
from timem.passages import PassageIndex, Source

index = PassageIndex()
scope = {"note": "version-1"}
index.sync(scope, lambda key: Source("2025-02-01T12:00:00Z", ("F47K", "Board at the pier")))
hit, = index.search("f47k", allowed=scope)
assert (hit.item, hit.part) == ("note", 0)
index.sync({}, lambda key: None)
assert not index.search("f47k", allowed=scope)
```

文本搜索优先匹配原文。代码、链接和标签按完整词元匹配。找不到完整短语时，需要在同一段落中命中多条线索。每个命中的 `parts` 最多列出三个文本匹配位置，最佳位置排在首位，也可通过 `part` 直接获取。仅靠向量命中的结果没有文本位置。只有已获授权且版本仍有效的来源参与检索。重复查询可以复用未变更来源上的匹配结果。每次搜索都会核对传入的修订，并在指定范围内排序。空查询不返回结果。请通过同一个读取器串行执行搜索和快照更新。关闭索引会释放预处理的文本和缓存的匹配结果。若需写入日志、查看历史快照、跨修订追溯来源或跟踪事件演变，请使用 `Memory`。

将较长的原文切成多个窗口时，设置 `Source(..., raw=True)`。若原文和经过复核的解读同时可用，请为两者分配不同的来源 ID。按原文匹配时，日期相同则优先采用经过复核的解读。词法搜索会检查入选原文的每个窗口，查找共同线索，每份原文最多为八个命中窗口评分。切换来源的处理模式时必须更新修订号。对于大型快照，读取器会在内存中保留可随时丢弃的文本块。每块按检索顺序覆盖 128 份来源，只有每份总长不超过 256 个字符的短原文才会复制到块中。只有请求覆盖块内所有已复制的修订时，才能用该块排除来源。长原文和解读会逐一检查。范围较窄或版本过期的请求只检查获准访问的来源。所有匹配、词项得分和证据位置都要在各自的来源内验证。更新会替换受影响的块，关闭读取器会释放它们。磁盘上不会额外存储文本。

若两个视图代表同一份来源，请向 `recall` 传入 `groups={view_id: source_id}`。没有映射的视图保留自己的 ID。映射只影响授权范围内的排序。每种检索方法对每份来源最多计一票，重复项不占用排名位置。返回的 `item` 标识最佳文本视图。如果没有文本命中，则标识最佳向量视图。另一视图的向量可以为排序提供支持，同时避免引用错位。

要使用混合召回，请接入 `timem.vectors.VectorCollection`，底层存储由宿主应用提供。TiMem 负责核对修订、移除数据、选择候选、排列段落和执行倒数排名融合。存储端负责持久化、编码和向量运算。宿主应用可以沿用已有的向量存储。每个目录只允许一个写入方持有租约。所有者、模型或段落格式不同，就应使用独立的目录。宿主应用在交付证据前必须再次核验权限和原件版本。

对于长短不一的文档集合，`sync(..., batch_size=2048,
max_chunks=1024)` 会将短文档合并到较大的批次中发布。每批同时遵守两项上限，唯一的例外是单篇较长的文档会保持完整。设置分块数量上限后，加载器每次最多接收 64 个有变化的键。未设置时，加载和发布仍都使用 `batch_size`。追加数据时，收到后端确认后才发布新指纹。替换或撤回时，仍先让旧指纹失效。

使用 `collection.needs_sync(revisions)` 检测变更、撤回和未完成的清理工作。后端写入中断且仍待清理时，会通过 `needs_recovery` 标明需要恢复，并且 `items` 只列出已发布的 ID。即使没有新文档到达，下一次 `sync` 也必须完成清理。未变更的来源仍可搜索。

编码器离线时，使用完整的授权快照调用 `collection.prune(revisions, reconcile=check)`。若快照已变更，检查函数必须抛出异常。清理会撤回权限已撤销、已被替代或已失去对应来源的向量，无需加载文档或生成嵌入。新增和变更的文档留待 `sync` 处理。返回值统计实际移除和保留的向量数量，`updated` 为零。若 `sync` 期间加载输入失败，也会在重新验证后触发这项清理，再将加载错误传给调用方。

默认情况下，`recall` 对日期、混合型问题和首字母缩略词都采用混合搜索。单独的代码或标签即使周围有标点，也会按标识符精确匹配。缺少有效线索的查询只匹配原文。若只需匹配原文，请使用 `exact=True`。每个索引同一时间只能处理一个向量请求。首次向量请求有 3.5 秒的启动时间，后续请求的时限为 0.8 秒。可用以秒为单位的 `timeout` 覆盖任一时限。文本搜索与向量请求并行执行。若向量请求超时，在该请求结束前，后续搜索只使用授权范围内的文本。迟到的结果会被丢弃。由于无法强行停止已经开始的操作，后端必须自行设置 I/O 超时。

若向量查询引发 `OSError`（含 `TimeoutError`）、`RuntimeError` 或 `ValueError`，召回会返回授权范围内的文本结果，日志中只记录异常类型。访问遭拒时，请使用 `PermissionError`。在时限内收到的拒绝访问异常，以及文本搜索中的错误，都会传给调用方。即使向量后端也会检查权限，调用 `recall` 前仍须落实访问控制。

### 按任务选择证据 {#select-evidence-by-task}

将 `timem.evidence` 中的 `EvidencePolicy` 传给 `PassageIndex.recall`，即可先排序再截断。读取器无需宿主 SDK 或模型即可运行。`context_type` 用于选择会话（session）、项目（project）、决策（decision）、人物（person）、事件（event）、知识（knowledge）、偏好（preference）或原始证据（original）。`intent` 用于选择继续（continue）、回顾（review）、研究（research）或核实（verify）。两者都默认为 auto，可以分别指定。调用方应通过已授权的修订映射筛选来源。一份来源可以具有多个 `context_types`。它们只描述证据，不授予访问权限。

请提供与原始段落一一对应的 `turns`。无法定位的文本使用 None，重叠窗口沿用同一个 Turn.id。偏移量和 Hit.span 分别相对于原始发言和所选段落，均按 Unicode 码点计数，不按字节计数。Hit.parts 的首项为选中的段落，还可能包含同一修订内起佐证作用的其他段落。Hit.copies 列出内容等价且允许访问的来源 ID，不能用它们替代引用位置。继续会话时，可能会带上附近一条未包含查询线索的回答。交付前，调用方必须核验所有引用。诊断追踪默认关闭，启用后可能包含摘录，应按输入数据的保护标准处理。

`Hit.ranges` 的每一项都是 (position, start, end) 三元组。在 `max_chars` 限制内，只能交付这些区间中的内容。字符上限可设为 256 至 16000，默认 4000。仅由向量命中的位置指向一个向量分块。若向量分块与文本分段不同，请按分块顺序提供 `Source.vector_lengths`。若 `Hit.paired` 为真，必须同时查看两条原始发言才能确认匹配。继续会话时，完整主题匹配不限制词序，也可以跨越一条提问及其紧随的回答。字符预算会为两段必需的内容保留空间。

主题关键词混合汉字和拉丁字母单词时，两种文字的交界处可以有空格，也可以没有。例如，“草原 UV”和“草原UV”都能匹配“草原UV怎么防护”，但都不匹配“草原 SUV”或“草原 /UV/log”。若未按完整短语命中，所有词都必须出现在同一段落的 180 个码点范围内。继续会话时，也可以分布在一条被引用的提问及其紧随的回答中。仅有标题匹配时，不能挤掉匹配的对话。向量得分可以影响这些结果的排序，却不能补上缺失的词。继续会话时，优先选择体现对话进展的证据，其次才是查询请求或单条提示词中列出的报告章节要求。截断前，系统会将开头重复的结果间隔排列，同时保留不同的回复，不将其视为副本。继续会话时，多个结果共用有限的证据预算，未用完的空间顺延给后续结果。若一处匹配分布在两段内容中，只要空间允许，就会同时保留两处定位依据。

选择器仅使用一组有限的中英文词法规则。仅凭一句未指定主题的“继续”，它无法推断主题，也无法判定某段文字是否回答了问题。要精确查找标识符，请使用原文匹配接口。

```python
from timem.evidence import EvidencePolicy
from timem.passages import PassageIndex, Source, Turn

index = PassageIndex()
scope = {"workshop": "r1"}
source = Source(
    "2025-02-12T10:00:00Z",
    ("How should we set up the kiln?", "We finished the vent. Next step is a firing test."),
    raw=True,
    turns=(Turn("m1", "user"), Turn("m2", "assistant")),
    context_types=frozenset({"session", "project"}),
)
index.sync(scope, lambda item: source)
hits = index.recall(
    "kiln", allowed=scope, versions={"workshop": 1}, limit=4,
    policy=EvidencePolicy(context_type="session", intent="continue", max_chars=800),
)
assert hits[0].parts == (0, 1)
index.close()
```
