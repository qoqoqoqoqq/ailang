"""explore_tasks.judge_explore 判定器单测 + 防泄露检查。"""
from __future__ import annotations

import pytest

from experiments.explore_tasks import EXPLORE_TASKS, judge_explore

POSITIVE = {
    "E1": "缓存键由 make_key 生成，存入 ai_judgment_cache，命中后返回前 parse 仍然执行，命中不跳过校验。",
    "E2": "配额耗尽抛 CloudAiBudgetExhausted，继承 PhoneAiRateLimited。_fallback_or_raise 里 429 限流异常会阻止兜底。",
    "E3": "清洗用 _scrub，翻译响应由 _parse_translation 解析，输入长度受 MAX_TRANSLATE_CHARS 限制。",
    "E4": "调用链：classify_risky -> build_prompt -> _fallback_or_raise -> parse_decision。",
    "E5": "审核缓存键由 make_key('review', build_prompt(item)) 构成，kind 区分端点。",
    "E6": "映射函数是 parse_quality，垃圾广告标签对应常量 _LABEL_LOW，按 label 映射分数。",
    "E7": "配额耗尽抛 CloudAiBudgetExhausted，继承 PhoneAiRateLimited；此时请求没发出，直接跳过。",
    "E8": "调用链：classify_channel -> _classify_channel_uncached -> parse_channel_category -> _fallback_or_raise。",
    "E9": "解析函数是 parse_channel_category，类别受 _CHANNEL_CATEGORIES 白名单约束，category 先 upper 转换再比对。",
    "E10": "缓存命中返回前 parse_decision 校验仍执行；classify_review 缓存内容损坏则当未命中重新真调。",
}

NEGATIVE = {
    "E1": "缓存直接返回，没有键生成。",  # 缺符号
    "E2": "抛 SomeError，继承自 Exception，没有兜底机制。",  # 缺符号
    "E5": "缓存键由 hash(title) 生成，没有 kind。",  # 缺符号
    "E6": "由 parse_decision 解析映射，垃圾广告是 _CATEGORIES。",  # 缺 _LABEL_LOW
    "E7": "抛 CloudAiBudgetExhausted，继承 PhoneAiError，请求已发出后才发现超配。",  # 缺 RateLimited + 发出论断
    "E8": "调用链：classify_channel -> parse_channel_category -> build_prompt。",  # 缺关键符号
    "E9": "解析函数是 parse_decision，类别受 _DECISIONS 约束，直接原样比对。",  # 缺 upper
    "E10": "缓存命中直接返回，不做任何校验。",  # 缺符号与机制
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
    """语义层/裸清单/API 文档对照不得包含判定要点的答案结论（如"429 不兜底"）。"""
    from experiments.semantic_layer import (
        render_api_doc, render_bare_list, render_compact,
    )
    for text in (render_compact(), render_bare_list(), render_api_doc()):
        assert "不兜底" not in text
        assert "仍然执行" not in text
        assert "阻止" not in text


def test_b4_api_doc_isolation():
    """B4 对照必须与 B 同符号集、含签名/描述，但不含语义层特有信息。"""
    from experiments.semantic_layer import (
        _SIGNATURES, render_api_doc, render_bare_list, render_compact,
    )
    layer = render_compact()
    bare = render_bare_list()
    apidoc = render_api_doc()

    # 同符号集：每个符号在三个渲染中都出现
    for name, _params, _effects, _desc in _SIGNATURES:
        assert name in layer and name in bare and name in apidoc, name

    # B4 特有：签名（括号+参数）与描述短语
    assert "settings,prompt,parser" in apidoc or "settings, prompt, parser" in apidoc
    assert "本地失败时按需转云端或原样抛错" in apidoc

    # B4 必须**不含**语义层特有结构：effect 标注、calls: 依赖、
    # contract[...] 三态、view[...] 任务切片、紧凑编码的 | 分隔
    for marker in ("calls:", "contract[", "view[", "network,budget:claim", "PROVED"):
        assert marker not in apidoc, marker

    # B4 字符数应显著小于 B（无 effect/依赖/契约/视图），但大于 B2（有签名+描述）
    assert len(bare) < len(apidoc) < len(layer), (len(bare), len(apidoc), len(layer))


def test_b4_api_doc_has_no_answer_leak():
    """B4 的中性描述不得含 E2/E7 的答案结论（异常继承关系/429/配额耗尽）。"""
    from experiments.semantic_layer import render_api_doc
    apidoc = render_api_doc()
    for w in ("429", "子类", "限流", "配额耗尽", "RateLimited 子类", "PhoneAiError 子类"):
        assert w not in apidoc, w


def test_bc_semantic_layer_no_answer_leak():
    """BC（反泄漏语义层）保留 effect/依赖/契约/视图，但描述无答案结论。"""
    from experiments.semantic_layer import render_compact
    bc = render_compact(clean_descriptions=True)
    b = render_compact()
    # BC 保留语义层特有结构
    for marker in ("calls:", "contract[", "view[", "network,budget:claim"):
        assert marker in bc, marker
    # BC 去掉了 B 里的结论性描述
    for w in ("429 限流异常（PhoneAiError 子类）", "云端小时配额耗尽（RateLimited 子类）"):
        assert w in b, (w, "历史 B 应含泄漏描述")
        assert w not in bc, (w, "BC 不应含泄漏描述")
