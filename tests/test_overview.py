"""Extractive recall over fictional statements, with no model or network access."""

import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from timem import Memory, Passage, Stream, to_json

T = datetime(2025, 4, 15, tzinfo=timezone.utc)
FILL = "Additional setup. " * 60


def test_late_evidence_keeps_the_speaker_even_if_the_query_names_them():
    text = "Rue: Sensor trial. " + FILL + "The spare sensor is in drawer eight." + FILL
    with Memory() as m:
        ref = m.add(text, at=T)
        for query in ("spare sensor", "Rue spare sensor"):
            story = m.recall(query, budget=120)
            assert story.sources == (ref,) and story.truncated
            assert "Rue: …" in story.overview and "drawer eight." in story.overview
            assert len(story.overview) <= 120
        assert m.get(ref).text == text


def test_a_matching_answer_in_a_long_exchange_cannot_inherit_the_questioners_name():
    turns = [
        {"speaker": "Mina", "text": "Where is the spare sensor?"},
        {"speaker": "Eli", "text": FILL + "The spare sensor is on shelf six." + FILL},
    ]
    with Memory() as m:
        ref = m.add(messages=turns, at=T)
        story = m.recall("spare sensor", budget=146)
        assert "Mina: Where is the spare sensor?" in story.overview
        assert "shelf six" in story.overview.split("Eli: …")[1]
        assert story.episodes[0].segments[0].points[1].locator == "$.messages[1].text"
        (passage,) = story.passages
        assert passage.locators == ("$.messages[0].text", "$.messages[1].text")
        assert passage.truncated and story.overview.endswith(passage.text)
        assert m.get(ref).data["messages"] == turns


def test_plain_multiline_dialogue_and_chinese_speaker_labels():
    text = (
        "Mina: "
        + FILL
        + "\n小秋："
        + "检查中。" * 90
        + "备用电源在蓝色抽屉里。"
        + "结束。" * 50
    )
    with Memory() as m:
        m.add(text, at=T)
        summary = m.recall("备用电源", budget=90).overview
        assert "小秋：…" in summary and "蓝色抽屉" in summary and "Mina:" not in summary


def test_older_source_can_use_space_left_by_a_short_update():
    intro = "Quarry permit " + "waiting for review, " * 9 + "approved for the east gate."
    with Memory() as m:
        a = m.add(intro, at=T)
        b = m.add("Quarry permit delivered.", at=T + timedelta(days=90))
        story = m.recall("Quarry permit", budget=360)
        assert story.sources == (a, b) and not story.truncated
        assert intro in story.overview
        assert story.overview.endswith("Quarry permit delivered.")


def test_budget_includes_timestamps_speaker_labels_ellipses_and_separators():
    with Memory() as m:
        for i in range(4):
            m.add(
                f"Courier {i}: " + FILL + f"Orchid box {i}. " + FILL, at=T + timedelta(days=i)
            )
        for n in (1, 2, 5, 18, 26, 27, 63, 64, 65, 89, 99, 127, 128, 129, 267, 321):
            story = m.recall("orchid", budget=n)
            assert story.truncated and 0 < len(story.overview) <= n
            assert story.highlights == tuple(p.link for p in story.passages)
            assert all(p.truncated and p.text in story.overview for p in story.passages)
            if n == 1:
                assert story.passages[0].text == "…" and not story.passages[0].locators
            if n >= 267:
                assert all(f"Courier {i}: …" in story.overview for i in range(4))
                assert all(f"Orchid box {i}" in story.overview for i in range(4))


def test_stemmed_match_in_one_long_sentence_uses_original_character_offsets():
    with Memory() as m:
        m.add("Eli: " + "Straße " * 180 + "stories about pottery " + "then " * 60, at=T)
        overview = m.recall("story", budget=120).overview
        assert "Eli: …" in overview and "stories about pottery" in overview


def test_leading_blank_turn_cannot_trigger_an_unbounded_overview():
    with Memory() as m:
        m.add("\nAri: " + FILL, at=T)
        assert m.recall(budget=1).overview == "…"


def test_speaker_boundaries_inside_one_message():
    with Memory() as m:
        m.add(
            messages=[
                "Mira: " + FILL + "\nEli: " + FILL + "The citrine is in the drawer." + FILL
            ],
            at=T,
        )
        text = m.recall("citrine", budget=95).overview
        assert "Mira:" not in text and "Eli: …" in text and "drawer." in text


@pytest.mark.parametrize("locator", ["$.messages", "$.catalog"])
def test_custom_preview_wins_over_unchanged_message_points(locator):
    def catalog(event, ctx):
        return replace(ctx.default()[0], text="Catalog listing", locator=locator)

    with Memory(streams=[Stream("notes", "chat", processor=catalog)]) as m:
        m.add(stream="notes", messages=["Example body"], at=T)
        for query in ("", "catalog", "example"):
            story = m.recall(query)
            assert "Example body" not in story.overview
            for passage in story.passages:
                assert passage.text == "Catalog listing"
                assert passage.locators == (locator,)


def test_quoted_speaker_in_structured_turn_cannot_replace_the_author():
    with Memory() as m:
        m.add(
            messages=[
                {
                    "role": "user",
                    "content": FILL + "\nassistant: The citrine is in the drawer.",
                }
            ],
            at=T,
        )
        line = m.recall("citrine", budget=94).overview
        assert "user: …" in line and "citrine" in line


def test_a_complete_identifier_survives_a_narrow_window():
    code = "ABCD1234EFGH5678"
    with Memory() as m:
        m.add("Sam: " + "preface " * 120 + f"tracking {code} confirmed " + "tail " * 40, at=T)
        for n in range(60, 80):
            assert code in m.recall(code, budget=n).overview


def test_passages_track_only_the_structured_turns_that_fit():
    with Memory() as m:
        ref = m.add(
            messages=[
                {"role": "user", "content": FILL},
                {"role": "assistant", "content": "The orchid arrived."},
                {"role": "tool", "content": FILL},
            ],
            at=T,
        )
        story = m.recall("orchid", budget=70)
        (passage,) = story.passages
        assert passage == Passage(
            story.highlights[0],
            T,
            "assistant: The orchid arrived.",
            ("$.messages[1].content",),
            True,
        )
        assert passage.link.ref == ref
        assert story.overview == f"{T:%Y-%m-%d %H:%M}  {passage.text}"
        (full,) = m.recall("orchid", budget=4000).passages
        assert not full.truncated
        assert full.locators == tuple(f"$.messages[{i}].content" for i in range(3))
        assert not m.recall("orchid", user_id="other").passages


def test_passage_links_and_evidence_times_round_trip_in_reading_order():
    with Memory() as m:
        pending = m.add(uri="clip://pending", at=T + timedelta(days=1))
        audio = m.add(
            stream="audio",
            data={"chunks": [{"start": 14, "end": 29, "speaker": "Eli", "text": "Poppies."}]},
            at=T,
            end=T + timedelta(seconds=36),
        )
        story = m.recall()
        first, last = story.passages
        assert first.link.ref == audio and first.at == T + timedelta(seconds=14)
        assert first.locators == ("$.chunks[0] @ 14s–29s",)
        assert first.text == "Eli: Poppies."
        assert last.link.ref == pending and last.text == "[pending] clip://pending"
        assert story.overview == "\n".join(
            f"{p.at:%Y-%m-%d %H:%M}  {p.text}" for p in story.passages
        )
        encoded = json.loads(to_json(story))
        assert encoded["passages"] == [json.loads(to_json(p)) for p in story.passages]
        assert [p["link"] for p in encoded["passages"]] == encoded["highlights"]
        assert encoded["passages"][0]["at"] == first.at.isoformat(timespec="microseconds")


def test_multipart_turns_and_repeated_speakers_keep_source_paths():
    with Memory() as m:
        m.add(messages=[{"role": "user", "content": ["First", {"text": "Second"}]}], at=T)
        (passage,) = m.recall().passages
        assert passage.locators == ("$.messages[0].content[0]", "$.messages[0].content[1].text")
        m.add("Eli: First\nJai: Second", stream="notes", at=T)
        (plain,) = m.recall(stream="notes").passages
        assert plain.locators == ("$.text",)


def test_a_short_reply_can_use_the_last_few_characters():
    with Memory() as m:
        m.add(
            messages=[
                {"role": "user", "content": "What is the cobalt code?"},
                {"role": "assistant", "content": "Cobalt code: FROST-72. " + FILL},
            ],
            at=T,
        )
        result = m.recall("cobalt code", budget=114)
        assert "FROST-72" in result.overview
        assert result.passages[0].truncated


def test_complete_the_strongest_reply_before_extending_unrelated_replies():
    with Memory() as m:
        for i in range(6):
            m.add(
                messages=[
                    {"role": "user", "content": f"Workshop tool {i}?"},
                    {"role": "assistant", "content": FILL},
                ],
                at=T + timedelta(days=i),
            )
        m.add(
            messages=[
                {"role": "user", "content": "Workshop calibration checklist?"},
                {
                    "role": "assistant",
                    "content": "Observe the dial. " * 26 + "Finally close valve B.",
                },
            ],
            at=T + timedelta(days=7),
        )
        result = m.recall("workshop calibration checklist", budget=1450)
        assert "Finally close valve B." in result.overview
        assert len(result.overview) <= 1450
