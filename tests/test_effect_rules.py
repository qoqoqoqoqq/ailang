"""P1-4「effect 规则外置」核心模块测试（TDD）。

硬约束：规则文件格式可读、纯标准库解析、无新依赖；match 必须与
adapter._EFFECT_HINTS 的「调用名 → effect 类别」行为对齐，别名归一化与
budget._effect_categories 同口径；load 开销极小（POC 验证替代子进程方案可行）。
"""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
import time
from pathlib import Path

import pytest

from ailang.adapter import _EFFECT_HINTS, _infer_effects
from ailang.budget import _effect_categories
from ailang.effect_rules import EffectRuleSet


def _ground_truth(call_name: str) -> set[str]:
    """用 adapter 原逻辑算 ground truth（对任意语句节点 walk）。"""
    tree = ast.parse(f"{call_name}()")
    return set(_infer_effects(tree.body[0]))


# ---- 默认规则加载 ----

def test_load_default_rules_shape():
    rules = EffectRuleSet.load()
    assert [r.name for r in rules.rules] == list(_EFFECT_HINTS)
    assert all(r.hints for r in rules.rules)


def test_to_dict_mirrors_file_format():
    data = EffectRuleSet.load().to_dict()
    assert set(data) == {"effects"}
    assert data["effects"][0]["name"] == "network"
    assert "fetch" in data["effects"][0]["hints"]


# ---- 大小写与别名 ----

def test_match_is_case_insensitive():
    rules = EffectRuleSet.load()
    assert rules.match("FETCH") == ("network",)
    assert rules.match("Requests.Get") == ("network",)
    assert rules.match("EXECUTE") == ("database",)


def test_match_alias_normalization_like_budget():
    rules = EffectRuleSet.load()
    for raw in ("DATABASE_READ", "DatabaseRead", "NETWORK_TIMEOUT"):
        expected = tuple(_effect_categories((raw,)))
        assert rules.match(raw) == expected, (raw, expected)


# ---- 与硬编码口径对齐 ----

def test_rules_align_with_adapter_hints():
    rules = EffectRuleSet.load()
    checked = 0
    for _effect, hints in _EFFECT_HINTS.items():
        for hint in hints:
            expected = _ground_truth(hint)
            assert expected, hint  # 每个 hint 至少命中一个 effect
            assert set(rules.match(hint)) == expected, (hint, expected)
            checked += 1
    assert checked >= 40


def test_match_dedups_and_preserves_order():
    rules = EffectRuleSet.load()
    assert rules.match("execute execute query") == ("database",)
    assert rules.match("GET get fetch") == ("network",)
    assert rules.match("execute GET") == ("network", "database")


# ---- 从遗留结构构造 ----

def test_from_legacy_hints_equals_loaded_rules():
    legacy = EffectRuleSet.from_legacy_hints(_EFFECT_HINTS)
    assert legacy == EffectRuleSet.load()
    assert isinstance(legacy.rules[0].hints, tuple)


# ---- POC 开销 ----

def test_load_overhead_under_50ms():
    start = time.perf_counter()
    EffectRuleSet.load()
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert elapsed_ms < 50, f"load took {elapsed_ms:.1f}ms"


# ---- 边界 ----

def test_empty_rules_file_raises(tmp_path: Path):
    path = tmp_path / "effects.yaml"
    path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError):
        EffectRuleSet.load(path)


def test_malformed_rules_file_raises(tmp_path: Path):
    path = tmp_path / "effects.yaml"
    path.write_text("not: a: rules file\n", encoding="utf-8")
    with pytest.raises(ValueError):
        EffectRuleSet.load(path)


def test_load_custom_path(tmp_path: Path):
    path = tmp_path / "effects.yaml"
    path.write_text(
        "effects:\n  - name: only\n    hints: [ping, probe]\n",
        encoding="utf-8",
    )
    rules = EffectRuleSet.load(path)
    assert [r.name for r in rules.rules] == ["only"]
    assert rules.match("PING") == ("only",)


def test_match_unknown_call_returns_empty():
    assert not EffectRuleSet.load().match("custom_local_helper")


def test_ruleset_is_frozen():
    rules = EffectRuleSet.load()
    with pytest.raises(FrozenInstanceError):
        rules.rules = ()
