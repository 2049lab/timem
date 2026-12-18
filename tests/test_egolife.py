"""Fictional subtitle cues and questions only. No network access or model required."""

import hashlib
import unittest
from datetime import timedelta
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def benchmark(name):
    path = Path(__file__).resolve().parents[1] / "benchmarks" / f"{name}.py"
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


egolife = benchmark("egolife")
fetch_egolife = benchmark("fetch_egolife")
scoring = benchmark("score_egolife")


class EgoLifeReplay(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def subtitle(self, stream, clock, content):
        path = self.root / stream / f"A1_JAKE_{clock}.srt"
        path.parent.mkdir(exist_ok=True)
        path.write_text(content, encoding="utf-8-sig")

    def test_midnight_order_and_exact_bucket_boundary(self):
        self.subtitle(
            "captions",
            "DAY1_23000000",
            "1\r\n00:59:58,500 --> 01:00:02,000\r\nFold the\r\npaper crane.\r\n",
        )
        self.subtitle(
            "captions",
            "DAY2_00000000",
            "1\n00:00:28,000 --> 00:00:30,000\nPut it away.\n\n"
            "2\n00:00:05,000 --> 00:00:08,250\nPaint its wings.",
        )
        self.subtitle(
            "speech",
            "DAY2_00000000",
            "1\n00:00:01,000 --> 00:00:03,001\n纸鹤\nPaper crane\n\n"
            "2\n00:00:04,000 --> 00:00:06,000\n蓝色",
        )
        spoken, first, second = egolife.observations(self.root)
        midnight = egolife.EPOCH + timedelta(days=1)
        self.assertEqual(spoken.text, "00:00:01 纸鹤\n00:00:04 蓝色")
        self.assertEqual((spoken.stream, first.stream), ("speech", "captions"))
        self.assertEqual((spoken.source, first.source, second.source), ("2880", "2880", "2881"))
        self.assertEqual(first.at, midnight - timedelta(milliseconds=1500))
        self.assertEqual(first.end, midnight + timedelta(milliseconds=8250))
        self.assertEqual(first.observed_at, first.end)
        self.assertEqual(
            first.text, "23:59:58 Fold the paper crane.\n00:00:05 Paint its wings."
        )
        self.assertEqual(second.text, "00:00:28 Put it away.")

    def test_chronological_replay_withholds_the_entire_unfinished_group(self):
        self.subtitle(
            "captions",
            "DAY1_11000000",
            "1\n00:00:01,000 --> 00:00:03,000\n纸鹤折好了\n\n"
            "2\n00:00:07,000 --> 00:00:08,250\n纸鹤涂成了蓝色",
        )
        self.subtitle(
            "speech",
            "DAY1_11000000",
            "1\n00:00:29,000 --> 00:00:30,000\n纸鹤放进了木盒",
        )
        questions = [
            {
                "ID": key,
                "query_time": {"date": "DAY1", "time": clock},
                "question_chinese": "纸鹤",
                "choice_a_chinese": "银色",
                "answer": "A",
                "reason_chinese": "此字段仅供离线评分",
                "target_time": "unused",
            }
            for key, clock in (("last", "11003000"), ("first", "11000899"), ("mid", "11000900"))
        ]
        real_recall = egolife.Memory.recall
        with patch.object(
            egolife.Memory, "recall", autospec=True, side_effect=real_recall
        ) as spy:
            rows = list(egolife.prepare(self.root, questions))
        self.assertEqual([r["id"] for r in rows], ["first", "mid", "last"])
        self.assertEqual([r["seen"] for r in rows], [0, 1, 2])
        self.assertEqual(rows[0]["at"], "2000-01-01T11:00:08+00:00")
        self.assertEqual(rows[0]["sources"], [])
        self.assertIn("蓝色", rows[1]["context"])
        self.assertNotIn("木盒", rows[1]["context"])
        self.assertIn("木盒", rows[2]["context"])
        self.assertEqual(spy.call_count, len(rows))
        for row, call in zip(rows, spy.call_args_list):
            self.assertEqual(call.args[1:], ("纸鹤",))
            self.assertEqual(call.kwargs["as_of"].isoformat(), row["at"])
            self.assertEqual((call.kwargs["limit"], call.kwargs["budget"]), (12, 3600))
            self.assertEqual(set(row), {"id", "at", "question", "context", "sources", "seen"})

    def test_rejects_inverted_interval(self):
        self.subtitle("speech", "DAY1_11000000", "1\n00:00:08,001 --> 00:00:08,000\n倒序")
        with self.assertRaisesRegex(ValueError, "inverted interval"):
            egolife.observations(self.root)


class EgoLifeFiles(unittest.TestCase):
    def test_fixed_manifest(self):
        files = list(fetch_egolife.manifest())
        self.assertEqual(len({remote for remote, _ in files}), 151)
        self.assertEqual(len({local for _, local in files}), 151)
        self.assertEqual(sum(local.startswith("captions/") for _, local in files), 76)
        self.assertEqual(sum(local.startswith("speech/") for _, local in files), 74)
        self.assertEqual(files[-1][0], "EgoLifeQA/EgoLifeQA_A1_JAKE.json")
        for remote, local in files[:-1]:
            self.assertIn(f"/{Path(local).stem.split('_')[-2]}/", remote)
            self.assertEqual(Path(remote).name, Path(local).name)
            self.assertEqual(Path(local).suffix, ".srt")

    def test_download_verifies_before_installing_and_preserves_existing_data(self):
        files = [("fixture.srt", "captions/fixture.srt")]
        body = b"synthetic"
        checksum = hashlib.sha256(hashlib.sha256(body).digest()).hexdigest()
        with (
            TemporaryDirectory() as temp,
            patch.object(fetch_egolife, "manifest", return_value=files),
            patch.object(
                fetch_egolife, "urlopen", side_effect=lambda *a, **kw: BytesIO(body)
            ) as fetch,
        ):
            destination = Path(temp) / "new"
            with self.assertRaisesRegex(ValueError, "checksum"):
                fetch_egolife.fetch(destination)
            self.assertFalse(destination.exists())
            with patch.object(fetch_egolife, "DIGEST", checksum):
                fetch_egolife.fetch(destination)
            with self.assertRaises(FileExistsError):
                fetch_egolife.fetch(destination)
            self.assertEqual((destination / files[0][1]).read_bytes(), body)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(fetch.call_args.args[0], fetch_egolife.ROOT + "fixture.srt")


class EgoLifeScoring(unittest.TestCase):
    def test_single_option_only(self):
        for value in ("a", " A. ", "\n**a**.\n"):
            self.assertEqual(scoring.choice(value), "A")
        for value in (None, "", "E", "a b", "Answer: A", "A or B", "A)", 1):
            self.assertIsNone(scoring.choice(value))

    def test_fixed_denominator_and_id_join(self):
        key = [{"ID": str(i), "answer": "C"} for i in range(4)]
        rows = [
            {"id": "3", "prediction": "**c**"},
            {"id": "2", "prediction": "A"},
            {"id": "1", "prediction": "B or C"},
        ]
        self.assertEqual(
            scoring.score(key, rows),
            {"questions": 4, "correct": 1, "invalid": 1, "missing": 1, "accuracy": 0.25},
        )
        for extra in (rows[0], {"id": "unknown", "prediction": "C"}):
            with self.assertRaises(ValueError):
                scoring.score(key, [*rows, extra])
        for bad in ([], key + [key[0]], [{"ID": "0", "answer": "bad"}]):
            with self.assertRaises(ValueError):
                scoring.score(bad, rows)


def test_reader_only_gets_the_question_clock_choices_and_scoped_overview():
    import json

    row = dict(id="abc", question="谁？", at="2000-01-03", context="Seen", sources=["hidden"])
    question = {
        "ID": "abc",
        "question_chinese": "谁？",
        "answer": "B",
        "reason": "hidden",
        "target_time": "hidden",
        "keywords": "hidden",
        **{f"choice_{k}_chinese": str(i) for i, k in enumerate("abcd")},
    }
    system, body = egolife.reader_input(row, question)
    assert "hidden" not in system + body
    assert json.loads(body) == {
        "时间": "2000-01-03",
        "问题": "谁？",
        "选项": dict(zip("ABCD", "0123")),
        "过去的记录": "Seen",
    }
