"""Retrieve evidence on pinned LongMemEval-S and LoCoMo files. See docs/public.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from functools import partial
from importlib.metadata import version
from pathlib import Path

import timem
from timem import Change, Memory

LME = "d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442"
LOCOMO = "79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4"
# (eligible questions, unique evidence per question summed), dev then holdout
EXPECTED = {
    "lme-both": ((238, 468), (232, 422)),
    "lme-user": ((216, 419), (203, 375)),
    "locomo-session": ((760, 1027), (776, 1086)),
    "locomo-turn": ((760, 1106), (775, 1253)),
}


def load(path, mode):
    payload = path.read_bytes()
    digest = LME if mode.startswith("lme") else LOCOMO
    if hashlib.sha256(payload).hexdigest() != digest:
        raise ValueError(f"wrong file for {mode}, expected SHA-256 {digest}")
    return json.loads(payload)


def longmemeval(row, both):
    """One isolated corpus per question. Original IDs can disclose relevance."""
    gold = set(row["answer_session_ids"])
    ids = row["haystack_session_ids"]
    if sorted(gold) != sorted(i for i in ids if "answer" in i):
        raise ValueError("inconsistent answer session IDs")
    docs, targets = [], set()
    for i, turns in enumerate(row["haystack_sessions"]):
        source = f"{i:05d}"
        at = datetime.strptime(row["haystack_dates"][i], "%Y/%m/%d (%a) %H:%M")
        at = at.replace(tzinfo=timezone.utc)
        visible = [t for t in turns if both or t["role"] == "user"]
        text = " ".join(t["content"] for t in visible)
        docs.append(Change("notes", source, 1, text=text, at=at, observed_at=at))
        if ids[i] in gold and (both or any(t.get("has_answer") for t in visible)):
            targets.add(source)
    return docs, [(row["question_type"], row["question"], targets)] if targets else []


def evidence(cells, sessions):
    for cell in cells:
        for part in re.split(r"[;\s]+", cell):
            if re.fullmatch(r"D:?\d+:\d+", part):
                ref = part.replace("D:", "D")
                yield ref.split(":")[0] if sessions else ref


def locomo(row, sessions):
    """One isolated corpus per conversation, with one document per session or turn."""
    chat = row["conversation"]
    docs, questions = [], []
    for n in sorted(int(k[8:]) for k in chat if re.fullmatch("session_[0-9]+", k)):
        key = f"session_{n}"
        start = datetime.strptime(chat[key + "_date_time"], "%I:%M %p on %d %B, %Y")
        start = start.replace(tzinfo=timezone.utc)
        lines = [t["speaker"] + ": " + t["text"] for t in chat[key]]
        if sessions:
            docs.append(
                Change("chat", f"D{n}", 1, text="\n".join(lines), at=start, observed_at=start)
            )
        else:
            for j, line in enumerate(lines):
                at = start + timedelta(microseconds=j)
                docs.append(
                    Change("chat", chat[key][j]["dia_id"], 1, text=line, at=at, observed_at=at)
                )
    ids = {d.source for d in docs}
    if len(ids) != len(docs):
        raise ValueError("duplicate conversation source")
    for q in row["qa"]:
        if q["category"] == 5:
            continue
        targets = ids.intersection(evidence(q["evidence"], sessions))
        if targets:
            questions.append((str(q["category"]), q["question"], targets))
    return docs, questions


def batches(rows, mode, split, shard):
    index, count = shard
    eligible = 0
    for i, row in enumerate(rows):
        if mode.startswith("lme"):
            qid = row["question_id"]
            if "_abs" in qid:
                continue
            dev = hashlib.sha256(qid.encode()).digest()[0] % 2 == 0
        else:
            dev = i < 5
        if split != "all" and (split == "dev") != dev:
            continue
        if mode.startswith("lme"):
            docs, queries = longmemeval(row, mode == "lme-both")
        else:
            docs, queries = locomo(row, mode == "locomo-session")
        if queries:
            if eligible % count == index:
                yield docs, queries
            eligible += 1


def tokens(text):
    return re.findall(r"\w+", text.casefold())


def bm25(docs, queries, limit):
    import numpy as np
    from rank_bm25 import BM25Okapi

    index = BM25Okapi([tokens(d.text) for d in docs])
    for query in queries:
        order = np.argsort(index.get_scores(tokens(query)))[::-1]
        yield {docs[i].source for i in order[:limit]}


def recall(docs, queries, limit, similarity=None):
    cutoff = max(d.at for d in docs)
    options = {"similarity": similarity} if similarity is not None else {}
    with Memory(**options) as memory:
        memory.ingest(d for d in docs if d.text.strip())
        for query in queries:
            story = memory.recall(query, limit=limit, as_of=cutoff)
            yield {ref.source for ref in story.sources}


def evaluate(batch, *, limit, baseline, similarity=None):
    docs, labels = batch
    queries = [query for _, query, _ in labels]
    results = (
        bm25(docs, queries, limit) if baseline else recall(docs, queries, limit, similarity)
    )
    ids = {d.source for d in docs}
    groups = defaultdict(Counter)
    for predicted, (group, _, gold) in zip(results, labels):
        if not predicted <= ids or len(predicted) > limit:
            raise ValueError("invalid retrieved sources")
        hits = len(predicted & gold)
        groups[group].update(
            questions=1,
            targets=len(gold),
            returned=len(predicted),
            any=int(hits > 0),
            all=int(hits == len(gold)),
            found=hits,
        )
    return groups


def summarize(c):
    return {
        **c,
        "any_rate": round(c["any"] / c["questions"], 6),
        "all_rate": round(c["all"] / c["questions"], 6),
        "micro_recall": round(c["found"] / c["targets"], 6),
    }


def aggregate(parts, mode, split, shard):
    groups = defaultdict(Counter)
    total = Counter()
    for part in parts:
        for group, counts in part.items():
            groups[group].update(counts)
            total.update(counts)
    if not total:
        raise ValueError("empty shard, use fewer shards")
    if shard == (0, 1):
        dev, holdout = EXPECTED[mode]
        expected = {"dev": dev, "holdout": holdout, "all": tuple(map(sum, zip(dev, holdout)))}
        if (total["questions"], total["targets"]) != expected[split]:
            raise ValueError("unexpected question or evidence count")
    return {"total": summarize(total), "groups": {g: summarize(c) for g, c in groups.items()}}


def parse_shard(value):
    i, n = map(int, value.split("/"))
    if not 0 <= i < n:
        raise ValueError("require 0 <= I < N")
    return i, n


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=EXPECTED)
    parser.add_argument("file", type=Path)
    parser.add_argument("--split", choices=("dev", "holdout", "all"), default="dev")
    method = parser.add_mutually_exclusive_group()
    method.add_argument("--model-dir", type=Path, help="local BGE files, see docs/bge.md")
    method.add_argument("--bm25", action="store_true", help="run normalized BM25 only")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--shard", type=parse_shard, default=(0, 1), metavar="I/N")
    args = parser.parse_args()
    if args.workers < 1 or not 1 <= args.limit <= 1000:
        parser.error("workers must be positive and limit must be 1..1000")
    if args.bm25:
        try:
            versions = {p: version(p) for p in ("rank-bm25", "numpy")}
        except ModuleNotFoundError:
            parser.error("install rank-bm25 and numpy for --bm25")
    else:
        source = Path(__file__).resolve().parents[1] / "src" / "timem"
        local = Path(timem.__file__).resolve().parent == source
        versions = {"timem-core": "source checkout" if local else version("timem-core")}
    similarity = None
    if args.model_dir:
        if args.workers != 1:
            parser.error("--model-dir requires one worker")
        try:
            from bge import make_similarity

            similarity = make_similarity(args.model_dir)
            versions.update({p: version(p) for p in ("tokenizers", "numpy", "onnxruntime")})
        except (ImportError, OSError, ValueError) as exc:
            parser.error(str(exc))
    try:
        rows = load(args.file, args.mode)
        cases = batches(rows, args.mode, args.split, args.shard)
        run = partial(evaluate, limit=args.limit, baseline=args.bm25, similarity=similarity)
        if args.workers > 1:
            with multiprocessing.Pool(args.workers) as pool:
                scores = aggregate(pool.imap(run, cases), args.mode, args.split, args.shard)
        else:
            scores = aggregate(map(run, cases), args.mode, args.split, args.shard)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    report = {
        "mode": args.mode,
        "split": args.split,
        "shard": "%d/%d" % args.shard,
        "method": "bm25" if args.bm25 else "timem+bge" if args.model_dir else "timem",
        "limit": args.limit,
        "versions": versions,
        **scores,
    }
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
