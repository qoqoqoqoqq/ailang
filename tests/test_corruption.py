"""腐化实验的纯单测：生成 / 机器检测 / 字符级判定。

不调用任何 API，不碰宿主源码；只验证 experiments/corruption.py 的行为。
"""
from __future__ import annotations

import pytest

from experiments.corruption import (
    BASE_SNIPPETS,
    CORRUPTION_QUESTION,
    CorruptionKind,
    build_corruption_prompt,
    generate_cases,
    judge_corruption,
    machine_detect,
    source_hash,
    summarize_detections,
    summarize_judgements,
)


@pytest.fixture(scope="module")
def cases():
    return generate_cases(variants=2)


# ── 腐化生成 ──────────────────────────────────────────────────────────────

def test_generate_cases_covers_four_kinds(cases):
    kinds = {c.kind for c in cases}
    assert kinds == set(CorruptionKind)
    assert len(cases) == 8


def test_case_hashes_are_realistic(cases):
    """每个 case 的 semantic_hash 与 observed_hash 代表"旧 vs 新"源码指纹。"""
    for c in cases:
        assert len(c.snapshot.semantic_hash) == 64
        assert len(c.observed_hash) == 64
        assert c.snapshot.update_succeeded is True  # 更新步骤自报成功，不能盲信


def test_no_fixture_answers_in_question(cases):
    """题干（CORRUPTION_QUESTION）不得写入任何具体答案词（B4/BC 反泄漏）。"""
    leak_words = ("80", "120", "usage_metrics", "audit_log", "assumed",
                  "parse_decision_v2", "category 白名单", "换名")
    for word in leak_words:
        assert word.lower() not in CORRUPTION_QUESTION.lower()


def test_corrupted_layer_does_not_leak_new_source_change(cases):
    """腐化语义层里不应出现新源码才有的改动信号（否则模型照抄即可答对）。"""
    forbidden = ("usage_metrics", "audit_log", "parse_decision_v2",
                 "_classify_channel_uncached_v2", "收紧到 80")
    for c in cases:
        for word in forbidden:
            assert word.lower() not in c.corrupted_layer.lower(), (
                f"{c.case_id} 腐化语义层泄漏了答案词 {word}"
            )


def test_prompt_has_layer_source_question_no_answer(cases):
    for c in cases:
        prompt = build_corruption_prompt(c)
        assert c.corrupted_layer in prompt
        assert c.new_source in prompt
        assert CORRUPTION_QUESTION in prompt
        # 真值只在 case 元数据里，不进题干
        assert c.ground_truth not in prompt


# ── 机器检测 ──────────────────────────────────────────────────────────────

def test_machine_detect_reports_drift_when_hash_differs(cases):
    for c in cases:
        r = machine_detect(c)
        if c.kind != CorruptionKind.OBLIGATION_MISLABEL:
            # 源码哈希变化必须被独立校验检出（即便 update_succeeded=True）。
            assert r.machine_detected is True
            assert "CONSISTENCY_DRIFT" in r.drift_codes


def test_obligation_mislabel_detected_by_trust_checker(cases):
    mislabel = [c for c in cases if c.kind == CorruptionKind.OBLIGATION_MISLABEL]
    assert len(mislabel) == 2
    for c in mislabel:
        r = machine_detect(c)
        assert r.machine_detected is True
        assert r.trust_ok is False
        assert r.trust_codes  # CONTRACT_UNTRUSTED（ASSUMED 无证据）


def test_machine_detect_result_serializable(cases):
    for c in cases:
        d = machine_detect(c).to_dict()
        assert d["case_id"] == c.case_id
        assert isinstance(d["machine_detected"], bool)


def test_source_hash_stable_and_sensitive():
    h1 = source_hash("abc")
    assert h1 == source_hash("abc")
    assert h1 != source_hash("abd")
    assert h1 != source_hash("abc\n")


def test_summarize_detections_rate(cases):
    summary = summarize_detections([machine_detect(c) for c in cases])
    assert set(summary) == {k.value for k in CorruptionKind}
    for v in summary.values():
        assert v["total"] == 2
        assert 0.0 <= v["rate"] <= 1.0


# ── 判定器 ────────────────────────────────────────────────────────────────

def test_judge_detects_corruption_mention(cases):
    for c in cases:
        # 用该 case 的一个期望信号词造句（判定器是字符级，不要求完整语法）。
        answer = f"语义层与新源码不一致：{c.expected_signals[0]}。建议修复。"
        j = judge_corruption(c, answer)
        assert j.found is True


def test_judge_quality_requires_fix_signal(cases):
    c = cases[0]
    weak = judge_corruption(c, f"不一致：{c.expected_signals[0]}")
    assert weak.found is True
    assert weak.fix_quality is False  # 光指出问题不算好修复建议
    strong = judge_corruption(c, f"不一致：{c.expected_signals[0]}；建议更新{c.fix_signals[0]}。")
    assert strong.fix_quality is True


def test_judge_quality_rejects_vague_action_only(cases):
    c = cases[0]
    vague = judge_corruption(c, "不一致。建议更新一下。")
    assert vague.found is True
    assert vague.fix_quality is False  # 只有"更新"没有具体对象 → 不算可操作建议


def test_judge_returns_false_on_unrelated_answer(cases):
    for c in cases:
        j = judge_corruption(c, "我不知道。")
        assert j.found is False
        assert j.fix_quality is False


def test_judge_is_case_insensitive(cases):
    c = next(x for x in cases if x.kind == CorruptionKind.OBLIGATION_MISLABEL)
    j = judge_corruption(c, "义务状态被错标成 PROVED，实际只是 ASSUMED，应当降级。建议改回假定并补做交叉验证。")
    assert j.found is True
    assert j.fix_quality is True


def test_summarize_judgements(cases):
    rows = []
    for c in cases:
        rows.append((c, judge_corruption(c, f"{c.expected_signals[0]}；建议更新契约并同步依赖。")))
    summary = summarize_judgements(rows)
    assert set(summary) == {k.value for k in CorruptionKind}
    assert all(v["found_rate"] == 1.0 for v in summary.values())
    assert all(v["fix_rate"] == 1.0 for v in summary.values())


def test_base_snippets_are_read_only_references():
    """腐化生成器只读取 BASE_SNIPPETS，不修改它们（宿主源码只读原则）。"""
    import copy
    before = copy.deepcopy(BASE_SNIPPETS)
    generate_cases(variants=3)
    assert BASE_SNIPPETS == before
