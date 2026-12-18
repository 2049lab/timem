"""Nearby exchanges can restore context without changing the underlying evidence."""

from datetime import datetime, timedelta, timezone

import pytest

from timem import Finding, Memory, Stream

T = datetime(2025, 5, 3, tzinfo=timezone.utc)
M = timedelta(minutes=1)
LONG = "An extra pad keeps the rack level. " * 22


def test_long_response_recovers_the_request_without_following_the_next_turn():
    with Memory() as m:
        m.add("Tess: Anything else?", at=T - M, stream="chat")
        q = m.add("Ari: Describe the tool I should use.", at=T, stream="chat")
        a = m.add("Tess: " + LONG + "Use a caliper.", at=T + M, stream="chat")
        m.add("Ari: Let's have lunch.", at=T + 2 * M, stream="chat")
        assert m.recall("caliper", limit=1).sources == (a,)
        story = m.recall("caliper")
        assert story.sources == (q, a)
        assert all(not s.basis for e in story.episodes for s in e.segments)
        assert m.recall("caliper", start=T + M).sources == (a,)
        assert [s.ref for s in m.search("caliper")] == [a]


def test_long_question_and_unlabelled_answer_can_recover_each_other():
    with Memory() as m:
        q = m.add(LONG + "Who holds the key to the cabinet？", at=T)
        a = m.add("The curator.", at=T + 5 * M)
        assert m.recall("cabinet").sources == m.recall("curator").sources == (q, a)


def test_a_semantic_hit_can_restore_the_question_without_a_second_scoring_call():
    calls = []

    def scores(query, texts):
        calls.append(texts)
        return [1.0 if "raven" in text else 0.0 for text in texts]

    with Memory(similarity=scores) as m:
        q = m.add("Una: What did you see?", at=T, stream="chat")
        a = m.add("Pax: A raven.", at=T + M, stream="chat")
        m.add("private", at=T, user_id="other", stream="chat")
        m.add("private", at=T, stream="notes")
        assert m.recall("bird", stream="chat").sources == (q, a)
        assert len(calls) == 1 and all("private" not in t for t in calls[0])


def test_a_late_question_only_supports_the_answer_during_its_valid_interval():
    with Memory() as m:
        a = m.add(LONG + "Violet.", at=T + M, observed_at=T + M)
        q = m.add("Which shade?", at=T, observed_at=T + 2 * M)
        m.delete(q, observed_at=T + 3 * M)
        assert m.recall("violet", as_of=T + M).sources == (a,)
        assert m.recall("violet", as_of=T + 2 * M).sources == (q, a)
        assert m.recall("violet", as_of=T + 3 * M).sources == (a,)


@pytest.mark.parametrize(
    "outside",
    [
        {"user_id": "other"},
        {"stream": "chat"},
        {"topic": "other"},
        {"at": T - 6 * M},
        {"end": T + M / 2},
    ],
)
def test_long_reply_does_not_admit_out_of_scope_or_overlapping_turns(outside):
    with Memory() as m:
        m.add("Which shade?", **{"at": T - M, **outside})
        a = m.add(LONG + "Violet.", at=T, end=T + M)
        assert m.recall("violet").sources == (a,)


def test_processor_recall_cannot_follow_a_question_derived_from_a_forbidden_stream():
    def project(event, ctx):
        if event.text:
            return Finding(event.text)
        return Finding(ctx.history("raw")[0].text, citations=())

    def read(event, ctx):
        return Finding(str(len(ctx.recall("violet", streams="desk"))))

    policies = [
        Stream("desk", processor=project, read=("raw",)),
        Stream("restricted", processor=read, read=("desk",)),
        Stream("allowed", processor=read, read=("desk", "raw")),
    ]
    with Memory(streams=policies) as m:
        m.add("Which shade?", stream="raw", at=T)
        m.add(stream="desk", at=T + M)
        m.add(LONG + "Violet.", stream="desk", at=T + 2 * M)
        for name in ("restricted", "allowed"):
            m.add(stream=name, at=T + 3 * M)
        assert m.search(stream="restricted")[0].text == "1"
        assert m.search(stream="allowed")[0].text == "2"
