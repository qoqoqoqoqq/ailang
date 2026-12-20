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


def test_openapi_contract_available():
    r = client.get("/openapi.json")
    assert r.status_code == 200
    paths = r.json()["paths"]
    assert "/api/parse" in paths and "/api/query" in paths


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
