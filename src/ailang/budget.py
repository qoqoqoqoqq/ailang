"""Core module for the P0 "budget view endpoint": semantic field scoring and
ranking + token budget selection.

Inspired by Aider's repo map idea of "graph ranking + binary search over a
token budget", but the **ranking weights must be replaced with ailang's
semantic fields** (effect categories / obligation states / query hits), not
its naming heuristics. Pure functions + frozen dataclasses throughout, no
new dependencies.

- ``rank_functions``: score each function by semantic fields, return in
  descending order, explainable (score + reasons).
- ``select_within_budget``: greedily select by rank, **never exceeding the
  budget**; large items that don't fit are skipped while smaller ones are
  still tried; deterministic (same input yields the same result).

Input can be ``FunctionDraft`` / ``FunctionRecord`` / ``IRFunction`` /
``ProjectDraft``, or a list of them. Tokens are estimated as the compact
text length from ``CompactSyntax.encode`` // 4.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .adapter import FunctionDraft, ProjectDraft
from .crosslang import IRFunction
from .query import FunctionRecord, ProjectIndex, Query
from .tokenopt import CompactSyntax
from .trust import Obligation, ObligationState

# Semantic effect category weights: the stronger the side effect and the
# closer it gets to the outside world, the more it deserves context space.
# NETWORK/DATABASE are highest (aligned with Aider's high-value nodes, but
# justified by effect semantics rather than naming).
EFFECT_WEIGHTS: dict[str, int] = {
    "network": 40,
    "database": 40,
    "write_file": 20,
    "read_file": 15,
    "cache": 10,
    "raise": 5,
    "parse": 5,
}

# Obligation state weights: unproven obligations (ASSUMED/RUNTIME_CHECK)
# need the most AI/human attention and get higher priority.
OBLIGATION_WEIGHTS: dict[ObligationState, int] = {
    ObligationState.ASSUMED: 35,
    ObligationState.RUNTIME_CHECK: 20,
    ObligationState.PROVED: 5,
}

# Bonus for functions hit by a query (semantic version of personalization:
# a hit = what the user currently cares about). It still contributes to the
# score and ranks hits ahead of non-hits *within the hit tier*; the tier-first
# ordering itself is applied by ``rank_functions`` (query hits must never be
# pushed behind high-effect functions that are off-task).
QUERY_HIT_BONUS = 15


@dataclass(frozen=True)
class RankedItem:
    """Ranking result for one function: score, explainable reasons, compact text, and token cost."""

    name: str
    key: str  # sort tie-break key (= name) for determinism
    score: int
    reasons: tuple[str, ...] = field(default_factory=tuple)
    text: str = ""
    token_cost: int = 0
    query_hit: bool = False  # task-relevance tier: all hits rank ahead of non-hits


@dataclass(frozen=True)
class BudgetSelection:
    """Selection within the budget. selected is in descending rank order; estimated_tokens <= budget is never exceeded."""

    selected: tuple[RankedItem, ...] = field(default_factory=tuple)
    estimated_tokens: int = 0
    total_score: int = 0


# ---- Input normalization ----

def _flatten(items: object) -> list[tuple[str, tuple[str, ...], tuple[str, ...]]]:
    """Normalize any supported input into a list of (name, params, effects) triples."""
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
    """Normalize raw effect strings into known categories (case/alias
    insensitive, deduplicated with order preserved).

    For example ``DATABASE_READ`` -> ``database``. Only known categories are
    recognized; no semantics are invented.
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
    """Resolve the query-hit parameter into a set of function names. A Query
    goes through ProjectIndex, guaranteeing the same semantics as /api/query."""
    if query_hits is None:
        return set()
    if isinstance(query_hits, Query):
        index = ProjectIndex()
        for name, _params, effects in normalized:
            index.add(FunctionRecord(name, [], list(effects)))
        return {r.function_name for r in index.query(query_hits)}
    return set(query_hits)


def estimate_tokens(text: str) -> int:
    """Estimate tokens: about 1 token per 4 characters of compact text (deterministic, no new dependencies)."""
    return len(text) // 4


# ---- Core API ----

def rank_functions(
    items: object,
    *,
    obligations: dict[str, tuple[ObligationState | Obligation, ...]] | None = None,
    query_hits: set[str] | frozenset[str] | Query | None = None,
) -> list[RankedItem]:
    """Score functions by semantic fields and rank them in descending order.

    Score = sum of effect category weights + the weight of the
    highest-risk obligation state + the query-hit bonus. ``reasons`` lists
    the source of each point for explainability/review.

    Ordering has two tiers: when ``query_hits`` is provided, **all hit
    functions rank ahead of all non-hit functions**, so the task-relevant
    subset is not buried under high-effect functions that are off-task
    (the +15 hit bonus alone could not beat a single ``network`` effect's
    +40). Within each tier, ordering is by score, then by ascending name, so
    input order does not affect the result (deterministic).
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
                query_hit=name in hits,
            )
        )

    ranked.sort(key=lambda item: (0 if item.query_hit else 1, -item.score, item.key))
    return ranked


def select_within_budget(
    items: object,
    budget: int,
    *,
    obligations: dict[str, tuple[ObligationState | Obligation, ...]] | None = None,
    query_hits: set[str] | frozenset[str] | Query | None = None,
) -> BudgetSelection:
    """Select the highest-scoring subset within the token budget, **never
    exceeding the budget**.

    Greedy in descending rank order: take an item if it fits, skip it and
    keep trying smaller ones otherwise. Each item's text is estimated with
    CompactSyntax; total cost is the sum of the per-item estimates
    (conservative, separators are not undercounted).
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
