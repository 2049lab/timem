"""小满学骑车的一周。运行 python examples/timeline.py week.html 保存离线时间线。"""

import sys
from datetime import timedelta
from pathlib import Path

from timem import Context, Event, Finding, Memory, Stream


def movement(event: Event, ctx: Context) -> Finding:
    """运动日志提供动作和距离，图注、转写也都由上游提供。"""
    rider = event.data["rider"]
    move = event.data["action"]
    distance = event.data["distance"]
    text = f"{move}{distance} · {rider}骑车，这一段{distance}。"
    return Finding(text, locator="$.distance")


def review(event: Event, ctx: Context) -> Finding:
    """只看刚结束的练习。距离来自运动日志，是否有人扶车由现场记录佐证。"""
    rider = event.data["rider"]
    recent = ctx.history(("照片", "录音", "运动"))
    evidence = {
        hint.link.ref.stream: hint
        for hint in reversed(recent)
        if hint.status == "ready" and rider in hint.text
    }
    voice = evidence.get("录音")
    photo = evidence.get("照片")
    motion = evidence.get("运动")
    if voice and motion:
        title = motion.text.split(" · ")[0]
        if title.startswith("骑行") and "第一次全程没人扶" in voice.text:
            if photo and "双手离开后座" in photo.text:
                distance = title.removeprefix("骑行")
                return Finding(
                    f"首次独骑 · {rider}第一次独自骑了{distance}。",
                    citations=(voice.link, photo.link, motion.link),
                )
        if title.startswith("滑行") and "收起双脚" in voice.text:
            return Finding(
                f"练习平衡 · {rider}收起双脚，{title}。",
                citations=(voice.link, motion.link),
            )
    if photo and "推车" in photo.text:
        for chat in ctx.recall(f"{rider}学骑车", streams="对话"):
            if rider in chat.text and "想学骑车" in chat.text:
                return Finding(
                    f"开始练习 · {rider}想学骑车，从推车开始。",
                    citations=(chat.link, photo.link),
                )
    return Finding(f"待确认 · {rider}这次练习的记录还不够。", status="uncertain")


def streams() -> list[Stream]:
    return [
        Stream("对话", kind="chat"),
        Stream("照片", kind="image"),
        Stream("录音", kind="audio"),
        Stream("运动", processor=movement),
        Stream(
            "骑行进展",
            processor=review,
            read=("对话", "照片", "录音", "运动"),
            lookback=timedelta(minutes=45),
        ),
    ]


def populate(memory: Memory) -> None:
    def add(when, stream, **data):
        at = f"2025-05-{when.replace(' ', 'T')}:00Z"
        memory.add(stream=stream, source=at, data=data, at=at, observed_at=at)

    add("03 09:00", "对话", messages=["想学骑车 · 小满想学骑车，我们去河边吧。"])
    add("03 09:15", "照片", caption="河边练习 · 小满在河边推车，练习转弯。")
    add("03 09:20", "骑行进展", rider="小满")

    add("04 10:30", "录音", transcript="扶住后座 · 小满骑车时，我一直扶住后座。")
    add("04 18:00", "对话", messages=["还书提醒 · 明天记得把绘本还给图书馆。"])

    add("05 16:10", "录音", transcript="双脚离地 · 小满骑车滑行时，已经能收起双脚了。")
    add("05 16:12", "运动", rider="小满", action="滑行", distance="五米")
    add("05 16:15", "骑行进展", rider="小满")

    add("06 07:45", "照片", caption="窗台开花 · 白色的茉莉开了两朵。")
    add("07 17:30", "对话", messages=["试踩踏板 · 小满骑车时想试试自己踩踏板。"])
    add("08 16:00", "运动", rider="小满", action="骑行", distance="八米")
    add("08 16:02", "录音", transcript="还要扶车 · 小满骑车过弯时，还要我扶住后座。")

    add("09 17:00", "照片", caption="松开后座 · 小满骑车向前，爸爸的双手离开后座。")
    add("09 17:01", "运动", rider="小满", action="骑行", distance="十二米")
    add("09 17:02", "录音", transcript="没人扶车 · 小满，这次骑车是第一次全程没人扶！")
    add("09 17:05", "骑行进展", rider="小满")


if __name__ == "__main__":
    with Memory(streams=streams()) as m:
        populate(m)
        html = m.visualize()
    if len(sys.argv) == 2:
        Path(sys.argv[1]).write_text(html, encoding="utf-8")
    else:
        print(f"时间线已生成，共 {len(html):,} 个字符。")
