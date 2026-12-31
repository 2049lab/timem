# 能凭原话中的几个词找到原始录音吗？ {#can-a-short-quote-find-the-original-recording}

[语音测试脚本](../../benchmarks/speech.py)把相同的 73 段音频分别写入两个新建的数据库，其中只有一个配置了本地语音识别器。从参考文本中取几个词，`Memory.search` 能找到对应的录音吗？

| 输入 | 获得转写的录音 | 词错误率 | 来源 R@1 | 来源 R@5 |
| --- | ---: | ---: | ---: | ---: |
| 仅音频 | 0/73 | 100% | 0/73 | 0/73 |
| 音频 + Whisper tiny | 73/73 | 11.30% | 65/73 (89.04%) | 68/73 (93.15%) |

两次测试都通过 `Memory.memories()`、`story.sources` 和 `Memory.content(ref)` 取回了 **73/73 段原始录音**，逐字节核对完全一致。未配置识别器时，所有转写都处于待处理状态。对这些空结果评分时，参考文本的 1,150 个词全部计为删除错误。启用自动语音识别（ASR）后，仍需进行 130 次词级编辑才能让转写与参考文本一致，另有 5 条原话在前五个结果中也没能找到对应的录音。

Whisper 从 73 段录音中生成了 101 个带时间标记的片段，其中 18 段录音各有多个片段。用同一份源码另做对照，把相同的转写按整段录音建立索引，结果同样是首位命中 65/73，前五位命中 68/73。早先的 0.6.0 测试中，首位命中为 66/73。在本次使用的源码版本上，对照结果未显示分段会降低总体命中率。要重复这项对照，请将 `asr` 替换为 `Recognizer(asr.version, asr.run)`，再在测试脚本的 `compare` 函数中注册识别器。

我们使用了整套 [clean 验证样本](https://huggingface.co/datasets/hf-internal-testing/librispeech_asr_dummy/tree/5be91486e11a2d616f4ec5db8d3fd248585ac07a)，取自 [LibriSpeech](https://www.openslr.org/12/)（CC BY 4.0）。样本包含一人朗读的三个英文有声书章节，共 481 秒。本次只测试用原话查找这批样本中的录音。结果无法估计在完整 LibriSpeech 测试集、会议、即兴口语或改写问题上的表现。也无法排除样本与模型训练数据重叠的可能。

## 在应用中使用本地语音识别 {#use-local-asr-in-an-application}

要获取带时间标记的片段，请在源码仓库中运行 `python -m pip install '.[speech]'` 安装。PyPI 上的 0.6.0 版支持整段转写。参照下方示例准备本地 faster-whisper 目录。SDK 要求权重、配置和分词器都已保存在本地磁盘上，不会自行下载模型。

```python
from timem import Memory, Recognizer, Stream

def index_recordings(database, model_dir, recordings):
    speech = Recognizer.whisper(model_dir, language="en")
    audio = Stream("audio", "audio", want=("transcript",))
    with Memory(database, streams=[audio], recognizers={"transcript": speech}) as m:
        for source, start, end, raw_bytes in recordings:
            m.add(stream="audio", source=source, at=start, end=end, content=raw_bytes)
        return m.memories()
```

把 Whisper 注册为 `transcript` 后，完整转写字符串会保存在 `m.get(ref).data["transcript"]` 中。依赖 `transcript` 的摘要生成器会收到这个字符串。如果 Whisper 返回可用的时间信息，同一次解码还会生成 `data["chunks"]`。每条带时间标记的记录都包含 `text`，以及相对录音起点的两个秒数偏移量 `start` 和 `end`。没有有效时间区间的词仍会保留文本。传入转写全文或完整的分块、字幕或片段列表即可跳过 ASR。识别结果为空时，转写保留待处理状态。

为录音指定起止时间，即可在录音内按时间搜索。命中结果的 `interval` 给出片段的绝对时间范围，`at` 和 `end` 仍指向整段录音的起止时间。如果没有提供录音时长，或片段时间超出录音范围，定位信息会保留相对时间，`interval` 则回退到整段录音的时间范围。例如，第五段样本录音长 29.4 秒。另一次检查中，提供这一时长后，搜索第 9 至 9.1 秒，只返回了六个片段中的第二个，即 `$.chunks[1] @ 6.72s–11.68s`。这些时间由模型估算，样本没有逐词时间标注。

省略 `language`，多语言模型就会逐段检测录音的语言。识别器只需创建一次，可在多次写入中复用。默认的缓存版本由模型文件、引擎版本和解码设置的哈希值决定。传入 `version="my-local-model-1"` 会跳过哈希计算。上述任一输入变化时，调用方负责更新版本。要用另一款识别器重新处理已有录音，请调用 `m.update(ref, want=("transcript",))`。

## 何时使用参考文本 {#where-the-reference-words-enter}

1. 只读取 `audio.bytes` 列。两个库都使用 `Stream("audio", "audio", want=("transcript",))`，写入原始字节，并以行号作为来源标识。合成时间戳相隔一分钟。写入时不提供时长、路径、标题、说话人、话题或字幕。基准测试只评估能否找回来源，不衡量时间戳的准确性。
2. 在其中一个库里，将 `Recognizer.whisper(path, language="en")` 注册为 `transcript`。[本地模型](https://huggingface.co/Systran/faster-whisper-tiny/tree/d90ca5fe260221311c53c58e660288d3deb8d356)用 4 个 CPU 线程逐段独立解码英文录音，采用 int8，束宽为 5，温度为 0，不使用语音活动过滤或提示词。识别器只能看到当前录音的字节。
3. 两个库都通过原件核验后，才读取参考文本的 `text` 列。对参考文本和转写结果都做 Unicode NFKC 规范化和大小写折叠，把弯撇号转换为 ASCII 撇号，再按英文字母和数字切词，保留词内撇号。数字和缩写保持原样。逐段计算词级 Levenshtein 距离，求和后除以参考文本的总词数。这里采用测试脚本自己的规范化规则。
4. 在每段规范化后的参考文本中央连续取三个词。如果两个窗口离中心一样近，选左边的。少于三个词时取全文。保留所有查询，包括含常用词的查询。调用 `memory.search(query, limit=5)`，不加过滤条件或重排器。只有目标来源的确切修订版本出现在首个片段或前五个片段中，才分别计为命中。同一段录音的多个片段可以占据多个名次。在其他录音里找到相同原话不计分。

## 在本地复现 {#reproduce-locally}

在源码仓库根目录下使用 Python 3.13。以下命令会安装可选依赖并下载公开文件。测试脚本使用前会校验全部五个文件的 SHA-256，运行时无需联网或 API 密钥。我们使用的环境是 macOS arm64、Python 3.13.13 和下方锁定的依赖版本。不同的 CPU 计算内核可能产生不同的解码文本。

```sh
set -e
d=build/v060/speech
mkdir -p "$d/tiny"
python3.13 -m venv "$d/venv"
"$d/venv/bin/python" -m pip install --only-binary=:all: \
  faster-whisper==1.2.1 ctranslate2==4.9.3 av==15.1.0 \
  numpy==2.5.5 tokenizers==0.23.3 pyarrow==26.0.1

hub=https://huggingface.co
data=5be91486e11a2d616f4ec5db8d3fd248585ac07a
model=d90ca5fe260221311c53c58e660288d3deb8d356
curl -fL "$hub/datasets/hf-internal-testing/librispeech_asr_dummy/resolve/$data/clean/validation-00000-of-00001.parquet" -o "$d/validation.parquet"
for file in config.json model.bin tokenizer.json vocabulary.txt; do
  curl -fL "$hub/Systran/faster-whisper-tiny/resolve/$model/$file" -o "$d/tiny/$file"
done

HF_HUB_OFFLINE=1 PYTHONPATH=src "$d/venv/bin/python" benchmarks/speech.py \
  "$d/validation.parquet" --model-dir "$d/tiny"
```

[多模态指南](media.md)提供了更小的示例，演示如何注册识别器并复用已有转写。
