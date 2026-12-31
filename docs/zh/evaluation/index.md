---
description: 在本地复现 TiMem 的记忆分组评测，按问题选择历史回放、证据检索或问答测试。
---

# 评测 {#evaluation}

一段录音和一条笔记记录的是同一次练琴吗？第二天的练习还能接到这段记忆上吗？TiMem 分别评估这两种关联。

## 哪些记录应该归在一起？ {#which-records-belong-together}

[开发阶段的对照实验](../experiments.md)使用同一版 SDK 和同一份[虚构的双语日志](../evaluation.md)。一组只用规则，另一组由 `deepseek-v4.1-flash-1214` 提议关联，再由 TiMem 核验。

配对 F1 同时反映漏连和误连。五个历史快照共标注了 128 对属于同一次经历的记录和 512 对跨日记录。同一对记录可能在多个快照中计分。

| 配对 F1 | 仅用规则 | 模型辅助 |
| --- | ---: | ---: |
| 经历内 | 69.52% | 93.13% |
| 跨日 | 61.62% | 95.21% |

正确配对数和误连数见[分组实验结果](../experiments.md#does-the-system-keep-two-moments-separate)。

仅用规则时，系统找回了 512 对跨日记录中的 **228 对**。加入模型后，找回 **487 对**，误连也从零增加到 **24 对**。开发者曾用这份日志调整分组算法，换一份日志可能得到不同结果。

## 离线复现规则组 {#run-the-rules-offline}

在 macOS 或 Linux 上，进入仓库根目录，用 Python 3.9 或更高版本运行。无需额外安装依赖、配置密钥或下载数据。

```sh
PYTHONPATH=src python3 benchmarks/evolution.py --details
```

命令使用本地检出的源码。在 [`dbd2bf6`](https://github.com/2049lab/timem/tree/dbd2bf6806cc2c199a2cd275b76cd48fea862da0) 上，`episodes.pairs.f1` 为 `0.6952`，`cross_day.pairs.f1` 为 `0.6162`。[原始报告](../evaluation.md)列出的是 0.4.0 和 0.5.0 的结果。

## 按问题选择测试 {#choose-a-test}

| 想验证什么 | 测试方法 |
| --- | --- |
| 更正前能查到哪一版？ | [历史查询](../snapshots.md)核对原始版本。[传感器回放](../hapt.md)检查补传数据后能否还原旧视图。 |
| 同时发生的事情能分开吗？ | 对照[交错的聊天](../dialogue.md)、[隔天写下的照片笔记](../revisit.md)和[音视频同步](../realworld.md)三种场景。 |
| 概览缩短后，还能找回旧细节吗？ | [连续 100 天的读数](../retention.md)检查状态变化、引用和定向检索。 |
| 能用文字找到原始媒体吗？ | [照片](../visual.md)和[语音](../speech.md)测试检查原始文件是否出现在前五个结果中。 |
| 一个问题需要的证据都找齐了吗？ | [LongMemEval-S 和 LoCoMo](../public.md)要求找齐所有指定来源。[事件检索](../events.md)只要求命中对应会话。 |
| 读到证据后能答对吗？ | [EgoLifeQA](../egolife.md)让模型根据检索到的图注和转写作答。共 500 道题，[两次实验](../experiments.md)分别答对 224 和 225 道，相差一道。 |

另见[离线检查与历史版本](../benchmarks.md)和 [0.6.0 本地模型对照](../model-evaluation.md)。
