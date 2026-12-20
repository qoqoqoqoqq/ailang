"""多语言语义骨架 adapter 测试（TS / Rust / Go）。"""

from __future__ import annotations

import pytest

from ailang.adapter import FunctionDraft
from ailang.crosslang import HostLanguage
from ailang.multilang import (
    ContractEnricher,
    language_for_suffix,
    parse_project,
    parse_source,
)


TS_SRC = """
/** Adds two numbers */
function add(a: number, b: number): number { return a + b; }

const fetchUser = async (url: string) => {
  const r = await fetch(url);
  return r.json();
};
"""

RUST_SRC = """
/// Adds two numbers
fn add(a: i32, b: i32) -> i32 { a + b }

pub async fn fetch(url: &str) {
    let r = reqwest::get(url).await;
}
"""

GO_SRC = """
package main

// Adds two numbers
func add(a int, b int) int { return a + b }

func fetch(url string) {
    resp, err := http.Get(url)
    _ = resp
    _ = err
}
"""

C_SRC = """
/// Adds two numbers
int add(int a, int b) { return a + b; }

/* logs a message */
void log_msg(const char *s) {
    printf("%s", s);
}

static int helper(int x) { return x * 2; }
"""


@pytest.mark.parametrize(
    "suffix,expected",
    [
        (".ts", HostLanguage.TYPESCRIPT),
        (".tsx", HostLanguage.TYPESCRIPT),
        (".rs", HostLanguage.RUST),
        (".go", HostLanguage.GO),
        (".c", HostLanguage.C),
        (".h", HostLanguage.C),
        (".py", None),
        (".js", None),
    ],
)
def test_language_for_suffix(suffix, expected):
    assert language_for_suffix(suffix) == expected


def test_parse_typescript_functions_deps_effects_docstring():
    drafts = {d.name: d for d in parse_source(TS_SRC, HostLanguage.TYPESCRIPT, "app.ts")}
    assert set(drafts) == {"add", "fetchUser"}
    add = drafts["add"]
    assert add.params == ("a", "b")
    assert add.docstring == "Adds two numbers"
    assert add.line == 3
    assert add.origin == "app.ts"
    fetch = drafts["fetchUser"]
    assert fetch.params == ("url",)
    assert "fetch" in fetch.dependencies
    assert "network" in fetch.effects


def test_parse_rust_functions_deps_effects_docstring():
    drafts = {d.name: d for d in parse_source(RUST_SRC, HostLanguage.RUST, "lib.rs")}
    assert set(drafts) == {"add", "fetch"}
    add = drafts["add"]
    assert add.params == ("a", "b")
    assert add.docstring == "Adds two numbers"
    fetch = drafts["fetch"]
    assert "reqwest::get" in fetch.dependencies
    assert "network" in fetch.effects


def test_parse_go_functions_deps_effects_docstring():
    drafts = {d.name: d for d in parse_source(GO_SRC, HostLanguage.GO, "main.go")}
    assert set(drafts) == {"add", "fetch"}
    add = drafts["add"]
    assert add.params == ("a", "b")
    assert add.docstring == "Adds two numbers"
    fetch = drafts["fetch"]
    assert "http.Get" in fetch.dependencies
    assert "network" in fetch.effects


def test_parse_c_functions_deps_effects_docstring():
    drafts = {d.name: d for d in parse_source(C_SRC, HostLanguage.C, "app.c")}
    assert set(drafts) == {"add", "log_msg", "helper"}
    add = drafts["add"]
    assert add.params == ("a", "b")
    assert add.docstring == "Adds two numbers"
    assert add.line == 3
    log = drafts["log_msg"]
    assert log.params == ("s",)
    assert "printf" in log.dependencies
    assert "network" not in log.effects
    helper = drafts["helper"]
    assert helper.params == ("x",)


def test_parse_project_filters_suffixes_and_skips_node_modules(tmp_path):
    (tmp_path / "app.ts").write_text(TS_SRC, encoding="utf-8")
    (tmp_path / "lib.rs").write_text(RUST_SRC, encoding="utf-8")
    (tmp_path / "main.go").write_text(GO_SRC, encoding="utf-8")
    nm = tmp_path / "node_modules"
    nm.mkdir()
    (nm / "dep.ts").write_text("function ignored() {}", encoding="utf-8")

    ts_draft = parse_project(tmp_path, HostLanguage.TYPESCRIPT)
    assert ts_draft.files_scanned == 1
    assert {f.name for f in ts_draft.functions} == {"add", "fetchUser"}
    assert "ignored" not in {f.name for f in ts_draft.functions}

    go_draft = parse_project(tmp_path, HostLanguage.GO)
    assert go_draft.files_scanned == 1
    assert {f.name for f in go_draft.functions} == {"add", "fetch"}

    ir = ts_draft.semantic_ir()
    assert ir.emit(HostLanguage.TYPESCRIPT, "add") == "function add(a, b) {}"


def test_parse_c_project_and_emit(tmp_path):
    (tmp_path / "app.c").write_text(C_SRC, encoding="utf-8")
    (tmp_path / "ignored.txt").write_text("not c", encoding="utf-8")
    draft = parse_project(tmp_path, HostLanguage.C)
    assert draft.files_scanned == 1
    assert {f.name for f in draft.functions} == {"add", "log_msg", "helper"}
    ir = draft.semantic_ir()
    assert ir.emit(HostLanguage.C, "add") == "void add(a, b) {}"


def test_unsupported_language_raises_value_error():
    with pytest.raises(ValueError, match="unsupported"):
        from ailang.multilang import _ts_language
        _ts_language(HostLanguage.PYTHON)


def test_contract_enricher_is_extension_point():
    with pytest.raises(NotImplementedError):
        ContractEnricher().enrich(
            FunctionDraft("f", (), (), (), "", "x", 1), "prompt"
        )
