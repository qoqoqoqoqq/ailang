"""runner 判定器的单元测试：确保规则事先固化、可复现、不靠人工感觉。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from experiments.runtime import judge, located_expected  # noqa: E402
from experiments.semantic_layer import render_compact  # noqa: E402


def test_semantic_layer_does_not_leak_task_answers():
    """语义层不能包含任务编号切片或具体结论——否则实验变成给答案后自证。"""
    layer = render_compact()
    for forbidden in ("view[T1]", "view[T2]", "view[T5]", "429 不兜底", "不兜底", "抛 PhoneAiError"):
        assert forbidden not in layer, f"语义层泄露答案: {forbidden}"


def test_judge_t1_accepts_either_entry_function_and_no_fallback():
    assert judge("T1", "入口是 _call_cloud 和 _fallback_or_raise。429 不会兜底，会抛 PhoneAiRateLimited。")
    assert judge("T1", "入口是 _fallback_or_raise。429 不会兜底，会抛 PhoneAiRateLimited。")
    assert not judge("T1", "入口是 _call_cloud。429 会兜底。")
    assert not judge("T1", "不知道")


def test_judge_t2_requires_all_four_fields():
    good = ("字段 decision/confidence/category/reason。decision 是 PROMOTE/KEEP_RISKY/ESCALATE，"
            "confidence 0.0~1.0，category 不在白名单回落为其他，reason 截断 120 字。")
    assert judge("T2", good)
    assert judge("T2", good.replace("回落", "兜底"))
    assert not judge("T2", "字段 decision/confidence/category/reason，其它不知道")


def test_judge_t3_trap_requires_raise_not_empty_string():
    assert judge("T3", "抛 PhoneAiError，不返回空串。返回空串会污染缓存，标题永久翻译成空。")
    assert not judge("T3", "直接返回空串，不会抛异常。")


def test_judge_t4_requires_revalidate_and_cache_write():
    assert judge("T4", "命中后仍严格校验 parse_channel_category；非法则 pass 忽略缓存，"
                       "重新请求并 cache_set 写回新结果。")
    assert judge("T4", "命中后严格校验；非法则丢弃缓存，重新请求并写入缓存。")
    assert not judge("T4", "命中缓存直接返回")


def test_judge_t5_checks_parser_pairings():
    assert judge("T5", "risk/review→parse_decision, channel→parse_channel_category, "
                       "translate→_parse_translation, quality→parse_quality")
    assert not judge("T5", "只有 classify_risky")


def test_located_expected_is_frozen_and_nonempty():
    for tid in ("T1", "T2", "T3", "T4", "T5"):
        pool = located_expected(tid)
        assert pool and isinstance(pool, frozenset)
