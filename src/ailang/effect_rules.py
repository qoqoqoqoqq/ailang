"""P1-4 "externally-defined effect rules" core module: move hardcoded effect
recognition rules into a readable rules file.

Design points:
- The rules file ``rules/effects.yaml`` uses minimal readable indented text
  (YAML style), parsed by a hand-written stdlib parser — **no pyyaml or any
  new dependency**;
- Semantics align exactly with ``adapter._EFFECT_HINTS``: the same call name
  → the same effect category;
- Alias normalization matches ``budget._effect_categories`` (``DATABASE_READ``
  → ``database``);
- Pure-stdlib parsing with minimal overhead, validated as a POC alternative
  to the ast-grep subprocess approach.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_RULES_RELPATH = Path("rules") / "effects.yaml"


@dataclass(frozen=True)
class EffectRule:
    """One effect rule: a category name plus the call-name hints that trigger it."""

    name: str
    hints: tuple[str, ...] = field(default_factory=tuple)


def _repo_root() -> Path:
    """Walk up from ``__file__`` to find the repo root (containing
    ``rules/effects.yaml`` or ``pyproject.toml``)."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / DEFAULT_RULES_RELPATH).is_file() or (parent / "pyproject.toml").is_file():
            return parent
    return here.parents[1] if len(here.parents) > 1 else here.parent


def _scalar(value: str) -> str:
    """Strip optional single/double quote wrapping."""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _parse_list(value: str) -> list[str]:
    """Parse an inline list of the form ``[a, b, c]``."""
    value = value.strip()
    if not (value.startswith("[") and value.endswith("]")):
        raise ValueError(f"hints 必须是方括号列表，得到 {value!r}")
    inner = value[1:-1].strip()
    if not inner:
        return []
    return [_scalar(part) for part in inner.split(",") if part.strip()]


def _parse(text: str) -> tuple[EffectRule, ...]:
    """Minimal indented-text parsing; any format error raises ``ValueError``."""
    saw_header = False
    current: dict[str, Any] | None = None
    collecting_hints = False
    entries: list[dict[str, Any]] = []

    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))

        if not saw_header:
            if stripped == "effects:":
                saw_header = True
                continue
            raise ValueError(f"缺少 'effects:' 头部：{raw!r}")

        if stripped.startswith("- "):
            body = stripped[2:].strip()
            # Block-list style hints item (indented deeper than the field line).
            if collecting_hints and current is not None and indent > 4:
                current["hints"].append(_scalar(body))
                continue
            if not body.startswith("name:"):
                raise ValueError(f"规则条目必须以 '- name:' 开头：{raw!r}")
            name = _scalar(body.split(":", 1)[1])
            if not name:
                raise ValueError("规则名不能为空")
            current = {"name": name, "hints": []}
            entries.append(current)
            collecting_hints = False
            continue

        if current is None:
            raise ValueError(f"字段出现在规则之外：{raw!r}")
        if ":" not in stripped:
            raise ValueError(f"无法解析的行：{raw!r}")
        key, _, value = stripped.partition(":")
        key, value = key.strip(), value.strip()
        if key == "name":
            current["name"] = _scalar(value)
        elif key == "hints":
            collecting_hints = not bool(value)
            current["hints"] = _parse_list(value) if value else []
        else:
            raise ValueError(f"未知字段：{key!r}")

    if not saw_header:
        raise ValueError("规则文件缺少 'effects:' 头部")
    if not entries:
        raise ValueError("规则文件为空（无规则条目）")

    rules: list[EffectRule] = []
    for entry in entries:
        hints = tuple(dict.fromkeys(entry["hints"]))  # Deduplicate, preserving order
        if not hints:
            raise ValueError(f"规则 {entry['name']!r} 没有 hints")
        rules.append(EffectRule(name=entry["name"], hints=hints))
    return tuple(rules)


@dataclass(frozen=True)
class EffectRuleSet:
    """A set of effect rules; immutable (frozen dataclass + tuple fields)."""

    rules: tuple[EffectRule, ...] = field(default_factory=tuple)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "EffectRuleSet":
        """Load the rules file; defaults to the repo root's ``rules/effects.yaml``."""
        target = _repo_root() / DEFAULT_RULES_RELPATH if path is None else Path(path)
        return cls(_parse(target.read_text(encoding="utf-8")))

    @classmethod
    def from_legacy_hints(cls, hints: dict) -> "EffectRuleSet":
        """Build from the ``adapter._EFFECT_HINTS`` structure, for comparison tests."""
        rules = tuple(
            EffectRule(name=name, hints=tuple(dict.fromkeys(sequence)))
            for name, sequence in hints.items()
        )
        return cls(rules=rules)

    def match(self, call_name: str) -> tuple[str, ...]:
        """Match a call name case-insensitively, returning a deduplicated,
        order-preserving tuple of effect categories.

        Each category's match keys = the category name itself (also covering
        aliases like ``DATABASE_READ``) + all of that category's hints; the
        matching logic mirrors ``adapter._infer_effects``'s
        ``hint in call_name``, with output ordered by rule definition order.
        """
        lowered = call_name.lower()
        found: list[str] = []
        for rule in self.rules:
            category = rule.name.lower()
            keys = (category, *(hint.lower() for hint in rule.hints))
            if any(key in lowered for key in keys) and category not in found:
                found.append(category)
        return tuple(found)

    def to_dict(self) -> dict[str, list[dict[str, Any]]]:
        """Restore the dictionary representation of the rules file."""
        return {
            "effects": [
                {"name": rule.name, "hints": list(rule.hints)}
                for rule in self.rules
            ]
        }
