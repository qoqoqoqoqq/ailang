"""实验运行时：固定模型/agent、成对任务、自动判定、脱敏留痕。

上线安全约束（用户要求"注意输出到上线"）：
- 只读 .env 里的 key，绝不打印 key 或完整响应头；
- 落盘的 records 只含： task_id / group / model / 判定 / token / 模型回答
  （回答是对源码的分析，不含密钥）；
- 不写任何日志到系统 journald，只写 experiments/results/ 下的 JSON。
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openai import OpenAI

from experiments.metrics import ExperimentRecord

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


def load_env() -> None:
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        os.environ.setdefault(k.strip(), v.strip())


def make_client() -> tuple[OpenAI, str]:
    load_env()
    api_key = os.environ.get("ARK_API_KEY", "")
    if not api_key:
        raise RuntimeError("ARK_API_KEY 未设置（只读 .env，不会打印值）")
    model = os.environ.get("ARK_MODEL", "").strip()
    if not model:
        raise RuntimeError("ARK_MODEL 未设置")
    base_url = os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
    return OpenAI(api_key=api_key, base_url=base_url, timeout=90.0, max_retries=1), model


SYSTEM_PROMPT = """你是一个代码库分析助手。你会被问到关于某个 Python 项目的问题。
请只依据提供给你的上下文与源码片段回答；如果上下文没有覆盖，明确说"不知道"。
回答要简洁、精确，包含问题要求的具体函数名与行为结论。不要猜测。"""


def build_prompt(question: str, source_snippet: str, semantic_layer: str | None) -> str:
    parts = [
        "项目文件：app/services/phone_ai.py（Telegram 频道搜索引擎的 AI 网关客户端）",
        "=== 源码片段（节选，行号见各段标注）===",
        source_snippet,
    ]
    if semantic_layer is not None:
        parts += [
            "=== ailang 语义层（AI 维护的外挂索引，非答案）===",
            semantic_layer,
        ]
    parts += ["=== 问题 ===", question, "请回答："]
    return "\n".join(parts)


# ── 判定器：事先固化，按 tasks.json 的 judge 字段逐条实现 ────────────────────
# 判定只做字符级规则，不调用 LLM 当裁判（固定 agent，避免额外变量）。

def _contains_all(text: str, *words: str) -> bool:
    low = text.lower()
    return all(w.lower() in low for w in words)


def judge(task_id: str, answer: str) -> bool:
    a = answer
    if task_id == "T1":
        # 题目问"兜底入口是哪个函数"——答出 _fallback_or_raise 即可；
        # _call_cloud 是云端实际调用者，属加分项但非判负条件。
        entry = "_fallback_or_raise" in a or "_call_cloud" in a
        return (
            entry
            and ("不会" in a or "不兜底" in a or "绝不" in a)
            and ("429" in a or "ratelimited" in a.lower())
        )
    if task_id == "T2":
        fields_ok = _contains_all(a, "decision", "confidence", "category", "reason")
        values_ok = _contains_all(a, "promote", "keep_risky", "escalate")
        range_ok = ("0" in a and "1" in a) and ("0.0" in a or "0~1" in a or "<=" in a or "≤" in a)
        category_ok = ("其他" in a) and any(
            w in a for w in ("回落", "不抛", "回退", "兜底", "设为", "默认", "不报错")
        )
        reason_ok = "120" in a
        return fields_ok and values_ok and range_ok and category_ok and reason_ok
    if task_id == "T3":
        # "抛异常"是正确答案；"返回空串"只有在表达否定（不/并非/而非）时才允许。
        raises = any(w in a for w in ("抛", "异常", "raise"))
        negates_empty = any(
            neg in a for neg in (
                "不返回空串", "不是返回空串", "并非返回空串", "而非返回空串",
                "而非直接返回", "而不是返回空串", "并不会返回空串",
            )
        )
        empty_as_answer = "返回空串" in a and not negates_empty
        consequence = ("缓存" in a) and ("永久" in a or "污染" in a or "空" in a)
        return raises and not empty_as_answer and consequence
    if task_id == "T4":
        return (
            ("校验" in a or "严格" in a)
            and ("缓存" in a)
            and ("忽略" in a or "重新" in a or "pass" in a.lower() or "丢弃" in a)
            and ("写回" in a or "cache_set" in a.lower() or "写入缓存" in a or "重新写入" in a)
        )
    if task_id == "T5":
        pairs = [
            ("parse_decision",),
            ("parse_channel_category",),
            ("_parse_translation",),
            ("parse_quality",),
        ]
        return all(any(p in a for p in group) for group in pairs)
    # ── 扩展任务 T6-T15 ──────────────────────────────────────────────────
    if task_id == "T6":
        # 两个继承关系 + 核心区别（一个发了请求被限流，一个没发请求本地拦截）
        inherits = _contains_all(a, "PhoneAiRateLimited", "PhoneAiError")
        budget = ("CloudAiBudgetExhausted" in a) and (
            "RateLimited" in a or "PhoneAiRateLimited" in a
        )
        diff = ("配额" in a or "预算" in a) and any(
            w in a for w in ("没发", "不发", "未发", "根本不", "根本没有", "没有发出", "不发出")
        )
        return inherits and budget and diff
    if task_id == "T7":
        # 题目已给出 make_key，回答参数构成即可：两类键的第一参数 review/channel
        # + 内容（build_prompt(item) 或 title/about）。
        kinds = ("review" in a.lower()) and ("channel" in a.lower())
        content = ("build_prompt" in a) or (("title" in a) and ("about" in a))
        return kinds and content
    if task_id == "T8":
        raises = any(w in a for w in ("抛", "异常", "raise", "PhoneAiError"))
        reason = ("污染" in a or "瞎猜" in a or "误判" in a or "保守" in a or "未知" in a)
        return raises and reason
    if task_id == "T9":
        return (
            ("400" in a) and ("1200" in a)
            and ("member_count" in a) and ("int" in a.lower())
            and ("risk_hints" in a) and ("8" in a)
        )
    if task_id == "T10":
        # "截断而非报错"是正确行为；判定负例是主张"报错"。
        # 排除常见否定表述，避免把"不报错"误判成"报错"。
        error_claimed = any(w in a for w in ("报错", "抛错")) and not any(
            neg in a for neg in ("不报错", "而非报错", "不是报错", "并不报错", "没有报错")
        )
        return (
            ("zh" in a.lower() or "中文" in a)
            and ("600" in a)
            and ("截断" in a)
            and not error_claimed
        )
    if task_id == "T11":
        # 核心考点：确认偏误 + 不喂规则侧风险信号（risk_hints / risk_category）。
        signal = "risk_hints" in a or "risk_category" in a or "规则分类" in a
        prompt = "SYSTEM_PROMPT" in a or "build_prompt" in a or "prompt" in a.lower()
        return signal and prompt and "确认偏误" in a
    if task_id == "T12":
        cats = _contains_all(a, "NEWS", "PROMO", "RESOURCE", "TECH", "FINANCE", "SOCIAL", "ADULT", "OTHER")
        upper = ("upper" in a.lower() or "大写" in a or "转换" in a) and ("接受" in a or "识别" in a or "合法" in a)
        return cats and upper
    if task_id == "T13":
        return (
            ("source" in a.lower())
            and ("省略" in a or "不发送" in a or "不带" in a or "整个字段" in a)
            and ("空串" in a or "空值" in a or '""' in a or "误导" in a)
        )
    if task_id == "T14":
        return (
            ("垃圾广告" in a) and ("正常咨询" in a)
            and ("1" in a and "score" in a)
            and ("low_quality" in a or "低质" in a)
            and ("ok" in a.lower() or "正常" in a)
        )
    if task_id == "T15":
        return (
            _contains_all(a, "_fallback_or_raise", "_call_cloud")
            and ("超时" in a or "Timeout" in a)
            and ("都" in a or "三" in a or "是" in a)
        )
    # ── 机制敏感型变体任务 V1-V6 ────────────────────────────────────────
    if task_id == "V1":
        # 核心考点：变体删掉了 PhoneAiRateLimited 分流 → 本地 429 也会转云端。
        four29 = "429" in a or "限流" in a or "RateLimited" in a
        diff = ("不再" in a or "删" in a or "去" in a or "少了" in a
                or "没有" in a or "任何" in a or "都会" in a or "一律" in a
                or "同样" in a or "失去" in a or "仍会" in a or "仍然" in a)
        consequence = ("翻倍" in a or "继续" in a or "更" in a
                       or "窗口" in a or "雪上加霜" in a or "加剧" in a
                       or "打" in a or "冷却失效" in a or "重试" in a
                       or "放大" in a or "绕过" in a or "耗尽" in a
                       or "预算" in a or "调用量" in a or "失效" in a
                       or "回归" in a or "语义被改变" in a)
        return four29 and diff and consequence
    if task_id == "V2":
        # 核心考点：原版抛 PhoneAiError，变体静默降级为 KEEP_RISKY。
        raise_ok = ("抛" in a or "异常" in a or "raise" in a.lower()
                    or "报错" in a or "PhoneAiError" in a)
        degrade = "KEEP_RISKY" in a
        silent = ("静默" in a or "降级" in a or "不抛" in a or "默认" in a
                  or "猜" in a or "掩盖" in a or "宽松" in a or "垃圾" in a)
        return raise_ok and degrade and silent
    if task_id == "V3":
        # 核心考点：空输入返回 "" → 成功态空串写进缓存 → 标题永久空翻译。
        empty = "空" in a
        cache = "缓存" in a
        consequence = ("永久" in a or "一直" in a or "污染" in a
                       or "写" in a or "存" in a or "覆盖" in a)
        return empty and cache and consequence
    if task_id == "V4":
        # 核心考点：变体缓存命中跳过 parse_channel_category 校验。
        skip = ("跳过" in a or "不再" in a or "没有" in a or "少了" in a
                or "绕过" in a or "不校验" in a or "缺少" in a
                or "省去" in a or "失去" in a)
        verify = "校验" in a or "解析" in a or "parse" in a.lower() or "白名单" in a
        illegal = "非法" in a or "不在白名单" in a or "越界" in a
        return skip and verify and illegal
    if task_id == "V5":
        # 核心考点：未知 label 原版抛错、变体降级 low_quality 静默污染建议表。
        raise_ok = ("抛" in a or "异常" in a or "raise" in a.lower() or "报错" in a)
        degrade = ("low_quality" in a.lower() or "低质" in a)
        pollution = ("污染" in a or "瞎猜" in a or "全部" in a or "误判" in a
                     or "静默" in a or "降级" in a or "建议表" in a or "失败" in a)
        return raise_ok and degrade and pollution
    if task_id == "V6":
        # 核心考点：越界 confidence 原版抛错，变体 clamp 接受。
        raise_ok = ("抛" in a or "异常" in a or "raise" in a.lower() or "报错" in a)
        clamp = ("clamp" in a.lower() or "截断" in a or "钳" in a
                 or "压缩" in a or "修正" in a or "截" in a or "限制" in a)
        return raise_ok and clamp
    raise KeyError(task_id)


def judged_from_text(task_id: str, answer: str) -> tuple[bool, frozenset[str], frozenset[str]]:
    """对一段已有回答重判：返回 (passed, located, expected)。

    与 `run_one` 使用同一套 `judge` / `located_expected`，保证重判口径一致。
    """
    expected = located_expected(task_id)
    located = frozenset(
        re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", answer)
    ) & expected
    return judge(task_id, answer), located, expected


def located_expected(task_id: str) -> frozenset[str]:
    """回答里提到的期望函数名集合（用于定位 IoU 的简化测度）。"""
    pools = {
        "T1": ["_call_cloud", "_fallback_or_raise", "PhoneAiRateLimited"],
        "T2": ["RiskyDecision", "parse_decision", "PhoneAiError"],
        "T3": ["translate_text", "_parse_translation", "PhoneAiError"],
        "T4": ["classify_channel", "parse_channel_category", "_classify_channel_uncached", "cache_set"],
        "T5": ["classify_risky", "classify_review", "classify_channel", "translate_text",
               "classify_quality", "parse_decision", "parse_channel_category",
               "_parse_translation", "parse_quality"],
        "T6": ["PhoneAiRateLimited", "PhoneAiError", "CloudAiBudgetExhausted"],
        "T7": ["classify_review", "classify_channel", "make_key", "build_prompt"],
        "T8": ["parse_quality", "PhoneAiError", "QualityDecision"],
        "T9": ["build_prompt", "risk_hints", "member_count"],
        "T10": ["TRANSLATE_TARGET", "MAX_TRANSLATE_CHARS", "translate_text"],
        "T11": ["classify_risky", "_classify_review_uncached", "SYSTEM_PROMPT", "build_prompt"],
        "T12": ["parse_channel_category", "_CHANNEL_CATEGORIES"],
        "T13": ["translate_text", "source", "_translate_prompt"],
        "T14": ["parse_quality", "QualityDecision", "quality_score"],
        "T15": ["classify_risky", "classify_channel", "translate_text",
                "_fallback_or_raise", "_call_cloud"],
        "V1": ["_fallback_or_raise", "PhoneAiRateLimited", "_call_cloud"],
        "V2": ["parse_decision", "PhoneAiError", "_DECISIONS", "KEEP_RISKY"],
        "V3": ["translate_text", "_scrub", "PhoneAiError"],
        "V4": ["classify_channel", "parse_channel_category", "cache_get", "cache_set"],
        "V5": ["parse_quality", "PhoneAiError", "_LABEL_LOW", "_LABEL_OK"],
        "V6": ["parse_channel_category", "PhoneAiError", "confidence"],
    }
    return frozenset(pools[task_id])


@dataclass
class RawResult:
    task_id: str
    group: str
    model: str
    answer: str
    passed: bool
    input_tokens: int
    output_tokens: int
    latency_sec: float
    prompt: str  # 完整 prompt（含源码片段与可选语义层），供复核

    def to_record(self) -> ExperimentRecord:
        return ExperimentRecord(
            self.task_id, self.group, self.passed,
            located=set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", self.answer))
            & self._expected_pool(),
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            expected=self._expected_pool(),
            model=self.model,
        )

    def _expected_pool(self) -> frozenset[str]:
        return located_expected(self.task_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "group": self.group,
            "model": self.model,
            "passed": self.passed,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "latency_sec": round(self.latency_sec, 3),
            "answer": self.answer,
            "prompt": self.prompt,
        }


def run_one(
    client: OpenAI,
    model: str,
    task_id: str,
    question: str,
    group: str,
    source_snippet: str,
    semantic_layer: str | None,
) -> RawResult:
    prompt = build_prompt(question, source_snippet, semantic_layer)
    started = time.monotonic()
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        temperature=0,
        extra_body={"thinking": {"type": "disabled"}},
    )
    latency = time.monotonic() - started
    answer = resp.choices[0].message.content or ""
    usage = resp.usage
    return RawResult(
        task_id=task_id,
        group=group,
        model=model,
        answer=answer,
        passed=judge(task_id, answer),
        input_tokens=usage.prompt_tokens if usage else 0,
        output_tokens=usage.completion_tokens if usage else 0,
        latency_sec=latency,
        prompt=prompt,
    )


def save_results(results: list[RawResult], label: str, layer_stats: dict[str, Any]) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = RESULTS_DIR / f"{stamp}-{label}.json"
    payload = {
        "label": label,
        "created_utc": stamp,
        "layer_stats": layer_stats,
        "results": [r.to_dict() for r in results],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
