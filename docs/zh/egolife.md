# 用一周的字幕回答 EgoLifeQA 问题 {#egolifeqa-from-a-week-of-subtitles}

只看提问时已有的证据，阅读器能答对吗？这次回放覆盖 `A1_JAKE` 版本的**全部 500 道题**，题目来自[指定版本的 EgoLife 数据集](https://huggingface.co/datasets/lmms-lab/EgoLife/tree/143fb319be7aa5ae210c936bf4f0f3a86092afb0)。输入是数据集提供的画面描述和语音转写。先检索证据，再由独立的阅读器回答选择题。分数反映这两个环节的综合表现。[EgoLife 原始研究](https://arxiv.org/abs/2503.03803)还考察了视频理解，其视频评测使用的输入与这里不同。

## 准备证据 {#prepare-the-evidence}

安装 TiMem 后，在源码仓库根目录运行。只有第一条命令会下载文件。请选择一个尚不存在的目标目录，避免将数据和生成的结果纳入版本控制。

```sh
python benchmarks/fetch_egolife.py build/egolife
python benchmarks/egolife.py build/egolife > build/contexts.jsonl
```

[下载脚本](../../benchmarks/fetch_egolife.py)从固定版本获取 150 个 SRT 文件和一个问答 JSON 文件，核对整批文件的 SHA-256 摘要后再一并写入目标目录。脚本不会改动已有目录，也不会运行上游代码。[数据集说明](https://huggingface.co/datasets/lmms-lab/EgoLife/blob/143fb319be7aa5ae210c936bf4f0f3a86092afb0/README.md)列出的许可证为 MIT。

| 数据流 | 文件数 | 非空字幕条数 | 全周分组数 |
| --- | ---: | ---: | ---: |
| 密集画面描述 | 76 | 71,724 | 6,150 |
| 语音转写 | 74 | 56,640 | 5,286 |

[回放脚本](../../benchmarks/egolife.py)对每条语音字幕只保留第一行，对每条画面描述则合并所有行。脚本从 2000 年 1 月 1 日起模拟 UTC 时间，结合文件对应的日期、小时和 SRT 时间偏移，确定各条字幕的起止时间。每条数据流按 30 秒分组，字幕归入其**结束时刻**所在的区间。恰好在 12:00:30 结束的字幕归入下一组。组内最后一条字幕结束时，整组才可见。

问题按时间顺序处理。截止时间舍去不足一秒的部分。只有在截止时刻或之前结束的组才能参与检索。因此，即使某条字幕已经结束，只要同组还有一条字幕尚未结束，前一条也暂时不可见。最后一道题能看到 11,436 组中的 11,435 组。这种模拟依据数据集提供的时间戳。画面描述的作者可能使用过片段之外的信息。

检索只使用 `question_chinese`。回放脚本调用 `memory.recall(query, as_of=when, limit=12, budget=3600)`，为每道题写出一个 JSON 对象。每行包含 `id`、截止时间 `at`、`question`、`context`、来源地址和已导入的组数（`seen`）。概览上限为 3,600 个字符。来源列表可能包含在概览里被截短的摘录。

## 作答与计分 {#answer-and-score}

阅读器由你选择。仓库中的这些脚本不会发起模型请求。将上下文文件与 `EgoLifeQA_A1_JAKE.json` 逐条匹配，分别使用两份文件中的 `id` 和 `ID` 字段。作答时，向阅读器提供中文问题、检索到的上下文，以及按 A–D 排列的原始中文选项（`choice_a_chinese` 至 `choice_d_chinese`）。检索和生成两个阶段都要排除标准答案、答案解析、关键词和目标时间。报告分数时，一并注明阅读器版本、提示词和解码设置。

回放脚本中的 `reader_input(row, question)` 函数会构造与[开发阶段对照实验](experiments.md)完全相同的系统消息和用户消息。`row` 是上下文文件中的一行，`question` 是数据集中与之匹配的 JSON 对象。若要单独评测阅读器，只需在调用前将 `row["context"]` 替换为空字符串。消息中含有公开数据集的内容，请选用已获授权的阅读器，并将原始输出保存在本地。

将答案写入 `build/predictions.jsonl`，每行一条。下面是一条虚构示例。

```json
{"id":"example-1","prediction":"B"}
```

```sh
python benchmarks/score_egolife.py build/egolife build/predictions.jsonl
```

[计分脚本](../../benchmarks/score_egolife.py)将单个选项字母与原始答案比较，忽略大小写以及首尾的空白、句点和星号。缺失的记录和无效答案都算错。遇到重复或未知 ID 时，脚本停止计分。准确率为答对的题数除以全部 500 道题，无需大语言模型裁判。
