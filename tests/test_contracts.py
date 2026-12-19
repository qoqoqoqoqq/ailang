"""P0-2 契约验证 + 自动修复闭环：TDD 测试。"""

import pytest

from ailang.contracts import (
    Contract,
    ContractVerifier,
    RepairLoopResult,
    RepairOutcome,
    VerificationResult,
)
from ailang.diagnostics import DiagnosticCode, DiagnosticSeverity


def add(a: int, b: int) -> int:
    return a + b


def bad_add(a: int, b: int) -> int:
    return a - b  # 违反后置条件


def test_verifier_passes_when_postcondition_holds():
    contract = Contract(
        function_name="add",
        preconditions=[lambda a, b: isinstance(a, int) and isinstance(b, int)],
        postconditions=[lambda result, a, b: result == a + b],
    )
    verifier = ContractVerifier()

    result = verifier.verify(add, contract, args=(2, 3))

    assert isinstance(result, VerificationResult)
    assert result.passed is True
    assert not result.diagnostics


def test_verifier_reports_contract_violation_with_machine_readable_diagnostic():
    contract = Contract(
        function_name="bad_add",
        preconditions=[],
        postconditions=[lambda result, a, b: result == a + b],
    )
    verifier = ContractVerifier()

    result = verifier.verify(bad_add, contract, args=(2, 3))

    assert result.passed is False
    assert len(result.diagnostics) == 1
    diag = result.diagnostics[0]
    assert diag.code == DiagnosticCode.CONTRACT_VIOLATION
    assert diag.severity == DiagnosticSeverity.ERROR
    assert diag.location.function == "bad_add"
    assert "postcondition" in diag.message


def test_repair_loop_calls_fixer_until_contract_passes():
    """自动修复闭环：验证失败 → 调修复器 → 再验证，直到通过。"""
    contract = Contract(
        function_name="fixable_add",
        preconditions=[],
        postconditions=[lambda result, a, b: result == a + b],
    )

    calls = {"count": 0}

    def buggy(a, b):
        return a - b

    def fixer(diagnostics, current_fn):
        calls["count"] += 1
        # AI 根据结构化诊断修复：把减号改成加号
        def fixed(a, b):
            return a + b
        return fixed

    result = ContractVerifier().repair(buggy, contract, args=(2, 3), fixer=fixer, max_attempts=3)

    assert isinstance(result, RepairLoopResult)
    assert result.outcome == RepairOutcome.FIXED
    assert result.attempts == 1
    assert calls["count"] == 1
    assert result.final_result.passed is True


def test_repair_loop_stops_at_max_attempts_without_fix():
    contract = Contract(
        function_name="stubborn",
        preconditions=[],
        postconditions=[lambda result, a, b: result == a + b],
    )

    def buggy(a, b):
        return a * b

    def useless_fixer(diagnostics, current_fn):
        return current_fn  # 没修好

    result = ContractVerifier().repair(buggy, contract, args=(2, 3), fixer=useless_fixer, max_attempts=2)

    assert result.outcome == RepairOutcome.UNFIXED
    assert result.attempts == 2
    assert result.final_result.passed is False
    assert len(result.diagnostics) >= 1


def test_precondition_failure_is_reported_separately():
    contract = Contract(
        function_name="add",
        preconditions=[lambda a, b: a >= 0 and b >= 0],
        postconditions=[lambda result, a, b: result == a + b],
    )

    result = ContractVerifier().verify(add, contract, args=(-1, 3))

    assert result.passed is False
    assert result.diagnostics[0].code == DiagnosticCode.CONTRACT_VIOLATION
    assert "precondition" in result.diagnostics[0].message
