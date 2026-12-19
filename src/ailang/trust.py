"""P0-5 契约可信机制。

设计文档（2026-12-19「外部核实与修订」）要求：
- 契约与实现由**不同步骤**生成，不能同一步生成后直接采信；
- 契约需经**测试交叉验证**；
- 每条契约义务有三种状态：**已证明 / 运行时检查 / 仅假定**，取代原先
  ``UNVERIFIED`` 的两分法；
- 对"任何实现都能满足"的**空洞契约**报警。

严格模式不允许"仅假定"义务（ERROR）；宽松模式保留 WARNING 供审核 UI 高亮。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    SourceLocation,
    SuggestedFix,
)


class ObligationState(str, Enum):
    """契约义务的可信状态（三态）。"""

    PROVED = "proved"  # 已证明：静态验证通过
    RUNTIME_CHECK = "runtime_check"  # 运行时检查：需在执行时断言
    ASSUMED = "assumed"  # 仅假定：无证据，需人审核


@dataclass(frozen=True)
class Obligation:
    """单条契约义务及其可信状态。"""

    name: str
    state: ObligationState

    @property
    def is_proved(self) -> bool:
        return self.state == ObligationState.PROVED

    @property
    def needs_runtime_check(self) -> bool:
        return self.state == ObligationState.RUNTIME_CHECK

    @property
    def is_assumed(self) -> bool:
        return self.state == ObligationState.ASSUMED


@dataclass(frozen=True)
class ContractSource:
    """契约的来源与可信前提。

    - ``generated_in_separate_step``：契约是否与实现分步生成（必须为真）。
    - ``cross_validated``：契约是否经过测试交叉验证（必须为真）。
    - ``vacuous``：是否为空洞契约（对任何实现都成立）。
    """

    function: str
    obligations: tuple[Obligation, ...] = field(default_factory=tuple)
    generated_in_separate_step: bool = True
    cross_validated: bool = True
    vacuous: bool = False

    def __init__(
        self,
        function: str,
        obligations: tuple[Obligation, ...] | list[Obligation] = (),
        *,
        generated_in_separate_step: bool = True,
        cross_validated: bool = True,
        vacuous: bool = False,
    ) -> None:
        object.__setattr__(self, "function", function)
        object.__setattr__(self, "obligations", tuple(obligations))
        object.__setattr__(
            self, "generated_in_separate_step", generated_in_separate_step
        )
        object.__setattr__(self, "cross_validated", cross_validated)
        object.__setattr__(self, "vacuous", vacuous)


@dataclass(frozen=True)
class TrustCheckResult:
    trusted: bool
    diagnostics: tuple[Diagnostic, ...] = field(default_factory=tuple)


class TrustChecker:
    """校验契约是否满足"契约可信"前提。"""

    def __init__(self, *, strict: bool = True) -> None:
        self.strict = strict

    def check(self, contract: ContractSource) -> TrustCheckResult:
        diagnostics: list[Diagnostic] = []
        assumed_severity = (
            DiagnosticSeverity.ERROR if self.strict else DiagnosticSeverity.WARNING
        )

        if not contract.generated_in_separate_step:
            diagnostics.append(
                self._diag(
                    contract,
                    "contract and implementation generated in the same step; "
                    "generate them in separate steps",
                    DiagnosticSeverity.ERROR,
                )
            )

        if not contract.cross_validated:
            diagnostics.append(
                self._diag(
                    contract,
                    "contract has not been cross-validated by tests",
                    DiagnosticSeverity.ERROR,
                )
            )

        if contract.vacuous:
            diagnostics.append(
                self._diag(
                    contract,
                    "vacuous contract: satisfied by any implementation",
                    DiagnosticSeverity.ERROR,
                    code=DiagnosticCode.VACUOUS_CONTRACT,
                )
            )

        for obligation in contract.obligations:
            if obligation.is_assumed:
                diagnostics.append(
                    self._diag(
                        contract,
                        f"obligation '{obligation.name}' is only assumed",
                        assumed_severity,
                    )
                )

        errors = [d for d in diagnostics if d.severity == DiagnosticSeverity.ERROR]
        return TrustCheckResult(not errors, tuple(diagnostics))

    @staticmethod
    def _diag(
        contract: ContractSource,
        message: str,
        severity: DiagnosticSeverity,
        *,
        code: DiagnosticCode = DiagnosticCode.CONTRACT_UNTRUSTED,
    ) -> Diagnostic:
        return Diagnostic(
            code=code,
            severity=severity,
            message=f"function '{contract.function}': {message}",
            location=SourceLocation(function=contract.function, line=0),
            fixes=(
                SuggestedFix(description="restore contract trust before accepting it"),
            ),
        )
