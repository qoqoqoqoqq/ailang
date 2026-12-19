"""P0-3 Effect 标注：副作用声明、访问控制、并行分析。TDD 测试。"""

from ailang.diagnostics import DiagnosticCode, DiagnosticSeverity
from ailang.effects import (
    Effect,
    EffectAnnotation,
    EffectChecker,
    EffectConflict,
    ParallelPlan,
)


def test_effect_annotation_declares_side_effects():
    ann = EffectAnnotation(
        function_name="save_report",
        effects={Effect.WRITE_FILE, Effect.DATABASE},
    )

    assert Effect.WRITE_FILE in ann.effects
    assert Effect.NETWORK not in ann.effects
    assert ann.is_pure is False


def test_pure_function_has_no_effects():
    ann = EffectAnnotation(function_name="compute", effects=set())
    assert ann.is_pure is True


def test_access_control_rejects_undeclared_effect():
    """函数实际用了 NETWORK，但只声明了 READ_FILE → 违规诊断。"""
    checker = EffectChecker(
        policy={"NETWORK": DiagnosticSeverity.ERROR}
    )
    ann = EffectAnnotation(function_name="fetch", effects={Effect.READ_FILE})

    result = checker.check(ann, observed_effects={Effect.NETWORK})

    assert result.allowed is False
    assert len(result.diagnostics) == 1
    diag = result.diagnostics[0]
    assert diag.code == DiagnosticCode.EFFECT_VIOLATION
    assert diag.severity == DiagnosticSeverity.ERROR
    assert "NETWORK" in diag.message


def test_access_control_allows_declared_effect():
    checker = EffectChecker(policy={"NETWORK": DiagnosticSeverity.ERROR})
    ann = EffectAnnotation(function_name="fetch", effects={Effect.NETWORK})

    result = checker.check(ann, observed_effects={Effect.NETWORK})

    assert result.allowed is True
    assert not result.diagnostics


def test_parallel_analysis_detects_write_conflict():
    """两个都 WRITE_FILE 的函数不能并行。"""
    checker = EffectChecker(policy={})
    a = EffectAnnotation("a", {Effect.WRITE_FILE})
    b = EffectAnnotation("b", {Effect.WRITE_FILE})

    plan = checker.plan_parallel([a, b])

    assert isinstance(plan, ParallelPlan)
    assert plan.can_parallel is False
    assert len(plan.conflicts) == 1
    assert plan.conflicts[0].effect == Effect.WRITE_FILE


def test_parallel_analysis_allows_pure_functions():
    checker = EffectChecker(policy={})
    a = EffectAnnotation("a", set())
    b = EffectAnnotation("b", set())

    plan = checker.plan_parallel([a, b])

    assert plan.can_parallel is True
    assert not plan.conflicts
