"""P2-2 Token 优化语法：紧凑表示 + 人审核时的美化渲染。

对应设计文档：Token 优化语法（SimPy, ISSTA'24）——去掉面向人阅读的格式 token，
同样语义占更少 token；审核界面自动美化渲染给人看。
"""

from __future__ import annotations

from dataclasses import dataclass

from .crosslang import IRFunction


class CompactSyntax:
    """给 AI 读写的紧凑表示：去掉空格、冗长关键字，用分隔符。"""

    @staticmethod
    def encode(fn: IRFunction) -> str:
        # 格式：name|p1,p2|eff1,eff2
        params = ",".join(fn.params)
        effects = ",".join(fn.effects)
        return f"{fn.name}|{params}|{effects}"


class Renderer:
    """给人审核的美化渲染。"""

    @staticmethod
    def render(fn: IRFunction) -> str:
        params = ", ".join(fn.params)
        effects = ", ".join(fn.effects)
        return (
            f"function {fn.name}({params}) "
            f"effects: [{effects}]"
        )
