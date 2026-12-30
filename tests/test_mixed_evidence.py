"""A mixed-language topic needs real textual anchors, even in a continuation."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from timem.evidence import EvidencePolicy
from timem.passage_query import PassageQuery
from timem.passages import PassageIndex, Source, Turn


def dialogue(day, *parts):
    at = datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=day)
    return Source(
        at,
        parts,
        raw=True,
        turns=tuple(Turn(str(i), ("user", "assistant")[i % 2]) for i in range(len(parts))),
    )


def read(docs, term, *, vectors=None, allowed=None, intent="continue", limit=4):
    index = PassageIndex()
    scope = dict.fromkeys(docs, "rev")
    try:
        index.sync(scope, docs.__getitem__)
        return index.recall(
            term,
            allowed=scope if allowed is None else allowed,
            versions=dict.fromkeys(scope, 1),
            limit=limit,
            vectors=vectors,
            policy=EvidencePolicy(context_type="session", intent=intent, max_chars=1200),
        )
    finally:
        index.close()


@pytest.mark.parametrize("term", ["岩层勘探 ER", "岩层勘探ER", "er 岩层勘探", "ER岩层勘探"])
def test_mixed_topic_beats_paths_repeated_lookups_and_quoted_work(term):
    docs = {
        "work": dialogue(0, "岩层勘探如何下钻？", "已经完成测绘，采用 ER 机型。下一步放样。"),
        "echo": dialogue(3, "还记得岩层勘探 ER 吗？"),
        "test": dialogue(
            4,
            "检索测试，目标是找回岩层勘探 ER 的原讨论。",
            "已完成查询，下一步检查返回的会话。",
        ),
        "quote": dialogue(5, "复述原问题：岩层勘探 ER 的目标、已完成的进度、决策和下一步。"),
    }
    for n in range(6, 90):
        docs[f"lookup{n}"] = dialogue(n, "还记得岩层勘探 ER 吗？")
        docs[f"path{n}"] = dialogue(
            n,
            "目标是检查岩层勘探。"
            + "文件" * 100
            + f"/server/work/file{n}.py。已完成检查，下一步整理。"
            + "附件" * 100,
        )
    hits = read(docs, term)
    assert hits[0].item == "work"
    assert hits[0].parts == (0, 1) and hits[0].paired
    assert not any(h.item.startswith("path") for h in hits)
    assert len([h for h in hits if h.item.startswith("lookup") or h.item == "echo"]) == 1
    assert not read(docs, term, allowed={"work": "stale"})


@pytest.mark.parametrize("term", ["草原 UV", "草原UV", "uv草原"])
def test_alias_needs_independent_boundaries_even_when_a_vector_matches(term):
    class Vectors:
        def query(self, term, *, allowed, limit):
            return [dict(item=k, chunk=0, version=1, score=0.99) for k in allowed]

    docs = {
        name: dialogue(i, "草原 " + name)
        for i, name in enumerate(
            ["SUV", "UV2", "uV_data", "report.uv", "/UV/job", "A-UV", "无缩写"]
        )
    }
    assert not read(docs, term, vectors=Vectors())
    docs["match"] = dialogue(0, "🌾草原UV怎么防护？", "优先遮阳。")
    (hit,) = read(docs, term, vectors=Vectors())
    assert hit.item == "match" and hit.span == (1, 5)


def test_title_does_not_hide_a_real_exchange_or_supply_a_missing_anchor():
    source = dialogue(1, "EX 的摆放位置呢？", "潮池勘测决定放在西侧。")
    docs = {
        "exchange": replace(
            source,
            title="潮池勘测 EX",
            title_count=1,
            parts=("潮池勘测 EX", *source.parts),
            turns=(None, source.turns[0], replace(source.turns[1], offset=1)),
        ),
        "separate": dialogue(2, "潮池勘测。", "已经完成。", "EX 装车了吗？"),
        "embedded": dialogue(3, "潮池勘测完成了吗？", "export complete."),
    }
    (hit,) = read(docs, "潮池勘测 EX")
    assert hit.item == "exchange" and hit.parts == (1, 2)
    assert hit.span == (0, 2)
    assert not read(docs, "潮池勘测 EX", intent="verify")


def test_nearest_genuine_acronym_supplies_the_original_span():
    q = PassageQuery("沙丘 ID")
    text = "沙丘 identity。另一个条目的沙丘 ID 在北侧。"
    _, start, end = q.locate(text)
    assert text[start:end] == "沙丘 ID" and start == text.rindex("沙丘")
    assert not q.locate("沙丘" + "其他内容" * 80 + " ID")


def test_real_question_and_historical_work_are_not_an_automatic_penalty():
    docs = {
        "plan": dialogue(0, "湿地取样 CT 请继续。", "决定先试两组，下一步要不要调整取样时间？"),
        "lookup": dialogue(1, "还记得湿地取样 CT 吗？", "再找一次。"),
    }
    assert read(docs, "湿地取样CT", limit=1)[0].item == "plan"
    assert read(docs, "湿地取样 CT", allowed={"lookup": "rev"})[0].item == "lookup"


def test_heading_cannot_replace_direct_but_reordered_dialogue():
    s = dialogue(1, "ZX 适用于哪类风帆？", "用于轻风，转向前先缩短前帆。")
    docs = {
        "a": replace(
            s,
            title="风帆 ZX",
            title_count=1,
            parts=("风帆 ZX", *s.parts),
            turns=(None, *s.turns),
        )
    }
    (hit,) = read(docs, "风帆 ZX")
    assert hit.parts == (1, 2)


def test_retrieval_reports_and_long_single_requests_do_not_imply_progress():
    docs = {
        "discussion": dialogue(0, "环礁 PQ 何时可以浮潜？", "早上七点潮平，先从北边下水。"),
        "log": dialogue(1, "查一下环礁 PQ 的原讨论。", "已完成查询，下一步检查返回的会话。"),
        "template": dialogue(
            2, "环礁 PQ。请按模板填写目标、进度、决策、结论及下一步。" + "请逐条列明。" * 60
        ),
    }
    assert read(docs, "环礁 PQ", limit=1)[0].item == "discussion"


def test_a_late_mention_can_still_supply_a_local_pair_of_terms():
    query = PassageQuery("芦苇 SC")
    text = "芦苇" + "其他记录" * 80 + "SC 模式适合拍摄芦苇。"
    _, start, end = query.locate(text)
    assert text[start:end] == "SC 模式适合拍摄芦苇"


def _replays():
    return {
        f"check{i}": dialogue(
            i,
            "请从先前的交流中找回北坡观星 ZR，按目标、进度、决策、结论以及下一步逐项对照，保留依据。"
            + f"本轮先核对第 {i} 份资料。"
            + "另外请标明出处。" * 40,
            "已完成扫描，北坡观星 ZR 的资料还需要逐条检查。" + "请核对记录。" * 58,
            "北坡观星 ZR 再试一次，采用相同流程。",
            f"北坡观星 ZR 第 {i} 次登记结束。",
        )
        for i in range(5, 95)
    }


def test_conversation_starting_with_an_answer_survives_repeated_openings_and_short_budget():
    parts = []
    for phase in ("天顶", "北极星", "黄道", "月相", "银河", "双星", "星团", "流星雨"):
        parts.extend(
            (
                f"北坡观星 ZR 的{phase}部分先校时，接下来用十倍物镜。" + "调整刻度。" * 65,
                f"{phase}的位置是否需要校正？",
                f"北坡观星 ZR 在{phase}记录上采用分组观测，避免光污染。" + "点亮红灯。" * 68,
                "继续处理下一项。",
            )
        )
    discussion = dialogue(0, *parts)
    discussion = replace(
        discussion,
        turns=tuple(Turn(str(i), ("assistant", "user")[i % 2]) for i in range(len(parts))),
    )
    docs = {"observations": discussion, **_replays()}
    hits = read(docs, "北坡观星 ZR")
    assert hits[0].item == "observations"
    assert len(hits) == 4
    assert sum(b - a for hit in hits for _, a, b in hit.ranges) <= 1200
    assert max(sum(b - a for _, a, b in hit.ranges) for hit in hits) < 600


def test_single_long_opening_and_real_followup_survive_repeated_work_queries():
    opening = (
        "选择合适的观测点。" * 8
        + "北坡观星"
        + "需要保持对准并规避震动。" * 5
        + "ZR 防抖支架怎么搭？"
    )
    body = [opening, "先铺稳底座，已经完成方位校正。下一步扣紧快拆板。"]
    for item in ("旋钮", "连接环", "管脚", "遮光罩", "目镜", "电池"):
        body.extend((f"{item}如何检查？", f"{item}用布包好再固定。"))
    docs = {"build": dialogue(0, *body), **_replays()}
    hits = read(docs, "北坡观星ZR")
    assert hits[0].item == "build"
    assert len(hits) == 4
    build = next(h for h in hits if h.item == "build")
    first, second = build.ranges[:2]
    assert first[0] == 0 and second[0] == 1
    assert "北坡观星" in opening[first[1] : first[2]] and "ZR" in opening[first[1] : first[2]]


def test_lookup_can_be_the_subject_of_real_work():
    docs = {
        "active": dialogue(0, "检索测试 DS 改了什么？", "检索测试 DS 已完成，下一步发布。"),
        "question": dialogue(1, "检索测试 DS 的情况呢？"),
    }
    assert read(docs, "检索测试 DS", limit=1)[0].item == "active"


def test_tiny_shared_budget_still_preserves_both_required_anchors():
    docs = {
        "plan": dialogue(0, "白鹭" + "迁徙" * 47 + "路线", "GP 数据已经完成交接，下一步转绘。")
    }
    docs.update(
        {str(i): dialogue(i, f"请找回白鹭 路线 GP 的原记录 {i}。") for i in range(1, 5)}
    )
    index = PassageIndex()
    try:
        scope = dict.fromkeys(docs, "rev")
        index.sync(scope, docs.__getitem__)
        hits = index.recall(
            "白鹭 路线 GP",
            allowed=scope,
            versions=dict.fromkeys(scope, 1),
            limit=4,
            policy=EvidencePolicy(context_type="session", intent="continue", max_chars=256),
        )
        assert hits[0].item == "plan" and hits[0].paired
        assert len(hits[0].ranges) == 2
        assert sum(b - a for h in hits for _, a, b in h.ranges) <= 256
    finally:
        index.close()


def test_bare_echo_cannot_take_half_of_a_long_primary_passage():
    docs = {"work": dialogue(0, "🧭 cedar " + "a" * 300, "cedar")}
    index = PassageIndex()
    try:
        scope = dict.fromkeys(docs, "rev")
        index.sync(scope, docs.__getitem__)
        (hit,) = index.recall(
            "cedar",
            allowed=scope,
            versions={"work": 1},
            limit=1,
            policy=EvidencePolicy(context_type="session", intent="continue", max_chars=256),
        )
        assert hit.ranges == ((0, 0, 256),)
        assert hit.parts == (0,)
    finally:
        index.close()


@pytest.mark.parametrize("term", ["冰原图集 FX", "冰原图集FX"])
def test_activity_on_named_artifacts_beats_repeated_history_checks(term):
    docs = {
        "plan": dialogue(
            1,
            "冰原图集的地形表需要复查，目标是确定手工绘制的范围。项目代号 FX。",
            "先建立坐标系。",
        ),
        "artifacts": replace(
            dialogue(
                2,
                "在当前的冰原图集 FX 目录工作。",
                "打开 /maps/冰原图集 FX/data.csv，确认图幅。",
                "等高线是否需要合并？",
                "已完成修订 /maps/冰原图集 FX/draft.svg。下一步校对经纬度。",
            ),
            turns=(
                Turn("0", "assistant"),
                Turn("1", "assistant"),
                Turn("2", "user"),
                Turn("3", "assistant"),
            ),
        ),
        "path_only": dialogue(3, "扫描 /maps/冰原图集 FX/foo.md 以排查重复目录。"),
        "report": dialogue(
            4,
            "上次关于冰原图集 FX 的讨论？",
            "已确认冰原图集 FX 的查询。",
            "继续试下冰原图集 FX。",
            "下一步用更完整的冰原图集 FX 关键词验证排名。",
        ),
        **{
            f"history{i}": dialogue(
                i,
                "上次关于冰原图集 FX 的讨论？",
                "我会调取上次的冰原图集 FX 讨论。",
                f"查了历史记录，冰原图集 FX 返回了{i}份资料。已完成，下一步继续。",
            )
            for i in range(5, 11)
        },
    }
    hits = read(docs, term)
    assert {h.item for h in hits[:2]} == {"artifacts", "plan"}
    assert "path_only" not in [h.item for h in hits]
    assert any(
        index > 0 for index, _, _ in next(h.ranges for h in hits if h.item == "artifacts")
    )
