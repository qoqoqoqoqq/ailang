"""P2-3 Cross-language unified semantic IR: the semantic layer is host-language independent and can map to many hosts.

Corresponds to the design document: cross-language unified semantic IR
(BAML's multi-language client generation is a rudimentary form) --
understanding AI accumulates in Python projects can transfer to
TS/Rust projects.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class HostLanguage(str, Enum):
    PYTHON = "python"
    TYPESCRIPT = "typescript"
    RUST = "rust"
    GO = "go"
    C = "c"


class TargetPlatform(str, Enum):
    LOCAL = "local"
    SERVERLESS = "serverless"
    BROWSER = "browser"


@dataclass(frozen=True)
class IRFunction:
    name: str
    params: list[str] = field(default_factory=list)
    effects: list[str] = field(default_factory=list)
    origin: str = ""  # Source locator (e.g. "phone_ai.py"), semantic-layer metadata only, not involved in execution

    def __post_init__(self) -> None:
        # Frozen dataclass uses object.__setattr__ internally to keep mutable fields stable
        object.__setattr__(self, "params", list(self.params))
        object.__setattr__(self, "effects", list(self.effects))


class SemanticIR:
    """Host-language independent intermediate representation of function semantics."""

    def __init__(self) -> None:
        self._functions: dict[str, IRFunction] = {}

    def add(self, fn: IRFunction) -> None:
        self._functions[fn.name] = fn

    def get(self, name: str) -> IRFunction | None:
        return self._functions.get(name)

    def emit(self, language: HostLanguage, name: str) -> str:
        """Emit the semantic IR as a function-signature stub in the given host language."""
        fn = self._functions.get(name)
        if fn is None:
            raise KeyError(f"unknown function: {name}")
        params = ", ".join(fn.params)
        if language == HostLanguage.PYTHON:
            return f"def {fn.name}({params}): ..."
        if language == HostLanguage.TYPESCRIPT:
            return f"function {fn.name}({params}) {{}}"
        if language == HostLanguage.RUST:
            return f"fn {fn.name}({params}) {{}}"
        if language == HostLanguage.GO:
            return f"func {fn.name}({params}) {{}}"
        if language == HostLanguage.C:
            return f"void {fn.name}({params}) {{}}"
        raise ValueError(f"unsupported language: {language}")

    def supports(self, platform: TargetPlatform) -> bool:
        """Platform support: in this MVP everything except BROWSER is supported (PURE/NETWORK semantics are adaptable)."""
        return platform in {TargetPlatform.LOCAL, TargetPlatform.SERVERLESS}
