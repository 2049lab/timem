# 从录制内容追溯证据 {#from-a-recording-to-its-evidence}

将获准读取的原始字节传给 `content`，已有的图注、转写或测量结果放在 `data` 中。SDK 不会打开 URI。只用 Python 就能[运行示例](../../examples/media.py)。

```sh
PYTHONPATH=src python examples/media.py
```

即使还没有人做过转写，录音中的时间信息也可能很有用。示例生成两个音调，测量一段静音的时长，并复用操作人员提供的字幕。两个音调的名称都来自字幕。

本地图注生成器的用法见[模型指南](models.md)，离线转写见[语音指南](speech.md)。[序列示例](sequences.md)展示了如何给带时间标记的对话轮次附上从同一段录音中测得的变化。

## 在本地试用 OCR，无需外发图片 {#try-ocr-without-sending-an-image-anywhere}

[本地 OCR 示例](../../examples/local_ocr.py)在内存中画出一张标签，让识别器读取图像像素，再从生成的记忆追溯到原图。测试样本不依赖本机字体、图像库或文件。

```sh
PYTHONPATH=src python examples/local_ocr.py
```

示例按以下顺序选择第一个可用的识别器，不会下载任何内容。

1. 本机已安装 `tesseract` 可执行文件和英文语言数据。请确认 `tesseract --list-langs` 的输出包含 `eng`。命令使用 `--psm 7` 从图片中读取单行文字。
2. 如果 macOS 上没有安装 Tesseract，则通过 `osascript` 调用系统内置的 Vision 文本识别器。标准输入只传递图像字节。

第一张照片没有文本字段。写入时指定了 `want=("ocr",)`，因此 SDK 会执行本地回调。识别成功时，示例会打印引擎名称、`ready $.ocr` 和实际识别出的文字。如果引擎缺失、执行失败或未识别到文字，示例会显示一条待处理记录，并检查原图是否仍可读取。识别错误的文字也会保留，供人工复核。

第二天又收到一张扫描图，像素与第一张不同，且已提供 `data={"ocr": "CEDAR BOX 42"}`。回调次数保持不变。如果首次识别结果与标签一致，`m.memories("cedar box")` 会把两张扫描图和一条将箱子搬到阁楼的笔记关联起来。写入时没有指定话题。示例还会在后续写入完成后调用 `m.memories(as_of=day_one)`，并将 `m.content(segment.ref, as_of=day_one)` 的结果与第一张原图核对。

## 只请求缺少的结果 {#request-only-what-is-missing}

```python
from timem import Memory, Recognizer

def first_line(words):
    return words.splitlines()[0]

model = Recognizer("first-line-1", first_line, requires=("transcript",))
with Memory(recognizers={"summary": model}) as m:
    ref = m.add(
        stream="video",
        uri="camera:trial",
        at="2025-04-01T10:00:00Z",
        end="2025-04-01T10:00:10Z",
        data={"subtitles": [{"start": 2, "end": 4, "text": "Open the valve."}]},
        want=("summary", "frames"),
    )
    data = m.get(ref).data
    assert data["summary"] == "Open the valve."
    assert data["pending"]["frames"] == "unavailable"
    assert m.search("valve")[0].status == "ready"
    pending, = m.search("frames")
    assert pending.ref == ref and pending.status == "pending"
```

`recognizers` 中的每个键对应一项输出。每个函数按声明顺序接收输入，返回一个 JSON 值。默认输入是 `content`，即原始字节。例如，要接入本地语音模型，可将 `Recognizer("speech-3", transcribe)` 注册到 `"transcript"`，其中 `transcribe(raw_bytes)` 返回字符串。自定义识别器也可以替换内置测量方法。

- 显式指定 `want` 时，只选择列出的输出及其依赖项。单独注册语音模型不会触发转写。
- 已提供的值优先。完整的 `chunks`、`subtitles` 或 `segments` 列表可以满足对转写的依赖。每行都需要非空白文本，可以直接是字符串，也可以放在 `text` 或 `content` 字段中。只要有一行处于待处理或不确定状态，整个列表就无法替代完整转写。原始各行的角色和时间码都会保留。
- 如需让结果可搜索，请提供 `caption`、`transcript`、`ocr`、`summary`、`labels`、`tags`、`subtitles`、`segments` 或 `annotations`。例如，`{"annotations": [{"label": "valve", "seconds": 3}]}` 会生成来源定位信息。带时间标记的行可以用 `start` 和 `end` 指定起止秒数。为尚未确认的标注加上 `"status": "uncertain"`。其他输出保留在 `m.get(ref).data` 中，供[自定义处理器](processors.md)使用。

### 检查还有哪些内容待处理 {#check-what-remains-unprocessed}

只提供 URI 即可保留来源引用。如果没有可用的解读，内置处理器会留下一条 `pending` 片段。显式请求某项输出后，可在 `m.get(ref).data.get("pending", {})` 中按输出名称检查失败原因。同一段录音的转写仍可能缺失，测量结果却已就绪。

| 情况 | 结果 |
| --- | --- |
| 未提供请求所需的字节 | `unavailable` |
| 识别器抛出 `PermissionError` 或 `FileNotFoundError` | 分别为 `denied` 或 `missing` |
| 识别器返回 `None` 或空白文本 | 结果待处理，注明输出为空 |
| 没有识别器或解码器能生成所需结果 | 结果待处理，注明原因 |
| 依赖项出现循环或回调发生其他错误 | 写入回滚 |

如果字节已存入日志，请在打开日志时补上缺少的识别器，再调用 `m.update(ref, want=("transcript",), observed_at=...)`。如果字节尚未保存，还需传入 `content=raw_bytes` 和需要保留的上游数据。空识别结果也会被缓存。识别器行为改变时，请更新其版本。读取日志不会触发识别。

## 对齐同一次录制的独立轨道 {#match-independent-tracks-of-one-recording}

从同一次录制中提取的多条记录应使用相同且稳定的 `uri`，并为每条记录分别指定流和来源标识。下面的例子中，相机拍下静帧的时刻落在第二轮发言内。

```python
from datetime import datetime, timedelta, timezone
from timem import Memory

start = datetime(2025, 4, 1, tzinfo=timezone.utc)
second = timedelta(seconds=1)
turns = [
    {"start": 0, "end": 10, "text": "Prepare the lamp."},
    {"start": 10, "end": 20, "text": "Open the shutter."},
]
with Memory() as m:
    clip = m.add(stream="audio", source="speech", uri="capture:7",
                 at=start, end=start + 20 * second, data={"chunks": turns})
    still = m.add("Violet stripe", stream="image", source="frame-12",
                  uri="capture:7", at=start + 12 * second)
    episode, = m.recall("violet", limit=2).episodes
    words, picture = episode.segments
    assert words.ref == clip and picture.ref == still
    assert words.text == "Open the shutter."
    assert words.interval == (start + 10 * second, start + 20 * second)
    assert words.at == start
```

`timeline()` 和 `recall()` 可以把已就绪的时间点与覆盖该时刻的区间一起展示，二者来自不同的音频、转写、视频或图片流。它们必须属于同一用户，且录制 URI 和话题都相同。两边都没有话题也视为相同。区间包含起点，不包含终点。多个区间重叠时，优先选择最早结束的区间。按时间匹配不会建立引用或永久合并记录。自定义时间范围见[证据区间](processors.md)，历史记录的可见性见[架构](architecture.md)。

## 本地测量 {#local-measurements}

未显式指定请求时，音频、图片和视频字节通常分别选用 `acoustic`、`visual` 和 `frames`。如果已注册图注生成器，没有文字描述的图片会优先使用它。传感器样本选用 `motion`。仅凭这些测量结果，无法识别说话人、物体或活动。

| 输出 | 输入 | 测量内容 |
| --- | --- | --- |
| `acoustic` | 8、16、24 或 32 位整数 PCM WAV | 时长、归一化峰值和均方根值（RMS）、电平分区、静音时长、起音点及起音间隔中位数 |
| `visual` | 单张图片 | 宽度、高度、RGB 通道均值、归一化亮度和 8 × 8 RGB 采样网格 |
| `frames` | 视频字节 | 每隔一秒测量一帧，最多保留 120 帧带时间戳的 32 × 32 画面测量结果 |
| `changes` | 有序的 `frames` | 每对相邻帧的 RGB 平均绝对差除以 255，有采样网格时使用网格 |
| `motion` | 标量 `samples` 或三轴 `xyz` | 各窗口的均值、总体标准差、均方根值，以及可选的阈值跨越记录 |

WAV 音频按约 50 毫秒分块，合并各声道的能量。RMS 低于满量程的 0.01 时为静音，达到或超过 0.25 时为强音，其余为活跃。离开静音状态时记为一次起音，如果首块就不是静音，也记一次起音。阈值附近的短暂变化可能产生额外的分界点。保留前 256 个分区和前 256 个起音点，`omitted` 记录其余分区的数量。使用 `m.content(ref)` 可取回某次修订的原始字节。

对于带简单 `P6` 文件头、最大值为 255 的二进制 PPM 图片，只需 Python 即可读取。运行 `python -m pip install 'timem-core[image]'` 后，可通过 Pillow 读取 JPEG、PNG、WebP、GIF 和 BMP。图片最多 2,500 万像素。只读取第一帧并转为 RGB，忽略透明通道和 EXIF 方向信息。亮度由各 RGB 通道均值加权计算，是相对值。

处理视频时，请安装可选的 `ffmpeg` 可执行文件，确保能在 `PATH` 中找到它。输入字节通过管道传给解码器，解码第一个视频流。解码器只接受管道输入，超时时间为 20 秒。某些封装格式要求能在输入中随机定位。解码失败时，请求保持待处理状态。采样可能漏掉短暂事件。请求 `want=("changes",)` 可以同时计算画面测量值和帧间差异。也可以把已有的 `visual` 结果按顺序组成列表，作为 `data["frames"]` 传入，这样无需重复解码就能比较一组照片。如果提供了一对可比较的帧，处理器也能直接为差异建立索引，无需另存 `changes` 数组。参见[序列证据](sequences.md)。

```python
from timem.media import motion

signal = motion({"xyz": [[0, 0, 1], [3, 4, 0], [0, 0, 1]],
                 "hz": 2, "window": 0.5, "threshold": 2})
assert signal["changes"] == [
    {"start": 0.5, "state": "high"},
    {"start": 1.0, "state": "low"},
]
```

采样点等间隔分布。三轴输入会转换为向量的模。提供 `hz` 后，时间轴以秒为单位，默认窗口为一秒。省略时，横轴为样本索引。此时默认以整批样本为一个窗口，若指定了阈值，则默认每个窗口只取一个样本。末尾不足一个窗口的样本也会参与计算。窗口均值达到或超过阈值时，状态为高。

## 缓存与修订 {#cache-and-revisions}

SDK 写入时会将原始字节、来源输入和派生的 JSON 数据按用户隔离存入 SQLite。缓存键包含输出名称、算法版本、按顺序排列的依赖项名称，以及实际输入的哈希值。更正图注无需重新测量音频。凡是会影响结果的语言、校准或提示词设置，都应声明为显式依赖项，或者在设置变化时更新版本。识别器对相同输入应产生确定的结果。回调在外部产生的副作用无法随 SQLite 事务一起回滚。

使用 `m.update(ref, data=..., observed_at=...)` 提交更正后的**完整**上游数据，或使用 `m.update(ref, want=("summary",), observed_at=...)` 请求另一项分析。替换原始字节时会清除旧标注，除非同时重新提供这些标注。已有观察会保留各自的结果。请将敏感媒体存放在受保护的数据库中。逻辑删除后，历史修订、原始字节和缓存输出仍可能保留。
