"""Bilingual evidence retrieval from one untagged journal, frozen before the 0.3 run."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

from timem import Memory, Ref

# One fictional entry every three days. Images are human descriptions, audio is a transcript.
# Numbers are opaque source IDs. Only the stream, text, source and clocks enter memory.
ENTRIES = {
    1: ("chat", "屋顶菜园的水箱总是见底，出门两天回来番茄就蔫了。"),
    2: ("notes", "Pocket Cinema needed a quieter projector. The fan drowned out dialogue."),
    3: ("notes", "想做一张声音地图，记录老街上快要消失的叫卖声。"),
    4: ("chat", "Creek Watch volunteers spotted foam just downstream of the mill."),
    5: ("chat", "修书摊想搬到室内，以后周末的活动就叫纸舟计划吧。"),
    6: ("document", "The bicycle library chose Copper Finch as the name of its lending pilot."),
    7: ("notes", "海边旅舍给我们订了白鲸号，打算清早出发去看海鸟。"),
    8: ("chat", "The train station mural commission went to a collective called Paper Kites."),
    9: ("notes", "暮色是新一批陶杯的名字，釉面烧出来有很多小孔。"),
    10: ("chat", "暮色摄影展原来的场地太暗，黑白照片看不清。"),
    11: ("chat", "Willow rowing club postponed practice because the river flooded."),
    12: ("notes", "Willow bakery sold out of rye before breakfast on opening day."),
    13: ("chat", "篆刻课要带自己的刻刀和练习石。"),
    14: ("document", "Bring a tripod to the telescope workshop."),
    15: ("notes", "河堤夜跑原定在北门集合。"),
    16: ("chat", "The chess picnic was going to use the lawn near the pond."),
    17: ("chat", "露天木偶戏开场前要先领坐垫。"),
    18: ("document", "For the autumn book swap, bring one paperback each."),
    19: ("image", "蓝色的水箱旁边有一辆旧自行车。"),
    20: ("notes", "We borrowed a camera to film the mill before sunset."),
    21: ("chat", "周末在公园摆摊卖陶碗，记得多带几个纸袋。"),
    22: ("activity", "Returned a library book about paper sculpture."),
    23: ("chat", "车站的黑白屏幕终于修好了，明天来拍照。"),
    24: ("image", "A red kite above the river, tied to an empty tripod."),
    25: ("image", "Pocket Cinema projector in its new insulated booth."),
    26: ("document", "给屋顶菜园装了定时滴灌，水箱换成双倍容量。"),
    27: ("activity", "Replaced the kitchen fan and the hall light."),
    28: ("audio", "声音地图第一批录到的是磨剪刀和卖糖葫芦的声音。"),
    29: ("document", "Creek Watch traced the foam to a broken drain behind the mill."),
    30: ("chat", "Copper Finch repairs will run out of Juniper Shed."),
    31: ("notes", "纸舟计划选了燕尾阁做新场地，钥匙先放在门卫处。"),
    32: ("image", "The shed roof covered with fallen copper leaves."),
    33: ("chat", "白鲸号因为浓雾停航，船主让我们改坐青屿渡轮。"),
    34: ("document", "街道地图新版标出了三条夜间公交线路。"),
    35: ("notes", "Paper Kites submitted a sketch titled Orchard Glass."),
    36: ("chat", "A late train made us miss the opening of the art show."),
    37: ("document", "篆刻课地点是东楼二层。"),
    38: ("chat", "The telescope workshop starts at six in the evening."),
    39: ("image", "木质长凳上放着两块练习石和一张海报。"),
    40: ("activity", "Sent the new timetable to the volunteer list."),
    41: ("chat", "河堤夜跑改到南桥集合，北门在施工。"),
    42: ("audio", "The chess picnic moved inside the lodge after the rain."),
    43: ("notes", "露天木偶戏还要自备手电筒。"),
    44: ("chat", "The autumn book swap also requires a printed admission slip."),
    45: ("chat", "南桥旁新开了一家面包店，周六去试试。"),
    46: ("image", "Picture of a raincoat drying in the lodge entrance."),
    47: ("notes", "把燕尾剪刀放回蓝色盒子里。"),
    48: ("document", "The morning class meets in the west hall."),
    49: ("image", "屋顶菜园收成照：离家一周，番茄依然饱满。"),
    50: ("audio", "At the Pocket Cinema screening we could finally hear every whisper."),
    51: ("activity", "Creek Watch follow-up after the drain repair found clear water."),
    52: ("chat", "声音地图做成了带耳机的街角展板，老人们围着听了好久。"),
    53: ("document", "暮色陶杯降低了上釉厚度，第二次出窑小孔消失了。"),
    54: ("image", "暮色摄影展新场地的照片，天窗下挂着一排黑白作品。"),
    55: ("image", "Willow rowing club back on the water in two borrowed boats."),
    56: ("chat", "Willow bakery doubled the rye batch and introduced reservations."),
    57: ("notes", "路过一片果园，树下全是没收走的玻璃瓶。"),
    58: ("chat", "We met at the station to plan the rowing fundraiser."),
    59: ("image", "燕尾阁入口贴着新通知，周六只在下午两点到五点开放。"),
    60: ("image", "Juniper Shed sign. Repairs are available on Thursday nights."),
    61: ("chat", "家里的旧收音机只能收到一个频道。"),
    62: ("activity", "青屿渡轮的登船点临时换到了六码头。"),
    63: ("document", "The final approval for Orchard Glass specifies cobalt tiles."),
    64: ("activity", "Dropped a spare key at the garden gate."),
    65: ("image", "陶艺教室窗台上的一排白瓷杯。"),
    66: ("audio", "Late noise from construction kept the whole block awake."),
    67: ("chat", "登记新一批社团成员的借用记录。"),
    68: ("document", "Membership cards must be returned at the end of the season."),
    69: ("notes", "夜市旁边修路，绕行花了十分钟。"),
    70: ("image", "Yellow chalk and a stack of blank tickets on the front desk."),
    71: ("activity", "更换相机电池，清空了存储卡。"),
    72: ("chat", "Someone left an umbrella at the reception desk."),
}

# The underlying event dates stay fixed. Only the knowledge dates change.
LATE = {41: 74, 42: 74}
CORRECTIONS = {
    37: "篆刻课地点是西楼一层。",
    38: "The telescope workshop starts at eight in the evening.",
}
DELETIONS = (43, 44)
BEFORE, AFTER = 73, 77


class Case(NamedTuple):
    group: str
    question: str
    keyword: str  # extra help only for the manual keyword baseline
    evidence: str  # source IDs, with @version when greater than one
    cutoff: int = AFTER


CASES = (
    Case("scattered", "屋顶菜园遇到什么问题，怎么解决的，效果如何？", "屋顶菜园", "1 26 49"),
    Case(
        "scattered",
        "What went wrong at Pocket Cinema, what changed and did it help?",
        "Pocket Cinema",
        "2 25 50",
    ),
    Case("scattered", "声音地图从最初的想法到最后展出，经历了什么？", "声音地图", "3 28 52"),
    Case(
        "scattered",
        "What did Creek Watch discover and how did things turn out?",
        "Creek Watch",
        "4 29 51",
    ),
    Case("bridge", "修书摊搬去哪里了，周六几点开门？", "修书摊", "5 31 59"),
    Case(
        "bridge",
        "Where and when can I get repairs through the bicycle library?",
        "bicycle library",
        "6 30 60",
    ),
    Case("bridge", "海边旅舍安排的观鸟行程为什么改船，最后在哪儿登船？", "海边旅舍", "7 33 62"),
    Case(
        "bridge",
        "Who won the train station mural commission and what material was approved?",
        "train station mural",
        "8 35 63",
    ),
    Case("namesake", "暮色陶杯的釉面怎么修好的？", "暮色", "9 53"),
    Case("namesake", "暮色摄影展为什么要换场地，新地方怎么样？", "暮色", "10 54"),
    Case(
        "namesake",
        "Why did Willow rowing club stop practice and how did it resume?",
        "Willow",
        "11 55",
    ),
    Case(
        "namesake",
        "How did Willow bakery respond to its first-day shortage?",
        "Willow",
        "12 56",
    ),
    Case("revision", "篆刻课在哪里上，要带什么？", "篆刻课", "13 37", BEFORE),
    Case("revision", "篆刻课在哪里上，要带什么？", "篆刻课", "13 37@2"),
    Case(
        "revision",
        "What should I bring to the telescope workshop and when does it start?",
        "telescope workshop",
        "14 38",
        BEFORE,
    ),
    Case(
        "revision",
        "What should I bring to the telescope workshop and when does it start?",
        "telescope workshop",
        "14 38@2",
    ),
    Case("late", "河堤夜跑集合地点有哪些消息？", "河堤夜跑", "15", BEFORE),
    Case("late", "河堤夜跑集合地点有哪些消息？", "河堤夜跑", "15 41"),
    Case("late", "What do we know about the chess picnic venue?", "chess picnic", "16", BEFORE),
    Case("late", "What do we know about the chess picnic venue?", "chess picnic", "16 42"),
    Case("withdrawn", "露天木偶戏开场前要准备什么？", "露天木偶戏", "17 43", BEFORE),
    Case("withdrawn", "露天木偶戏开场前要准备什么？", "露天木偶戏", "17"),
    Case(
        "withdrawn",
        "What do I need for the autumn book swap?",
        "autumn book swap",
        "18 44",
        BEFORE,
    ),
    Case("withdrawn", "What do I need for the autumn book swap?", "autumn book swap", "18"),
    Case("absent", "松鼠合唱团今年在哪儿排练？", "松鼠合唱团", ""),
    Case("absent", "What was the score at the Pine Echo volleyball final?", "Pine Echo", ""),
    Case("absent", "月桂陶艺展的门票多少钱？", "月桂陶艺展", ""),
    Case("absent", "Where did the Blue Lake chess club hold its fundraiser?", "Blue Lake", ""),
)


def fingerprint():
    payload = (ENTRIES, LATE, CORRECTIONS, DELETIONS, CASES)
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def when(number):
    return datetime(2023, 1, 1, 12, tzinfo=timezone.utc) + timedelta(days=3 * number)


def ingest(m):
    refs = {}
    for number in sorted(ENTRIES, key=lambda n: LATE.get(n, n)):
        stream, text = ENTRIES[number]
        refs[number] = m.add(
            text,
            stream=stream,
            source=str(number),
            at=when(number),
            observed_at=when(LATE.get(number, number)),
        )
    for number, text in CORRECTIONS.items():
        m.update(refs[number], text=text, observed_at=when(75))
    for number in DELETIONS:
        m.delete(refs[number], observed_at=when(76))


def targets(case):
    gold = set()
    for token in case.evidence.split():
        source, _, version = token.partition("@")
        gold.add(Ref("default", ENTRIES[int(source)][0], source, int(version or 1)))
    return gold


def retrieve(m, case, method="auto"):
    cutoff = when(case.cutoff)
    if method in ("search", "keyword"):
        text = case.question if method == "search" else case.keyword
        refs = [s.ref for s in m.search(text, limit=6, as_of=cutoff)]
    elif method in ("auto", "legacy"):
        refs = m.recall(case.question, limit=6, as_of=cutoff).sources
    else:
        raise ValueError(method)
    if len(refs) > 6:
        raise ValueError("retrieval exceeded the six-source budget")
    return set(refs)


def score(pairs):
    """Micro counts over question/ref pairs. Empty answers never earn positive hits."""
    hits = sum(len(gold & found) for gold, found in pairs)
    misses = sum(len(gold - found) for gold, found in pairs)
    extras = sum(len(found - gold) for gold, found in pairs)
    return {
        "questions": len(pairs),
        "targets": hits + misses,
        "hits": hits,
        "false_positives": extras,
        "recall": round(hits / (hits + misses), 4) if hits + misses else None,
        "precision": round(hits / (hits + extras), 4) if hits + extras else None,
        "f1": round(2 * hits / (2 * hits + misses + extras), 4)
        if hits + misses + extras
        else None,
        "positive": sum(bool(gold) for gold, _ in pairs),
        "complete": sum(bool(gold) and gold <= found for gold, found in pairs),
        "exact_positive": sum(bool(gold) and gold == found for gold, found in pairs),
        "correct_abstentions": sum(not gold and not found for gold, found in pairs),
    }


def evaluate(m, method="auto", details=False):
    pairs = [(targets(case), retrieve(m, case, method)) for case in CASES]
    summary = score(pairs)
    if details:
        summary["groups"] = {
            group: score([p for c, p in zip(CASES, pairs) if c.group == group])
            for group in sorted({c.group for c in CASES})
        }
        summary["errors"] = [
            {
                "question": c.question,
                "cutoff": when(c.cutoff).isoformat(),
                "missing": sorted(f"{r.source}@{r.version}" for r in gold - found),
                "extra": sorted(f"{r.source}@{r.version}" for r in found - gold),
            }
            for c, (gold, found) in zip(CASES, pairs)
            if gold != found
        ]
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--legacy", action="store_true", help="run with the installed 0.2.0 SDK")
    cli.add_argument(
        "--details", action="store_true", help="include per-group results and errors"
    )
    cli.add_argument("--mlx", metavar="PATH", help="optional local MLX model for writes")
    cli.add_argument(
        "--compare",
        type=Path,
        metavar="JSON",
        help="also score exported Memory settings on a fresh copy of the same journal",
    )
    args = cli.parse_args()
    if args.compare and (args.legacy or args.mlx):
        cli.error("--compare uses the current SDK with no model")
    options = {}
    if args.mlx:
        from timem import Model

        options["model"] = Model.mlx(args.mlx)
    legacy_sdk = "query" not in inspect.signature(Memory.recall).parameters
    if legacy_sdk != args.legacy:
        cli.error("use --legacy only with timem-core 0.2.0")
    report = {"fixture": fingerprint()}
    with Memory(**options) as memory:
        ingest(memory)
        methods = ("legacy", "search", "keyword") if args.legacy else ("auto",)
        for method in methods:
            report[method] = evaluate(memory, method, args.details)
    if args.compare:
        with Memory.from_config(args.compare.read_text(encoding="utf-8")) as configured:
            ingest(configured)
            report["configured"] = evaluate(configured, details=args.details)
    print(json.dumps(report, indent=2, ensure_ascii=False))
