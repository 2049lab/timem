# 用本地 BGE 为候选段落打分 {#score-candidate-passages-with-local-bge}

[可选的打分器](../../benchmarks/bge.py)在 CPU 上运行，用英文编码器比较问题与 TiMem 选出的段落。加载和打分时只读取本地文件。标准版 SDK 不依赖模型。

## 首次准备 {#prepare-once}

在能联网的机器上，进入源码仓库根目录，运行以下命令。示例使用 Python 3.13，依赖版本与验证时一致。模型和运行环境放在 Git 忽略的 `build/` 目录中。

```sh
python3.13 -m venv build/bge-env
. build/bge-env/bin/activate
python -m pip install numpy==2.5.5 onnxruntime==1.32.0 tokenizers==0.22.2
mkdir -p build/bge
base=https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a
curl -fL "$base/onnx/model.onnx" -o build/bge/model.onnx
curl -fL "$base/tokenizer.json" -o build/bge/tokenizer.json
```

如果目标机器无法联网，请先用 `python -m pip download` 为相同的 Python 版本和平台准备兼容的 wheel 包，再将两个模型文件和存放 wheel 包的目录一起复制过去。安装时，在 `python -m pip install --no-index --find-links WHEELS` 后加上前面三个包的名称和锁定版本。

[模型卡](https://huggingface.co/BAAI/bge-small-en-v1.5)介绍了这款采用 MIT 许可证的编码器。工厂函数在解析两个文件前会分别校验 SHA-256 摘要。`model.onnx` 可以直接放在模型目录中，也可以放在其 `onnx/` 子目录中。

| 锁定版本的文件 | SHA-256 |
| --- | --- |
| [model.onnx](https://huggingface.co/BAAI/bge-small-en-v1.5/blob/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a/onnx/model.onnx) | `828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35` |
| [tokenizer.json](https://huggingface.co/BAAI/bge-small-en-v1.5/blob/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a/tokenizer.json) | `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66` |

## 离线验证并接入 Memory {#verify-offline-and-use-with-memory}

从源码仓库根目录运行，让 Python 可以同时导入示例模块和 SDK。同一信任范围内的多次查询可以共用一个打分器。

```sh
PYTHONPATH=src:benchmarks python - <<'PY'
from bge import make_similarity
from timem import Memory

score = make_similarity("build/bge")
question = "Where is the spare key?"
passages = ("I left the spare key in the blue envelope.", "The train leaves at noon.")
scores = score(question, passages)
assert len(scores) == 2 and scores[0] > scores[1]

with Memory(similarity=score) as memory:
    memory.add(passages[0], source="key")
    memory.add(passages[1], source="train")
    story = memory.recall(question, limit=1)
    assert [ref.source for ref in story.sources] == ["key"]
    print(story.sources)
PY
```

回调接收问题和一组有序段落，按原顺序返回每个段落与问题的余弦相似度。TiMem 将相似度与本地排序结果结合。回调只能看到传入的候选文本。即使某段文字与问题相关，只要它不在候选集中，模型就无法为它打分。

## 复现开发集测试 {#reproduce-a-development-run}

断网前先准备好指定版本的[公开数据集](public.md)。使用单个工作进程，保持模式、数据划分和数量上限一致，比较传入和省略 `--model-dir` 的结果。要快速检查，可在两次 LoCoMo 测试中都加上 `--shard 0/5`。

```sh
PYTHONPATH=src python benchmarks/public.py locomo-turn build/locomo10.json --split dev --limit 10
PYTHONPATH=src python benchmarks/public.py locomo-turn build/locomo10.json --split dev --limit 10 --model-dir build/bge
PYTHONPATH=src python benchmarks/public.py lme-both build/longmemeval_s_cleaned.json --split dev --limit 10 --model-dir build/bge
```

编码器只读取每条输入的前 512 个词元，含特殊词元。它提取 384 维 CLS 向量，归一化到单位长度。查询与文档采用相同的编码方式，不加提示词。截断位置之后的文本不会影响向量，因此为整段长会话打分与逐轮打分的结果可能不同。基准测试衡量来源检索能力，编码器不生成答案。

打分器最多在内存中保留 4,096 个段落向量，以原文的摘要值为键。向量不会写入磁盘，但仍可能包含敏感信息。需要从内存中清除数据时，请释放打分器。在 TiMem 中删除来源不会清除这个独立缓存里的向量。
