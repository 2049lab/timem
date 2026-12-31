---
description: 用 TiMem 回放一份延迟到达的网关监控报告，对比修订前后的查询结果，核验对应版本的原文。
---

# 快速上手

网关在 12:00 测得一组请求的 p95 延迟。12:05 收到的报告显示 920 ms，14:00 更正为 92 ms。更正前一秒，工程师能查到哪个值？本文时间均为 UTC。

用下面的示例，五分钟内就能回放三个时点的查询结果，并核对每次命中的报告原文。示例在内存中运行，无需模型或 API 密钥。

## 安装 TiMem

macOS 或 Linux 用户请使用 Python 3.9 及以上版本。Windows 用户请看[安装指南](install.md)。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install timem-core==0.9.0
```

## 回放修订过程

将以下代码保存为 `replay.py`。两版报告对应同一次测量，因此把 `add` 返回的引用传给 `update`，保留原来的 `at`。下一次测量应使用新的 `source`。

```python
from timem import Memory

with Memory() as m:
    first = m.add(
        "Gateway p95 latency: 920 ms",
        source="gateway-p95-1200",
        at="2026-05-07T12:00:00Z",
        observed_at="2026-05-07T12:05:00Z",
    )
    m.update(
        first,
        text="Gateway p95 latency: 92 ms",
        observed_at="2026-05-07T14:00:00Z",
    )

    for utc in ("12:04:59Z", "13:59:59Z", "14:00:00Z"):
        cutoff = f"2026-05-07T{utc}"
        hits = m.search("latency", as_of=cutoff)
        if not hits:
            print(utc, "no report")
            continue
        original = m.get(hits[0].ref, as_of=cutoff)
        print(utc, f"v{original.ref.version}", original.text)
```

```sh
python replay.py
```

```text
12:04:59Z no report
13:59:59Z v1 Gateway p95 latency: 920 ms
14:00:00Z v2 Gateway p95 latency: 92 ms
```

## 核对结果

第一列是查询的截止时间。版本号和原文都来自 `get`，它按搜索结果中的引用读取指定版本。查询和核对原文时应传入相同的 `as_of`。

| 参数 | 含义 |
| --- | --- |
| `at` | 事件发生时间。两版报告的测量时间都是 12:00。 |
| `observed_at` | 获知该版本的时间。12:05 之前还查不到报告，14:00 才收到修订。 |
| `as_of` | 查询截至某个时点可见的记录，**包含该时点**。13:59:59 命中 v1，14:00:00 命中 v2。 |

试试按**事件时间**筛选。将两处调用改成 `m.search("latency", end=cutoff)` 和 `m.get(hits[0].ref)`。这次三行都会返回 v2。省略 `as_of` 时，查询使用当前快照，而 12:00 的测量时间早于三个 `end` 值。

要处理持续一段时间的事件，参见[事件时间与观测时间](../concepts/time.md)。要查看同一份报告的全部版本，可用 [`versions`](../reference/reading.md#get-versions-and-content)。
