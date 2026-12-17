"""Exercise the session proxy with invented turns and a fixed retrieval budget."""

import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

suite = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "events.py"))
)


def sample():
    return {
        "conversation": {
            "session_1_date_time": "8:12 am on 3 March, 2024",
            "session_1": [
                {
                    "speaker": "A",
                    "text": "I'm boarding.",
                    "dia_id": "D1:1",
                    "blip_caption": "A boat.",
                    "query": "unused cue",
                }
            ],
            "session_2_date_time": "3:01 pm on 9 March, 2024",
            "session_2": [{"speaker": "B", "text": f"Part {n}"} for n in range(5)],
            "session_3_date_time": "1:15 pm on 12 March, 2024",
        },
        "event_summary": {
            "events_session_1": {
                "A": ["They cross by ferry."],
                "B": ["They cross by ferry.", ""],
                "date": "3 March, 2024",
            },
            "events_session_2": {"B": ["B sends five updates."], "date": "9 March, 2024"},
        },
    }


def test_no_ids_no_annotations_and_no_empty_or_double_queries():
    data = sample()
    docs, captions, lookup, queries = suite.prepare(data)
    assert [d.text for d in docs] == ["A: I'm boarding."] + [f"B: Part {n}" for n in range(5)]
    assert all(d.at == d.observed_at and d.topic is None and d.data is None for d in docs)
    assert len({d.at for d in docs}) == len(lookup) == 6
    assert "D1:1" not in lookup
    assert captions == {docs[0].source: "A boat."}
    assert queries == [
        ("They cross by ferry.", "session_1"),
        ("B sends five updates.", "session_2"),
    ]
    data["event_summary"]["events_session_1"]["date"] = "9 March, 2024"
    with pytest.raises(ValueError, match="date"):
        suite.prepare(data)


def test_every_query_sees_the_full_history_and_counts_distinct_sessions(monkeypatch):
    indexed = []

    class Spy:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def ingest(self, docs):
            self.docs = docs
            indexed.append(docs)

        def recall(self, query, *, limit, as_of):
            assert limit == 5 and as_of == self.docs[-1].at
            assert query in ("They cross by ferry.", "B sends five updates.")
            return SimpleNamespace(
                sources=self.docs[:3] if query.startswith("They") else self.docs[:1]
            )

    monkeypatch.setitem(suite.retrieve.__globals__, "Memory", Spy)
    result = suite.evaluate([sample()])
    assert indexed[0][0].text == "A: I'm boarding."
    assert indexed[1][0].text == "A: I'm boarding.\nA boat."
    assert indexed[0][1:] == indexed[1][1:]
    assert result["random_hit_rate"] == 0.916667
    assert (
        result["text"]
        == result["with_captions"]
        == {"hits": 1, "returned_sessions": 3, "hit_rate": 0.5, "session_precision": 0.333333}
    )
