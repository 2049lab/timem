<p align="center">
  <img src="https://raw.githubusercontent.com/2049lab/timem/main/docs/media/header.png" alt="TiMem — Temporal memory for Python" width="100%">
</p>

<p align="center">
  <a href="https://github.com/2049lab/timem/actions/workflows/ci.yml"><img src="https://github.com/2049lab/timem/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://pypi.org/project/timem-core/"><img src="https://img.shields.io/pypi/v/timem-core?color=4568a8" alt="Latest PyPI release"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-476b92" alt="Python 3.9 or later">
  <a href="https://github.com/2049lab/timem/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-32766e" alt="MIT license"></a>
</p>

<p align="center">
  <a href="https://2049lab.github.io/timem/">Documentation</a> &nbsp;·&nbsp;
  <a href="https://2049lab.github.io/timem/start/quickstart/">Quickstart</a> &nbsp;·&nbsp;
  <a href="https://2049lab.github.io/timem/zh/">中文文档</a> &nbsp;·&nbsp;
  <a href="https://github.com/2049lab/timem/blob/main/docs/media/timem.mp4">Watch in 40s</a> &nbsp;·&nbsp;
  <a href="https://github.com/2049lab/timem/tree/main/examples">Examples</a> &nbsp;·&nbsp;
  <a href="https://2049lab.github.io/timem/benchmarks/">Benchmarks</a> &nbsp;·&nbsp;
  <a href="https://2049lab.github.io/timem/integrations/">App integration</a> &nbsp;·&nbsp;
  <a href="https://2049lab.github.io/timem/architecture/">Architecture</a>
</p>

# TiMem · Multimodal Temporal Memory

**TiMem connects observations across time and across sources.** It groups related segments into episodes and links episodes into an evolving memory. Read the history as a whole or follow a passage back to the exact message, frame or seconds of audio.

Python 3.9+ · SQLite · no mandatory dependencies · no API key · no topic labels required

[Explore the memory model](https://2049lab.github.io/timem/) · [Features](https://2049lab.github.io/timem/features/) · [Design principles](https://2049lab.github.io/timem/concepts/design/)

## Try it

A test recording mentions checkout. The next day’s CI log only mentions a payment callback. A screenshot caption connects the two. The application supplies the transcript and caption in this example.

```sh
python -m pip install timem-core
```

```python
from timem import Memory

with Memory() as m:
    audio = m.add(
        stream="audio", source="run.wav",
        at="2026-05-07T09:00:00Z", end="2026-05-07T09:00:20Z",
        data={"chunks": [
            {"start": 0, "end": 10, "text": "Checkout smoke test started."},
            {"start": 10, "end": 20, "text": "Checkout smoke test failed."},
        ]},
    )
    log = m.add(
        "Payment callback check now passes (HTTP 200).",
        stream="activity", source="ci.log", at="2026-05-08T09:00:00Z",
    )
    before, = m.memories("checkout")
    print("Before:", [ref.source for ref in before.sources])

    screen = m.add(
        stream="image", source="ci.png", at="2026-05-07T09:05:00Z",
        data={"caption": "Checkout smoke test failed. Payment callback returned HTTP 403."},
    )
    history, = m.memories("checkout")
    print("After:", [ref.source for ref in history.sources])
    print("Episodes:", [episode.phase for episode in history.episodes])

    failed = history.episodes[0].segments[1]
    print("Evidence:", failed.locator, failed.text)
    assert history.sources == (audio, screen, log)
```

```text
Before: ['run.wav']
After: ['run.wav', 'ci.png', 'ci.log']
Episodes: ['started', 'changed']
Evidence: $.chunks[1] @ 10s–20s Checkout smoke test failed.
```

The screenshot links the failure to the callback check. The check passed on May 8. An end-to-end test would still be needed to confirm the whole checkout flow recovered. [Run the Quickstart](https://2049lab.github.io/timem/start/quickstart/) to compare a text search with the full history.

TiMem 0.9.0 opens 0.8.0 journals directly. For incompatible older formats, [replay the sources in a fresh database](https://2049lab.github.io/timem/releasing/#replay-an-older-journal).

Use `Memory("journal.db", user="reader")` for a persistent, user-bound journal. A shared `Memory()` also accepts `user_id=` on each call. The host authenticates users. Python 3.9+ and SQLite with JSON functions are required. Install [timem-core](https://pypi.org/project/timem-core/) in a fresh environment because the unrelated [timem profiler](https://pypi.org/project/timem/) uses the same import. [Installation guide](https://2049lab.github.io/timem/start/install/)

TiMem also includes an [offline reader for possible goals](https://2049lab.github.io/timem/directions/). Replay a journal across different dates to see an attempt, a stated intention and a subsequent pause with each source attached. The [pursuit reader](https://2049lab.github.io/timem/pursuits/) follows a question as methods change. It reads new evidence independently, then compares it with prior attempts and counterexamples. The [period reader](https://2049lab.github.io/timem/reflection/) offers a second view of the same evidence.

[Evidence discovery](https://2049lab.github.io/timem/discovery/) ranks recurring terms, changes and one-off intentions before a reader sees any text. It works offline and returns references within a character budget.

## What did the team decide?

The team chose PostgreSQL on Tuesday. Someone suggested MySQL on Wednesday.
Keep both messages. Use the latest one for a catch-up and prefer a decision
when answering a question about the database.

```python
from timem import Memory, RetrievalPipeline, Stream

chat = Stream("project", "chat", rules=(("Approved:", "decision"), ("Idea:", "open")))
decisions = RetrievalPipeline(ranking="recent", prefer_stages=("decision",))

with Memory(streams=[chat]) as m:
    chosen = m.add(["Approved: Atlas uses PostgreSQL."], stream="project", at="2025-01-07T12:00:00Z")
    idea = m.add(["Idea: Try MySQL for Atlas."], stream="project", at="2025-01-08T12:00:00Z")
    assert m.search("Atlas", limit=1)[0].ref == idea
    assert m.search("Atlas", pipeline=decisions, limit=1)[0].ref == chosen
```

For a configurable version, run [coding_memory.py](https://github.com/2049lab/timem/blob/main/examples/coding_memory.py) with the installed package.
[Change the rules, replay an earlier date and export JSON](https://2049lab.github.io/timem/retrieval-pipeline/).

## Ask a question and check the evidence

A single [recall](https://2049lab.github.io/timem/reader/) returns a dated overview and the excerpts behind it. A source can match even when the answer falls outside a short excerpt.

```python
from timem import Memory

with Memory() as m:
    m.add("The spare key is under the willow.", at="2025-03-07T12:00:00Z")
    story = m.recall("Where was the spare key on March 7, 2025?", budget=300)
    print(story.overview)
    for p in story.passages:
        print(p.text, p.locators, p.truncated)
        original = m.get(p.link.ref)
```

## Use real models when the input needs them

One local vision-language model can describe a photo and consider whether a later note continues an earlier experience. A local Whisper recognizer can transcribe original audio. Both are optional. The model only proposes a predecessor and a change of state during grouping. TiMem checks the evidence and keeps the originals.

```python
from timem import Memory, Model

def record(model_dir, jpeg):
    with Memory(model=Model.mlx(model_dir)) as m:
        m.add(stream="image", content=jpeg, at="2025-05-03T09:25:00Z")
        m.add("Our first solo lap at Cedar Park.", at="2025-05-10T17:00:00Z")
        return m.memories()
```

[Run a local model](https://2049lab.github.io/timem/models/) · [Add speech recognition](https://2049lab.github.io/timem/speech/) · [Compare models and rules](https://2049lab.github.io/timem/model-evaluation/)

## What gets remembered?

| When | What TiMem stores or returns |
| --- | --- |
| A source arrives | A versioned original, the supplied annotations and any newly measured results. Request missing work with `want=`. |
| A stream interprets it | One or more **segments** with locators and optional links to earlier evidence. |
| The event takes shape | Related observations close in time share an **episode**. Later episodes can continue the same **memory**. The number of evidence links in its overview grows logarithmically with the history. Every original stays searchable. |
| New evidence arrives | A new observation can mark a change. A correction revises the old observation. A tentative reading stays visible while `memory.current` points to the last supported episode. |
| Someone asks | `m.memories("Cedar Park")` opens the stored histories. `m.recall(question)` picks passages across them for one question. Both accept `as_of=`. |

**What runs locally?** PCM WAV levels and quiet intervals, image grids, frame differences and motion windows. Install `timem-core[image]` for common image formats or FFmpeg for video sampling. Reuse supplied transcripts, captions, speaker labels and timestamps. Register a [recognizer](https://2049lab.github.io/timem/media/) for ASR, OCR or semantic interpretation. An unmet request stays pending. URIs are never fetched.

**How are links chosen?** The default uses text overlap, identifiers, time, processor citations and structured readings. For instance, a later reading for the same subject, measurement and unit can change its recorded value. Clues from separate records can connect a new observation to a memory when only one history fits. A location alone can be misleading. Paraphrases, pronouns and people with the same name are hard cases. A host can supply [observations](https://2049lab.github.io/timem/processors/) or a [local similarity scorer](https://2049lab.github.io/timem/bge/). Overviews quote the evidence.

**How does a question travel back?** TiMem ranks words and character pairs with BM25, samples older matches at widening intervals and follows up to two steps of shared cues or citations. A strong lead can reopen a turning point from the stored history. Only actual processor reads can become citations. [Follow a renamed permit](https://github.com/2049lab/timem/blob/main/examples/untagged.py) · [Storage and ranking](https://2049lab.github.io/timem/architecture/)

## Already have timestamped observations?

Pass a page of authorized items or segments to `m.ingest(page)`. TiMem can
reuse existing transcripts, image descriptions and video shots. The
[import guide](https://2049lab.github.io/timem/integrations/)
covers eight input types. [Run the example](https://github.com/2049lab/timem/blob/main/examples/observations.py)
to see how a late shipping label connects a note to an unnumbered receipt,
and how a correction separates them again.

For curated documents, [knowledge pages](https://2049lab.github.io/timem/knowledge/) keep each source
version accessible through `m.knowledge()`. Aliases and backlinks help readers
navigate a collection. Personal activity keeps its own evidence.

## Follow a week on the timeline

Run `PYTHONPATH=src python examples/timeline.py week.html` from the checkout on Linux or macOS.
Open the file locally and select **首次独骑** (first solo ride). The photo shows
the rider's seat being released. The recording says nobody helped during the ride.
The motion log supplies the distance. Select **关联图** to revisit earlier practice.

Each lane takes its name from a stream. The [example](https://github.com/2049lab/timem/blob/main/examples/timeline.py)
adds **骑行进展** (cycling progress) with a processor that reads four allowed
streams when a practice ends. Solid arrows point from evidence to the result
that cites it. Dashed lines connect records grouped into a shared history.

## What happened at second 115?

Two utterances come from one recording. A frame from the other track shows the result.
The timecode tells TiMem which utterance to reopen. No topic or model is needed.

```python
from timem import Memory

with Memory() as m:
    mic = m.add(stream="audio", uri="lab.mp4",
                at="2025-05-03T09:00:00Z", end="2025-05-03T09:02:00Z",
                data={"chunks": [
                    {"start": 0, "end": 10, "text": "Check the battery."},
                    {"start": 110, "end": 120, "text": "Rotate the prism."},
                ]})
    m.add(stream="image", uri="lab.mp4", at="2025-05-03T09:01:55Z",
          data={"caption": "A rainbow appears on the wall."})

    answer = m.recall("rainbow", limit=2)
    assert "Rotate the prism" in answer.overview
    assert "battery" not in answer.overview
    turn = next(link for link in answer.highlights if link.ref == mic)
    assert turn.part == 1
```

The shared URI identifies the recording. TiMem never fetches it. The voice and frame
can be read together without making a permanent claim about what caused the rainbow.
[Try a sequence of changing measurements](https://github.com/2049lab/timem/blob/main/examples/sequence.py).

## A report arrives two hours late

The crew wants to rehearse. At noon there is no wind test on file. At 14:00 a report comes in for a test performed at 11:30. TiMem updates the review while keeping the earlier answer available.

<p align="center">
  <a href="https://github.com/2049lab/timem/blob/main/docs/media/timem.mp4">
    <img src="https://raw.githubusercontent.com/2049lab/timem/main/docs/media/replay.gif" alt="A late wind test changes the review from Wait to Rehearse. Rewinding to 13:00 restores Wait." width="100%">
  </a>
  <br>
  <a href="https://github.com/2049lab/timem/releases/download/v0.6.0/timem.mp4">Download the 40-second film</a> · <a href="https://github.com/2049lab/timem/tree/main/tools/film">Render it from Python</a>
</p>

A stream can look back while interpreting an event. This review checks the previous two hours for a wind report. Even an empty lookup creates a dependency, so a late report can change the decision.

```python
from datetime import timedelta
from timem import Finding, Memory, Stream

def review(event, ctx):
    hits = ctx.recall("wind test", streams="bench", limit=1)
    if not hits:
        return Finding("Wait")
    report = hits[0]
    verdict = "Rehearse" if report.text == "Wind test passed" else "Retest"
    return Finding(verdict, citations=(report.link,))

streams = [
    Stream("bench", "activity"),
    Stream("review", processor=review, read=("bench",), lookback=timedelta(hours=2)),
]
with Memory(streams=streams) as m:
    m.add("Ready?", stream="review",
          at="2024-04-03T12:00:00Z", observed_at="2024-04-03T12:00:00Z")
    report = m.add("Wind test passed", stream="bench", source="run-1",
                   at="2024-04-03T11:30:00Z", observed_at="2024-04-03T14:00:00Z")

    assert m.search(stream="review", as_of="2024-04-03T13:00:00Z")[0].text == "Wait"
    decision = m.search(stream="review")[0]
    assert decision.text == "Rehearse"
    assert m.trace(decision)[1].ref == report

    corrected = m.update(report, text="Wind test failed")
    assert m.search(stream="review")[0].text == "Retest"
    m.delete(corrected)
    assert m.search(stream="review")[0].text == "Wait"
```

Use `ctx.history()` for chronological reads and `ctx.recall()` for ranked reads. Both share one time window, allowlist and hint budget. Only events ending **before** the current input starts can contribute. [Read policies and examples](https://2049lab.github.io/timem/processors/)

## From a story to a single turn

```python
from timem import Memory

with Memory() as m:
    m.add([
        {"role": "user", "content": "How do we keep the path lit in a breeze?"},
        {"role": "assistant", "content": "Built a tall lantern."},
        {"role": "assistant", "content": "Feedback: it fell over."},
        {"role": "assistant", "content": "Instead use a wide base."},
        {"role": "assistant", "content": "Who can test it?"},
        {"role": "user", "content": "Bring tea."},
    ])
    chat = m.search("lantern")[0]
    assert [p.stage for p in chat.points] == ["trigger", "action", "feedback", "turn", "open"]
    assert chat.points[-1].locator == "$.messages[4].content"
    assert m.search("tea")[0].part != chat.part
```

These stages come from message boundaries, punctuation and prefix rules. You can replace the rules, supply a custom processor or leave ambiguous stages as `unknown`.

| Start with | What you can build |
| --- | --- |
| [Changing memories](https://github.com/2049lab/timem/blob/main/examples/evolution.py) | Reconstruct a first ride as evidence arrives out of order. |
| [Raw media](https://github.com/2049lab/timem/blob/main/examples/media.py) | Measure two tones, reuse subtitles, compare photo brightness and find a sensor transition. |
| [No tags](https://github.com/2049lab/timem/blob/main/examples/untagged.py) | Follow a renamed permit through six months of conversation, then correct the link. |
| [Project history](https://github.com/2049lab/timem/blob/main/examples/story.py) | Trace a review through team chat, an AI session, drawings and a corrected report. |
| [Motion sensors](https://github.com/2049lab/timem/blob/main/examples/imu.py) | Use a boarding record to reconsider what looks like walking in three-axis acceleration data. |
| [Overnight sleep log](https://github.com/2049lab/timem/blob/main/examples/sleep.py) | Pair two manual entries across midnight, even when the wake entry arrives first. |
| [Photo bursts](https://github.com/2049lab/timem/blob/main/examples/photos.py) | Separate overlapping albums and add a caption to an unprocessed frame. |
| [App connector](https://github.com/2049lab/timem/blob/main/examples/connector.py) | Import pages atomically, retry old pages safely and pass JSON evidence to a [Swift reader](https://github.com/2049lab/timem/blob/main/examples/Trace.swift). |

## What we measured

**Recognition made raw media searchable.** On 48 COCO photos, local Qwen3-VL-2B captions put the right image in the top five for **156 of 192** human descriptions. Whisper tiny put the right clip in the top five for **68 of 73** LibriSpeech quotes. With measurements alone both scored zero. [Photo protocol](https://2049lab.github.io/timem/visual/) · [Speech protocol](https://2049lab.github.io/timem/speech/)

**How much does memory contribute?** Each replay compared two SDK revisions on the same evidence.
The linked protocols identify the versions tested. For text generation the reader and write-time model used
DeepSeek. The answer prompt stayed fixed and the SDK’s write instructions changed. All figures are development results.

| Task | Earlier run | Later run |
| --- | ---: | ---: |
| [EgoLifeQA](https://2049lab.github.io/timem/egolife/) · all 500 questions, supplied captions and speech | 224/500 | 225/500 |
| [Real video](https://2049lab.github.io/timem/realworld/) · recover both tracks in five results, common recording URI | 2/125 | 19/125 |
| [Photo and next-day note](https://2049lab.github.io/timem/revisit/) · pair F1 | 35.29% | 76.74% |
| [Synthetic journal](https://2049lab.github.io/timem/grouping-study/) · episode / cross-day pair F1 | 88.14% / 84.55% | 93.13% / 95.21% |
| [2,400 hourly reports](https://2049lab.github.io/timem/retention/) · states quoted in the overview | 1/4 | 4/4 |

Fewer false photo links came with more missed pairs. On video, a nearest-frame
baseline still had higher episode F1. The longer report overview costs more
characters. [See all controls, failures and protocols](https://2049lab.github.io/timem/experiments/).

### Earlier results with local rules

| Check | TiMem 0.5.0 with local defaults |
| --- | --- |
| [Episode formation](https://2049lab.github.io/timem/grouping-study/) · synthetic development journal | Pair F1 **68.22%** versus 42.86% in 0.4.0. More correct links and more false links. |
| [Cross-day continuity](https://2049lab.github.io/timem/grouping-study/) · same journal | 231 of 512 expected pairs, no extra pairs. **45.12% recall** leaves many histories split. |
| [Sensor replay](https://2049lab.github.io/timem/hapt/) · UCI HAPT test split | A delayed sensor changed 16 of 19 trials. All 19 reproduced their earlier view. Transition F1 was 57.92% with both sensors and 59.81% with gyroscope alone. |
| [Event to session](https://2049lab.github.io/timem/events/) · LoCoMo | 612/666 annotated sessions found within five turns using supplied captions. Session precision was 34.71%. |
| [All evidence within ten results](https://2049lab.github.io/timem/public/) | LongMemEval-S sessions **92.13%**. LoCoMo sessions **85.87%**, individual turns **60.72%**. All three matched 0.4.0. |

These checks measure different tasks. The public retrieval runs score source IDs. The event and sensor protocols are custom evaluations. None scores generated answers. [Reproduction commands and limitations](https://2049lab.github.io/timem/benchmarks/)

## API at a glance

| Call | Behavior |
| --- | --- |
| `m.add(text_or_messages, source=...)` | Return a versioned reference. A stable source makes retries idempotent. |
| `m.ingest(page)` | Import typed items, prepared segments or versioned changes atomically. |
| `m.locate(hit)` | Resolve visible evidence to its original item, block, message, timecode or blob ID. |
| `m.update(ref, **changes)` · `m.delete(ref)` | Revise the current version. Stale writes raise `Conflict`. |
| `m.search("wind")` | Prefer literal matches. Multi-term questions can fall back to ranked direct hits. Use `literal=True` to require the substring. |
| `m.search(query, pipeline=...)` · `m.recall(query, reranker=...)` | [Order matches](https://2049lab.github.io/timem/retrieval-pipeline/) by date, stage or a Python score before applying the page limit. |
| `m.timeline()` | Browse episodes in event order. |
| `m.visualize()` | Return a private, offline HTML snapshot in Chinese. It contains readable evidence. Later deletions do not revoke exported copies. |
| `m.memories(query)` | Read evolving histories with their current episode and evidence. The query is optional. |
| `m.content(ref)` | Open the exact bytes supplied with this revision. |
| `m.recall(query, budget=...)` | Read an overview with episodes and sources. Omit the query for recent history and older landmarks. |
| `m.trace(segment)` | Follow processor citations starting at the result. |
| `m.get(ref)` · `m.versions(ref)` | Open an exact original or inspect its revisions. |
| `to_json(result)` | Serialize a story, timeline, trace or original for a host app. |
| `Memory.from_config(settings)` · `m.to_config()` | Load or export processing rules and retrieval preferences separately from the journal. |

All reads accept `as_of`. Supply timezone-aware timestamps. `start` and `end` filter overlapping segment intervals in that snapshot. For an exact topic filter, pass `topic=`. A positional question always searches across the allowed records. [Replaying an older database](https://2049lab.github.io/timem/releasing/#replay-an-older-journal)

## Before connecting an app

The journal lives in a local, unencrypted SQLite database. Deletion keeps earlier revisions. Only run trusted processors. Most historical reads reuse saved segments, while backdated observations and policy changes can require replay with the current code. Store expensive recognition outputs as timestamped revisions.

[App integration](https://2049lab.github.io/timem/integrations/) · [Architecture](https://2049lab.github.io/timem/architecture/) · [Contributing and releases](https://2049lab.github.io/timem/releasing/)

## Development

On Linux or macOS, run the fictional cycling example directly from the checkout with Python 3.9+. It prints the original diary entry and its correction from twenty meters to twelve.

```sh
git clone https://github.com/2049lab/timem.git
cd timem
python3 -m venv .venv
. .venv/bin/activate
PYTHONPATH=src python examples/evolution.py
```

Before opening a PR, add a regression test for the behavior you changed and run the checks below. Pytest uses `src` through [pyproject.toml](https://github.com/2049lab/timem/blob/main/pyproject.toml). The example and benchmark use `PYTHONPATH=src` so they pick up edits immediately.

```sh
python -m pip install pytest ruff 'Pillow>=10.4'
python -m pytest -q
ruff check src examples tests benchmarks tools/film
ruff format --check src examples tests benchmarks tools/film
PYTHONPATH=src python benchmarks/evolution.py
```

[CI](https://github.com/2049lab/timem/blob/main/.github/workflows/ci.yml) runs additional benchmarks and checks the installed wheel. If you change packaging, [test the wheel in a separate environment](https://2049lab.github.io/timem/releasing/#test-the-installed-wheel). In your PR, include the commands you ran and any checks you skipped.

[MIT license](https://github.com/2049lab/timem/blob/main/LICENSE)
