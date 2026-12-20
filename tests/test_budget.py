"""P0「预算视图端点」核心模块测试（TDD）。

硬约束：排名必须基于语义字段（effect 类型 / 义务状态 / 查询命中），
不是 Aider 那种命名启发式；预算选择绝不突破预算且确定性。
"""

from __future__ import annotations

from ailang.adapter import FunctionDraft, ProjectDraft
from ailang.budget import (
    EFFECT_WEIGHTS,
    OBLIGATION_WEIGHTS,
    QUERY_HIT_BONUS,
    BudgetSelection,
    RankedItem,
    estimate_tokens,
    rank_functions,
    select_within_budget,
)
from ailang.crosslang import IRFunction
from ailang.query import FunctionRecord, Query, QueryField, QueryOperator
from ailang.tokenopt import CompactSyntax
from ailang.trust import Obligation, ObligationState


def _draft(name, effects=(), *, origin="m.py", line=1):
    return FunctionDraft(name, ("a",), (), tuple(effects), "", origin, line)


# ---- 语义字段确实影响排名（对照） ----

def test_effect_semantics_drive_ranking():
    plain = _draft("plain")
    net = _draft("net", ("network",))
    ranked = rank_functions([plain, net])

    assert [item.name for item in ranked] == ["net", "plain"]
    assert any("network" in r for r in ranked[0].reasons)
    assert ranked[0].score > ranked[1].score


def test_database_and_uppercase_effect_aliases_get_high_weight():
    ranked = rank_functions([_draft("normal", ("parse",)), _draft("db", ("DATABASE_READ",))])
    assert ranked[0].name == "db"
    assert any("database" in r for r in ranked[0].reasons)
    assert EFFECT_WEIGHTS["network"] == EFFECT_WEIGHTS["database"]


def test_obligation_state_changes_ranking():
    fs = [_draft("p"), _draft("r"), _draft("a")]
    obligations = {
        "p": (ObligationState.PROVED,),
        "r": (ObligationState.RUNTIME_CHECK,),
        "a": (ObligationState.ASSUMED,),
    }
    ranked = rank_functions(fs, obligations=obligations)

    assert [item.name for item in ranked] == ["a", "r", "p"]
    assert OBLIGATION_WEIGHTS[ObligationState.ASSUMED] > OBLIGATION_WEIGHTS[ObligationState.RUNTIME_CHECK]
    assert OBLIGATION_WEIGHTS[ObligationState.RUNTIME_CHECK] > OBLIGATION_WEIGHTS[ObligationState.PROVED]


def test_obligation_objects_are_accepted_too():
    fs = [_draft("f")]
    obligations = {"f": (Obligation("限流", ObligationState.ASSUMED),)}
    item = rank_functions(fs, obligations=obligations)[0]
    assert item.score == OBLIGATION_WEIGHTS[ObligationState.ASSUMED]
    assert any("ASSUMED" in r for r in item.reasons)


def test_query_hit_adds_score():
    fs = [_draft("target", ("parse",)), _draft("other", ("parse",))]
    ranked = rank_functions(fs, query_hits={"target"})

    assert ranked[0].name == "target"
    assert any("query" in r for r in ranked[0].reasons)
    assert ranked[0].score - ranked[1].score == QUERY_HIT_BONUS


def test_query_object_resolves_hits_through_index():
    fs = [_draft("hit"), _draft("miss")]
    q = Query(QueryField.FUNCTION_NAME, QueryOperator.EQUALS, "hit")
    ranked = rank_functions(fs, query_hits=q)
    assert ranked[0].name == "hit"


def test_score_is_explainable_and_additive():
    item = rank_functions(
        [_draft("f", ("network", "parse"))],
        obligations={"f": (ObligationState.ASSUMED,)},
        query_hits={"f"},
    )[0]
    assert item.score == (
        EFFECT_WEIGHTS["network"]
        + EFFECT_WEIGHTS["parse"]
        + OBLIGATION_WEIGHTS[ObligationState.ASSUMED]
        + QUERY_HIT_BONUS
    )
    assert any("effect" in r for r in item.reasons)
    assert any("obligation" in r for r in item.reasons)
    assert any("query" in r for r in item.reasons)


def test_plain_function_has_zero_score_and_no_reasons():
    item = rank_functions([_draft("plain")])[0]
    assert item.score == 0
    assert not item.reasons


# ---- token 估算与预算约束 ----

def test_estimate_tokens_uses_compact_encoding():
    text = CompactSyntax.encode(IRFunction("f", ["a"], ["network"]))
    assert estimate_tokens(text) == len(text) // 4


def test_ranked_item_text_matches_compact_syntax():
    d = _draft("f", ("network", "parse"))
    item = rank_functions([d])[0]
    assert item.text == CompactSyntax.encode(IRFunction("f", ["a"], ["network", "parse"]))
    assert item.token_cost == estimate_tokens(item.text)
    assert isinstance(item, RankedItem)


def test_budget_never_exceeded_and_prefers_high_score():
    fs = [_draft("plain"), _draft("cache", ("cache",)), _draft("net", ("network",))]
    ranked = rank_functions(fs)
    budget = sum(item.token_cost for item in ranked[:2])

    selection = select_within_budget(fs, budget)

    assert isinstance(selection, BudgetSelection)
    assert selection.estimated_tokens <= budget
    assert [item.name for item in selection.selected] == [item.name for item in ranked[:2]]
    assert selection.total_score == sum(item.score for item in ranked[:2])


def test_oversized_single_item_is_skipped():
    huge = _draft("huge", ("network",) * 50)
    small = _draft("s")
    selection = select_within_budget([huge, small], 1)

    assert selection.estimated_tokens <= 1
    assert all(item.name != "huge" for item in selection.selected)
    assert [item.name for item in selection.selected] == ["s"]


def test_zero_or_negative_budget_selects_nothing():
    fs = [_draft("f", ("network",))]
    for budget in (0, -5):
        selection = select_within_budget(fs, budget)
        assert not selection.selected
        assert selection.estimated_tokens == 0
        assert selection.total_score == 0


# ---- 确定性与空输入 ----

def test_deterministic_ordering_and_repeatability():
    fs = [_draft("b", ("parse",)), _draft("a", ("parse",))]
    r1 = rank_functions(fs)
    r2 = rank_functions(list(reversed(fs)))
    assert [item.key for item in r1] == [item.key for item in r2] == ["a", "b"]

    fs2 = [_draft("net", ("network",)), _draft("parse", ("parse",))]
    assert rank_functions(fs2) == rank_functions(list(reversed(fs2)))

    selection1 = select_within_budget(fs2, 1000)
    selection2 = select_within_budget(list(reversed(fs2)), 1000)
    assert selection1 == selection2


def test_empty_inputs():
    assert not rank_functions([])
    assert not rank_functions(ProjectDraft("root", (), 0))
    selection = select_within_budget([], 1000)
    assert not selection.selected
    assert selection.estimated_tokens == 0


def test_accepts_mixed_input_types():
    rec = FunctionRecord("rec", ["dep"], ["database"])
    draft = _draft("dr", ("network",))
    project = ProjectDraft("root", (_draft("pj", ("cache",)),), 1)
    ranked = rank_functions([rec, draft, project])
    assert {item.name for item in ranked} == {"rec", "dr", "pj"}
