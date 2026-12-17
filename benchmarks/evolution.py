"""Replay a fictional journal and score event boundaries, continuity and versioned evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timedelta
from itertools import combinations
from typing import NamedTuple

from timem import Memory, Ref

# Row numbers are only for the answer key. The SDK receives opaque source names.
# Captions, transcripts and activity descriptions are observations supplied by the caller.
ROWS = {
    1: ("01 07:38", "activity", "Started cycling to work along the canal."),
    2: ("01 07:42", "image", "Plywood across both ends of the canal footbridge."),
    3: ("01 07:42", "chat", "The dog walker can do Tuesday mornings now."),
    4: (
        "01 08:07",
        "notes",
        "Had to carry my bike up the station steps to get round the closure.",
    ),
    5: ("01 08:10", "image", "A lost dog notice on the station wall."),
    6: ("01 18:57", "chat", "义卖摊位能借我一张长桌吗？我想卖手工蜡烛。"),
    7: ("01 19:00", "image", "钢琴谱《纸船》上第九小节画了个圈。"),
    8: ("01 19:02", "document", "周末义卖登记回执，蜡烛摊分到北门靠窗的一张桌子。"),
    9: ("01 19:05", "audio", "我一弹到第九小节左手就跟不上，先拆开练吧。"),
    10: ("01 19:07", "chat", "妹妹明晚去琴房排《春雨》，别忘了带门卡。"),
    11: ("01 19:19", "video", "《纸船》单手弹完了，节拍器指在 60。"),
    12: ("01 19:20", "image", None),
    13: ("02 07:22", "chat", "Take the orchard lane instead while the footbridge is closed."),
    14: ("02 07:32", "activity", "Bike commute via orchard lane, 7.3 km."),
    15: ("02 07:33", "audio", "That bend past the orchard is hard to see in the rain."),
    16: ("02 07:34", "image", "Rain streaks on the side window of a parked coach."),
    17: ("02 12:15", "image", "北门外的花坛里有一把折叠伞。"),
    18: ("02 12:16", "chat", "北门那排漏雨，义卖的蜡烛摊挪到南廊了。"),
    19: ("02 12:22", "document", "南廊摊主请自备桌布，长桌由场地提供。"),
    20: ("02 18:58", "activity", "妹妹刷卡进了东边的小琴房。"),
    21: ("02 19:03", "audio", "妹妹把《春雨》结尾的两个和弦改了。"),
    22: ("02 19:03", "image", "家里钢琴的谱架上，《纸船》换成了加大版。"),
    23: ("02 19:09", "notes", "今天试着双手合起来，终于能过第九小节了。"),
    24: ("02 19:12", "audio", "《纸船》双手合练的速度是每分钟 96 拍。"),
    25: ("02 19:13", "chat", "干洗店说灰色大衣的取件号是 352。"),
    26: ("02 19:14", "sensor", [65, 68, 67, 66]),
    27: ("03 07:41", "activity", "Morning cycle to the office ended by the old dairy."),
    28: ("03 07:42", "image", "A drawing pin lodged in the rear tyre by the dairy gates."),
    29: ("03 07:48", "chat", "I patched the puncture and rode the rest of the way."),
    30: ("03 07:48", "chat", "My brother patched his tent and headed up the ridge."),
    31: ("03 07:56", "document", "Receipt for two cartons of oat milk."),
    32: ("03 13:22", "notes", "义卖的小蜡烛还剩十二只没装袋。"),
    33: ("03 13:25", "image", "纸袋排成两排，每只装了一枚蜂蜡蜡烛。"),
    34: ("03 13:25", "chat", "生日蛋糕上的蜡烛要几根？"),
    35: ("04 18:30", "audio", "妹妹说《春雨》排到尾声，想请我录一遍。"),
    36: ("04 18:32", "video", "妹妹在小琴房把《春雨》从头到尾弹完了。"),
    37: ("04 18:34", "video", "我在隔壁弹《纸船》，中间停了一下又接上。"),
    38: ("04 18:35", "audio", "老师说我的《纸船》左手已经稳了，但别抢拍。"),
    39: ("04 18:37", "notes", "我弹《纸船》时忘了踩踏板。"),
    40: ("04 18:42", "audio", None),
    41: ("04 18:43", "activity", "下载了周末室内音乐会的电子票。"),
    42: ("05 07:30", "document", "Council bulletin: canal footbridge open to cycles again."),
    43: ("05 07:34", "chat", "My brother just won the hill climb on his new bike."),
    44: ("05 07:46", "activity", "Cycled to work across the canal footbridge in 16 minutes."),
    45: ("05 07:47", "image", "A medal on my brother's handlebars after the hill climb."),
    46: ("05 07:48", "notes", "Glad to drop the orchard detour from my commute."),
    47: ("05 12:37", "image", "南廊的蜡烛摊摆好了，桌布是绿色的。"),
    48: ("05 12:40", "chat", "我把最后三只蜂蜡蜡烛都卖给了隔壁摊主。"),
    49: ("05 12:42", "activity", "义卖收摊，给流浪动物救助站转了 180 元。"),
    50: ("05 12:44", "image", "救助站门口有两只猫在晒太阳。"),
    51: ("06 19:10", "video", "我用 76 的速度完整弹了一遍《纸船》，没有停。"),
    52: ("06 19:12", "chat", "老师听完《纸船》说节奏稳了，下次再琢磨强弱。"),
    53: ("06 19:13", "notes", "把旧报纸折了几只纸船，留给小朋友玩。"),
    54: ("06 19:14", "audio", "音乐会散场后还有一趟末班车。"),
    55: ("06 19:15", "document", "Check tyre pressures before storing the wheelbarrow."),
    56: ("06 19:16", "video", None),
}
LATE = {15: "06 10:21", 28: "06 10:22", 38: "06 11:17"}
# Replacement observations keep the event time. None here means a tombstone.
EDITS = {
    24: ("07 08:20", "《纸船》双手合练的速度是每分钟 69 拍。"),
    39: ("07 09:17", "妹妹弹《春雨》时忘了踩踏板。"),
    25: ("07 11:09", None),
    28: ("08 09:43", None),
}

# One tuple per continuing experience. Each string is one occurrence.
# Only the revision active at a cutoff participates. Include all distractors as well.
GROUPS = (
    ("1 2 4", "13 14 15", "27 28 29", "42 44 46"),
    ("6 8", "18 19", "32 33", "47 48 49"),
    ("7 9 11", "22 23 24 24@2", "37 38 39", "51 52"),
    ("10", "20 21", "35 36 39@2"),
    ("41", "54"),
    ("43 45",),
    *((str(i),) for i in (3, 5, 12, 16, 17, 25, 26, 30, 31, 34, 40, 50, 53, 55, 56)),
)
DAYS = (2, 5, 6, 7, 8)
LIMIT = 5


class Case(NamedTuple):
    kind: str
    day: int
    query: str
    expected: str


CASES = (
    Case("progress", 2, "《纸船》从单手练习到双手合练，速度分别是多少？", "11 24"),
    Case("progress", 8, "《纸船》从单手到双手再到完整弹完，速度有什么变化？", "11 24@2 51"),
    Case("progress", 8, "我练琴时哪一小节总卡住，后来怎么过的？", "7 9 23"),
    Case("progress", 8, "我练《纸船》时老师先后给了什么反馈？", "38 52"),
    Case("progress", 8, "义卖的蜡烛摊原来在哪，为何换地方，最后摆在哪？", "8 18 47"),
    Case(
        "progress",
        8,
        "What forced me off the canal route and when did I cycle it again?",
        "2 4 42 44",
    ),
    Case(
        "progress",
        8,
        "Which detour did I take to work, and why did I stop taking it?",
        "14 42 46",
    ),
    Case("correction", 6, "双手合练《纸船》那次的速度是多少？", "24"),
    Case("correction", 7, "双手合练《纸船》那次的速度是多少？", "24@2"),
    Case("ownership", 6, "谁弹哪首曲子时忘了踩踏板？", "39"),
    Case("ownership", 7, "谁弹哪首曲子时忘了踩踏板？", "39@2"),
    Case("ownership", 8, "妹妹录《春雨》那次从头弹到尾了吗，漏了什么？", "36 39@2"),
    Case("ownership", 8, "What did my brother win on his bike?", "43 45"),
    Case("late", 5, "What was hard to see in the rain on my way to work?", ""),
    Case("late", 6, "What was hard to see in the rain on my way to work?", "15"),
    Case("late", 5, "老师听我在妹妹隔壁弹琴，怎么评价我的左手？", ""),
    Case("late", 6, "老师听我在妹妹隔壁弹琴，怎么评价我的左手？", "38"),
    Case("late", 5, "What was stuck in the rear tyre?", ""),
    Case("late", 6, "What was stuck in the rear tyre?", "28"),
    Case("removal", 8, "What was stuck in the rear tyre?", ""),
    Case("removal", 6, "灰色大衣的干洗取件号是多少？", "25"),
    Case("removal", 7, "灰色大衣的干洗取件号是多少？", ""),
    Case("noise", 8, "义卖最后把钱捐给谁了，捐了多少？", "49"),
    Case("noise", 8, "What broke on the ride past the dairy and how did I fix it?", "27 29"),
    Case("noise", 8, "我折纸船给谁玩？", "53"),
    Case("unknown", 8, "《纸船》音乐会的演出费是多少？", ""),
    Case("unknown", 8, "Where did I buy my brother's new bike?", ""),
    Case("unknown", 8, "谁给生日蛋糕上的蜡烛点了火？", ""),
    Case("unknown", 8, "How many laps did I swim at the pool?", ""),
)


def fingerprint():
    fixture = (ROWS, LATE, EDITS, GROUPS, DAYS, LIMIT, CASES)
    raw = json.dumps(fixture, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


SHA256 = "4efd505c70b663fc07e557f0fc05e1f1e57ec1981107bc138ea01d1b1e848755"


def when(clock: str) -> datetime:
    return datetime.fromisoformat(f"2024-06-{clock}:00+00:00")


def cutoff(day: int) -> datetime:
    return when(f"{day:02d} 23:59")


def ref(number: int, version: int = 1) -> Ref:
    source = hashlib.sha256(f"journal/{number}".encode()).hexdigest()[:16]
    return Ref("default", ROWS[number][1], source, version)


def refs(keys: str) -> set[Ref]:
    return {ref(*map(int, key.split("@"))) for key in keys.split()}


LABELS = {ref(n, v): f"{n}@{v}" for n in ROWS for v in (1, 2)}


def labels(keys) -> list[str]:
    return sorted(LABELS.get(key, repr(key)) for key in keys)


def visible(day: int) -> dict[Ref, datetime]:
    """Independent visibility oracle. The answer key never depends on SDK outputs."""
    result = {}
    for number, (at, _, _) in ROWS.items():
        if max(when(at), when(LATE.get(number, at))) > cutoff(day):
            continue
        if number in EDITS and when(EDITS[number][0]) <= cutoff(day):
            if EDITS[number][1] is not None:
                result[ref(number, 2)] = when(at)
        else:
            result[ref(number)] = when(at)
    return result


def payload(key: Ref, value) -> dict:
    if value is None:
        return {"uri": f"asset://{key.source}"}
    if key.stream == "chat":
        return {"messages": [value]}
    field = {
        "image": "caption",
        "video": "caption",
        "audio": "transcript",
        "activity": "name",
        "sensor": "samples",
    }.get(key.stream)
    return {"data": {field: value}} if field else {"text": value}


def ingest(memory: Memory, *, through: int = DAYS[-1]) -> None:
    writes = [(LATE.get(n, at), n, 1, value) for n, (at, _, value) in ROWS.items()]
    writes.extend((seen, n, 2, value) for n, (seen, value) in EDITS.items())
    for seen, number, version, value in sorted(writes):
        key = ref(number)
        observed = when(seen)
        if observed > cutoff(through):
            break
        if version == 1:
            memory.add(
                stream=key.stream,
                source=key.source,
                at=when(ROWS[number][0]),
                observed_at=observed,
                **payload(key, value),
            )
        elif value is None:
            memory.delete(key, observed_at=observed)
        else:
            memory.update(key, observed_at=observed, **payload(key, value))


def score(comparisons: list) -> dict:
    """Micro counts over sets. A stale version both misses its target and adds noise."""
    hits = sum(len(gold & got) for gold, got in comparisons)
    targets = sum(len(gold) for gold, _ in comparisons)
    returned = sum(len(got) for _, got in comparisons)
    return {
        "hits": hits,
        "targets": targets,
        "extra": returned - hits,
        "precision": round(hits / returned, 4) if returned else None,
        "recall": round(hits / targets, 4) if targets else None,
        "f1": round(2 * hits / (targets + returned), 4) if targets + returned else None,
    }


def pairs(groups: list, times: dict, cross_day: bool) -> set:
    result = set()
    for group in groups:
        for a, b in combinations(group, 2):
            if cross_day and a in times and b in times and times[a].date() == times[b].date():
                continue
            result.add(frozenset((a, b)))
    return result


def by_time(times: dict) -> list:
    """Naive alternative with perfect source visibility and no content cues."""
    groups = []
    last = None
    for key, at in sorted(times.items(), key=lambda item: item[1]):
        if last is None or at - last > timedelta(hours=2):
            groups.append(set())
        groups[-1].add(key)
        last = at
    return groups


def grouping(snapshots: dict, *, cross_day=False) -> dict:
    comparisons = []
    coverage = []
    duplicates = 0
    owner_mixups = 0
    for day, groups in snapshots.items():
        times = visible(day)
        wanted = set(times)
        stories = [refs(" ".join(story)) & wanted for story in GROUPS]
        gold = stories if cross_day else [refs(ep) & wanted for story in GROUPS for ep in story]
        actual = pairs(groups, times, cross_day)
        comparisons.append((pairs(gold, times, cross_day), actual))
        found = set().union(*groups)
        coverage.append((wanted, found))
        duplicates += sum(map(len, groups)) - len(found)
        # My playing vs my sister's, and my commute vs my brother's competition.
        for left, right in ((2, 3), (0, 5)):
            owner_mixups += sum(bool(p & stories[left] and p & stories[right]) for p in actual)
    return {
        "pairs": score(comparisons),
        "sources": score(coverage),
        "duplicate_memberships": duplicates,
        "different_people_pairs": owner_mixups,
    }


def evidence(memory: Memory, details=False) -> dict:
    results = []
    invalid = 0
    for case in CASES:
        got = set(memory.recall(case.query, limit=LIMIT, as_of=cutoff(case.day)).sources)
        invalid += len(got - visible(case.day).keys())
        results.append((refs(case.expected), got))
    report = {
        **score(results),
        "questions": len(results),
        "positive": sum(bool(g) for g, _ in results),
        "complete": sum(bool(g) and g <= r for g, r in results),
        "exact_positive": sum(bool(g) and g == r for g, r in results),
        "correct_empty": sum(not g and not r for g, r in results),
        "invalid_sources": invalid,
        "by_kind": {
            kind: score([pair for c, pair in zip(CASES, results) if c.kind == kind])
            for kind in sorted({case.kind for case in CASES})
        },
    }
    if details:
        report["cases"] = [
            {
                "case": case,
                "returned": labels(got),
            }
            for case, (_, got) in zip(CASES, results)
        ]
    return report


def evaluate(memory: Memory, details=False) -> dict:
    episodes = {}
    memories = {}
    for day in DAYS:
        scope = {"as_of": cutoff(day), "limit": 100}
        episodes[day] = [
            {segment.ref for segment in ep.segments} for ep in memory.timeline(**scope)
        ]
        if hasattr(memory, "memories"):
            memories[day] = [set(story.sources) for story in memory.memories(**scope)]
    report = {
        "sha256": fingerprint(),
        "time_only": grouping({day: by_time(visible(day)) for day in DAYS}),
        "episodes": grouping(episodes),
        "cross_day": grouping(memories, cross_day=True) if memories else None,
        "evidence": evidence(memory, details),
    }
    if details:
        for name, snapshots in (("episodes", episodes), ("cross_day", memories)):
            if snapshots:
                report[name]["groups"] = {
                    day: [labels(group) for group in groups]
                    for day, groups in snapshots.items()
                }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true", help="include per-query predictions")
    parser.add_argument("--mlx", metavar="PATH", help="optional local MLX model for writes")
    args = parser.parse_args()
    options = {}
    if args.mlx:
        from timem import Model

        options["model"] = Model.mlx(args.mlx)
    if fingerprint() != SHA256:
        raise SystemExit("Evolution fixture changed. Scores are no longer comparable.")
    with Memory(**options) as memory:
        ingest(memory)
        print(json.dumps(evaluate(memory, args.details), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
