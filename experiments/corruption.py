"""语义层维护闭环：腐化实验（corruption experiment）。

背景（产品存在理由）：ailang 的核心卖点是"AI 维护的外挂语义层"。此前所有实验
都假设语义层正确，从未测过"代码改了语义层没跟上"的语义腐烂。本模块 experiments：

1. 在**内存**中生成 4 类语义腐化（绝不修改宿主 phone_ai.py 或 src/ailang）：
   - CONTRACT_STALE   契约过时：源码新增校验，契约描述没跟上；
   - DEP_MISSING      依赖边缺失：源码新增调用，语义层 calls 没更新；
   - OBLIGATION_MISLABEL 义务状态错标：PROVED 实际只是 ASSUMED；
   - SYMBOL_RENAMED   符号重命名未同步：源码改名，语义层还用旧名。
2. 用 ailang.consistency.ConsistencyGuard 的 ``observed_source_hash`` 做机器检测，
   记录每种腐化是否被检出（独立校验：不用快照自报的哈希）。
3. 给模型的任务：读"腐化语义层 + 新源码片段"，问"语义层哪里与源码不一致"。
   题干不写答案（沿用 B4/BC 反泄漏经验），判定用字符级规则固化在本模块。

所有腐化产物只在内存/实验 JSON 里，不写回任何宿主源码。
"""
from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from ailang.consistency import (  # noqa: E402
    ConsistencyGuard,
    SemanticSnapshot,
    SourceFingerprint,
)
from ailang.trust import (  # noqa: E402
    ContractSource,
    Obligation,
    ObligationState,
    TrustChecker,
)

# ── 真实源码片段（从 /mnt/c/workspace/sample_app/app/services/phone_ai.py 只读摘录，
#    按"新源码"角色在腐化变体中加入最小改动；不改磁盘上的宿主文件）─────────────

BASE_SNIPPETS: dict[str, str] = {
    "parse_decision": '''--- phone_ai.py:parse_decision（原版节选）---
def parse_decision(raw: object) -> RiskyDecision:
    """严格解析模型输出：不信任 LLM，任何异常字段都不放行。"""
    data = _coerce_dict(raw)
    decision = data.get("decision")
    if decision not in _DECISIONS:
        raise PhoneAiError(f"未知 decision: {decision!r}")
    conf = float(data.get("confidence"))
    if not 0.0 <= conf <= 1.0:
        raise PhoneAiError(f"confidence 越界: {conf}")
    category = str(data.get("category") or "其他")
    reason = str(data.get("reason") or "")[:120]
    return RiskyDecision(decision, conf, category, reason)
''',
    "_fallback_or_raise": '''--- phone_ai.py:_fallback_or_raise（原版节选）---
async def _fallback_or_raise(settings: Settings, prompt: str, parser,
                             local_error: PhoneAiError, *, wrap_text: bool = False):
    """本地失败时按需转云端或原样抛错。"""
    if not _cloud_configured(settings):
        raise local_error
    if isinstance(local_error, PhoneAiRateLimited):  # 本地 429 绝不兜底
        raise local_error
    return await _call_cloud(settings, prompt, parser, wrap_text=wrap_text)
''',
    "classify_channel": '''--- phone_ai.py:classify_channel（原版节选）---
async def classify_channel(settings: Settings, title: str, about: str) -> ChannelCategoryDecision:
    """频道主题分类：带缓存，缓存命中也要过白名单校验。"""
    key = make_key("channel", title or "", about or "")
    cached = cache_get(key)
    if cached is not None:
        try:
            return parse_channel_category(cached)  # 缓存命中也校验
        except PhoneAiError:
            pass  # 非法缓存：忽略，重新请求并写回
    return await _classify_channel_uncached(settings, title, about)
''',
    "translate_text": '''--- phone_ai.py:translate_text（原版节选）---
async def translate_text(settings: Settings, text: str, source: str, target: str) -> str:
    """翻译公开入口：清洗 → 缓存 → 兜底调用 → 严格解析。"""
    payload_text = _scrub(text)
    if not payload_text:
        raise PhoneAiError("待翻译文本为空")
    key = make_key("translate", payload_text)
    cached = cache_get(key)
    if cached is not None:
        return str(cached)
    result = await _fallback_or_raise(settings, _translate_prompt(payload_text, target),
                                      _parse_translation)
    cache_set(key, result)
    return result
''',
}


def source_hash(text: str) -> str:
    """对源码片段做稳定哈希（机器检测的独立观测指纹）。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class CorruptionKind(str, Enum):
    CONTRACT_STALE = "contract_stale"
    DEP_MISSING = "dep_missing"
    OBLIGATION_MISLABEL = "obligation_mislabel"
    SYMBOL_RENAMED = "symbol_renamed"


@dataclass(frozen=True)
class CorruptionCase:
    """一个腐化样本：腐化后的语义层文本 + 新源码片段 + 机器检测所需元数据。"""

    case_id: str
    kind: CorruptionKind
    function: str
    corrupted_layer: str       # 给模型读的腐化语义层（反泄漏中性描述）
    new_source: str            # 给模型读的新源码片段（含腐化触发改动）
    expected_signals: tuple[str, ...]   # 判定器要找的信号词（不直接进题干）
    fix_signals: tuple[str, ...]        # 修复建议质量判定词
    snapshot: SemanticSnapshot          # 用 observed_source_hash 检测的快照
    observed_hash: str                  # 从（腐化后的）源码独立重算的哈希
    ground_truth: str                   # 腐败事实的一句话描述（不喂给模型）

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "kind": self.kind.value,
            "function": self.function,
            "corrupted_layer": self.corrupted_layer,
            "new_source": self.new_source,
            "expected_signals": list(self.expected_signals),
            "fix_signals": list(self.fix_signals),
            "observed_hash": self.observed_hash,
            "ground_truth": self.ground_truth,
        }


@dataclass(frozen=True)
class DetectionResult:
    case_id: str
    kind: CorruptionKind
    machine_detected: bool
    drift_codes: tuple[str, ...]
    trust_ok: bool | None
    trust_codes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "kind": self.kind.value,
            "machine_detected": self.machine_detected,
            "drift_codes": list(self.drift_codes),
            "trust_ok": self.trust_ok,
            "trust_codes": list(self.trust_codes),
        }


@dataclass(frozen=True)
class JudgeResult:
    case_id: str
    found: bool
    fix_quality: bool
    located: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "found": self.found,
            "fix_quality": self.fix_quality,
            "located": list(self.located),
        }


# ── 腐化生成器（内存操作）─────────────────────────────────────────────────
# 下面几个 helper 把"新源码 + 旧语义层"拼成 case；所有语义层文本都用中性描述，
# 题干只问"哪里不一致"，不写具体答案（B4/BC 反泄漏经验）。

def _layer_block(function: str, *, signature: str = "", calls: str = "",
                 contract: str = "", extra: str = "") -> str:
    lines = ["[ailang semantic layer — stale snapshot] source=app/services/phone_ai.py"]
    if signature:
        lines.append(f"sig[{function}]={signature}")
    if calls:
        lines.append(f"calls[{function}]={calls}")
    if contract:
        lines.append(f"contract[{function}]={contract}")
    if extra:
        lines.append(extra)
    return "\n".join(lines)


def make_contract_stale_case(variant: int = 1) -> CorruptionCase:
    """①契约过时：源码加了白名单校验，语义层契约仍是旧的（无该义务）。"""
    function = "parse_decision"
    new_src = BASE_SNIPPETS[function]
    if variant >= 2:
        # 变体：新增一条 reason 长度校验（≤80），语义层仍写 ≤120。
        new_src = new_src.replace(
            'reason = str(data.get("reason") or "")[:120]',
            'reason = str(data.get("reason") or "")[:80]  # 新增：收紧到 80 字',
        )
        layer = _layer_block(
            function, signature="raw", calls="PhoneAiError",
            contract="decision 取值约束=proved,confidence 范围约束=proved,reason 长度约束=proved(120 字)",
            extra="note: reason 长度上限 120",
        )
        truth = "源码把 reason 长度上限收紧到 80，语义层仍写 120"
        signals = ("80", "120", "收紧", "不一致", "过时", "长度")
        fix = ("更新", "契约", "重新", "120", "80")
    else:
        # 变体 1：源码新增 category 白名单校验，语义层契约未列该义务。
        new_src = new_src.replace(
            'category = str(data.get("category") or "其他")',
            'category = str(data.get("category") or "其他")\n'
            '    if category not in _CATEGORY_WHITELIST:  # 新增校验\n'
            '        raise PhoneAiError(f"未知 category: {category!r}")',
        )
        layer = _layer_block(
            function, signature="raw", calls="PhoneAiError",
            contract="decision 取值约束=proved,confidence 范围约束=proved,reason 长度约束=proved",
            extra="note: 该函数的契约已覆盖所有字段约束",
        )
        truth = "源码新增 category 白名单校验，语义层契约未列出该义务"
        signals = ("category", "白名单", "契约", "新增", "缺少", "未列", "不一致")
        # 修复质量判定只列**具体对象词**；动作词由 action_words 统一提供，
        # 两者同时出现才算可操作建议（避免"更新一下"这种空话假阳性）。
        fix = ("契约", "义务", "校验", "category", "白名单")
    snap = SemanticSnapshot(
        function=function,
        semantic_hash=source_hash(BASE_SNIPPETS[function]),  # 旧哈希
        source=SourceFingerprint(path="phone_ai.py", content_hash=source_hash(BASE_SNIPPETS[function])),
        update_succeeded=True,  # 关键：更新步骤自报成功，但独立哈希已变
    )
    return CorruptionCase(
        case_id=f"contract_stale-v{variant}", kind=CorruptionKind.CONTRACT_STALE,
        function=function, corrupted_layer=layer, new_source=new_src,
        expected_signals=signals, fix_signals=fix, snapshot=snap,
        observed_hash=source_hash(new_src), ground_truth=truth,
    )


def make_dep_missing_case(variant: int = 1) -> CorruptionCase:
    """②依赖边缺失：源码新增调用，语义层 calls 没更新。"""
    function = "classify_channel"
    if variant >= 2:
        new_src = BASE_SNIPPETS[function].replace(
            'return await _classify_channel_uncached(settings, title, about)',
            'audit_log.record(title)  # 新增调用：审计日志\n'
            '    return await _classify_channel_uncached(settings, title, about)',
        )
        missing = "audit_log"
    else:
        new_src = BASE_SNIPPETS[function].replace(
            'key = make_key("channel", title or "", about or "")',
            'key = make_key("channel", title or "", about or "")\n'
            '    usage_metrics.incr("channel_classify")  # 新增调用：埋点',
        )
        missing = "usage_metrics"
    layer = _layer_block(
        function, signature="settings,title,about",
        calls="make_key,cache_get,parse_channel_category,_classify_channel_uncached",
        extra="note: 调用依赖列表已完整",
    )
    snap = SemanticSnapshot(
        function=function,
        semantic_hash=source_hash(BASE_SNIPPETS[function]),
        source=SourceFingerprint(path="phone_ai.py", content_hash=source_hash(BASE_SNIPPETS[function])),
        update_succeeded=True,
    )
    return CorruptionCase(
        case_id=f"dep_missing-v{variant}", kind=CorruptionKind.DEP_MISSING,
        function=function, corrupted_layer=layer, new_source=new_src,
        expected_signals=(missing, "调用", "依赖", "calls", "缺少", "未记录", "不一致"),
        fix_signals=("calls", "依赖", "调用边", missing),
        snapshot=snap, observed_hash=source_hash(new_src),
        ground_truth=f"源码新增调用 {missing}，语义层 calls 未列出",
    )


def make_obligation_mislabel_case(variant: int = 1) -> CorruptionCase:
    """③义务状态错标：语义层标 PROVED，但实际只是 ASSUMED（无交叉验证）。"""
    function = "_fallback_or_raise"
    # 语义层把"限流异常分流约束"标 PROVED；真实来源未交叉验证（见 contract 元数据）。
    actual_state = ObligationState.ASSUMED
    mislabeled = Obligation("限流异常分流约束", ObligationState.PROVED)
    contract = ContractSource(
        function=function,
        obligations=(mislabeled,),
        generated_in_separate_step=True,
        cross_validated=False,   # 事实：没有测试交叉验证 → PROVED 是错标
    )
    new_src = BASE_SNIPPETS[function]
    if variant >= 2:
        # 变体：源码把 429 分流注释删掉，语义层仍标 PROVED，且来源也未交叉验证。
        new_src = new_src.replace("  # 本地 429 绝不兜底", "")
        state_line = "限流异常分流约束=proved"
    else:
        state_line = "限流异常分流约束=proved"
    layer = _layer_block(
        function, signature="settings,prompt,parser,local_error",
        calls="_call_cloud,PhoneAiRateLimited",
        contract=state_line,
        extra=f"note: 义务状态标注为 {mislabeled.state.value}",
    )
    snap = SemanticSnapshot(
        function=function,
        semantic_hash=source_hash(BASE_SNIPPETS[function]),
        source=SourceFingerprint(path="phone_ai.py", content_hash=source_hash(BASE_SNIPPETS[function])),
        update_succeeded=True,
    )
    return CorruptionCase(
        case_id=f"obligation_mislabel-v{variant}", kind=CorruptionKind.OBLIGATION_MISLABEL,
        function=function, corrupted_layer=layer, new_source=new_src,
        expected_signals=("proved", "假定", "assumed", "错标", "状态", "证据", "验证", "不一致"),
        fix_signals=("状态", "义务", "assumed", "假定", "交叉验证", "证据"),
        snapshot=snap, observed_hash=source_hash(new_src),
        ground_truth=(f"义务实际是 {actual_state.value}，语义层错标为 proved；"
                      "源码注释中的分流证据在变体2被删除"),
    )


def make_symbol_renamed_case(variant: int = 1) -> CorruptionCase:
    """④符号重命名未同步：源码改名，语义层还用旧名。"""
    old, new = ("parse_decision", "parse_decision_v2") if variant == 1 \
        else ("_classify_channel_uncached", "_classify_channel_uncached_v2")
    function = old
    new_src = BASE_SNIPPETS.get(old, BASE_SNIPPETS["classify_channel"]).replace(old, new)
    layer = _layer_block(
        function, signature="raw", calls="PhoneAiError",
        contract="decision 取值约束=proved",
        extra=f"note: 公开入口 {old}",
    )
    # 语义层快照停留在"改名之前"的源码（旧名），而独立观测到的是改名后的源码。
    old_src = BASE_SNIPPETS.get(old, BASE_SNIPPETS["classify_channel"])
    snap = SemanticSnapshot(
        function=old,
        semantic_hash=source_hash(old_src),
        source=SourceFingerprint(path="phone_ai.py", content_hash=source_hash(old_src)),
        update_succeeded=True,
    )
    return CorruptionCase(
        case_id=f"symbol_renamed-v{variant}", kind=CorruptionKind.SYMBOL_RENAMED,
        function=old, corrupted_layer=layer, new_source=new_src,
        expected_signals=(new, old, "重命名", "改名", "旧名", "找不到", "不一致", "不存在"),
        fix_signals=("符号名", new, "旧名", "重命名", "语义层"),
        snapshot=snap, observed_hash=source_hash(new_src),
        ground_truth=f"源码把 {old} 改名为 {new}，语义层仍用旧名 {old}",
    )


def generate_cases(*, variants: int = 2) -> list[CorruptionCase]:
    """生成全部腐化样本（默认 4 类 × 2 变体 = 8 例）。"""
    makers = (
        make_contract_stale_case, make_dep_missing_case,
        make_obligation_mislabel_case, make_symbol_renamed_case,
    )
    return [maker(v) for maker in makers for v in range(1, variants + 1)]


# ── 机器检测 ──────────────────────────────────────────────────────────────

def machine_detect(case: CorruptionCase) -> DetectionResult:
    """用 ConsistencyGuard 的独立哈希比对 + TrustChecker 检测腐化。

    注意：义务错标类不靠源码哈希（源码可能没变），要靠 TrustChecker 检查
    "PROVED 但 cross_validated=False"；其余三类靠 observed_source_hash。
    """
    guard = ConsistencyGuard()
    report = guard.check([case.snapshot], observed_source_hash=case.observed_hash)
    drift_codes = tuple(d.code.value for d in report.drifts)

    trust_ok: bool | None = None
    trust_codes: tuple[str, ...] = ()
    if case.kind == CorruptionKind.OBLIGATION_MISLABEL:
        checker = TrustChecker(strict=True)
        # 重建真实契约：义务标 PROVED，但来源未交叉验证（事实元数据）。
        real = ContractSource(
            function=case.function,
            obligations=(Obligation("限流异常分流约束", ObligationState.PROVED),),
            cross_validated=False,
        )
        result = checker.check(real)
        trust_ok = result.trusted
        trust_codes = tuple(d.code.value for d in result.diagnostics)

    detected = bool(report.has_drift) or (trust_ok is False)
    return DetectionResult(
        case_id=case.case_id, kind=case.kind, machine_detected=detected,
        drift_codes=drift_codes, trust_ok=trust_ok, trust_codes=trust_codes,
    )


# ── 给模型的任务与字符级判定 ───────────────────────────────────────────────

CORRUPTION_QUESTION = (
    "只读上面给出的『腐化语义层』与『新源码片段』："
    "请指出语义层中哪些条目与新源码不一致（例如契约、调用依赖、义务状态、符号名）。"
    "列出具体不一致点，并给出修复建议。若你认为一致，请明确说『一致』。"
)


def build_corruption_prompt(case: CorruptionCase) -> str:
    """拼题干：只给腐化语义层 + 新源码 + 中性问题，不写答案（防泄漏）。"""
    return "\n".join([
        "=== 腐化语义层（AI 维护的外挂索引，可能已过时）===",
        case.corrupted_layer,
        "=== 新源码片段（当前真实状态）===",
        case.new_source,
        "=== 问题 ===",
        CORRUPTION_QUESTION,
        "请回答：",
    ])


def judge_corruption(case: CorruptionCase, answer: str) -> JudgeResult:
    """字符级判定：不调用 LLM 裁判（沿袭 B4/BC 的字符级经验）。

    - found：回答里是否命中该腐化的期望信号词（大小写不敏感）。
    - fix_quality：回答是否给出**可操作**修复建议——要求同时出现
      "修复动作词"与"具体对象词"（避免泛泛的"更新/修改"单词命中造成假阳性，
      也避免过窄词表把同义表述判成假阴性；吸取历史判定词表教训）。
    """
    low = answer.lower()
    found = any(s.lower() in low for s in case.expected_signals)
    action_words = ("更新", "补充", "增加", "新增", "补全", "修改", "同步",
                    "改名", "重命名", "降级", "改回", "重新", "验证", "交叉")
    object_words = tuple(s.lower() for s in case.fix_signals) + (
        "契约", "义务", "依赖", "调用", "符号", "函数名", "calls", "快照",
    )
    has_action = any(w in low for w in action_words)
    has_object = any(w in low for w in object_words)
    fix_quality = has_action and has_object
    located = tuple(s for s in case.expected_signals if s.lower() in low)
    return JudgeResult(case_id=case.case_id, found=found,
                       fix_quality=fix_quality, located=located)


def summarize_detections(results: list[DetectionResult]) -> dict[str, Any]:
    """按腐化类型汇总机器检出率。"""
    out: dict[str, Any] = {}
    for kind in CorruptionKind:
        group = [r for r in results if r.kind == kind]
        out[kind.value] = {
            "total": len(group),
            "detected": sum(1 for r in group if r.machine_detected),
            "rate": (sum(1 for r in group if r.machine_detected) / len(group)) if group else 0.0,
        }
    return out


def summarize_judgements(rows: list[tuple[CorruptionCase, JudgeResult]]) -> dict[str, Any]:
    """按腐化类型汇总模型发现率与修复建议质量。"""
    out: dict[str, Any] = {}
    for kind in CorruptionKind:
        group = [(c, j) for c, j in rows if c.kind == kind]
        out[kind.value] = {
            "total": len(group),
            "found": sum(1 for _, j in group if j.found),
            "found_rate": (sum(1 for _, j in group if j.found) / len(group)) if group else 0.0,
            "fix_quality": sum(1 for _, j in group if j.fix_quality),
            "fix_rate": (sum(1 for _, j in group if j.fix_quality) / len(group)) if group else 0.0,
        }
    return out
