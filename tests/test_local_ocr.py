"""Offline checks for the optional OCR demo using only its generated pixels."""

import runpy
from pathlib import Path

from timem.media import visual

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "local_ocr.py"


def test_ocr_fixture_contains_pixels_without_a_transcript():
    label = runpy.run_path(str(EXAMPLE))["label"]
    raw = label(8)
    assert b"CEDAR" not in raw
    assert raw != label(6)
    assert 0 < visual(raw)["brightness"] < 1


def test_missing_engine_keeps_the_first_scan_pending(monkeypatch, capsys):
    monkeypatch.setenv("PATH", "")
    runpy.run_path(str(EXAMPLE), run_name="__main__")
    output = capsys.readouterr().out
    assert "pending $.pending.ocr" in output
    assert "CEDAR BOX 42" not in output
    assert "Recognition calls for the verified scan 0" in output
