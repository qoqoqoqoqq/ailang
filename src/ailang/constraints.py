"""P0-4 constrained-decoding grammar: compiles output constraints of the **semantic layer itself** into JSON Schema / regex.

Corresponding design doc: constrained decoding grammar (LMQL / Outlines /
Guidance) — grammar rules compile into CFG/regex constraints applied during
LLM decoding, making syntactic errors impossible at generation time.

Scope narrowing (arXiv:2606.21619): constrained decoding applies only to the
semantic-layer grammar we define, **never to host-language code**. Constraining
host-language code pushes the model into low-probability regions and actually
reduces functional correctness.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
from typing import Any

from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    SourceLocation,
    SuggestedFix,
)


class FieldType(str, Enum):
    STRING = "string"
    INTEGER = "integer"
    BOOLEAN = "boolean"
    STRING_ARRAY = "string_array"


class ConstraintScope(str, Enum):
    """Scope of constrained decoding."""

    SEMANTIC_LAYER = "semantic_layer"
    HOST_LANGUAGE = "host_language"


@dataclass(frozen=True)
class FieldSpec:
    name: str
    type: FieldType
    required: bool = True


@dataclass(frozen=True)
class StructSpec:
    name: str
    fields: tuple[FieldSpec, ...]


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    diagnostics: tuple[Diagnostic, ...] = ()


_REGEX_HINTS = {
    FieldType.BOOLEAN: r"true|false",
    FieldType.INTEGER: r"-?\d+",
    FieldType.STRING: r'"[^"]*"',
    FieldType.STRING_ARRAY: r"\[[^\]]*\]",
}


class ConstraintCompiler:
    """Compiles structured-output constraints and validates AI output."""

    def __init__(self, scope: ConstraintScope = ConstraintScope.SEMANTIC_LAYER):
        # The host-language scope is explicitly forbidden and rejected at construction time.
        if scope != ConstraintScope.SEMANTIC_LAYER:
            raise ValueError(
                "constraint decoding applies only to the semantic layer, "
                "not to host-language code"
            )
        self.scope = scope

    def compile_json_schema(self, spec: StructSpec) -> dict[str, Any]:
        properties: dict[str, Any] = {}
        required: list[str] = []

        for field in spec.fields:
            if field.type == FieldType.STRING:
                schema: dict[str, Any] = {"type": "string"}
            elif field.type == FieldType.INTEGER:
                schema = {"type": "integer"}
            elif field.type == FieldType.BOOLEAN:
                schema = {"type": "boolean"}
            elif field.type == FieldType.STRING_ARRAY:
                schema = {"type": "array", "items": {"type": "string"}}
            else:
                schema = {"type": "string"}
            properties[field.name] = schema
            if field.required:
                required.append(field.name)

        return {
            "type": "object",
            "title": spec.name,
            "properties": properties,
            "required": required,
            "additionalProperties": False,
            "x-ailang-scope": self.scope.value,
        }

    def compile_regex(self, field_type: FieldType) -> str:
        return _REGEX_HINTS[field_type]

    def validate(self, spec: StructSpec, raw_output: str) -> ValidationResult:
        """Validates a piece of AI semantic-layer output (JSON text) against the structural constraints."""
        diagnostics: list[Diagnostic] = []

        try:
            payload = json.loads(raw_output)
        except json.JSONDecodeError as exc:
            # Host-language source is not JSON — emit an explicit semantic-layer scope hint
            # instead of a generic "invalid JSON", so the AI is not misled into fixing host code.
            looks_like_host_code = any(
                token in raw_output
                for token in ("def ", "class ", "fn ", "func ", "let ", "import ")
            )
            message = f"invalid JSON: {exc.msg} at line {exc.lineno}"
            if looks_like_host_code:
                message += (
                    "; input looks like host-language code — constraints apply "
                    "only to the semantic layer, not host code"
                )
            diagnostics.append(
                Diagnostic(
                    code=DiagnosticCode.SYNTAX_ERROR,
                    severity=DiagnosticSeverity.ERROR,
                    message=message,
                    location=SourceLocation(function=spec.name, line=exc.lineno),
                    fixes=(SuggestedFix(description="emit valid JSON matching the schema"),),
                )
            )
            return ValidationResult(False, tuple(diagnostics))

        if not isinstance(payload, dict):
            diagnostics.append(
                Diagnostic(
                    code=DiagnosticCode.TYPE_ERROR,
                    severity=DiagnosticSeverity.ERROR,
                    message="output must be a JSON object",
                    location=SourceLocation(function=spec.name, line=0),
                )
            )
            return ValidationResult(False, tuple(diagnostics))

        expected = {f.name: f for f in spec.fields}

        # Missing required fields
        for field in spec.fields:
            if field.required and field.name not in payload:
                diagnostics.append(
                    Diagnostic(
                        code=DiagnosticCode.TYPE_ERROR,
                        severity=DiagnosticSeverity.ERROR,
                        message=f"missing required field '{field.name}'",
                        location=SourceLocation(function=spec.name, line=0),
                        fixes=(SuggestedFix(description=f"add field '{field.name}'"),),
                    )
                )

        # Field type mismatches
        for name, value in payload.items():
            field = expected.get(name)
            if field is None:
                continue
            if not self._type_matches(value, field.type):
                diagnostics.append(
                    Diagnostic(
                        code=DiagnosticCode.TYPE_ERROR,
                        severity=DiagnosticSeverity.ERROR,
                        message=(
                            f"field '{name}' expected {field.type.value}, "
                            f"got {type(value).__name__}"
                        ),
                        location=SourceLocation(function=spec.name, line=0),
                        fixes=(SuggestedFix(description=f"fix field '{name}' type"),),
                    )
                )

        return ValidationResult(not diagnostics, tuple(diagnostics))

    @staticmethod
    def _type_matches(value: Any, field_type: FieldType) -> bool:
        if field_type == FieldType.STRING:
            return isinstance(value, str)
        if field_type == FieldType.INTEGER:
            return isinstance(value, int) and not isinstance(value, bool)
        if field_type == FieldType.BOOLEAN:
            return isinstance(value, bool)
        if field_type == FieldType.STRING_ARRAY:
            return isinstance(value, list) and all(isinstance(v, str) for v in value)
        return False
