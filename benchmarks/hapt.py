"""Recover short movement episodes and replay delayed sensor data. See docs/hapt.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zipfile import ZipFile

from timem import Change, Finding, Memory, Stream
from timem.media import motion

SHA256 = "4ac4ae064227c07045a99551876b54d204837e995e298b6488559e209b3deb09"
HZ = 50
WIDTH = 25  # samples in half a second
STEP = timedelta(seconds=WIDTH / HZ)
EPOCH = datetime(2000, 1, 1, tzinfo=timezone.utc)
ACC_STD = 0.025  # g
GYRO_RMS = 0.15  # radians per second
MAX_BURST = 8 * HZ
QUIET = 2 * HZ


def windows(raw):
    samples = [tuple(map(float, line.split())) for line in raw.splitlines()]
    data = motion({"xyz": samples, "hz": HZ, "window": WIDTH / HZ})
    return len(samples), data["windows"]


def detect(event, ctx):
    """A gyroscope report can consult the just-completed acceleration interval."""
    previous = ctx.history("acc", limit=1)
    active = event.data["rms"] >= GYRO_RMS or (previous and float(previous[0].text) >= ACC_STD)
    state = "moving" if active else "quiet"
    return Finding(state, topic=state)


def page(sensor, path, values, n, late=None):
    for i, value in enumerate(values):
        start = i * WIDTH
        stop = min(start + WIDTH, n)
        edge = EPOCH + (i + 1) * STEP
        uri = f"{path}#L{start + 1}-L{stop}"
        if sensor == "gyro":
            yield Change(
                sensor, str(start), 1, at=edge, observed_at=edge, uri=uri, data={"rms": value}
            )
        else:
            yield Change(
                sensor,
                str(start),
                1,
                at=edge - STEP,
                end=EPOCH + timedelta(seconds=(stop - 1) / HZ),
                observed_at=late,
                uri=uri,
                text=str(value),
            )


def runs(flags, n):
    """Independent interval reference. Bridge at most one inactive bin."""
    bursts = []
    for i, active in enumerate(flags):
        if active:
            start = i * WIDTH
            stop = min(n, start + WIDTH)
            if bursts and start - bursts[-1][1] <= WIDTH:
                bursts[-1] = (bursts[-1][0], stop)
            else:
                bursts.append((start, stop))
    return bursts


def timeline(m, n, cutoff, *, trace_paths=None):
    episodes = m.timeline(stream="gyro", topic="moving", gap=2 * STEP, limit=1000, as_of=cutoff)
    result = []
    for ep in episodes:
        # Reports are emitted on the closing edge of each bin.
        start = ((ep.at - EPOCH) // STEP - 1) * WIDTH
        stop = min(n, ((ep.end - EPOCH) // STEP) * WIDTH)
        result.append((start, stop))
        if trace_paths:
            trace = m.trace(ep.segments[0], as_of=cutoff)
            lines = f"#L{start + 1}-L{min(start + WIDTH, n)}"
            actual = [(s.ref.stream, m.get(s.ref, as_of=cutoff).uri) for s in trace]
            if actual != [(k, path + lines) for k, path in trace_paths.items()]:
                raise ValueError("incorrect onset evidence")
    return result


def replay(n, acc, gyro, acc_path, gyro_path):
    before = EPOCH + len(gyro) * STEP
    after = before + STEP
    detector = Stream("gyro", processor=detect, read=("acc",), lookback=STEP, limit=1)
    with Memory(streams=[detector]) as m:
        m.ingest(page("gyro", gyro_path, gyro, n))
        initial = timeline(m, n, before)
        m.ingest(page("acc", acc_path, acc, n, after))
        historical = timeline(m, n, before)
        fused = timeline(m, n, after, trace_paths={"gyro": gyro_path, "acc": acc_path})
    a = [x >= ACC_STD for x in acc]
    g = [x >= GYRO_RMS for x in gyro]
    if initial != historical or initial != runs(g, n):
        raise ValueError("pre-arrival history changed")
    if fused != runs([x or y for x, y in zip(a, g)], n):
        raise ValueError("late fusion differs from the standalone reference")
    return {"acc": runs(a, n), "gyro": initial, "fused": fused}


def isolated(events, n, quiet=QUIET):
    """A tentative posture change is a short burst between two periods of rest."""
    result = []
    for i, (start, stop) in enumerate(events):
        left = events[i - 1][1] if i else 0
        right = events[i + 1][0] if i + 1 < len(events) else n
        if stop - start <= MAX_BURST and start - left >= quiet and right - stop >= quiet:
            result.append((start, stop))
    return result


def match(predicted, gold):
    """Maximum one-to-one matches at IoU >= 0.5 for ordered disjoint intervals."""
    i = j = hits = 0
    while i < len(predicted) and j < len(gold):
        a, b = predicted[i]
        c, d = gold[j]
        intersection = min(b, d) - max(a, c)
        if 2 * intersection >= max(b, d) - min(a, c):
            hits += 1
            i += 1
            j += 1
        elif b < d:
            i += 1
        else:
            j += 1
    return hits


def rates(counts):
    hits, guessed, targets = counts["hits"], counts["predicted"], counts["targets"]
    return {
        **counts,
        "precision": round(hits / guessed, 4) if guessed else None,
        "recall": round(hits / targets, 4) if targets else None,
        "f1": round(2 * hits / (guessed + targets), 4) if guessed + targets else None,
    }


def evaluate(results, annotations):
    """Annotations are available only to the scorer."""
    labels = [tuple(map(int, row.split())) for row in annotations.splitlines()]
    scores = {method: Counter() for method in ("acc", "gyro", "fused", "fused_no_rest")}
    for key, (n, predictions) in results.items():
        gold = sorted(
            (a - 1, b) for exp, user, k, a, b in labels if (exp, user) == key and 7 <= k <= 12
        )
        if any(a < 0 or a >= b or b > n for a, b in gold) or any(
            y[0] < x[1] for x, y in zip(gold, gold[1:])
        ):
            raise ValueError("invalid transition intervals")
        for method, predicted in predictions.items():
            scores[method].update(
                hits=match(predicted, gold), predicted=len(predicted), targets=len(gold)
            )
    return {k: rates(v) for k, v in scores.items()}


def run(path, split):
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise ValueError(f"expected UCI HAPT archive with SHA-256 {SHA256}")
    with ZipFile(path) as archive:
        subjects = set(
            map(int, archive.read(f"{split.title()}/subject_id_{split}.txt").split())
        )
        results = {}
        checks = Counter()
        for acc_path in sorted(archive.namelist()):
            item = re.fullmatch(r"RawData/acc_exp(\d+)_user(\d+)\.txt", acc_path)
            if not item:
                continue
            trial, user = map(int, item.groups())
            if user not in subjects:
                continue
            gyro_path = acc_path.replace("/acc_", "/gyro_")
            n, a = windows(archive.read(acc_path))
            length, g = windows(archive.read(gyro_path))
            if length != n or len(a) != len(g):
                raise ValueError("sensor lengths differ")
            events = replay(
                n, [x["std"] for x in a], [x["rms"] for x in g], acc_path, gyro_path
            )
            checks.update(
                trials=1,
                samples=n,
                windows=len(g),
                changed=int(events["gyro"] != events["fused"]),
                traced=len(events["fused"]),
            )
            predictions = {k: isolated(v, n) for k, v in events.items()}
            predictions["fused_no_rest"] = isolated(events["fused"], n, quiet=0)
            results[trial, user] = n, predictions
        return {
            "split": split,
            "subjects": len(subjects),
            "checks": checks,
            "transitions": evaluate(results, archive.read("RawData/labels.txt")),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--split", choices=("train", "test"), default="test")
    args = parser.parse_args()
    print(json.dumps(run(args.archive, args.split), indent=2))
