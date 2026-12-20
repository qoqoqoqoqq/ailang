"""Agent Skill 包结构与脚本测试。"""

from __future__ import annotations

import io
import importlib.util
import json
import contextlib
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent / "skills" / "ailang"


def test_skill_md_frontmatter():
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n")
    head = text.split("---", 2)[1]
    assert "name: ailang" in head
    assert "description:" in head


def test_resources_exist():
    assert (SKILL_DIR / "scripts" / "ailang.py").exists()
    assert (SKILL_DIR / "references" / "diagnostic-codes.md").exists()
    assert (SKILL_DIR / "references" / "api-contract.md").exists()


def test_script_importable_and_parser():
    spec = importlib.util.spec_from_file_location(
        "ailang_skill_script", SKILL_DIR / "scripts" / "ailang.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    args = mod.build_parser().parse_args(["query", "--field", "effects", "--op", "contains", "--value", "network"])
    assert args.field == "effects"
    assert args.value == "network"


SPEC = importlib.util.spec_from_file_location(
    "ailang_skill_script", SKILL_DIR / "scripts" / "ailang.py"
)
SCRIPT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCRIPT)


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _fake_kernel(monkeypatch, captured):
    """替换 urllib：记录请求路径与 payload，返回固定 JSON。"""
    def fake_post(path, payload):
        captured.append(("POST", path, payload))
        return {"ok": True, "path": path}

    def fake_get(path):
        captured.append(("GET", path, None))
        return {"ok": True, "path": path}

    monkeypatch.setattr(SCRIPT, "_post", fake_post)
    monkeypatch.setattr(SCRIPT, "_get", fake_get)
    return captured


def _run(argv, monkeypatch):
    captured = _fake_kernel(monkeypatch, [])
    out = io.StringIO()
    args = SCRIPT.build_parser().parse_args(argv)
    with contextlib.redirect_stdout(out):
        args.func(args)
    return captured, json.loads(out.getvalue())


# ── 新增子命令：参数解析 ───────────────────────────────────────────────────

def test_parser_new_subcommands_exist():
    for cmd in ("symbols", "effect-rules", "drift-report", "ledger"):
        args = SCRIPT.build_parser().parse_args([cmd] + {
            "symbols": ["--before", "[]", "--after", "[]"],
            "effect-rules": [],
            "drift-report": ["--snapshots", "[]"],
            "ledger": ["--contract", '{"function":"f"}'],
        }[cmd])
        assert args.cmd == cmd


def test_ledger_parser_flags():
    base = ["ledger", "--contract", "{}"]
    assert SCRIPT.build_parser().parse_args(base).strict is True
    args = SCRIPT.build_parser().parse_args(base + ["--no-strict"])
    assert args.strict is False


def test_drift_report_parser_flags():
    base = ["drift-report", "--snapshots", "[]"]
    args = SCRIPT.build_parser().parse_args(
        base + ["--max-drifts", "0", "--no-fail-on-any-drift"]
    )
    assert args.max_drifts == 0
    assert args.fail_on_any_drift is False


# ── 新增子命令：HTTP 调用（假 urllib） ────────────────────────────────────

def test_cmd_symbols_posts_before_after(monkeypatch):
    captured, result = _run(
        ["symbols", "--before", '["a"]', "--after", '["a","b"]'], monkeypatch
    )
    assert captured == [
        ("POST", "/api/symbols", {"before": ["a"], "after": ["a", "b"]})
    ]
    assert result["path"] == "/api/symbols"


def test_cmd_effect_rules_get_and_match(monkeypatch):
    captured, _ = _run(["effect-rules"], monkeypatch)
    assert captured == [("GET", "/api/effect-rules", None)]

    captured, _ = _run(["effect-rules", "--match", "requests.get"], monkeypatch)
    assert captured == [
        ("POST", "/api/effect-rules/match", {"call_name": "requests.get"})
    ]


def test_cmd_drift_report_posts_payload(monkeypatch):
    captured, _ = _run(
        [
            "drift-report", "--snapshots", '[{"function":"f"}]',
            "--observed-source-hash", "sha", "--max-drifts", "1",
        ],
        monkeypatch,
    )
    method, path, payload = captured[0]
    assert (method, path) == ("POST", "/api/drift-report")
    assert payload["snapshots"] == [{"function": "f"}]
    assert payload["observed_source_hash"] == "sha"
    assert payload["max_drifts"] == 1
    assert payload["fail_on_any_drift"] is True
    assert "at_utc" not in payload  # 未指定则不下发，沿用内核默认


def test_cmd_ledger_posts_payload(monkeypatch):
    captured, _ = _run(
        [
            "ledger", "--contract", '{"function":"f"}',
            "--verifier-environments", '{"post":null}',
        ],
        monkeypatch,
    )
    method, path, payload = captured[0]
    assert (method, path) == ("POST", "/api/ledger")
    assert payload["contract"] == {"function": "f"}
    assert payload["verifier_environments"] == {"post": None}
    assert payload["strict"] is True
    assert "before" not in payload
