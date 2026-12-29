import json

import pytest

from timem import Model
from timem.consolidation import associate, extract, intentions, organize, reconcile, screen


def reply(**answer):
    return Model("test", lambda prompt, image: json.dumps(answer))


def test_quote_must_be_mine_and_local_to_event():
    items = [
        dict(me=["we aim for a return trip"], title="Harper suggested a swim"),
        dict(me=["I want a dog"]),
    ]
    e = dict(
        title="Travel",
        summary="A hike",
        refs=[0],
        goals=[
            dict(i=1, title="Dog", quote="I want a dog"),
            dict(i=0, title="Swim", quote="suggested a swim"),
            dict(i=0, title="Hike", quote="aim for a return trip"),
        ],
        people=[
            dict(i=0, name="Harper", role="Participant"),
            dict(i=0, name="Unknown", role="Made up"),
        ],
    )
    result = extract(reply(events=[e]), items, "a day")
    assert [g["title"] for g in result[0]["goals"]] == ["Hike"]
    assert [g["name"] for g in result[0]["people"]] == ["Harper"]
    with pytest.raises(ValueError):
        extract(reply(events=[dict(e, refs=[0, 3])]), items, "")


def test_screen_never_promotes_discarded_claims():
    items = [dict(goals=["study"]), dict(goals=["play"])]
    result = screen(reply(keep=[1, 4], goals=[[1, 0], [1, 1], [0, 0]]), items)
    assert result == dict(keep=[1], goals=[[1, 0]])
    assert (
        intentions(
            reply(goals=[dict(i=0, title="test", summary="More", keep=[-1, 9])]),
            [dict(quotes=["Study"])],
        )
        == []
    )


def test_no_transitive_or_overlapping_partitions():
    groups = [
        dict(ids=ids, title="T", summary="Draft") for ids in ([0, 1], [1, 2], [2, 5], [2])
    ]
    assert organize(reply(groups=groups), "thread", [{}, {}, {}]) == groups[:1]


def test_cross_requires_different_streams_and_thread_different_days():
    items = [
        dict(day="01", source="camera"),
        dict(day="01", source="recorder"),
        dict(day="02", source="camera"),
    ]
    group = dict(i=0, ids=[0, 1], title="Takeoff", summary="The plane left")
    assert reconcile(reply(groups=[group]), "cross", [items]) == [group]
    assert reconcile(reply(tracks=[group]), "narrative", [items]) == []
    group["ids"] = [0, 2]
    assert reconcile(reply(groups=[group]), "cross", [items]) == []
    assert reconcile(reply(tracks=[group]), "narrative", [items]) == [group]


def test_references_stay_in_their_own_set():
    links = [dict(i=0, j=1, reason="another"), dict(i=1, j=1, reason="same order")]
    rows = [dict(candidates=[1]), dict(candidates=[1, 2])]
    assert associate(reply(links=links), rows) == links[1:]
