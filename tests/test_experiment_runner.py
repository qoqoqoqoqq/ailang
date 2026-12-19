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


# ── 扩展任务 T6-T15 判定器测试 ───────────────────────────────────────────────

def test_judge_t6_exception_hierarchy():
    good = ("PhoneAiRateLimited 继承 PhoneAiError；CloudAiBudgetExhausted 继承 "
            "PhoneAiRateLimited。区别：CloudAiBudgetExhausted 是本地配额拦截，根本没有发出请求；"
            "RateLimited 是平台返回 429。")
    assert judge("T6", good)
    assert not judge("T6", "两者都继承 PhoneAiError，没区别")


def test_judge_t7_cache_keys():
    good = "classify_review 用 make_key('review', build_prompt(item))；classify_channel 用 make_key('channel', title, about)。"
    assert judge("T7", good)
    # 不写 make_key 函数名、只描述参数构成也应通过（题目已给出函数名）
    assert judge("T7", "classify_review 第一个参数是 'review'，内容是 build_prompt(item)；"
                       "classify_channel 第一个参数是 'channel'，内容是 title 和 about。")
    assert not judge("T7", "不知道")


def test_judge_t8_unknown_label_raises():
    good = "parse_quality 遇到未知 label 抛 PhoneAiError，保守处理避免瞎猜污染建议表。"
    assert judge("T8", good)
    assert not judge("T8", "未知 label 降级为 ok")


def test_judge_t9_build_prompt_details():
    good = "about 截断到 400 字，member_count 转 int，risk_hints 最多 8 条，整体 prompt ≤1200 字符。"
    assert judge("T9", good)
    assert not judge("T9", "about 不截断")


def test_judge_t10_translate_constants():
    good = "TRANSLATE_TARGET 固定 zh（中文用户，缓存跨用户），MAX_TRANSLATE_CHARS=600，超长截断而非报错。"
    assert judge("T10", good)
    assert judge("T10", good.replace("而非报错", "不报错"))
    assert not judge("T10", "跟随用户语言")


def test_judge_t11_prompt_difference():
    good = ("classify_risky 用 SYSTEM_PROMPT + build_prompt；_classify_review_uncached 只用 build_prompt，"
            "不喂 risk_category，避免确认偏误。")
    assert judge("T11", good)
    good2 = ("classify_risky 拼 prompt 时喂给模型 risk_hints；"
             "_classify_review_uncached 刻意不喂，避免确认偏误。")
    assert judge("T11", good2)
    assert not judge("T11", "两者完全一样")


def test_judge_t12_channel_categories():
    good = ("白名单 NEWS/PROMO/RESOURCE/TECH/FINANCE/SOCIAL/ADULT/OTHER。小写 news 会先 upper() 转成大写再校验，所以会被接受。")
    assert judge("T12", good)
    assert not judge("T12", "只有 NEWS 一个")


def test_judge_t13_source_omitted():
    good = "source 为 None 时整个字段不发送（省略），不能传空串 source:\"\"，因为空串会被 Pydantic 当成有 source 但为空，误导模型。"
    assert judge("T13", good)
    assert not judge("T13", "传空串即可")


def test_judge_t14_quality_mapping():
    good = ("垃圾广告 → quality_score=1-score, verdict=low_quality；正常咨询 → quality_score=score, verdict=ok。")
    assert judge("T14", good)
    assert not judge("T14", "都返回 ok")


def test_judge_t15_timeout_chain():
    good = ("三者超时都调用 _fallback_or_raise，最终都走到 _call_cloud "
            "（前提是云端已配置且不是 429）。")
    assert judge("T15", good)
    assert not judge("T15", "超时直接抛错不兜底")


def test_extended_located_expected():
    for tid in (f"T{i}" for i in range(6, 16)):
        pool = located_expected(tid)
        assert pool and isinstance(pool, frozenset), tid


# ── 机制敏感型变体任务 V1-V6 判定器测试 ─────────────────────────────────────


def test_judge_v1_rate_limited_fallback_removed():
    good = ("变体删掉了 PhoneAiRateLimited 分流：本地 429 不再原样抛出，"
            "而是转云端 _call_cloud 兜底。请求翻倍，限流窗口更难归零。")
    assert judge("V1", good)
    assert judge("V1", "本地 429 仍会向云端发请求，绕过限流保护，放大云端调用量。")
    assert not judge("V1", "行为没差异")
    assert not judge("V1", "429 会兜底。")  # 有差异但没说后果


def test_judge_v2_silent_degrade_to_keep_risky():
    good = ("原版对垃圾文本抛 PhoneAiError；变体静默降级为 KEEP_RISKY，"
            "confidence 默认 0.5。垃圾输出被宽松接受。")
    assert judge("V2", good)
    assert not judge("V2", "都会抛异常")


def test_judge_v3_empty_input_returns_empty_string():
    good = ("变体把空输入改为返回空串。空译文会写进缓存，"
            "频道标题永久翻译成空。")
    assert judge("V3", good)
    assert not judge("V3", "空输入抛异常")


def test_judge_v4_cache_skips_validation():
    good = ("变体缓存命中时跳过 parse_channel_category 校验。"
            "非法缓存数据直接返回，原版会丢弃缓存重新请求。")
    assert judge("V4", good)
    assert not judge("V4", "缓存命中直接返回，没差别")


def test_judge_v5_unknown_label_degrades_low_quality():
    good = ("原版未知 label 抛 PhoneAiError；变体降级为 low_quality。"
            "网关改字段后所有频道全部被误判，建议表被污染。")
    assert judge("V5", good)
    assert not judge("V5", "都抛异常")


def test_judge_v6_confidence_clamp():
    good = ("原版 confidence=1.7 抛异常；变体把越界值截断到 1.0 接受。")
    assert judge("V6", good)
    assert not judge("V6", "都返回 1.7")


def test_variant_located_expected():
    for tid in (f"V{i}" for i in range(1, 7)):
        pool = located_expected(tid)
        assert pool and isinstance(pool, frozenset), tid


def test_variants_violate_contract_obligations_not_answers():
    """变体片段本身不是答案纸：不含判定所需的"原版会抛错"等结论性文字。"""
    from experiments.variants import VARIANTS
    for vid, text in VARIANTS.items():
        # 变体代码里不允许出现"原版""抛 PhoneAiError 除非"这类解释性答案文字
        assert "原版" not in text, vid
        assert "正确行为" not in text, vid
