"""P0-4 约束解码语法：把语义层输出约束编译成 JSON Schema / 正则并校验。TDD 测试。"""

import json

import pytest

from ailang.constraints import (
    ConstraintCompiler,
    FieldSpec,
    FieldType,
    StructSpec,
    ValidationResult,
)
from ailang.diagnostics import DiagnosticCode


def sample_struct() -> StructSpec:
    return StructSpec(
        name="FunctionSemantics",
        fields=[
            FieldSpec("function_name", FieldType.STRING, required=True),
            FieldSpec("effects", FieldType.STRING_ARRAY, required=True),
            FieldSpec("line", FieldType.INTEGER, required=True),
            FieldSpec("verified", FieldType.BOOLEAN, required=False),
        ],
    )


def test_compiles_to_json_schema():
    schema = ConstraintCompiler().compile_json_schema(sample_struct())

    assert schema["type"] == "object"
    assert schema["title"] == "FunctionSemantics"
    assert set(schema["required"]) == {"function_name", "effects", "line"}
    assert schema["properties"]["line"]["type"] == "integer"
    assert schema["properties"]["effects"]["type"] == "array"
    assert schema["properties"]["effects"]["items"]["type"] == "string"


def test_compiles_to_regex_hint():
    """简单结构可编译成正则提示，供受限解码使用。"""
    pattern = ConstraintCompiler().compile_regex(FieldType.BOOLEAN)

    assert pattern == r"true|false"


def test_valid_output_passes_validation():
    payload = {
        "function_name": "fetch",
        "effects": ["NETWORK", "READ_FILE"],
        "line": 10,
        "verified": True,
    }

    result = ConstraintCompiler().validate(sample_struct(), json.dumps(payload))

    assert isinstance(result, ValidationResult)
    assert result.valid is True
    assert not result.diagnostics


def test_invalid_json_reports_diagnostic():
    result = ConstraintCompiler().validate(sample_struct(), "{not json")

    assert result.valid is False
    assert result.diagnostics[0].code == DiagnosticCode.SYNTAX_ERROR


def test_missing_required_field_reports_diagnostic():
    payload = {"function_name": "fetch", "effects": []}  # 缺 line

    result = ConstraintCompiler().validate(sample_struct(), json.dumps(payload))

    assert result.valid is False
    assert result.diagnostics[0].code == DiagnosticCode.TYPE_ERROR
    assert "line" in result.diagnostics[0].message


def test_wrong_field_type_reports_diagnostic():
    payload = {"function_name": "fetch", "effects": "NETWORK", "line": 1}

    result = ConstraintCompiler().validate(sample_struct(), json.dumps(payload))

    assert result.valid is False
    assert any(
        d.code == DiagnosticCode.TYPE_ERROR and "effects" in d.message
        for d in result.diagnostics
    )
