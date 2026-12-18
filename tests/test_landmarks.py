"""The journal is complete even when an overview is deliberately small."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from itertools import accumulate

import pytest

from timem import Change, Finding, Memory, Stream, to_json

T = datetime(2023, 3, 1, tzinfo=timezone.utc)
H = timedelta(hours=1)


def test_a_long_steady_period_retains_middle_history_and_an_old_match():
    with Memory() as m:
        refs = m.ingest(
            [
                Change(
                    "notes",
                    str(i),
                    1,
                    at=T + i * H,
                    text="Lamp X17 checked" + (" regrouted" if i == 37 else ""),
                )
                for i in range(1100)
            ]
        )
        counts = []
        for n in (32, 128, 512, 1100):
            (raw,) = m._db.execute(
                "SELECT trail FROM steps WHERE source=? AND until=''", (str(n - 1),)
            ).fetchone()
            trail = json.loads(raw)
            counts.append(len(trail))
            sizes = [item[6] for item in trail]
            # Each witness ends its own block. No gap or duplicated report.
            assert sum(sizes) == n
            assert [int(item[1]) for item in trail] == [i - 1 for i in accumulate(sizes)]
            assert all(size > 0 and size & (size - 1) == 0 for size in sizes)
            assert sizes[0] == 1 and sizes[-2:] == [1, 1]
            # Two unprotected blocks per scale, plus the origin and newest pair.
            assert len(trail) <= 3 + 2 * n.bit_length()
        assert counts[-1] > counts[0]

        (story,) = m.memories()
        assert "regrouted" not in story.overview
        selected = [int(link.ref.source) for link in story.highlights]
        assert len(selected) == counts[-1] > 8
        assert selected == [int(item[1]) for item in trail]
        assert selected[0] == 0 and selected[-2:] == [1098, 1099]
        # Check the old, middle and recent past, with finer resolution near the end.
        ages = [1099 - i for i in selected]
        for width in (1, 2, 4, 8, 16, 32, 64, 128, 256, 512):
            assert any(width <= age < 2 * width for age in ages)
        parts = {s.link: s for ep in story.episodes for s in ep.segments}
        for link, i in zip(story.highlights, selected):
            assert link.ref == refs[i] and link.part == 0
            assert parts[link].at == T + i * H
            assert m.trace(parts[link])[0].text == m.get(refs[i]).text
        assert story.truncated and len(story.sources) == 1000
        assert refs[37] not in story.sources
        (targeted,) = m.memories("regrouted")
        assert targeted.id == story.id and "regrouted" in targeted.overview
        assert targeted.truncated and len(targeted.sources) == 1000
        assert refs[37] in targeted.sources
        (extra,) = set(targeted.highlights).difference(story.highlights)
        assert extra.ref == refs[37] and set(story.highlights) <= set(targeted.highlights)
        assert [p.at for p in targeted.passages] == sorted(p.at for p in targeted.passages)
        assert tuple(p.link for p in targeted.passages) == targeted.highlights
        assert (
            next(p.text for p in targeted.passages if p.link == extra) == m.get(extra.ref).text
        )
        assert m.memories() == [story]
        assert m.recall("regrouted", limit=1).highlights[0].ref.source == "37"
        assert len(json.loads(to_json(story))["highlights"]) == len(selected)


def test_overview_links_match_the_budgeted_passages_in_reading_order():
    with Memory() as m:
        for i in reversed(range(10)):
            m.add("hyacinth " + str(i) + " " + "garden " * 30, at=T + i * H)
        answer = m.recall("hyacinth", budget=150)
        parts = {s.link: s for ep in answer.episodes for s in ep.segments}
        assert answer.truncated and len(answer.overview) <= 150
        assert len(answer.highlights) == len(answer.overview.splitlines()) == 2
        for link, line in zip(answer.highlights, answer.overview.splitlines()):
            assert line.startswith(parts[link].interval[0].strftime("%Y-%m-%d %H:%M"))
            assert parts[link].text[:10] in line


def test_query_reopens_one_shared_cue_per_memory_and_only_while_it_is_visible():
    with Memory() as m:
        refs = []
        for i in range(78):
            text = "Kiln service."
            if i in (1, 2, 3):
                text = "Kiln " + "Filler. " * 230 + "Saffron glaze accepted."
            if i == 4:
                text = "Kiln fitted with myrtle."
            refs.append(
                m.add(
                    messages=[{"role": "user", "content": text}],
                    topic="kiln",
                    source=str(i),
                    at=T + i * H,
                    observed_at=T + i * H,
                )
            )
        m.add("Separate saffron pitch", topic="pollen", at=T + 2 * H, observed_at=T + 90 * H)
        m.add("Foreign saffron", topic="kiln", at=T, observed_at=T, user_id="other")
        query = "kiln saffron myrtle"
        baseline = next(s for s in m.memories() if s.topic == "kiln")
        assert m.memories("kiln")[0].highlights == baseline.highlights
        stories = {s.topic: s for s in m.memories(query)}
        assert "myrtle" not in stories["pollen"].overview
        story = stories["kiln"]
        assert "Separate" not in story.overview and "Foreign" not in story.overview
        first, second = (p for p in story.passages if p.link not in baseline.highlights)
        assert first.link.ref in refs[1:4] and "Saffron glaze accepted." in first.text
        assert first.locators == ("$.messages[0].content",) and first.truncated
        assert second.link.ref == refs[4] and "myrtle" in second.text
        assert all(len(p.text) <= 180 for p in story.passages)
        assert not story.truncated  # Full evidence page, even with short excerpts.
        m.update(refs[4], messages=["Kiln service."], observed_at=T + 91 * H)
        assert all("myrtle" not in s.overview for s in m.memories(query))
        assert story in m.memories(query, as_of=T + 90 * H)


def test_memory_passages_mark_tentative_phases_without_rewriting_ready_evidence():
    with Memory() as m:
        m.add("Maybe the kiln is ready.", topic="kiln", at=T)
        (story,) = m.memories()
        (passage,) = story.passages
        assert passage.text == "[uncertain] Maybe the kiln is ready."
        assert story.episodes[0].segments[0].status == "ready"
        assert passage.locators == ("$.text",)
        assert story.overview == f"{passage.at:%Y-%m-%d %H:%M}  {passage.text}"
        assert story.highlights == (passage.link,)
        assert json.loads(to_json(story))["passages"] == [json.loads(to_json(passage))]


def test_old_format_fails_before_writing_even_with_rebuild(tmp_path):
    path = tmp_path / "memory.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE steps(opening TEXT)")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="new database"):
        Memory(path, rebuild=True)
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "span", [(-1, 2), (1, 0), (False, 1), (0, float("nan")), (0, float("inf"))]
)
def test_invalid_relative_time_rolls_back(span):
    def custom(event, ctx):
        return Finding("window", span=span)

    with Memory(streams=[Stream("raw", processor=custom)]) as m:
        with pytest.raises(ValueError, match="span"):
            m.add(stream="raw", at=T, end=T + H)
        assert not m.search()


def test_auxiliary_measurements_cannot_confirm_tentative_speech_or_choose_turn_zero():
    with Memory() as m:
        m.add(
            stream="video",
            at=T,
            end=T + H,
            data={
                "chunks": [
                    {"start": 0, "end": 1, "text": "first birds", "status": "uncertain"},
                    {"start": 1, "end": 2, "text": "second rail"},
                ],
                "frames": [{"seconds": 1.5, "rgb": [1, 2, 3], "caption": "bridge"}],
            },
        )
        (speech,) = m.memories("birds")
        assert speech.current is None
        assert all("birds" not in s.overview for s in m.memories("bridge"))
        assert "bridge" in m.search("rail")[0].points[-1].text


def test_long_question_with_one_distinctive_cue():
    with Memory() as m:
        m.ingest(
            [
                Change("notes", str(i), 1, at=T + i * H, text="Temperature nominal")
                for i in range(170)
            ]
        )
        match = m.add("Riveter missing", at=T + 180 * H)
        assert match in m.recall("Who was responsible for bringing the riveter today?").sources
        assert not m.recall("Who was responsible for recording the temperature today?").sources
