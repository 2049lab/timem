"""Descriptive message and transcript statistics from caller-labelled samples.

No inference of speaker identity. The caller controls tokenization, calendar
boundaries and provenance. Only supported terms and aggregate counts leave here.
"""

import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional

_MIN_OWNER_HITS = 10
_MIN_PEER_HITS = 3
_MIN_CHATS = 2
_MIN_SEGMENTS = 10
_MIN_RECORDINGS = 2


def _validate_owner(flag: bool) -> None:
    if not isinstance(flag, bool):
        raise TypeError("Expected a boolean owner flag")


@dataclass
class _Stratum:
    owner_messages: int = 0
    peer_messages: int = 0
    owner: Counter[str] = field(default_factory=Counter)
    peer: Counter[str] = field(default_factory=Counter)


_Groups = dict[tuple[str, str], _Stratum]


def _coverage(groups: _Groups) -> dict:
    owner = sum(g.owner_messages for g in groups.values())
    return dict(
        owner_messages=owner,
        peer_messages=sum(g.peer_messages for g in groups.values()),
        chats=len({chat for chat, _ in groups}),
        strata=len(groups),
        weight=owner,
    )


def _largest(sizes: Counter[str]) -> Optional[str]:
    return min(sizes, key=lambda key: (-sizes[key], key), default=None)


@dataclass
class _Term:
    owner_hits: int = 0
    peer_hits: int = 0
    weighted_peer_hits: float = 0.0
    owner_chats: set[str] = field(default_factory=set)
    peer_chats: set[str] = field(default_factory=set)
    owner_months: set[str] = field(default_factory=set)
    peer_months: set[str] = field(default_factory=set)
    remaining_owner: int = 0
    remaining_peer: int = 0
    remaining_weighted_peer: float = 0.0

    def describe(self, term: str, coverage: dict) -> dict:
        owner_rate = self.owner_hits / coverage["owner_messages"]
        peer_rate = self.peer_hits / coverage["peer_messages"]
        sensitivity = None
        if self.remaining_owner >= _MIN_OWNER_HITS and self.remaining_peer >= _MIN_PEER_HITS:
            sensitivity = self.remaining_owner / self.remaining_weighted_peer
        return dict(
            term=term,
            owner_hits=self.owner_hits,
            peer_hits=self.peer_hits,
            owner_chats=len(self.owner_chats),
            peer_chats=len(self.peer_chats),
            owner_months=len(self.owner_months),
            peer_months=len(self.peer_months),
            raw_owner_rate=owner_rate,
            raw_peer_rate=peer_rate,
            raw_ratio=owner_rate / peer_rate,
            matched_owner_rate=owner_rate,
            matched_peer_rate=self.weighted_peer_hits / coverage["weight"],
            matched_ratio=self.owner_hits / self.weighted_peer_hits,
            without_largest_chat_owner_hits=self.remaining_owner,
            without_largest_chat_peer_hits=self.remaining_peer,
            without_largest_chat_ratio=sensitivity,
        )


def _incidence(groups: _Groups, largest: Optional[str]) -> dict[str, _Term]:
    # Bound the support sets to candidates with enough owner mentions.
    counts: Counter[str] = Counter()
    for group in groups.values():
        counts.update(group.owner)
    terms = {word: _Term(n) for word, n in counts.items() if n >= _MIN_OWNER_HITS}
    for (chat, month), group in sorted(groups.items()):
        for word in terms.keys() & group.owner.keys():
            term = terms[word]
            term.owner_chats.add(chat)
            term.owner_months.add(month)
            if chat != largest:
                term.remaining_owner += group.owner[word]
        for word in terms.keys() & group.peer.keys():
            term = terms[word]
            hits = group.peer[word]
            weighted = hits * group.owner_messages / group.peer_messages
            term.peer_hits += hits
            term.weighted_peer_hits += weighted
            term.peer_chats.add(chat)
            term.peer_months.add(month)
            if chat != largest:
                term.remaining_peer += hits
                term.remaining_weighted_peer += weighted
    return terms


def contrast(
    samples: Iterable[tuple[str, str, bool, Iterable[str]]],
    *,
    min_per_side: int = 10,
    limit: int = 40,
) -> dict:
    """Compare term incidence per message within a chat and local calendar month.

    Input is (chat, YYYY-MM, is_owner, normalized tokens). Empty token sets
    still count as messages. Both ratios use the same eligible chat-months.
    The raw ratio pools each side separately. The matched ratio gives peer
    rates the owner's message distribution. Removing the largest chat by
    owner volume tests dependence on that chat. Ties use the first sorted ID.

    Show terms with at least ten owner hits in two chats and three peer hits.
    The sensitivity ratio also needs ten and three remaining hits respectively.
    Rates are proportions. Ratios are descriptive, with no significance test.
    """
    if min_per_side < 1 or limit < 0:
        raise ValueError("min_per_side must be positive and limit must be nonnegative")
    groups: _Groups = defaultdict(_Stratum)
    for chat, month, is_owner, tokens in samples:
        _validate_owner(is_owner)
        group = groups[chat, month]
        words = {token for token in tokens if token}
        if is_owner:
            group.owner_messages += 1
            group.owner.update(words)
        else:
            group.peer_messages += 1
            group.peer.update(words)

    matched = {
        key: g
        for key, g in groups.items()
        if min(g.owner_messages, g.peer_messages) >= min_per_side
    }
    coverage = _coverage(matched)
    sizes: Counter[str] = Counter()
    for (chat, _), group in matched.items():
        sizes[chat] += group.owner_messages
    largest = _largest(sizes)
    remainder = {key: g for key, g in matched.items() if key[0] != largest}
    rows = [
        term.describe(word, coverage)
        for word, term in _incidence(matched, largest).items()
        if len(term.owner_chats) >= _MIN_CHATS and term.peer_hits >= _MIN_PEER_HITS
    ]
    rows.sort(key=lambda row: (-row["matched_ratio"], -row["owner_hits"], row["term"]))
    return dict(
        raw=_coverage(groups),
        matched=coverage,
        without_largest_chat=_coverage(remainder),
        terms=rows[:limit],
    )


def _han_count(text: str) -> Optional[int]:
    count = 0
    for char in text:
        if char.isspace() or unicodedata.category(char).startswith("P"):
            continue
        name = unicodedata.name(char, "")
        if char != "〇" and not name.startswith(
            ("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-")
        ):
            return None
        count += 1
    return count


def _percentile(rates: list[float], percent: int) -> float:
    index, fraction = divmod((len(rates) - 1) * percent, 100)
    return rates[index] + (rates[index + 1] - rates[index]) * fraction / 100


_Segment = tuple[str, int, int]  # recording, duration in ms, Han count


def _summary(segments: list[_Segment]) -> dict:
    chars = sum(n for _, _, n in segments)
    duration = sum(ms for _, ms, _ in segments)
    recordings = len({key for key, _, _ in segments})
    supported = len(segments) >= _MIN_SEGMENTS and recordings >= _MIN_RECORDINGS
    rates = sorted(n * 60_000 / ms for _, ms, n in segments) if supported else []
    return dict(
        segments=len(segments),
        recordings=recordings,
        han_chars=chars,
        seconds=duration / 1000,
        chars_per_minute=chars * 60_000 / duration if supported else None,
        **{f"p{p}": _percentile(rates, p) if supported else None for p in (10, 25, 50, 75, 90)},
    )


def speech_rate(samples: Iterable[tuple[str, int, int, str, bool]]) -> dict:
    """Estimate transcript Han characters per minute, including pauses within turns.

    Supply all (recording, absolute start_ms, end_ms, text, confirmed_final_owner)
    intervals, including other speakers and provisional turns as overlap blockers.
    Each exclusion is counted once. Intervals are half-open. Accepted segments
    contain only Han, whitespace and punctuation and last 2–20 seconds inclusive.
    The pooled rate uses total duration. Percentiles interpolate individual
    segment rates. Each estimate requires ten segments from two recordings.
    Sensitivity checks drop the longest recording by accepted duration or
    restrict duration to 5–15 seconds.
    """
    excluded = dict(
        unconfirmed=0, invalid_interval=0, overlap=0, duration=0, mixed_text=0, empty=0
    )
    intervals = []
    total = 0
    for recording, start, end, text, owner in samples:
        _validate_owner(owner)
        total += 1
        if not owner:
            excluded["unconfirmed"] += 1
        if start < 0 or end <= start:
            if owner:
                excluded["invalid_interval"] += 1
            continue
        intervals.append((start, end, recording, text if owner else None))

    intervals.sort(key=lambda interval: interval[0])
    accepted: list[_Segment] = []
    durations: Counter[str] = Counter()
    latest_end = 0
    for i, (start, end, recording, text) in enumerate(intervals):
        # A long earlier turn can contain several non-adjacent shorter ones.
        overlap = start < latest_end or (i + 1 < len(intervals) and intervals[i + 1][0] < end)
        latest_end = max(end, latest_end)
        if text is None:
            continue
        duration = end - start
        if overlap:
            excluded["overlap"] += 1
        elif not 2000 <= duration <= 20_000:
            excluded["duration"] += 1
        else:
            count = _han_count(text)
            if count is None:
                excluded["mixed_text"] += 1
            elif not count:
                excluded["empty"] += 1
            else:
                durations[recording] += duration
                accepted.append((recording, duration, count))

    largest = _largest(durations)
    return dict(
        input_segments=total,
        owner_segments=total - excluded["unconfirmed"],
        excluded=excluded,
        accepted=_summary(accepted),
        without_largest_recording=_summary([row for row in accepted if row[0] != largest]),
        duration_5_15s=_summary([row for row in accepted if 5000 <= row[1] <= 15_000]),
    )
