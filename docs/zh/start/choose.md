---
description: 判断 TiMem 是否适合你的应用，了解历史查询需要的数据、本地 SQLite 存储限制，以及应用在权限撤回时需要做的处理。
---

# 何时使用 TiMem {#when-to-use-timem}

当你想追踪一件事在不同时间、不同来源里怎样发展，可以用 TiMem。把聊天、转写、日志和测量值按各自的时间写入。应用既能取出整段经历，也能从其中一条结论回到具体消息或录音片段。

## 按检索需求选择接口 {#what-do-you-need-to-retrieve}

| 需求 | 从哪里开始 |
| --- | --- |
| 核对作出决策时能查到哪些报告 | 为每个版本记录 `observed_at`，用 [`as_of` 查询](../concepts/time.md)。 |
| 核对搜索结果对应的原文 | 保留命中结果的 `ref` 和查询截止时间，用 [`get` 读取指定版本](../reference/reading.md#get-versions-and-content)。 |
| 优先展示已批准的决策，保留后续建议 | [用 `Stream` 标记消息，再用 `RetrievalPipeline` 排序](install.md#verify-the-installation)。 |
| 从日志、消息和转写中追踪同一事件的进展 | 用 [`memories`](../concepts/memory.md) 查看相关经历和最近一次有证据支持的状态。 |
| 为问题查找可引用的摘录 | 用 [`recall`](../reader.md) 收集片段，展示答案前按引用核对原文。 |

如果应用已自行管理版本和权限，只需要在当前可见的段落中搜索，可以用 [`PassageIndex`](../integrations.md#search-already-prepared-passages)，无需再维护一份日志。需要回看历史时，使用 `Memory`。

## 应用需要负责什么 {#what-the-application-must-provide}

### 保留历史 {#historical-accuracy}

为每份输入分配稳定的标识，保留事件时间和每个版本的观测时间。只导入最新值无法还原早先的结果。把观测时间提前也可能改变历史查询结果。若处理器升级后仍需逐字复现当时的回答，请另行保存原始输出。

### 管理存储和并发 {#storage-and-concurrency}

`Memory()` 关闭后会丢弃日志。`Memory("journal.db")` 将原文和各次修订保存在本地未加密的 SQLite 文件中。SQLite 的写入是串行的。每个线程应单独打开连接，并为持续增加的修订预留存储空间。参见[存储与回放机制](../architecture.md)。

### 校验和撤回权限 {#access-and-withdrawal}

应用负责认证用户、检查权限。用户 ID 决定查询哪个数据分区，持有引用并不意味着有权读取原文。需要独立撤回权限的数据应分库存放。

`delete` 会让当前搜索不再返回该记录，但旧版本和原始字节仍保留在日志中。撤回权限时，先阻止对受影响数据库的读取，再用[仍获授权的原始记录重建数据库](../releasing.md#replay-an-older-journal)。旧库、备份、缓存和导出副本都要按应用的数据保留策略处理。TiMem 没有物理清除接口。

## 接入前验证 {#check-the-fit}

先用[快速上手](quickstart.md)中的模拟数据验证查询结果，再通过[应用的导入流程](../integrations.md)分别测试一次更正和一次撤回。除了检查搜索结果，还要核对获授权的用户实际能打开哪一版原文。
