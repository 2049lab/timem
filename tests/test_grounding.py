"""Evidence checks for proposed joins. The callback only returns fixture JSON."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from timem import Link, Memory, Model

T = datetime(2025, 4, 6, tzinfo=timezone.utc)
LATER = T + timedelta(days=2)


def proposal(quotes):
    def reply(prompt, image):
        assert image is None
        if "Entry 1 (" not in prompt:
            return '{"previous":0,"state":"ongoing"}'
        return json.dumps({"previous": 1, "state": "same", "quotes": quotes})

    return Model("fixture", reply)


@pytest.mark.parametrize(
    "first,second,quotes",
    [
        ("Pump X17 running", "Pump Y19 stopped", ["running", "stopped"]),
        ("《Autumn》 cue X17", "《Autumn》 cue Y19", ["Autumn", "Autumn"]),
        ("《Dawn》 cue X17", "《Dusk》 cue X17", ["cue X17", "cue X17"]),
    ],
)
def test_incompatible_ids_or_titles_override_exact_quotes(first, second, quotes):
    for model in (None, proposal(quotes)):
        with Memory(model=model) as m:
            a = m.add(first, at=T)
            b = m.add(second, at=LATER)
            stories = m.memories()
            assert {s.sources for s in stories} == {(a,), (b,)}
            if model:
                assert all(s.current.interpretation.previous is None for s in stories)


def test_direct_address_does_not_override_an_identifier_conflict():
    with Memory() as m:
        m.add("Ivy: Inspect valve X17", at=T)
        m.add("Pat: Ivy, close valve Y19", at=T + timedelta(seconds=10))
        assert len(m.memories()) == 2


@pytest.mark.parametrize(
    "quotes",
    [
        ["fabricated", "winter"],
        ["steward", "fabricated"],
        ["winter", "steward"],
    ],
)
def test_bad_quotes_cannot_fall_through_to_a_weak_shared_word(quotes):
    with Memory(model=proposal(quotes)) as m:
        m.add("Appointed an orchard steward", at=T)
        b = m.add("Prepare the orchard for winter", at=LATER)
        assert len(m.memories()) == 2
        assert m.memories("winter")[0].sources == (b,)
        assert m.memories("winter")[0].current.interpretation is None


def test_quotes_must_come_from_the_displayed_excerpts():
    with Memory(model=proposal(["telescope", "instrument"])) as m:
        m.add("Observatory " + "." * 256 + " telescope", at=T)
        m.add("Aim the instrument at Jupiter", at=LATER)
        assert len(m.memories()) == 2
        assert m.memories("instrument")[0].current.interpretation is None


def test_exact_quotes_allow_a_link_without_common_words_and_follow_revisions():
    with Memory(model=proposal(["telescope", "instrument"])) as m:
        first = m.add("Unpack a telescope", at=T, observed_at=T)
        second = m.add("Aim the instrument at Jupiter", at=LATER, observed_at=LATER)
        (story,) = m.memories()
        assert story.sources == (first, second)
        assert story.current.interpretation.previous == Link(first, 0)
        m.update(first, text="Unpack a violin", observed_at=LATER + timedelta(hours=1))
        assert len(m.memories()) == 2
        assert m.memories("Jupiter")[0].current.interpretation is None
        assert m.memories(as_of=LATER) == [story]
