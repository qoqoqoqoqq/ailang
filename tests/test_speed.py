"""多轮探索协议单测：动作解析/工具响应/轮次统计，全部用桩不调 API。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.run_speed import parse_action, tool_response, group_context  # noqa: E402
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


def test_explore_tasks_have_questions():
    assert len(EXPLORE_TASKS) >= 5
    assert all(t.question and t.task_id for t in EXPLORE_TASKS)
