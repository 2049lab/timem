"""A fixed bilingual transfer check for source retrieval, with no topic annotations.

Run with the installed SDK: python benchmarks/transfer.py
A source number denotes revision 1 unless suffixed with @version. Gold sets contain
the records needed to establish the answer. A related record with no answer
counts as an extra retrieval. Empty gold means the answer is unavailable at that
cutoff. This checks evidence selection only, without generating or grading prose.
"""

import argparse
from datetime import datetime

from timem import Memory

END = "07 20:00"
LIMIT = 6


def clock(value: str) -> datetime:
    """September 2025, local wall clock at UTC+08:00."""
    return datetime.fromisoformat(f"2025-09-{value}+08:00")


def seed(m: Memory) -> None:
    def add(source, when, stream, text, *, seen=None):
        return m.add(
            text,
            source=source,
            stream=stream,
            at=clock(when),
            observed_at=clock(seen or when),
        )

    add("01", "01 07:30", "notes", "自行车的备用钥匙塞在鞋柜上层那只蓝手套里，省得又找半天。")
    add("02", "01 08:05", "chat", "洗碗的手套破了，路过小超市帮忙买双厚点的。")
    add(
        "03",
        "01 09:10",
        "chat",
        "The repair shop wants a clear photo of the label underneath my green desk lamp before they'll take it in.",
    )
    add(
        "04",
        "01 10:30",
        "notes",
        "The bedside lamp flickers when the fan is on. Try a different socket.",
    )
    add(
        "05",
        "01 11:35",
        "image",
        "On my workbench, the green desk lamp turned upside down. Finally got the little sticker in focus.",
    )
    add(
        "06",
        "01 12:10",
        "transcript",
        "阳台下午晒得太狠了，小葱叶尖都黄了，挪到厨房窗台试试看。",
    )
    add(
        "07",
        "01 13:20",
        "chat",
        "The spare key to the studio is back in the envelope behind the clock.",
    )
    plan = add(
        "08",
        "01 15:00",
        "document",
        "Friday's rehearsal is in the dance studio above the bakery.",
    )
    add("09", "01 18:20", "document", "您订的露营睡垫已发货，包裹编号 K74。")
    add("10", "01 19:30", "chat", "周六的 potluck 我来做南瓜沙拉吧，还用上回那个方子。")
    add(
        "11", "01 20:15", "notes", "Try the new bakery near the station before the early train."
    )
    add("12", "02 08:00", "activity", "骑车去菜场，回来绕湖一圈。")
    add(
        "13",
        "02 09:15",
        "document",
        "Library notice: the reading room printer will be offline this afternoon.",
    )
    add("14", "02 10:00", "chat", "南瓜沙拉这次别撒腰果了，小禾对坚果过敏。")
    add(
        "15",
        "02 11:15",
        "chat",
        "Parcel K74 was too long for the pickup locker. We'll keep it for collection.",
    )
    add(
        "16",
        "02 13:30",
        "notes",
        "Yesterday's flatbread went stiff by lunch. Next batch goes straight into a damp towel while still warm.",
    )
    add(
        "17",
        "02 14:40",
        "document",
        "Parcel K47 has been collected from the locker near the pharmacy.",
    )
    add("18", "02 16:00", "chat", "Can I leave my violin at your place after rehearsal?")
    m.update(
        plan,
        text="Friday's rehearsal has moved to the music room in the old lighthouse.",
        observed_at=clock("02 17:00"),
    )
    add("19", "02 19:00", "transcript", "雨太大了，今晚不去排练，留在家练琴。")
    add("20", "03 07:50", "notes", "Picked up K74 at the dry cleaner's on the way to work.")
    add("21", "03 09:00", "notes", "今晚加班，得找人帮忙。猫的药要拌进半罐湿粮。")
    add("22", "03 10:05", "chat", "阿姨上次借的那本花谱还在茶几上。")
    add(
        "23",
        "03 11:20",
        "transcript",
        "阿姨刚在电话里说，今晚八点过来给猫喂药。",
        seen="03 14:20",
    )
    add("24", "03 17:15", "document", "电影票两张，周五晚场，凭取票码入场。")
    add("25", "04 08:25", "image", "Fresh basil in the blue pot on the kitchen windowsill.")
    add(
        "26",
        "04 09:10",
        "document",
        "Saturday train reservation. Coach six, seat twelve, window.",
    )
    add(
        "27",
        "04 10:15",
        "notes",
        "Saving The Quiet Orchard for the train. A few chapters should last the whole ride.",
    )
    add("28", "04 12:00", "chat", "你推荐的《潮水退去之后》借到了，打算睡前翻两页。")
    add("29", "04 16:40", "image", "厨房窗台那盆小葱冒了两根新芽，叶尖也不发黄了。")
    add(
        "30",
        "04 17:30",
        "chat",
        "The photo lab ran out of matte paper. My print order for the garden exhibit will be a day late.",
    )
    add("31", "04 19:10", "activity", "Walked home after dinner instead of taking the bus.")
    add(
        "32",
        "05 11:05",
        "notes",
        "Picked up the garden exhibit prints. We got the matte finish after all, and every color looks right.",
    )
    add(
        "33",
        "05 23:15",
        "transcript",
        "The last bus never came on Friday night, so I split a taxi with two people from the queue.",
    )
    add("34", "06 09:10", "image", "车站门口的面包店已经排了好长的队。")
    add("35", "06 12:00", "activity", "给猫剪了指甲，补了一袋猫砂。")
    add(
        "36",
        "07 16:00",
        "notes",
        "Finished the jigsaw at last. One corner piece was under the workbench.",
    )


# Pairs 05/06 and 09/10 change only the knowledge cutoff.
REHEARSAL = "Where is Friday's rehearsal?"
MEDICINE = "阿姨说今晚几点过来给猫喂药？"

# Each row fixes the cutoff, literal query and required source revisions.
CASES = (
    (END, "自行车的备用钥匙放在哪儿了？", ("01",)),
    (END, "出门骑车时要是弄丢了开锁那把，家里还有另一把吗？", ("01",)),
    (END, "What did the repair shop need before taking in my green desk lamp?", ("03",)),
    (END, "What was the picture I took at my workbench for?", ("03", "05")),
    ("01 18:00", REHEARSAL, ("08",)),
    ("02 18:00", REHEARSAL, ("08@2",)),
    (END, "周六的 potluck 我答应做什么？为了谁要省掉哪样配料？", ("10", "14")),
    (
        END,
        "Why didn't my 露营睡垫 fit the usual pickup arrangement, and where did I get it?",
        ("09", "15", "20"),
    ),
    ("03 13:00", MEDICINE, ()),
    ("03 15:00", MEDICINE, ("23",)),
    (END, "小葱为什么换了地方，挪过去后长得怎么样？", ("06", "29")),
    (END, "How was I going to keep the flatbreads from going hard?", ("16",)),
    (END, "在车站等车，哪本书是特意留给这趟 train ride 的？", ("27",)),
    (END, "What held up my print order, and how did the pictures turn out?", ("30", "32")),
    (END, "How did I get home when I was stranded on Friday night?", ("33",)),
    (END, "Who originally gave me the green desk lamp?", ()),
    (END, "我第一次去北海道是哪一年？", ()),
)


def ratio(hits: int, total: int) -> str:
    return f"{hits}/{total} ({hits / total:.1%})" if total else "undefined (0/0)"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mlx", metavar="PATH", help="optional local MLX model for writes")
    args = parser.parse_args()
    options = {}
    if args.mlx:
        from timem import Model

        options["model"] = Model.mlx(args.mlx)
    correct = required = returned = 0
    answerable = complete = exact = abstained = missed = 0
    print(f"Source retrieval, limit={LIMIT}")
    with Memory(**options) as m:
        seed(m)
        for index, (cutoff, question, gold) in enumerate(CASES, start=1):
            refs = m.recall(question, as_of=clock(cutoff), limit=LIMIT).sources
            ids = [r.source if r.version == 1 else f"{r.source}@{r.version}" for r in refs]
            actual, expected = set(ids), set(gold)
            correct += len(expected & actual)
            required += len(expected)
            returned += len(actual)
            if expected:
                answerable += 1
                complete += expected <= actual
                exact += expected == actual
                missed += not actual
            else:
                abstained += not actual
            print(f"{index:02d}  gold={','.join(gold) or '-'}  returned={','.join(ids) or '-'}")

    print("Micro source recall", ratio(correct, required))
    print("Micro source precision, including negative queries", ratio(correct, returned))
    print("All required sources found, extras allowed", ratio(complete, answerable))
    print("Exact source set on answerable queries", ratio(exact, answerable))
    print("Correct empty results", ratio(abstained, len(CASES) - answerable))
    print("Empty results on answerable queries", ratio(missed, answerable))


if __name__ == "__main__":
    main()
