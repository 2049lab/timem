"""Ranking must be a function of visible evidence only."""

from datetime import datetime, timedelta, timezone

import pytest

from timem import Finding, Memory, Stream

T = datetime(2024, 1, 1, tzinfo=timezone.utc)
H = timedelta(hours=1)


@pytest.mark.parametrize(
    "outside",
    [
        {"user_id": "visitor"},
        {"stream": "chat"},
        {"topic": "elsewhere"},
        {"at": T - H},
        {"observed_at": T + 3 * H},
    ],
)
def test_excluded_records_cannot_change_the_winner_or_clipping(outside):
    with Memory() as m:
        scope = dict(user_id="owner", stream="notes", topic="field")
        options = dict(**scope, start=T, as_of=T + 2 * H)
        m.add("cinder", at=T, observed_at=T, **scope)
        m.add("meadow", at=T + H, observed_at=T + H, **scope)
        before = m.recall("cinder meadow", limit=1, **options)
        full = m.recall("cinder meadow", **options)
        assert not full.truncated
        (winner,) = before.sources
        # Flood one cue to detect a global frequency count or an early limit.
        word = m.get(winner, user_id="owner").text
        hidden = dict(**scope, at=T + 2 * H, observed_at=T + 2 * H)
        hidden.update(outside)
        for i in range(80):
            m.add(f"{word} sample {i}", **hidden)
        assert m.recall("cinder meadow", limit=1, **options) == before
        assert m.recall("cinder meadow", **options) == full


@pytest.mark.parametrize("query", ["parachute", "伞"])
def test_ranked_processor_reads_enforce_uncited_origins_and_earliest_time(query):
    def summarize(event, ctx):
        assert ctx.history("raw")
        return Finding("parachute 降落伞", citations=())

    def read(event, ctx):
        matches = ctx.recall(query, streams="digest")
        return Finding("found" if matches else "absent")

    streams = [
        Stream("digest", processor=summarize, read=("raw",)),
        Stream("restricted", processor=read, read=("digest",)),
        Stream("recent", processor=read, read=("digest", "raw"), lookback=H),
        Stream("allowed", processor=read, read=("digest", "raw")),
    ]
    with Memory(streams=streams) as m:
        m.add("silk", stream="raw", at=T)
        digest = m.add(stream="digest", at=T + H)
        for name in ("restricted", "recent", "allowed"):
            m.add(stream=name, at=T + 2 * H)
        for name in ("restricted", "recent"):
            (result,) = m.search(stream=name)
            assert result.text == "absent" and not result.basis
        (allowed,) = m.search(stream="allowed")
        assert allowed.text == "found" and allowed.basis[0].ref == digest


def test_positional_question_is_never_an_implicit_topic_filter():
    with Memory() as m:
        a = m.add("first", topic="Quartz", at=T)
        b = m.add("Quartz report", at=T + H)
        assert m.recall("Quartz").sources == (a, b)
        assert m.recall(topic="Quartz").sources == (a,)
        with pytest.raises(TypeError):
            m.recall("Quartz", effort="high")


def test_nearby_reply_can_supply_an_answer_without_creating_a_link():
    with Memory() as m:
        minute = timedelta(minutes=1)
        q = m.add("A: Where is the anchor?", stream="chat", at=T, observed_at=T)
        m.add("B: Across town.", stream="other", at=T + minute, observed_at=T + minute)
        a = m.add("B: In the shed.", stream="chat", at=T + minute, observed_at=T + H)
        m.add("A: Okay.", stream="chat", at=T + 2 * minute, observed_at=T + 2 * H)
        assert m.recall("anchor", as_of=T + 2 * minute).sources == (q,)
        story = m.recall("anchor")
        assert story.sources == (q, a)
        assert not any(s.basis for e in story.episodes for s in e.segments)
        m.delete(a)
        m.add("B: On the deck.", stream="chat", at=T + H)
        assert m.recall("anchor", start=T + H).sources == ()
        assert m.recall("anchor", as_of=T + H).sources == (q, a)


def test_reply_has_to_be_close_and_cannot_cross_a_topic():
    with Memory() as m:
        q = m.add("Where is the anchor?", at=T)
        m.add("In the shed.", at=T + H)
        assert m.recall("anchor").sources == (q,)
        m.add("On the roof.", at=T + H / 30, topic="lantern")
        assert m.recall("anchor").sources == (q,)


def test_similarity_is_scoped_bounded_and_only_used_for_explicit_questions():
    calls = []

    def compare(query, passages):
        calls.append((query, passages))
        assert isinstance(passages, tuple) and len(passages) <= 64
        assert all("private" not in passage for passage in passages)
        with pytest.raises(RuntimeError):
            m.close()
        for passage in passages:
            with pytest.raises(RuntimeError):
                m.add("again")
            yield 1 if "automobile" in passage else None

    def decide(event, ctx):
        assert ctx.recall("automobile", streams="notes")
        return Finding("ok")

    with Memory(
        similarity=compare,
        streams=[Stream("audit", processor=decide, read=("notes",), lookback=2 * H)],
    ) as m:
        car = m.add("automobile", at=T, observed_at=T)
        m.add("pepper", at=T, observed_at=T)
        m.add("private", stream="other", at=T, observed_at=T)
        m.add("private", user_id="other", at=T, observed_at=T)
        m.add("private", at=T, observed_at=T + 2 * H)
        m.add(stream="audit", at=T + H, observed_at=T + 3 * H)
        assert m.search("automobile")
        assert m.timeline() and m.recall().sources
        assert not m.recall("  ").sources and not calls
        assert m.recall("car", stream="notes", as_of=T + H).sources == (car,)
        assert len(calls) == 1 and set(calls[0][1]) == {"automobile", "pepper"}
        for i in range(100):
            m.add(f"report {i}", stream="public", at=T + i * H)
        m.recall("report", stream="public")
        assert len(calls[-1][1]) == 64
        assert m.get(car).text == "automobile"


@pytest.mark.parametrize("values", [[], [1, 2], [float("nan")], [float("inf")]])
def test_invalid_similarity_is_rejected_without_breaking_the_handle(values):
    with Memory(similarity=lambda q, texts: iter(values)) as m:
        first = m.add("one")
        with pytest.raises(ValueError):
            m.recall("one")
        assert m.search("one")[0].ref == first
        m.add("two")


def test_identical_scores_have_no_preference_and_do_not_make_a_match():
    with Memory(similarity=lambda q, texts: [0.4] * len(texts)) as m:
        m.add("drizzle")
        dry = m.add("dry")
        assert not m.recall("cloud").sources
        assert m.recall("dry").sources == (dry,)


def test_meaning_can_recover_an_old_statement_outside_the_lexical_page():
    calls = []

    def score(question, texts):
        calls.append(texts)
        assert 1 <= len(texts) <= 64
        assert not any("private" in t for t in texts)
        return [1 if "borrowed a bicycle" in t else 0 for t in texts]

    with Memory(similarity=score) as m:
        original = m.add(
            messages=[
                {"role": "user", "content": "Context. " * 20 + "I borrowed a bicycle."},
                {"role": "assistant", "content": "Which route?"},
            ],
            at=T,
            observed_at=T,
        )
        for i in range(90):
            m.add(
                f"Transportation survey reply {i}", stream="chat", at=T + i * H, observed_at=T
            )
        m.add("private", user_id="other", stream="chat", at=T, observed_at=T)
        m.add("private", at=T, observed_at=T)
        m.add("private", stream="chat", at=T, observed_at=T + 200 * H)
        m.delete(original, observed_at=T + 110 * H)
        story = m.recall("transportation", stream="chat", as_of=T + 100 * H, limit=3)
        assert original in story.sources
        assert "borrowed a bicycle" in story.overview
        assert 1 < len(calls) <= 17
        calls.clear()
        later = m.recall("transportation", stream="chat", as_of=T + 120 * H)
        assert original not in later.sources
        assert not any("bicycle" in t for batch in calls for t in batch)


def test_reject_misaligned_batches_even_when_the_total_count_would_match():
    def score(question, texts):
        return [1] * (len(texts) + 1)

    with Memory(similarity=score) as m:
        for i in range(70):
            m.add(f"Beacon {i}", at=T + i * H)
        with pytest.raises(ValueError, match="one score"):
            m.recall("unrelated")
