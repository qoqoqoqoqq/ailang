"""P1-4「effect 规则外置」核心模块：把硬编码 effect 识别规则外置为可读规则文件。

设计要点：
- 规则文件 ``rules/effects.yaml`` 采用极简可读的缩进文本（YAML 风格），
  用标准库自写解析器，**不引入 pyyaml 或任何新依赖**；
- 语义与 ``adapter._EFFECT_HINTS`` 完全对齐：同样的调用名 → 同样的 effect 类别；
- 别名归一化与 ``budget._effect_categories`` 同口径（``DATABASE_READ`` → ``database``）；
- 纯文本解析 + 极小开销，作为 ast-grep 子进程方案的 POC 替代验证。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_RULES_RELPATH = Path("rules") / "effects.yaml"


@dataclass(frozen=True)
class EffectRule:
    """一条 effect 规则：类别名 + 触发它的调用名线索。"""

    name: str
    hints: tuple[str, ...] = field(default_factory=tuple)


def _repo_root() -> Path:
    """从 ``__file__`` 向上找仓库根（含 ``rules/effects.yaml`` 或 ``pyproject.toml``）。"""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / DEFAULT_RULES_RELPATH).is_file() or (parent / "pyproject.toml").is_file():
            return parent
    return here.parents[1] if len(here.parents) > 1 else here.parent


def _scalar(value: str) -> str:
    """去掉可选的单/双引号包裹。"""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _parse_list(value: str) -> list[str]:
    """解析 ``[a, b, c]`` 形态的行内列表。"""
    value = value.strip()
    if not (value.startswith("[") and value.endswith("]")):
        raise ValueError(f"hints 必须是方括号列表，得到 {value!r}")
    inner = value[1:-1].strip()
    if not inner:
        return []
    return [_scalar(part) for part in inner.split(",") if part.strip()]


def _parse(text: str) -> tuple[EffectRule, ...]:
    """极简缩进文本解析；格式错误一律抛 ``ValueError``。"""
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
            # 块列表形态的 hints 项（缩进深于字段行）。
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
        hints = tuple(dict.fromkeys(entry["hints"]))  # 去重保序
        if not hints:
            raise ValueError(f"规则 {entry['name']!r} 没有 hints")
        rules.append(EffectRule(name=entry["name"], hints=hints))
    return tuple(rules)


@dataclass(frozen=True)
class EffectRuleSet:
    """一组 effect 规则；不可变（frozen dataclass + tuple 字段）。"""

    rules: tuple[EffectRule, ...] = field(default_factory=tuple)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "EffectRuleSet":
        """加载规则文件；默认读仓库根的 ``rules/effects.yaml``。"""
        target = _repo_root() / DEFAULT_RULES_RELPATH if path is None else Path(path)
        return cls(_parse(target.read_text(encoding="utf-8")))

    @classmethod
    def from_legacy_hints(cls, hints: dict) -> "EffectRuleSet":
        """从 ``adapter._EFFECT_HINTS`` 结构构造，供对照测试。"""
        rules = tuple(
            EffectRule(name=name, hints=tuple(dict.fromkeys(sequence)))
            for name, sequence in hints.items()
        )
        return cls(rules=rules)

    def match(self, call_name: str) -> tuple[str, ...]:
        """大小写不敏感地匹配调用名，返回去重保序的 effect 类别元组。

        每类的匹配键 = 类别名本身（兼容 ``DATABASE_READ`` 这类别名）+
        该类所有 hints；匹配逻辑与 ``adapter._infer_effects`` 的
        ``hint in call_name`` 同口径，输出顺序按规则定义顺序。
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
        """还原成规则文件的字典表示。"""
        return {
            "effects": [
                {"name": rule.name, "hints": list(rule.hints)}
                for rule in self.rules
            ]
        }
