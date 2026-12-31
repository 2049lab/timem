# 提一个问题，能找回原始证据吗？ {#can-a-question-retrieve-the-original-evidence}

[运行评测脚本](../../benchmarks/public.py)，在 [LongMemEval-S](https://github.com/xiaowu0162/LongMemEval) 或 [LoCoMo](https://github.com/snap-research/locomo) 上测试。脚本把对话文本和原始问题交给检索器，将返回的来源 ID 与标注证据对照计分。全程无需生成答案、调用模型裁判或提供 API 密钥。

## 复现一次评测 {#reproduce-a-run}

使用 Python 3.9 或更高版本，在源码仓库根目录运行。下面的命令从各数据集的发布方获取指定版本的文件，保存到 Git 忽略的 `build/` 目录。评测脚本本身不会下载数据，解析前会核对每个文件的 SHA-256 摘要。

```sh
mkdir -p build
curl -fL https://raw.githubusercontent.com/snap-research/locomo/3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376/data/locomo10.json -o build/locomo10.json
curl -fL https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/98d7416c24c778c2fee6e6f3006e7a073259d48f/longmemeval_s_cleaned.json -o build/longmemeval_s_cleaned.json

PYTHONPATH=src python benchmarks/public.py locomo-turn build/locomo10.json --workers 4
PYTHONPATH=src python benchmarks/public.py locomo-session build/locomo10.json --workers 4
PYTHONPATH=src python benchmarks/public.py lme-both build/longmemeval_s_cleaned.json --workers 4
PYTHONPATH=src python benchmarks/public.py lme-user build/longmemeval_s_cleaned.json --workers 4
```

脚本使用 SDK 的默认检索方式，默认参数为 `--split dev --limit 10 --workers 1`。来源数上限可设为 1–1000，每个上限都要单独运行。SDK 按时间顺序展示选中的证据。直接从十条结果中截取前五条，和将上限设为五条再检索，测到的是两种不同的行为。

若只想快速跑一个子集，可加上 `--shard 0/4`。分片编号从零开始。脚本按文件顺序，将当前划分中符合条件的语料库依次轮流分配给各分片。每个进程可以评测不同的语料库。同一段对话应留在同一分片，让相关问题共用索引。合并分片时，先将整数计数相加，再重新计算各项比率。LoCoMo 每半份数据只有五段对话。

## 解读输出 {#read-the-output}

评测脚本输出一个 JSON 对象，包含总计和按问题类型细分的结果。每次不分片运行时，脚本都会核对问题数和目标来源数这两个分母。

| 字段 | 在指定来源数上限下的计算方式 |
| --- | --- |
| `any_rate` | 至少命中一条证据的问题数 / 符合条件的问题数 |
| `all_rate` | 找齐全部所需来源的问题数 / 符合条件的问题数 |
| `micro_recall` | 各题命中的证据总数 / 各题所需的来源总数 |
| `returned` | 每题返回的来源先去重，再将各题的来源数相加 |

在一道题所属的语料库中，来源 ID 匹配即算命中。额外返回的来源会占用名额，但不会直接降低召回率。一个会话可能包含很多轮发言，即使找齐了全部相关会话，也很难据此判断阅读成本。比较不同方法时，请**只在同一行内比较**。

| 模式 | 开发集问题数 / 目标数 | 留出集问题数 / 目标数 | 全集问题数 / 目标数 |
| --- | ---: | ---: | ---: |
| `lme-both` | 238 / 468 | 232 / 422 | 470 / 890 |
| `lme-user` | 216 / 419 | 203 / 375 | 419 / 794 |
| `locomo-session` | 760 / 1,027 | 776 / 1,086 | 1,536 / 2,113 |
| `locomo-turn` | 760 / 1,106 | 775 / 1,253 | 1,535 / 2,359 |

这些划分由我们在本地定义。LongMemEval 开发集选取满足 `sha256(question_id.encode()).digest()[0] % 2 == 0` 的问题。LoCoMo 开发集使用指定版本文件中的前五段对话。用 `--split holdout` 评测其余数据，或用 `--split all` 复现全集评测。我们在用 0.3.0 测完全部数据后才定义这套划分。全集分数包含开发集问题。

## 最多返回十个来源时的结果 {#results-at-ten-sources}

每个结果统计找齐**全部**所需来源的问题数，计数由两半数据相加得到。默认配置只需 SDK。最后一列沿用同一调用方式，并启用[可选的本地英文编码器](bge.md)。破折号表示没有运行该组合。

| 证据 | 归一化 BM25 | 0.3.0 | 0.4.0 | 0.4.0 + BGE |
| --- | ---: | ---: | ---: | ---: |
| `lme-both` / 470 | 423 (90.00%) | 394 (83.83%) | 433 (92.13%) | 448 (95.32%) |
| `lme-user` / 419 | 376 (89.74%) | 357 (85.20%) | 387 (92.36%) | — |
| `locomo-session` / 1,536 | 1,266 (82.42%) | 1,258 (81.90%) | 1,319 (85.87%) | 1,338 (87.11%) |
| `locomo-turn` / 1,535 | 720 (46.91%) | 808 (52.64%) | 932 (60.72%) | 990 (64.50%) |

### 0.5.0 和 0.6.0 回归检查 {#050-and-060-regression-checks}

我们在这两个版本上使用本地默认配置，对两半数据分别重跑了全部四种模式。回归检查关闭了可选的写入时模型。全部八项 ALL@10 计数均与 0.4.0 一致。按表中顺序，留出集上的结果分别为 211/232、182/203、659/776 和 460/775。对比使用的数据与早期版本相同。上表的 BGE 结果只适用于 0.4.0。用同一批 LoCoMo 历史对话做的另一项测试见[事件检索](events.md)。

### 改进能迁移到留出集吗？ {#does-the-gain-transfer}

我们先固定新的排序规则，再用另一半数据评测。下表 0.3.0 列的数值由旧版全集计数减去旧版开发集计数得到。整个开发期间，公开数据和先前的汇总分数一直可用。这些划分衡量同一语料库内的迁移效果，无法据此判断在新日志上的表现。另见[日常问题测试](benchmarks.md)，新默认配置在该测试中返回了更多无关引用。

| 证据 | 0.4.0 开发集 | 0.3.0 留出集 | 0.4.0 留出集 | 0.4.0 + BGE 留出集 |
| --- | ---: | ---: | ---: | ---: |
| 对话双方 | 222/238 | 192/232 | 211/232 | 222/232 |
| 仅用户 | 205/216 | — | 182/203 | — |
| 整个会话 | 660/760 | 625/776 | 659/776 | 668/776 |
| 单轮发言 | 472/760 | 398/775 | 460/775 | 491/775 |

按[离线指南](bge.md)准备指定版本的文件后，带上 `--model-dir build/bge --workers 1` 运行，沿用相同的适配器和问题原文。我们在 LoCoMo 上运行了示例打分器，在 LongMemEval-S 上复用了缓存向量。两者都只处理前 512 个词元，取首个词元的向量作为整段表示，做 L2 归一化后计算余弦相似度，不加查询指令。缓存以文本和模型为键。问题标签不参与打分。这些历史实验最多选取 64 个候选段落。当前[排序算法](architecture.md)还会给近期证据打分。实际部署时应为向量计算预留时间，并区分匹配较弱的结果和真正能支持答案的证据。

### 差距来自哪里？ {#where-the-gap-comes-from}

在 `lme-both` 开发集的 238 道题中，旧版默认配置漏掉了 468 个目标会话中的 50 个。诊断回放发现，其中 16 个因索引省略文本中段而失去了唯一的匹配线索，16 个排名过低，8 个未达到最低重合要求。新索引也覆盖长记录的中段。排序时会考虑当前检索范围内词项的稀有程度，让词频的影响逐渐趋于饱和，并对长度做轻度归一化。在 LoCoMo 的前五段对话上，允许邻近回复共享上下文后，开发集的单轮发言 ALL@10 从 56.32% 提升到 62.11%。这条规则也可能带入无关的插话。

| LongMemEval-S，对话双方 | 问题数 | 0.4.0 ALL@10 | 加入 BGE |
| --- | ---: | ---: | ---: |
| 单个会话中的用户或助手发言 | 120 | 120 | 120 |
| 偏好 | 30 | 29 | 28 |
| 知识更新 | 72 | 71 | 71 |
| 多个会话 | 121 | 102 | 113 |
| 时间推理 | 127 | 111 | 116 |

默认配置有 37 道题未找齐证据，其中 35 道属于最后两类。将来源上限改为五个后，默认配置在 409/470 道题上找齐了全部来源（87.02%），BGE 为 425/470（90.43%）。可以用 `--limit 5` 核对。

在 LoCoMo 的单轮发言测试中，至少命中一个目标要容易得多。默认配置命中了 1,126/1,535 道题，加入 BGE 后为 1,194/1,535。在类别 1 的问题中，默认配置仅有 48/282 道题找齐了全部目标发言，加入 BGE 后为 56/282。会话级别的好成绩可能掩盖分散语句覆盖不足的问题。

作为参考，[GBrain 的公开报告](https://github.com/garrytan/gbrain-evals/blob/main/docs/benchmarks/2026-10-21-external-ideas-wave-b-results.md)列出的 LongMemEval-S ALL@10 为 464/470。[MemHouse](https://memhouse.org/docs/benchmarks/) 报告的会话级 ALL@10 在 LongMemEval-S 上为 97.2%，在 LoCoMo 上为 87.6%。这些外部报告各自使用了不同的索引、模型和评测代码。我们没有在这里复跑这些系统。

## 基线 {#baselines}

要独立检验已发布的 wheel 包，避免本地源码影响结果，请用隔离的解释器运行同一脚本。可选基线依赖 [rank-bm25](https://github.com/dorianbrown/rank_bm25) 和 NumPy。我们使用了 Python 3.9 和下列依赖版本。遇到同分时，不同的 NumPy 版本可能给出不同的排序。

```sh
python -m venv build/public-env
build/public-env/bin/python -m pip install timem-core==0.3.0 rank-bm25==0.2.2 numpy==1.26.4
build/public-env/bin/python -I benchmarks/public.py locomo-turn build/locomo10.json --split all --workers 4
build/public-env/bin/python -I benchmarks/public.py locomo-turn build/locomo10.json --split all --workers 4 --bm25
```

`--bm25` 对相同的字符串使用默认参数运行 BM25Okapi。文档和问题均通过 `re.findall(r"\w+", text.casefold())` 分词。选取结果时使用 `np.argsort(scores)[::-1][:limit]`，即使得分为零也会选取。TiMem 可能返回更少的条目。这种归一化方式与 [LongMemEval 上游基线](https://github.com/xiaowu0162/LongMemEval/blob/main/src/retrieval/run_retrieval.py#L98-L102)直接按空格切分的做法不同。

## 哪些内容会写入记忆？ {#what-goes-into-memory}

两个适配器都把会话时间按 UTC 解读，同时用作事件时间和观测时间。每次调用都能看到所提供的全部历史记录，直至最后一份文档。索引不包含问答字段里的答案文本、相关性标记、主题标签或生成的摘要。

**LongMemEval-S** 为每道题新建一份记忆库。每个会话转成一份文档，消息之间用空格分隔。由于上游 ID 可能泄露相关性，文档按顺序编号。评测排除了 30 道应拒答的问题。双方模式保留全部消息，按标注的答案所在会话计分。仅用户模式只保留用户消息。一个标注为含有答案的会话，至少有一轮用户发言标有 `has_answer` 才计入。由此失去全部证据的 51 道题会被跳过。另有 58 份用户文档为空，BM25 在语料库中保留这些文档的位置，TiMem 跳过空文档的写入。

[清洗后的文件](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned)中，有 69 份符合条件的历史记录包含日期晚于提问时间的会话。其中一些会话恰好是答题所需的证据，涉及双方模式下的 41 道题和仅用户模式下的 40 道题。这些实验评测在所给语料库中检索的效果。有关历史可见性和更正的测试，见[离线回放](benchmarks.md)。

**LoCoMo** 为每段对话新建一份记忆库。保留说话人和发言原文，省略图像说明。可以将每轮发言作为一个来源，也可以用换行符把一个会话中的发言合并成一个来源。会话内用微秒级偏移量保留发言顺序。该文件的十段对话共包含 272 个会话、5,882 轮发言。

评测排除了 446 道对抗性问题和四道证据为空的问题。对于连在一起的 ID，脚本按空白字符或分号拆分，修复 `D` 前缀后多出的冒号，去重后只保留能解析的目标。数据中有一个格式错误的片段和三个未知的发言 ID。会话模式优先解析会话前缀，因此比单轮发言模式多保留了一道题。所需来源超过十个的问题仍计入分母，其中单轮发言模式有四道，会话模式有一道。
