"""explore_tasks.judge_explore 判定器单测 + 防泄露检查。"""
from __future__ import annotations

import pytest

from experiments.explore_tasks import EXPLORE_TASKS, judge_explore

POSITIVE = {
    "E1": "缓存键由 make_key 生成，存入 ai_judgment_cache，命中后返回前 parse 仍然执行，命中不跳过校验。",
    "E2": "配额耗尽抛 CloudAiBudgetExhausted，继承 PhoneAiRateLimited。_fallback_or_raise 里 429 限流异常会阻止兜底。",
    "E3": "清洗用 _scrub，翻译响应由 _parse_translation 解析，输入长度受 MAX_TRANSLATE_CHARS 限制。",
    "E4": "调用链：classify_risky -> build_prompt -> _fallback_or_raise -> parse_decision。",
}

NEGATIVE = {
    "E1": "缓存直接返回，没有键生成。",  # 缺符号
    "E2": "抛 SomeError，继承自 Exception，没有兜底机制。",  # 缺符号
}


@pytest.mark.parametrize("tid", list(POSITIVE))
def test_positive(tid):
    ok, checks = judge_explore(tid, POSITIVE[tid])
    assert ok, checks


@pytest.mark.parametrize("tid", list(NEGATIVE))
def test_negative(tid):
    ok, _ = judge_explore(tid, NEGATIVE[tid])
    assert not ok


def test_no_answer_leak_in_semantic_layer():
    """语义层/裸清单不得包含判定要点词组的答案结论（如"429 不兜底"）。"""
    from experiments.semantic_layer import render_compact, render_bare_list
    for text in (render_compact(), render_bare_list()):
        assert "不兜底" not in text
        assert "仍然执行" not in text
        assert "阻止" not in text
