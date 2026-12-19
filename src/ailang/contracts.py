"""P0-2 契约验证 + 自动修复闭环。

函数级前置/后置条件、不变量；执行后自动验证，失败产出结构化诊断（复用 P0-1），
并通过修复器回调形成"验证→反例→AI 修复→再验证"的闭环。
对应设计文档：契约验证 + 自动修复闭环（Dafny/Lean/AlphaVerus 路线）。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    SourceLocation,
    SuggestedFix,
)

Predicate = Callable[..., bool]


@dataclass(frozen=True)
class Contract:
    """附着在宿主函数上的语义契约。

    - preconditions: 调用前必须成立（接收函数原参数）
    - postconditions: 调用后必须成立（第一个参数为 result，其后为原参数）
    - invariants: 不变量（接收函数原参数，前后都检查）
    """

    function_name: str
    preconditions: Sequence[Predicate] = field(default_factory=tuple)
    postconditions: Sequence[Predicate] = field(default_factory=tuple)
    invariants: Sequence[Predicate] = field(default_factory=tuple)


@dataclass(frozen=True)
class VerificationResult:
    passed: bool
    value: Any = None
    diagnostics: tuple[Diagnostic, ...] = field(default_factory=tuple)


class RepairOutcome(str, Enum):
    FIXED = "fixed"
    UNFIXED = "unfixed"


@dataclass(frozen=True)
class RepairLoopResult:
    outcome: RepairOutcome
    attempts: int
    final_result: VerificationResult
    diagnostics: tuple[Diagnostic, ...] = field(default_factory=tuple)


def _safe_predicate(predicate: Predicate, *args: Any, **kwargs: Any) -> bool:
    """执行谓词；异常视为违反（宿主类型不匹配等）。"""
    try:
        return bool(predicate(*args, **kwargs))
    except Exception:
        return False


class ContractVerifier:
    """执行函数并校验其契约，产出结构化诊断。"""

    def verify(
        self,
        fn: Callable[..., Any],
        contract: Contract,
        *,
        args: Sequence[Any] = (),
        kwargs: dict[str, Any] | None = None,
    ) -> VerificationResult:
        kwargs = kwargs or {}
        diagnostics: list[Diagnostic] = []

        # 1) 前置条件（调用前）
        if not all(_safe_predicate(p, *args, **kwargs) for p in contract.preconditions):
            diagnostics.append(
                self._violation(contract, "precondition", args, "arguments violated precondition")
            )
            return VerificationResult(False, diagnostics=tuple(diagnostics))

        # 2) 不变量（调用前）
        if not all(_safe_predicate(p, *args, **kwargs) for p in contract.invariants):
            diagnostics.append(
                self._violation(contract, "invariant", args, "invariant violated before call")
            )
            return VerificationResult(False, diagnostics=tuple(diagnostics))

        # 3) 执行宿主函数
        try:
            value = fn(*args, **kwargs)
        except Exception as exc:  # 宿主异常也转成结构化诊断
            diagnostics.append(
                self._violation(
                    contract,
                    "execution",
                    args,
                    f"host function raised {type(exc).__name__}: {exc}",
                )
            )
            return VerificationResult(False, diagnostics=tuple(diagnostics))

        # 4) 后置条件（调用后；第一个位置参数为 result，其余透传原参数）
        if not all(
            _safe_predicate(p, value, *args, **kwargs)
            for p in contract.postconditions
        ):
            diagnostics.append(
                self._violation(
                    contract,
                    "postcondition",
                    args,
                    f"postcondition violated for result={value!r}",
                )
            )
            return VerificationResult(False, value=value, diagnostics=tuple(diagnostics))

        # 5) 不变量（调用后）
        if not all(_safe_predicate(p, *args, **kwargs) for p in contract.invariants):
            diagnostics.append(
                self._violation(contract, "invariant", args, "invariant violated after call")
            )
            return VerificationResult(False, value=value, diagnostics=tuple(diagnostics))

        return VerificationResult(True, value=value)

    def repair(
        self,
        fn: Callable[..., Any],
        contract: Contract,
        *,
        args: Sequence[Any] = (),
        kwargs: dict[str, Any] | None = None,
        fixer: Callable[[tuple[Diagnostic, ...], Callable[..., Any]], Callable[..., Any]],
        max_attempts: int = 5,
    ) -> RepairLoopResult:
        """自动修复闭环：验证失败 → 把诊断交给修复器 → 再验证。"""
        current = fn
        last_result = VerificationResult(False)
        last_diags: tuple[Diagnostic, ...] = ()
        fixes_applied = 0

        for _ in range(max_attempts):
            last_result = self.verify(current, contract, args=args, kwargs=kwargs)
            if last_result.passed:
                return RepairLoopResult(RepairOutcome.FIXED, fixes_applied, last_result)
            last_diags = last_result.diagnostics
            current = fixer(last_diags, current)
            fixes_applied += 1

        return RepairLoopResult(
            RepairOutcome.UNFIXED, fixes_applied, last_result, last_diags
        )

    @staticmethod
    def _violation(
        contract: Contract,
        kind: str,
        args: Sequence[Any],
        message: str,
    ) -> Diagnostic:
        return Diagnostic(
            code=DiagnosticCode.CONTRACT_VIOLATION,
            severity=DiagnosticSeverity.ERROR,
            message=f"{kind}: {message}",
            location=SourceLocation(function=contract.function_name, line=0),
            fixes=(
                SuggestedFix(
                    description=f"adjust implementation or {kind} to satisfy contract",
                    patch="",
                ),
            ),
        )
