---
description: 按写入、检索和追溯来源的需求，查找 timem-core 0.9.0 的 Python 方法及返回类型。
---

# Python API

本页适用于 [`timem-core` 0.9.0](https://pypi.org/project/timem-core/0.9.0/)，需要 Python 3.9 或更高版本。安装包名为 `timem-core`，导入名为 `timem`。初次使用请参阅[快速上手](../start/quickstart.md)。

```sh
python -m pip install "timem-core==0.9.0"
```

团队批准将网关超时时间设为 45 秒。一小时后，有人建议改为 60 秒。下面的配置让日志优先返回已批准的决定。要查看最新消息，可以只为这一次查询改用按时间排序的策略。

```python
from timem import Memory, RetrievalPipeline

settings = {
    "streams": [{
        "name": "chat",
        "kind": "chat",
        "rules": [["Approved:", "decision"]],
    }],
    "pipeline": {"prefer_stages": ["decision"]},
}

with Memory.from_config(settings, user="ops") as journal:
    approved = journal.add(["Approved: gateway timeout 45 s"], at="2025-04-10T08:00:00Z")
    idea = journal.add(["Try a gateway timeout of 60 s"], at="2025-04-10T09:00:00Z")

    assert journal.recall("timeout", limit=1).sources == (approved,)
    recent = RetrievalPipeline(ranking="recent")
    hit, = journal.search("timeout", pipeline=recent, limit=1)
    assert hit.ref == idea
```

## 选择方法 {#choose-a-method}

一份**来源**可以单独修订。每个版本都能拆成可检索的**片段**。时间相近、内容相关的片段组成一次**经历**。`Story` 将经历按时间排列，用来展示一段记忆或一次查询选出的证据。

| 任务 | `Memory` 调用方式 | 返回类型 |
| --- | --- | --- |
| 打开临时日志或持久化日志 | [`Memory(...)`](./journal.md#memory) | `Memory` |
| 从配置打开日志或导出配置 | [`from_config`、`to_config`](./journal.md#configuration) | `Memory` 或 `dict` |
| 写入来源或重试写入 | [`add`](./journal.md#add) | `Ref` |
| 更正来源或标记删除 | [`update`、`delete`](./journal.md#update-and-delete) | `Ref` |
| 按顺序批量导入 | [`ingest`](./journal.md#ingest) | `list[Ref]` |
| 读取指定版本的记录或原始字节 | [`get`、`content`](./reading.md#get-versions-and-content) | `Event` 或 `bytes` |
| 核对某一来源的全部版本 | [`versions`](./reading.md#get-versions-and-content) | `list[Event]` |
| 查找匹配的片段 | [`search`](./reading.md#search) | `list[Segment]` |
| 为一个问题收集证据 | [`recall`](./reading.md#recall) | `Story` |
| 查看每段记忆中有证据支持的最新状态 | [`memories`](./reading.md#memories) | `list[Story]` |
| 浏览一段时间内的经历 | [`timeline`](./reading.md#timeline) | `list[Episode]` |
| 追踪引用或定位原文 | [`trace`、`locate`](./types.md#trace-and-locate) | `list[Segment]` 或 `dict` |
| 查询整理过的文档 | [`knowledge`（英文）](../../knowledge.md) | `list[KnowledgePage]` |
| 生成供个人查看的 HTML 快照 | [`visualize`](./reading.md#visualize) | `str` |

要为单次查询调整检索策略，请参阅[排序选项](./reading.md#ranking-options)和 [`RetrievalPipeline` 的参数约定](./types.md#retrieval-pipeline)。

[类型与引用](./types.md)介绍字段定义、定位示例和 `to_json` 的用法。也可在发布版源码中查看[可导入的公开接口](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/__init__.py)和[方法签名](https://github.com/2049lab/timem/blob/v0.9.0/src/timem/memory.py)。

## 扩展方式 {#extension-points}

- [接入应用（英文）](../../integrations.md)，导入已获授权的记录、片段和修订。
- [配置数据流（英文）](../../processors.md)，生成分析结果、读取先前的上下文或提供相似度回调。
- 为媒体[注册识别器（英文）](../../media.md)，或[配置模型（英文）](../../models.md)辅助写入时的判断。
- 如果应用已自行管理来源索引，可用 `timem.passages.PassageIndex` [检索预处理好的段落（英文）](../../integrations.md#search-already-prepared-passages)。
- 日志和预处理段落都可以用 `RetrievalPipeline` 和 `RankedCandidate` [配置检索策略（英文）](../../retrieval-pipeline.md)。
