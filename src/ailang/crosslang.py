"""P2-3 跨语言统一语义 IR：语义层与宿主语言无关，可映射到多种宿主。

对应设计文档：跨语言统一语义 IR（BAML 多语言 client 生成是雏形）——
AI 在 Python 项目积累的理解可迁移到 TS/Rust 项目。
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
    origin: str = ""  # 来源定位（如 "phone_ai.py"），仅语义层元数据，不参与执行

    def __post_init__(self) -> None:
        # 冻结 dataclass 内部用 object.__setattr__ 保证可变字段也稳定
        object.__setattr__(self, "params", list(self.params))
        object.__setattr__(self, "effects", list(self.effects))


class SemanticIR:
    """宿主语言无关的函数语义中间表示。"""

    def __init__(self) -> None:
        self._functions: dict[str, IRFunction] = {}

    def add(self, fn: IRFunction) -> None:
        self._functions[fn.name] = fn

    def get(self, name: str) -> IRFunction | None:
        return self._functions.get(name)

    def emit(self, language: HostLanguage, name: str) -> str:
        """把语义 IR 发射为指定宿主语言的函数签名桩。"""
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
        """平台支持性：本 MVP 中除 BROWSER 外均支持（PURE/NETWORK 语义可适配）。"""
        return platform in {TargetPlatform.LOCAL, TargetPlatform.SERVERLESS}
