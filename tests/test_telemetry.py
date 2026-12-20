"""遥测模块测试：默认关闭、白名单、本地存储、可控。"""

from __future__ import annotations

import json

import pytest

from ailang.telemetry import (
    TelemetryEvent,
    TelemetryStore,
    config_path,
    events_path,
)


@pytest.fixture(autouse=True)
def isolated_telemetry(tmp_path, monkeypatch):
    monkeypatch.setenv("AILANG_TELEMETRY_DIR", str(tmp_path / "tele"))
    monkeypatch.delenv("AILANG_TELEMETRY", raising=False)


def test_disabled_by_default_does_not_write():
    store = TelemetryStore()
    assert store.enabled is False
    assert store.record(TelemetryEvent("parse")) is False
    assert not events_path().exists()
    assert store.count() == 0


def test_env_opt_in_enables_and_records():
    import os

    os.environ["AILANG_TELEMETRY"] = "1"
    store = TelemetryStore()
    assert store.enabled is True
    assert store.record(TelemetryEvent("parse", duration_ms=12, ok=True)) is True
    assert store.count() == 1
    event = store.export()[0]
    assert event["event"] == "parse"
    assert event["duration_ms"] == 12


def test_env_false_variants_disable():
    import os

    for val in ("0", "false", "no", "off", ""):
        os.environ["AILANG_TELEMETRY"] = val
        assert TelemetryStore().enabled is False


def test_config_opt_in(tmp_path):
    cfg = config_path()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(json.dumps({"enabled": True}), encoding="utf-8")
    assert TelemetryStore().enabled is True


def test_whitelist_excludes_sensitive_fields():
    event = TelemetryEvent("parse")
    data = event.to_dict()
    assert set(data) <= {"ts", "event", "duration_ms", "ok", "error_code", "model", "tokens"}
    assert "source" not in data and "path" not in data and "answer" not in data


def test_export_and_clear():
    import os

    os.environ["AILANG_TELEMETRY"] = "1"
    store = TelemetryStore()
    store.record(TelemetryEvent("a"))
    store.record(TelemetryEvent("b"))
    assert len(store.export()) == 2
    assert store.clear() == 2
    assert store.export() == []
    assert store.count() == 0


def test_corrupt_config_disables(tmp_path):
    cfg = config_path()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text("not json {", encoding="utf-8")
    assert TelemetryStore().enabled is False

    cfg.write_text(json.dumps(["not a dict"]), encoding="utf-8")
    assert TelemetryStore().enabled is False


def test_export_skips_blank_and_corrupt_lines():
    import os

    os.environ["AILANG_TELEMETRY"] = "1"
    store = TelemetryStore()
    path = events_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '\n{"event": "ok"}\nBAD JSON\n  \n{"event": "ok2"}\n', encoding="utf-8"
    )
    events = store.export()
    assert [e["event"] for e in events] == ["ok", "ok2"]
    assert store.clear() == 2
    assert store.clear() == 0  # 无文件时清空返回 0


def test_status_reports_local_only():
    store = TelemetryStore()
    status = store.status()
    assert status["enabled"] is False
    assert status["storage"] == "local-only"
    assert "event_count" in status
