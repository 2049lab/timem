# 定位录制中的具体时刻 {#find-the-moment-inside-a-recording}

相机拍到图案翻转，电压也升高了。操作日志里，哪句话记录在同一时刻？

只用 Python 就能[运行这个模拟光学实验](../../examples/sequence.py)。

```sh
PYTHONPATH=src python examples/sequence.py
```

```text
$.chunks[1] @ 1s–2s
  Jules: Rotate the prism.  [$.chunks[1].text @ 1s–2s]
  Frames 0 → 1, visual change 1.000  [$.changes[0] @ 1s]
  Signal mean rise 1 → 4 V  [$.motion.windows[0:2] @ 1s]
  narrow beam  [$.annotations[0] @ 1.5s]
```

发言和光束标签来自日志，帧间差异和电压变化由数值计算得出。仅凭这些现象同时出现，无法确定是谁转动了棱镜，也无法判断电压升高的原因。

## 让同一事件的各条轨道共用时间基准 {#give-one-event-a-shared-clock}

所有轨道都以同一时刻为起点，用秒表示相对时间。每条带时间码的发言都会生成一个可独立检索的片段。发言文本保留说话人或角色，后续的证据点用于定位发言期间的观测结果。

```python
from datetime import datetime, timedelta, timezone
from timem import Memory

start = datetime(2025, 2, 23, 9, tzinfo=timezone.utc)
finish = start + timedelta(seconds=2)
with Memory() as m:
    ref = m.add(stream="video", at=start, end=finish, observed_at=finish, data={
        "subtitles": [
            {"start": 0, "end": 1, "speaker": "Ivy", "text": "Hold steady."},
            {"start": 1, "end": 2, "speaker": "Jules", "text": "Rotate."},
        ],
        "observations": [{"seconds": 1, "name": "supply", "value": 4, "unit": "V"}],
    })
    turn = m.search("rotate")[0]
    assert turn.ref == ref
    assert turn.text == "Jules: Rotate."
    assert turn.interval == (start + timedelta(seconds=1), finish)
    assert (turn.at, turn.end) == (start, finish)
    assert turn.points[1].locator == "$.observations[0].value @ 1s"
    assert len(m.search("steady")[0].points) == 1
    assert m.get(turn.ref).data["observations"][0]["value"] == 4
```

- 用 `chunks`、`subtitles` 或 `segments` 传入带时间码的发言。如果变化的起始时刻落在 `[start, end)` 内，就将它归入该条发言。只提供 `seconds` 或 `start` 时，变化必须恰好从该时刻开始。时间重叠的发言可以共享证据。
- 每条发言最多附带 8 项证据，按时间排序，每项最多 160 个字符。用 `m.get(turn.ref)` 打开引用的来源版本，查看完整内容。可以附加已就绪的观测结果、帧描述、OCR 结果和未限定范围的标注。暂未确认和待处理的标签单独保留。
- `Segment.interval` 给出证据起止时刻的绝对 UTC 时间。一次经历的时间范围覆盖选中的证据。`Segment.at` 和 `Segment.end` 仍表示整份来源的起止时间。查询窗口（`start` 和 `end`）会选中与之相交的证据区间，两个端点都算在内。

## 定位片段，同时遵守整份来源的可见时间 {#locate-a-passage-without-releasing-it-early}

处理器可以在 `Finding.span` 中返回两个有限的非负数，表示相对来源起点的秒数。对于单个时间点，两个偏移量可以相同。仅有定位信息无法确定证据时间。请明确指定整份来源的结束时间。未提供 `span` 或其范围超出声明的时长时，证据区间默认为整份来源的时间范围。起止顺序颠倒会抛出 `ValueError`。

```python
from datetime import datetime, timedelta, timezone
from timem import Finding, Memory, Stream

def label(event, ctx):
    return Finding(event.data["cue"], locator="$.cue", span=(1.5, 2.0))

start = datetime(2025, 2, 23, 9, tzinfo=timezone.utc)
finish = start + timedelta(seconds=8)
with Memory(streams=[Stream("log", processor=label)]) as m:
    m.add(stream="log", at=start, end=finish, observed_at=start,
          data={"cue": "Bell"})
    assert not m.search("Bell", as_of=start + timedelta(seconds=3))
    cue = m.search("Bell", as_of=finish)[0]
    assert cue.interval == (start + timedelta(seconds=1.5), start + timedelta(seconds=2))
    assert not m.search("Bell", start=start + timedelta(seconds=3))
```

即使观测时间较早，长录制中的一部分也不会提前可见。`as_of` 必须同时达到来源的结束时间和该版本的观测时间。处理器读取历史时同样要求早期来源在新输入开始前就已结束。如需实时访问，请将输入拆成[分别记录起止时间的多份来源](integrations.md)。

## 配对不同轨道 {#pair-separate-tracks}

两条数据流可以描述同一次录制。为它们设置完全相同且稳定的 `uri`，分别分配独立的来源标识。下例中，一帧画面落在某条发言期间，另一帧恰好落在发言结束的时刻。

```python
from datetime import datetime, timedelta, timezone
from timem import Memory

start = datetime(2025, 2, 23, 9, tzinfo=timezone.utc)

def t(seconds):
    return start + timedelta(seconds=seconds)

with Memory() as m:
    uri = "archive:optics/run-8"
    voice = m.add(stream="transcript", source="words", uri=uri,
                  at=t(0), end=t(10), observed_at=t(12),
                  data={"chunks": [{"start": 2, "end": 4, "text": "Rotate the prism."}]})
    frame = m.add(stream="image", source="frame-3", uri=uri, at=t(3),
                  observed_at=t(3), data={"caption": "A green beam."})
    later = m.add(stream="image", source="frame-4", uri=uri, at=t(4),
                  observed_at=t(4), data={"caption": "Blank wall."})
    assert not m.search("prism", as_of=t(11))
    result = m.recall("prism", as_of=t(12), limit=2)
    assert set(result.sources) == {voice, frame}
    paired, separate = m.timeline(as_of=t(12))
    assert {s.ref for s in paired.segments} == {voice, frame}
    assert separate.segments[0].ref == later
```

配对要求两条记录都已就绪、属于同一用户，且来自不同的媒体流（`image`、`video`、`audio` 或 `transcript`）。两者的主题必须相同，也可以都不设主题。时间点落在 `[start, end)` 内才属于该区间。多个区间重叠时，优先选结束最早的区间。结束时间相同，则选开始较晚的区间。超出来源时长的时间码不能作为配对依据。

`timeline` 可以将选中的相关证据放在一起展示。如果还有空间容纳第二个片段，`recall` 可以在相同的筛选条件下为最强命中查找配对证据，也能找到覆盖发言中点的另一条连续轨道。时间同步本身不会生成处理器引用，也不会改变已保存的长期记忆归属。用 `m.memories()` 查看原有的记忆历史。

## 哪些情况算作变化？ {#what-counts-as-a-change}

| 轨道 | 证据 |
| --- | --- |
| PCM WAV | 检测到一段新电平区间的起点。只有前后区间连续时，才显示前一区间的电平。 |
| 图像帧 | 相邻帧的网格值有差异，必要时比较 RGB 均值。优先采用传入的 `changes`。差值为零时，不会给发言添加变化记录。 |
| 信号 | 信号越过阈值，或连续窗口之间存在差异。先比较均值，若相同，再依次比较标准差和均方根（RMS）。 |
| 普通标量采样 | 即使各批次均值相同，也会保留相邻采样值升降的先后顺序。采样序号不能当作秒数。 |

视频同时含有均匀采样的传感器数据和图像帧时，指定 `want=("motion", "changes")`。TiMem 会复用已有的[测量结果](media.md)。如果两帧可以比较但没有保存差值，处理器可以在本地计算帧间差异。切片定位符 `[0:2]` 包含原始数组的第 0 和第 1 行。建立信号索引时，保留最先出现的 256 次阈值穿越和绝对值最大的 256 个差值，按原始顺序排列。仍可从事件中读取原始数组。处理过程不会生成场景或活动标签。
