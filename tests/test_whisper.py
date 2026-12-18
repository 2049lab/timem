"""Exercise the local speech adapter without installing inference dependencies."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from timem import Memory, Recognizer, Stream


@pytest.fixture
def model_dir(tmp_path):
    for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        (tmp_path / name).write_bytes(b"fixture")
    return tmp_path


def stub_whisper(model_dir, monkeypatch, transcribe):
    engine = SimpleNamespace(
        WhisperModel=lambda *a, **kw: SimpleNamespace(transcribe=transcribe)
    )
    monkeypatch.setattr("timem.media.import_module", {"faster_whisper": engine}.__getitem__)
    return Recognizer.whisper(model_dir, version="tiny")


def test_whisper_requires_local_files_before_importing_the_optional_runtime(
    model_dir, monkeypatch
):
    monkeypatch.setattr("timem.media.import_module", lambda name: pytest.fail(name))
    with pytest.raises(FileNotFoundError):
        Recognizer.whisper(model_dir / "missing")
    with pytest.raises(ValueError):
        Recognizer.whisper(model_dir / "model.bin")
    (model_dir / "tokenizer.json").unlink()
    with pytest.raises(FileNotFoundError, match="tokenizer.json"):
        Recognizer.whisper(model_dir, version="local")


def test_whisper_keys_follow_weights_tokenizer_language_and_engine(model_dir, monkeypatch):
    module = SimpleNamespace(__version__="one", WhisperModel=lambda path, **kwargs: object())
    monkeypatch.setattr("timem.media.import_module", {"faster_whisper": module}.__getitem__)

    def version(**kwargs):
        return Recognizer.whisper(model_dir, **kwargs).version

    original = version()
    assert original == version() and original != version(language="en")
    assert version(language="en") != version(language="fr")
    versions = {original}
    for name in ("model.bin", "tokenizer.json", "vocabulary.txt", "preprocessor_config.json"):
        (model_dir / name).write_bytes(b"changed")
        versions.add(version())
    module.__version__ = "two"
    assert len(versions) == 5 and version() not in versions
    assert version(version="user-chosen") == "user-chosen"


def test_transcription_consumes_audio_once_and_preserves_pending_and_supplied_text(
    model_dir, monkeypatch
):
    calls = []

    def transcribe(file, **options):
        raw = file.read()
        calls.append(raw)
        assert options == dict(
            language="en",
            temperature=0,
            beam_size=5,
            condition_on_previous_text=False,
            vad_filter=False,
        )
        chunks = [" A pine", " shelf. "] if raw == b"voice" else [" "]
        return (SimpleNamespace(text=text) for text in chunks), None

    def load(path, **settings):
        assert path == str(model_dir.resolve())
        assert settings == dict(
            device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True
        )
        return SimpleNamespace(transcribe=transcribe)

    modules = {"faster_whisper": SimpleNamespace(WhisperModel=load)}
    monkeypatch.setattr("timem.media.import_module", modules.__getitem__)
    asr = Recognizer.whisper(model_dir, language="en")
    audio = Stream("audio", "audio", want=("transcript",))
    with Memory(streams=[audio], recognizers={"transcript": asr}) as m:
        for _ in range(2):
            ref = m.add(stream="audio", content=b"voice")
            assert m.get(ref).data["transcript"] == "A pine shelf."
        assert len(m.search("pine")) == 2
        provided = m.add(stream="audio", content=b"clip", data={"transcript": "Maple"})
        assert m.search("Maple")[0].ref == provided
        quiet = m.add(stream="audio", content=b"silence")
        assert m.get(quiet).data["pending"]["transcript"] == "empty transcript"
        m.add(stream="audio", uri="asset:missing")
        assert calls == [b"voice", b"silence"]


def test_cached_whisper_offsets_follow_each_recording_and_consumers_get_text(
    model_dir, monkeypatch
):
    calls = []
    summaries = []

    def transcribe(file, **options):
        calls.append(file.read())
        return iter(
            [
                SimpleNamespace(start=0.0, end=1.5, text=" Open."),
                SimpleNamespace(start=1.5, end=1.8, text=" "),
                SimpleNamespace(start=2.0, end=2.75, text=" Willow."),
            ]
        ), None

    def summarize(text):
        summaries.append(text)
        return "Overview"

    asr = stub_whisper(model_dir, monkeypatch, transcribe)
    assert asr.run(b"direct") == "Open. Willow."
    models = {"transcript": asr, "summary": Recognizer("v1", summarize, ("transcript",))}
    db = model_dir / "recordings.db"
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    # A previous text-only decode with the same version must not mask the offsets.
    with Memory(db, recognizers={"transcript": Recognizer("tiny", lambda raw: "Legacy")}) as m:
        m.add(
            stream="audio", at=start - timedelta(days=1), content=b"same", want=("transcript",)
        )
    for day in range(2):
        at = start + timedelta(days=day)
        with Memory(db, recognizers=models) as memory:
            ref = memory.add(
                stream="audio",
                at=at,
                end=at + timedelta(seconds=3),
                content=b"same",
                want=("summary", "transcript"),
            )
            assert memory.get(ref).data == {
                "transcript": "Open. Willow.",
                "chunks": [
                    {"start": 0.0, "end": 1.5, "text": "Open."},
                    {"start": 2.0, "end": 2.75, "text": "Willow."},
                ],
                "summary": "Overview",
            }
            (part,) = memory.search("willow", start=at)
            assert part.ref == ref and part.locator.startswith("$.chunks[1]")
            assert part.interval == (at + timedelta(seconds=2), at + timedelta(seconds=2.75))
    assert calls == [b"direct", b"same"]
    assert summaries == ["Open. Willow."]


def test_bad_offsets_keep_words_without_making_up_times_or_overwriting_chunks(
    model_dir, monkeypatch
):
    def transcribe(file, **options):
        return iter(
            [
                SimpleNamespace(start=float("nan"), end=2, text="Early"),
                SimpleNamespace(start=2, end=3, text="bird"),
            ]
        ), None

    asr = stub_whisper(model_dir, monkeypatch, transcribe)
    with Memory(recognizers={"transcript": asr}) as m:
        opts = dict(stream="audio", content=b"track", want=("transcript",))
        event = m.get(m.add(**opts))
        assert event.data["transcript"] == "Early bird"
        assert event.data["chunks"] == [
            {"text": "Early"},
            {"start": 2, "end": 3, "text": "bird"},
        ]
        assert m.search("bird")[0].interval == (event.at, event.at)
        supplied = [{"text": "Tentative", "status": "uncertain"}]
        preserved = m.get(m.add(data={"chunks": supplied}, **opts))
        assert preserved.data["chunks"] == supplied
