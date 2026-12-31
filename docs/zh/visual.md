# 能凭描述找回原始照片吗？ {#can-a-description-retrieve-the-original-photo}

[图像检索评测脚本](../../benchmarks/visual.py)为 [COCO 2017 验证集](https://cocodataset.org/#download)中的 48 张真实照片建立索引。每张照片留出四条不同的人工图注，用作查询。每次查询面对的都是同一批 48 张候选照片。只有返回原始照片的确切来源引用，才算命中。

## 结果 {#results}

| 写入时可用的文本 | 图注数 | 平均词数 | R@1 | R@5 |
| --- | ---: | ---: | ---: | ---: |
| 仅像素测量结果 | 0 | — | 0/192 (0%) | 0/192 (0%) |
| 单独预留的一条人工图注 | 48 | 10.0 | 98/192 (51.04%) | 115/192 (59.90%) |
| Qwen3-VL-2B-Instruct, 4-bit MLX | 48 | 27.8 | 133/192 (69.27%) | 156/192 (81.25%) |

本地图像处理器可以测量尺寸、亮度等属性，但无法给出照片中物体或动作的名称。两种返回上限下，各组未能返回任何来源的查询次数保持不变。无图注组有 192 次，人工图注组有 57 次，生成图注组有 15 次。按空白字符分词统计，模型生成的描述平均比单条人工参考图注更长，文本检索时可供匹配的词也更多。人工图注组仅供对照，其表现未必代表检索效果的上限。

这是本项目在公开数据上设计的小规模检索任务。每张照片对应的四条查询共享同一个目标。模型在训练时是否接触过 COCO 尚不清楚。这些数字无法证明图注准确，也无法说明模型在私人照片上的泛化表现。[跨日归组测试](revisit.md)用相同样本考察另一项能力。

## 如何隔离各组输入 {#how-inputs-stay-separate}

1. 不读取图注内容，按文件名的 SHA-256 摘要对验证集全部 5,000 个文件排序，取前 48 个。将每张照片的五条标注按数字 ID 排序，去掉首尾空白，把第一条留给人工图注组。若忽略大小写后该图注与任一查询相同，脚本会拒绝继续。
2. 每组都使用全新的内存数据库。把每张 JPEG 写入图像流，以序号作为来源 ID，人为设置相隔一天的时间戳。只有人工图注组会收到预留的图注。视觉模型组使用 `Memory(recognizers={"caption": model.caption})` 和 `want=("caption",)`。模型只接收图像像素和要求描述可见证据的[固定提示词](../../src/timem/inference.py)。SDK 将每张图片等比缩放至 768 × 768 像素范围内，生成温度为 0，输出上限为 128 个 token。
3. 全部写入后再查询。各组共用同一个本地文本检索器，不使用模型归组或评价答案。由于记忆中的证据按时间顺序展示，每个返回上限都要单独调用 `m.recall(question, limit=k).sources`。空结果计为未命中。

## 复现步骤 {#reproduce}

在源码目录下运行。第一组命令通过 HTTP 范围请求从官方压缩包中提取验证集图注文件，并下载 48 张 JPEG，然后运行两个对照组。后续离线运行时可省略 `--download`。

```sh
python3.13 -m venv build/visual-env
build/visual-env/bin/python -m pip install pillow==13.0.0
PYTHONPATH=src build/visual-env/bin/python benchmarks/visual.py build/v060/visual --download
```

视觉模型组使用搭载 Apple 芯片的 Mac 和 Python 3.13.13，将 [MLX 模型](https://huggingface.co/mlx-community/Qwen3-VL-2B-Instruct-4bit)固定为下方指定的修订版。SDK 计算出的模型版本为 `mlx/b70456765554ae4f5fbe77aa9ce4caaccc66ee0d498f844bc915ecd19e923a3b`。硬件和软件版本不同，模型输出也可能不同。

```sh
build/visual-env/bin/python -m pip install mlx==0.32.5 mlx-vlm==0.8.5 transformers==5.27.1 huggingface-hub==2.8.0 numpy==2.5.5
build/visual-env/bin/hf download mlx-community/Qwen3-VL-2B-Instruct-4bit \
  --revision 9c4f5209e57b31f4b9dfba735de3fb983739c9cc \
  --local-dir build/v060/Qwen3-VL-2B-Instruct-4bit
PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  build/visual-env/bin/python benchmarks/visual.py build/v060/visual \
  --mlx build/v060/Qwen3-VL-2B-Instruct-4bit
```

脚本会校验两份数据的 SHA-256。一份是 `captions_val2017.json`，另一份是将全部 48 张 JPEG 的二进制 SHA-256 摘要按样本顺序拼接所得的字节串。汇总结果以 JSON 格式输出。原始数据见 [COCO Captions](https://arxiv.org/abs/1504.00325) 和 [COCO 使用条款](https://cocodataset.org/#termsofuse)。本仓库不附带图片、图注或模型权重。
