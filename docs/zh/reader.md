# 从问题追溯到原始证据 {#from-a-question-to-the-original-evidence}

聊天里有人回答“在柳树下”。稍后的一条笔记记下了计划的变化。将两条记录写入同一用户的记忆，调用一次 `recall` 就能跨数据流查询。

```python
from datetime import datetime, timedelta, timezone

from timem import Memory

at = datetime(2025, 3, 20, 15, tzinfo=timezone.utc)
later = at + timedelta(minutes=2)

with Memory() as m:
    m.add(
        messages=[
            {"role": "user", "content": "Where did you leave the spare key?"},
            {"role": "assistant", "content": "Under the willow."},
        ],
        source="exchange-17",
        at=at,
        observed_at=at,
    )
    m.add(
        "I moved the spare key to the blue box.",
        stream="notes",
        source="note-42",
        at=later,
        observed_at=later,
    )

    cutoff = later
    story = m.recall("Where is the spare key?", as_of=cutoff, limit=8, budget=1200)
    print(story.overview)
    for p in story.passages:
        print(p.at.isoformat(), p.text, p.locators, p.truncated)
        event = m.get(p.link.ref, as_of=cutoff)
        print(event.text or event.data["messages"])
```

## 阅读证据 {#read-the-evidence}

`m.add(messages=...)` 默认写入 chat 流，纯文本默认写入 notes 流。为每条独立记录指定稳定的来源 ID。调用 `recall` 时省略数据流过滤条件，就能搜索该用户的所有数据流。

使用 UTC 时间戳。`at` 记录事件发生的时间，`observed_at` 记录得知这件事的时间。将上例中的截止时间改为 `cutoff = at`，就能看到后续笔记尚不可见时的那段对话。打开来源时，请保持用户和截止时间一致。

先看 `story.overview`。给阅读模型构造提示词时，使用 `story.passages` 中带日期的摘录。用 `limit` 限制直接命中数，用 `budget` 按字符数控制文本长度。为日期、格式和指令额外留出空间。

每条摘录都包含指向证据的 `link`、时间戳 `at`、选取的文字 `text` 和在来源中的定位信息 `locators`。如果 `truncated` 为真，说明省略了部分文字。用 `m.get(p.link.ref, as_of=cutoff)` 查看该摘录对应的确切来源版本。仅凭来源匹配，无法判断摘录中是否包含答案。

## 可选的评分器 {#optional-scoring}

默认配置可离线运行，无需模型权重。只为可信的评分器配置 `Memory(similarity=score)`。评分器会收到查询和分批传入的文本，每批最多 64 条，可能包含可见的消息、回复和相邻上下文。按输入顺序为每条文本返回一个分数。要让这些内容留在设备上，可使用[本地评分器](bge.md)。
