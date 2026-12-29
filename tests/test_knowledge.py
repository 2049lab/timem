"""A versioned reading view must follow the same source and time boundaries."""

import pytest

from timem import Memory

T1 = "2025-01-01T00:00:00Z"
T2 = "2025-01-02T00:00:00Z"
T3 = "2025-01-03T00:00:00Z"


def doc(key, title, *, related=(), library="Guides", app="books", revision=1, at=T1):
    return dict(
        item_id=key,
        owner_app_id=app,
        kind="document",
        subtype="doc",
        observed_at=at,
        occurred_at=at,
        version=revision,
        source=dict(
            purpose="knowledge_base",
            library=library,
            aliases=[title + " map"],
            related=list(related),
        ),
        payload=dict(title=title, content=[dict(type="text", text="Near Lake Road")]),
    )


def test_library_and_identity_boundaries():
    with Memory() as m:
        a, b, c, d = m.ingest(
            [
                doc("a", "Park", related=["b", "b", "missing", "a", "c"]),
                doc("b", "Lake Road"),
                doc("c", "Lake Road", library="Art"),
                doc("b", "Lake Road", app="other"),
            ],
            user_id="red",
        )
        assert not m.knowledge()
        assert not m.knowledge(user_id="blue")
        pages = {p.ref: p for p in m.knowledge(user_id="red")}
        assert len(pages) == 4
        assert pages[a].related == (b,) and pages[b].backlinks == (a,)
        assert not pages[c].backlinks and not pages[d].backlinks
        assert {p.ref for p in m.knowledge("LAKE road map", user_id="red")} == {b, c, d}
        assert (
            m.knowledge("Lake Road", library="Guides", user_id="red", limit=1)[0].title
            == "Lake Road"
        )
        assert m.knowledge(user_id="red", library="missing") == []
        with pytest.raises(ValueError):
            m.knowledge(limit=0)


def test_edits_retraction_and_as_of():
    with Memory(user="red") as m:
        a, b = m.ingest([doc("a", "Bridge", related=["b"]), doc("b", "Trail")])
        (new,) = m.ingest(doc("b", "Revised", revision=2, at=T2))
        assert m.knowledge("bridge")[0].related == (new,)
        assert m.knowledge("bridge", as_of=T1)[0].related == (b,)
        assert not m.knowledge("trail")
        assert m.knowledge("trail", as_of=T1)[0].ref == b
        m.delete(new, observed_at=T3)
        assert not m.knowledge("bridge")[0].related
        assert m.knowledge("Revised", as_of=T2)[0].backlinks == (a,)
        assert not m.knowledge("Revised")
        with pytest.raises(PermissionError):
            m.knowledge(user_id="blue")


def test_only_explicit_document_purpose_and_no_owner_claim():
    with Memory() as m:
        normal = doc("one", "knowledge_base")
        normal.pop("source")
        note = doc("two", "Note")
        note["subtype"] = "note"
        card = doc("three", "Collection")
        card.pop("source")
        card["metadata"] = {"purpose": "knowledge_base", "unrelated": "not in the journal"}
        disagree = doc("four", "Conflicting")
        disagree["metadata"] = {"purpose": "document"}
        refs = m.ingest([normal, note, card, disagree])
        (page,) = m.knowledge()
        assert page.ref == refs[2] and page.text == "Near Lake Road"
        assert "unrelated" not in str(m.get(page.ref).data)
        active = [story.current for story in m.memories() if story.current]
        assert {s.ref for ep in active for s in ep.segments} == {refs[1]}


def test_future_move_and_opt_out_cannot_resurrect_old_pages():
    with Memory() as m:
        initial = doc("a", "Book")
        moved = doc("a", "Moved", revision=2, at=T2)
        moved["occurred_at"] = T3
        ordinary = doc("a", "Ordinary", revision=3, at=T3)
        ordinary["source"] = {}
        m.ingest([initial, moved, ordinary])
        assert m.knowledge(as_of=T1)
        assert not m.knowledge(as_of=T2)
        assert not m.knowledge()


def test_mixed_segment_cannot_promote_unrelated_documents():
    primary = doc("one", "Trail")
    primary.pop("source")
    primary["metadata"] = {"purpose": "knowledge_base"}
    plain = doc("two", "Ordinary")
    plain["metadata"] = {"purpose": "document"}
    segment = dict(
        kind="document",
        subtype="doc",
        owner_app_id="books",
        created_at=T1,
        segment_id="mix",
        observation_id="pair",
        seq=0,
        source={"purpose": "knowledge_base", "library": "Wrong"},
        sources=[{"item_id": x, "item_version": 1} for x in ("one", "two", "unknown")],
        entries=[
            dict(source=dict(item_id=x), at=T1, content=[dict(type="text", text=x)])
            for x in ("one", "two", "unknown")
        ],
    )
    with Memory() as m:
        m.ingest(dict(items=[primary, plain], segments=[segment]))
        (page,) = m.knowledge()
        assert page.item_id == "one" and page.text == "one"
        assert not page.library
        assert not page.title


def test_distinguishes_descriptions_without_repeating_a_title():
    a = doc("a", "Shore path")
    a["payload"]["content"][0]["text"] = "Ice on the crossing. Take the marked detour."
    b = doc("b", "Pine hill")
    b["payload"]["content"][0]["text"] = "Check the ice before leaving."
    with Memory() as m:
        m.ingest([a, b])
        assert m.knowledge("Which detour avoids the ice crossing?", limit=1)[0].item_id == "a"
        assert not m.knowledge("telescope")


def test_passage_ranking_across_text_forms():
    from timem.ranking import TextIndex

    index = TextIndex([(("Budget",), "Rail ticket price"), ((), "I booked the boat.")])
    assert index.rank("train", similarity=[0.87, 0.12]) == [0]
    assert index.rank("ticket price") == [0]
    assert index.rank("") == [0, 1]
    for bad in ([], [0, float("nan")], [0, 1.1]):
        with pytest.raises(ValueError):
            index.rank("train", similarity=bad)
