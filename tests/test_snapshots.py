"""Observation ranges must agree with a fresh replay without rerunning ordinary reads."""

import random
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest

from timem import Change, Conflict, Finding, Memory, Stream, storage
from timem.model import stamp

T = datetime(2024, 4, 3, tzinfo=timezone.utc)
H = timedelta(hours=1)


def watch(calls):
    def inspect(event, ctx):
        calls.append(event.ref)
        earlier = ctx.history("notes", limit=1)
        return Finding(earlier[0].text if earlier else "missing")

    return Stream("check", processor=inspect, read=("notes",))


def test_reuse_a_readers_older_conclusions_even_after_restart(tmp_path):
    path = tmp_path / "timeline.db"
    calls = []
    streams = [watch(calls)]
    with Memory(path, user="reader's journal", streams=streams) as m:
        root = m.add(stream="check", topic="stage", at=T + H, observed_at=T + H)
        signal = m.add("ready", topic="stage", at=T, observed_at=T + 2 * H)
        updated = m.update(signal, text="postponed", observed_at=T + 3 * H)
        m.delete(updated, observed_at=T + 4 * H)
    calls.clear()
    with Memory(path, user="reader's journal", streams=streams) as m:
        for hour, result in [(1, "missing"), (2, "ready"), (3, "postponed"), (4, "missing")]:
            at = T + hour * H
            (decision,) = m.search(stream="check", as_of=at)
            assert decision.ref == root and decision.text == result
            assert result in m.recall("stage", as_of=at).overview
            assert result in m.timeline(as_of=at)[-1].summary
            chain = m.trace(decision, as_of=at)
            assert [s.ref for s in chain[1:]] == {2: [signal], 3: [updated]}.get(hour, [])
        assert calls == []
        with pytest.raises(KeyError):
            m.trace(decision, as_of=T)
        assert not storage.is_historical(m._db)
        assert m.search(stream="check")[0].text == "missing"


def test_mixed_page_in_event_order_keeps_each_observation_boundary():
    calls = []
    page = []
    for i in range(12):
        at = T + i * H
        page.append(
            Change(
                "notes" if i % 2 == 0 else "check",
                str(i),
                1,
                at=at,
                observed_at=at,
                text=str(i),
            )
        )
    with Memory(streams=[watch(calls)]) as m:
        m.ingest(reversed(page))
        assert len(calls) == 6
        calls.clear()
        for hour in range(1, 12, 2):
            assert m.search(stream="check", as_of=T + hour * H)[0].text == str(hour - 1)
        assert not calls


def test_backdated_observation_falls_back_only_inside_the_uncertain_range():
    calls = []
    with Memory(streams=[watch(calls)]) as m:
        m.add(stream="check", at=T + H, observed_at=T + H)
        m.add("later", at=T + 5 * H, observed_at=T + 5 * H)
        m.add("recovered", at=T, observed_at=T + 3 * H)
        m.add("latest", at=T + 7 * H, observed_at=T + 7 * H)
        calls.clear()
        assert m.search(stream="check", as_of=T + 2 * H)[0].text == "missing"
        assert m.search(stream="check", as_of=T + 5 * H)[0].text == "recovered"
        assert not calls
        assert m.search(stream="check", as_of=T + 3 * H)[0].text == "recovered"
        assert len(calls) == 1


def test_same_observation_and_moved_finish_do_not_resurrect_superseded_content():
    with Memory() as m:
        first = m.add("open", at=T, observed_at=T)
        second = m.update(first, text="changed", observed_at=T + H)
        third = m.update(second, text="moved", at=T + 3 * H, observed_at=T + H)
        m.delete(third, observed_at=T + 4 * H)
        assert [s.ref for s in m.search(as_of=T)] == [first]
        assert not m.search(as_of=T + H)
        assert [s.ref for s in m.search(as_of=T + 3 * H)] == [third]
        assert not m.search(as_of=T + 4 * H)


def test_policy_rebuild_cannot_leak_older_authorizations_or_affect_a_neighbor(tmp_path):
    path = tmp_path / "policies.db"
    with Memory(path, user="a", streams=[watch([])]) as m:
        m.add("visible", at=T, observed_at=T)
        m.add(stream="check", at=T + H, observed_at=T + H)
        m.add("replacement", at=T + H / 2, observed_at=T + 2 * H)
        assert m.search(stream="check", as_of=T + H)[0].text == "visible"
    with Memory(path, user="b") as b:
        ref = b.add("private", at=T, observed_at=T)
        b.update(ref, text="updated", observed_at=T + H)
        rule = Stream("check", processor=lambda e, c: Finding("restricted"))
        with Memory(path, user="a", streams=[rule], rebuild=True) as m:
            assert m.search(stream="check", as_of=T + H)[0].text == "restricted"
            assert not m.search("private", as_of=T)
        assert b.search(as_of=T)[0].text == "private"
    with pytest.raises(Conflict):
        Memory(path, user="a", streams=[watch([])])


def test_pre_interval_store_preserves_policy_journal_and_current_projection(tmp_path):
    path = tmp_path / "legacy.db"
    with Memory(path, streams=[watch([])]) as m:
        ref = m.add("first", at=T, observed_at=T)
        m.add(stream="check", at=T + H, observed_at=T + H)
    # Simulate a store created before per-source validity information existed.
    with closing(sqlite3.connect(path)) as db:
        db.execute("DROP INDEX topic_time")
        db.execute("CREATE INDEX by_topic ON segments(user,topic,finish)")
        for table in (
            "active_since",
            "projection_clock",
            "retired_segments",
            "replay_ranges",
            "cues",
            "cue_users",
        ):
            db.execute(f"DROP TABLE {table}")
    with pytest.raises(Conflict):
        Memory(path)
    calls = []
    with Memory(path, streams=[watch(calls)]) as m:
        assert m.search(stream="check")[0].text == "first" and not calls
        assert m.recall("first", stream="notes").sources == (ref,)
        assert m.search(as_of=T)[0].ref == ref
        second = m.update(ref, text="second", observed_at=T + 2 * H)
        m.delete(second, observed_at=T + 3 * H)
        assert m.search(stream="check", as_of=T + H)[0].text == "first"
        assert m.search(stream="check", as_of=T + 2 * H)[0].text == "second"
        assert m.search(stream="check")[0].text == "missing"


def test_cached_intervals_match_full_identical_policy_replay():
    rng = random.Random(47)

    def derive(event, ctx):
        earlier = ctx.history("*", limit=2)
        return Finding(event.text + "".join("/" + s.text[:7] for s in earlier))

    stream = Stream("derived", processor=derive, read=("*",), lookback=5 * H)
    live = []
    with Memory(streams=[stream]) as m:
        for i in range(30):
            when = T + rng.randrange(12) * H
            seen = T + i * H
            if not live or rng.random() < 0.65:
                live.append(
                    m.add(
                        str(i),
                        stream=rng.choice(["derived", "notes"]),
                        source=str(i),
                        at=when,
                        observed_at=seen,
                    )
                )
            else:
                ref = live.pop(rng.randrange(len(live)))
                if rng.random() < 0.35:
                    m.delete(ref, observed_at=seen)
                else:
                    live.append(m.update(ref, text=str(i), at=when, observed_at=seen))
        for i in range(30):
            cutoff = stamp(T + i * H)
            with closing(storage.connect(":memory:")) as scratch:
                index = storage.Index(scratch, m._user, m._streams)
                for item in storage.visible(m._db, m._user, cutoff):
                    index.project(item)
                expected = [
                    storage.segment(row)
                    for row in scratch.execute(
                        "SELECT * FROM segments ORDER BY finish DESC,stream DESC,source DESC,part DESC"
                    )
                ]
            assert m.search(as_of=cutoff, limit=100) == expected


def test_historical_cues_match_exact_projection_and_scope_before_ranking():
    with Memory() as m:
        common = dict(stream="notes", source="check", at=T, observed_at=T)
        original = m.add("violet", user_id="one", **common)
        unrelated = m.add("violet", user_id="two", **common)
        changed = m.update(original, text="jasmine", user_id="one", observed_at=T + H)
        moved = m.update(
            changed, text="petal", user_id="one", at=T + 4 * H, observed_at=T + 2 * H
        )
        m.delete(moved, user_id="one", observed_at=T + 6 * H)

        def find(word, hour, **scope):
            return m.recall(word, user_id="one", as_of=T + hour * H, **scope).sources

        assert find("violet", 0) == (original,)
        assert not find("jasmine", 0)
        assert not find("violet", 1)
        assert find("jasmine", 1) == (changed,)
        assert not find("jasmine", 1, start=T + H)
        assert not find("jasmine", 2) and not find("petal", 2)
        assert find("petal", 4) == (moved,)
        assert not find("petal", 4, end=T + 3 * H)
        assert not find("petal", 4, stream="elsewhere")
        assert not find("petal", 6)
        assert m.recall("violet", user_id="two", as_of=T + H).sources == (unrelated,)


def test_backdated_source_is_ranked_in_replay_only_after_observation():
    with Memory() as m:
        m.add("newer", at=T + 4 * H, observed_at=T + 4 * H)
        late = m.add("荷花小镇", at=T, observed_at=T + H)
        m.update(late, text="山谷", observed_at=T + 6 * H)
        assert not m.recall("荷花", as_of=T).sources
        assert m.recall("荷花", as_of=T + H).sources == (late,)
        assert not m.recall("山谷", as_of=T + H).sources
        assert m.recall("荷花", as_of=T + 4 * H).sources == (late,)
        assert not m.recall("荷花").sources


def test_reindex_includes_middle_of_active_and_retired_text_per_user(tmp_path):
    path = tmp_path / "index.db"

    def body(word):
        return " ".join(
            [*(f"left{i}" for i in range(300)), word, *(f"right{i}" for i in range(300))]
        )

    with Memory(path) as m:
        old = m.add(body("lighthouse"), at=T, observed_at=T)
        other = m.add(body("pelicans"), user_id="other", at=T, observed_at=T)
        new = m.update(old, text=body("willow"), observed_at=T + H)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM cues")
        db.execute("DROP TABLE cue_users")
        db.execute("CREATE TABLE cue_users(user TEXT PRIMARY KEY)")
        db.execute("INSERT INTO cue_users VALUES ('default'),('other')")
    with Memory(path) as m:
        assert m.recall("lighthouse", as_of=T).sources == (old,)
        assert m.recall("willow").sources == (new,)
        assert not m.recall("lighthouse").sources
        assert not m.recall("pelican").sources
        assert m.recall("pelican", user_id="other").sources == (other,)
        m.delete(new, observed_at=T + 2 * H)
        assert m.recall("willow", as_of=T + H).sources == (new,)
        assert not m.recall("willow").sources
