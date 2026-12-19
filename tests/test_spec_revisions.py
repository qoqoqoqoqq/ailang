"""设计文档外部核实后的修订：约束解码范围 + 一致性独立校验。TDD 测试。"""

from ailang.constraints import (
    ConstraintCompiler,
    ConstraintScope,
    FieldSpec,
    FieldType,
    StructSpec,
)
from ailang.consistency import ConsistencyGuard, SemanticSnapshot, SourceFingerprint
from ailang.diagnostics import DiagnosticCode


def sample_struct() -> StructSpec:
    return StructSpec(
        name="FunctionSemantics",
        fields=(FieldSpec("function_name", FieldType.STRING),),
    )


def test_constraint_scope_defaults_to_semantic_layer_only():
    spec = sample_struct()
    compiler = ConstraintCompiler()

    schema = compiler.compile_json_schema(spec)

    assert compiler.scope == ConstraintScope.SEMANTIC_LAYER
    assert schema["x-ailang-scope"] == "semantic_layer"


def test_constraint_compiler_rejects_host_language_scope():
    """约束解码不得作用于宿主语言代码（arXiv:2606.21619）。"""
    try:
        ConstraintCompiler(scope=ConstraintScope.HOST_LANGUAGE)
    except ValueError as exc:
        assert "semantic layer" in str(exc)
    else:
        raise AssertionError("host-language constraint scope must be rejected")


def test_validation_rejects_host_code_input():
    """校验入口也要拒绝把宿主语言源码当语义层输出来校验。"""
    compiler = ConstraintCompiler()
    result = compiler.validate(sample_struct(), "def add(a, b):\n    return a + b")

    assert result.valid is False
    assert result.diagnostics[0].code == DiagnosticCode.SYNTAX_ERROR
    assert "semantic layer" in result.diagnostics[0].message.lower()


def test_consistency_guard_requires_independent_verification():
    """一致性守护必须重新独立比对源码，不能只信更新步骤是否成功。"""
    guard = ConsistencyGuard()
    snapshot = SemanticSnapshot(
        function="add",
        semantic_hash="hash-derived-from-source",
        source=SourceFingerprint(path="math.py", content_hash="hash-derived-from-source"),
        update_succeeded=True,
    )

    report = guard.check([snapshot], observed_source_hash="hash-that-actually-changed")

    assert report.has_drift is True
    assert report.drifts[0].code == DiagnosticCode.CONSISTENCY_DRIFT


def test_consistency_guard_clean_when_independent_hash_matches():
    guard = ConsistencyGuard()
    snapshot = SemanticSnapshot(
        function="add",
        semantic_hash="hash-v1",
        source=SourceFingerprint(path="math.py", content_hash="hash-v1"),
        update_succeeded=True,
    )

    report = guard.check([snapshot], observed_source_hash="hash-v1")

    assert report.has_drift is False
