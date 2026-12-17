"""Online grouping of interleaved IRC messages. See docs/dialogue.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

from timem import Memory

FILE = "2005-07-06_14"
DIGESTS = {
    "ascii": "5b1250607a64c9cee51eff265391a687bb3c08d2dd3507d5732eeedd42c530b6",
    "annotation": "51c990bee44f611314ce6254d333d3acb4ab23bcadaa9c30a96d3dc1e534bd9a",
}
PREFIXES = (40, 80, 120)


class Turn(NamedTuple):
    line: int
    at: datetime
    speaker: str
    text: str


def read(directory: Path, kind: str):
    data = (directory / f"{FILE}.{kind}.txt").read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGESTS[kind]:
        raise ValueError(f"unexpected {kind} corpus SHA-256")
    return data.decode("ascii").splitlines()


def turns(lines):
    """The first 1,000 lines are unlabelled context. Use only timestamped dialogue."""
    aliases = {}
    ties = defaultdict(int)
    for i, line in enumerate(lines):
        if i < 1000:
            continue
        match = re.fullmatch(r"\[(\d\d):(\d\d)\] <([^>]+)> (.+)", line)
        if not match:
            continue
        hour, minute, nick, body = match.groups()
        clock = datetime(2005, 7, 6, int(hour), int(minute), tzinfo=timezone.utc)
        at = clock + timedelta(microseconds=ties[clock])
        ties[clock] += 1
        name = nick.casefold()
        speaker = aliases.setdefault(name, "u" + hashlib.sha256(name.encode()).hexdigest()[:10])
        # Replace mentions of speakers seen so far, without scanning ahead.
        names = "|".join(map(re.escape, sorted(aliases, key=len, reverse=True)))
        text = re.sub(
            rf"(?<!\w)({names})(?!\w)",
            lambda m: aliases[m[1].casefold()],
            body,
            flags=re.I,
        )
        yield Turn(i, at, speaker, text)


def components(lines, edges):
    """Project connected components onto scored turns, ignoring later links."""
    parent = {}

    def root(node):
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    last = max(lines)
    for a, b in edges:
        if max(a, b) <= last:
            parent[root(a)] = root(b)
    groups = defaultdict(set)
    for line in lines:
        groups[root(line)].add(line)
    return list(groups.values())


def score(gold, predicted):
    def pairs(groups):
        return {p for g in groups for p in combinations(sorted(g), 2)}

    target = pairs(gold)
    actual = pairs(predicted)
    hits = len(target & actual)
    return {
        "groups": len(predicted),
        "hits": hits,
        "extra": len(actual) - hits,
        "precision": round(hits / len(actual), 6) if actual else None,
        "recall": round(hits / len(target), 6) if target else None,
        "f1": round(2 * hits / (len(target) + len(actual)), 6) if target or actual else None,
    }


def evaluate(memory, rows, edges, prefixes=PREFIXES):
    results = {}
    lookup = {}
    speakers = defaultdict(set)
    windows = []
    previous = None
    for n, row in enumerate(rows, 1):
        source = hashlib.sha256(f"irc/{n}".encode()).hexdigest()[:16]
        ref = memory.add(
            f"{row.speaker}: {row.text}",
            stream="chat",
            source=source,
            at=row.at,
            observed_at=row.at,
        )
        lookup[ref] = row.line
        speakers[row.speaker].add(row.line)
        minute = row.at.replace(microsecond=0)
        if previous is None or minute - previous > timedelta(minutes=1):
            windows.append(set())
        windows[-1].add(row.line)
        previous = minute
        if n not in prefixes:
            continue

        gold = components(set(lookup.values()), edges)
        scope = {"as_of": row.at, "limit": n}
        episodes = [{lookup[s.ref] for s in ep.segments} for ep in memory.timeline(**scope)]
        stories = [{lookup[r] for r in story.sources} for story in memory.memories(**scope)]
        for groups in (episodes, stories):
            if set().union(*groups) != set(lookup.values()) or sum(map(len, groups)) != n:
                raise ValueError("expected one group membership per turn")
        results[n] = {
            "gold_groups": len(gold),
            "gold_pairs": sum(len(g) * (len(g) - 1) // 2 for g in gold),
            "gap": score(gold, windows),
            "speaker": score(gold, speakers.values()),
            "episodes": score(gold, episodes),
            "memories": score(gold, stories),
        }
        if n == prefixes[-1]:
            break
    if tuple(results) != prefixes:
        raise ValueError("incomplete IRC sample")
    return results


def remaining_turns(rows, edges, skip):
    """Start a fresh journal and drop links across the evaluation boundary."""
    remaining = list(rows)[skip:]
    if not remaining:
        raise ValueError("empty IRC sample")
    first = remaining[0].line
    return remaining, [(a, b) for a, b in edges if min(a, b) >= first]


def run(directory, model=None, *, remaining=False):
    directory = Path(directory)
    rows = turns(read(directory, "ascii"))
    edges = [tuple(map(int, line.split()[:2])) for line in read(directory, "annotation")]
    prefixes, expected = PREFIXES, [240, 884, 1186]
    if remaining:
        rows, edges = remaining_turns(rows, edges, PREFIXES[-1])
        prefixes, expected = (271,), [2568]
    options = {} if model is None else {"model": model}
    with Memory(**options) as memory:
        results = evaluate(memory, rows, edges, prefixes)
    if [r["gold_pairs"] for r in results.values()] != expected:
        raise ValueError("unexpected pair counts")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--mlx", type=Path, help="path to a local MLX model")
    parser.add_argument(
        "--remaining", action="store_true", help="use the disjoint final 271 messages"
    )
    args = parser.parse_args()
    model = None
    if args.mlx:
        from timem import Model

        model = Model.mlx(args.mlx)
    print(json.dumps(run(args.directory, model, remaining=args.remaining), indent=2))


if __name__ == "__main__":
    main()
