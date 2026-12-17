"""Original bytes and recognizer inputs follow journal, receipt and tenant boundaries."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from timem import Change, Conflict, Memory, Recognizer, Stream, to_json

T = datetime(2025, 3, 12, tzinfo=timezone.utc)
H = timedelta(hours=1)
CAMERA = Stream("camera", "image", want=("ocr",))


def test_bytes_require_both_cutoffs_and_an_exact_non_tombstone_ref():
    with Memory() as m:
        first = m.add(
            stream="archive", source="clip", at=T, end=T + H, observed_at=T, content=b"raw-a"
        )
        second = m.update(first, content=b"raw-b", observed_at=T + 2 * H)
        deleted = m.delete(second, observed_at=T + 3 * H)

        with pytest.raises(KeyError):
            m.content(first, as_of=T)
        with pytest.raises(KeyError):
            m.content(second, as_of=T + H)
        with pytest.raises(KeyError):
            m.content(deleted)
        assert m.content(first, as_of=T + H) == b"raw-a"
        assert m.content(second, as_of=T + 2 * H) == b"raw-b"
        assert m.content(first) == b"raw-a"
        assert not m.search()
        assert "raw-a" not in to_json(m.get(first))
        assert "raw-b" not in to_json(m.memories(as_of=T + 2 * H))


def test_identical_bytes_and_source_names_are_scoped_to_one_user(tmp_path):
    path = tmp_path / "shared.db"

    def open_bank(user):
        return Memory(
            path,
            user=user,
            streams=[CAMERA],
            recognizers={"ocr": Recognizer("1", lambda raw: user)},
        )

    with open_bank("red") as a, open_bank("blue") as b:
        left = a.add(stream="camera", source="label", content=b"shared")
        right = b.add(stream="camera", source="label", content=b"shared")
        assert a.get(left).data["ocr"] == "red"
        assert b.get(right).data["ocr"] == "blue"
        with pytest.raises(PermissionError):
            b.content(left)
        with pytest.raises(PermissionError):
            b.content(left, user_id="red")
        later = b.update(right, content=b"blue only")
    with Memory(path, streams=[CAMERA]) as m:
        assert m.content(later, user_id="blue") == b"blue only"
        with pytest.raises(PermissionError):
            m.content(later, user_id="red")
        with pytest.raises(KeyError):
            m.content(replace(later, user="red"), user_id="red")


def test_feed_retries_compare_bytes_and_requests_even_if_recognition_is_identical(tmp_path):
    path = tmp_path / "feed.db"
    calls = []

    def recognize(raw):
        calls.append(raw)
        return "Maple"

    row = Change("camera", "poster", 2, at=T, observed_at=T, content=b"light")
    repeated = replace(row, revision=3)
    edited = replace(row, revision=4, observed_at=T + H, content=b"dark")
    tombstone = Change("camera", "poster", 5, deleted=True, observed_at=T + 2 * H)
    page = [row, repeated, edited, tombstone]
    with Memory(path, streams=[CAMERA], recognizers={"ocr": Recognizer("1", recognize)}) as m:
        first, same, second, last = m.ingest(page)
        assert same == first and second.version == first.version + 1
        assert m.get(first).data == m.get(second).data == {"ocr": "Maple"}
        assert calls == [b"light", b"dark"]
        assert m.get(last).deleted and not m.get(last).data

    with Memory(path, streams=[CAMERA]) as m:
        assert m.ingest(page) == [first, first, second, last]
        assert m.content(first) == b"light" and m.content(second) == b"dark"
        assert m.search("Maple", as_of=T + H)[0].ref == second
        assert not m.search()
        for collision in (
            replace(row, content=b"changed"),
            replace(row, want=("caption",)),
            replace(row, data={"ocr": "Maple"}),
        ):
            with pytest.raises(Conflict):
                m.ingest([collision])
        assert len(m.versions(last)) == 3


@pytest.mark.parametrize("extra", [{"content": b""}, {"want": ("ocr",)}])
def test_tombstones_cannot_import_media_or_issue_requests(extra):
    with pytest.raises(ValueError):
        Change("camera", "one", 8, deleted=True, **extra)


def test_failed_page_rolls_back_blob_cache_and_receipt_before_retry():
    calls = []

    def read(raw):
        calls.append(raw)
        return raw.decode()

    def summarize(text):
        if text == "broken":
            raise RuntimeError("invalid scan")
        return text.upper()

    models = {"ocr": Recognizer("1", read), "summary": Recognizer("1", summarize, ("ocr",))}
    row = Change("image", "one", 1, at=T, observed_at=T, content=b"first", want=("summary",))
    update = replace(row, revision=2, content=b"second", observed_at=T + H)
    other = replace(row, source="two", content=b"broken")
    with Memory(recognizers=models) as m:
        (first,) = m.ingest([row])
        before = m.memories()
        with pytest.raises(RuntimeError, match="invalid scan"):
            m.ingest([update, other])
        assert m.memories() == before and len(m.versions(first)) == 1
        with pytest.raises(KeyError):
            m.content(replace(first, version=2))
        # A public lookup cannot distinguish an orphaned blob from no write.
        assert [row[0] for row in m._db.execute("SELECT payload FROM blobs")] == [b"first"]
        second, fixed = m.ingest([update, replace(other, content=b"third")])
        assert (second.version, fixed.version) == (2, 1)
        assert calls == [b"first", b"second", b"broken", b"second", b"third"]
        assert m.content(second) == b"second" and m.get(fixed).data["summary"] == "THIRD"


def test_recognizer_cannot_read_other_bytes_through_the_active_memory():
    def inspect(_):
        return m.content(other).decode()

    with Memory(recognizers={"ocr": Recognizer("1", inspect)}) as m:
        other = m.add("source", content=b"other")
        with pytest.raises(RuntimeError, match="callback"):
            m.add(stream="image", content=b"new", want=("ocr",))
        assert m.content(other) == b"other"
        assert not m.search(stream="image")


def test_add_retry_uses_unprojected_data_and_top_level_text_is_a_real_dependency():
    calls = []

    def summarize(text, raw):
        calls.append((text, raw))
        return text.upper()

    spec = {"summary": Recognizer("1", summarize, ("text", "content"))}
    fields = dict(stream="notes", source="card", content=b"", data={"text": "nested"})
    with Memory(recognizers=spec) as m:
        first = m.add("ash", want=("summary", "summary"), **fields)
        assert m.get(first).data == {"text": "nested", "summary": "ASH"}
        assert m.content(first) == b""
        assert m.add("ash", want=("summary",), **fields) == first
        for overrides in ({"content": b"other"}, {"content": None}, {"want": ("ocr",)}):
            with pytest.raises(Conflict):
                m.add("ash", **{**fields, "want": ("summary",), **overrides})
        second = m.update(first, text="elm")
        assert m.get(second).data == {"text": "nested", "summary": "ELM"}
        assert calls == [("ash", b""), ("elm", b"")]


def test_topic_only_edit_without_model_preserves_results_without_promoting_them(tmp_path):
    path = tmp_path / "portable.db"
    with Memory(path, recognizers={"ocr": Recognizer("1", lambda raw: "draft")}) as m:
        first = m.add(stream="image", content=b"label", want=("ocr",), at=T, observed_at=T)
    with Memory(path) as m:
        moved = m.update(first, topic="workshop", observed_at=T + H)
        assert m.content(moved) == b"label"
        assert m.get(moved).data == {"ocr": "draft"}
        assert m.search("draft", topic="workshop")[0].ref == moved
        assert m.update(moved, topic="workshop") == moved
    with Memory(path, recognizers={"ocr": Recognizer("2", lambda raw: "final")}) as m:
        revised = m.update(moved, want=("ocr",), observed_at=T + 2 * H)
        assert m.search("final")[0].ref == revised
        assert m.get(revised).data == {"ocr": "final"}
        assert m.search("draft", as_of=T + H)[0].ref == moved


@pytest.mark.parametrize("replacement", [None, b"new bytes"])
def test_changing_uri_and_messages_drops_stale_attachment_inputs(replacement):
    with Memory() as m:
        old = m.add(
            messages=["Archived"], uri="asset:old", content=b"old bytes", data={"label": "old"}
        )
        options = {} if replacement is None else {"content": replacement}
        new = m.update(old, messages=["Replacement"], uri="asset:new", **options)
        assert m.get(new).uri == "asset:new" and m.get(new).data == {
            "messages": ["Replacement"]
        }
        assert m.content(old) == b"old bytes"
        if replacement is None:
            with pytest.raises(KeyError):
                m.content(new)
        else:
            assert m.content(new) == replacement
        assert m.search("Replacement")[0].ref == new and not m.search("Archived")
        with pytest.raises(ValueError):
            m.update(new, messages=["Ambiguous"], uri="asset:other", text="Both")
