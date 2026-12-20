"""P0「预算视图端点」核心模块：语义字段打分排名 + token 预算选择。

借鉴 Aider repo map 的「图排名 + token 预算二分」思路，但**排名权重必须
换成 ailang 的语义字段**（effect 类型 / 义务状态 / 查询命中），不抄它的
命名启发式。全部为纯函数 + 冻结数据类，无新依赖。

- ``rank_functions``：按语义字段给每个函数打分，降序返回，可解释（score + reasons）。
- ``select_within_budget``：按排名贪心选择，**绝不突破预算**；放不下的大项跳过，
  继续尝试更小的项；确定性（相同输入得到相同结果）。

输入可是 ``FunctionDraft`` / ``FunctionRecord`` / ``IRFunction`` / ``ProjectDraft``
或由它们组成的列表。token 用 ``CompactSyntax.encode`` 的紧凑文本长度 //4 估算。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .adapter import FunctionDraft, ProjectDraft
from .crosslang import IRFunction
from .query import FunctionRecord, ProjectIndex, Query
from .tokenopt import CompactSyntax
from .trust import Obligation, ObligationState

# 语义 effect 类别权重：副作用越强、越接近外部世界，越值得占用上下文。
# NETWORK/DATABASE 最高（对齐 Aider 高价值节点，但依据是 effect 语义而非命名）。
EFFECT_WEIGHTS: dict[str, int] = {
    "network": 40,
    "database": 40,
    "write_file": 20,
    "read_file": 15,
    "cache": 10,
    "raise": 5,
    "parse": 5,
}

# 义务状态权重：未证明的义务（ASSUMED/RUNTIME_CHECK）最需 AI/人关注，优先级更高。
OBLIGATION_WEIGHTS: dict[ObligationState, int] = {
    ObligationState.ASSUMED: 35,
    ObligationState.RUNTIME_CHECK: 20,
    ObligationState.PROVED: 5,
}

# 被查询命中的函数加分（personalization 的语义版本：命中=用户当前关注点）。
QUERY_HIT_BONUS = 15


@dataclass(frozen=True)
class RankedItem:
    """一个函数的排名结果：分数、可解释理由、紧凑文本与 token 成本。"""

    name: str
    key: str  # 排序 tie-break 键（= name），保证确定性
    score: int
    reasons: tuple[str, ...] = field(default_factory=tuple)
    text: str = ""
    token_cost: int = 0


@dataclass(frozen=True)
class BudgetSelection:
    """预算内的选择结果。selected 按排名降序，绝不突破 estimated_tokens<=budget。"""

    selected: tuple[RankedItem, ...] = field(default_factory=tuple)
    estimated_tokens: int = 0
    total_score: int = 0


# ---- 输入规范化 ----

def _flatten(items: object) -> list[tuple[str, tuple[str, ...], tuple[str, ...]]]:
    """把任意支持的输入规范成 (name, params, effects) 三元组列表。"""
    if isinstance(items, ProjectDraft):
        seq: Iterable[object] = items.functions
    elif isinstance(items, (FunctionDraft, FunctionRecord, IRFunction)):
        seq = [items]
    else:
        seq = list(items)  # type: ignore[arg-type]

    out: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []
    for item in seq:
        if isinstance(item, ProjectDraft):
            out.extend(
                (f.name, tuple(f.params), tuple(f.effects)) for f in item.functions
            )
        elif isinstance(item, FunctionDraft):
            out.append((item.name, tuple(item.params), tuple(item.effects)))
        elif isinstance(item, FunctionRecord):
            out.append((item.function_name, (), tuple(item.effects)))
        elif isinstance(item, IRFunction):
            out.append((item.name, tuple(item.params), tuple(item.effects)))
        else:
            raise TypeError(f"unsupported budget input: {type(item)!r}")
    return out


def _effect_categories(effects: tuple[str, ...]) -> list[str]:
    """把原始 effect 字符串规范化为已知类别（大小写/别名无关，去重且保序）。

    例如 ``DATABASE_READ`` -> ``database``。只识别已知类别，不发明语义。
    """
    lowered = [e.lower() for e in effects]
    found: list[str] = []
    for category in EFFECT_WEIGHTS:
        if any(category in raw for raw in lowered) and category not in found:
            found.append(category)
    return found


def _resolve_query_hits(
    query_hits: set[str] | frozenset[str] | Query | None,
    normalized: list[tuple[str, tuple[str, ...], tuple[str, ...]]],
) -> set[str]:
    """把查询命中参数解析成函数名集合。Query 走 ProjectIndex，保证与 /api/query 同口径。"""
    if query_hits is None:
        return set()
    if isinstance(query_hits, Query):
        index = ProjectIndex()
        for name, _params, effects in normalized:
            index.add(FunctionRecord(name, [], list(effects)))
        return {r.function_name for r in index.query(query_hits)}
    return set(query_hits)


def estimate_tokens(text: str) -> int:
    """估算 token：紧凑文本每 4 字符约 1 token（确定性、无新依赖）。"""
    return len(text) // 4


# ---- 核心 API ----

def rank_functions(
    items: object,
    *,
    obligations: dict[str, tuple[ObligationState | Obligation, ...]] | None = None,
    query_hits: set[str] | frozenset[str] | Query | None = None,
) -> list[RankedItem]:
    """按语义字段给函数打分并降序排名。

    分数 = effect 类别权重之和 + 最高危义务状态权重 + 查询命中加分。
    ``reasons`` 逐条说明得分来源，便于解释/审核。同分按 name 升序 tie-break，
    因此输入顺序不影响结果（确定性）。
    """
    normalized = _flatten(items)
    hits = _resolve_query_hits(query_hits, normalized)
    obligations = obligations or {}

    ranked: list[RankedItem] = []
    for name, params, effects in normalized:
        score = 0
        reasons: list[str] = []

        for category in _effect_categories(effects):
            weight = EFFECT_WEIGHTS[category]
            score += weight
            reasons.append(f"effect:{category}(+{weight})")

        states = [
            o.state if isinstance(o, Obligation) else o
            for o in obligations.get(name, ())
        ]
        if states:
            best = max(states, key=lambda s: OBLIGATION_WEIGHTS[s])
            weight = OBLIGATION_WEIGHTS[best]
            score += weight
            reasons.append(f"obligation:{best.value.upper()}(+{weight})")

        if name in hits:
            score += QUERY_HIT_BONUS
            reasons.append(f"query:hit(+{QUERY_HIT_BONUS})")

        text = CompactSyntax.encode(IRFunction(name, list(params), list(effects)))
        ranked.append(
            RankedItem(
                name=name,
                key=name,
                score=score,
                reasons=tuple(reasons),
                text=text,
                token_cost=estimate_tokens(text),
            )
        )

    ranked.sort(key=lambda item: (-item.score, item.key))
    return ranked


def select_within_budget(
    items: object,
    budget: int,
    *,
    obligations: dict[str, tuple[ObligationState | Obligation, ...]] | None = None,
    query_hits: set[str] | frozenset[str] | Query | None = None,
) -> BudgetSelection:
    """在 token 预算内选出最高分子集，**绝不突破预算**。

    按排名降序贪心：能放下就选，放不下就跳过继续试更小的项。单个条目的文本
    用 CompactSyntax 估算 token，总成本是各条目估算值之和（保守，不漏算分隔符）。
    """
    ranked = rank_functions(items, obligations=obligations, query_hits=query_hits)
    selected: list[RankedItem] = []
    used = 0
    for item in ranked:
        if used + item.token_cost <= budget:
            selected.append(item)
            used += item.token_cost
    return BudgetSelection(
        selected=tuple(selected),
        estimated_tokens=used,
        total_score=sum(item.score for item in selected),
    )
