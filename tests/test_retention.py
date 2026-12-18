"""Check the full fixture shape and exercise the same protocol on a short journal."""

import json
import runpy
from collections import Counter
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from timem import Memory

bench = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().parents[1] / "benchmarks" / "retention.py"))
)


def test_repairs_and_latest_change_predate_the_last_thousand_readings():
    n = bench.HOURS
    original, before = bench.reports(n, False)
    revised, after = bench.reports(n, True)
    assert len(original) == len(revised) == n == 2400
    assert max(after) < n // 2 < n - 1000
    assert len(before) == len(after) == 3
    assert [i for i in range(n) if original[i] != revised[i]] == [0, n // 8]
    for states, probes in ((original, before), (revised, after)):
        for i, (query, detail) in probes.items():
            assert detail in states[i] and detail not in query
        assert bench.payload(0, states)["observations"][1]["value"] == states[0]
        assert bench.payload(n - 1, states)["status"] == "uncertain"


def test_compaction_and_revision_replay_on_a_short_journal():
    report = bench.run(64)
    for snapshot in (report["before"], report["after"]):
        assert snapshot["current_confirmed"]
        assert snapshot["overview_states"] == 4
        assert snapshot["repairs_recalled"] == 3
        assert snapshot["repairs_outside_page_and_overview"] == 0
        links = snapshot["highlights"]
        assert links["landmarks"] == 5
        assert links["links"] == links["distinct"] == links["verified"]
        assert 8 < links["links"] < report["hours"]


def test_mixed_blocks_replay_like_a_fresh_journal_without_losing_protected_reports():
    # Separated visits, alternating states, routine confirmations, then a noisy tail.
    values = ["open"] * 24 + ["closed", "open"] * 12 + ["open"] * 24 + ["unknown"] * 32

    def payload(value):
        status = "uncertain" if value == "unknown" else "ready"
        return {"name": "vent", "value": value, "status": status}

    def write(memory):
        refs = []
        for i, value in enumerate(values):
            at = bench.START + timedelta(hours=i + 2 * min(i, 23))
            refs.append(
                memory.add(
                    stream="sensor", source=str(i), data=payload(value), at=at, observed_at=at
                )
            )
        return refs

    def check(memory, refs, kinds, last_change, last_confirmed):
        (story,) = memory.memories()
        (raw,) = memory._db.execute(
            "SELECT trail FROM steps WHERE until='' ORDER BY finish DESC LIMIT 1"
        ).fetchone()
        trail = json.loads(raw)
        assert len(trail) == len(story.highlights) <= 5 + 2 * 4 * len(values).bit_length()
        assert story.current.segments[-1].ref == refs[last_confirmed]
        protected = {0, last_change, last_confirmed, len(values) - 2, len(values) - 1}
        assert protected <= {int(link.ref.source) for link in story.highlights}
        totals = Counter()
        blocks = Counter()
        for item, link in zip(trail, story.highlights):
            stream, source, version, part, _, kind, size = item
            i = int(source)
            assert link.ref == refs[i] and link.part == part == 0
            assert (stream, version) == (link.ref.stream, link.ref.version)
            assert kind == kinds[i] and size > 0 and size & (size - 1) == 0
            totals[kind] += size
            # The retained address belongs to the last observation of this kind in its block.
            assert totals[kind] == kinds[: i + 1].count(kind)
            if i in protected:
                assert size == 1
            else:
                blocks[kind, size] += 1
        assert totals == Counter(kinds)
        assert max(blocks.values()) <= 2
        # A fresh import has different source versions but the same evidence and weights.
        return story.overview, [item[:2] + item[3:] for item in trail]

    with Memory() as replayed, Memory() as fresh:
        refs = write(replayed)
        kinds = [1] * 24 + [2] * 24 + [0] * 24 + [-1] * 32
        check(replayed, refs, kinds, 47, 71)
        cutoff = bench.START + timedelta(days=7)
        before = replayed.memories(as_of=cutoff)
        for offset, (i, value) in enumerate(
            ((0, "closed"), (47, "closed"), (71, "unknown")), 1
        ):
            values[i] = value
            refs[i] = replayed.update(
                refs[i], data=payload(value), observed_at=cutoff + timedelta(hours=offset)
            )
        kinds[1], kinds[47], kinds[48], kinds[71] = 2, 0, 2, -1
        assert replayed.memories(as_of=cutoff) == before
        assert check(replayed, refs, kinds, 48, 70) == check(fresh, write(fresh), kinds, 48, 70)
