---
description: 按任务查找 TiMem 的数据导入、处理器、媒体识别、证据检索和故障排查指南。
---

# 开发指南 {#guides}

初次使用，先[写入并读取一段记忆](../start/quickstart.md)。已有上游系统，可以直接[将数据流同步到 SQLite](./production.md)，再重开数据库核对结果。

## 写入与处理 {#write-and-process-records}

| 任务 | 指南 |
| --- | --- |
| 关联录音、截图和日志 | [跨流归组与溯源](./cross-stream.md) |
| 导入消息、文档和媒体 | [导入原件或预先分好的片段](../integrations.md#ingest-typed-items-or-segments) |
| 重试整页、修订或撤回记录 | [导入约定](../integrations.md#journal-change-contract) |
| 解析自定义格式，引用历史证据 | [编写处理器](../processors.md) · [读取上下文并标注引用](../processors.md#read-only-useful-context) |
| 复用已有转写，补充缺失的识别结果 | [媒体与识别器](../media.md) · [按时间码定位](../sequences.md) |
| 在本地运行可选模型 | [图像描述与记忆归组](../models.md) · [语音识别](../speech.md#use-local-asr-in-an-application) |

## 检索证据 {#retrieve-evidence}

- [选择查询方法](../concepts/retrieval.md)，再[从摘录追溯原件](../reader.md)。回查历史时，解析引用也要使用[相同的截止时间](../concepts/time.md)。
- [浏览知识库](../knowledge.md)，按资料库查找文档或查看反向链接。
- 应用已管理版本和权限时，可以[直接对现有片段排序](../retrieval-pipeline.md#prepared-passages)。使用 `Memory.recall()` 时也可以[接入本地相似度模型](../bge.md)。
- 在 `search()` 和 `recall()` 中[调整结果顺序](../concepts/retrieval.md#rank-results)，再用 `Memory.from_config()` [复用排序设置](../retrieval-pipeline.md#reuse-the-same-settings)。

## 实验功能 {#explore-experimental-readers}

先[筛选候选证据](../discovery.md)，再尝试[推断可能的目标](../directions.md)、[追踪历次尝试](../pursuits.md)或[比较不同时期的变化](../reflection.md)。使用推断结果前，先核对引用的原文。

## 排查错误 {#diagnose-a-failure}

记录缺失、写入冲突或媒体识别停在 `pending` 时，先看[故障排查](./troubleshooting.md)。方法参数和返回类型见 [Python API](../reference/index.md)。
