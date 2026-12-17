"""Exercise the local speech adapter without installing inference dependencies."""

from types import SimpleNamespace

import pytest

from timem import Memory, Recognizer, Stream


@pytest.fixture
def model_dir(tmp_path):
    for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        (tmp_path / name).write_bytes(b"fixture")
    return tmp_path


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
