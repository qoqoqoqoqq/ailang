"""P0-4 真实 Python adapter 测试。"""

from __future__ import annotations

import ast

from ailang.adapter import (
    FunctionDraft,
    _call_name,
    _extract_functions,
    _infer_effects,
    parse_project,
)
from ailang.crosslang import HostLanguage


def test_call_name_simple_and_attribute():
    simple = ast.parse("f(1)").body[0].value
    assert _call_name(simple) == "f"
    attr = ast.parse("obj.method(1)").body[0].value
    assert _call_name(attr) == "obj.method"
    nested = ast.parse("mod.sub.f(1)").body[0].value
    assert _call_name(nested) == "mod.sub.f"


def test_infer_effects_detects_network_and_raise():
    node = ast.parse(
        """
def fetch(url):
    resp = requests.get(url)
    if not resp.ok:
        raise RuntimeError('bad')
    return resp.json()
"""
    ).body[0]
    effects = _infer_effects(node)
    assert "network" in effects
    assert "raise" in effects


def test_extract_functions_params_deps_docstring():
    tree = ast.parse(
        '''
def add(a, b):
    """Add two numbers."""
    return helper(a, b)
'''
    )
    drafts = _extract_functions(tree, "mod.py")
    assert len(drafts) == 1
    d = drafts[0]
    assert d.name == "add"
    assert d.params == ("a", "b")
    assert "helper" in d.dependencies
    assert d.docstring == "Add two numbers."
    assert d.origin == "mod.py"
    assert d.line == 2


def test_extract_methods_skips_self_cls():
    tree = ast.parse(
        """
class C:
    def m(self, x):
        return x
    @classmethod
    def cm(cls, y):
        return y
"""
    )
    drafts = {d.name: d for d in _extract_functions(tree, "m.py")}
    assert drafts["m"].params == ("x",)
    assert drafts["cm"].params == ("y",)


def test_project_draft_to_index_and_ir(tmp_path):
    src = tmp_path / "app.py"
    src.write_text(
        """
def leaf(x):
    return x + 1

def top(x):
    return leaf(x)
""",
        encoding="utf-8",
    )
    draft = parse_project(tmp_path)
    assert draft.files_scanned == 1
    assert {f.name for f in draft.functions} == {"leaf", "top"}

    idx = draft.project_index()
    from ailang.query import Query, QueryField, QueryOperator

    found = idx.query(
        Query(QueryField.DEPENDENCIES, QueryOperator.CONTAINS, "leaf")
    )
    assert [r.function_name for r in found] == ["top"]

    ir = draft.semantic_ir()
    assert "def leaf(x): ..." == ir.emit(HostLanguage.PYTHON, "leaf")


def test_parse_project_skips_venv_and_records_syntax_error(tmp_path):
    (tmp_path / "good.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    venv = tmp_path / ".venv"
    venv.mkdir()
    (venv / "ignored.py").write_text("def nope():\n    return 2\n", encoding="utf-8")
    (tmp_path / "bad.py").write_text("def broken(:\n  pass\n", encoding="utf-8")

    draft = parse_project(tmp_path)
    names = {f.name for f in draft.functions}
    assert "ok" in names
    assert "nope" not in names  # venv 被跳过
    assert any("bad.py" in e for e in draft.parse_errors)
    assert draft.to_dict()["files_scanned"] == 1  # 语法错误文件不计入成功扫描


def test_call_name_subscription_returns_empty():
    # 调用目标既不是 Name 也不是 Attribute（如 f[0](...)）→ 返回空串
    node = ast.parse("f[0](1)").body[0].value
    assert _call_name(node) == ""


def test_max_files_limit(tmp_path):
    for i in range(3):
        (tmp_path / f"m{i}.py").write_text(f"def f{i}():\n    pass\n", encoding="utf-8")
    draft = parse_project(tmp_path, max_files=1)
    assert draft.files_scanned == 1
    assert len(draft.functions) == 1


def test_reject_non_directory(tmp_path):
    f = tmp_path / "file.py"
    f.write_text("x=1", encoding="utf-8")
    try:
        parse_project(f)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for a file path")
