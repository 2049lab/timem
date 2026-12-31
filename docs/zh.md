# TiMem 中文上手

把一次对话、一段录音、一组传感器采样记在各自的时间线上。需要回忆一件事时，先读阶段概览，再点到当时的对话、照片和修订记录。

[40 秒原理视频](https://github.com/2049lab/timem/blob/main/docs/media/timem.mp4) · [本地评测](benchmarks.md) · [公开数据评测](public.md) · [应用接入](integrations.md)

## 安装与读写

需要 Python 和支持 JSON 函数的 SQLite。默认安装没有必需的第三方运行时依赖，基础示例可以离线运行。

```sh
python -m pip install timem-core
```

建议在新虚拟环境中安装 [timem-core](https://pypi.org/project/timem-core/)，在代码中用 `import timem`。[PyPI 上的 timem](https://pypi.org/project/timem/) 是另一个项目，同一环境混装会有冲突。

```python
from timem import Memory

with Memory() as m:
    ref = m.add("试做了一盏纸灯", source="草图")
    print(m.search("纸灯")[0].text)
    print(m.timeline()[0].summary)
    ref = m.update(ref, text="改用宽底纸灯")
    print(m.recall("纸灯").overview)
    print([v.text for v in m.versions(ref)])
    m.delete(ref)
    assert not m.search("纸灯")
```

`Memory()` 每次创建独立内存库。换成 `Memory("journal.db", user="reader")` 就能落盘。同一用户、同一条流里，稳定的 `source` 标识一份原始资料。相同内容重试会返回原引用，内容变化用 `update`。更新、删除需要当前版本的引用。旧引用仍能通过 `get` 查看，删除只在日志里加一条删除记录。

**旧格式 SQLite 库需要在新库回放。** 停止旧写入并备份，用原来的程序导出仍有权使用的原件和修订记录。另建数据库，按观测顺序导入，核对历史快照后切换。`rebuild=True` 只用于同一存储格式内重建处理结果，无法转换旧库。详见[升级说明](releasing.md)。

## 五分钟试一次检索策略

Atlas 先选了 SQLite，第二天改用 PostgreSQL。第三天有人建议试试 MySQL。
查最近的讨论和查已经做出的决定，各该返回哪条？

在 Linux 或 macOS 上，从 TiMem 源码目录运行[这个例子](../examples/coding_memory.py)。只用三条示例消息和临时内存库，不需要模型。下列功能需要当前源码或对应的安装包，0.8.0 尚未提供。

```sh
PYTHONPATH=src python examples/coding_memory.py
```

也可以在虚拟环境中用 `python -m pip install .` 安装，然后运行 `python examples/coding_memory.py`。

```text
Recent  [unknown] 建议：Atlas 可以尝试 MySQL。
With rules  [open] 建议：Atlas 可以尝试 MySQL。
With ranking  [decision] 拍板：Atlas 改用 PostgreSQL。
On Jan 1  [decision] 拍板：Atlas 使用 SQLite。
```

第二行只加了前缀规则，首条记录的标签变了。第三行优先选有决定的片段，同类中取最近一条。第四行用 `as_of` 回到 1 月 1 日。例子里同时设置了事件时间 `at` 和当时已知的时间 `observed_at`。

把配置导出，打开 `project.json`，将 `prefer_stages` 改成 `["open"]`，再运行一次。第三行会选中 MySQL。删掉这个偏好即可恢复按时间排序。

```sh
PYTHONPATH=src python examples/coding_memory.py --export > project.json
PYTHONPATH=src python examples/coding_memory.py --config project.json
```

配置可直接发给使用相同版本的同事。它包含流名、前缀规则和检索设置。分享前检查自己填写的规则文本。对方可以用 `Memory.from_config(path.read_text(encoding="utf-8"))` 读取。只改排序无需重建，改加工规则建议先用新库对比。

用 `PYTHONPATH=src python benchmarks/untagged.py --compare project.json --details` 对比默认和自定义配置在 [28 道固定问题](benchmarks.md)上的表现。两组共用相同的问题、历史时点和六条来源上限。检查 `missing` 和 `extra` 就能看到漏掉和多选的原件版本。题库使用纯文本，聊天前缀规则仍需用上面的三条消息验证。

也可以只对一次查询写 Python 函数。分数高的片段排在前面，同分保留原顺序。这里用 `any` 兼容没有发言或有多条发言的片段。

```python
from timem import Memory, Stream

project = Stream("project", "chat", rules=(("拍板：", "decision"),))
with Memory(streams=[project]) as m:
    choice = m.add(["拍板：Atlas 改用 PostgreSQL。"], stream="project", at="2025-01-02T12:00:00Z")
    m.add(["建议：Atlas 可以尝试 MySQL。"], stream="project", at="2025-01-03T12:00:00Z")
    hit, = m.search("Atlas", ranking="recent", limit=1,
                    reranker=lambda s: any(p.stage == "decision" for p in s.points))
    assert hit.ref == choice
    print(hit.points[0].text, hit.points[0].locator)
```

优先级只调整候选顺序。若没有决定，建议仍可能排第一。需要确切结论时要核对命中片段里的原话与标签。[检索参数、范围与限制](retrieval-pipeline.md)

## 一段记忆怎么长出来

5 月 3 日约好去河边练车，25 分钟后有人拍了张照片。5 月 10 日第一次独立骑行。中间还记了一件无关的小事。下面直接写入聊天、照片说明和日记，调用方没有给它们分组。

```python
from timem import Memory

with Memory() as m:
    m.add(["今天去河边教小满骑车吗？", "好，先扶着后座。"], at="2025-05-03T09:00:00Z")
    m.add("回家路上买牛奶。", at="2025-05-03T09:12:00Z")
    m.add(stream="image", at="2025-05-03T09:25:00Z",
          data={"caption": "在河边练骑车，我扶着小满的后座。"})
    diary = m.add("小满今天第一次不用我扶，自己骑了二十米。", at="2025-05-10T17:00:00Z")

    ride = m.memories("小满")[0]
    assert [e.phase for e in ride.episodes] == ["started", "changed"]
    assert [len(e.segments) for e in ride.episodes] == [2, 1]
    assert ride.current.segments[0].ref == diary
    assert len(m.timeline()) == 3
    assert m.recall("小满学骑车的事").sources == ride.sources
    print(ride.overview)
    parts = {s.link: s for e in ride.episodes for s in e.segments}
    for link in ride.highlights:
        print(parts[link].locator, m.get(link.ref).at)
```

| 写入 | 留下的证据 | 形成的记忆 |
| --- | --- | --- |
| 聊天 | 消息原文与轮次 | 练习的起点 |
| 买牛奶 | 便签原文 | 单独的一件事 |
| 照片 | 上游图注，可定位到 `$.caption` | “河边”“骑车”“后座”等线索把它接回第一次练习 |
| 日记 | 第二周原文 | “小满”“我扶”等线索和“第一次”提示变化，开启第二次经历 |

写入时，处理器先把原件拆成带定位的片段。相近且有关的片段组成一次经历（`Episode`），多次经历组成一段记忆（`Story`）。新片段里的线索也可以分别出现在同一段记忆的不同旧记录里。只有一段记忆符合时，才会用这些互补线索把新片段接回去。

`m.memories()` 用 `story.highlights` 里的原文引用生成带时间的概览。每次写入沿用上一版的引用，再加入新引用。起点、末尾两条、最近一次确认和最近一次确认的变化始终保留。其余引用各代表一组记录，起初每组只有一条。相同类型（普通记录、阶段起点、已确认的变化、未确定）的记录中，只要有三组大小相同，就合并最早两组，保留两者中较新的原文地址，记录数相加。因此引用数量随历史长度按对数增长。每个 `Link` 包含原件修订引用 `ref` 和片段编号 `part`，能定位到同一张表里的一条读数。

一段记忆最多返回一千个片段，概览引用指向的片段也在其中。历史更长时 `truncated` 为真。没入选的原文仍可通过 `m.recall(question)` 查找。提问结果能跨多段记忆，`highlights` 对应本次概览选中的摘录，数量取决于 `limit` 和 `budget`。这种跨记忆选集的 `current` 为 `None`。参见[长记录回查示例](retention.md)。

[运行完整例子](../examples/evolution.py)还可以看到一次分合。照片到得晚，起初聊天和日记分开。照片补到后，两次经历接了起来。后来发现日记把十二米写成了二十米，用 `update` 修正同一份日记。记忆仍有两次经历，回到修改前的 `as_of` 仍能看到二十米。真正发生第三次练习时才用 `add`。

## 点开一件事，看看它怎么发生

在 Linux 或 macOS 上，从源码目录运行 `PYTHONPATH=src python examples/timeline.py week.html`，在浏览器打开生成的文件。点「骑行进展」看一周的三个阶段。点「首次独骑」看照片、录音和运动记录分别说明了什么。切换到「关联图」，还能点回几天前的「练习平衡」。

每条泳道沿用一个 `Stream` 的名字。复合泳道也用相同的接口。[骑行示例](../examples/timeline.py)把它命名为「骑行进展」，用 `read` 指定能参考的流，用 `lookback` 指定时间范围。练习结束时写入一个触发记录，处理器在 `Finding.citations` 中选出实际用到的证据。也可以同时加上「睡眠变化」或「项目进度」，各自决定何时写入、如何解读。实线表示引用，虚线表示系统把记录归到了同一条主线。归组可能出错，不能据此推断因果。

已有数据可以用 `Path("timeline.html").write_text(m.visualize(), encoding="utf-8")` 导出。用 `user_id` 和 `as_of` 指定用户和历史时点。默认取最近 500 条可见片段，单次快照最多 1,000 条。页外引用只显示数量。文件包含可读的原文、来源标识和定位，后续删除或撤权不会使已导出的副本失效。请在本地妥善保管。

## 原件、识别与不确定性

传入 `content=` 可以保存原始字节，`uri=` 只保存地址。上游已经做过的转写、图注和标注放入 `data`。用 `want=` 指定需要的结果，缺少能力的部分保留 `pending`。内置可直接计算 WAV 响度和静音区间、图片色彩、视频抽帧变化、传感器窗口等。常用图片格式需要 `timem-core[image]`，视频需要本机 FFmpeg。语音转写、身份识别、场景解释等由接入的识别器承担。[多模态指南](media.md) · [本机 OCR](../examples/local_ocr.py)

当传感器或模型能提供结构化读数，同一对象、指标和单位会形成连续记录。`started` 表示开始，`continued` 表示后续经历，`changed` 表示出现变化。读数变化可以立即开启新阶段。`uncertain` 和 `pending` 会展示在历史里，`story.current` 指向最近一次有依据的经历。缺少这类经历时为 `None`。任意文本的关联靠词语、编号和时间启发式判断，可能误合或漏合。只问“她什么时候学会的”缺少指代线索，默认算法可能找不到。

[事件归组和跨日延续](evaluation.md) · [真实传感器补录](hapt.md) · [从事件定位原会话](events.md)

## 在一段录音里找到当时的画面

`at` 和 `end` 是整份素材的起止时间。转写里的 `start` 和 `end` 是相对素材开头的秒数。`segment.interval` 把它们换算成可以直接与其他流比较的时间。

```python
from datetime import datetime, timedelta, timezone
from timem import Memory

start = datetime(2025, 4, 8, 9, tzinfo=timezone.utc)

def t(seconds):
    return start + timedelta(seconds=seconds)

with Memory() as m:
    uri = "archive:stage/take-3"
    voice = m.add(stream="transcript", source="speech", uri=uri,
                  at=t(0), end=t(10), observed_at=t(12),
                  data={"chunks": [{"start": 2, "end": 4, "text": "转动棱镜。"}]})
    frame = m.add(stream="image", source="frame-3", uri=uri,
                  at=t(3), observed_at=t(3), data={"caption": "出现绿色光束。"})
    assert not m.search("棱镜", as_of=t(11))
    turn = m.search("棱镜", as_of=t(12))[0]
    assert turn.interval == (t(2), t(4))
    assert (turn.at, turn.end) == (t(0), t(10))
    assert set(m.recall("棱镜", as_of=t(12), limit=2).sources) == {voice, frame}
```

第 3 秒的画面先到。转写中的这句话在第 4 秒结束，整段录音到第 10 秒才结束，第 12 秒拿到转写，之后才能查到。`start` 和 `end` 查询参数按片段时间筛选。`as_of` 同时检查整份素材的结束时间和观测时间。

同一用户、不同媒体流可以共享同一录制的 `uri`。话题一致（也可以都为空）且时间重合时，`timeline` 和 `recall` 可以把画面和话语放到一起。配对只用于查看，不能证明因果。自定义处理器可以用 `Finding(..., span=(2, 4))` 标出相对秒数，`locator` 单独负责原文定位。参见[多轨时间说明](sequences.md)。

## 把照片、录音和后续变化连起来

在 Apple 芯片的 Mac 上可以用 MLX 跑本地视觉语言模型，语音转写可以用 CPU。先按[视觉模型指南](models.md)和[语音指南](speech.md)下载权重。下面的函数接收权重目录、照片和录音字节，以及录音结束时间。

```sh
python -m pip install 'timem-core[mlx,speech]'
```

```python
from timem import Memory, Model, Recognizer

def record(vision_dir, speech_dir, jpeg, wav, audio_end):
    model = Model.mlx(vision_dir)
    asr = Recognizer.whisper(speech_dir)
    with Memory(model=model, recognizers={"transcript": asr}) as m:
        photo = m.add(stream="image", content=jpeg, at="2025-04-01T12:00:00Z")
        m.add(stream="audio", content=wav, want=("transcript",),
              at="2025-04-01T12:05:00Z", end=audio_end)
        m.add("The blue circle on white became the book cover.", at="2025-04-03T10:00:00Z")
        for story in m.memories():
            for episode in story.episodes:
                print(episode.phase, episode.interpretation)
        return m.memories(), m.content(photo)
```

假设照片里有一个白底蓝圆。第一天，视觉模型给出图注，Whisper 把讨论转成文字。两天后，笔记说这个图案成了书封。写入笔记时，语言模型最多看到 16 条允许读取的历史片段，提出“延续哪一条、情况是否有变化”。

模型的建议在 `episode.interpretation` 中。`same` 表示同一次经历仍在继续，有充分依据时可以跨越通常的时间间隔。`continued` 建议将后续经历接回同一段记忆。`ongoing` 沿用通常的时间规则。模型也可以建议 `changed` 或 `uncertain`。程序检查时间、来源和原文依据，再决定如何归组。界面展示最终阶段时读 `episode.phase`。原图、转写、笔记和判断分开保存。更正笔记后，用 `as_of` 仍能查看更正前的版本。读取时无需调用模型。

如果只需要图注，可以用 `Memory(recognizers={"caption": model.caption})`，写图时传 `want=("caption",)`，归组仍走本地规则。上游已有图注或转写时，传入 `data` 即可复用。模型可能把不同的事串在一起。可查看[模型实测与失败案例](model-evaluation.md)。

## 先试试不打标签的回忆

只有最近的申请记录提到了项目名。问一次，看看能否从新申请号找到旧申请号，再追到最初被退回的原因。

```python
from timem import Memory

with Memory(user="blue") as m:
    first = m.add("申请 RX17 被退回，因为入口坡道太陡。")
    change = m.add([{"role": "user", "content": "新申请号 QX31 替换 RX17。"}])
    latest = m.add("海岸步道提交了 QX31。")

    question = "海岸步道的进展如何？"
    story = m.recall(question)
    print(story.overview)
    assert story.sources == (first, change, latest)
    print(m.get(story.sources[0]).text)
```

`m.recall(question)` 先找与问题相关的片段，再按需要沿编号、共同线索和引用继续查找，最多追两步。本例从 QX31 找到 RX17，再找到坡道太陡的记录。结果按事件时间排列。

`m.recall()` 不传问题时，先看近况和较早的节点。对经常出现的线索，近期保留细节，越远取样越疏，起点单独保留。输入一个更具体的问题，可以重新打开远处的记录。原文一直在，概览在读取时按需摘取。

例如，在长回复的末尾命中「备用钥匙」，概览会优先摘取相关句子并保留说话人。前一条若是提问，或两条记录有不同的说话人，五分钟内同一条流、相同话题且时间不重叠的相邻记录也有机会一起返回。这个关联只走一步，仍受用户、时间和访问范围约束。独立对话请用不同的流标识。

`limit` 控制最多选择多少片段。`overview` 默认最多 2,000 个字符，日期和换行也算在内。用 `budget` 调整上限。`truncated` 表示取样或摘录发生了裁剪。把概览交给模型时，应用仍可保留完整的 `episodes` 和来源 `sources`，按需回查。

共享句柄每次调用都传入经过应用验证的 `user_id`，省略时访问默认分区。也可以用 `Memory(user="blue")` 绑定一个用户，之后不能切到其他人。数据库文件未加密，宿主负责身份验证和访问控制。

## 一次讨论里的两件事

如果已经知道分组名，用 `m.recall(topic="灯会")` 精确筛选。`m.recall("灯会")` 把“灯会”当作查询词，也能找到其他分组里提到灯会的内容。两者可以一起用，例如 `m.recall("灯罩", topic="灯会")`。

```python
from timem import Memory, Stream

crew = Stream("讨论", "chat", rules=(
    ("做了", "action"), ("实测", "feedback"), ("改为", "turn"),
))
with Memory(streams=[crew]) as m:
    m.add(stream="讨论", topic="灯会", data={"messages": [
        {"text": "有风时怎么照亮小路？"},
        {"text": "做了一个高灯罩。"},
        {"text": "实测一吹就倒。"},
        {"text": "改为宽底座。"},
        {"text": "记得带茶。", "topic": "野餐"},
        {"text": "谁来做风测试？"},
    ]})
    m.add(stream="image", topic="灯会", uri="file:lamp.jpg")
    story = m.recall(topic="灯会")
    assert "带茶" not in story.overview
    print(story.overview)
    for segment in story.episodes[0].segments:
        for point in segment.points:
            print(point.stage, point.text, point.locator)
        original = m.get(segment.ref)
```

首个问句作为起因，之后的问句标记为未决点。自定义前缀识别行动、反馈和转折。显式传入的 `stage` 优先，无法判断时保留 `unknown`。带茶归到野餐，未提供描述的照片保留原地址与 `pending` 状态。

## 让一条流按需参考另一条流

```python
from datetime import timedelta
from timem import Finding, Memory, Stream

def decide(event, ctx):
    checks = ctx.recall("风测试", streams="风测试", limit=1)
    if checks and checks[0].text == "风测试通过":
        return Finding("可安排彩排", citations=(checks[0].link,))
    return Finding("等待测试通过")

streams = [
    Stream("风测试", "activity"),
    Stream("复核", processor=decide, read=("风测试",), lookback=timedelta(hours=2)),
]
with Memory(streams=streams) as m:
    m.add("是否彩排", stream="复核",
          at="2024-04-03T12:00:00+08:00", observed_at="2024-04-03T12:00:00+08:00")
    test = m.add("风测试通过", stream="风测试",
                 at="2024-04-03T11:30:00+08:00", observed_at="2024-04-03T14:00:00+08:00")
    print(m.recall(stream="复核", as_of="2024-04-03T13:00:00+08:00").overview)
    result = m.search(stream="复核")[0]
    assert result.text == "可安排彩排"
    assert m.trace(result)[1].ref == test
    m.delete(test)
    assert m.search(stream="复核")[0].text == "等待测试通过"
```

11 点半完成测试，下午 2 点才拿到报告。查下午 1 点的快照，当时仍在等结果。查现在的复核，报告已纳入判断。删除报告后，判断也跟着回退。

- `at` 和 `end` 表示事件区间，`observed_at` 表示何时知晓。回填旧事时，只有确知当时已获得材料，才把观测时间填到过去。时间都要带时区，读出统一使用 UTC。
- `as_of` 限制当时可见的证据。查询参数 `start`、`end` 只筛选与窗口相交的片段。追溯历史片段时，给 `trace`、`get` 传入同一个 `as_of`。
- `ctx.history()` 看本流，传流名或元组可看指定流，传 `"*"` 看允许的全部流。只读当前用户的材料，所引原件必须在本次输入开始前就已结束。一次处理共享读取额度。
- `ctx.recall()` 与 `ctx.history()` 共享权限、时间窗和额度。前者按相关性查，后者按时间查。用 `citations` 只展示有用的证据。即使某个查询一条都没查到，回填也能触发重算。
- `timeline` 默认按共享内容、引用和两小时间隔分组。同时发生的两件事可以分开。
- `search` 优先匹配原文，多词查询未命中时会尝试直接线索。要求严格包含子串时用 `literal=True`。
- 检索使用词、相邻汉字和编号等本地线索。换种说法可能漏掉，重名也可能带回无关记录。相关片段只表示值得查看。`trace` 单独追溯处理器的实际引用。
- 正常写入保留每个判断的生效区间。回填观测时间、重建处理规则及部分批次的中间时点，仍可能需要用当前代码回放。

## 可选的相似度打分

当提问和记录的措辞差异很大时，可以用 `Memory(similarity=score)` 接入自己的打分函数。`score(question, passages)` 按原顺序为每个候选片段返回一个有限数值，分数越高表示越相关。返回 `None` 可以跳过单个片段。

应用调用 `m.recall(question)` 或 `m.memories(question)` 时，打分函数可以收到问题和可见候选文本。用户、话题、流和时间范围在打分前生效。处理器的 `ctx.recall(question)` 不会触发打分函数。

每次排序最多取 64 条初选文本和最近 1,024 段可见记录，去重后每批最多 64 条，最多调用 17 次。打分函数能看到的内容可能包含用户完整发言和前一句对话，远多于最终返回的 `limit`。打分函数内不能再次调用 `Memory`。使用外部服务前，先确认它有权接收这些文本。可参考[本地打分示例](processors.md)和 [BGE 英文模型接入指南](bge.md)。

## 从回答回到原话

`m.recall("2025年3月7日讨论了什么？")` 也会查当天结束的记录，原话里不必写出日期。支持公历年月和具体日期，按 UTC 解释。要严格限定时间范围，传 `start` 和 `end`。

用 `story.overview` 直接给模型提供上下文。需要引用时，遍历同一次召回的 `story.passages`。每项的 `text` 是实际显示的原话，`locators` 指向显示的部分，`truncated` 表示有内容被裁剪。用 `m.get(p.link.ref, as_of=cutoff)` 按相同用户和时点打开原件。[完整示例](reader.md)

## 接入已有应用

上游已经切好片段时，直接传一页 `m.ingest(host.segments(user))`。只有原件时，传 `m.ingest(host.items(user))`。同一批素材选一条路径。两者一起传入时，只索引获准的片段，按同版本原件的时间校准媒体毫秒偏移。

```python
from timem import Memory

def read_page(host, user):
    with Memory(user=user) as m:
        m.ingest(host.segments(user, page_size=50))
        return [(hit.text, m.locate(hit)) for hit in m.search()]
```

支持语音转写、AI 会话、笔记、参考文档、图片、录音、视频和文件。[八种输入格式](integrations.md)的 `kind/subtype` 直接作为流名。可从 `m.locate(hit)` 取回原件 ID、消息位置、文件编号、毫秒区间或 Blob ID。应用负责鉴权和翻页。上游已提供的识别结果会复用，缺少识别能力时保留待处理状态。参考文档与文件可检索，不能覆盖本人经历的当前状态。

导入后保存返回的引用。每条消息和每个已切好的条目各有一个引用，其他原件按件返回。用 `revision=` 标识新修订，`observed_at=` 指定何时获知。片段重切后不再出现的条目需要显式删除。没有稳定定位时，片段序号与条目顺序也参与身份计算。可运行[跨流修订示例](../examples/observations.py)查看一张迟到的照片怎样改变之前的关联。

需要独立可见、订正或删除的帧和片段各用一条 `Change`。让连接器为每份原件分配稳定的 `source` 和单调递增的 `revision`。会变的分组名放进 `data`，避免换组后丢失来源身份。整页导入成功后再推进上游游标。用 `to_json` 将概览、证据和定位信息交给界面，用户展开时再按引用取原件。

```python
import json
from timem import Change, Memory, to_json

with Memory(user="reader") as m:
    page = [Change("notes", "n4", revision=7, at="2024-04-03T12:00:00Z",
                   text="换了宽底灯罩", topic="灯会")]
    refs = m.ingest(page)
    assert m.ingest(page) == refs
    story = json.loads(to_json(m.recall(topic="灯会")))
    print(story["overview"])
```

`deleted=True` 会留下历史修订，`as_of` 也能回看删除前的内容。撤销访问权限时，应用应先停止该范围的读写，隔离旧库，清除相关投影和缓存，再用仍获授权的资料在新库重建。不同授权范围可以一开始就分库。数据库文件、附件及备份的实际移除由应用负责。

## 继续试

在[源码仓库](https://github.com/2049lab/timem)根目录运行示例。

```sh
PYTHONPATH=src python examples/observations.py
PYTHONPATH=src python examples/untagged.py
PYTHONPATH=src python examples/story.py
```

| 示例 | 可以观察什么 |
| --- | --- |
| [无标签回忆](../examples/untagged.py) | 从最近一条申请追到半年前的理由，修订中间对话后再检查历史 |
| [连接器](../examples/connector.py) | 整页导入、重试旧页、删除与证据序列化 |
| [跨流项目](../examples/story.py) | 从聊天、AI 会话和图纸还原背景，检查迟到报告和纠错怎样影响复核 |
| [IMU](../examples/imu.py) | 自定义三轴加速度处理器，用乘车记录修正对周期运动的判断 |
| [跨夜日志](../examples/sleep.py) | 用本流历史配对晚到的入睡记录和次日醒来记录 |
| [照片序列](../examples/photos.py) | 按相册和时间聚合，保留缺少描述的照片，再补一条修订 |

内置处理器只使用输入的文字、结构和数值。接入 OCR、转写、视觉或语言模型时，建议把结果作为带观测时间的修订写回。自定义处理器可能因回填、重建或历史查询重复执行。只加载可信代码，妥善保管数据库文件。

[运行源码测试](https://github.com/2049lab/timem#development) · [架构与时序语义](architecture.md) · [处理器扩展](processors.md) · [English](../README.md)
