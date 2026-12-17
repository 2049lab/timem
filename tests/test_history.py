import random
from datetime import datetime, timedelta, timezone

import pytest

from timem import Conflict, Finding, Memory, Stream

T = datetime(2021, 5, 10, tzinfo=timezone.utc)
H = timedelta(hours=1)


def relay(stream):
    def process(event, ctx):
        earlier = ctx.history(stream, limit=1)
        return Finding(earlier[0].text if earlier else "uncertain")

    return process


CHAIN = [
    Stream("middle", processor=relay("signal"), read=("signal",), lookback=2 * H),
    Stream("last", processor=relay("middle"), read=("signal", "middle"), lookback=3 * H),
]


def test_late_evidence_replaces_empty_read_then_retracts_transitively():
    with Memory(streams=CHAIN) as m:
        last = m.add(stream="last", at=T + 2 * H, observed_at=T + 2 * H)
        middle = m.add(stream="middle", at=T + H, observed_at=T + H)
        assert m.search(stream="last")[0].text == "uncertain"
        signal = m.add("cycling", stream="signal", at=T, observed_at=T + 3 * H)
        segment = m.search(stream="last")[0]
        assert segment.text == "cycling"
        assert [s.ref for s in m.trace(segment)] == [last, middle, signal]
        assert len(m.trace(segment, limit=1)) == 1
        assert m.search(stream="last", as_of=T + 2 * H)[0].text == "uncertain"
        change = m.update(signal, text="walking", observed_at=T + 4 * H)
        assert m.search(stream="last")[0].text == "walking"
        with pytest.raises(Conflict):
            m.trace(segment)
        assert m.trace(segment, as_of=T + 3 * H)[-1].ref == signal
        m.delete(change, observed_at=T + 5 * H)
        root = m.search(stream="last")[0]
        assert root.text == "uncertain"
        assert [s.ref for s in m.trace(root)] == [last, middle]
        assert m.search(stream="last", as_of=T + 4 * H)[0].text == "walking"


def test_move_across_windows_and_same_time_never_counts():
    with Memory(streams=CHAIN) as m:
        signal = m.add("old", stream="signal", at=T)
        m.add(stream="middle", at=T + H)
        m.add(stream="middle", at=T + 5 * H)

        def read():
            return [s.text for s in m.search(stream="middle")]

        assert read() == ["uncertain", "old"]
        signal = m.update(signal, at=T + 4 * H)
        assert read() == ["old", "uncertain"]
        m.update(signal, at=T + 5 * H)
        assert read() == ["uncertain", "uncertain"]
        m.add("overlap", stream="signal", at=T, end=T + H)
        assert read() == ["uncertain", "uncertain"]


def test_limits_filters_and_context_lifetime(tmp_path):
    contexts = []

    def inspect(event, ctx):
        if event.ref.source == "self":
            return Finding("seed")
        contexts.append(ctx)
        own = ctx.history(limit=1)
        rest = ctx.history("*", limit=999)
        assert not ctx.history("ok")
        return Finding(",".join(h.link.ref.source for h in own + rest))

    spec = Stream("focus", processor=inspect, read=("ok",), limit=2, lookback=3 * H)
    path = tmp_path / "scope.db"
    with Memory(path, user="a", streams=[spec]) as m, Memory(path, user="b") as other:
        other.add("no", stream="ok", source="elsewhere", at=T + 2.5 * H)
        m.add("a", stream="ok", source="outside", at=T - H)
        m.add("b", stream="focus", source="self", at=T)
        m.add("c", stream="ok", source="one", at=T + H)
        m.add("d", stream="ok", source="two", at=T + 2 * H)
        m.add("e", stream="blocked", source="hidden", at=T + 2.5 * H)
        m.add("f", stream="ok", source="same", at=T + 3 * H)
        m.add("g", stream="ok", source="future", at=T + 4 * H)
        m.add(stream="focus", at=T + 3 * H)
        assert m.search(stream="focus")[0].text == "self,two"
        with pytest.raises(RuntimeError, match="expired"):
            contexts[-1].history()


def test_transitive_access_and_time_are_checked():
    with Memory(
        streams=[
            *CHAIN,
            Stream("restricted", processor=relay("middle"), read=("middle",)),
            Stream("short", processor=relay("middle"), read=("signal", "middle"), lookback=H),
        ]
    ) as m:
        m.add("private", stream="signal", at=T)
        m.add(stream="middle", at=T + H)
        for name in ("restricted", "short", "last"):
            m.add(stream=name, at=T + 2 * H)
        assert m.search(stream="restricted")[0].text == "uncertain"
        assert m.search(stream="short")[0].text == "uncertain"
        assert m.search(stream="last")[0].text == "private"


def test_self_and_mutual_dependencies_strictly_decrease_time():
    a = Stream("a", processor=relay("b"), read=("b",))
    b = Stream("b", processor=relay("a"), read=("a",))
    with Memory(streams=[a, b]) as m:
        for i in (3, 2, 0, 1):
            m.add(stream="a" if i % 2 else "b", at=T + i * H)
        chain = m.trace(m.search()[0])
        assert [s.at for s in chain] == [T + i * H for i in (3, 2, 1, 0)]


@pytest.mark.parametrize(
    "op,exception",
    [
        (lambda m, c: c.history("no"), PermissionError),
        (lambda m, c: c.history(within=48 * H), ValueError),
        (lambda m, c: [c.history() for _ in range(9)], RuntimeError),
        (lambda m, c: m.search(), RuntimeError),
        (lambda m, c: m.add("nested"), RuntimeError),
        (lambda m, c: m.close(), RuntimeError),
    ],
)
def test_failed_processor_rolls_back(op, exception):
    def attempt(e, c):
        op(m, c)
        return Finding("never")

    with Memory(streams=[Stream("test", processor=attempt)]) as m:
        m.add("keep")
        with pytest.raises(exception):
            m.add(stream="test", source="x")
        assert [s.text for s in m.search()] == ["keep"]


def test_replay_failure_rolls_back_the_cause_and_all_readers():
    def fragile(e, ctx):
        if ctx.history("notes"):
            raise ValueError("cannot proceed")
        return Finding("initial")

    with Memory(streams=[Stream("test", processor=fragile, read=("notes",))]) as m:
        m.add(stream="test", at=T)
        with pytest.raises(ValueError, match="cannot proceed"):
            m.add("trigger", at=T - H)
        assert [s.text for s in m.search()] == ["initial"]
        m.add("unrelated", at=T + H)
        assert len(m.search()) == 2


def test_selective_recomputation_and_bounded_preview():
    calls = []

    def note(e, ctx):
        calls.append(e.ref.source)
        return Finding(str(sum(len(h.text) for h in ctx.history("notes"))))

    with Memory(streams=[Stream("test", processor=note, read=("notes",), lookback=H)]) as m:
        m.add(stream="test", source="first", at=T)
        m.add(stream="test", source="second", at=T + 2 * H)
        m.add("x" * 1000, at=T - H)
        assert calls == ["first", "second", "first"]
        assert [s.text for s in m.search(stream="test")] == ["0", "512"]
        m.timeline()
        assert len(calls) == 3


def test_incremental_index_matches_fresh_replay_after_mixed_edits(tmp_path):
    def summarize(e, c):
        return Finding(e.text + "".join(h.text[:2] for h in c.history("*", limit=2)))

    policies = [Stream("a", processor=summarize, read=("*",), lookback=4 * H)]
    rng = random.Random(23)
    path = tmp_path / "compare.db"
    alive = []
    with Memory(path, streams=policies) as m:
        for i in range(60):
            when = T + rng.randrange(16) * H
            if not alive or rng.random() < 0.6:
                alive.append(
                    m.add(str(i), stream=rng.choice(["a", "notes"]), source=str(i), at=when)
                )
            else:
                v = alive.pop(rng.randrange(len(alive)))
                if rng.random() < 0.3:
                    m.delete(v)
                else:
                    alive.append(m.update(v, text=str(i), at=when))
            before = m.search(limit=100)
            with Memory(path, streams=policies, rebuild=True) as rebuilt:
                assert before == rebuilt.search(limit=100)


def test_empty_read_does_not_reveal_a_restricted_stream_indirectly():
    def absence(event, ctx):
        return Finding("present" if ctx.history("private") else "absent")

    with Memory(
        streams=[
            Stream("middle", processor=absence, read=("private",)),
            Stream("last", processor=relay("middle"), read=("middle",)),
        ]
    ) as m:
        m.add(stream="middle", at=T)
        m.add(stream="last", at=T + H)
        assert m.search(stream="last")[0].text == "uncertain"
        m.add(stream="private", at=T - H)
        assert m.search(stream="last")[0].text == "uncertain"
