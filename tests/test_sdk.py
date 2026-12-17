"""Connector integration, retry and host serialization behavior."""

import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from timem import Change, Conflict, Finding, Memory, Ref, Stream, to_json

T = datetime(2024, 6, 5, tzinfo=timezone.utc)
H = timedelta(hours=1)
INITIAL = Change("notes", "draft", 17, at=T, observed_at=T, text="Plan", topic="garden")


def test_page_receipts_survive_restarts_and_tombstones(tmp_path):
    path = tmp_path / "journal.db"
    update = replace(INITIAL, revision=20, text="Go", observed_at=T + H)
    delete = Change("notes", "draft", 21, deleted=True, observed_at=T + 2 * H)
    page = [INITIAL, update, delete]
    with Memory(path) as m:
        first, second, third = m.ingest(page)
        assert [r.version for r in (first, second, third)] == [1, 2, 3]
    with Memory(path) as m:
        assert m.ingest(row for row in page) == [first, second, third]
        assert m.ingest([INITIAL]) == [first]
        assert len(m.versions(first)) == 3
        assert m.search(as_of=T)[0].ref == first
        assert m.search(as_of=T + H)[0].ref == second
        assert m.get(third).deleted and not m.search()
        with pytest.raises(Conflict):
            m.ingest([replace(INITIAL, revision=22)])


def test_replays_and_revision_collisions_do_not_overwrite_live_data():
    with Memory() as m:
        (first,) = m.ingest([INITIAL])
        same = replace(INITIAL, revision=22, observed_at=T + 2 * H)
        assert m.ingest([same]) == [first]
        assert m.ingest([replace(INITIAL, observed_at=T + 3 * H)]) == [first]
        with pytest.raises(Conflict, match="cannot change its content"):
            m.ingest([replace(INITIAL, text="stale")])
        with pytest.raises(Conflict, match="unseen revision"):
            m.ingest([replace(INITIAL, revision=20)])
        assert m.get(first).observed_at == T and len(m.versions(first)) == 1


def test_local_edits_win_and_other_users_cannot_submit_for_an_owner(tmp_path):
    path = tmp_path / "bridge.db"
    with Memory(path, user="a") as a, Memory(path, user="b") as b:
        (first,) = a.ingest([INITIAL])
        b.ingest([replace(INITIAL, text="Elsewhere")])
        changed = a.update(first, text="Local")
        with pytest.raises(Conflict, match="local edits"):
            a.ingest([replace(INITIAL, revision=18, text="Remote")])
        assert a.search()[0].ref == changed and b.search()[0].text == "Elsewhere"
        with pytest.raises(TypeError):
            b.ingest(
                [{"stream": "notes", "source": "draft", "revision": 18, "user": "a", "at": T}]
            )
        with pytest.raises(PermissionError):
            b.get(Ref(**json.loads(to_json(changed))))


def test_transactions_restore_original_readers_and_receipts_on_processor_error():
    def gated(event, ctx):
        if any(h.text == "reject" for h in ctx.history("notes")):
            raise ValueError("reader failed")
        return Finding("ok")

    with Memory(streams=[Stream("review", processor=gated, read=("notes",))]) as m:
        m.add(stream="review", at=T + 2 * H)
        before = m.search()
        extra = replace(INITIAL, source="new", at=T + H)
        with pytest.raises(ValueError, match="reader failed"):
            m.ingest([extra, replace(INITIAL, text="reject")])
        assert m.search() == before
        refs = m.ingest([extra, INITIAL])
        assert [r.version for r in refs] == [1, 1]
        assert {s.ref for s in m.trace(m.search(stream="review")[0])[1:]} == set(refs)


def test_intermediate_bad_revision_cannot_poison_historical_snapshots():
    with Memory() as m:
        sensor = Change("sensor", "s", 1, at=T, data={"samples": ["bad"]})
        better = replace(sensor, revision=2, data={"samples": [5]})
        with pytest.raises(ValueError, match="finite"):
            m.ingest([sensor, better])
        assert not m.search()
        assert m.ingest([replace(better, revision=1)])[0].version == 1


def test_out_of_order_page_is_projected_once_per_reader_and_replayed_as_of():
    seen = []

    def watch(event, ctx):
        seen.append(event.ref)
        return Finding("/".join(h.text for h in ctx.history("notes")) or "no samples")

    with Memory(streams=[Stream("watch", processor=watch, read=("notes",))]) as m:
        target = m.add(stream="watch", at=T + H, observed_at=T + H)
        seen.clear()
        newer = replace(INITIAL, source="b", text="B", at=T + H / 2, observed_at=T + 2 * H)
        earlier = replace(INITIAL, source="a", text="A", observed_at=T + 3 * H)
        refs = m.ingest([newer, earlier])
        assert m.ingest([newer, earlier]) == refs
        assert m.search(stream="watch")[0].text == "B/A" and seen == [target]
        assert m.search(stream="watch", as_of=T + 2 * H)[0].text == "B"
        m.ingest(
            [Change("notes", "a", 18, deleted=True), replace(newer, revision=18, at=T + 2 * H)]
        )
        assert m.search(stream="watch")[0].text == "no samples"


def test_mapping_input_and_json_bridge_keep_turns_and_links_without_raw_payloads():
    def infer(event, ctx):
        return Finding(ctx.history("chat")[0].text)

    with Memory(streams=[Stream("digest", processor=infer, read=("chat",))]) as m:
        row = {
            "stream": "chat",
            "source": "clip",
            "revision": 1,
            "at": T,
            "topic": "garden",
            "data": {"messages": [{"role": "user", "text": "Roses?"}], "extra": "raw only"},
        }
        parent, child = m.ingest([row, Change("digest", "check", 1, at=T + H, topic="garden")])
        story = m.recall("garden")
        encoded = to_json(story)
        assert "raw only" not in encoded
        data = json.loads(encoded)
        assert data["overview"] == story.overview
        assert [Ref(**r) for r in data["sources"]] == [parent, child]
        first, last = data["episodes"][0]["segments"]
        assert first["at"] == "2024-06-05T00:00:00.000000+00:00"
        assert first["points"][0]["locator"] == "$.messages[0].text"
        assert last["basis"] == [{"ref": first["ref"], "part": 0}]
        assert json.loads(to_json(m.trace(m.search(stream="digest")[0]))) == [last, first]
        raw = m.get(Ref(**first["ref"]))
        assert json.loads(to_json(raw))["data"] == row["data"]


def test_unknown_tombstone_prevents_late_recreation():
    with Memory() as m:
        deleted = Change("notes", "draft", 19, deleted=True)
        (tombstone,) = m.ingest([deleted])
        assert m.get(tombstone).deleted and not m.search()
        assert m.ingest([deleted]) == [tombstone]
        with pytest.raises(Conflict):
            m.ingest([INITIAL])


@pytest.mark.parametrize(
    "fields",
    [
        {"revision": True},
        {"revision": -1},
        {"revision": 2**63},
        {"at": None},
        {"deleted": 1},
        {"deleted": True},
    ],
)
def test_invalid_change_fields(fields):
    with pytest.raises((TypeError, ValueError)):
        replace(INITIAL, **fields)


def test_stale_observation_rolls_back_earlier_rows_and_receipts():
    with Memory() as m:
        m.ingest([INITIAL])
        bad = replace(INITIAL, revision=19, observed_at=T - H, text="out of order")
        other = replace(INITIAL, source="other")
        with pytest.raises(ValueError, match="predates"):
            m.ingest([other, bad])
        assert len(m.search()) == 1
        assert m.ingest([replace(other, text="corrected")])[0].version == 1
