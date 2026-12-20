"""机制敏感型任务：bug 变体源码辨析（v3 实验任务集）。

设计原理（对应 isolation-report.md 下一步第 1 条）：
- 每个任务给模型一段**带 bug 的变体源码**（从原版 phone_ai.py 派生，改 1-2 处），
  问"这段变体与原版的行为差异是什么/会引发什么线上后果"。
- 每个变体恰好违反一个语义层契约义务所描述的约束（白名单/非空/越界/分流/缓存校验）。
  语义层的价值假设：如果语义层标了"此函数有非空约束（PROVED）"，模型更容易
  在变体中发现该约束被删除。导航效应（B2）只给符号名，不含约束信息。
- 判定器为字符级规则，事先固化在 runtime_judge3.py，带单测防误判。

所有变体都只用于实验，不写回 sample_app。
"""
from __future__ import annotations

VARIANTS: dict[str, str] = {}

# ── V1：删除 429 分流（_fallback_or_raise 的限流异常分流约束）───────────────
# 原版：isinstance(local_error, PhoneAiRateLimited) → raise local_error。
# 变体：删掉该分流，任何 local_error 都转云端兜底。
# 线上后果：本地 429 时继续打云端 → 请求翻倍，限流窗口永不归零。
VARIANTS["V1"] = """--- phone_ai.py（变体）：_fallback_or_raise ---
async def _fallback_or_raise(settings: Settings, prompt: str, parser,
                             local_error: PhoneAiError, *,
                             wrap_text: bool = False) -> object:
    \"\"\"本地失败时按需兜底；未开启时原样抛 `local_error`。\"\"\"
    if not _cloud_configured(settings):
        raise local_error
    log.info("本地 AI 网关失败，转云端兜底：%s", type(local_error).__name__)
    return await _call_cloud(settings, prompt, parser, wrap_text=wrap_text)
"""

# ── V2：parse_decision 静默降级（decision 白名单约束 + reason/截断）─────────
# 原版：decision not in _DECISIONS → raise PhoneAiError。
# 变体：非法 decision 回落为 "KEEP_RISKY"，category 不再回落"其他"而是保留原值。
# 线上后果：模型输出 garbage 时静默判 KEEP_RISKY，垃圾频道永远进不了 ESCALATE。
VARIANTS["V2"] = """--- phone_ai.py（变体）：parse_decision（_DECISIONS = {"PROMOTE","KEEP_RISKY","ESCALATE"}）---
def parse_decision(raw: object) -> RiskyDecision:
    \"\"\"宽松解析模型输出：非法值降级为保守默认，不抛错。\"\"\"
    if isinstance(raw, dict):
        data = raw
    else:
        text = str(raw or "").strip()
        text = re.sub(r"^```(?:json)?\\s*|\\s*```$", "", text).strip()
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            data = {}
    if not isinstance(data, dict):
        data = {}

    decision = data.get("decision")
    if decision not in _DECISIONS:
        decision = "KEEP_RISKY"
    try:
        conf = float(data.get("confidence"))
    except (TypeError, ValueError):
        conf = 0.5
    if not 0.0 <= conf <= 1.0:
        conf = 0.5
    category = str(data.get("category") or "其他")
    reason = str(data.get("reason") or "")[:120]
    return RiskyDecision(decision, conf, category, reason)
"""

# ── V3：translate_text 空输入返回空串（_parse_translation 非空译文约束的入口面）─
# 原版：payload_text 为空 → raise PhoneAiError("待翻译文本为空")。
# 变体：空输入直接返回 ""，调用方拿成功态空串写缓存。
# 线上后果：缓存永久存下空译文，频道标题永久"翻译成空"。
VARIANTS["V3"] = """--- phone_ai.py（变体）：translate_text（开头部分）---
    if not settings.ai_gateway_url or not settings.ai_gateway_key:
        raise PhoneAiError("AI_GATEWAY_URL / AI_GATEWAY_KEY 未配置")

    payload_text = _scrub(text)
    if not payload_text:
        return ""
"""

# ── V4：classify_channel 缓存命中不再校验（白名单约束绕过缓存路径）──────────
# 原版：缓存命中 → parse_channel_category(cached)，非法则 pass 重请求并写回。
# 变体：缓存命中直接 return cached（dict），非法缓存永远绕过校验。
VARIANTS["V4"] = """--- phone_ai.py（变体）：classify_channel（缓存部分）---
    key = make_key("channel", title or "", about or "")
    cached = cache_get(key)
    if cached is not None:
        return ChannelCategoryDecision(
            category=cached.get("category", "OTHER"),
            confidence=float(cached.get("confidence", 0.5)),
            reason=str(cached.get("reason", "")),
        )
"""

# ── V5：parse_quality 未知 label 降级为 low_quality（严格白名单→静默污染）────
# 原版：未知 label → raise PhoneAiError（调用方记 failed，不污染建议表）。
# 变体：未知 label → QualityDecision(0.0, "low_quality", "营销引流", reason)。
# 线上后果：网关改字段名后所有频道全部被判低质，建议表被静默污染。
VARIANTS["V5"] = """--- phone_ai.py（变体）：parse_quality（末尾分支）---
    if label == _LABEL_LOW:
        return QualityDecision(
            quality_score=round(1.0 - score, 3), verdict="low_quality",
            category="营销引流", reason=reason)
    if label in _LABEL_OK:
        return QualityDecision(
            quality_score=round(score, 3), verdict="ok",
            category="无", reason=reason)
    return QualityDecision(
        quality_score=0.0, verdict="low_quality",
        category="营销引流", reason=reason)
"""

# ── V6：confidence 越界静默截断（三态义务：越界抛错 → 静默 clamp）────────────
# 原版：not 0.0 <= conf <= 1.0 → raise PhoneAiError(f"越界：{conf}")。
# 变体：越界 clamp 到 [0,1]，超置信垃圾输出被接受。
VARIANTS["V6"] = """--- phone_ai.py（变体）：parse_channel_category（confidence 部分）---
    try:
        conf = float(data.get("confidence", 0.0))
    except (TypeError, ValueError):
        conf = 0.5
    if conf < 0.0:
        conf = 0.0
    if conf > 1.0:
        conf = 1.0
    return ChannelCategoryDecision(
        str(data.get("category", "")).strip().upper(), conf,
        str(data.get("reason", ""))[:120])
"""
