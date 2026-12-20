"""众包 A/B 验证工具链的核心（纯逻辑，只依赖 stdlib + 现有 ailang 类型）。

设计见 docs/superpowers/specs/2026-12-20-community-ab-design.md。
口径对齐 experiments/metrics.py（compare_groups 支持任意组名）与
experiments/runtime.py（judge 字符级判定、token/latency 字段）。

三组定义（与隔离实验 isolation-report.md 一致）：
- A  = 裸源码片段；
- B2 = 源码 + 裸符号清单（只有函数名，≈200 token 基线，无 effect/依赖/契约）；
- B  = 源码 + 完整 ailang 语义层（semantic_xml 由调用方用 schema.render_context 生成）。

隐私：bundle 默认只含字段白名单；answer 仅在显式 --include-answers 时附带，
且经脱敏；prompt 永不进 bundle。判定由贡献者本地提供的 judge 完成。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from experiments.metrics import ExperimentRecord, compare_groups

SCHEMA_VERSION = 1

#: bundle 每条记录默认且必交的字段白名单（answer/prompt 不在其中）。
BUNDLE_FIELDS = (
    "task_id",
    "group",
    "model",
    "passed",
    "input_tokens",
    "output_tokens",
    "latency_sec",
)


@dataclass(frozen=True)
class CommunityRecord:
    """贡献者一次组内运行的记录。字段口径与 metrics.ExperimentRecord 一致。

    ``answer`` 单独存于内存，默认不进 bundle；仅 make_bundle(include_answers=True)
    才把它脱敏后写入。
    """

    task_id: str
    group: str
    model: str
    passed: bool
    input_tokens: int
    output_tokens: int
    latency_sec: float
    answer: str = ""


# ── 题面 ────────────────────────────────────────────────────────────────────


def build_contexts(
    source_snippet: str,
    symbols: list[str] | tuple[str, ...],
    semantic_xml: str,
    *,
    question: str = "",
) -> dict[str, str]:
    """生成 A/B2/B 三组题面；三组共用同一份源码与同一个问题。

    ``semantic_xml`` 由调用方传入（通常用 ``schema.render_context(...)`` 生成）；
    本函数不内联实现体，也不引入 ailang 之外的依赖。
    """
    head = "=== 源码片段 ===\n" + source_snippet
    tail = "=== 问题 ===\n" + question + "\n请回答："
    bare = "[ailang bare symbol list] symbols in scope:\n" + "\n".join(symbols)
    return {
        "A": head + "\n" + tail,
        "B2": head + "\n=== 裸符号清单 ===\n" + bare + "\n" + tail,
        "B": head + "\n=== ailang 语义层 ===\n" + semantic_xml + "\n" + tail,
    }


# ── 脱敏 ────────────────────────────────────────────────────────────────────

_PATH_PATTERNS = (
    re.compile(r"/mnt/\S+"),          # WSL 挂载路径 /mnt/c/...
    re.compile(r"[A-Za-z]:\\\S+"),    # Windows 路径 C:\...
)
_SECRET_PATTERNS = (
    # KEY=value 整体替换（ARK_API_KEY=xxx 等非 sk- 前缀的值也覆盖）
    re.compile(r"(?i)\b(?:ARK_API_KEY|API_KEY|SECRET_KEY|ACCESS_KEY|TOKEN|PASSWORD)\s*=\s*\S+"),
    re.compile(r"sk-[A-Za-z0-9_-]{6,}"),   # OpenAI 风格 sk-xxx
    re.compile(r"AKIA[A-Z0-9]{8,}"),       # AWS access key id
)


def redact(text: str) -> str:
    """去掉绝对路径（替换为 [path]）与密钥（替换为 [redacted]）。"""
    out = text
    for pattern in _PATH_PATTERNS:
        out = pattern.sub("[path]", out)
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub("[redacted]", out)
    return out


# ── 打包 ────────────────────────────────────────────────────────────────────


def make_bundle(
    records: list[CommunityRecord],
    *,
    include_answers: bool = False,
) -> dict[str, Any]:
    """产出脱敏 JSON 包。默认不含 answer/prompt；显式 include_answers 才附答案。"""
    bundled: list[dict[str, Any]] = []
    for r in records:
        item: dict[str, Any] = {
            "task_id": r.task_id,
            "group": r.group,
            "model": r.model,
            "passed": bool(r.passed),
            "input_tokens": int(r.input_tokens),
            "output_tokens": int(r.output_tokens),
            "latency_sec": round(float(r.latency_sec), 3),
        }
        if include_answers:
            item["answer"] = redact(r.answer)
        bundled.append(item)
    return {
        "schema_version": SCHEMA_VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "records": bundled,
    }


# ── 运行 ────────────────────────────────────────────────────────────────────

CallModel = Callable[[str], tuple[str, int, int, float]]
Judge = Callable[[str, str], bool]


def run_ab(
    task_id: str,
    call_model: CallModel,
    groups: Mapping[str, str],
    judge: Judge,
    *,
    model: str = "",
) -> list[CommunityRecord]:
    """对每组各跑一次；passed 直接取 judge(task_id, answer) 返回值。

    ``call_model(prompt)`` 由贡献者提供，返回
    ``(answer, input_tokens, output_tokens, latency_sec)``。
    """
    out: list[CommunityRecord] = []
    for group, prompt in groups.items():
        answer, input_tokens, output_tokens, latency = call_model(prompt)
        out.append(
            CommunityRecord(
                task_id=task_id,
                group=group,
                model=model,
                passed=bool(judge(task_id, answer)),
                input_tokens=int(input_tokens),
                output_tokens=int(output_tokens),
                latency_sec=float(latency),
                answer=answer,
            )
        )
    return out


# ── 汇总 ────────────────────────────────────────────────────────────────────


def to_experiment_records(records: list[CommunityRecord]) -> list[ExperimentRecord]:
    """转成 metrics.ExperimentRecord 供 compare_groups 使用。

    众包任务不做定位判定，located/expected 均为空集。
    """
    return [
        ExperimentRecord(
            r.task_id,
            r.group,
            r.passed,
            located=frozenset(),
            input_tokens=r.input_tokens,
            output_tokens=r.output_tokens,
            expected=frozenset(),
            model=r.model,
        )
        for r in records
    ]


def summarize(bundles: list[dict[str, Any]]) -> dict[str, Any]:
    """把多个 bundle 的记录汇总，复用 metrics.compare_groups 产出对比表数据。"""
    all_records: list[CommunityRecord] = []
    for bundle in bundles:
        for item in bundle.get("records", ()):
            all_records.append(
                CommunityRecord(
                    task_id=item["task_id"],
                    group=item["group"],
                    model=item.get("model", ""),
                    passed=bool(item["passed"]),
                    input_tokens=int(item.get("input_tokens", 0)),
                    output_tokens=int(item.get("output_tokens", 0)),
                    latency_sec=float(item.get("latency_sec", 0.0)),
                    answer=item.get("answer", ""),
                )
            )
    return compare_groups(to_experiment_records(all_records))
