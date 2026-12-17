"""Offline cross-stream replay check. Run from the checkout with PYTHONPATH=src."""

from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

from timem import Finding, Memory, Stream

NOON = datetime(2024, 7, 16, 12, tzinfo=timezone.utc)
WINDOW = timedelta(minutes=30)
PHASES = (
    "initial",
    "late",
    "corrected",
    "moved",
    "restored",
    "competing",
    "deleted",
    "fallback",
)


def relay(stream):
    def process(event, ctx):
        prior = ctx.history(stream, topic=event.topic, limit=1)
        return Finding(prior[0].text if prior else "unassigned")

    return process


STREAMS = (
    Stream("rooms"),
    Stream("notice", processor=relay("rooms"), read=("rooms",), lookback=WINDOW),
    Stream("ticket", processor=relay("notice"), read=("notice", "rooms")),
)


class Change(NamedTuple):
    source: str
    minute: int
    room: str | None
    topic: str = "workshop"


def batches(rng):
    # An unrelated event, a simultaneous one and an expired one precede the first check.
    initial = [
        Change("other", -1, "North", "lecture"),
        Change("same-time", 0, "South"),
        Change("expired", -31, "West"),
    ]
    if rng.choice([True, False]):
        initial.append(Change("early", rng.randint(-30, -21), "East"))
    yield initial
    at = rng.randint(-19, -10)
    yield [Change("booking", at, "Blue")]
    yield [Change("booking", at, "Green")]
    yield [Change("booking", rng.choice([-40, 1]), "Green")]
    yield [Change("booking", rng.randint(-9, -5), "Green")]
    yield [Change("second", rng.choice([-20, -2]), "Gold")]
    yield [Change("booking", 0, None)]
    yield [Change("second", 0, None)]


def expected(log):
    """Reference implementation using only the observed prefix and integer event minutes."""
    latest = {}
    for change in log:
        version = latest[change.source][1] + 1 if change.source in latest else 1
        latest[change.source] = (change, version)
    candidates = [
        (row, version)
        for row, version in latest.values()
        if row.room and row.topic == "workshop" and -30 <= row.minute < 0
    ]
    path = [("ticket", "entry", 1), ("notice", "board", 1)]
    if not candidates:
        return "unassigned", path
    winner, version = max(candidates, key=lambda entry: entry[0].minute)
    return winner.room, path + [("rooms", winner.source, version)]


def read(memory, cutoff=None):
    (root,) = memory.search(stream="ticket", as_of=cutoff)
    refs = [s.ref for s in memory.trace(root, as_of=cutoff)]
    return root.text, [(r.stream, r.source, r.version) for r in refs]


def trial(rng):
    heads, log, checkpoints = {}, [], []
    with Memory(streams=STREAMS) as memory:
        for phase, changes in enumerate(batches(rng)):
            seen = NOON + timedelta(minutes=phase * 5)
            for change in changes:
                log.append(change)
                key = change.source
                at = NOON + timedelta(minutes=change.minute)
                if change.room is None:
                    memory.delete(heads[key], observed_at=seen)
                elif key in heads:
                    heads[key] = memory.update(
                        heads[key], text=change.room, at=at, observed_at=seen
                    )
                else:
                    heads[key] = memory.add(
                        change.room,
                        source=key,
                        stream="rooms",
                        topic=change.topic,
                        at=at,
                        observed_at=seen,
                    )
            if phase == 0:
                memory.add(
                    stream="notice", source="board", topic="workshop", at=NOON, observed_at=seen
                )
                seen += timedelta(minutes=2)
                memory.add(
                    stream="ticket", source="entry", topic="workshop", at=seen, observed_at=seen
                )
            truth = expected(log)
            checkpoints.append((seen, truth))
            yield "live", PHASES[phase], read(memory) == truth
        # Rewind only after every correction and both tombstones are present.
        for phase, (seen, truth) in enumerate(checkpoints):
            yield "as_of", PHASES[phase], read(memory, seen) == truth


def run(trials=64, seed=7):
    if trials < 1:
        raise ValueError("trials must be positive")
    rng = random.Random(seed)
    scores = {mode: dict.fromkeys(PHASES, 0) for mode in ("live", "as_of")}
    for _ in range(trials):
        for mode, phase, correct in trial(rng):
            scores[mode][phase] += int(correct)
    return scores


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=64)
    parser.add_argument("--seed", type=int, default=7)
    options = parser.parse_args()
    scores = run(options.trials, options.seed)
    print(
        json.dumps(
            {"trials": options.trials, "seed": options.seed, "correct": scores}, indent=2
        )
    )
    if any(n != options.trials for counts in scores.values() for n in counts.values()):
        raise SystemExit(1)
