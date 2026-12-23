"""P0-5 统一 HTTP 内核测试。"""

from __future__ import annotations

import pytest

fastapi_testclient = pytest.importorskip("fastapi.testclient")
TestClient = fastapi_testclient.TestClient

from ailang.server import app, _CACHE, _file_hash  # noqa: E402

client = TestClient(app)


@pytest.fixture
def sample_project(tmp_path):
    (tmp_path / "app.py").write_text(
        """
def helper(x):
    \"\"\"help.\"\"\"
    return x

def main(y):
    return helper(y)
""",
        encoding="utf-8",
    )
    return str(tmp_path)


@pytest.fixture(autouse=True)
def isolated_telemetry(tmp_path, monkeypatch):
    monkeypatch.setenv("AILANG_TELEMETRY_DIR", str(tmp_path / "tele"))
    monkeypatch.delenv("AILANG_TELEMETRY", raising=False)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_parse_and_query_dependency(sample_project):
    parsed = client.post("/api/parse", json={"root": sample_project})
    assert parsed.status_code == 200
    names = {f["name"] for f in parsed.json()["functions"]}
    assert names == {"helper", "main"}

    q = client.post(
        "/api/query",
        json={"root": sample_project, "field": "dependencies", "op": "contains", "value": "helper"},
    )
    assert q.status_code == 200
    assert [r["function_name"] for r in q.json()["results"]] == ["main"]


def test_parse_rejects_non_directory():
    r = client.post("/api/parse", json={"root": "/definitely/not/a/dir"})
    assert r.status_code == 400


@pytest.mark.parametrize(
    "language,filename,source,expected",
    [
        ("typescript", "app.ts", "function add(a: number, b: number) { return a + b; }", "add"),
        ("rust", "lib.rs", "fn add(a: i32, b: i32) -> i32 { a + b }", "add"),
        ("go", "main.go", "package main\nfunc add(a int, b int) int { return a + b }", "add"),
        ("c", "app.c", "int add(int a, int b) { return a + b; }", "add"),
    ],
)
def test_parse_multilang_explicit(tmp_path, language, filename, source, expected):
    (tmp_path / filename).write_text(source, encoding="utf-8")
    r = client.post(
        "/api/parse", json={"root": str(tmp_path), "language": language}
    )
    assert r.status_code == 200
    assert expected in {f["name"] for f in r.json()["functions"]}


def test_parse_auto_detects_mixed_project(tmp_path):
    (tmp_path / "app.py").write_text("def py_fn(x):\n    return x\n", encoding="utf-8")
    (tmp_path / "app.ts").write_text("function ts_fn(a: number) { return a; }", encoding="utf-8")
    r = client.post("/api/parse", json={"root": str(tmp_path)})
    assert r.status_code == 200
    names = {f["name"] for f in r.json()["functions"]}
    assert {"py_fn", "ts_fn"} <= names


def test_parse_auto_mixed_project_is_deterministic(tmp_path):
    """回归：混合项目解析不得依赖 set 遍历顺序（历史 Heisenbug）。"""
    (tmp_path / "app.py").write_text("def py_fn(x):\n    return x\n", encoding="utf-8")
    (tmp_path / "app.ts").write_text("function ts_fn(a: number) { return a; }", encoding="utf-8")
    for _ in range(5):
        r = client.post("/api/parse", json={"root": str(tmp_path)})
        assert {"py_fn", "ts_fn"} <= {f["name"] for f in r.json()["functions"]}


def test_parse_rejects_invalid_language(sample_project):
    r = client.post("/api/parse", json={"root": sample_project, "language": "cobol"})
    assert r.status_code == 400


def test_parse_persists_and_query_survives_restart(tmp_path, monkeypatch):
    """persist=True 落盘后，清空内存缓存（模拟重启）仍能 query。"""
    (tmp_path / "app.py").write_text(
        "def helper(x):\n    return x\n\ndef main(y):\n    return helper(y)\n",
        encoding="utf-8",
    )
    parsed = client.post("/api/parse", json={"root": str(tmp_path), "persist": True})
    assert parsed.status_code == 200
    assert (tmp_path / ".ailang" / "semantic-layer.json").is_file()
    assert (tmp_path / ".ailang" / "semantic-layer.md").is_file()

    monkeypatch.setattr("ailang.server._CACHE", {})  # 模拟服务重启
    q = client.post(
        "/api/query",
        json={"root": str(tmp_path), "field": "dependencies", "op": "contains", "value": "helper"},
    )
    assert q.status_code == 200
    assert [r["function_name"] for r in q.json()["results"]] == ["main"]


def test_query_invalid_field(sample_project):
    client.post("/api/parse", json={"root": sample_project})
    r = client.post(
        "/api/query",
        json={"field": "bogus", "op": "contains", "value": "x"},
    )
    assert r.status_code == 400


def test_check_drift_reports_mismatch():
    r = client.post(
        "/api/check-drift",
        json={
            "snapshots": [
                {
                    "function": "f",
                    "semantic_hash": "old",
                    "source_path": "app.py",
                    "source_hash": "new",
                    "update_succeeded": True,
                }
            ],
            "observed_source_hash": "new",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["has_drift"] is True
    assert body["diagnostics"][0]["code"] == "CONSISTENCY_DRIFT"


def test_check_drift_no_drift_when_hashes_match():
    r = client.post(
        "/api/check-drift",
        json={
            "snapshots": [
                {
                    "function": "f",
                    "semantic_hash": "same",
                    "source_path": "app.py",
                    "source_hash": "same",
                }
            ]
        },
    )
    assert r.json()["has_drift"] is False


def test_check_drift_per_file_ledger_locates_affected_functions():
    """逐文件账本：精确指向变化文件、给出结构化 metadata，无关文件不误报。"""
    r = client.post(
        "/api/check-drift",
        json={
            "snapshots": [
                {"function": "add", "semantic_hash": "h1", "source_path": "math.py",
                 "source_hash": "h1", "update_succeeded": True},
                {"function": "sub", "semantic_hash": "k1", "source_path": "util.py",
                 "source_hash": "k1", "update_succeeded": True},
            ],
            "per_file_observed": {"math.py": "h2", "util.py": "k1", "readme.md": "x"},
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["has_drift"] is True
    assert body["drift_count"] == 1
    diag = body["diagnostics"][0]
    assert diag["metadata"]["path"] == "math.py"
    assert diag["metadata"]["affected_functions"] == ["add"]
    assert diag["metadata"]["stale_signal"] == "update_reported_success_but_drifted"


def test_budget_endpoint_selects_within_budget(sample_project):
    """预算端点：复用已 parse 的草案，选中项绝不突破预算。"""
    client.post("/api/parse", json={"root": sample_project})
    r = client.post("/api/budget", json={"root": sample_project, "budget": 0})
    assert r.status_code == 200
    body = r.json()
    assert body["estimated_tokens"] <= 0
    assert body["selected"] == []

    r = client.post("/api/budget", json={"root": sample_project, "budget": 1000})
    body = r.json()
    assert body["estimated_tokens"] <= 1000
    assert {s["name"] for s in body["selected"]} == {"helper", "main"}


def test_budget_endpoint_query_hit_changes_ranking(sample_project):
    """查询命中作为 personalization 语义字段加分，改变排名顺序。"""
    client.post("/api/parse", json={"root": sample_project})
    base = client.post("/api/budget", json={"root": sample_project, "budget": 1000}).json()
    hit = client.post("/api/budget", json={
        "root": sample_project, "budget": 1000,
        "query": {"field": "function_name", "op": "equals", "value": "helper"},
    }).json()
    # 命中 helper 后它应排在更前（或至少不变后）。
    names_base = [s["name"] for s in base["selected"]]
    names_hit = [s["name"] for s in hit["selected"]]
    assert names_hit.index("helper") <= names_base.index("helper")
    assert hit["selected"][0]["name"] == "helper"
    assert hit["selected"][0]["query_hit"] is True
    assert all(s["query_hit"] is False for s in hit["selected"][1:])


def test_schema_endpoint_renders_context(sample_project):
    """schema 端点：三级 inclusion 输出稳定 XML，minimal 不含 effects 分区。"""
    client.post("/api/parse", json={"root": sample_project})
    r = client.post("/api/schema", json={"root": sample_project, "inclusion": "minimal"})
    assert r.status_code == 200
    body = r.json()
    assert body["inclusion"] == "minimal"
    assert "<ailang_context" in body["xml"]
    assert "<skeleton>" in body["xml"]
    assert "<effects>" not in body["xml"]
    # 确定性：同参数两次渲染一致
    r2 = client.post("/api/schema", json={"root": sample_project, "inclusion": "minimal"})
    assert r2.json()["xml"] == body["xml"]


def test_schema_endpoint_hydrate_by_name(sample_project):
    """按函数名 hydrate：返回 <hydrated_function>，未知名字报 404。"""
    client.post("/api/parse", json={"root": sample_project})
    r = client.post("/api/schema", json={"root": sample_project, "hydrate": "helper"})
    assert r.status_code == 200
    assert "<hydrated_function" in r.json()["xml"]
    assert 'name="helper"' in r.json()["xml"]

    bad = client.post("/api/schema", json={"root": sample_project, "hydrate": "nope"})
    assert bad.status_code == 404


def test_schema_endpoint_rejects_invalid_inclusion(sample_project):
    client.post("/api/parse", json={"root": sample_project})
    r = client.post("/api/schema", json={"root": sample_project, "inclusion": "bogus"})
    assert r.status_code == 400


def test_schema_endpoint_max_functions_caps_xml(sample_project):
    """schema 端点按 max_functions 裁剪，并暴露 selected/total 计数。"""
    client.post("/api/parse", json={"root": sample_project})
    full = client.post("/api/schema", json={"root": sample_project, "inclusion": "minimal"})
    capped = client.post(
        "/api/schema",
        json={"root": sample_project, "inclusion": "minimal", "max_functions": 1},
    )
    assert capped.status_code == 200
    body = capped.json()
    assert body["total_functions"] == 2
    assert body["selected_functions"] == 1
    assert body["xml"].count("<function ") == 1
    assert len(body["xml"]) < len(full.json()["xml"])


def test_schema_endpoint_rejects_invalid_max_functions(sample_project):
    client.post("/api/parse", json={"root": sample_project})
    assert client.post(
        "/api/schema", json={"root": sample_project, "max_functions": 0}
    ).status_code == 422


def test_openapi_contract_available():
    r = client.get("/openapi.json")
    assert r.status_code == 200
    paths = r.json()["paths"]
    assert "/api/parse" in paths and "/api/query" in paths


def test_telemetry_status_default_off():
    r = client.get("/api/telemetry/status")
    assert r.status_code == 200
    assert r.json()["enabled"] is False
    assert r.json()["storage"] == "local-only"


def test_telemetry_records_when_enabled(tmp_path, monkeypatch):
    monkeypatch.setenv("AILANG_TELEMETRY", "1")
    project = tmp_path / "p"
    project.mkdir()
    (project / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    client.post("/api/parse", json={"root": str(project)})
    client.post("/api/query", json={"root": str(project), "field": "function_name", "op": "equals", "value": "f"})

    exp = client.get("/api/telemetry/export").json()
    assert exp["count"] == 2
    assert {e["event"] for e in exp["events"]} == {"parse", "query"}
    assert all(e["ok"] is True for e in exp["events"])


def test_telemetry_records_error_code(tmp_path, monkeypatch):
    monkeypatch.setenv("AILANG_TELEMETRY", "1")
    client.post("/api/parse", json={"root": "/no/such/dir"})
    exp = client.get("/api/telemetry/export").json()
    assert exp["events"][0]["error_code"] == "NOT_A_DIRECTORY"
    assert exp["events"][0]["ok"] is False


def test_telemetry_clear(tmp_path, monkeypatch):
    monkeypatch.setenv("AILANG_TELEMETRY", "1")
    project = tmp_path / "p"
    project.mkdir()
    (project / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    client.post("/api/parse", json={"root": str(project)})
    assert client.delete("/api/telemetry/clear").json()["removed"] == 1
    assert client.get("/api/telemetry/export").json()["count"] == 0


def test_query_without_parse_returns_400(monkeypatch):
    monkeypatch.setattr("ailang.server._CACHE", {})
    r = client.post("/api/query", json={"field": "function_name", "op": "equals", "value": "x"})
    assert r.status_code == 400


def test_query_unparsed_root_returns_404():
    r = client.post(
        "/api/query",
        json={"root": "/never/parsed/path", "field": "function_name", "op": "equals", "value": "x"},
    )
    assert r.status_code == 404


def test_query_invalid_op(sample_project):
    client.post("/api/parse", json={"root": sample_project})
    r = client.post(
        "/api/query",
        json={"root": sample_project, "field": "function_name", "op": "bogus", "value": "x"},
    )
    assert r.status_code == 400


def test_query_uses_latest_cache_when_root_omitted(sample_project):
    client.post("/api/parse", json={"root": sample_project})
    r = client.post(
        "/api/query",
        json={"field": "function_name", "op": "equals", "value": "helper"},
    )
    assert r.status_code == 200
    assert [x["function_name"] for x in r.json()["results"]] == ["helper"]


def test_main_starts_uvicorn(monkeypatch):
    import ailang.server as srv

    called = {}
    monkeypatch.setattr("sys.argv", ["ailang-server", "--host", "0.0.0.0", "--port", "9999"])
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: called.update(kw))
    srv.main()
    assert called == {"host": "0.0.0.0", "port": 9999}


def test_file_hash_deterministic(tmp_path):
    f = tmp_path / "a.py"
    f.write_text("x=1", encoding="utf-8")
    assert _file_hash(f) == _file_hash(str(f))
    assert len(_file_hash(f)) == 64
