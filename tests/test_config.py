"""Settings can be copied and edited independently of the original journal."""

import json
import runpy
import sys
from pathlib import Path

import pytest

from timem import Memory, RetrievalPipeline, Stream


def test_portable_settings_keep_rule_order_and_never_export_contents(tmp_path):
    rules = (("接受方案", "decision"), ("接受", "review"))
    stream = Stream("project", "chat", rules=rules, version="2")
    pipeline = RetrievalPipeline(
        recall="text", ranking="recent", prefer_stages=("decision", "review")
    )
    with Memory(
        tmp_path / "private.db", user="alice", streams=[stream], pipeline=pipeline
    ) as m:
        m.add("private message", source="not-for-export")
        config = m.to_config()
    assert config == {
        "streams": [
            {
                "name": "project",
                "kind": "chat",
                "rules": [list(r) for r in rules],
                "version": "2",
            }
        ],
        "pipeline": {
            "recall": "text",
            "ranking": "recent",
            "prefer_stages": ["decision", "review"],
        },
    }
    for data in (config, json.dumps(config, ensure_ascii=False)):
        with Memory.from_config(data, user="bob") as other:
            assert not other.search()
            assert other.to_config() == config
            other.add(["接受方案 A"], stream="project", at="2025-01-01T00:00:00Z")
            other.add(["接受 B"], stream="project", at="2025-01-02T00:00:00Z")
            assert [s.points[0].stage for s in other.search()] == ["decision", "review"]
    assert RetrievalPipeline.from_json(json.dumps(pipeline.to_config())) == pipeline


def test_minimal_mapping_and_mutable_input_are_detached():
    cfg = {
        "streams": [{"name": "chat", "kind": "chat", "rules": [["OK", "done"]]}],
        "pipeline": {"prefer_stages": ["done"]},
    }
    with Memory.from_config(cfg) as m:
        cfg["streams"][0]["rules"][0][1] = "changed"
        cfg["pipeline"]["prefer_stages"].clear()
        m.add(["OK"])
        assert m.search()[0].points[0].stage == "done"
        assert m.to_config()["pipeline"]["prefer_stages"] == ["done"]
    with Memory.from_config({}) as m:
        assert m.to_config() == {
            "streams": [],
            "pipeline": {"ranking": "default", "recall": "hybrid"},
        }


@pytest.mark.parametrize(
    "config",
    [
        "null",
        '{"streams":[],"streams":[]}',
        '{"pipeline":{"ranking":"recent","ranking":"fusion"}}',
        '{"streams":[{"name":"a","name":"b"}]}',
        {"path": "other.db"},
        {"user": "other"},
        {"rebuild": True},
        {"streams": "chat"},
        {"streams": [{}]},
        {"streams": [{"name": "x"}, {"name": "x"}]},
        {"streams": [{"name": "x", "processor": "os.system"}]},
        {"streams": [{"name": "x", "read": ["*"]}]},
        {"streams": [{"name": "x", "rules": ["ab"]}]},
        {"streams": [{"name": "x", "rules": [["", "x"]]}]},
        {"streams": [{"name": "x", "rules": [["a", False]]}]},
        {"pipeline": {"ranker": "import.me"}},
        {"pipeline": {"prefer_stages": "done"}},
        {"pipeline": {"prefer_stages": ["done", "done"]}},
        {"pipeline": {"prefer_stages": [1]}},
        {"pipeline": {"prefer_stages": [""]}},
        {"pipeline": {"ranking": "recnet"}},
    ],
)
def test_malformed_config_fails_before_opening_database(tmp_path, config):
    path = tmp_path / "journal.db"
    with pytest.raises(ValueError):
        Memory.from_config(config, path)
    assert not path.exists()


@pytest.mark.parametrize(
    "options",
    [
        {"streams": [Stream("review", processor=lambda event, ctx: ctx.default())]},
        {"streams": [Stream("review", read=("other",))]},
        {"similarity": lambda *_: []},
        {"pipeline": RetrievalPipeline(ranker=lambda *_: [])},
        {"pipeline": RetrievalPipeline(candidates=lambda *_: [])},
    ],
)
def test_unshareable_settings_are_not_silently_discarded(options):
    with Memory(**options) as m, pytest.raises(ValueError, match="export"):
        m.to_config()


def test_example_can_be_replayed_and_edited_without_changing_code(
    tmp_path, monkeypatch, capsys
):
    script = Path(__file__).resolve().parents[1] / "examples" / "coding_memory.py"

    def run(*args):
        monkeypatch.setattr(sys, "argv", [str(script), *args])
        runpy.run_path(str(script), run_name="__main__")
        return capsys.readouterr().out

    original = run()
    assert "[unknown]" in original and "[open]" in original
    assert "With ranking  [decision] 拍板：Atlas 改用 PostgreSQL。" in original
    assert "On Jan 1  [decision] 拍板：Atlas 使用 SQLite。" in original
    path = tmp_path / "project.json"
    path.write_text(run("--export"), encoding="utf-8")
    assert run("--config", str(path)) == original
    config = json.loads(path.read_text(encoding="utf-8"))
    config["pipeline"]["prefer_stages"] = ["open"]
    path.write_text(json.dumps(config), encoding="utf-8")
    assert "With ranking  [open] 建议：Atlas 可以尝试 MySQL。" in run("--config", str(path))
