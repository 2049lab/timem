"""A reusable, read-only ranking index for a bounded set of authorized texts."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict
from typing import Iterable, Sequence

from .retrieval import tokens


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def passages(body: str) -> tuple[str, ...]:
    """Keep evidence together inside a paragraph without losing long lines."""
    chunks = []
    lines: list[str] = []
    size = 0
    for line in body.splitlines():
        if not line.strip():
            continue
        if lines and (size + len(line) > 300 or line.lstrip().startswith("#")):
            chunks.append("\n".join(lines))
            lines, size = [], 0
        while len(line) > 360:
            chunks.append(line[:360])
            line = line[315:]
        lines.append(line)
        size += len(line)
    if lines:
        chunks.append("\n".join(lines))
    return tuple(chunks)


def _phrase(name: str, term: str) -> bool:
    if len(name) < 2 or name not in term:
        return False
    return not name.isascii() or bool(
        re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", term)
    )


class TextIndex:
    """Rank by names, rare terms, and the best local passage. Results index the input."""

    def __init__(self, records: Iterable[tuple[Sequence[str], str]]):
        self.names = []
        self.body = []
        self.fragments = []
        self.postings = defaultdict(list)
        self.frequency: Counter[str] = Counter()
        for i, (names, body) in enumerate(records):
            headings = tuple(dict.fromkeys(normalize(s) for s in names if s.strip()))
            self.names.append(headings)
            self.body.append(normalize(body))
            blocks = passages(body)
            self.fragments.append(blocks)
            terms: set[str] = set()
            for j, text in enumerate((" ".join(headings), *blocks)):
                words = tokens(text)
                terms.update(words)
                # Heading hits and passage hits remain distinct. Repeated boilerplate
                # in a long document cannot outweigh a single focused passage.
                norm = 1.0 / (0.77 + 0.23 * len(words) / 100)
                for token in words:
                    self.postings[token].append((i, j, norm))
            self.frequency.update(terms)

    def scores(self, query: str) -> list[float]:
        """Return a score per source. Zero means no literal or lexical match."""
        term = normalize(query)
        size = len(self.names)
        if not term:
            return [1.0] * size
        scores: dict[int, dict[int, float]] = defaultdict(lambda: defaultdict(float))
        weights = {
            token: math.log((size + 1) / (self.frequency[token] + 0.5))
            for token in tokens(term)
            if self.frequency[token]
        }
        cover: dict[int, float] = defaultdict(float)
        for token, weight in weights.items():
            last = -1
            for i, j, norm in self.postings[token]:
                scores[i][j] += weight * norm
                if last != i:
                    cover[i] += weight
                    last = i
        total = sum(weights.values()) or 1.0
        result = []
        for i, names in enumerate(self.names):
            if term in names:
                result.append(12.0 if term == names[0] else 11.0)
                continue
            strength = max((len(n) for n in names if _phrase(n, term)), default=0)
            literal = any(term in n for n in names)
            exact = 1.4 if literal else 0.65 if term in self.body[i] else 0.0
            if strength:
                exact += min(1.1, 0.23 * strength)
            hits = scores[i]
            header = hits.pop(0, 0.0)
            best = max(hits.values(), default=0.0)
            result.append(exact + (0.48 * cover[i] + 0.65 * header + best) / total)
        return result

    def rank(self, query: str, *, similarity: Sequence[float] | None = None) -> list[int]:
        """Optionally combine a host's cosine scores in the same authorized input order."""
        scores = self.scores(query)
        if similarity is not None:
            if len(similarity) != len(scores) or not all(-1 <= v <= 1 for v in similarity):
                raise ValueError("expected one cosine score per input")
            if scores and query.strip():
                peak = max(scores) or 1.0
                floor = max(0.0, min(0.5, sorted(similarity)[(len(scores) - 1) // 2]))
                spread = max(0.15, max(similarity) - floor)
                scores = [
                    s / peak + 0.5 * max(0.0, (v - floor) / spread)
                    for s, v in zip(scores, similarity)
                ]
        return sorted((i for i, s in enumerate(scores) if s), key=lambda i: -scores[i])
