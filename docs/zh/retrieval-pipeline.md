# 选择优先返回的结果 {#choose-what-comes-back-first}

## 五分钟实验 {#a-five-minute-experiment}

用 `database` 查两次。第一次返回最新消息，第二次优先返回已确认的选择，即使之后还有新建议。

阶段是给一条消息加的标签。本例用 `Stream.rules` 按前缀打标签，`Approved:` 标为 `decision`（已决定），`Suggested:` 标为 `open`（待讨论）。标签名称和含义由你定义。示例使用 Python 3.9 及以上版本和内存中的 SQLite。

```sh
python -m pip install timem-core
```

```python
from timem import Memory, RetrievalPipeline, Stream

rules = (("Approved:", "decision"), ("Suggested:", "open"))
chat = Stream("chat", "chat", rules=rules)
decisions = RetrievalPipeline(ranking="recent", prefer_stages=("decision",))

with Memory(streams=[chat]) as m:
    choice = m.add(["Approved: use PostgreSQL for the database."],
                   at="2025-01-02T12:00:00Z")
    idea = m.add(["Suggested: try MySQL for the database."],
                 at="2025-01-03T12:00:00Z")
    assert m.search("database", limit=1)[0].ref == idea
    assert m.search("database", pipeline=decisions, limit=1)[0].ref == choice
```

第一次排在前面的是 MySQL 建议。加上 `prefer_stages=("decision",)` 后，已确认的 PostgreSQL 记录排在前面。这里的偏好只对传入 `pipeline=decisions` 的那次查询生效。它改变命中顺序，其他阶段仍可返回。

## 在仓库中比较不同设置 {#compare-settings-in-the-repository}

[示例脚本](../../examples/coding_memory.py)用三条数据库选型消息对比四种设置，按中文前缀标注阶段。请在仓库根目录运行以下命令。

```sh
python examples/coding_memory.py
python examples/coding_memory.py --export > ranking.json
python examples/coding_memory.py --config ranking.json
```

| 运行方式 | 首条命中 | 变化 |
| --- | --- | --- |
| 最近优先 | 1 月 3 日 · MySQL | 未能识别最新消息的阶段。 |
| 加入规则 | 1 月 3 日 · MySQL | 前缀“建议：”将建议标为 `open`。 |
| 调整排序 | 1 月 2 日 · PostgreSQL | 前缀“拍板：”标记决策。多条决策中，最近的排在最前。 |
| 回看 1 月 1 日 | 1 月 1 日 · SQLite | 截至当天，后面的两条消息都还未知。 |

编辑 `ranking.json`，将 `"prefer_stages": ["decision"]` 中的值改为 `["open"]`，再次运行最后一条命令。第三行现在会显示 MySQL。省略 `--config` 即可恢复原始示例。如需回查历史，请在导入时同时提供 `at` 和 `observed_at`。否则日志会将导入时刻视为首次获知该消息的时间。

## 复用设置 {#reuse-the-same-settings}

向 `Memory.from_config` 传入 Python 映射或 JSON 字符串。TOML 解析器也能提供相同的映射。若配置来自文件，请先解码再传入其内容。

```python
import json
from timem import Memory, RetrievalPipeline

settings = {
    "streams": [{"name": "chat", "kind": "chat",
                 "rules": [["Approved:", "decision"], ["Suggested:", "open"]]}],
    "pipeline": {"ranking": "recent", "prefer_stages": ["decision"]},
}
with Memory.from_config(settings) as m:
    approved = m.add(["Approved: use PostgreSQL for the database."],
                     at="2025-01-02T12:00:00Z")
    idea = m.add(["Suggested: try MySQL for the database."],
                 at="2025-01-03T12:00:00Z")
    assert m.recall("database", limit=1).sources == (approved,)
    assert m.search("database", pipeline=RetrievalPipeline(), limit=1)[0].ref == idea
    exported = json.dumps(m.to_config(), ensure_ascii=False)

with Memory.from_config(exported) as fresh:
    assert fresh.search() == []
    assert fresh.to_config() == json.loads(exported)
```

两个顶层字段均可省略。[数据流](processors.md)接受 `name`、`kind`、按顺序排列的 `rules` 规则对，以及可选的字符串 `version`。检索策略的字段见下文。遇到未知选项或重复的 JSON 键时会报错。文件路径、用户身份和重建权限应由调用方代码管理。共享设置前请逐项检查，包括规则中的文本。导出自定义处理器或排序器等不支持的设置会报错。请将这些函数放在 Python 模块中分发，并提供可运行的示例。

在仓库根目录用导出的 `ranking.json` 运行[固定的双语测试题集](benchmarks.md)。报告对比默认设置和自定义设置下的检索结果，两者使用相同的 28 道题、截止时间和 6 个来源的上限。加上 `--details` 后，会分别列出两种设置下缺失和多出的来源版本。测试数据是纯文本，聊天前缀规则不会生效。用上面的聊天示例验证前缀规则。

```sh
python benchmarks/untagged.py --compare ranking.json --details
```

## 查询选项 {#query-options}

用 `Memory(pipeline=...)` 为 `search` 和 `recall` 设置默认策略。单次调用传入的 `pipeline=` 会替换本次读取的整套默认策略。快捷参数 `ranking=` 只调整基础排序。更改检索偏好无需重建索引。修改[数据流规则](processors.md)会影响写入策略，用新规则重新解释已保存的历史之前，请先在新日志中测试。

| 检索策略选项 | 作用 |
| --- | --- |
| `recall` | `hybrid`（默认值）允许在日志召回时使用已配置的相似度函数，或在读取文本片段时使用向量后端。`text` 跳过这条检索路径。日志的 `search` 始终按词法匹配。 |
| `ranking` | `default` 沿用原有读取顺序。`fusion` 使用倒数排名融合。`recent` 按来源时间降序排列。排名相同时保留原顺序。 |
| `prefer_stages` | 有序的阶段名称列表。检查片段内的所有证据点，取列表中最靠前的匹配阶段作为片段优先级。其他命中排在后面。预处理的文本片段可提供 `Source.stages`。 |

阶段偏好作用于整个片段。一段对话可能提到多项决策，也可能完全没有决策。把命中结果作为决策依据之前，先核对具体的证据点和定位信息。

只需临时使用某条规则时，可以传入 Python 函数 `reranker`，逐个给片段打分。分数须为有限数值，越高越靠前，也可以返回布尔值。分数相同时沿用检索策略给出的顺序。

```python
from timem import Memory, Stream

def approved(segment):
    return any(p.stage == "decision" for p in segment.points)

with Memory(streams=[Stream("chat", "chat", rules=(("Approved:", "decision"),))]) as m:
    choice = m.add(["Approved: use PostgreSQL for the database."], at="2025-01-02T12:00:00Z")
    m.add("Database migration checklist", at="2025-01-03T12:00:00Z")
    hit, = m.search("database", ranking="recent", reranker=approved, limit=1)
    assert hit.ref == choice
    assert m.get(hit.ref).data["messages"][0] == hit.points[0].text
```

日志搜索仍优先匹配连续原文。设置 `literal=True` 可禁止在未命中时回退到单独的线索词。重排先对有限数量的候选片段排序，再按每页数量截取。请求的候选数量为每页数量的 3 倍，最少 64 个，最多 1,000 个。未进入候选集的较早命中无法通过重排进入结果。召回时按排名分配摘录字数，按时间顺序展示入选证据。时间线和已保存的记忆历史保持各自的顺序。

使用高级回调时，`pipeline.candidates` 会收到请求范围内所有可见片段的 ID 及其来源版本字符串。这会遍历限定范围内的整个快照，请只在需要缩小候选集时使用。日志中的每个 ID 都是 `[stream, source, part]` 的 JSON 编码，仅在本次读取中使用。筛选后的候选集同时限制词法检索和相似度检索。下文的可选回调 `pipeline.ranker` 还可以查看 `row.stages`。批量排序器和逐片段评分的 `reranker` 只能选用一种。回调中不能再次访问日志。授权由应用负责。

## 预处理的文本片段 {#prepared-passages}

`PassageIndex.recall` 接受单次请求的 `pipeline`。默认流程执行现有的文本检索和可选的向量检索，进行倒数排名融合，并在调用方提供证据策略时应用该策略。索引不保存检索策略的状态。

所有检索策略字段均可省略。`from_config` 接受解码后的对象。遇到未知字段、重复的 JSON 键或无法识别的名称时，会拒绝该配置。配置只能选择内置策略，不能导入代码、指定后端、更改权限、放宽筛选条件或设置证据预算。

### 内置配置与可信的应用回调 {#built-in-configuration-and-trusted-application-callbacks}

两段文字都包含 `backup`。按时间排，最新的备份状态在前。回调先返回备份计划的 ID，再按 `candidate_rank` 排序，于是计划排在前面。

```python
from timem import RetrievalPipeline
from timem.evidence import EvidencePolicy
from timem.passages import PassageIndex, Source

docs = {
    "schedule": Source("2025-01-01T00:00:00Z", ("Backup schedule: daily.",)),
    "status": Source("2025-01-02T00:00:00Z", ("Backup status: complete.",)),
}
scope = dict.fromkeys(docs, "v1")
index = PassageIndex()
index.sync(scope, docs.__getitem__)
request = dict(allowed=scope, versions=dict.fromkeys(docs, 1), limit=1,
               policy=EvidencePolicy(max_chars=256))
plan = RetrievalPipeline.from_json('{"recall":"text","ranking":"recent"}')
assert index.recall("backup", pipeline=plan, **request)[0].item == "status"

def shortlist(term, visible):
    # A host index can propose IDs using only this request's revision map.
    return [key for key in ("schedule", "status") if key in visible]

def order(term, rows):
    return [row.item for row in sorted(rows, key=lambda row: row.candidate_rank)]

plan = RetrievalPipeline(candidates=shortlist, ranker=order)
assert index.recall("backup", pipeline=plan, **request)[0].item == "schedule"
index.close()
```

候选提供函数收到实际使用的查询词和一份只读映射，映射的键为已完成预处理且获准访问的 ID，值为当前指纹。函数返回按顺序排列、没有重复项的 ID 子集。若子集为空，检索结束。两条召回路径都受这一子集限制。函数返回的顺序可以用于排序。仅有 ID 不足以构成命中，TiMem 必须在来源中定位证据，或验证当前版本的向量分块。

指定证据策略后，TiMem 会在向量后端限制结果数量之前，将请求进一步限定为已完成预处理、版本最新且与请求上下文类型相符的视图。例如，指定 `context_type="original"` 时，经过审阅的解读不能在组内取代原件，也不能作为计算分差的基准。TiMem 会按同一范围检查返回的 ID。查询要求文本依据时，向量只能为已有文本命中的分组投票，即使向量匹配来自该组的另一种视图。

执行指定的排序策略、范围检查、证据筛选和去重之后，可选的排序器会收到查询词和由 `RankedCandidate` 组成的不可变元组。每个候选项包含 ID（`item`）、UTC 时间戳（`at`），以及从 1 开始的排名 `candidate_rank`、`text_rank`、`vector_rank` 和 `fusion_rank`。缺失路径的排名为 `None`。排名以来源分组为单位。同一来源的不同视图可以共同投票，各自保留引用位置。排序器必须返回传入 ID 的一个全排列。TiMem 保留所有证据锚点，排序完成后再应用每页数量和字符预算限制。排序器只能改变有限候选集内的证据顺序。

回调作为可信的应用代码同步执行。宿主应用需限制外部操作的耗时和资源消耗。无效 ID、重复 ID、排序结果遗漏 ID 或回调出错都会中止请求。省略回调即可只使用内置策略。使用回调或非默认排序时，若未指定证据策略，会采用默认的 `EvidencePolicy`，且必须启用证据检索（`exact=False`）。普通精确查询和默认检索策略沿用现有 API。与其他文本片段读取一样，宿主应用在交付结果前必须再次检查权限、版本和原始证据。
