---
description: 排查 timem-core 0.9.0 的记录缺失、修订冲突、媒体识别和 SQLite 数据库问题。
---

# 故障排查 {#troubleshooting}

查询结果异常时，先固定数据库路径、已验证的用户身份、完整的 `Ref` 和截止时间 `as_of`。导入失败时，保留原始数据页，暂不推进游标。

## 安装与存储 {#installation-and-storage}

| 症状 | 排查方法 |
| --- | --- |
| 无法导入 `Memory` | 运行 `python -m pip show timem-core timem`。另一个性能分析工具也使用 `timem` 这个导入名。请[在干净环境里安装 `timem-core`](../start/install.md)，并检查本地是否有同名的 `timem.py`。 |
| 重启后看不到记录 | `Memory()` 使用内存数据库。请用同一用户[重新打开同一个文件](./production.md)。工作目录变化时，相对路径可能指向另一个文件。 |
| `Incompatible memory format` | 停止写入并备份数据库，再将[仍获授权的原件重放到新文件](../releasing.md#replay-an-older-journal)。`rebuild=True` 只适用于格式兼容的数据库。 |

## 写入错误 {#write-errors}

`timem.Conflict` 继承自 `ValueError`。异常处理时先捕获 `Conflict`，根据具体消息判断能否重试。

| 错误消息 | 处理方法 |
| --- | --- |
| `an imported revision cannot change its content` | 重试时发送原始内容和相同的媒体字节。确有更正时，用更高的修订号提交完整内容。 |
| `unseen revision precedes a newer imported revision` | 检查上游顺序。只有已导入的旧修订才能乱序重试。需要补齐缺失的历史版本时，在新库中按序重放。 |
| `source has local edits outside this feed` | 核对本地修改与上游记录，确定该键由哪个写入方维护。直接重试仍会冲突。 |
| `stream policies differ` | 写入时恢复原有的流定义和模型。若有意修改规则，请[重建该用户的派生数据](../processors.md#change-a-policy)。历史查询结果也可能随之变化。 |
| `revision predates the previous observation` | 检查该原件的时区偏移和 `observed_at`。迟到的事件可以有较早的 `at`，同一原件的 `observed_at` 不能倒退。 |

## 证据缺失或与预期不符 {#missing-or-unexpected-evidence}

- **指定了优先阶段，排序却没有变化。** 查看命中片段的 `points` 中各点的 `stage`，确认[流规则](../processors.md)在写入时已标记决策。单次查询传入的 `pipeline=` 会替换整套默认策略。还要检查[候选数量上限](../concepts/retrieval.md#rank-results)。
- **`Choose either pipeline.ranker or reranker`。** 用 `ranker` 批量排列候选 ID，或用 `reranker` 为每个片段返回有限数值作为分数。同一次查询只能选一种。
- **读取时抛出 `PermissionError`。** 核对登录身份和打开数据库时绑定的用户。共享连接省略 `user_id` 时会查询默认用户的数据。持有引用不代表拥有访问权限。
- **搜索为空，或 `get()` 抛出 `KeyError`。** 检查[两个时间条件](../concepts/time.md)。截至查询时点，该修订必须已知，事件也必须已结束。若能按引用读到原件，用 `versions()` 检查后续修订和删除记录，再核对搜索条件。
- **摘录中没有答案。** 检查 `passage.truncated`。用相同的截止时间调用 `get(passage.link.ref, as_of=cutoff)` 查看原文，或提高 [`recall()`](../reader.md) 的字符预算。
- **媒体识别一直是 `pending`。** 查看 `get(ref).data.get("pending")`。TiMem 不会主动读取 URI。核对所请求的输出、识别器和允许读取的输入。对于上游导入的记录，用新的完整修订补充媒体字节或标注。详见[媒体排障](../media.md#check-what-remains-unprocessed)。
- **删除后仍能通过引用打开原件。** 删除会让当前搜索排除该记录，旧版本仍然保留。撤销访问权限时请按[存储与权限](./production.md#storage-boundary)处理。
