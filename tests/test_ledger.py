"""契约可信机制补强（ROADMAP P1-1 / Onus ledger + vacuity）TDD 测试。"""
from __future__ import annotations

from dataclasses import FrozenInstanceError, fields

import pytest

from ailang.diagnostics import DiagnosticCode, DiagnosticSeverity, SourceLocation
from ailang.ledger import (
    ContractLedger,
    LedgerResult,
    LedgerState,
    ObligationLedgerEntry,
    check_vacuity,
    detect_weakening,
    reconcile,
)
from ailang.trust import (
    ContractSource,
    Obligation,
    ObligationState,
    TrustCheckResult,
)


def _contract(function="fetch", obligations=(), **kw):
    return ContractSource(function=function, obligations=obligations, **kw)


# ── 1. 账本字段固定 + 不可变 ─────────────────────────────────────────────

def test_ledger_entry_has_exact_fixed_fields():
    assert {f.name for f in fields(ObligationLedgerEntry)} == {
        "state", "reason", "location", "verifier", "last_verified_env",
    }


def test_ledger_entry_is_frozen():
    entry = ObligationLedgerEntry(
        state=LedgerState.CHECKED, reason="ok",
        location=SourceLocation("fetch", 0), verifier="TrustChecker",
        last_verified_env="ci",
    )
    with pytest.raises(FrozenInstanceError):
        entry.state = LedgerState.UNKNOWN


# ── 2. 三类对账 ──────────────────────────────────────────────────────────

def test_reconcile_checked_when_env_present():
    contract = _contract(obligations=(Obligation("post", ObligationState.PROVED),))
    result = reconcile(contract, {"post": "ci"})
    assert isinstance(result, LedgerResult)
    assert result.entries[0].state == LedgerState.CHECKED
    assert result.entries[0].last_verified_env == "ci"
    assert result.counts == {"checked": 1, "skipped": 0, "unknown": 0}


def test_reconcile_skipped_when_env_explicitly_none():
    contract = _contract(obligations=(Obligation("post", ObligationState.PROVED),))
    result = reconcile(contract, {"post": None})
    assert result.entries[0].state == LedgerState.SKIPPED
    assert result.entries[0].last_verified_env is None
    assert result.counts["skipped"] == 1


def test_reconcile_unknown_when_env_missing():
    contract = _contract(obligations=(Obligation("post", ObligationState.PROVED),))
    result = reconcile(contract, {})
    assert result.entries[0].state == LedgerState.UNKNOWN
    assert result.counts["unknown"] == 1


def test_missing_env_never_counted_as_proved():
    """即使义务本身是 PROVED，缺验证环境也绝不当 proved/checked。"""
    contract = _contract(obligations=(Obligation("post", ObligationState.PROVED),))
    result = reconcile(contract, {})
    assert result.entries[0].state not in (
        LedgerState.CHECKED, ObligationState.PROVED,
    )


def test_reconcile_preserves_obligation_order_and_location():
    contract = _contract(
        "fetch",
        (Obligation("post", ObligationState.PROVED),
         Obligation("network", ObligationState.RUNTIME_CHECK)),
    )
    result = reconcile(contract, {"post": "ci", "network": "staging"})
    assert [e.location.function for e in result.entries] == ["fetch", "fetch"]
    assert result.counts["checked"] == 2


# ── 3. 两级空洞 ──────────────────────────────────────────────────────────

def test_vacuity_total_when_no_obligations():
    contract = _contract(vacuous=True, obligations=())
    diags = check_vacuity(contract)
    assert len(diags) == 1
    assert diags[0].code == DiagnosticCode.VACUOUS_CONTRACT
    assert diags[0].metadata["vacuum_kind"] == "total"


def test_vacuity_partial_when_some_obligation_marked_vacuous():
    contract = _contract(obligations=(
        Obligation("post", ObligationState.PROVED),
        Obligation("vacuous-any-implementation", ObligationState.PROVED),
    ))
    diags = check_vacuity(contract)
    assert len(diags) == 1
    assert diags[0].code == DiagnosticCode.VACUOUS_CONTRACT
    assert diags[0].metadata["vacuum_kind"] == "partial"


def test_vacuity_returns_empty_for_healthy_contract():
    contract = _contract(obligations=(Obligation("post", ObligationState.PROVED),))
    assert check_vacuity(contract) == []


# ── 4. 反作弊 ────────────────────────────────────────────────────────────

def test_detect_weakening_flags_downgrade_to_assumed():
    before = _contract(obligations=(Obligation("post", ObligationState.PROVED),))
    after = _contract(obligations=(Obligation("post", ObligationState.ASSUMED),))
    diags = detect_weakening(before, after)
    assert any(
        d.code == DiagnosticCode.CONTRACT_WEAKENED
        and d.severity == DiagnosticSeverity.ERROR
        and d.fixes
        for d in diags
    )


def test_detect_weakening_flags_deleted_obligation():
    before = _contract(obligations=(
        Obligation("post", ObligationState.PROVED),
        Obligation("network", ObligationState.RUNTIME_CHECK),
    ))
    after = _contract(obligations=(Obligation("post", ObligationState.PROVED),))
    diags = detect_weakening(before, after)
    assert any(
        d.code == DiagnosticCode.CONTRACT_WEAKENED
        and "network" in d.message
        for d in diags
    )


def test_detect_weakening_clean_when_strengthened():
    before = _contract(obligations=(Obligation("post", ObligationState.ASSUMED),))
    after = _contract(obligations=(Obligation("post", ObligationState.PROVED),))
    assert detect_weakening(before, after) == []


# ── 5. 确定性 ────────────────────────────────────────────────────────────

def test_reconcile_is_deterministic():
    contract = _contract(obligations=(
        Obligation("post", ObligationState.PROVED),
        Obligation("network", ObligationState.RUNTIME_CHECK),
    ))
    env = {"post": "ci"}
    assert reconcile(contract, env) == reconcile(contract, env)


# ── 6. 与 TrustChecker 组合 ──────────────────────────────────────────────

def test_contract_ledger_composes_with_trust_checker():
    ledger = ContractLedger(strict=True)
    contract = _contract(obligations=(Obligation("post", ObligationState.PROVED),))
    result = ledger.trust_check(contract)
    assert isinstance(result, TrustCheckResult)
    assert result.trusted is True
    assert isinstance(ledger.reconcile(contract, {"post": "ci"}), LedgerResult)
    assert ledger.check_vacuity(contract) == []
