from datetime import datetime, timedelta, timezone

import pytest

from timem import Conflict, Finding, Memory, Stream

T = datetime(2020, 2, 1, tzinfo=timezone.utc)
DAY = timedelta(days=1)


def test_in_memory_is_private_and_retries_are_content_checked():
    with Memory() as m, Memory() as other:
        r = m.add("Draft", source="vase")
        assert not other.search()
        assert m.add("Draft", source="vase") == r
        assert m.update(r, text="Draft") == r
        with pytest.raises(Conflict):
            m.add("Rewritten", source="vase")
        r2 = m.update(r, text="Rewritten")
        assert m.add("Rewritten", source="vase") == r2
        assert m.get(r).text == "Draft"
        with pytest.raises(Conflict):
            m.update(r, text="Stale")
        with pytest.raises(Conflict):
            m.delete(r)
        r3 = m.delete(r2)
        assert [e.ref for e in m.versions(r)] == [r, r2, r3]
        assert m.get(r3).deleted
        assert not m.search()
        with pytest.raises(Conflict):
            m.add("Draft", source="vase")


def test_persisted_tenants_and_connections(tmp_path):
    path = tmp_path / "memory.db"
    with Memory(path, user="a") as a, Memory(path, user="b") as b:
        r = a.add("old", source="s")
        other = b.add("same key", source="s")
        segment = a.search()[0]
        for method in (b.get, b.delete, b.versions, b.update):
            with pytest.raises(PermissionError):
                method(r)
        with pytest.raises(PermissionError):
            b.trace(segment)
        assert [s.ref for s in b.search()] == [other]
        assert not b.search("old")
        with Memory(path, user="a") as a2:
            new = a2.update(r, text="new")
            with pytest.raises(Conflict):
                a.update(r, text="overwritten")
            assert a.search()[0].ref == new
    with Memory(path, user="a") as a:
        assert a.search()[0].text == "new"
        assert len(a.versions(r)) == 2


def test_two_clocks_and_tombstones():
    with Memory() as m:
        r = m.add("red", at=T, observed_at=T + DAY, topic="kite")
        r2 = m.update(r, text="blue", observed_at=T + 2 * DAY)
        m.delete(r2, observed_at=T + 3 * DAY)
        assert not m.search(as_of=T)
        assert m.recall("kite", as_of=T + DAY).sources == (r,)
        assert m.timeline(as_of=T + 2 * DAY)[0].segments[0].text == "blue"
        assert len(m.versions(r, as_of=T + DAY)) == 1
        with pytest.raises(KeyError):
            m.get(r2, as_of=T + DAY)
        assert not m.search(as_of=T + 3 * DAY)
        assert not m.timeline(end=T + 2 * DAY)


def test_event_must_have_finished_and_latest_revision_wins():
    with Memory() as m:
        r = m.add("short", at=T, observed_at=T)
        r2 = m.update(r, end=T + DAY, observed_at=T + DAY / 2)
        assert m.search(as_of=T)[0].ref == r
        assert not m.search(as_of=T + DAY / 2)
        assert m.search(as_of=T + DAY)[0].ref == r2
        with pytest.raises(KeyError):
            m.get(r2, as_of=T + DAY / 2)
        m.add("later", at=T + DAY * 2, observed_at=T + DAY * 2)
        assert not m.search(as_of=T + DAY / 2)
        with pytest.raises(ValueError):
            m.update(r2, text="oops", observed_at=T)


def test_offset_interval_and_data_copy():
    data = {"tags": ["paper"]}
    with Memory() as m:
        r = m.add(at="2020-02-01T08:00:00+08:00", end="2020-02-02T00:00:00Z", data=data)
        data["tags"].clear()
        assert m.get(r).data == {"tags": ["paper"]}
        assert m.get(r).at == T
        assert m.timeline(start=T + DAY / 3, end=T + DAY / 2)
        r2 = m.update(r, at=T + DAY)
        assert m.get(r2).end == T + 2 * DAY
        assert not m.timeline(end=T)


@pytest.mark.parametrize(
    "args,exc",
    [
        ({"at": "2020-01-01T12:00:00"}, ValueError),
        ({"at": T, "end": T - DAY}, ValueError),
        ({"data": {"x": float("nan")}}, ValueError),
        ({"data": {1: 2}}, TypeError),
        ({"stream": "*"}, ValueError),
        ({"source": ""}, ValueError),
    ],
)
def test_invalid_input_leaves_no_row(args, exc):
    with Memory() as m:
        with pytest.raises(exc):
            m.add(**args)
        assert not m.timeline()


def test_policies_and_pending_rebuild_are_atomic(tmp_path):
    path = tmp_path / "photos.db"

    def caption(e, ctx):
        assert ctx.guide == "Quote only."
        return Finding(e.data["label"], locator="$.label")

    spec = Stream("photos", "image", processor=caption, guide="Quote only.")
    with Memory(path) as old:
        r = old.add(stream="photos", uri="file:one.jpg", data={"label": "lamp"})
        assert old.search()[0].status == "pending"
        with pytest.raises(Conflict):
            Memory(path, streams=[spec])
        with Memory(path, streams=[spec], rebuild=True) as new:
            assert new.search("lamp")[0].ref == r
            with pytest.raises(Conflict):
                old.add("no")
    with pytest.raises(ValueError):
        Memory(
            path, streams=[Stream("photos", processor=lambda e, c: Finding(""))], rebuild=True
        )
    with Memory(path, streams=[spec]) as new:
        assert new.get(r).uri == "file:one.jpg"
        assert new.search("lamp")[0].status == "ready"


def test_retry_distinguishes_json_booleans_from_numbers():
    with Memory() as m:
        ref = m.add(source="switch", data={"value": True})
        with pytest.raises(Conflict):
            m.add(source="switch", data={"value": 1})
        assert m.update(ref, data={"value": 1}).version == 2
