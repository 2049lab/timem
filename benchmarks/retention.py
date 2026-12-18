"""Measure which greenhouse reports survive a short overview. See docs/retention.md."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from timem import Memory

START = datetime(2024, 1, 1, tzinfo=timezone.utc)
HOURS = 2400


def reports(hours, corrected):
    """Four milestones and three intervening repairs in a long run of routine checks."""
    pin = "ceramic" if corrected else "brass"
    probes = {
        hours // 8: ("What material is the replacement hinge pin?", pin),
        hours // 4: ("What blocked the intake grille?", "sparrow nest"),
        3 * hours // 8: ("What protected the actuator during the hailstorm?", "sailcloth"),
    }
    states = ["open"] * (hours // 2) + ["secured for winter"] * (hours // 2)
    states[0] = "awaiting inspection" if corrected else "awaiting delivery"
    states[hours // 8] = f"fitting a replacement hinge pin made of {pin}"
    states[hours // 4] = "intake grille blocked by a sparrow nest"
    states[3 * hours // 8] = "actuator wrapped in sailcloth during the hailstorm"
    for i in range(21, hours - 3, 168):
        states[i] = "unverified vibration"
    states[-2:] = ["possible frost damage", "possible motor fault"]
    return states, probes


def payload(i, states):
    vent = {"subject": "Orchid house", "name": "vent", "value": states[i]}
    if i >= len(states) - 2 or states[i] == "unverified vibration":
        vent["status"] = "uncertain"
    if i % 16 == 0:
        # A separate vent at the same time. Only the second reading belongs to our story.
        other = {"subject": "Citrus house", "name": "vent", "value": "open"}
        return {"observations": [other, vent]}
    return vent


def measure(memory, refs, states, probes, cutoff):
    last = len(states) - 1
    (story,) = (s for s in memory.memories(as_of=cutoff) if refs[last] in s.sources)
    parts = {s.link: s for ep in story.episodes for s in ep.segments}
    landmarks = (0, len(states) // 2, last - 2, last - 1, last)
    links = getattr(story, "highlights", None)
    evidence = None
    if links is not None:
        verified = set()
        for link in links:
            part = parts.get(link)
            if part is None or link.ref not in refs:
                continue
            event = memory.get(link.ref, as_of=cutoff)
            i = refs.index(link.ref)
            if (
                event.data == payload(i, states)
                and part.locator == ("$.observations[1].value" if i % 16 == 0 else "$.value")
                and event.at == part.at == START + timedelta(hours=i)
                and states[i] in part.text
                and any(
                    part.text in line and f"{part.at:%Y-%m-%d %H:%M}" in line
                    for line in story.overview.splitlines()
                )
                and memory.trace(part, as_of=cutoff)[0] == part
            ):
                verified.add(i)
        evidence = {
            "links": len(links),
            "distinct": len(set(links)),
            "verified": len(verified),
            "landmarks": len(verified.intersection(landmarks)),
        }

    recovered = outside = 0
    for i, (query, detail) in probes.items():
        outside += refs[i] not in story.sources and detail not in story.overview
        answer = memory.recall(query, limit=2, budget=160, as_of=cutoff)
        recovered += detail in answer.overview and any(
            s.ref == refs[i] and detail in s.text for ep in answer.episodes for s in ep.segments
        )
    return {
        "truncated": story.truncated,
        "page_sources": len(story.sources),
        "overview_chars": len(story.overview),
        "overview_states": sum(s in story.overview for s in {states[i] for i in landmarks}),
        "highlights": evidence,
        "current_confirmed": story.current is not None
        and story.current.segments[-1].ref == refs[last - 2],
        "repairs_outside_page_and_overview": outside,
        "repairs_recalled": recovered,
    }


def run(hours=HOURS):
    if hours < 32 or hours % 16:
        raise ValueError("Use at least 32 hours in multiples of 16")
    original, before = reports(hours, False)
    revised, after = reports(hours, True)
    with Memory() as memory:
        refs = []
        for i in range(hours):
            at = START + timedelta(hours=i)
            ref = memory.add(
                stream="activity" if i % 16 == 0 else "sensor",
                source=str(i),
                at=at,
                observed_at=at,
                data=payload(i, original),
            )
            refs.append(ref)
        old = refs.copy()
        cutoff = START + timedelta(hours=hours)
        for j, i in enumerate((0, hours // 8), 1):
            now = cutoff + timedelta(hours=j)
            refs[i] = memory.update(refs[i], observed_at=now, data=payload(i, revised))
        return {
            "hours": hours,
            "before": measure(memory, old, original, before, cutoff),
            "after": measure(memory, refs, revised, after, now),
        }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
