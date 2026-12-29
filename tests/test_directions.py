"""Replay owner-attributed observations without access to a live account."""

from timem.directions import directions, observe


def events(*texts):
    return [
        event
        for day, text in enumerate(texts, 1)
        for event in observe(
            f"source-{day}",
            "Journal",
            dict(id="turn", text=text, at=f"2026-03-{day:02}T18:00:00+08:00"),
        )
    ]


def test_growth_retraction_and_distinct_horizons():
    trail = events(
        "今年我想把 Aurora 做成一本图鉴，为了让孩子认出候鸟。",
        "我本周要给 Aurora 拍三张照片。",
        "我决定暂停 Aurora。",
        "我重新启动 Aurora，改为做线上图鉴。",
    )
    original = directions(trail[:1])[0]
    assert directions(trail[:3])[0]["state"] == "提到暂停"
    current = directions(reversed(trail))[0]
    assert current["id"] == original["id"] and current["state"] == "提到重启"
    assert current["stages"][0]["purpose"].endswith("让孩子认出候鸟")
    assert [e["horizon"] for e in trail] == ["今年", "本周", "", ""]
    assert directions(trail + trail) == [current]
    assert directions(trail[:1]) == [original]
    assert not directions([])
    assert directions(trail[:3], query="线上") == []


def test_attribution_and_scope():
    assert not events(
        "他跟我说：“我想做 Aurora。”",
        "Assistant: I want to finish the Aurora project",
        "转发：我希望推进 Aurora 计划",
        "我想做 Aurora，密码是 example",
    )
    for text in ("如果我停止 Aurora 会怎样？", "我没有完成 Aurora", "帮我看看 Aurora"):
        assert not directions(events(text))
    assert not directions(events("我希望你帮我改一下 Aurora 的标题"))
    assert not directions(events("Aurora 好看", "另一件事也好看"))
    assert (
        not directions(events("今天我刚刚完成 Aurora 的封面设计"))[0]["state"] == "目标已完成"
    )


def test_conflicting_and_parallel_paths():
    trail = events(
        "我计划用 Aurora 记录候鸟迁徙。",
        "我想用 Linden 记录潮汐。",
        "我准备暂停 Aurora。",
    )
    groups = {g["title"]: g for g in directions(trail)}
    assert set(groups) == {"Aurora", "Linden"}
    assert groups["Linden"]["state"] == "表达意向"
    assert groups["Aurora"]["state"] != "提到暂停"  # A plan to stop is not a stop.


def test_purpose_and_transitions_are_local_to_the_speaker_and_object():
    assert not directions(events("小林说：我决定暂停 Aurora。"))
    assert not directions(events("请润色下面这段话：\n我想启动 Aurora。"))
    assert not directions(events("老板让我准备一个 Aurora 的演示稿。"))
    assert not events("我想把 Aurora 的账号设为 sample-id，登录码 alpine-blue。")
    for phrase in (
        "我没说过我决定暂停 Aurora。",
        "我想做 Aurora 吗？",
        "I never shipped Aurora.",
        "我老板为了赶进度暂停了 Aurora。",
        "我不是为了赚钱才做 Aurora。",
    ):
        assert not directions(events(phrase))
    items = events("我想完成 Marlin。", "我决定暂停 Aurora，继续维护 Marlin。")
    states = {g["title"]: g["state"] for g in directions(items)}
    assert states == {"Marlin": "表达意向", "Aurora": "提到暂停"}
    assert events("我决定发布 Aurora。")[0]["kind"] == "意向"


def test_chinese_name_and_periods_are_distinct():
    data = events(
        "我这辈子的目标是建好海边花园。",
        "今年我想建好海边花园。",
        "今天我要打理海边花园。",
        "我决定暂停海边花园。",
    )
    assert directions(data)[0]["state"] == "提到暂停"
    goals = directions(data, intentions_only=True)
    assert len(goals) == 3
    for g in goals:
        assert (
            len({e["horizon"] for s in g["stages"] for e in s["events"] if e["kind"] == "意向"})
            == 1
        )


def test_same_words_in_separate_years_do_not_collapse():
    data = []
    for i, (at, text) in enumerate(
        (
            ("2025-12-31", "今年我想完成 Aurora 图鉴"),
            ("2026-01-01", "今年我想完成 Aurora 图鉴"),
            ("2026-02-02", "本周我想完成 Aurora 封面"),
        )
    ):
        data.extend(
            observe("journal", "Notes", dict(id=str(i), at=at + "T00:10:00+08:00", text=text))
        )
    groups = directions(data, intentions_only=True)
    assert len(groups) == 3
    assert sorted(g["count"] for g in groups) == [1, 2, 2]
    roles = [e["kind"] for g in groups for s in g["stages"] for e in s["events"]]
    assert roles.count("较长周期") == roles.count("较短周期") == 1


def test_background_is_not_an_alias_for_an_objective():
    first, other = events(
        "我想学习风景画，然后我现在做的是包装设计。",
        "最近我在找包装设计工具 Birch。",
    )
    first["terms"] = ["风景画", "包装", "包装设计", "设计"]
    other["terms"] = ["包装", "包装设计", "设计"]
    goals = directions([first, other], intentions_only=True)
    assert len(goals) == 1 and goals[0]["count"] == 1


def test_restatement_does_not_erase_work_and_mention_does_not_reopen():
    trail = events(
        "我在做 Aurora 导览。",
        "我打算做 Aurora 导览。",
        "我决定暂停 Aurora。",
        "我希望未来做 Aurora 导览。",
    )
    assert directions(trail[:2])[0]["state"] == "先有尝试，后述意向"
    assert directions(trail)[0]["state"] == "暂停后再提意向"


def test_time_of_speaking_does_not_replace_the_intended_horizon():
    assert events("今天整理照片，我想明年出版 Aurora 图鉴。")[0]["horizon"] == "明年"
    assert not events("我想完成 Aurora，手机号是 123.456.789。")
    assert not directions(events("请代写：我想完成 Aurora。"))


def test_mixed_turn_keeps_a_clear_intent_before_a_followup_question():
    event = events("我想以后做一本 Aurora 图鉴 然后你觉得应该怎么安排进度？")[0]
    assert event["kind"] == "意向"
    assert event["aim"] == "以后做一本 Aurora 图鉴"
