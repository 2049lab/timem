# TiMem 中文上手

把一次对话、一段录音、一组传感器采样记在各自的时间线上。需要回忆一件事时，先读阶段概览，再点到当时的对话、照片和修订记录。

[40 秒原理视频](https://github.com/2049lab/timem/blob/main/docs/media/timem.mp4) · [基准与复现](benchmarks.md) · [应用接入](integrations.md)

## 安装与读写

需要 Python 3.9 及以上版本，SQLite 需支持 JSON 函数。没有第三方运行时依赖，示例离线运行。

```sh
python -m pip install https://github.com/2049lab/timem/releases/download/v0.2.0/timem_core-0.2.0-py3-none-any.whl
```

发行包名为 `timem-core`，在代码中用 `import timem`。建议在新虚拟环境中使用上面的安装命令。[PyPI 上的 timem](https://pypi.org/project/timem/) 是另一个项目，同一环境混装会有冲突。

```python
from timem import Memory

with Memory() as m:
    ref = m.add("试做了一盏纸灯", topic="灯会", source="草图")
    print(m.search("纸灯")[0].text)
    print(m.timeline()[0].summary)
    ref = m.update(ref, text="改用宽底纸灯")
    print(m.recall("灯会").overview)
    print([v.text for v in m.versions(ref)])
    m.delete(ref)
    assert not m.search("纸灯")
```

`Memory()` 每次创建独立内存库。换成 `Memory("journal.db", user="reader")` 就能落盘。同一用户、同一条流里，稳定的 `source` 标识一份原始资料。相同内容重试会返回原引用，内容变化用 `update`。更新、删除需要当前版本的引用。旧引用仍能通过 `get` 查看，删除只在日志里加一条删除记录。

## 一次讨论里的两件事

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
    story = m.recall("灯会")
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
    checks = ctx.history("风测试", topic=event.topic, limit=1)
    if checks and checks[0].text == "通过":
        return Finding("可安排彩排")
    return Finding("等待测试通过")

streams = [
    Stream("风测试", "activity"),
    Stream("复核", processor=decide, read=("风测试",), lookback=timedelta(hours=2)),
]
with Memory(streams=streams) as m:
    m.add("是否彩排", stream="复核", topic="灯会",
          at="2024-04-03T12:00:00+08:00", observed_at="2024-04-03T12:00:00+08:00")
    test = m.add("通过", stream="风测试", topic="灯会",
                 at="2024-04-03T11:30:00+08:00", observed_at="2024-04-03T14:00:00+08:00")
    print(m.recall("灯会", as_of="2024-04-03T13:00:00+08:00").overview)
    result = m.search(stream="复核")[0]
    assert result.text == "可安排彩排"
    assert m.trace(result)[1].ref == test
    m.delete(test)
    assert m.search(stream="复核")[0].text == "等待测试通过"
```

11 点半完成测试，下午 2 点才拿到报告。查下午 1 点的快照，当时仍在等结果。查现在的复核，报告已纳入判断。删除报告后，判断也跟着回退。

- `at` 和 `end` 表示事件区间，`observed_at` 表示何时知晓。回填旧事时，只有确知当时已获得材料，才把观测时间填到过去。时间都要带时区，读出统一使用 UTC。
- `as_of` 限制当时可见的证据。查询参数 `start`、`end` 只筛选与窗口相交的事件。追溯历史片段时，给 `trace`、`get` 传入同一个 `as_of`。
- `ctx.history()` 看本流，传流名或元组可看指定流，传 `"*"` 看允许的全部流。只读当前用户、严格早于本次输入开始的片段。一次处理共享读取额度。
- `timeline` 默认把同话题、间隔两小时以内的片段放在一起。`recall` 按精确话题串起多个阶段。先用 `search` 查字面内容，再看话题和证据。没有内置语义检索或大模型。

## 接入已有应用

让连接器为每份原件分配稳定的 `source` 和单调递增的 `revision`。整页导入成功后再推进上游游标。用 `to_json` 将概览、证据和定位信息交给界面，用户展开时再按引用取原件。

```python
import json
from timem import Change, Memory, to_json

with Memory(user="reader") as m:
    page = [Change("notes", "n4", revision=7, at="2024-04-03T12:00:00Z",
                   text="换了宽底灯罩", topic="灯会")]
    refs = m.ingest(page)
    assert m.ingest(page) == refs
    story = json.loads(to_json(m.recall("灯会")))
    print(story["overview"])
```

## 继续试

```sh
git clone https://github.com/2049lab/timem.git
cd timem
python examples/story.py
```

| 示例 | 可以观察什么 |
| --- | --- |
| [连接器](../examples/connector.py) | 整页导入、重试旧页、删除与证据序列化 |
| [跨流项目](../examples/story.py) | 从聊天、AI 会话和图纸还原背景，检查迟到报告和纠错怎样影响复核 |
| [IMU](../examples/imu.py) | 自定义三轴加速度处理器，用乘车记录修正对周期运动的判断 |
| [跨夜日志](../examples/sleep.py) | 用本流历史配对晚到的入睡记录和次日醒来记录 |
| [照片序列](../examples/photos.py) | 按相册和时间聚合，保留缺少描述的照片，再补一条修订 |

内置处理器只使用输入的文字、结构和数值。接入 OCR、转写、视觉或语言模型时，建议把结果作为带观测时间的修订写回。自定义处理器可能因回填、重建或历史查询重复执行。只加载可信代码，妥善保管数据库文件。

[架构与时序语义](architecture.md) · [处理器扩展](processors.md) · [English](../README.md)
