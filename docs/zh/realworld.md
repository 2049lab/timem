# 音轨晚到后，能找回第一视角视频中的对应时刻吗？ {#can-a-late-audio-track-recover-the-moment-in-a-first-person-video}

[评测脚本](../../benchmarks/realworld.py)先逐帧独立生成图注，再补入保留原始录制时间的语音。TiMem 能把画面和口述内容对应到正确的时刻吗？补入音轨后，还能还原此前已经掌握的信息吗？

## 录像与参考时间 {#recordings-and-reference-times}

我们选用 [HumynLabs 亚太地区第一视角居家活动口述数据集](https://huggingface.co/datasets/humyn-labs/APAC-Egocentric-Residential-Voiceover/tree/aa83686ce5ed67808dc1dd2bafb78c581cd4e036)中前三段完整的 720p 预览视频，内容分别是做饭、洗碗和叠衣服，总时长略超 15 分钟。下载内容包括三段带声音、无字幕的视频和三个 WebVTT 文件，共 164,026,339 字节。

设备佩戴者边做动作边口述。发布方为这几段录像提供了 **125 个旁白区间**和 **49 个声音事件区间**。[数据集说明](https://huggingface.co/datasets/humyn-labs/APAC-Egocentric-Residential-Voiceover)没有确认每个时间戳是否都经过人工核验。我们沿用发布方给出的时间。语音区间标记的是说话的时间，可能只覆盖活动的一部分，也可能是在评论先前的动作。

HumynLabs 于 2026 年按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 许可发布数据。发布方说明已获得用于研究的同意，并提醒使用者避免识别个人身份。录像中有人的声音和住宅内部画面，请将媒体文件及生成的描述保存在本地。本仓库仅提供评测脚本和合成数据测试。

## 写入记忆的内容 {#what-goes-into-memory}

1. 从无字幕视频中取帧。对每个奇数秒，解码时间戳等于或晚于该时刻的第一帧，以毫秒为单位保留实际呈现时间戳。把图像等比缩放至 448 × 448 像素范围内，以质量参数 90 编码为 JPEG，再调用 `Model.mlx(...).caption`，使用 SDK 固定的视觉提示词生成图注。
2. 在本地对完整音轨单独运行 Whisper tiny，保留分段时间和识别出的词。解码语言设为英语，束搜索宽度为 5，温度为零，启用词级时间戳和语音活动检测，静音阈值为 500 毫秒。不把前文作为解码条件。整段文件识别可以利用后文，因此这里测量的是离线导入效果。
3. 为每段录像新建一个 `Memory` 实例。用 `ingest` 分两页导入，先写图注，再写语音转写。各模态分别为来源编号，每份来源都带有相对于视频起点的时间戳。任取一个 UTC 时间作为基准，模拟音轨晚到一天，使两批记录的获知时间相隔一天。根据来源时间可以定位回本地录像。媒体字节保留在数据库之外。脚本会检查数据库中每份来源的起止时间。
4. 默认运行时不提供录像标识。启用 `--recording-uri` 后，同一段录像中的全部来源都以原始 MP4 文件名作为 URI。文件名能提示大致活动，并表明哪些来源属于同一段录像，但不提供短语边界或具体画面与发言的对应关系。两次运行使用完全相同的识别缓存。
5. 评分程序在完成归组后才解析参考轨道。导入过程不使用字幕条目、发布方提供的转写、参考标注中的分段边界、主题标注或测试查询。

## 三项指标 {#three-measurements}

**经历归组。** 候选经历必须至少包含一份图像来源和一份音频来源。其时间区间从最早的来源开始时间延伸到最晚的来源结束时间。要判定候选经历与旁白区间匹配，两者的交集长度必须至少为并集长度的一半，并且在参考区间向前、向后各扩展一秒后，至少有一帧画面和一个音频片段的中点同时落入扩展后的区间。一秒的容差相当于取帧周期的一半，不改变区间重叠阈值。每段录像内采用最大一对一匹配，避免一条合并后的经历同时命中多个目标。汇总所有录像的计数后，F1 等于匹配数的两倍除以候选数与目标数之和。

时间基线把每个独立的语音片段与离其中点最近的画面帧配对。SDK 的主要测试使用 `timeline(gap=timedelta(seconds=2))`。由于 451 个相邻帧间隔中有 412 个略超两秒，另用 2.1 秒做敏感性测试。整段记忆的对照测试对 `memories()` 应用相同标准。即使无法满足短区间匹配标准，持续较久的记忆仍可能有用。

**找回对应时刻。** 将每条原始旁白或声音描述作为一条查询，去掉 WebVTT 格式和声音描述外的方括号。每次调用 `recall(text, limit=5)`，只要有一个返回来源的时间中点落在按上述方式扩展的区间内，即算命中。图像组读取历史上仅有图像的快照，语音对照组读取单独建立的纯音频记忆库，联合组的两条数据流共用五个来源引用名额。双轨命中要求同一次响应中的两种模态都命中。所有查询都保留，包括重复短语，以及对应区间内没有检测到语音的查询。按每段录像分别统计并忽略大小写，174 条字幕条目共有 137 种不同文本。同一表述可能对应多个时刻，而查询本身不含时间戳。声音描述只提供给检索器。该指标衡量时间定位能力，无法判定语义是否准确，或系统能否直接识别音效。

**回放。** 检查记忆和经历中按顺序排列的来源引用，分别与最初的纯图像快照以及在空库中按时间顺序导入两条数据流的结果对照。评分完成后，模拟更正第一段语音的时间戳，把它移到录像开始一小时后，再删除这段语音。检查当前分组是否只包含有效版本，并确认回放原始快照、更正后的快照以及重新执行转写文本查询时，都能重现先前的来源引用。最后这次变动是人为模拟的，不影响得分。

## 复现步骤 {#reproduce}

在搭载 Apple 芯片的 Mac 上使用 Python 3.13，从源码目录下载公开输入数据和本地模型权重。脚本会校验六个数据集文件的 SHA-256。无需 API 密钥或托管推理服务。[视觉模型](https://huggingface.co/mlx-community/Qwen3-VL-2B-Instruct-4bit)和[语音模型](https://huggingface.co/Systran/faster-whisper-tiny)合计约占 1.8 GB。

```sh
set -e
d=build/engine/real
python3.13 -m venv "$d/env"
py="$d/env/bin/python"
"$py" -m pip install mlx==0.32.5 mlx-vlm==0.8.5 transformers==5.27.1 \
    huggingface-hub==2.8.0 numpy==2.5.5 pillow==13.0.0 \
    faster-whisper==1.2.1 ctranslate2==4.9.3 av==15.1.0 \
    tokenizers==0.23.3 onnxruntime==1.32.0
PYTHONPATH=src "$py" benchmarks/realworld.py "$d" --download
"$d/env/bin/hf" download mlx-community/Qwen3-VL-2B-Instruct-4bit \
    --revision 9c4f5209e57b31f4b9dfba735de3fb983739c9cc --local-dir "$d/vision"
"$d/env/bin/hf" download Systran/faster-whisper-tiny \
    config.json model.bin tokenizer.json vocabulary.txt \
    --revision d90ca5fe260221311c53c58e660288d3deb8d356 --local-dir "$d/tiny"
PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    "$py" benchmarks/realworld.py "$d" --mlx "$d/vision" --whisper "$d/tiny"
```

两种设置都能直接用标准 Python 回放，无需重新运行模型。输出包含按数据集顺序合并三个识别缓存计算出的摘要。只比较摘要相同的运行结果。运行环境不同，模型输出可能不同。两次使用 Python 3.13.13 独立完成的本地识别得到相同摘要 `ced367ca08889ff6e1fa95364041aff425677710f926572e91d9acd8ba024f0f`。

```sh
PYTHONPATH=src python benchmarks/realworld.py build/engine/real
PYTHONPATH=src python benchmarks/realworld.py build/engine/real --recording-uri
```

要用完全相同的脚本和缓存与早期 SDK 对比，请将基线版本的包解压到 Git 忽略的目录中。

```sh
d=build/engine/real
mkdir -p "$d/baseline"
git archive f72fbacf52f70f247947dd1d8389e69058f62052 src/timem | tar -xf - -C "$d/baseline"
PYTHONPATH="$d/baseline/src" python benchmarks/realworld.py "$d"
PYTHONPATH="$d/baseline/src" python benchmarks/realworld.py "$d" --recording-uri
```

## 开发阶段的结果 {#development-results}

我们根据首次运行[基线版 SDK](https://github.com/2049lab/timem/tree/f72fbacf52f70f247947dd1d8389e69058f62052)的结果，开展了后续的录像对齐工作。所有对比使用同一批 454 条画面描述和 62 个语音片段。这是本项目在三段录像上自定义的任务，没有另留未见过的测试集。

| 方法 | 匹配数 / 候选数 | 精确率 | 召回率（共 125 条） | F1 |
| --- | ---: | ---: | ---: | ---: |
| 语音 + 最近帧 | 20/62 | 32.26% | 16.00% | 21.39% |
| 基线版，独立数据流 | 1/5 | 20.00% | 0.80% | 1.54% |
| 基线版，共享 URI | 1/5 | 20.00% | 0.80% | 1.54% |
| 当前版，独立数据流 | 1/4 | 25.00% | 0.80% | 1.55% |
| 当前版，共享 URI | 19/60 | 31.67% | 15.20% | 20.54% |

| 每次查询最多五份来源 | 旁白命中 | 双轨命中 | 声音事件命中 | 双轨命中 |
| --- | ---: | ---: | ---: | ---: |
| 当前版，仅图像 | 17/125 | — | 10/49 | — |
| 当前版，仅语音 | 29/125 | — | 3/49 | — |
| 基线版，独立数据流 | 36/125 | 2/125 | 10/49 | 1/49 |
| 基线版，共享 URI | 36/125 | 2/125 | 10/49 | 1/49 |
| 当前版，独立数据流 | 44/125 | 3/125 | 10/49 | 0/49 |
| 当前版，共享 URI | 44/125 | 19/125 | 10/49 | 4/49 |

共用时间基准有助于同时找回两条轨道的内容，但对判断两个时刻是否属于同一段长期记忆帮助有限。两个版本的 SDK 都没有任何一段完整记忆匹配上短暂的旁白参考区间。在经历归组上，简单的时间基线仍然领先。按中点判定，125 个旁白窗口中只有 42 个同时包含两种模态的观察记录。49 个声音事件中有 19 个这样的窗口。

归组窗口改为 2.1 秒后，当前版本使用共享 URI 时，60 个候选经历中仍有 19 个匹配成功。两种设置下，三段录像都通过了迟到数据、按时间顺序回放以及更正和删除检查。
