"""Structural and temporal ranking should work without any host SDK."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from timem.evidence import EvidencePolicy
from timem.passages import PassageIndex, Source, Turn


def session(n, *texts, title=""):
    at = datetime(2024, 1, 1, tzinfo=timezone.utc) + timedelta(hours=n)
    turns = tuple(Turn(str(i), ("user", "assistant")[i % 2]) for i in range(len(texts)))
    return Source(at, texts, title=title, turns=turns, raw=True)


def reader(docs):
    idx = PassageIndex()
    scope = dict.fromkeys(docs, "one")
    idx.sync(scope, docs.__getitem__)

    def read(term, limit=4, allowed=None, **settings):
        return idx.recall(
            term,
            allowed=scope if allowed is None else allowed,
            limit=limit,
            versions=dict.fromkeys(docs, 2),
            policy=EvidencePolicy(**settings),
        )

    return idx, read


def test_rank_independent_turns_before_truncation_and_recheck_scope():
    docs = {
        "discussion": session(
            0, "稻田夏天怎么浇水？", "🌾稻田进水口设在东埂，清晨测一次水深。", "稻田雨后呢？"
        )
    }
    docs.update(
        {str(i): session(i, f"第{i}次核对稻田的记录。", title="稻田") for i in range(1, 92)}
    )
    idx, read = reader(docs)
    hit = read("稻田")[0]
    assert hit.item == "discussion"
    assert hit.parts == (1, 0, 2)
    assert hit.span == (1, 3)
    assert read("稻田", allowed={"discussion": "stale"}) == []
    assert read("稻田", allowed={"7": "one"})[0].item == "7"
    assert read("稻田", rerank=False)[0].item == "91"
    idx.sync({}, docs.__getitem__)
    assert read("稻田") == []


def test_revisions_survive_older_discussions_and_different_answers_do_not_merge():
    docs = {
        str(i): session(i, "Where is the trailhead?", f"The trailhead is near gate {i}.")
        for i in range(70)
    }
    docs["move"] = session(71, "The revised trailhead is at the station.")
    docs["echo"] = docs["69"]
    _, read = reader(docs)
    hits = read("trailhead")
    assert hits[0].item == "move"
    assert len(hits) == 4
    assert sum(len(h.copies) for h in hits) == 1
    assert not any(h.copies for h in read("trailhead", deduplicate=False))


def test_one_long_turn_cannot_outvote_two_independent_turns():
    original = session(1, "Which bridge is open?", "The bridge near the dam.")
    one = session(2, "bridge east", "bridge west", "bridge north", title="bridge")
    one = replace(one, turns=tuple(Turn("single", "user", i * 20) for i in range(3)))
    idx, read = reader({"exchange": original, "windows": one})
    assert [h.item for h in read("bridge")] == ["exchange", "windows"]
    assert len(read("bridge")[1].parts) == 1
    with pytest.raises(ValueError):
        idx.sync({"bad": "two"}, lambda k: replace(one, turns=one.turns[:1]))


def test_revision_intent_and_complementary_evidence():
    _, read = reader(
        {
            "notes": session(
                1, "青岸工坊的报名时间暂定周四。", "青岸工坊的报名时间更正为周六。"
            ),
            "west": session(2, "Willow workshop pickup is at the red gate."),
            "east": session(3, "Willow workshop lunch starts at noon."),
        }
    )
    assert read("青岸工坊现在的报名时间是哪天？")[0].part == 1
    assert read("青岸工坊最初的报名时间是哪天？")[0].part == 0
    assert {h.item for h in read("Where is the Willow workshop pickup and when is lunch?")} == {
        "west",
        "east",
    }


def test_supporting_answer_and_budget_are_bound_to_the_same_session():
    docs = {
        "plan": session(
            0, "请继续设计野外观测", "已完成预算，下一步核对采样表。", "另一个不相关的问题。"
        ),
        "other": session(1, "野外观测的聊天记录在哪？", "请再查一下历史记录。"),
    }
    _, read = reader(docs)
    best = read("野外观测", context_type="session", intent="continue")[0]
    assert best.item == "plan" and best.parts == (0, 1)
    assert [docs[best.item].parts[i][a:b] for i, a, b in best.ranges] == list(
        docs["plan"].parts[:2]
    )
    assert read("野外观测", intent="verify")[0].parts == (0,)


def test_repeated_receipts_cannot_consume_the_whole_candidate_pool():
    docs = {"first": session(0, "Aster creek is closed after sunset.")}
    docs.update({str(i): session(i, "Aster creek opens at noon.") for i in range(1, 110)})
    _, read = reader(docs)
    assert [h.item for h in read("Aster creek", limit=2)] == ["109", "first"]


def test_adjacent_turns_can_supply_different_terms_only_for_continuation():
    _, read = reader(
        {
            "together": session(1, "请确认柳杉采样。", "RX 计划已经完成，下一步登记。"),
            "apart": session(
                2, "请确认柳杉采样。", "同意。", "现在换一个任务。", "RX 计划已经完成。"
            ),
        }
    )
    assert read("柳杉 RX") == []
    result = read("柳杉 RX", intent="continue")
    assert [h.item for h in result] == ["together"]
    assert result[0].parts == (0, 1)
    assert result[0].span == (3, 5)


def test_amount_question_excludes_same_subject_without_quantity_evidence():
    _, read = reader(
        {
            "empty": session(1, "松谷花市游客大多在下午到场。"),
            "value": session(2, "松谷花市游客有二百余人。"),
            "gap": session(3, "松谷花市游客数量尚未统计。"),
        }
    )
    assert read("松谷花市游客有多少人？", allowed={"empty": "one"}) == []
    assert read("松谷花市游客有多少人？")[0].item == "value"
    assert read("松谷花市游客有多少人？", allowed={"gap": "one"})[0].item == "gap"


def test_vector_only_chunks_have_an_independent_coordinate_space_and_budget():
    class Vectors:
        def query(self, term, *, allowed, limit):
            return [dict(item=key, version=3, chunk=2, score=0.9) for key in allowed]

    index = PassageIndex()
    scope = {"a": "one", "b": "two"}
    index.sync(
        scope,
        lambda key: Source(
            "2025-01-01T00:00:00Z", ("one reading",), vector_lengths=(15, 20, 173)
        ),
    )
    hits = index.recall(
        "forest",
        allowed=scope,
        versions=dict.fromkeys(scope, 3),
        vectors=Vectors(),
        policy=EvidencePolicy(max_chars=256),
    )
    assert [hit.ranges for hit in hits] == [((2, 0, 173),), ((2, 0, 83),)]
    assert all(h.part is None for h in hits)
    index.close()


def test_scoped_context_is_multi_label_and_never_borrows_a_different_view():
    raw = replace(
        session(
            1, "Where did the Violet project land?", "We adopted Violet because it is quiet."
        ),
        context_types=frozenset({"session", "decision", "project"}),
    )
    reading = Source(
        raw.at, ("Violet research findings",), context_types=frozenset({"knowledge"})
    )
    index = PassageIndex()
    docs = {"source": raw, "digest": reading}
    allowed = dict.fromkeys(docs, "allowed")
    index.sync(allowed, docs.__getitem__)

    def read(kind):
        return index.recall(
            "Violet",
            allowed=allowed,
            versions=dict.fromkeys(docs, 1),
            groups={"source": "digest"},
            policy=EvidencePolicy(context_type=kind),
        )

    for kind in ("original", "session", "decision", "project"):
        assert [h.item for h in read(kind)] == ["source"]
    assert [h.item for h in read("knowledge")] == ["digest"]
    assert not read("preference")
    allowed.pop("source")
    assert not read("original")
    index.close()


def test_continuation_preserves_full_cue_coverage_across_an_exchange_before_cutoff():
    docs = {
        "choice": session(0, "山林巡护使用什么电台？", "采用 AX 机型，续航更久。"),
        "work": session(1, "山林巡护 AX 的排班怎么定？", "先安排北坡，再轮到西坡。"),
        "unrelated": session(2, "登记", "山林巡护完成。", "AX 今天停机吗？"),
    }
    docs.update(
        {
            str(i): session(i, "再找一下山林巡护 AX 的原讨论。", f"第{i}轮没有命中。")
            for i in range(3, 100)
        }
    )
    _, read = reader(docs)
    results = read("山林巡护 AX", context_type="session", intent="continue", max_chars=600)
    assert [h.item for h in results[:2]] == ["choice", "work"]
    assert results[0].paired and results[0].parts == (0, 1)
    assert "unrelated" not in {h.item for h in results}
    assert read("山林巡护 AX", intent="verify", allowed={"choice": "one"}) == []


def test_continuation_retains_full_topic_evidence_when_words_change_order():
    docs = {
        "proposal": session(1, "Should we use Teal charts?", "The next step is printing maps."),
        "lookup": session(2, "Find the last charts Teal thread.", "Looking up this thread."),
    }
    _, read = reader(docs)
    assert read("charts Teal", intent="continue", limit=1)[0].item == "proposal"


def test_tight_budget_centers_both_halves_of_a_split_match():
    source = session(1, "abc " * 68 + "Juniper" + " abc" * 36, "xyz " * 81 + "G8" + " xyz" * 24)
    _, read = reader({"discussion": source})
    hit = read("Juniper G8", intent="continue", max_chars=256)[0]
    assert len(hit.ranges) == 2
    pieces = [source.parts[i][start:end] for i, start, end in hit.ranges]
    assert "Juniper" in pieces[0] and "G8" in pieces[1]
    assert sum(map(len, pieces)) <= 256
