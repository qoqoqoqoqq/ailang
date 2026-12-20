"""ROADMAP P1 级能力的 HTTP 内核集成测试（TDD）。

验证 6 项 P1 级能力经统一内核暴露为端点，业务口径与模块层一致、
零逻辑分叉：symbol 分类 / effect 规则 / 漂移报告 / 契约账本。
MCP 层是独立 stdio 入口（见 test_mcp_server.py），不占 HTTP。
"""
from __future__ import annotations

import pytest

fastapi_testclient = pytest.importorskip("fastapi.testclient")
TestClient = fastapi_testclient.TestClient

from ailang.server import app  # noqa: E402

client = TestClient(app)


# ── /api/symbols ────────────────────────────────────────────────────────────

def test_symbols_classifies_changes():
    before = ["ailang:python:a.py:get:function"]
    after = ["ailang:python:a.py:fetch:function"]
    r = client.post("/api/symbols", json={"before": before, "after": after})
    assert r.status_code == 200
    body = r.json()
    # list 输入无指纹证据 → 不判 renamed，退化为 added+removed。
    assert body["added"] == after
    assert body["removed"] == before
    assert body["renamed"] == []


def test_symbols_with_fingerprints_detects_rename():
    old = "ailang:python:a.py:get:function"
    new = "ailang:python:a.py:fetch:function"
    fp = ["a", "b", "c", "d"]
    r = client.post("/api/symbols", json={
        "before": {old: fp},
        "after": {new: ["a", "b", "c", "e"]},
    })
    assert r.status_code == 200
    assert r.json()["renamed"] == [f"{old}->{new}"]


# ── /api/effect-rules ───────────────────────────────────────────────────────

def test_effect_rules_list():
    r = client.get("/api/effect-rules")
    assert r.status_code == 200
    names = [e["name"] for e in r.json()["effects"]]
    assert "network" in names and "database" in names


def test_effect_rules_match():
    r = client.post("/api/effect-rules/match", json={"call_name": "requests.get"})
    assert r.status_code == 200
    assert "network" in r.json()["effects"]


# ── /api/drift-report ───────────────────────────────────────────────────────

def test_drift_report_from_check_drift():
    r = client.post("/api/drift-report", json={
        "snapshots": [
            {"function": "add", "semantic_hash": "h1", "source_path": "math.py",
             "source_hash": "h2", "update_succeeded": True},
        ],
        "at_utc": "2026-12-20T10:00:00Z",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["report"]["drift_count"] == 1
    assert body["report"]["file_counts"] == {"math.py": 1}
    assert body["report"]["affected_functions"] == ["add"]
    assert body["suite"]["passed"] is False  # 默认 fail_on_any_drift
    assert body["sarif"]["version"] == "2.1.0"
    assert body["sarif"]["runs"][0]["results"][0]["ruleId"] == "CONSISTENCY_DRIFT"


def test_drift_report_clean():
    r = client.post("/api/drift-report", json={
        "snapshots": [
            {"function": "add", "semantic_hash": "h1", "source_path": "math.py",
             "source_hash": "h1"},
        ],
    })
    assert r.status_code == 200
    assert r.json()["report"]["drift_count"] == 0
    assert r.json()["suite"]["passed"] is True


# ── /api/ledger ─────────────────────────────────────────────────────────────

def _contract_payload(**kw):
    payload = {
        "function": "fetch",
        "obligations": [{"name": "post", "state": "proved"}],
        "generated_in_separate_step": True,
        "cross_validated": True,
        "vacuous": False,
    }
    payload.update(kw)
    return payload


def test_ledger_reconcile_checked():
    r = client.post("/api/ledger", json={
        "contract": _contract_payload(),
        "verifier_environments": {"post": "ci"},
    })
    assert r.status_code == 200
    body = r.json()
    assert body["ledger"]["counts"] == {"checked": 1, "skipped": 0, "unknown": 0}
    assert body["diagnostics"] == []


def test_ledger_unknown_env_and_vacuity():
    r = client.post("/api/ledger", json={
        "contract": _contract_payload(vacuous=True),
        "verifier_environments": {},
    })
    assert r.status_code == 200
    body = r.json()
    assert body["ledger"]["counts"]["unknown"] == 1
    assert any(d["code"] == "VACUOUS_CONTRACT" for d in body["diagnostics"])


def test_ledger_detects_weakening():
    r = client.post("/api/ledger", json={
        "contract": _contract_payload(
            obligations=[{"name": "post", "state": "assumed"}]
        ),
        "verifier_environments": {"post": "ci"},
        "before": _contract_payload(),
    })
    assert r.status_code == 200
    assert any(d["code"] == "CONTRACT_WEAKENED" for d in r.json()["diagnostics"])


def test_ledger_rejects_invalid_state():
    r = client.post("/api/ledger", json={
        "contract": _contract_payload(
            obligations=[{"name": "post", "state": "bogus"}]
        ),
        "verifier_environments": {},
    })
    assert r.status_code == 400


def test_openapi_exposes_p1_endpoints():
    paths = client.get("/openapi.json").json()["paths"]
    for p in ("/api/symbols", "/api/effect-rules", "/api/drift-report", "/api/ledger"):
        assert p in paths
