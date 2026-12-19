"""P0-1 机器可读错误协议：测试结构化诊断的构造、序列化与消费。"""

import json

import pytest

from ailang.diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    DiagnosticStream,
    SourceLocation,
    SuggestedFix,
)


def test_diagnostic_serializes_to_machine_readable_json():
    """诊断必须能被 AI 直接消费：JSON 含位置、严重度、原因、修复建议。"""
    diag = Diagnostic(
        code=DiagnosticCode.CONTRACT_VIOLATION,
        severity=DiagnosticSeverity.ERROR,
        message="postcondition 'result > 0' violated",
        location=SourceLocation(function="divide", line=12, column=4),
        fixes=[
            SuggestedFix(
                description="guard against non-positive divisor",
                patch="assert b > 0",
            )
        ],
    )

    payload = json.loads(diag.to_json())

    assert payload["code"] == "CONTRACT_VIOLATION"
    assert payload["severity"] == "error"
    assert payload["message"] == "postcondition 'result > 0' violated"
    assert payload["location"] == {"function": "divide", "line": 12, "column": 4}
    assert payload["fixes"][0]["patch"] == "assert b > 0"


def test_diagnostic_stream_collects_and_filters_by_severity():
    """诊断流应支持收集并按严重度过滤，供 AI 只取需要修复的项。"""
    stream = DiagnosticStream()
    stream.add(
        Diagnostic(
            code=DiagnosticCode.EFFECT_VIOLATION,
            severity=DiagnosticSeverity.ERROR,
            message="unannotated network call",
            location=SourceLocation(function="fetch", line=3),
        )
    )
    stream.add(
        Diagnostic(
            code=DiagnosticCode.CONTRACT_UNTRUSTED,
            severity=DiagnosticSeverity.WARNING,
            message="uncertain branch",
            location=SourceLocation(function="fetch", line=9),
        )
    )

    errors = stream.filter(severity=DiagnosticSeverity.ERROR)

    assert len(errors) == 1
    assert errors[0].code == DiagnosticCode.EFFECT_VIOLATION


def test_diagnostic_stream_json_is_valid_ai_feedback():
    """整个诊断流可序列化为 AI 修复循环的输入。"""
    stream = DiagnosticStream()
    stream.add(
        Diagnostic(
            code=DiagnosticCode.SYNTAX_ERROR,
            severity=DiagnosticSeverity.ERROR,
            message="missing closing brace",
            location=SourceLocation(function="parse", line=1),
        )
    )

    payload = json.loads(stream.to_json())

    assert payload["count"] == 1
    assert payload["diagnostics"][0]["code"] == "SYNTAX_ERROR"


def test_diagnostic_requires_a_fix_for_error_severity():
    """ERROR 级诊断建议带修复建议；缺失时给出提示（宽松模式可接受）。"""
    from ailang.diagnostics import MissingFixHint

    diag = Diagnostic(
        code=DiagnosticCode.CONTRACT_VIOLATION,
        severity=DiagnosticSeverity.ERROR,
        message="violated",
        location=SourceLocation(function="f", line=1),
        fixes=[],
    )

    assert diag.needs_fix is True
    assert isinstance(diag.fix_hint, MissingFixHint)


def test_diagnostic_code_and_severity_are_enums():
    with pytest.raises(ValueError):
        DiagnosticCode("NOT_A_REAL_CODE")
    with pytest.raises(ValueError):
        DiagnosticSeverity("fatal")
