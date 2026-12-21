"""多轮探索协议单测：动作解析/工具响应/轮次统计，全部用桩不调 API。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.run_speed import (  # noqa: E402
    parse_action, tool_response, group_context, load_source_index, NAV_BUDGET,
    estimate_context_tokens, ACTION_SYSTEM,
)
from experiments.explore_tasks import EXPLORE_TASKS  # noqa: E402


def test_parse_query_action():
    assert parse_action('{"action":"query","target":"make_key"}') == {
        "action": "query", "target": "make_key"}


def test_parse_answer_in_markdown():
    out = '好的：\n```json\n{"action":"answer","text":"最终答案文本"}\n```'
    assert parse_action(out) == {"action": "answer", "text": "最终答案文本"}


def test_parse_unknown_action_returns_none():
    assert parse_action('{"action":"teleport","target":"x"}') is None
    assert parse_action('not json at all') is None
    assert parse_action('') is None


def test_tool_response_query_hit_and_miss():
    src = {"make_key": ["1 def make_key():", "2     return 42"]}
    hit = tool_response({"action": "query", "target": "make_key"}, src, "BC")
    assert "def make_key" in hit
    miss = tool_response({"action": "query", "target": "nonexistent"}, src, "BC")
    assert "未找到" in miss


def test_tool_response_deps_group_a_blocked():
    out = tool_response({"action": "deps", "target": "classify_channel"}, {}, "A")
    assert "不可用" in out
    out2 = tool_response({"action": "deps", "target": "classify_channel"}, {}, "BC")
    assert "parse_channel_category" in out2 or "依赖" in out2


def test_group_context_no_leak():
    """BC 语境不得含答案结论词；义务名（如"限流异常分流约束"）不算答案，允许。"""
    bc = group_context("BC")
    for w in ("429", "子类", "配额耗尽", "RateLimited 子类", "PhoneAiError 子类"):
        assert w not in bc, w
    assert group_context("A") == ""


def test_budget_nav_is_smaller_than_full_compact():
    """BC2 (budgeted minimal map) must be strictly smaller than the old full
    compact context -- the token-overhead root cause (skill discipline)."""
    bc2 = group_context("BC2")
    bc = group_context("BC")
    assert len(bc2) < len(bc)
    assert len(bc2) // 4 < len(bc) // 4


def test_budget_nav_respects_budget_and_no_leak():
    from experiments.semantic_layer import render_budget_nav

    nav = render_budget_nav(NAV_BUDGET)
    assert nav.startswith("[ailang minimal nav]")
    assert len(nav) // 4 <= NAV_BUDGET
    for w in ("429", "子类", "配额耗尽", "RateLimited 子类"):
        assert w not in nav, w
    # No inlined contract/view sections: deps are hydrated on demand.
    assert "calls:" not in nav and "contract[" not in nav and "view[" not in nav


def test_first_turn_context_within_2500_tokens():
    """The injected context (system + nav map + question) is the quantity the
    budget discipline controls; it must stay under the 2500-token target."""
    q = EXPLORE_TASKS[0].question
    for group in ("B2", "BC", "BC2"):
        user = f"问题：{q}\n\n{group_context(group)}\n\n你现在可以开始探索。每轮只输出一个 JSON 动作。"
        assert estimate_context_tokens(ACTION_SYSTEM, user) <= 2500


def test_source_index_available_without_original_file():
    """Post-redaction workspaces must still run the speed experiment."""
    src = load_source_index()
    assert len(src) >= 25
    for name in ("classify_channel", "_fallback_or_raise", "parse_decision",
                 "translate_text", "make_key", "build_prompt"):
        assert name in src and src[name]


def test_explore_tasks_have_questions():
    assert len(EXPLORE_TASKS) >= 5
    assert all(t.question and t.task_id for t in EXPLORE_TASKS)
