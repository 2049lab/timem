"""Write-time model decisions must stay separate from immutable evidence."""

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from timem import (
    Change,
    Conflict,
    Finding,
    Interpretation,
    Link,
    Memory,
    Model,
    Recognizer,
    Stream,
    to_json,
)

T = datetime(2025, 4, 6, tzinfo=timezone.utc)
H = timedelta(hours=1)


def decision(previous=0, state="changed"):
    return json.dumps({"previous": previous, "state": state})


def chain(prompt, image):
    assert image is None
    # All records in these chains fall on one day. One date is the new entry.
    return decision(int(prompt.count(T.date().isoformat()) > 1))


def forbidden(*args):
    pytest.fail("unexpected generation")


def test_model_proposals_link_real_evidence_without_becoming_evidence():
    prompts = []

    def generate(prompt, image):
        prompts.append(prompt)
        assert image is None and "cinnamon" not in prompt
        state = "uncertain" if len(prompts) == 3 else "changed"
        answer = decision(int(len(prompts) > 1), state)
        return "```json\n" + answer + "\n```"

    with Memory(model=Model("cinnamon", generate)) as m:
        a = m.add("Ordered a kiln", at=T)
        b = m.add("Kiln delivered upstairs", stream="chat", at=T + 3 * H)
        c = m.add("Kiln refund offered", at=T + 6 * H)
        (story,) = m.memories("upstairs")
        assert story.sources == (a, b, c)
        assert [e.phase for e in story.episodes] == ["started", "changed", "uncertain"]
        assert story.current == story.episodes[1]
        assert story.current.interpretation == Interpretation(
            "cinnamon", "changed", Link(b, 0), Link(a, 0)
        )
        assert story.episodes[-1].interpretation.previous == Link(b, 0)
        assert "cinnamon" not in story.overview and not m.search("cinnamon")
        assert "cinnamon" not in to_json(m.get(b))
        encoded = json.loads(to_json(story))["episodes"][1]["interpretation"]
        assert set(encoded) == {"model", "state", "evidence", "previous"}
        assert encoded["model"] == "cinnamon"
        assert len(prompts) == 3


def test_reopen_retries_and_replay_remap_cached_links_to_visible_revisions(tmp_path):
    path = tmp_path / "replay.db"
    step = 3 * H
    page = [
        Change("notes", "a", 1, at=T, observed_at=T, text="basil seed"),
        Change("notes", "c", 1, at=T + 2 * step, observed_at=T + 2 * step, text="basil leaf"),
        Change("notes", "b", 1, at=T + step, observed_at=T + 3 * step, text="basil stem"),
        # Identical prompt after a URI-only change. The parent ref still changes.
        Change(
            "notes",
            "b",
            2,
            at=T + step,
            observed_at=T + 4 * step,
            text="basil stem",
            uri="urn:new",
        ),
        Change("notes", "b", 3, deleted=True, observed_at=T + 5 * step),
        Change("notes", "a", 2, deleted=True, observed_at=T + 6 * step),
    ]
    with Memory(path, model=Model("v1", chain)) as m:
        refs = m.ingest(page)
        a, c, b, revised, _, _ = refs
        before = m.memories()
    with Memory(path, model=Model("v1", forbidden)) as m:
        assert m.memories() == before
        assert m.ingest(page) == refs
        for tick, expected in [
            (0, (a,)),
            (2, (a, c)),
            (3, (a, b, c)),
            (4, (a, revised, c)),
            (5, (a, c)),
            (6, (c,)),
        ]:
            cutoff = T + tick * step
            (story,) = m.memories(as_of=cutoff)
            assert story.sources == expected
            previous = None
            for episode, ref in zip(story.episodes, expected):
                (segment,) = episode.segments
                assert episode.interpretation.evidence == segment.link == Link(ref, 0)
                assert episode.interpretation.previous == previous
                assert m.get(ref, as_of=cutoff).text == segment.text
                previous = segment.link
            assert previous == Link(expected[-1], 0)
            assert m.recall(as_of=cutoff).sources == expected
            assert tuple(s.ref for s in m.search(as_of=cutoff)) == expected[::-1]
            assert m.timeline(as_of=cutoff)[-1].segments[-1].ref == expected[-1]


def test_backdated_snapshot_with_an_unseen_prompt_cannot_generate_or_see_the_future(tmp_path):
    path = tmp_path / "late.db"
    with Memory(path, model=Model("v1", chain)) as m:
        a = m.add("tree acorn", at=T, observed_at=T)
        future = m.add("tree redacted", at=T + H, observed_at=T + 5 * H)
        b = m.add("tree sprout", at=T + 2 * H, observed_at=T + 3 * H)
    with Memory(path, model=Model("v1", forbidden)) as m:
        assert m.memories()[0].sources == (a, future, b)
        cutoff = T + 4 * H
        stories = m.memories(as_of=cutoff)
        assert {r for story in stories for r in story.sources} == {a, b}
        assert "redacted" not in to_json(stories)
        assert m.memories("sprout", as_of=cutoff)[0].current.interpretation is None
        assert not m.recall("redacted", as_of=cutoff).sources
        assert len(m.timeline(as_of=cutoff)) == 2


@pytest.mark.parametrize(
    "answer",
    [
        "not JSON",
        "[]",
        decision(True),
        decision(-1),
        decision(2),
        decision(state="confirmed"),
        '{"previous": 0}',
        '{"state": "ongoing"}',
        '{"previous": 0, "state": "ongoing", "source": "foreign"}',
    ],
)
def test_invalid_decisions_fall_back_to_local_grouping(answer):
    with Memory(model=Model("invalid", lambda *_: answer)) as m:
        a = m.add("Permit RX17", at=T)
        b = m.add("Approved RX17", at=T + H)
        (story,) = m.memories()
        assert story.sources == (a, b)
        assert all(e.interpretation is None for e in story.episodes)


def test_model_failure_rolls_back_the_page_and_cached_decisions():
    calls = []

    def generate(prompt, image):
        calls.append(prompt)
        if len(calls) == 2:
            raise RuntimeError("model offline")
        return chain(prompt, image)

    page = [
        Change("notes", "one", 1, at=T, observed_at=T, text="winter coat"),
        Change("notes", "two", 1, at=T + H, observed_at=T + H, text="winter scarf"),
    ]
    with Memory(model=Model("v1", generate)) as m:
        with pytest.raises(RuntimeError, match="model offline"):
            m.ingest(page)
        assert not m.search() and not m.memories()
        refs = m.ingest(page)
        assert m.ingest(page) == refs and len(calls) == 4
        assert calls[:2] == calls[2:]
        assert m.memories()[0].sources == tuple(refs)


def test_prompt_obeys_stream_user_time_and_indirect_source_boundaries():
    prompts = []

    def generate(prompt, image):
        prompts.append(prompt)
        return chain(prompt, image)

    def relay(event, ctx):
        return Finding(ctx.history("hidden")[0].text, citations=())

    streams = [
        Stream("board"),
        Stream("hidden"),
        Stream("relay", processor=relay, read=("hidden",)),
        Stream(
            "desk", read=("board", "relay"), guide="Follow deliveries", lookback=4 * H, limit=2
        ),
    ]
    with Memory(streams=streams, model=Model("scope", generate)) as m:
        m.add("expired", stream="board", at=T - H, topic="old")
        m.add("foreign", stream="board", at=T, topic="other", user_id="other")
        m.add("confidential", stream="hidden", at=T, topic="secret")
        m.add("indirect", stream="relay", at=T + H, topic="relay")
        m.add("order", stream="board", at=T + 2 * H, topic="visible")
        receipt = m.add("receipt", stream="desk", at=T + 3 * H, topic="same")
        m.add("concurrent", stream="board", at=T + 4 * H, topic="same time")
        m.add("future", stream="board", at=T + 5 * H, topic="later")
        m.add("parcel", stream="desk", at=T + 4 * H)
        (prompt,) = prompts
        assert "Follow deliveries" in prompt
        assert '"receipt"' in prompt and '"order"' in prompt
        # Leave room for a leaked record so the cap alone cannot hide a bug.
        m.delete(receipt)
        assert len(prompts) == 2
        assert '"order"' in prompts[-1] and '"receipt"' not in prompts[-1]
        for text in ("confidential", "expired", "foreign", "concurrent", "future"):
            assert all(json.dumps(text) not in p for p in prompts)


def test_model_cache_is_per_user_and_generation_cannot_reenter_memory():
    calls = []

    def generate(prompt, image):
        with pytest.raises(RuntimeError, match="callback"):
            m.memories()
        calls.append(prompt)
        return decision(state="ongoing" if len(calls) == 1 else "changed")

    with Memory(model=Model("scope", generate)) as m:
        for user, state in (("green", "ongoing"), ("gold", "changed")):
            ref = m.add("same", source="one", at=T, user_id=user)
            assert m.add("same", source="one", at=T, user_id=user) == ref
            (story,) = m.memories(user_id=user)
            assert story.current.interpretation.state == state
            assert story.sources == (ref,)
        assert len(calls) == 2 and calls[0] == calls[1]


def test_model_free_reader_cannot_write_and_a_changed_model_requires_rebuild(tmp_path):
    path = tmp_path / "version.db"
    with Memory(path, model=Model("v1", chain)) as m:
        ref = m.add("frame", at=T)
        original = m.memories()
    with Memory(path) as reader:
        assert reader.memories() == original
        with pytest.raises(Conflict):
            reader.update(ref, text="overwritten")
    with pytest.raises(Conflict):
        Memory(path, model=Model("v2", forbidden))
    with Memory(path, model=Model("v2", chain), rebuild=True) as rebuilt:
        (story,) = rebuilt.memories()
        assert story.current.interpretation.model == "v2"
        assert story.sources == (ref,) and rebuilt.get(ref).text == "frame"


def test_caption_uses_only_authorized_bytes_and_explicit_recognizers_take_priority():
    calls = []

    def generate(prompt, image):
        assert image is not None
        calls.append(image)
        return " tile " if image == b"good" else "\ud800"

    model = Model("photo", generate)
    with Memory(model=model) as m:
        for _ in range(2):
            ref = m.add(stream="image", topic="workshop", content=b"good")
            assert m.get(ref).data["caption"] == "tile"
        bad = m.add(stream="image", content=b"bad")
        assert "caption" in m.get(bad).data["pending"]
        supplied = m.add(stream="image", topic="art", content=b"new", data={"caption": "label"})
        assert m.get(supplied).data["caption"] == "label"
        m.add(stream="image", uri="asset:external", want=("caption",))
        assert calls == [b"good", b"bad"]
    explicit = Recognizer("scan", lambda raw: "ink")
    with Memory(model=Model("v1", forbidden), recognizers={"caption": explicit}) as m:
        ref = m.add(stream="image", topic="workshop", content=b"other")
        assert m.get(ref).data["caption"] == "ink"


def test_mlx_uses_a_local_directory_and_hashes_model_files(tmp_path, monkeypatch):
    # Stand-ins only at the optional library boundary. No dependency or download.
    def load(path, *, trust_remote_code):
        assert path == str(tmp_path.resolve()) and not trust_remote_code
        return SimpleNamespace(config={}), object()

    def generate(model, processor, rendered, *, image, **settings):
        assert image is None and rendered == "text with 0 images"
        return SimpleNamespace(text="response")

    modules = {
        "mlx_vlm": SimpleNamespace(load=load, generate=generate),
        "mlx_vlm.prompt_utils": SimpleNamespace(
            apply_chat_template=lambda p, c, text, num_images: (
                f"{text} with {num_images} images"
            )
        ),
        "PIL.Image": object(),
    }
    monkeypatch.setattr("timem.inference.import_module", modules.__getitem__)
    weights = tmp_path / "weights.safetensors"
    with pytest.raises(FileNotFoundError):
        Model.mlx(weights)
    weights.write_bytes(b"one")
    with pytest.raises(ValueError):
        Model.mlx(weights)
    first = Model.mlx(tmp_path)
    assert first.generate("text", None) == "response"
    assert first.version == Model.mlx(tmp_path).version
    weights.write_bytes(b"two")
    assert first.version != Model.mlx(tmp_path).version
    assert Model.mlx(tmp_path, version="explicit").version == "explicit"


def test_default_history_has_an_age_and_size_limit_and_an_explicit_stream_can_opt_out():
    prompts = []

    def generate(prompt, image):
        prompts.append(prompt)
        return chain(prompt, image)

    with Memory(streams=[Stream("separate", limit=0)], model=Model("limits", generate)) as m:
        m.add("quartz", at=T - timedelta(days=366), topic="old")
        for i in range(17):
            m.add(f"parcel {i}", stream="chat", at=T - (i + 1) * H, topic="mail")
        m.add("quartz", at=T)
        m.add("isolated", stream="separate", at=T + H)
    first, second = prompts
    assert first.count('"parcel ') == 16 and first.count('"quartz"') == 1
    assert '"parcel ' not in second and '"quartz"' not in second


def test_a_model_change_within_two_hours_keeps_one_episode():
    with Memory(model=Model("v1", chain)) as m:
        a = m.add("Blue ceramic tile", at=T)
        b = m.add("Ceramic tile delivered", at=T + 2 * H)
        (story,) = m.memories()
        (episode,) = story.episodes
        assert episode.interpretation.state == "changed"
        assert episode.interpretation.previous == Link(a, 0)
        assert episode.interpretation.evidence == Link(b, 0)


def test_a_model_cannot_join_unrelated_items_or_contradict_explicit_titles():
    with Memory(model=Model("v1", chain)) as m:
        m.add("Order replacement bicycle pedal", at=T)
        m.add("Pack a lunch for tomorrow", at=T + H)
        m.add("Recital of 《Red Door》", at=T + 2 * H)
        m.add("Recital of 《Blue Sea》", at=T + 3 * H)
        assert len(m.memories()) == 4
        assert all(s.current.interpretation.previous is None for s in m.memories())


def test_model_can_connect_a_weak_cue_across_days():
    def store(m):
        m.add("Appointed a steward for the orchard", at=T)
        m.add("Prepared the orchard for winter", at=T + timedelta(days=2))

    with Memory() as baseline:
        store(baseline)
        assert len(baseline.memories()) == 2

    with Memory(model=Model("v1", lambda prompt, _: decision(int("Entry 1 " in prompt)))) as m:
        store(m)
        (story,) = m.memories()
        assert len(story.episodes) == 2
        assert story.current.interpretation.previous.ref == story.sources[0]
