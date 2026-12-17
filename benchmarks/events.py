"""Locate LoCoMo event descriptions in full conversation histories. See docs/events.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from math import comb
from pathlib import Path

from timem import Change, Memory

SHA256 = "79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4"
LIMIT = 5


def prepare(row):
    """Keep session labels outside the index. A caption belongs to its original turn."""
    chat = row["conversation"]
    keys = sorted(
        (k for k in chat if re.fullmatch(r"session_\d+", k)), key=lambda k: int(k[8:])
    )
    if set(row["event_summary"]) != {"events_" + k for k in keys}:
        raise ValueError("sessions and event annotations do not align")
    docs, captions, sessions, queries = [], {}, {}, []
    for key in keys:
        clock = chat[key + "_date_time"]
        start = datetime.strptime(clock, "%I:%M %p on %d %B, %Y").replace(tzinfo=timezone.utc)
        events = row["event_summary"]["events_" + key]
        if events["date"] != clock.split(" on ")[1] or not chat[key]:
            raise ValueError("missing dialogue or inconsistent event date")
        for i, turn in enumerate(chat[key]):
            at = start + timedelta(microseconds=i)
            source = hashlib.sha256(str(len(docs)).encode()).hexdigest()[:16]
            text = turn["speaker"] + ": " + turn["text"]
            docs.append(Change("chat", source, 1, text=text, at=at, observed_at=at))
            sessions[source] = key
            if turn.get("blip_caption"):
                captions[source] = turn["blip_caption"]
        labels = (
            s.strip() for person, items in events.items() if person != "date" for s in items
        )
        queries.extend((text, key) for text in dict.fromkeys(labels) if text)
    return docs, captions, sessions, queries


def retrieve(docs, queries):
    cutoff = max(d.at for d in docs)
    with Memory() as memory:
        memory.ingest(docs)
        for text in queries:
            story = memory.recall(text, limit=LIMIT, as_of=cutoff)
            yield {r.source for r in story.sources}


def evaluate(rows):
    sizes, hits, returned = Counter(), Counter(), Counter()
    random_hits = 0.0
    for row in rows:
        docs, captions, sessions, queries = prepare(row)
        lengths = Counter(sessions.values())
        sizes.update(
            conversations=1,
            turns=len(docs),
            captions=len(captions),
            sessions=len(lengths),
            queries=len(queries),
        )
        n, k = len(docs), min(LIMIT, len(docs))
        for _, target in queries:
            random_hits += 1 - comb(n - lengths[target], k) / comb(n, k)

        enriched = [
            replace(d, text=d.text + "\n" + captions[d.source]) if d.source in captions else d
            for d in docs
        ]
        for mode, corpus in (("text", docs), ("with_captions", enriched)):
            results = list(retrieve(corpus, [q for q, _ in queries]))
            if len(results) != len(queries):
                raise ValueError("missing predictions")
            for (_, target), sources in zip(queries, results):
                if len(sources) > LIMIT or not sources <= sessions.keys():
                    raise ValueError("invalid turn selection")
                selected = {sessions[source] for source in sources}
                hits[mode] += int(target in selected)
                returned[mode] += len(selected)

    count = sizes["queries"]
    return {
        "counts": dict(sizes),
        "turn_limit": LIMIT,
        "random_hit_rate": round(random_hits / count, 6),
        **{
            mode: {
                "hits": hits[mode],
                "returned_sessions": returned[mode],
                "hit_rate": round(hits[mode] / count, 6),
                "session_precision": round(hits[mode] / total, 6) if total else None,
            }
            for mode, total in returned.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    data = parser.parse_args().file.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit(f"Expected LoCoMo SHA-256 {SHA256}")
    report = evaluate(json.loads(data))
    if report["counts"] != dict(
        conversations=10, sessions=272, turns=5882, captions=1226, queries=666
    ):
        raise SystemExit("unexpected event benchmark denominators")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
