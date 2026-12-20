"""契约可信机制补强（ROADMAP P1-1）：Onus ledger 三态 + 两级空洞 + 反作弊。

借鉴调研 §2 的三项技术，但只借结构不引依赖：

- **Onus ledger 三态字段**：每条义务输出 ``{状态, 理由, 位置, 验证器, 上次验证环境}``。
  状态取 ``checked`` / ``skipped`` / ``unknown``，严格区分「有证据验证过」、
  「明确跳过」与「根本没有验证环境」。缺验证环境**绝不**算 proved/checked——
  这是本模块最重要的诚实底线。
- **vacuity 两级判定**：``total``（整份契约无义务，对任何实现都成立）与
  ``partial``（某条义务被显式标记为空洞，如 "vacuous-any-implementation"）。
- **反作弊过滤**：契约被放宽（义务降级 PROVED→ASSUMED、或义务被删除）时
  报 ``CONTRACT_WEAKENED``，防止「修复」其实是放宽契约蒙混过关。

全部为纯函数式 API（frozen dataclass + tuple），可复现、可 diff、零副作用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping

from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    SourceLocation,
    SuggestedFix,
)
from .trust import (
    ContractSource,
    Obligation,
    ObligationState,
    TrustCheckResult,
    TrustChecker,
)


class LedgerState(str, Enum):
    """账本对账状态：验证环境的可用性决定状态，而非义务自身的声明。"""

    CHECKED = "checked"    # 有验证环境，且义务经该环境验证过
    SKIPPED = "skipped"    # 明确标记跳过（环境值为 None）
    UNKNOWN = "unknown"    # 没有验证环境信息——绝不算 proved/checked


@dataclass(frozen=True)
class ObligationLedgerEntry:
    """单条义务的账本条目（字段固定、不可变）。"""

    state: LedgerState
    reason: str
    location: SourceLocation
    verifier: str
    last_verified_env: str | None


@dataclass(frozen=True)
class LedgerResult:
    """一份契约的账本对账结果：条目 + 三态计数。"""

    entries: tuple[ObligationLedgerEntry, ...] = field(default_factory=tuple)
    counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "entries": [
                {
                    "state": e.state.value,
                    "reason": e.reason,
                    "location": e.location.to_dict(),
                    "verifier": e.verifier,
                    "last_verified_env": e.last_verified_env,
                }
                for e in self.entries
            ],
            "counts": dict(self.counts),
        }


def reconcile(
    contract: ContractSource,
    verifier_environments: Mapping[str, str | None],
) -> LedgerResult:
    """按验证环境对账每条义务，返回固定结构的账本。

    ``verifier_environments`` 是 ``义务名 -> 验证环境标识`` 的映射：

    - 有字符串值（如 ``"ci"``）→ ``CHECKED``，记录该环境；
    - 显式 ``None`` → ``SKIPPED``；
    - key 缺失 → ``UNKNOWN``，**即使义务本身是 PROVED 也不算验证过**。
    """
    entries: list[ObligationLedgerEntry] = []
    for obligation in contract.obligations:
        name = obligation.name
        location = SourceLocation(function=contract.function, line=0)
        if name not in verifier_environments:
            entries.append(
                ObligationLedgerEntry(
                    state=LedgerState.UNKNOWN,
                    reason=(
                        f"no verifier environment recorded for obligation '{name}'; "
                        "declared state is not evidence"
                    ),
                    location=location,
                    verifier="TrustChecker",
                    last_verified_env=None,
                )
            )
            continue
        env = verifier_environments[name]
        if env is None:
            entries.append(
                ObligationLedgerEntry(
                    state=LedgerState.SKIPPED,
                    reason=f"verification of obligation '{name}' was explicitly skipped",
                    location=location,
                    verifier="TrustChecker",
                    last_verified_env=None,
                )
            )
            continue
        entries.append(
            ObligationLedgerEntry(
                state=LedgerState.CHECKED,
                reason=(
                    f"obligation '{name}' verified in environment '{env}' "
                    f"(declared state: {obligation.state.value})"
                ),
                location=location,
                verifier="TrustChecker",
                last_verified_env=env,
            )
        )
    counts = {
        "checked": sum(e.state == LedgerState.CHECKED for e in entries),
        "skipped": sum(e.state == LedgerState.SKIPPED for e in entries),
        "unknown": sum(e.state == LedgerState.UNKNOWN for e in entries),
    }
    return LedgerResult(entries=tuple(entries), counts=counts)


def _vacuity_diags(
    contract: ContractSource, message: str, *, vacuum_kind: str
) -> list[Diagnostic]:
    return [
        Diagnostic(
            code=DiagnosticCode.VACUOUS_CONTRACT,
            severity=DiagnosticSeverity.ERROR,
            message=f"function '{contract.function}': {message}",
            location=SourceLocation(function=contract.function, line=0),
            fixes=(
                SuggestedFix(
                    description="add meaningful, checkable obligations to the contract"
                ),
            ),
            metadata={"vacuum_kind": vacuum_kind},
        )
    ]


def check_vacuity(contract: ContractSource) -> list[Diagnostic]:
    """两级空洞判定：整份契约无任何义务→total；含显式空洞义务→partial。"""
    if contract.vacuous or not contract.obligations:
        return _vacuity_diags(
            contract, "vacuous contract: satisfied by any implementation",
            vacuum_kind="total",
        )
    for obligation in contract.obligations:
        if "vacuous" in obligation.name.lower():
            return _vacuity_diags(
                contract,
                f"obligation '{obligation.name}' is vacuous (any implementation satisfies it)",
                vacuum_kind="partial",
            )
    return []


def detect_weakening(
    before: ContractSource, after: ContractSource
) -> list[Diagnostic]:
    """反作弊：契约在修复闭环中被放宽时报警。

    两类放宽：

    1. 同名义务状态降级（PROVED/RUNTIME_CHECK → ASSUMED）；
    2. 义务被删除（旧契约有、新契约无）。
    """
    rank = {
        ObligationState.PROVED: 3,
        ObligationState.RUNTIME_CHECK: 2,
        ObligationState.ASSUMED: 1,
    }
    after_by_name = {o.name: o for o in after.obligations}
    diags: list[Diagnostic] = []
    for old in before.obligations:
        new = after_by_name.get(old.name)
        if new is None:
            diags.append(
                Diagnostic(
                    code=DiagnosticCode.CONTRACT_WEAKENED,
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"function '{before.function}': obligation '{old.name}' "
                        "was deleted from the contract"
                    ),
                    location=SourceLocation(function=before.function, line=0),
                    fixes=(
                        SuggestedFix(
                            description=f"restore obligation '{old.name}' "
                            "instead of deleting it",
                        ),
                    ),
                    metadata={"obligation": old.name, "kind": "deleted"},
                )
            )
        elif rank[new.state] < rank[old.state]:
            diags.append(
                Diagnostic(
                    code=DiagnosticCode.CONTRACT_WEAKENED,
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"function '{before.function}': obligation '{old.name}' "
                        f"weakened from {old.state.value} to {new.state.value}"
                    ),
                    location=SourceLocation(function=before.function, line=0),
                    fixes=(
                        SuggestedFix(
                            description=f"restore obligation '{old.name}' to "
                            f"{old.state.value}; do not relax the contract to "
                            "silence a diagnostic",
                        ),
                    ),
                    metadata={
                        "obligation": old.name,
                        "kind": "downgraded",
                        "from": old.state.value,
                        "to": new.state.value,
                    },
                )
            )
    return diags


@dataclass(frozen=True)
class ContractLedger:
    """把三个补强能力组合到现有 :class:`TrustChecker` 上的门面。"""

    strict: bool = True

    def reconcile(
        self,
        contract: ContractSource,
        verifier_environments: Mapping[str, str | None],
    ) -> LedgerResult:
        return reconcile(contract, verifier_environments)

    def check_vacuity(self, contract: ContractSource) -> list[Diagnostic]:
        return check_vacuity(contract)

    def detect_weakening(
        self, before: ContractSource, after: ContractSource
    ) -> list[Diagnostic]:
        return detect_weakening(before, after)

    def trust_check(self, contract: ContractSource) -> TrustCheckResult:
        return TrustChecker(strict=self.strict).check(contract)

    def check_all(
        self,
        contract: ContractSource,
        verifier_environments: Mapping[str, str | None],
        *,
        before: ContractSource | None = None,
    ) -> tuple[LedgerResult, list[Diagnostic]]:
        """一次性返回账本与全部诊断（可信/空洞/放宽三类合并）。"""
        diagnostics = list(self.trust_check(contract).diagnostics)
        diagnostics.extend(self.check_vacuity(contract))
        if before is not None:
            diagnostics.extend(self.detect_weakening(before, contract))
        return self.reconcile(contract, verifier_environments), diagnostics


__all__ = [
    "LedgerState",
    "ObligationLedgerEntry",
    "LedgerResult",
    "reconcile",
    "check_vacuity",
    "detect_weakening",
    "ContractLedger",
]
