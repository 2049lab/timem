"""Typed originals and authorized observation pages use the same journal."""

import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from timem import Change, Conflict, Finding, Memory, Recognizer, Stream

T = datetime(2025, 4, 2, tzinfo=timezone.utc)
H = timedelta(hours=1)
MS = timedelta(milliseconds=1)


def text(s):
    return {"type": "text", "text": s}


def item(stream, payload, key="item"):
    kind, subtype = stream.split("/")
    return dict(
        kind=kind,
        subtype=subtype,
        item_id=key,
        owner_app_id="diary",
        occurred_at=T.isoformat(),
        version=1,
        updated_at=T.isoformat(),
        payload=payload,
    )


def message(key, role, body, seconds):
    return {
        "id": key,
        "role": role,
        "at": (T + seconds * 1000 * MS).isoformat(),
        "content": [text(body)],
    }


def segment(stream, entries):
    kind, subtype = stream.split("/")
    return dict(
        segment_id="part",
        observation_id="thread",
        owner_app_id="diary",
        seq=0,
        kind=kind,
        subtype=subtype,
        entries=entries,
        created_at=T.isoformat(),
        sources=[dict(item_id="item", item_version=1)],
        title="Later information",
        summary="The ending must not appear on the first turn.",
    )


def entry(msg):
    msg = deepcopy(msg)
    msg["source"] = {"item_id": "item", "locator": {"message_id": msg.pop("id")}}
    return msg


@pytest.mark.parametrize(
    "name", ["conversation/transcript.ambient", "conversation/agent.session"]
)
def test_item_and_prepared_entry_keep_separate_clocks_and_never_import_private_fields(name):
    turns = [
        message("m1", "user", "Where is Cedar?", 0),
        message("m2", "assistant", "Cedar is south", 71),
    ]
    turns[0].update(thinking="private reasoning", tool_calls=[{"text": "unrelated"}])
    for record in [
        item(name, {"messages": turns + [message("tool", "tool", "tool output", 12)]}),
        segment(name, [entry(t) for t in turns]),
    ]:
        with Memory() as m:
            refs = m.ingest(record)
            assert len(refs) == 2 and refs == m.ingest([record])
            (first,) = m.search(as_of=T + 70_000 * MS)
            assert first.text == "user: Where is Cedar?"
            assert m.locate(first)["locator"] == {"message_id": "m1"}
            assert m.search("south")[0].interval == (T + 71_000 * MS,) * 2
            assert "ending" not in json.dumps(m.get(first.ref).data)
            assert "private reasoning" not in json.dumps(m.get(first.ref).data)
            assert not m.search("tool output")
            assert not m.search(as_of=T - timedelta(seconds=1))


def test_source_stable_across_recuts_and_tombstone_replays_cross_stream_readers(tmp_path):
    def check(event, ctx):
        return Finding(
            " / ".join(h.text for h in ctx.history("conversation/agent.session")) or "gone"
        )

    streams = [Stream("plans", processor=check, read=("conversation/agent.session",))]
    row = segment(
        "conversation/agent.session", [entry(message("q", "user", "start on Monday", 0))]
    )
    page = {"segments": [row], "withheld": [{"text": "Tuesday"}], "has_more": True}
    with Memory(tmp_path / "test.db", streams=streams) as m:
        m.add(at=T + H, stream="plans", observed_at=T + H)
        (r,) = m.ingest(page, revision=7)
        before = m.search(stream=r.stream)[0]
        assert m.trace(m.search(stream="plans")[0])[1] == before
        assert "Monday" in m.search(stream="plans")[0].text
        assert not m.search("Tuesday")
        fresh = deepcopy(row)
        fresh.update(segment_id="part-b", seq=5)
        fresh["entries"][0]["content"] = [text("start on Friday")]
        (new,) = m.ingest(fresh, revision=8, observed_at=T + 2 * H)
        assert new.source == r.source and new.version == r.version + 1
        assert m.locate(m.search(stream=r.stream)[0])["segment_id"] == "part-b"
        with pytest.raises(KeyError):
            m.locate(before)
        assert m.locate(before, as_of=T + H)["segment_id"] == "part"
        assert "Friday" in m.search(stream="plans")[0].text
        assert "Monday" in m.search(stream="plans", as_of=T + H)[0].text
        m.ingest(Change(r.stream, r.source, 9, deleted=True, observed_at=T + 3 * H))
        assert m.search(stream="plans")[0].text == "gone"
        assert m.ingest(page, revision=7) == [r]
        assert not m.search(stream=r.stream)


def test_mixed_note_document_and_album_keep_blob_order_and_identity():
    img = {"type": "image", "ref": {"blob_id": "A"}, "description": "Orange sketch"}
    note = item(
        "document/note",
        {
            "content": [text("first"), img, text("third")],
            "attachments": [{"type": "file", "ref": {"blob_id": "B"}}],
        },
    )
    album = item(
        "media/image",
        {"media_type": "image", "files": [img, {**img, "description": "Blue sketch"}]},
    )
    with Memory() as m:
        n, a = m.ingest({"items": [note, album]})
        assert m.locate(m.search("Orange sketch", stream=n.stream)[0])["block"] == 1
        assert m.get(n).data["blocks"][3]["attachment"]
        assert {s.text for s in m.search() if s.status == "pending"} == {"file pending"}
        second = m.locate(m.search("Blue sketch", stream=a.stream)[0])
        assert second["locator"] == {"file_index": 1} and second["blob_id"] == "A"
        assert second["item_id"] == "item" and second["owner_app_id"] == "diary"
        m.ingest({**album, "version": 2, "payload": {"media_type": "image", "files": [img]}})
        assert not m.search("Blue sketch", literal=True)


@pytest.mark.parametrize("name", ["document/doc", "media/file"])
def test_reference_can_be_recalled_without_becoming_the_users_current_state(name):
    note = item("document/note", dict(content=[text("I will start project GARDEN42")]))
    sentence = "I finished project GARDEN42"
    doc = item(
        name,
        dict(content=[text(sentence)])
        if name == "document/doc"
        else dict(media_type="file", ref=dict(blob_id="F"), mime_type="text/plain"),
    )
    doc["occurred_at"] = (T + 1000 * MS).isoformat()
    with Memory() as m:
        n, d = m.ingest([note, doc], blobs={"F": sentence.encode()})
        (story,) = m.memories()
        assert story.current.segments[0].ref == n
        assert story.episodes[-1].phase == "reference"
        assert "[reference]" in story.overview
        assert m.search("finished")[0].ref == d
        assert "[reference]" in m.recall("finished").overview
        for budget in (1, 8, 24, 56, 90):
            answer = m.recall("finished", budget=budget, stream=name)
            assert len(answer.overview) <= budget
            assert not answer.overview or "[reference]" in answer.overview
        m.delete(n)
        assert m.memories()[0].current is None


@pytest.mark.parametrize("kind,field", [("audio", "transcript"), ("video", "script")])
def test_media_offsets_have_one_origin_even_when_segment_clock_loses_precision(kind, field):
    stream = "media/" + kind
    parts = [dict(text="fern", time_ms=[2100, 2450]), dict(text="bloom", time_ms=[2900, 3500])]
    original = item(
        stream, dict(media_type=kind, ref={"blob_id": "clip"}, **{field: {"segments": parts}})
    )
    prepared = segment(
        stream,
        [
            dict(
                at=(T + 2000 * MS).isoformat(),
                end_at=(T + 3000 * MS).isoformat(),
                source=dict(item_id="item", locator=dict(time_ms=[2100, 3500])),
                content=[
                    dict(
                        type=kind,
                        ref={"blob_id": "clip"},
                        description=p["text"],
                        time_ms=p["time_ms"],
                    )
                    for p in parts
                ],
            )
        ],
    )
    for page in (original, {"segments": [prepared], "items": [original]}):
        with Memory() as m:
            m.ingest(page)
            (hit,) = m.search("bloom")
            assert hit.interval == (T + 2900 * MS, T + 3500 * MS)
            assert m.locate(hit)["locator"] == {"time_ms": [2900, 3500]}
            assert m.locate(hit)["blob_id"] == "clip"
            assert [s.text for s in m.search(start=T + 2200 * MS, end=T + 2350 * MS)] == [
                "fern"
            ]
    with Memory() as m:
        m.ingest(prepared)
        assert m.locate(m.search("fern")[0])["locator"] == {"time_ms": [2100, 2450]}
        with pytest.raises(ValueError, match="versions"):
            m.ingest({"segments": [prepared], "items": [{**original, "version": 2}]})


def test_reference_scope_and_omitted_trace_fields_never_add_private_originals():
    note = item("document/note", dict(content=[text("unpublished appendix")]))
    part = segment(
        "document/note",
        [
            dict(
                at=T.isoformat(),
                content=[text("public introduction")],
                source=dict(item_id="item", locator={"page": 4}),
            )
        ],
    )
    with Memory() as m:
        m.ingest({"segments": [part], "items": [note]})
        assert not m.search("unpublished")
        assert m.locate(m.search()[0])["locator"] == {"page": 4}
        assert m.ingest({"segments": [], "items": [note]}) == []


def test_explicit_authorized_blobs_reuse_recognizers_and_never_fetch_urls():
    calls = []

    def read(raw):
        calls.append(raw)
        return "new diagram"

    picture = item("media/image", dict(media_type="image", ref={"blob_id": "b"}))
    pre = item(
        "media/image",
        dict(media_type="image", ref={"blob_id": "a"}, description="old image"),
        "known",
    )
    with Memory(recognizers={"caption": Recognizer("1", read)}) as m:
        refs = m.ingest([picture, pre], blobs={"a": b"old", "b": b"new"})
        assert calls == [b"new"]
        assert m.ingest(picture, blobs={"b": b"new"}) == [refs[0]]
        m.ingest({**picture, "item_id": "twin"}, blobs={"b": b"new"})
        assert len(m.search("new diagram")) == 2 and calls == [b"new"]
        with pytest.raises(Conflict):
            m.ingest(picture, blobs={"b": b"changed"})
        m.ingest(
            item(
                "media/image",
                dict(media_type="image", ref={"url": "https://example.invalid/private"}),
                "url",
            )
        )
        hits = m.search()
        (pending,) = [s for s in hits if s.status == "pending"]
        assert m.locate(pending)["item_id"] == "url"
        assert "example.invalid" not in pending.text
        assert {m.locate(s)["item_id"] for s in hits} == {"item", "known", "twin", "url"}
        assert calls == [b"new"]


def test_foreign_users_and_incomplete_or_unsupported_inputs_fail_atomically():
    allowed = item("document/note", dict(content=[text("valid")]))
    with Memory(user="local") as m:
        for invalid in [
            {**allowed, "withheld": True},
            {**allowed, "user_id": "other"},
            segment("document/note", []),
            item("conversation/chat.im", dict(messages=[])),
            item("media/video", dict(media_type="image", ref={"blob_id": "m"})),
            item("media/image", dict(media_type="image", ref={"blob_id": "m"}, files=[])),
            item(
                "media/video",
                dict(
                    media_type="video",
                    ref={"blob_id": "m"},
                    script=dict(segments=[dict(text="invalid", time_ms=[3, 2])]),
                ),
            ),
            item(
                "conversation/agent.session",
                dict(messages=[{**message("x", "user", "hidden", 0), "withheld": True}]),
            ),
        ]:
            with pytest.raises((ValueError, PermissionError)):
                m.ingest([allowed, invalid])
            assert not m.search()
        m.ingest(allowed)
        with pytest.raises(PermissionError):
            m.locate(m.search()[0], user_id="other")


def test_page_and_original_user_boundaries():
    original = item("document/note", dict(content=[text("private")]))
    prepared = segment("document/note", [entry(message("a", "user", "excerpt", 0))])
    with Memory(user="local") as m:
        for page in [
            dict(user_id="another", items=[original]),
            dict(items=[dict(original, user_id="another")], segments=[prepared]),
            dict(
                segments=[
                    dict(prepared, entries=[dict(prepared["entries"][0], user_id="another")])
                ]
            ),
        ]:
            with pytest.raises(PermissionError):
                m.ingest(page)
            assert m.search() == []


def test_document_sections_keep_offsets_and_do_not_enter_personal_prompts():
    from timem import Model

    calls = []

    def generate(prompt, content):
        calls.append(prompt)
        return '{"previous":0,"state":"ongoing"}'

    body = "# Manual\nprivate appendix\n## Chart\n" + "x" * 2700
    with Memory(model=Model("local", generate)) as m:
        (doc,) = m.ingest(item("document/doc", {"content": [text(body)]}))
        sections = sorted(m.search(), key=lambda s: s.part)
        assert len(sections) >= 3 and all(
            s.ref == doc and len(s.text) <= 2400 for s in sections
        )
        assert sections[0].text == "# Manual\nprivate appendix"
        assert m.locate(sections[0])["path"].endswith(f"chars[0:{body.index('##')}]")
        assert not calls
        m.add("Reading the manual", at=T + H, observed_at=T + H)
        assert calls and all("private appendix" not in prompt for prompt in calls)


@pytest.mark.parametrize(
    "kind,goal", [("video", "script"), ("audio", "transcript"), ("file", "file_text")]
)
def test_missing_media_can_be_filled_from_explicit_bytes(kind, goal):
    row = item("media/" + kind, dict(media_type=kind, ref={"blob_id": "content"}))
    with Memory(recognizers={goal: Recognizer("v1", lambda data: data.decode())}) as m:
        m.ingest(row)
        assert m.search()[0].status == "pending"
        m.ingest(row, revision=2, observed_at=T + H, blobs={"content": b"garden"})
        (hit,) = m.search()
        assert hit.text == "garden" and m.locate(hit)["blob_id"] == "content"
        assert m.search(as_of=T)[0].status == "pending"


def test_unlabelled_progress_respects_query_filters_and_late_revisions():
    start = item("document/note", dict(content=[text("Box C13 holds a brass compass.")]))
    label = item(
        "media/image",
        dict(
            media_type="image", ref={"blob_id": "pic"}, description="Box C13 ships to Juniper."
        ),
        "label",
    )
    label["occurred_at"] = (T + 7 * H).isoformat()
    end = segment(
        "conversation/transcript.ambient",
        [
            dict(
                at=(T + 14 * H).isoformat(),
                content=[text("Juniper received the compass.")],
                source=dict(item_id="voice"),
            )
        ],
    )
    control = item(
        "document/doc", dict(content=[text("Box R14 holds a brass compass.")]), "manual"
    )
    control["occurred_at"] = (T + 14 * H).isoformat()
    with Memory() as m:
        first, last, manual = m.ingest([start, end, control], observed_at=T + 14 * H)
        (photo,) = m.ingest(label, observed_at=T + 15 * H)
        m.ingest(Change(photo.stream, photo.source, 2, deleted=True, observed_at=T + 16 * H))
        assert m.recall("C13").sources == (first,)
        then = T + 15 * H
        assert m.recall("C13", as_of=then).sources == (first, photo, last)
        assert m.recall("C13", as_of=then, stream="document/note").sources == (first,)
        assert len(m.recall("C13", as_of=then, limit=1).sources) == 1
        assert m.recall("C13", as_of=then, end=T + 8 * H).sources == (first, photo)
        assert manual not in m.memories("C13", as_of=then)[0].sources
        assert m.recall("C13", as_of=T + 14 * H).sources == (first,)


def test_prepared_album_and_parsed_file_keep_only_authorized_coordinates():
    images = segment(
        "media/image",
        [
            dict(
                at=T.isoformat(),
                source={"item_id": "album"},
                content=[
                    {"type": "image", "ref": {"blob_id": "pic"}, "description": caption}
                    for caption in ["north", "south"]
                ],
            )
        ],
    )
    file = item("media/file", dict(media_type="file", ref={"blob_id": "book"}))
    parsed = segment(
        "media/file",
        [
            dict(
                at=T.isoformat(),
                source={"item_id": "item", "locator": {"page": 5}},
                content=[text("apple")],
            )
        ],
    )
    with Memory() as m:
        m.ingest(
            {"segments": [images, parsed], "items": [file]}, blobs={"book": b"other pages"}
        )
        assert m.locate(m.search("south")[0])["locator"] == {"file_index": 1}
        origin = m.locate(m.search("apple")[0])
        assert origin["blob_id"] == "book" and origin["locator"] == {"page": 5}
        assert not m.search("other pages")
    with Memory() as m:
        m.ingest(parsed)
        assert "blob_id" not in m.locate(m.search("apple")[0])
