"""P0-1 机器可读错误协议。

把编译器/验证器的反馈做成结构化、可序列化、可被 AI 直接消费的诊断。
对应设计文档：机器可读错误协议（Rust 诊断 + Dafny 验证反馈）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
from typing import Any, Iterable


class DiagnosticCode(str, Enum):
    """稳定的机器可读错误码。"""

    SYNTAX_ERROR = "SYNTAX_ERROR"
    TYPE_ERROR = "TYPE_ERROR"
    CONTRACT_VIOLATION = "CONTRACT_VIOLATION"
    CONTRACT_UNTRUSTED = "CONTRACT_UNTRUSTED"
    CONTRACT_WEAKENED = "CONTRACT_WEAKENED"
    VACUOUS_CONTRACT = "VACUOUS_CONTRACT"
    EFFECT_VIOLATION = "EFFECT_VIOLATION"
    CONSISTENCY_DRIFT = "CONSISTENCY_DRIFT"
    QUERY_ERROR = "QUERY_ERROR"


class DiagnosticSeverity(str, Enum):
    """严重度。ERROR 需 AI 修复；WARNING 供人审核；INFO 仅供提示。"""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class SourceLocation:
    """定位到宿主源码的函数与行列。"""

    function: str
    line: int
    column: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {"function": self.function, "line": self.line, "column": self.column}


@dataclass(frozen=True)
class SuggestedFix:
    """给 AI 的修复建议：自然语言描述 + 可选补丁片段。"""

    description: str
    patch: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"description": self.description, "patch": self.patch}


class MissingFixHint:
    """ERROR 级诊断缺少修复建议时的提示对象（宽松模式可接受）。"""

    def __init__(self, text: str = "no automated fix available; human review required"):
        self.text = text

    def __repr__(self) -> str:
        return f"MissingFixHint({self.text!r})"


@dataclass(frozen=True)
class Diagnostic:
    """单条结构化诊断。"""

    code: DiagnosticCode
    severity: DiagnosticSeverity
    message: str
    location: SourceLocation
    fixes: tuple[SuggestedFix, ...] = field(default_factory=tuple)
    # 机器可读的附加字段（如漂移定位的 path / observed_hash / affected_functions）。
    # 默认空字典：所有既有构造点无需改动，保持向后兼容。
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Enum 校验：确保传入的是合法枚举成员（防止伪造 code/severity）
        if not isinstance(self.code, DiagnosticCode):
            raise ValueError(f"invalid diagnostic code: {self.code!r}")
        if not isinstance(self.severity, DiagnosticSeverity):
            raise ValueError(f"invalid severity: {self.severity!r}")

    @property
    def needs_fix(self) -> bool:
        return self.severity == DiagnosticSeverity.ERROR and not self.fixes

    @property
    def fix_hint(self) -> MissingFixHint | None:
        return MissingFixHint() if self.needs_fix else None

    def to_dict(self) -> dict[str, Any]:
        result = {
            "code": self.code.value,
            "severity": self.severity.value,
            "message": self.message,
            "location": self.location.to_dict(),
            "fixes": [fix.to_dict() for fix in self.fixes],
        }
        if self.metadata:
            result["metadata"] = dict(self.metadata)
        return result

    def to_json(self, *, indent: int | None = None) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


class DiagnosticStream:
    """诊断集合，支持收集、过滤与整体序列化为 AI 修复循环输入。"""

    def __init__(self, diagnostics: Iterable[Diagnostic] | None = None):
        self._items: list[Diagnostic] = list(diagnostics) if diagnostics else []

    def add(self, diagnostic: Diagnostic) -> None:
        self._items.append(diagnostic)

    def filter(self, *, severity: DiagnosticSeverity | None = None) -> list[Diagnostic]:
        if severity is None:
            return list(self._items)
        return [d for d in self._items if d.severity == severity]

    @property
    def count(self) -> int:
        return len(self._items)

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": self.count,
            "diagnostics": [d.to_dict() for d in self._items],
        }

    def to_json(self, *, indent: int | None = None) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)
