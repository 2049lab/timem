"""Score EgoLife predictions locally. See docs/egolife.md for the JSONL format."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def choice(value):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"[\s*.]*([A-Da-d])[\s*.]*", value)
    return match[1].upper() if match else None


def score(questions, predictions):
    """Count every gold question once. Reject ambiguous joins to the answer key."""
    gold = {}
    for question in questions:
        key = question["ID"]
        if key in gold or question["answer"] not in ("A", "B", "C", "D"):
            raise ValueError("Duplicate question ID or invalid answer key")
        gold[key] = question["answer"]
    if not gold:
        raise ValueError("Empty answer key")

    seen = set()
    correct = invalid = 0
    for row in predictions:
        key = row["id"]
        if key not in gold or key in seen:
            raise ValueError("Unknown or duplicate prediction ID")
        seen.add(key)
        prediction = choice(row.get("prediction"))
        invalid += prediction is None
        correct += prediction == gold[key]
    return {
        "questions": len(gold),
        "correct": correct,
        "missing": len(gold) - len(seen),
        "invalid": invalid,
        "accuracy": correct / len(gold),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("predictions", type=Path)
    args = parser.parse_args()
    path = args.directory / "EgoLifeQA_A1_JAKE.json"
    questions = json.loads(path.read_text(encoding="utf-8"))
    with args.predictions.open(encoding="utf-8") as f:
        print(json.dumps(score(questions, (json.loads(line) for line in f if line.strip()))))
