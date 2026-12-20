"""语义层持久化测试：JSON 权威 + Markdown 人审核视图。"""

from __future__ import annotations

import json

import pytest

from ailang.adapter import FunctionDraft, ProjectDraft
from ailang.storage import SemanticLayerStore, init_project


@pytest.fixture
def sample_draft() -> ProjectDraft:
    return ProjectDraft(
        root="/sample",
        functions=(
            FunctionDraft(
                name="add",
                params=("a", "b"),
                dependencies=(),
                effects=(),
                docstring="Add two numbers.",
                origin="app.py",
                line=3,
            ),
            FunctionDraft(
                name="fetch",
                params=("url",),
                dependencies=("requests.get",),
                effects=("network",),
                docstring="",
                origin="app.py",
                line=8,
            ),
        ),
        files_scanned=1,
    )


def test_init_creates_json_and_markdown(tmp_path, sample_draft):
    json_path, md_path = init_project(tmp_path, sample_draft)
    assert json_path == tmp_path / ".ailang" / "semantic-layer.json"
    assert md_path == tmp_path / ".ailang" / "semantic-layer.md"
    assert json_path.is_file() and md_path.is_file()

    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert data["root"] == "/sample"
    assert [f["name"] for f in data["functions"]] == ["add", "fetch"]


def test_markdown_is_human_view_rendered_from_json(tmp_path, sample_draft):
    init_project(tmp_path, sample_draft)
    md = (tmp_path / ".ailang" / "semantic-layer.md").read_text(encoding="utf-8")
    assert "自动生成" in md and "请勿手动编辑" in md
    assert "`add`" in md and "Add two numbers." in md
    assert "network" in md
    assert "app.py:8" in md


def test_markdown_hand_edit_is_overwritten_by_sync(tmp_path, sample_draft):
    store = SemanticLayerStore(tmp_path)
    init_project(tmp_path, sample_draft)
    store.md_path.write_text("人工乱改的内容", encoding="utf-8")
    store.sync_markdown()
    md = store.md_path.read_text(encoding="utf-8")
    assert "人工乱改" not in md
    assert "`add`" in md  # 从权威 JSON 还原


def test_json_is_source_of_truth_edit_json_then_sync(tmp_path, sample_draft):
    store = SemanticLayerStore(tmp_path)
    init_project(tmp_path, sample_draft)
    data = json.loads(store.json_path.read_text(encoding="utf-8"))
    data["functions"][0]["docstring"] = "AI 更新后的契约说明"
    store.json_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    store.sync_markdown()
    assert "AI 更新后的契约说明" in store.md_path.read_text(encoding="utf-8")
    restored = store.load_draft()
    assert restored.functions[0].docstring == "AI 更新后的契约说明"


def test_load_draft_roundtrip_preserves_tuples(tmp_path, sample_draft):
    store = SemanticLayerStore(tmp_path)
    store.save(sample_draft, with_markdown=False)
    restored = store.load_draft()
    assert restored.functions[0].params == ("a", "b")
    assert restored.functions[1].effects == ("network",)
    assert restored.functions[1].dependencies == ("requests.get",)
    assert restored.files_scanned == 1


def test_exists_and_missing_raises(tmp_path):
    store = SemanticLayerStore(tmp_path)
    assert not store.exists()
    with pytest.raises(FileNotFoundError, match="not initialized"):
        store.load_payload()


def test_corrupt_json_and_bad_schema_rejected(tmp_path, sample_draft):
    store = SemanticLayerStore(tmp_path)
    store.save(sample_draft, with_markdown=False)
    store.json_path.write_text("{corrupt", encoding="utf-8")
    with pytest.raises(ValueError, match="corrupt"):
        store.load_payload()

    store.json_path.write_text(json.dumps({"schema_version": 999}), encoding="utf-8")
    with pytest.raises(ValueError, match="unsupported schema_version"):
        store.load_payload()


def test_cold_start_on_existing_python_project(tmp_path):
    (tmp_path / "app.py").write_text(
        "def helper(x):\n    return x\n\ndef main(y):\n    return helper(y)\n",
        encoding="utf-8",
    )
    store = SemanticLayerStore(tmp_path)
    assert not (tmp_path / "app.py").read_text(encoding="utf-8").find("ailang") >= 0
    from ailang.adapter import parse_project
    init_project(tmp_path, parse_project(tmp_path))
    draft = store.load_draft()
    assert {f.name for f in draft.functions} == {"helper", "main"}
    # 宿主源码未被改动
    assert (tmp_path / "app.py").read_text(encoding="utf-8").startswith("def helper")
