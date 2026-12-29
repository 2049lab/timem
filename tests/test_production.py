"""Contract tests for the text inference boundary. No network calls."""

import json

import pytest

from timem import Model
from timem.production import Observation, boundaries, produce, review, synthesize


def response(*items):
    return Model("fixture", lambda prompt, image: json.dumps({"items": items}))


def record(i=0, **kwargs):
    return dict(
        {
            "i": i,
            "title": "Ferry plan",
            "summary": "The dock opens at noon.",
            "kind": "reference",
            "memory": "Wait until noon.",
            "quote": "at noon",
            "open": "",
        },
        **kwargs,
    )


def row(key="a", kind="document/doc"):
    return Observation(key, "2025-01-01", "The dock opens at noon.", kind)


def test_evidence_offsets_and_spoofing():
    a = produce(response(record(quote="at  noon")), [row()])
    assert a["a"]["quote"] == "at noon"
    assert a["a"]["span"] == [15, 22]
    assert not produce(response(record(kind="action")), [row()])
    assert not produce(response(record(kind="intent")), [row(kind="conversation/chat.im")])
    assert not produce(response(record(quote="at night")), [row()])
    assert not produce(response(record(), record()), [row()])
    assert not produce(response(record(i=True)), [row()])
    with pytest.raises(ValueError):
        produce(response(record()), [row(), row()])


def test_duplicate_quotes_and_local_addresses():
    a = Observation("a", "2025-01-01", "noon\nnoon", "document/doc")
    result = produce(response(record(quote=1)), [a], numbered=True)
    assert result["a"]["span"] == [5, 9]
    assert not produce(response(record(quote=-1)), [a], numbered=True)
    assert not produce(response(record(quote=3)), [a], numbered=True)


def test_boundary_order_and_coverage():
    group = [("a", "qa", ["first", "second", "third"])]
    for starts in ([1], [0, 1, 1], [0, True], [0, 3], [0, 2, 1], []):
        assert not boundaries(response(dict(i=0, starts=starts)), group)
    assert boundaries(response(dict(i=0, starts=[0, 2])), group) == {"a": [0, 2]}


def test_review_requires_both_sides():
    task = (
        row(kind="conversation/agent.session"),
        record(),
        [("user", 0, 8), ("assistant", 15, 22)],
    )
    assert not review(response(record(refs=[0])), [task])
    assert not review(response(record(refs=[1, 2])), [task])
    result = review(response(record(refs=[1, 0])), [task])
    assert [e["quote"] for e in result["a"]["evidence"]] == ["The dock", "at noon"]


def test_rollups_only_cite_local_children():
    rows = [("abc", "session", [dict(memory="first")])]

    def model(refs, **extras):
        return Model(
            "fixture", lambda p, _: json.dumps({"G0": record(evidence=refs), **extras})
        )

    assert synthesize(model(["G0.0"]), rows)["abc"]["evidence"] == [0]
    assert not synthesize(model(["G0.1"]), rows)
    assert not synthesize(model(["G1.0"]), rows)
    assert not synthesize(model([]), rows)
    assert not synthesize(model(["G0.0"], G1=record()), rows)
    with pytest.raises(ValueError):
        synthesize(Model("fixture", lambda p, _: '{"G0":{},"G0":{}}'), rows)


def test_role_repair_rejects_a_single_side():
    task = (
        row(kind="conversation/agent.session"),
        record(),
        [("user", 0, 8), ("assistant", 15, 22)],
    )
    assert not review(response(record(user_refs=[0], assistant_refs=[])), [task], by_role=True)
    result = review(response(record(user_refs=[0], assistant_refs=[1])), [task], by_role=True)
    assert len(result["a"]["evidence"]) == 2


def test_personal_claim_requires_direct_speech():
    from timem.production import attribute

    a = {
        "kind": "intent",
        "memory": "Plan a trip.",
        "evidence": [
            {"role": "user", "quote": "Can you draw a ship?"},
            {"role": "assistant", "quote": "Let's travel!"},
        ],
    }
    assert not attribute(response({"i": 0, "state": "intent", "support": [1]}), [("a", a)])
    assert (
        attribute(response({"i": 0, "state": "discussion", "support": []}), [("a", a)])["a"][
            "kind"
        ]
        == "discussion"
    )
    assert (
        attribute(response({"i": 0, "state": "action", "support": [0]}), [("a", a)])["a"][
            "kind"
        ]
        == "discussion"
    )
