# 知识库页面 {#knowledge-pages}

知识库是文档的一种用途。参考资料仍保存在 `document/doc` 流中。宿主应用通过 `source.purpose = "knowledge_base"` 或条目元数据中的同名标记，明确指定哪些文档收录到知识库。标题、文件夹名称或正文中的一句话都不能让文档自动入库。只要显式指定的用途发生冲突，这一页就会被排除。

```python
from timem import Memory

def document(key, title, body, related):
    at = "2025-01-01T00:00:00Z"
    return dict(
        kind="document", subtype="doc", owner_app_id="reader", item_id=key,
        observed_at=at, occurred_at=at, version=1,
        source=dict(purpose="knowledge_base", library="Trail guides", related=related),
        payload=dict(title=title, content=[dict(type="text", text=body)]),
    )

with Memory(user="river") as journal:
    ridge, lake = journal.ingest([
        document("ridge", "Ridge trail", "Carry a map.", ["lake"]),
        document("lake", "Lake walk", "The gate closes in winter.", []),
    ])
    page, = journal.knowledge("Lake walk", library="Trail guides")
    assert page.ref == lake and page.backlinks == (ridge,)
    assert journal.get(page.ref).data["title"] == page.title
```

## 读取页面 {#reading}

`Memory.knowledge(query="", *, library=None, user_id=None, as_of=None, limit=None)` 用查询时点有效的文档版本构建单个用户的快照。可以指定知识库，并用正整数限制返回页数。每页对应一个带类型的来源条目。一份文档包含多个条目时，每个条目保留独立的引用。

查询词与标题或别名完全一致时，会选中所有匹配的页面，包括同名页。对于较长的问题，TiMem 使用与其他文本集合相同的段落排序算法。算法同时考虑段落本身和标题，降低高频词的权重。同名页面仍各自独立。要定位具体段落，可用 `Memory.search` 和 `Memory.locate`。

宿主应用可通过 `source.library`、`source.aliases` 和 `source.related` 提供知识库名称、别名和相关条目的 ID 列表。只有同一应用、同一知识库中可见文档之间的链接才会被解析。反向链接也从同一快照重建。文档被编辑、撤回或可见范围发生变化后，需要重新读取。旧页面只反映历史状态，不能作为新一次读取的授权依据。历史查询遵守日志中的观测时间。提供历史记录或导出快照前，宿主应用必须先按当前权限检查访问资格。

## 知识库能说明用户的哪些情况 {#personal-meaning}

一个资料集可以提示值得进一步了解的主题。导入的知识库可能来自预装或他人分享。无论其中有多少页，用户选择这个知识库的行为只能算作一条反映兴趣的证据。要判断用户是否实际用过这些资料，可以参考另外记录的本人陈述和行动。

知识库视图不会向日志写入事件，也不会推断资料所有者的情况。宿主应用可以在页面旁展示另有证据出处的活动记录。

## 升级数据源 {#feed-upgrades}

如果条目只在元数据中声明了用途，旧版读取器导入时可能遗漏了这个字段。请从上游发送新修订，或从有权使用的原件重建。沿用旧修订号却传入不同的规范化内容，仍会引发冲突。

当一个片段包含多份文档时，不能据此将所有文档都归入同一个知识库。要判断其中每个条目是否符合收录条件，必须查看与其匹配且已获授权的条目版本中明确声明的用途。TiMem 不会从随附原件复制标题、正文或别名。

要对已经授权的同一快照反复查询，可向 `timem.ranking.TextIndex` 传入由标题序列和正文组成的二元组。结果中的位置可以映射回输入，引用与访问权限仍由宿主应用管理。来源版本或访问权限发生变化时，应丢弃该快照。
