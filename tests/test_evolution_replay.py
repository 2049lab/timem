"""Upgrade existing journals and compare repaired timelines with fresh histories."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

from timem import Change, Memory

T = datetime(2024, 1, 1, tzinfo=timezone.utc)
H = timedelta(hours=1)


def legacy_schema(path, *, clock):
    # Retain the journal and the previous release's indexes. A 0.4 user can
    # already have a valid lexical index without any materialized memories.
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        for table in ("anchors", "steps", "gaps"):
            db.execute(f"DROP TABLE {table}")
        if clock:
            db.execute("UPDATE cue_users SET format=1")
        else:
            for table in (
                "active_since",
                "projection_clock",
                "retired_segments",
                "replay_ranges",
                "cues",
                "cue_users",
            ):
                db.execute(f"DROP TABLE {table}")


def test_shared_handle_upgrades_each_indexed_user_before_first_read_or_write(tmp_path):
    path = tmp_path / "shared.db"
    with Memory(path) as m:
        blue = m.add("orchid", source="a", user_id="blue", at=T, observed_at=T)
        red = m.add("rose", source="a", user_id="red", at=T, observed_at=T)
    legacy_schema(path, clock=True)

    with Memory(path) as m:
        assert m.timeline(user_id="blue")[0].segments[0].ref == blue
        assert m.recall("orchid", user_id="blue").sources == (blue,)
        assert m.memories(user_id="blue")[0].sources == (blue,)
        assert not m.memories()
        # A first write must not leave only the new suffix projected.
        extra = m.add("oak", source="b", user_id="red", at=T + H, observed_at=T + H)
    with Memory(path, user="red") as m:
        assert {r for story in m.memories() for r in story.sources} == {red, extra}
        assert m.memories(as_of=T)[0].sources == (red,)
        assert not m.recall("orchid").sources


def test_upgrade_without_projection_clock_recovers_live_and_retired_revisions(tmp_path):
    path = tmp_path / "legacy.db"
    with Memory(path) as m:
        first = m.add("willow", source="a", at=T, observed_at=T)
        second = m.update(first, text="cedar", observed_at=T + H)
    legacy_schema(path, clock=False)

    with Memory(path) as m:
        assert m.timeline()[0].segments[0].ref == second
        assert m.recall("cedar").sources == (second,)
        assert m.memories()[0].sources == (second,)
        m.delete(second, observed_at=T + 2 * H)
        assert not m.memories()
        assert m.memories(as_of=T)[0].sources == (first,)
        assert m.memories(as_of=T + H)[0].sources == (second,)


def test_reverse_arrivals_do_not_duplicate_unrelated_steps():
    def reading(i):
        delta = timedelta(minutes=i)
        return Change(
            "notes",
            str(i),
            1,
            text="reading",
            topic=f"meter-{i}",
            at=T - delta,
            observed_at=T + delta,
        )

    with Memory() as m:
        # Keep different arrival times across pages. A single bulk import
        # would build the final graph once, masking duplicated history.
        for i in range(0, 256, 2):
            m.ingest([reading(i), reading(i + 1)])
        assert len(m.timeline(as_of=T + timedelta(minutes=31))) == 32
        assert len(m.timeline(limit=256)) == 256
        assert m._db.execute("SELECT count(*) FROM steps").fetchone()[0] == 256


def test_late_bridge_merge_correction_and_deletion_match_clean_prefixes(tmp_path):
    path = tmp_path / "bridge.db"
    changes = [
        Change("notes", "a", 1, text="Permit RX17", at=T, observed_at=T),
        Change("chat", "c", 1, text="Application QX31", at=T + 4 * H, observed_at=T + 4 * H),
        Change("notes", "b", 1, text="RX17 became QX31", at=T + 2 * H, observed_at=T + 5 * H),
        Change("notes", "b", 2, text="RX17 withdrawn", at=T + 2 * H, observed_at=T + 6 * H),
        Change("notes", "b", 3, deleted=True, observed_at=T + 7 * H),
    ]
    with Memory(path) as m:
        m.ingest([changes[1], changes[0]])
        m.ingest(changes[2:])

    with Memory(path) as m:
        for size, expected in enumerate([["a", "c"], ["abc"], ["ab", "c"], ["a", "c"]], 2):
            cutoff = changes[size - 1].observed_at
            stories = m.memories(as_of=cutoff)
            assert (
                sorted("".join(r.source for r in story.sources) for story in stories)
                == expected
            )
            with Memory() as fresh:
                fresh.ingest(changes[:size])
                assert stories == fresh.memories()
                assert m.timeline(as_of=cutoff) == fresh.timeline()
                assert m.recall("QX31", as_of=cutoff) == fresh.recall("QX31")
