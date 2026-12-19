"""P0-5 契约可信机制：义务三态 + 空洞契约报警 + 交叉验证。TDD 测试。"""

from ailang.diagnostics import DiagnosticCode, DiagnosticSeverity
from ailang.trust import (
    ContractSource,
    Obligation,
    ObligationState,
    TrustCheckResult,
    TrustChecker,
)


def test_obligation_carries_one_of_three_states():
    """义务三态取代 UNVERIFIED 两分法。"""
    proved = Obligation("post", ObligationState.PROVED)
    runtime = Obligation("post", ObligationState.RUNTIME_CHECK)
    assumed = Obligation("assumed", ObligationState.ASSUMED)

    assert proved.is_proved is True
    assert runtime.needs_runtime_check is True
    assert assumed.is_assumed is True
    assert {s.value for s in ObligationState} == {
        "proved",
        "runtime_check",
        "assumed",
    }


def test_strict_mode_rejects_assumed_obligation():
    contract = ContractSource(
        function="fetch",
        obligations=(
            Obligation("post", ObligationState.PROVED),
            Obligation("network-safe", ObligationState.ASSUMED),
        ),
        generated_in_separate_step=True,
        cross_validated=True,
    )

    result = TrustChecker(strict=True).check(contract)

    assert result.trusted is False
    assert any(
        d.code == DiagnosticCode.CONTRACT_UNTRUSTED
        and d.severity == DiagnosticSeverity.ERROR
        and "assumed" in d.message
        for d in result.diagnostics
    )


def test_lenient_mode_allows_assumed_but_keeps_warning():
    contract = ContractSource(
        function="fetch",
        obligations=(Obligation("network-safe", ObligationState.ASSUMED),),
        generated_in_separate_step=True,
        cross_validated=True,
    )

    result = TrustChecker(strict=False).check(contract)

    assert result.trusted is True
    assert any(
        d.code == DiagnosticCode.CONTRACT_UNTRUSTED
        and d.severity == DiagnosticSeverity.WARNING
        for d in result.diagnostics
    )


def test_rejects_contract_generated_in_same_step_as_implementation():
    contract = ContractSource(
        function="add",
        obligations=(Obligation("post", ObligationState.PROVED),),
        generated_in_separate_step=False,
        cross_validated=True,
    )

    result = TrustChecker(strict=True).check(contract)

    assert result.trusted is False
    assert any(
        d.code == DiagnosticCode.CONTRACT_UNTRUSTED and "separate step" in d.message
        for d in result.diagnostics
    )


def test_rejects_contract_without_cross_validation():
    contract = ContractSource(
        function="add",
        obligations=(Obligation("post", ObligationState.PROVED),),
        generated_in_separate_step=True,
        cross_validated=False,
    )

    result = TrustChecker(strict=True).check(contract)

    assert result.trusted is False
    assert any(
        d.code == DiagnosticCode.CONTRACT_UNTRUSTED and "cross" in d.message.lower()
        for d in result.diagnostics
    )


def test_reports_vacuous_contract():
    """对任何实现都成立的空洞契约必须报警。"""
    contract = ContractSource(
        function="add",
        obligations=(),
        generated_in_separate_step=True,
        cross_validated=True,
        vacuous=True,
    )

    result = TrustChecker(strict=True).check(contract)

    assert result.trusted is False
    assert any(
        d.code == DiagnosticCode.VACUOUS_CONTRACT and "vacuous" in d.message.lower()
        for d in result.diagnostics
    )


def test_fully_trusted_contract_passes():
    contract = ContractSource(
        function="add",
        obligations=(Obligation("post", ObligationState.PROVED),),
        generated_in_separate_step=True,
        cross_validated=True,
    )

    result = TrustChecker(strict=True).check(contract)

    assert result.trusted is True
    assert isinstance(result, TrustCheckResult)
    assert not result.diagnostics
