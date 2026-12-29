"""Exercise evolving, evidence-backed questions with a fictional, offline model."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from timem.pursuits import evolve, work_count

QUESTION = "如何帮助孩子辨认不同的候鸟？"
STAGES = (
    ("提出", "你计划画一本候鸟图鉴。", ""),
    ("修正", "你决定先试录鸟鸣。", "暂缓插图，尝试用声音辨认。"),
    ("反证", "你发现单听录音也容易认错。", "录音无法完全取代插图。"),
)
SPEECH = {
    1: "我想做一本候鸟图鉴，让孩子也能认出候鸟。",
    2: "我计划先画羽毛的花纹，方便孩子观察。",
    17: "我发现夜里看不清羽毛，想先试录鸟鸣。",
    18: "我决定暂缓画图，先让孩子听录音辨认候鸟。",
    33: "孩子听录音时仍会认错候鸟，我想再配一张插图。",
    34: "我发现只靠鸟鸣也不行，要补上羽毛图。",
}


def history(size=18):
    start = datetime(2025, 1, 15, tzinfo=timezone.utc)
    rows = []
    for i in range(1, size + 1):
        date = start + timedelta(days=i - 1)
        rows.append(
            {
                "id": f"host-only-{i}",
                "source": f"host-only-note-{i}",
                "original": f"host-only-page-{i}",
                "offset": i,
                "utterance": f"host-only-turn-{i}",
                "at": date.timestamp(),
                "day": date.date().isoformat(),
                "kind": "本人发言" if i in SPEECH else "相关材料",
                "name": "手记" if i in SPEECH else "资料",
                "quote": SPEECH.get(i, f"候鸟观察手册第{i}条，保护栖息地。"),
                "horizon": "",
            }
        )
    return rows


def answer(stage=0, parent=0, **overrides):
    relation = ("提出", "尝试", "约束")[stage]
    return {
        "question": QUESTION,
        "parent": parent,
        "relation": relation,
        "what": STAGES[stage][1],
        "why": "方便孩子辨认候鸟。",
        "change": "",
        "uncertainty": "",
        "refs": [1, 2],
        **overrides,
    }


def link(stage=1, i=1, parent=1, **overrides):
    return {
        "i": i,
        "parent": parent,
        "relation": STAGES[stage][0],
        "change": STAGES[stage][2],
        **overrides,
    }


class Model:
    """Replay only the numbered passages made available to each call."""

    def __init__(self, response=None, version="fiction-1", *, links=None):
        self.calls = []
        self.version = version
        self.response = response
        self.links = links

    def generate(self, prompt, raw):
        assert raw is None
        assert "host-only-" not in prompt
        data = json.loads(prompt.rsplit("\n", 1)[-1])
        self.calls.append(data)
        fresh, prior = data["新材料"], data["旧线索"]
        assert all(len(row) == 4 for row in fresh)
        if "候选" not in data:
            assert prior == []
            assert [row[0] for row in fresh] == list(range(1, len(fresh) + 1))
            stage = {SPEECH[17]: 1, SPEECH[33]: 2}.get(fresh[0][-1], 0)
            items = [answer(stage)] if self.response is None else self.response
        else:
            drafts = data["候选"]
            assert drafts and prior and all(old["evidence"] for old in prior)
            assert [draft["i"] for draft in drafts] == list(range(1, len(drafts) + 1))
            refs = {ref for draft in drafts for ref in draft["refs"]}
            assert [row[0] for row in fresh] == sorted(refs)
            if self.links is not None:
                items = self.links
            else:
                stage = 2 if fresh[0][-1] == SPEECH[33] else 1
                items = [
                    link(stage, draft["i"], old["n"])
                    for draft in drafts
                    for old in prior
                    if draft["question"] == old["question"]
                ]
        return json.dumps({"items": items}, ensure_ascii=False)


def test_question_evolves_across_calendar_boundaries_and_keeps_its_predecessors():
    rows = history(34)
    model = Model()
    cards, cache, done = evolve([rows], model, {})
    assert done == work_count([rows]) == 3
    assert [len(call["新材料"]) for call in model.calls] == [16, 16, 2, 2, 2]
    first_read, second_read, second_link, third_read, third_link = model.calls
    assert all(not call["旧线索"] for call in (first_read, second_read, third_read))
    assert SPEECH[17] not in str(first_read)
    assert SPEECH[1] not in str(second_read)
    assert SPEECH[1] in str(second_link["旧线索"][0]["evidence"])
    assert SPEECH[33] not in str(second_link)
    assert SPEECH[18] in str(third_link["旧线索"][0]["evidence"])
    first, middle, last = sorted(cards, key=lambda c: c["end"])
    assert first["track"] == middle["track"] == last["track"]
    assert (middle["predecessor"], last["predecessor"]) == (first["id"], middle["id"])
    assert len({card["id"] for card in cards}) == 3
    for i, card in enumerate([first, middle, last]):
        assert card["question"] == QUESTION
        assert card["relation"] == STAGES[i][0]
        assert card["title"] and card["what"]
        assert {"change", "why", "uncertainty"} <= card.keys()
        assert card["basisStart"] <= card["start"] <= card["end"] <= card["basisEnd"]
        assert rows[i * 16] in card["events"]
        assert all(event in rows[: (i + 1) * 16] for event in card["events"])

    regrouped = [[], rows[:5], rows[5:17], rows[17:19], rows[19:], []]
    assert work_count(regrouped) == done
    assert evolve(regrouped, Model(), {}) == (cards, cache, done)
    reader = Model()
    saved = json.loads(json.dumps(cache))
    assert evolve(regrouped, reader, saved, limit=0) == (cards, cache, done)
    assert not reader.calls


def test_budget_resume_and_append_recompute_only_the_open_tail():
    rows = history(19)
    model = Model()
    first, cache, done = evolve([rows[:18]], model, {}, limit=1)
    assert len(first) == done == 1
    cards, cache, done = evolve([rows[:18]], model, cache, limit=1)
    assert len(cards) == done == 2
    assert first[0] in cards
    next_model = Model()
    grown, updated, done = evolve([rows], next_model, cache, limit=1)
    assert done == 2
    assert len(next_model.calls) == 2
    assert "候选" in next_model.calls[1]
    assert next_model.calls[0]["新材料"][-1][-1] == rows[-1]["quote"]
    assert first[0] in grown
    assert (grown, updated, done) == evolve([rows], Model(), {})
    assert evolve([rows], Model(version="fiction-2"), updated, limit=0) == ([], {}, 0)


def test_withdrawing_an_early_source_invalidates_its_descendants():
    rows = history()
    cards, cache, _ = evolve([rows], Model(), {})
    assert len(cards) == 2
    reader = Model()
    assert evolve([rows[1:]], reader, cache, limit=0) == ([], {}, 0)
    assert evolve([], reader, cache, limit=0) == ([], {}, 0)
    assert not reader.calls


@pytest.mark.parametrize(
    "bad",
    [
        {"refs": [3, 4]},
        {"refs": [1, 5]},
        {"refs": [0, 1]},
        {"refs": [True, 2]},
        {"parent": 1, "relation": "延续"},
        {"relation": "已达成"},
    ],
)
def test_reject_unbound_sources_unknown_relations_and_missing_parents(bad):
    model = Model([answer(**bad)])
    assert not evolve([history(4)], model, {})[0]


def test_only_host_can_supply_identity_locations_and_time():
    rows = history(5)
    forged = answer(id="forged", track="forged", events=[], source="forged", start=-1, end=-1)
    cards, cache, _ = evolve([rows], Model([forged]), {})
    (card,) = cards
    assert card["events"] == rows[:2]
    assert card["start"] == rows[0]["at"]
    assert card["end"] == rows[1]["at"]
    assert card["basisEnd"] == rows[-1]["at"]
    assert "forged" not in json.dumps([cards, cache])


def test_text_budget_and_cancellation():
    rows = history(16)
    for row in rows:
        row["quote"] = row["quote"].ljust(150, "海")
    assert work_count([rows]) == 2
    reader = Model()
    with pytest.raises(InterruptedError):
        evolve([rows], reader, {}, current=lambda: False)
    assert not reader.calls


def test_changing_a_middle_quote_expires_its_successors_but_not_the_first_track():
    rows = history(34)
    cards, cache, done = evolve([rows], Model(), {})
    assert done == 3
    first = min(cards, key=lambda card: card["end"])
    corrected = rows.copy()
    corrected[16] = {**rows[16], "quote": "我决定继续画图，暂时没有录鸟鸣的计划。"}
    reader = Model()
    remaining, kept, completed = evolve([corrected], reader, cache, limit=0)
    assert completed == 1
    assert remaining == [first]
    _, prefix, _ = evolve([rows[:16]], Model(), {})
    assert {k: v for k, v in kept.items() if k.startswith("link/")} == {
        k: v for k, v in prefix.items() if k.startswith("link/")
    }
    assert len([k for k in kept if k.startswith("read/")]) == 2
    assert not reader.calls


def test_old_reference_numbers_cannot_stand_in_for_new_evidence():
    rows = history()
    first, cache, _ = evolve([rows[:16]], Model(), {})
    # Only two pieces of new evidence exist. A third reference would be unbound.
    model = Model([answer(1, refs=[1, 3])])
    cards, _, _ = evolve([rows], model, cache)
    assert cards == first
    assert len(model.calls) == 1 and len(model.calls[0]["新材料"]) == 2


def test_new_question_can_start_without_appropriating_the_previous_track():
    rows = history()
    first, cache, _ = evolve([rows[:16]], Model(), {})
    rows[16]["quote"] = "我计划在家种薄荷，让厨房也能采到新鲜香草。"
    rows[17]["quote"] = "我决定在窗边试种薄荷，先观察一周光照。"
    separate = answer(
        question="如何在厨房种出薄荷？",
        what="你决定在窗边试种薄荷。",
        why="做饭时能采到新鲜香草。",
    )
    cards, _, _ = evolve([rows], Model([separate]), cache)
    assert len(cards) == 2
    (later,) = [card for card in cards if card != first[0]]
    assert later["track"] != first[0]["track"]
    assert later["events"] == rows[16:]
    assert not later["predecessor"]


def test_rephrasing_a_correction_cannot_create_a_self_referential_predecessor():
    rows = history()
    first, cache, _ = evolve([rows[:16]], Model(), {})
    repeated = Model(
        [answer(1), answer(1, question="夜里认不出候鸟该怎么办？")],
        links=[link(i=1), link(i=2)],
    )
    cards, _, _ = evolve([rows], repeated, cache)
    assert first[0] in cards
    assert all(card["predecessor"] != card["id"] for card in cards)
    assert len({card["id"] for card in cards}) == len(cards)


def test_only_a_cited_personal_quote_can_establish_why():
    rows = history(4)
    rows[2]["quote"] = "为了保护湿地，志愿队决定减少夜间照明。"
    for proposed, expected in (
        ("让孩子也能认出候鸟", "让孩子也能认出候鸟"),
        ("方便孩子观察", ""),  # True of another, uncited utterance.
        ("为了保护湿地", ""),  # Quoted from a cited document, not the speaker.
        ("你想成为知名画家", ""),
    ):
        model = Model([answer(refs=[1, 3], why=proposed)])
        cards, _, _ = evolve([rows], model, {})
        (card,) = cards
        assert card["why"] == expected
        assert card["events"] == [rows[0], rows[2]]


def test_identical_duplicate_does_not_advance_the_question_but_conflicting_versions_fail():
    rows = history()
    assert evolve([rows[:10], rows[8:]], Model(), {}) == evolve([rows], Model(), {})
    revised = {**rows[0], "quote": "我暂时不想画图。"}
    with pytest.raises(ValueError):
        evolve([rows, [revised]], Model(), {})


def test_material_alone_does_not_start_a_personal_question():
    reader = Model()
    packet = [history(16)[2:]]
    cards, cache, done = evolve(packet, reader, {})
    assert done == work_count(packet)
    assert not cards and not cache and not reader.calls


def test_child_inherits_the_whole_time_range_behind_the_original_question():
    rows = history()
    rows[0]["kind"] = "相关材料"
    rows[0]["quote"] = "观鸟手册建议先观察羽毛颜色。"
    parent, cache, _ = evolve([rows[:16]], Model([answer(refs=[2])]), {})
    assert parent[0]["start"] == rows[1]["at"]
    assert parent[0]["basisStart"] == rows[0]["at"]
    cards, _, _ = evolve([rows], Model(), cache)
    (child,) = [card for card in cards if card["predecessor"] == parent[0]["id"]]
    assert child["events"] == rows[16:]
    assert child["basisStart"] == parent[0]["basisStart"]
    assert child["basisEnd"] == rows[-1]["at"]


def test_rephrasing_a_root_question_does_not_change_the_track():
    rows = history(2)
    original, _, _ = evolve([rows], Model(), {})
    paraphrase = answer(question="怎样让孩子学会分辨各种候鸟？")
    revised, _, _ = evolve([rows], Model([paraphrase]), {})
    assert original[0]["track"] == revised[0]["track"]
    repeated, _, _ = evolve([rows], Model([answer(), paraphrase]), {})
    assert len({card["id"] for card in repeated}) == len(repeated)


def test_repeated_question_alone_cannot_override_a_rejected_link():
    rows = history()
    first, cache, _ = evolve([rows[:16]], Model(), {})
    repeated = answer(1, parent=0, relation="提出")
    cards, _, _ = evolve([rows], Model([repeated], links=[]), cache)
    (later,) = [card for card in cards if card != first[0]]
    assert later["track"] != first[0]["track"]
    assert not later["predecessor"]
    assert later["events"] == rows[16:]


def test_linking_an_old_question_cannot_rewrite_the_new_observation_or_citations():
    rows = history(19)
    first, cache, _ = evolve([rows[:16]], Model(), {})
    draft = answer(1, question="怎么让孩子通过鸟鸣辨认候鸟？", refs=[2])
    forged = link(question="已经出版图鉴了吗？", what="你已经完成插图。", refs=[1, 3])
    model = Model([draft], links=[forged])
    cards, updated, done = evolve([rows], model, cache)
    reading, matching = model.calls
    assert not reading["旧线索"] and SPEECH[1] not in str(reading)
    assert matching["新材料"] == [reading["新材料"][1]]
    assert matching["候选"][0]["what"] == draft["what"]
    (later,) = [card for card in cards if card["predecessor"] == first[0]["id"]]
    assert later["title"] == draft["question"]
    assert later["what"] == draft["what"]
    assert later["events"] == [rows[17]]
    assert later["relation"] == "修正"
    assert evolve([rows], Model(), updated, limit=0) == (cards, updated, done)


def test_literal_reason_from_an_unrelated_conversation_is_withheld():
    rows = history(2)
    rows[0]["quote"] = "为了准备明天的野餐买了水果。"
    rows[1]["quote"] = "本周我准备在黄昏时录制候鸟的声音。"
    draft = answer(
        question="如何用鸟鸣辨认候鸟？", what="准备在黄昏录制鸟鸣。", why="为了准备明天的野餐"
    )
    (card,), saved, _ = evolve([rows], Model([draft]), {})
    assert card["events"] == [rows[1]]
    assert not card["why"]
    assert "野餐" not in json.dumps(saved, ensure_ascii=False)


def test_link_can_rephrase_the_purpose_but_never_retroactively_change_the_root():
    rows = history()
    original, cache, _ = evolve([rows[:16]], Model(), {})
    broader = "能见度不同时如何帮助孩子认识候鸟？"
    cards, _, _ = evolve([rows], Model(links=[link(shared=broader)]), cache)
    assert cards[0] == original[0]
    assert cards[1]["track"] == cards[0]["track"]
    assert cards[1]["question"] == broader
    assert cards[0]["question"] == QUESTION


def test_unrelated_originals_cannot_link_through_repeated_model_wording():
    rows = history()
    first, cache, _ = evolve([rows[:16]], Model(), {})
    rows[16]["quote"] = "锅里放盐。"
    rows[17]["quote"] = "锅盖打开。"
    matching = Model([answer()], links=[link()])
    cards, _, _ = evolve([rows], matching, cache)
    assert cards[0] == first[0]
    assert cards[1]["track"] != cards[0]["track"]
    assert not cards[1]["predecessor"]
    assert len(matching.calls) == 1
