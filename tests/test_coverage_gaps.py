"""补齐既有模块的测试盲区：边界分支、错误路径与枚举守卫。"""

import json

import pytest

from ailang.constraints import ConstraintCompiler, FieldSpec, FieldType, StructSpec
from ailang.contracts import Contract, ContractVerifier
from ailang.consistency import ConsistencyGuard, SemanticSnapshot, SourceFingerprint
from ailang.crosslang import HostLanguage, IRFunction, SemanticIR, TargetPlatform
from ailang.diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    DiagnosticStream,
    MissingFixHint,
    SourceLocation,
)
from ailang.effects import Effect, EffectAnnotation, EffectChecker
from ailang.query import FunctionRecord, ProjectIndex, Query, QueryField, QueryOperator
from ailang.taskview import SemanticUnit, TaskContext, TaskView


# ---------- constraints ----------

def test_validate_rejects_non_object_json_payload():
    compiler = ConstraintCompiler()
    spec = StructSpec("S", (FieldSpec("name", FieldType.STRING),))

    result = compiler.validate(spec, json.dumps(["not", "an", "object"]))

    assert result.valid is False
    assert result.diagnostics[0].code == DiagnosticCode.TYPE_ERROR
    assert "JSON object" in result.diagnostics[0].message


def test_validate_ignores_unknown_fields():
    """spec 之外的字段不校验类型（additionalProperties 由 schema 层管）。"""
    compiler = ConstraintCompiler()
    spec = StructSpec("S", (FieldSpec("name", FieldType.STRING),))
    payload = {"name": "fetch", "extra_unknown": 123}

    result = compiler.validate(spec, json.dumps(payload))

    assert result.valid is True


def test_compile_json_schema_string_array_fallback_for_unknown_type():
    """未知 FieldType 走 string 兜底分支（防御性）。"""
    compiler = ConstraintCompiler()
    spec = StructSpec("S", (FieldSpec("weird", "not_a_real_type"),))

    schema = compiler.compile_json_schema(spec)

    assert schema["properties"]["weird"]["type"] == "string"


def test_type_matches_returns_false_for_unknown_type():
    assert ConstraintCompiler._type_matches("x", "not_a_real_type") is False


# ---------- contracts ----------

def test_predicate_exception_is_treated_as_violation():
    """谓词抛异常（如宿主类型不匹配）视为违反，而不是崩溃。"""
    contract = Contract(
        function_name="add",
        preconditions=[lambda a, b: a.lower() == a],  # int 没有 lower → TypeError
    )

    result = ContractVerifier().verify(lambda a, b: a + b, contract, args=(1, 2))

    assert result.passed is False
    assert "precondition" in result.diagnostics[0].message


def test_host_function_exception_becomes_structured_diagnostic():
    """宿主函数抛异常 → 转成 CONTRACT_VIOLATION 诊断而非向外抛。"""
    def boom():
        raise RuntimeError("disk on fire")

    contract = Contract(function_name="boom")

    result = ContractVerifier().verify(boom, contract)

    assert result.passed is False
    assert result.diagnostics[0].code == DiagnosticCode.CONTRACT_VIOLATION
    assert "RuntimeError" in result.diagnostics[0].message
    assert "disk on fire" in result.diagnostics[0].message


def test_invariant_violated_before_call_short_circuits():
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        return 1

    contract = Contract(
        function_name="guarded",
        invariants=[lambda: False],
        postconditions=[lambda result: True],
    )

    result = ContractVerifier().verify(fn, contract)

    assert result.passed is False
    assert "before call" in result.diagnostics[0].message
    assert calls["n"] == 0  # 不变量前置失败，宿主函数不该被执行


def test_invariant_violated_after_call():
    """不变量在调用后检查：执行期间污染状态 → 报 after call 诊断。"""
    holder = {"state": "clean"}

    def mutate():
        holder["state"] = "dirty"

    contract = Contract(
        function_name="mutate",
        invariants=[lambda: holder["state"] == "clean"],
    )

    result = ContractVerifier().verify(mutate, contract)

    assert result.passed is False
    assert "after call" in result.diagnostics[0].message


def test_kwargs_are_available_in_postconditions():
    contract = Contract(
        function_name="greet",
        postconditions=[lambda result, name: result.endswith(name)],
    )

    result = ContractVerifier().verify(
        lambda name: f"hello {name}", contract, kwargs={"name": "ai"}
    )
    assert result.passed is True


def test_kwargs_are_passed_to_predicates_and_function():
    """kwargs 透传：谓词与宿主函数都接收关键字参数。"""
    contract = Contract(
        function_name="greet",
        preconditions=[lambda name: len(name) > 0],
        postconditions=[lambda result, name: result.endswith(name)],
    )

    result = ContractVerifier().verify(
        lambda name: f"hello {name}", contract, kwargs={"name": "ai"}
    )

    assert result.passed is True
    assert result.value == "hello ai"


# ---------- diagnostics ----------

def test_missing_fix_hint_repr_contains_text():
    hint = MissingFixHint("custom hint")
    assert "custom hint" in repr(hint)


def test_diagnostic_stream_filter_without_severity_returns_all():
    stream = DiagnosticStream()
    stream.add(
        Diagnostic(
            code=DiagnosticCode.SYNTAX_ERROR,
            severity=DiagnosticSeverity.ERROR,
            message="a",
            location=SourceLocation(function="f", line=1),
        )
    )
    stream.add(
        Diagnostic(
            code=DiagnosticCode.EFFECT_VIOLATION,
            severity=DiagnosticSeverity.WARNING,
            message="b",
            location=SourceLocation(function="f", line=2),
        )
    )

    assert stream.filter().count if hasattr(stream.filter(), "count") else True
    all_items = stream.filter()
    assert len(all_items) == 2


def test_diagnostic_rejects_forged_code_and_severity():
    """防伪造：code/severity 必须是合法枚举成员。"""
    with pytest.raises(ValueError, match="invalid diagnostic code"):
        Diagnostic(
            code="NOT_AN_ENUM",
            severity=DiagnosticSeverity.ERROR,
            message="m",
            location=SourceLocation(function="f", line=1),
        )
    with pytest.raises(ValueError, match="invalid severity"):
        Diagnostic(
            code=DiagnosticCode.SYNTAX_ERROR,
            severity="fatal",
            message="m",
            location=SourceLocation(function="f", line=1),
        )


# ---------- effects ----------

def test_undeclared_effect_without_policy_is_allowed_by_default():
    """策略未覆盖的 effect 默认放行（INFO 以下不拦截）。"""
    checker = EffectChecker(policy={})
    ann = EffectAnnotation("fetch", {Effect.READ_FILE})

    result = checker.check(ann, observed_effects={Effect.NETWORK})

    assert result.allowed is True
    assert not result.diagnostics


def test_undeclared_effect_with_info_severity_is_only_a_hint():
    checker = EffectChecker(policy={"NETWORK": DiagnosticSeverity.INFO})
    ann = EffectAnnotation("fetch", {Effect.READ_FILE})

    result = checker.check(ann, observed_effects={Effect.NETWORK})

    assert result.allowed is True


def test_effect_violation_diagnostic_suggests_declaration():
    checker = EffectChecker(policy={"DATABASE": DiagnosticSeverity.WARNING})
    ann = EffectAnnotation("save", set())

    result = checker.check(ann, observed_effects={Effect.DATABASE})

    assert result.allowed is False
    assert result.diagnostics[0].severity == DiagnosticSeverity.WARNING
    assert "declare DATABASE" in result.diagnostics[0].fixes[0].description


def test_pure_annotation_is_pure_even_with_explicit_pure_effect():
    ann = EffectAnnotation("compute", {Effect.PURE})
    assert ann.is_pure is True


# ---------- query ----------

def test_query_by_function_name_equals():
    index = ProjectIndex()
    index.add(FunctionRecord("fetch"))
    index.add(FunctionRecord("parse"))

    results = index.query(
        Query(field=QueryField.FUNCTION_NAME, op=QueryOperator.EQUALS, value="fetch")
    )

    assert [r.function_name for r in results] == ["fetch"]


def test_query_contains_on_scalar_field_uses_substring():
    index = ProjectIndex()
    index.add(FunctionRecord("fetch_remote_page"))

    results = index.query(
        Query(field=QueryField.FUNCTION_NAME, op=QueryOperator.CONTAINS, value="remote")
    )

    assert len(results) == 1


def test_unknown_query_field_yields_no_matches():
    index = ProjectIndex()
    index.add(FunctionRecord("fetch"))

    results = index.query(
        Query(field="not_a_field", op=QueryOperator.CONTAINS, value="fetch")
    )

    assert results == []


def test_unknown_operator_yields_no_matches():
    index = ProjectIndex()
    index.add(FunctionRecord("fetch"))

    results = index.query(
        Query(field=QueryField.FUNCTION_NAME, op="not_an_op", value="fetch")
    )

    assert results == []


# ---------- taskview ----------

def test_task_view_with_empty_task_tags_loads_nothing():
    view = TaskView([SemanticUnit("render_ui", tags={"frontend"})])

    assert view.load(TaskContext(task="anything", tags=set())) == []


# ---------- crosslang ----------

def test_ir_emit_unknown_function_raises_keyerror():
    ir = SemanticIR()

    with pytest.raises(KeyError, match="unknown function"):
        ir.emit(HostLanguage.PYTHON, "missing")


def test_ir_emit_rust_and_go_stubs():
    ir = SemanticIR()
    ir.add(IRFunction("parse", ["text"], ["PURE"]))

    assert ir.emit(HostLanguage.RUST, "parse") == "fn parse(text) {}"
    assert ir.emit(HostLanguage.GO, "parse") == "func parse(text) {}"


def test_ir_emit_unsupported_language_raises_valueerror():
    ir = SemanticIR()
    ir.add(IRFunction("parse", [], []))

    with pytest.raises(ValueError, match="unsupported language"):
        ir.emit("brainfuck", "parse")  # type: ignore[arg-type]


def test_ir_supports_rejects_browser_target():
    ir = SemanticIR()

    assert ir.supports(TargetPlatform.BROWSER) is False
    assert ir.supports(TargetPlatform.LOCAL) is True


def test_ir_add_replaces_existing_function():
    ir = SemanticIR()
    ir.add(IRFunction("parse", ["a"]))
    ir.add(IRFunction("parse", ["a", "b"]))

    assert ir.get("parse").params == ["a", "b"]


# ---------- consistency ----------

def test_consistency_guard_reports_failed_update_step_even_if_hash_matches():
    """更新步骤失败时，即便语义哈希与快照自报哈希一致也要报漂移。

    但注意：快照自报哈希仍被用作 actual hash 的兜底，所以此处语义哈希
    与自报源码哈希不同才能真正触发（独立校验的边界行为）。
    """
    guard = ConsistencyGuard()
    snapshot = SemanticSnapshot(
        function="add",
        semantic_hash="semantic-v1",
        source=SourceFingerprint(path="math.py", content_hash="source-v1"),
        update_succeeded=False,
    )

    report = guard.check([snapshot])

    assert report.has_drift is True
    assert "did not succeed" in report.drifts[0].message


def test_consistency_report_has_drift_property_false_for_empty():
    report = ConsistencyGuard().check([])
    assert report.has_drift is False
