"""Retrieve COCO photos using independent human descriptions. See docs/visual.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from timem import Memory

BUCKET = "https://s3.amazonaws.com/images.cocodataset.org/"
ANNOTATIONS = "captions_val2017.json"
ANNOTATION_SHA = "afe3b30e403dd7f228e2373023abbd60042a6e10ec6874d3652df034d289ebb9"
IMAGE_SHA = "f1eb6ad35fdfe9a69a339d812b4fc12480be26ef9271eb094c4d817c297ce5f7"
SIZE = 48


def download_annotations():
    # Fetch the validation captions member alone from the pinned train/val ZIP.
    request = urllib.request.Request(
        BUCKET + "annotations/annotations_trainval2017.zip",
        headers={"Range": "bytes=178103194-178908989"},
    )
    with urllib.request.urlopen(request, timeout=60) as reply:
        if reply.status != 206:
            raise ValueError("expected a byte range from the COCO archive")
        chunk = reply.read()
    name, extra = struct.unpack_from("<HH", chunk, 26)
    if chunk[30 : 30 + name] != b"annotations/captions_val2017.json":
        raise ValueError("unexpected COCO ZIP member")
    return zlib.decompress(chunk[30 + name + extra :], wbits=-15)


def sample(metadata):
    rows = sorted(
        metadata["images"], key=lambda r: hashlib.sha256(r["file_name"].encode()).digest()
    )[:SIZE]
    selected = {row["id"]: [] for row in rows}
    for annotation in sorted(metadata["annotations"], key=lambda a: a["id"]):
        if annotation["image_id"] in selected:
            selected[annotation["image_id"]].append(annotation["caption"].strip())
    groups = list(selected.values())
    if len(groups) != SIZE or any(len(g) != 5 or not all(g) for g in groups):
        raise ValueError("expected five human captions per photo")
    reference = [g[0] for g in groups]
    queries = [(i, text) for i, g in enumerate(groups) for text in g[1:]]
    if {s.casefold() for s in reference} & {q.casefold() for _, q in queries}:
        raise ValueError("a query was also used as a reference caption")
    return [r["file_name"] for r in rows], reference, queries


def load(directory, download=False):
    directory = Path(directory)
    path = directory / ANNOTATIONS
    if download and not path.exists():
        directory.mkdir(parents=True, exist_ok=True)
        path.write_bytes(download_annotations())
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != ANNOTATION_SHA:
        raise ValueError("unexpected caption file SHA-256")
    names, reference, queries = sample(json.loads(payload))

    def fetch(name):
        image = directory / name
        if download and not image.exists():
            with urllib.request.urlopen(BUCKET + "val2017/" + name, timeout=60) as reply:
                image.write_bytes(reply.read())
        return image.read_bytes()

    with ThreadPoolExecutor(max_workers=4) as pool:
        pictures = list(pool.map(fetch, names))
    digests = b"".join(hashlib.sha256(p).digest() for p in pictures)
    if hashlib.sha256(digests).hexdigest() != IMAGE_SHA:
        raise ValueError("unexpected JPEG collection SHA-256")
    return pictures, reference, queries


def index(memory, pictures, *, reference=None, generate=False):
    """Only the human reference arm receives any annotation text."""
    if generate and reference is not None:
        raise ValueError("cannot combine generated and supplied captions")
    refs = []
    captions = 0
    for i, raw in enumerate(pictures):
        at = datetime(2000, 1, 1, tzinfo=timezone.utc) + timedelta(days=i)
        ref = memory.add(
            stream="image",
            source=str(i),
            content=raw,
            at=at,
            observed_at=at,
            data={"caption": reference[i]} if reference is not None else {},
            want=("caption",) if generate or reference is not None else (),
        )
        data = memory.get(ref).data
        if not generate and reference is None and "visual" not in data:
            raise ValueError("JPEG measurements unavailable, install Pillow")
        captions += bool(data.get("caption"))
        refs.append(ref)
    return refs, captions


def score(memory, refs, queries):
    result = {"queries": len(queries)}
    for k in (1, 5):
        hits = empty = 0
        for target, question in queries:
            # Stories are chronological. Each budget needs a separate request.
            found = memory.recall(question, limit=k).sources
            if len(found) > k:
                raise ValueError("source budget exceeded")
            hits += refs[target] in found
            empty += not found
        result[f"empty@{k}"] = empty
        result[f"hits@{k}"] = hits
        result[f"r@{k}"] = round(hits / len(queries), 6)
    return result


def run(directory, model=None, *, download=False):
    pictures, reference, queries = load(directory, download)
    report = {"photos": len(pictures)}
    for method in ("no_caption", "human", "vlm"):
        generate = method == "vlm"
        if generate and model is None:
            continue
        with Memory(recognizers={"caption": model.caption} if generate else {}) as memory:
            refs, count = index(
                memory,
                pictures,
                reference=reference if method == "human" else None,
                generate=generate,
            )
            words = sum(len(memory.get(r).data.get("caption", "").split()) for r in refs)
            report[method] = {
                "captions": count,
                "mean_caption_words": round(words / count, 1) if count else None,
                **score(memory, refs, queries),
            }
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--download", action="store_true", help="fetch missing COCO files")
    cli.add_argument("--mlx", type=Path, help="also run the local MLX vision model")
    args = cli.parse_args()
    model = None
    if args.mlx:
        from timem import Model

        model = Model.mlx(args.mlx)
    print(json.dumps(run(args.directory, model, download=args.download), indent=2))
