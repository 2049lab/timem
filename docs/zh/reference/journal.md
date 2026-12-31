---
description: 在 timem-core 0.9.0 中打开日志、管理本地版本并按顺序导入变更。
---

# 写入与修订

在 `timem-core` 0.9.0 中，`(user, stream, source)` 唯一标识一份来源。[`Ref`](./types.md#identity) 还包含本地版本号 `version`。请保存每次写入返回的引用，更正时需要传入当前版本的引用。

## Memory {#memory}

```text
Memory(path=":memory:", *, user=None, streams=(), rebuild=False,
       similarity=None, recognizers=None, model=None, pipeline=None)
```

| 参数 | 作用 |
| --- | --- |
| `path` | 字符串或 `pathlib.Path`。默认创建临时 SQLite 日志。要在关闭后重新打开，请指定文件路径。 |
| `user` | 将实例绑定到一个用户。未绑定的实例默认使用 `"default"`，也可在调用时指定 `user_id`。 |
| `streams` | 由 [`Stream` 定义（英文）](../../processors.md)组成的可迭代对象，流名必须唯一。内置输入格式无需配置。 |
| `rebuild` | 按传入的策略为指定用户重新计算派生数据。处理器可能再次运行。 |
| `similarity` | 可选的[查询评分函数（英文）](../../processors.md#score-visible-passages-at-query-time)，供 `recall` 和带查询条件的 `memories` 使用。 |
| `recognizers` | 从识别结果名称到 [`Recognizer` 实例（英文）](../../media.md)的映射。 |
| `pipeline` | `search` 和 `recall` 默认使用的 [`RetrievalPipeline`](./types.md#retrieval-pipeline)。可在单次调用时替换。 |
| `model` | 可选的 [`Model`（英文）](../../models.md)，用于在写入时解读内容和生成图注。 |

使用 `with Memory(...) as journal` 管理实例，或手动调用 `journal.close()`。内存日志关闭后，数据随即丢失。每个线程应使用独立的实例。

`Ref` 不能用来切换用户。如果实例未绑定用户，同一用户的每次操作都应传入相同且已通过身份验证的 `user_id`。在已绑定的实例上指定其他用户，或传入属于其他用户的 `Ref`，都会引发 `PermissionError`。宿主应用负责身份验证和数据库访问控制。

重新打开文件时，应沿用相同的数据流策略和模型版本。配置不一致会引发 `Conflict`。如果只需查看先前保存的判断结果，数据流策略一致时可以省略模型。要更换处理器，请递增 `Stream.version`，并在重新打开时显式设置 `rebuild=True`。详见[变更策略（英文）](../../processors.md#change-a-policy)。

## 导入和导出配置 {#configuration}

```text
Memory.from_config(config, path=":memory:", *, user=None, rebuild=False) -> Memory
to_config() -> dict[str, Any]
```

`Memory.from_config` 接受映射或 JSON 字符串。下表中的两个顶层字段都可以省略。数据库路径、用户和是否重建分别通过 `path`、`user` 和 `rebuild` 指定。从文件加载时，请先读取文件内容，再把 JSON 字符串传给 `config`。

| 字段 | 取值 |
| --- | --- |
| `streams` | 数据流定义列表。每项必填 `name`，可选填 `kind`、`rules` 和字符串类型的 `version`。`rules` 由按顺序排列的 `[prefix, stage]` 对组成。 |
| `pipeline` | [检索策略](./types.md#retrieval-pipeline)的配置映射，支持 `recall`、`ranking` 和 `prefer_stages`，均为可选项。 |

配置项未知或 JSON 中出现重复键时，会引发 `ValueError`。参见[可直接运行的配置示例](./index.md)。

`journal.to_config()` 返回数据流定义和检索配置，其中不包含日志内容、用户或存储路径。需要 JSON 字符串时，使用 `json.dumps(journal.to_config())`。导出结果可能包含输入时省略的内置默认值。

如果数据流使用了自定义处理器或上述字段以外的设置，导出时会引发 `ValueError`。模型、识别器、相似度回调和 Python 检索回调也会触发此异常。请在应用代码中管理这些设置。单独加载或导出一条数据流时，使用 `Stream.from_config(mapping)` 或 `stream.to_config()`。

## add {#add}

```text
add(text="", *, messages=None, user_id=None, stream=None, source=None,
    at=None, end=None, observed_at=None, topic=None, uri=None,
    data=None, content=None, want=()) -> Ref
```

| 输入 | 用法 |
| --- | --- |
| `text`、`messages` | 字符串默认写入 `"notes"` 流。单条消息对象或非空的对话列表默认写入 `"chat"` 流。请通过第一个位置参数或 `messages=` 传入消息，避免重复传入。 |
| `stream`、`source` | 指定数据流或稳定的来源标识。省略 `source` 时，每次调用都会生成新的标识。 |
| `at`、`end` | 事件的起止时间。首次写入时，`at` 默认为 `observed_at`，`end` 默认为 `at`。 |
| `observed_at` | 获知该版本的时间，默认为当前时间。 |
| `topic`、`data` | 分别为可选的分组标签和键为字符串的 JSON 对象。参见[内置输入格式（英文）](../../processors.md#built-in-input-shapes)。 |
| `uri`、`content` | `uri` 由宿主应用解析，TiMem 不会访问该地址。`content` 中的原始字节随版本保存。两者可以同时提供。 |
| `want` | 识别结果名称组成的可迭代对象，例如 `("transcript",)`。空元组表示采用数据流的默认设置。 |

时间参数接受带时区的 `datetime` 对象，也接受注明时区偏移量或以 `Z` 结尾的 ISO 格式字符串。返回的时间统一使用 UTC。时间戳缺少时区信息或 `end < at` 时会引发 `ValueError`。

本地版本号从 1 开始。使用相同标识重复写入当前版本的内容时，返回已有的 `Ref`。重试时可以省略 `at`，沿用原来的开始时间。如果事件持续一段时间，仍需再次传入 `end`。只更改 `observed_at` 不会产生新版本。用同一标识写入不同内容会引发 `Conflict`。

## update 和 delete {#update-and-delete}

```text
update(ref, *, user_id=None, observed_at=None, **changes) -> Ref
delete(ref, *, user_id=None, observed_at=None) -> Ref
```

两种操作都需要当前未删除版本的 `Ref`。来源不存在、引用过期或来源已删除，都会引发 `Conflict`，它是 `ValueError` 的子类。若新版本的 `observed_at` 早于前一版本，则引发 `ValueError`。

```python
from timem import Memory

with Memory(user="ops") as journal:
    first = journal.add("Gateway timeout 30 s", source="cfg-7")
    assert journal.add("Gateway timeout 30 s", source="cfg-7") == first

    fixed = journal.update(first, text="Gateway timeout 45 s")
    assert journal.update(fixed, text="Gateway timeout 45 s") == fixed

    removed = journal.delete(fixed)
    assert journal.get(removed).deleted
    assert journal.search("timeout") == []
    assert [e.ref.version for e in journal.versions(first)] == [1, 2, 3]
```

`update` 支持修改 `at`、`end`、`text`、`messages`、`topic`、`uri`、`data`、`content` 和 `want`。

- 只调整 `at` 时，事件时长不变。传入 `data` 会替换整个对象。
- `messages` 会替换全部对话，不能与 `text` 或 `data` 同时传入。只用 `text` 替换对话时，新版本会移除原有的对话轮次。
- 更改 `uri` 或传入新的 `content` 时，TiMem 会将其视为一份新输入。需要保留的文本、元数据和字节都要重新提供。
- 如果输入及其处理结果均未变化，沿用当前引用。

`delete` 会追加一条删除记录并保留来源标识。[历史版本](./reading.md#get-versions-and-content)和已存储的字节仍可读取。如需彻底擦除，请在数据库层面制定数据保留和销毁方案。

## ingest {#ingest}

```text
ingest(changes, *, user_id=None, revision=None, observed_at=None,
       blobs=None) -> list[Ref]
```

可以传入一条 [`Change`](./types.md#change)、字段相同的映射，或由这两类对象组成的可迭代对象。除删除操作外，每条变更都要提供包含 `at` 的完整快照。省略的元数据会被清空。请在每条 `Change` 上指定 `revision` 和 `observed_at`。

```python
from timem import Change, Memory

at = "2025-04-10T08:00:00Z"
page = [
    Change("notes", "cfg-7", 40, at=at, text="Gateway timeout 30 s"),
    Change("notes", "cfg-7", 42, at=at, text="Gateway timeout 30 s"),
    Change("notes", "cfg-7", 43, at=at, text="Gateway timeout 45 s"),
]

with Memory(user="ops") as journal:
    refs = journal.ingest(page)
    assert [ref.version for ref in refs] == [1, 1, 2]
    assert journal.ingest(page[0]) == [refs[0]]
    journal.ingest(Change("notes", "cfg-7", 44, deleted=True))
```

上游用 `revision` 分别为每份来源的变更排序，编号可以不连续。若内容未变，较大的 `revision` 仍可对应相同的本地 `version`。重放已导入的修订时，只要输入相同，即使之后已有更新，也会返回首次导入时的引用。

重试同一修订时内容不同、补交此前未导入的旧修订，或尝试用上游变更覆盖本地编辑，都会引发 `Conflict`。删除时需要显式发送删除记录。仅从导入列表中省略一条记录不会删除它。

导入[带类型的条目或片段（英文）](../../integrations.md#ingest-typed-items-or-segments)时，在调用中传入的 `revision` 和 `observed_at` 会覆盖上游元数据。`blobs` 将已获授权的二进制对象 ID 映射到供处理器使用的字节。一条输入可能生成多条变更。返回列表按顺序为每条标准化后的变更提供一个 `Ref`。

每页数据在同一事务中提交。提交成功后再推进上游游标。处理器失败时，日志写入会回滚，外部操作已经产生的影响仍会保留。请控制每页的数据量，确保内存足够。

[日志源码](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/memory.py) · [输入标准化源码](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/inputs.py)
