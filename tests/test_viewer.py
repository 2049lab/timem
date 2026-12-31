"""The offline page must describe one real point in one journal's history."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from timem import Finding, Memory, Model, Stream
from timem.viewer import build

T = datetime(2024, 1, 1, tzinfo=timezone.utc)
H = timedelta(hours=1)


def forbidden(*args):
    pytest.fail("a viewer must not call a model or similarity function")


def test_bound_users_and_unknown_scopes_are_read_only(tmp_path):
    db = tmp_path / "journal.db"
    with Memory(db, similarity=forbidden) as m:
        for owner, text in (("first", "poppies"), ("second", "daisies")):
            m.add(text, user_id=owner, at=T, source="shared")
        before = m._db.total_changes
        assert build(m, user_id="absent", as_of=T) == {
            "nodes": [],
            "truncated": False,
            "asOf": T.isoformat(timespec="microseconds"),
        }
        assert build(m)["nodes"] == []
        for owner, text in (("first", "poppies"), ("second", "daisies")):
            (item,) = build(m, user_id=owner)["nodes"]
            assert item["text"] == text and item["source"] == "shared"
            assert owner not in json.dumps(item)
        assert m._db.total_changes == before
    with Memory(db, user="first") as m:
        with pytest.raises(PermissionError):
            build(m, user_id="second")
        assert build(m)["nodes"][0]["text"] == "poppies"
        for limit in (0, -1, 1001, 1.5):
            with pytest.raises(ValueError, match="limit"):
                build(m, limit=limit)


def test_basis_uses_only_selected_page_nodes_and_current_revisions():
    def check(event, ctx):
        earlier = ctx.history("notes")
        return Finding("seen" if earlier else "missing")

    with Memory(streams=[Stream("check", processor=check, read=("notes",))]) as m:
        m.add(stream="check", source="check", at=T + H, observed_at=T + H)
        start = build(m, as_of=T + H)
        ref = m.add("first report", source="draft", at=T, observed_at=T + 2 * H)
        new = m.update(ref, text="fixed report", observed_at=T + 3 * H)
        m.delete(new, observed_at=T + 4 * H)
        assert build(m, as_of=T + H) == start
        for hour, text in ((2, "first report"), (3, "fixed report")):
            at = T + hour * H
            result = build(m, as_of=at, limit=2)
            raw, check = result["nodes"]
            assert not result["truncated"]
            assert raw["version"] == hour - 1 and raw["text"] == text
            assert raw["observed"] == result["asOf"] == at.isoformat(timespec="microseconds")
            assert check["text"] == "seen" and check["basis"] == [raw["id"]]
            assert check["missing"] == 0
            narrow = build(m, as_of=at, limit=1)
            (only,) = narrow["nodes"]
            assert narrow["truncated"] and only["basis"] == [] and only["missing"] == 1
            assert "draft" not in json.dumps(narrow)
        assert build(m, as_of=T + 4 * H)["nodes"] == start["nodes"]
        assert start["nodes"][0]["text"] == "missing"


def test_backdated_read_uses_exact_original_observation_without_new_inference(tmp_path):
    path = tmp_path / "history.db"
    with Memory(
        path, model=Model("offline", lambda *_: '{"previous":0,"state":"ongoing"}')
    ) as m:
        m.add("seed", at=T, observed_at=T)
        m.add("future revision", at=T + H, observed_at=T + 5 * H)
        m.add("sprout", at=T + 2 * H, observed_at=T + 3 * H)
    with Memory(path, model=Model("offline", forbidden), similarity=forbidden) as m:
        before = m._db.total_changes
        past = build(m, as_of=T + 4 * H)
        assert [n["text"] for n in past["nodes"]] == ["seed", "sprout"]
        assert datetime.fromisoformat(past["nodes"][1]["observed"]) == T + 3 * H
        assert "future" not in json.dumps(past)
        assert len(build(m)["nodes"]) == 3
        assert m._db.total_changes == before


def test_citations_distinguish_parts_and_do_not_infer_links_from_shared_topics():
    def read(event, ctx):
        ctx.history("sensor")
        return Finding("combined reading")

    with Memory(streams=[Stream("check", processor=read, read=("sensor",))]) as m:
        m.add(
            stream="sensor",
            at=T,
            data={"observations": [{"name": "x", "value": 6}, {"name": "y", "value": 7}]},
        )
        m.add(stream="check", at=T + H, topic="trial")
        m.add("same subject", at=T + 2 * H, topic="trial")
        x, y, report, other = build(m)["nodes"]
        assert x["id"] != y["id"] and x["source"] == y["source"]
        assert report["basis"] == [y["id"], x["id"]]
        assert report["memory"] == other["memory"] and not other["basis"]
        y, report, other = build(m, limit=3)["nodes"]
        assert y["part"] == 1 and report["basis"] == [y["id"]] and report["missing"] == 1


def test_highlights_and_phases_match_materialized_heads_not_every_prefix():
    with Memory() as m:
        for i in range(36):
            m.add(
                stream="sensor",
                source=str(i),
                data={"name": "valve", "value": "closed" if i >= 18 else "open"},
                at=T + i * H,
                observed_at=T + i * H,
            )
        for cutoff in (T + 14 * H, T + 36 * H):
            (story,) = m.memories(as_of=cutoff)
            phases = {
                s.ref.source: (ep.id, ep.phase) for ep in story.episodes for s in ep.segments
            }
            marks = {link.ref.source for link in story.highlights}
            assert 0 < len(marks) < len(phases)
            for limit in (7, 40):
                page = build(m, limit=limit, as_of=cutoff)
                assert page["truncated"] == (len(phases) > limit)
                assert [int(n["source"]) for n in page["nodes"]] == list(range(len(phases)))[
                    -limit:
                ]
                for node in page["nodes"]:
                    assert node["memory"] == story.id
                    assert (node["episode"], node["phase"]) == phases[node["source"]]
                    assert node["highlight"] == (node["source"] in marks)
                    assert node["basis"] == [] and not node["missing"]


def test_complete_source_visibility_and_evidence_time_are_distinct():
    with Memory() as m:
        m.add(
            stream="audio",
            at=T,
            end=T + H,
            observed_at=T,
            data={
                "chunks": [
                    {"text": "last", "start": 100, "end": 101},
                    {"text": "first", "start": 10, "end": 12},
                ]
            },
        )
        m.add("interlude", at=T + timedelta(seconds=20), observed_at=T)
        assert [n["text"] for n in build(m, as_of=T + H / 2)["nodes"]] == ["interlude"]
        page = build(m, as_of=T + H)
        first, mid, last = page["nodes"]
        assert [first["text"], mid["text"], last["text"]] == ["first", "interlude", "last"]
        assert first["part"] == 1 and last["part"] == 0
        assert datetime.fromisoformat(first["at"]) == T + timedelta(seconds=10)
        assert datetime.fromisoformat(first["end"]) == T + timedelta(seconds=12)
        assert first["points"][0]["locator"] == "$.chunks[1].text @ 10s–12s"
        assert [n["text"] for n in build(m, as_of=T + H, limit=2)["nodes"]] == ["first", "last"]


def test_only_projected_fields_leave_the_journal():
    with Memory() as m:
        m.add(
            messages=[
                {"role": "user", "content": "check https://hidden.invalid/token"},
                {"uri": "opaque:attachment-secret"},
            ],
            data={"other": "metadata-secret"},
            source="file:///source-secret",
            uri="file:///source-secret",
            content=b"content-secret",
            at=T,
        )
        m.add(stream="opaque", uri="opaque:unresolved-secret", at=T)
        page = build(m)
        encoded = json.dumps(page)
        for hidden in ("hidden.invalid", "opaque:", "secret", "file:", "https:", "Y29udGVudC"):
            assert hidden not in encoded
        assert any(n["status"] == "pending" for n in page["nodes"])
        assert any(n["text"] == "user: check [address]" for n in page["nodes"])
        for node in page["nodes"]:
            assert set(node) == {
                "id",
                "stream",
                "source",
                "version",
                "part",
                "at",
                "end",
                "observed",
                "text",
                "status",
                "locator",
                "points",
                "memory",
                "episode",
                "phase",
                "basis",
                "missing",
                "highlight",
            }


def test_html_keeps_untrusted_text_in_inert_json_and_hashes_the_bundled_script():
    import base64
    import hashlib

    value = '</script><script>alert("oops")</script> __HASH__ __DATA__'
    with Memory() as m:
        m.add(value, at=T, observed_at=T)
        html = m.visualize(as_of=T)
        expected = build(m, as_of=T)
    assert value not in html
    data = html.split('id="snapshot" type="application/json">', 1)[1].split("</script>", 1)[0]
    assert json.loads(data) == expected
    assert "<script>" in expected["nodes"][0]["text"]
    assert "<" not in data
    assert "__HASH__ __DATA__" in data
    assert html.count("<script>") == 1
    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert f"default-src 'none'; script-src 'sha256-{digest}'" in html


def test_offline_viewer_embeds_the_project_wordmark_and_icon():
    import base64
    from importlib.resources import files

    with Memory() as m:
        page = m.visualize()
    brand = files("timem").joinpath("brand")
    for attr, name in [("src", "logo.png"), ("href", "icon.png")]:
        encoded = base64.b64encode(brand.joinpath(name).read_bytes()).decode("ascii")
        assert f'{attr}="data:image/png;base64,{encoded}"' in page
    assert 'alt="TiMem"' in page
    assert "img-src data:;" in page
