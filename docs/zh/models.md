# 用模型辅助写入 {#let-a-model-help-with-writes}

模型可以为图像生成描述、转写录音，也能帮助判断新观察延续了哪次经历。这些功能可以分别启用。基础安装使用本地规则，无需账号或网络服务。

## 在本地试用 {#try-it-locally}

我们在搭载 Apple 芯片的 Mac 上测试了 Python 3.13 和 MLX-VLM 0.8.5。请选择可信的本地视觉语言模型。以下示例使用 [Qwen3-VL-4B-Instruct](https://huggingface.co/mlx-community/Qwen3-VL-4B-Instruct-4bit)。模型需要在 SDK 之外单独下载。

```sh
python -m pip install 'timem-core[mlx]' 'mlx-vlm==0.8.5'
hf download mlx-community/Qwen3-VL-4B-Instruct-4bit \
    --revision 2fd8dacbdb8f1e54b8c005f081ec5bf79c56376b \
    --local-dir build/v060/Qwen3-VL-4B-Instruct-4bit
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python examples/model.py --mlx build/v060/Qwen3-VL-4B-Instruct-4bit
```

请在源码仓库根目录运行最后一条命令。[示例](../../examples/model.py)画出一个蓝色圆形，只传入像素，两天后再补一条文字记录。程序会打印实际识别结果，并检查修改文字记录后能否回看修改前的内容。不带参数运行同一脚本，可以查看默认的测量结果。

```python
from timem import Memory, Model

def remember(folder, pixels):
    model = Model.mlx(folder)
    with Memory(model=model) as m:
        photo = m.add(stream="image", content=pixels, at="2025-04-01T12:00:00Z")
        m.add("The blue circle on white became the book cover.", at="2025-04-03T10:00:00Z")
        for story in m.memories():
            print(story.overview)
            for episode in story.episodes:
                print(episode.phase, episode.interpretation)
        return m.get(photo).data, m.content(photo)
```

**只为图片生成图注时**，用 `Memory(recognizers={"caption": model.caption})` 注册识别器，写入图片时传入 `want=("caption",)`。归组仍由本地规则处理。使用 `Memory(model=model)` 时，如果传入的图像字节没有附带文字描述，系统默认请求生成图注。显式指定 `want=("visual", "caption")` 还会测量像素。已有图注优先。URI 不会触发网络请求。生成的图注可能有误，可用 `m.content(ref)` 核对原图。

**处理音频时**，请安装 `timem-core[speech]`。[语音指南](speech.md)介绍了如何准备本地 Whisper 权重。获得授权后，可以把这两种输入写入同一份日志。

```python
from datetime import timedelta
from timem import Memory, Model, Recognizer, Stream

def open_journal(path, vision_dir, speech_dir):
    sight = Model.mlx(vision_dir)
    speech = Recognizer.whisper(speech_dir)
    return Memory(path, model=sight, recognizers={"transcript": speech}, streams=[
        Stream("camera", "image", read=("recorder",), lookback=timedelta(days=7)),
        Stream("recorder", "audio", want=("transcript",), read=("camera",),
               lookback=timedelta(days=7), limit=6),
    ])
```

提供转写全文或完整的已就绪文本轮次列表，即可满足转写请求，跳过语音识别。辅助归组的模型会读取由此得到的证据。视频可以使用已有图注、[画面测量结果](media.md)，也可以把静帧作为单独的带时间标记的图片传入。内置适配器每次调用处理一张图片，不推断人物身份、语音韵律或整段视频的含义。

## TiMem 如何核验模型建议的匹配 {#how-timem-checks-a-proposed-match}

假设第 1 条记录是“Unpack a telescope”（取出望远镜），新笔记是“Aim the instrument at Jupiter”（把仪器对准木星）。两段描述没有共同的关键词，适配器仍可以建立关联。

```json
{"previous": 1, "state": "same", "quotes": ["telescope", "instrument"]}
```

`previous` 按条目在本次提示词中的位置选择记录，从 1 开始计数。没有匹配时返回 `{"previous": 0, "state": "ongoing"}`。模型只看到摘录，不能指定数据库键。

建议匹配时，先引用选中的历史摘录，再引用新摘录。引文必须与摘录中的原文完全一致，包括大小写和空格。每条引文去掉首尾空白后的长度必须为 2–180 个字符。TiMem 会对照模型看到的摘录逐一核验，命中缓存时也会检查。引用其他条目或可见文本以外的内容会使整条回复失效。此时由本地规则处理归组。JSON 无效、字段未知或索引越界时也按同样方式处理。回调抛出异常时，写入会回滚。

两条有效引文能证明这些词出现过，无法证明两次经历属于同一段记忆。如果识别出的标题冲突，例如 `《Dawn》` 与 `《Dusk》`，或编号不同，例如 `X17` 与 `Y19`，匹配建议会被拒绝。本地规则精确匹配的标题或编号优先。旧版适配器可以省略 `quotes`，此时两段文字除了说话人或交谈对象外，还需有共同的文本线索才能建立关联。

| 模型建议的 `state` | 对归组的影响 |
| --- | --- |
| `same` | 匹配获采纳后，即使间隔超过两小时，相关片段仍可归为同一次经历。 |
| `continued` | 将后续观察接回这段记忆。经历的边界仍由常规时间窗口决定。 |
| `changed` | 标记关键进展。短对话中的变化仍可保留在同一次经历内。 |
| `uncertain` | 暂不确认这条记录，当前经历仍指向最近一次有证据支持的经历。 |
| `ongoing` | 沿用常规归组规则。 |

模型建议的状态和经历所处的阶段回答不同的问题。例如，经历的阶段可能仍是 `started`，即便模型已经报告 `changed`。如果没有获采纳的前序匹配，`same` 和 `continued` 都会回退到 `ongoing`。参见[经历如何演变](architecture.md)。

文本判断会跳过带有明确话题、结构化读数、处理器引用或整份原件测量结果的片段，也会跳过待处理或不确定的片段。用 `m.memories()` 取得未经截断的历史后，可查看 `episode.interpretation`，了解一次经历中最后一条可用的判断。其中包含模型版本、状态、证据链接和可选的前序链接。即使没有前序链接，本地规则也可能已经建立关联。用 `m.trace` 查看处理器引用。模型返回的引文不会写成新的日志条目。

## 模型可以读取哪些内容 {#what-a-model-may-read}

启用 `model=` 后，未单独配置的流可以在当前用户的日志内跨流比较，默认回看 365 天。显式配置的流使用各自的 `read`、`lookback`、`limit` 和 `guide`。声明为 `Stream("notes")` 的流默认只能与自身的历史比较。设置 `limit=0` 时只传入新片段。每次判断的输入额度与处理器的提示额度独立计算。

模型最多接收 16 条严格早于当前记录且已就绪的历史摘录，每条最多 256 个字符，另可读取当前片段的前 1,200 个字符。历史记录较长时，近期证据和按相关性排序的匹配结果共用这些名额。如果当前流有权读取所有流，模型还可以回看最佳匹配中符合条件的重点片段。历史来源的结束时间必须早于当前来源的开始时间，即使[带时间标记的对话轮次](sequences.md)只占整段录音的一部分也一样。条目按来源结束时间从新到旧排列。处理器间接引用的来源和最早参与生成结果的事件也必须在允许范围内。提示词包含流名和时间戳。模型回调应使用可信代码。需要独立撤销访问权限的数据应分文件存放。流策略限制模型输入和处理器读取范围，应用仍需自行鉴权。

模型调用在 SQLite 写入事务内同步执行。SDK 按用户、模型版本和完整提示词缓存判断。更正一条记录可能改变后续提示词，产生额外调用。输入完全相同的重试会复用缓存结果。读取历史时，SDK 不会执行调用方提供的生成回调。如果需要重建过去的快照，配置匹配的模型后可以复用精确命中的缓存判断。找不到匹配的缓存时则使用本地规则。因此，将观测时间回填到更早的时点或更改策略都可能改变重建结果。写入删除标记后，早期修订、模型输出和原始字节仍会保留。

## 接入其他模型 {#bring-another-model}

任何同步后端都可以实现相同的双参数接口。接口接收文本和可选的图像字节，以字符串形式返回生成结果。纯文本后端遇到不支持的图片时应返回空字符串，让图片保持待处理状态。版本号应与权重、解码方式和配置对应。下面的适配器需要调用方提供一个本地文本生成函数。

```python
from timem import Memory, Model

def open_text_journal(complete):
    def generate(prompt, image):
        if image is not None:
            return ""
        return complete(prompt)
    return Memory(model=Model("local-text-v1", generate))
```

使用远程服务前，必须获得发送所选摘录和图片的明确授权。本地 MLX 初始化时会计算模型文件的哈希值，除非显式提供 `version=`。模型行为改变时，请更新版本。沿用原来的流策略进行常规读取时，即使日志是由模型辅助写入的，也可在不加载权重的情况下打开。写入时需要匹配的配置。如何换用新模型重建日志，请参见[升级指南](releasing.md)。

[实测结果](model-evaluation.md) · [架构](architecture.md) · [处理器示例](processors.md)
