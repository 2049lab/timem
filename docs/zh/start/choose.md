---
description: 如果应用需要跨会话延续一项任务、回看一段经历，或追溯一件事的变化，TiMem 可以从个人历史中找回相关上下文。
---

# 适用场景 {#when-to-use-timem}

## 个人上下文 {#personal-context}

**一条记录产生时，未来需要它的任务往往还没有出现。** 今天，个人助手可以根据一段讨论继续先前的工作。几个月后，参与者可以回到同一段讨论，核对当初的判断依据。

写入时，按用户区分记录，按来源组织[数据流](../concepts/streams.md)，保留原文、时间和出处。读取时，再根据当前任务选择相关的经历、时间范围和证据。

## 按任务选择接口 {#what-do-you-need-to-retrieve}

| 任务 | 从哪里开始 |
| --- | --- |
| 跨会话继续一项工作 | 用 [`memories`](../reference/reading.md#memories) 找到相关经历和最近一次有证据支持的状态。 |
| 生成个人时间线 | 用 [`timeline`](../reference/reading.md#timeline) 按时间范围读取经历，保留每次经历的来源引用。 |
| 为助手准备当前任务的上下文 | 用 [`recall`](../reference/reading.md#recall) 找回相关片段和来源引用，用 `budget` 限制概览的字符数。 |
| 查询过去某一时刻已经收到的记录 | 为每个版本记录 `observed_at`，用 [`as_of` 查询](../concepts/time.md)。 |
| 核对搜索结果对应的原文 | 保留命中结果的 `ref` 和查询截止时间，用 [`get` 读取指定版本](../reference/reading.md#get-versions-and-content)。 |
| 为不同查询设置不同的排序规则 | [调整搜索和召回的排序](../concepts/retrieval.md#rank-results)。 |

如果应用已自行管理版本和权限，只需要在当前可见的段落中搜索，可以用 [`PassageIndex`](../integrations.md#search-already-prepared-passages)，无需再维护一份日志。需要回看历史时，使用 `Memory`。

## 应用的职责 {#what-the-application-must-provide}

### 保留历史 {#historical-accuracy}

为每份输入分配稳定的标识，保留事件时间和每个版本的观测时间。只导入最新值无法还原早先的结果。把观测时间提前也可能改变历史查询结果。若处理器升级后仍需逐字复现当时的回答，请另行保存原始输出。

### 管理存储和并发 {#storage-and-concurrency}

`Memory()` 关闭后会丢弃日志。`Memory("journal.db")` 将原文和各次修订保存在本地未加密的 SQLite 文件中。SQLite 的写入是串行的。每个线程应单独打开连接，并为持续增加的修订预留存储空间。参见[存储与回放机制](../architecture.md)。

### 校验和撤回权限 {#access-and-withdrawal}

应用负责认证用户、检查权限。用户 ID 决定查询哪个数据分区，持有引用并不意味着有权读取原文。需要独立撤回权限的数据应分库存放。

`delete` 会让当前搜索不再返回该记录，但旧版本和原始字节仍保留在日志中。撤回权限时，先阻止对受影响数据库的读取，再用[仍获授权的原始记录重建数据库](../releasing.md#replay-an-older-journal)。旧库、备份、缓存和导出副本都要按应用的数据保留策略处理。TiMem 没有物理清除接口。

## 接入前验证 {#check-the-fit}

先用[快速开始](quickstart.md)中的模拟数据验证查询结果，再通过[应用的导入流程](../integrations.md)分别测试一次更正和一次撤回。除了检查搜索结果，还要核对获授权的用户实际能打开哪一版原文。
