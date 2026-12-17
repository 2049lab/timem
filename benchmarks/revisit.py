"""Cross-day grouping of COCO photos and shuffled notes. See docs/revisit.md."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from functools import cache
from pathlib import Path

from timem import Memory, Model

WIDTH = 8
ALBUMS = 6


def order(album):
    return sorted(
        range(WIDTH),
        key=lambda slot: hashlib.sha256(f"revisit-v1/{album}/{slot}".encode()).digest(),
    )


def replay(memory, album, pictures, notes, *, audit=None):
    """Keep identities outside Memory. Both source IDs are assigned by the SDK."""

    def inspect(ref):
        if audit is None:
            return
        # A later write to this episode could replace its last interpretation.
        decision = memory.memories(limit=1)[0].episodes[-1].interpretation
        if decision is not None and decision.evidence.ref == ref:
            audit["interpretations"] += 1
            audit["linked_interpretations"] += decision.previous is not None

    start = datetime(2000, 1, 1, 9, tzinfo=timezone.utc)
    photos = {}
    for i, raw in enumerate(pictures):
        at = start + timedelta(minutes=i)
        ref = memory.add(stream="image", content=raw, want=("caption",), at=at, observed_at=at)
        photos[ref] = i
        inspect(ref)
    texts = {}
    for j, i in enumerate(order(album)):
        at = start + timedelta(days=1, hours=9, minutes=2 * j)
        ref = memory.add(notes[i], stream="notes", at=at, observed_at=at)
        texts[ref] = i
        inspect(ref)
    stories = memory.memories(limit=2 * WIDTH)
    groups = [set(s.sources) for s in stories]
    if (
        any(s.truncated for s in stories)
        or sum(map(len, groups)) != 2 * WIDTH
        or set().union(*groups) != photos.keys() | texts.keys()
    ):
        raise ValueError("expected one story membership per source")
    return photos, texts, groups


def pairs(photos, texts, groups):
    """Count the full cross-product in each story, including transitive links."""
    predicted = set()
    exact = set()
    for group in groups:
        left = {photos[r] for r in group if r in photos}
        right = {texts[r] for r in group if r in texts}
        predicted.update((i, j) for i in left for j in right)
        if left == right and len(left) == 1:
            exact.update(left)
    hits = sum(i == j for i, j in predicted)
    return hits, len(predicted) - hits, len(exact)


def score(results):
    hits, extra, exact = map(sum, zip(*results))
    total = len(results) * WIDTH
    return {
        "tp": hits,
        "fp": extra,
        "fn": total - hits,
        "exact_pairs": exact,
        "precision": round(hits / (hits + extra), 6) if hits + extra else None,
        "recall": round(hits / total, 6),
        "f1": round(2 * hits / (total + hits + extra), 6),
    }


def run(pictures, notes, model, *, rules_only=False, judge_model=None):
    if len(pictures) != ALBUMS * WIDTH or len(notes) != len(pictures):
        raise ValueError("expected six albums of eight photo-note pairs")
    if rules_only and judge_model is not None:
        raise ValueError("a judge requires model grouping")
    methods = {"rules": None}
    if not rules_only:
        methods["model"] = model if judge_model is None else judge_model
    results = {key: [] for key in methods}
    count = 0
    audit = {"interpretations": 0, "linked_interpretations": 0}
    for album in range(ALBUMS):
        span = slice(album * WIDTH, (album + 1) * WIDTH)
        caption = model.caption
        shared = replace(caption, run=cache(caption.run))
        baseline = None
        for key, judge in methods.items():
            with Memory(recognizers={"caption": shared}, model=judge) as memory:
                photos, texts, groups = replay(
                    memory,
                    album,
                    pictures[span],
                    notes[span],
                    audit=audit if key == "model" else None,
                )
                captions = tuple(memory.get(ref).data.get("caption") for ref in photos)
                if baseline is None:
                    baseline = captions
                    count += sum(map(bool, captions))
                elif captions != baseline:
                    raise ValueError("caption mismatch between grouping methods")
                results[key].append(pairs(photos, texts, groups))
    report = {"albums": ALBUMS, "pairs": len(notes), "captions": count}
    report.update({key: score(rows) for key, rows in results.items()})
    if not rules_only:
        report["model"].update(audit)
    return report


if __name__ == "__main__":
    if __package__:
        from .visual import load
    else:
        from visual import load

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--mlx", type=Path, required=True, help="local MLX model directory")
    grouping = cli.add_mutually_exclusive_group()
    grouping.add_argument("--rules-only", action="store_true", help="skip LLM grouping")
    grouping.add_argument("--judge-mlx", type=Path, help="different model for grouping only")
    args = cli.parse_args()
    images, reference, _ = load(args.directory)
    report = run(
        images,
        reference,
        Model.mlx(args.mlx),
        rules_only=args.rules_only,
        judge_model=Model.mlx(args.judge_mlx) if args.judge_mlx else None,
    )
    print(json.dumps(report, indent=2))
