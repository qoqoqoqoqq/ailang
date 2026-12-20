"""P2-2 Token optimization syntax: compact representation + pretty rendering for human review.

Corresponds to the design document: token optimization syntax (SimPy,
ISSTA'24) -- strip away human-oriented formatting tokens so the same
semantics occupy fewer tokens; the review UI automatically renders a
pretty version for humans.
"""

from __future__ import annotations

from dataclasses import dataclass

from .crosslang import IRFunction


class CompactSyntax:
    """Compact representation for AI reading and writing: no spaces, no verbose keywords, separators instead."""

    @staticmethod
    def encode(fn: IRFunction) -> str:
        # Format: name|p1,p2|eff1,eff2
        params = ",".join(fn.params)
        effects = ",".join(fn.effects)
        return f"{fn.name}|{params}|{effects}"


class Renderer:
    """Pretty rendering for human review."""

    @staticmethod
    def render(fn: IRFunction) -> str:
        params = ", ".join(fn.params)
        effects = ", ".join(fn.effects)
        return (
            f"function {fn.name}({params}) "
            f"effects: [{effects}]"
        )
