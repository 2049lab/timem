# /// script
# requires-python = ">=3.9"
# dependencies = ["timem-core>=0.9.0.dev0,<0.10"]
# ///
"""Which database did Atlas choose? Run with --export to share just the settings."""

import argparse
import json
from pathlib import Path

from timem import Memory, RetrievalPipeline, Stream

MESSAGES = [
    "拍板：Atlas 使用 SQLite。",
    "拍板：Atlas 改用 PostgreSQL。",
    "建议：Atlas 可以尝试 MySQL。",
]
PROJECT = Stream("project", "chat", rules=(("拍板：", "decision"), ("建议：", "open")))
RECENT = RetrievalPipeline(ranking="recent")
DECISIONS = RetrievalPipeline(ranking="recent", prefer_stages=("decision",))


def populate(memory):
    for day, message in enumerate(MESSAGES, 1):
        at = f"2025-01-{day:02d}T12:00:00Z"
        memory.add([message], stream="project", source=str(day), at=at, observed_at=at)


def show(label, memory, **options):
    (hit,) = memory.search("Atlas", limit=1, **options)
    point = hit.points[0]
    print(f"{label}  [{point.stage}] {point.text}")
    return hit.ref.source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", action="store_true", help="print the settings as JSON")
    parser.add_argument("--config", type=Path, help="try your settings on the same messages")
    args = parser.parse_args()
    memory = (
        Memory.from_config(args.config.read_text(encoding="utf-8"))
        if args.config
        else Memory(streams=[PROJECT], pipeline=DECISIONS)
    )
    with memory as m:
        if args.export:
            print(json.dumps(m.to_config(), ensure_ascii=False, indent=2))
            return
        with Memory(streams=[Stream("project", "chat")]) as plain:
            populate(plain)
            baseline = show("Recent", plain, pipeline=RECENT)
        populate(m)
        tagged = show("With rules", m, pipeline=RECENT)
        selected = show("With ranking", m)
        earlier = show("On Jan 1", m, as_of="2025-01-01T23:00:00Z")
        if not args.config:
            assert (baseline, tagged, selected, earlier) == ("3", "3", "2", "1")
            assert not m.search("Orion")


if __name__ == "__main__":
    main()
