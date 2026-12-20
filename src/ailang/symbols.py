"""跨语言稳定 symbol ID：语义演化的历史锚点（ROADMAP P1-2）。

先设计后编码。借鉴 SCIP 的 ``symbol:role`` 格式思路，但不引入 protobuf 绑定，
只用 stdlib 与现有类型，保持外挂轻量定位。

ID 格式：``ailang:<lang>:<path>:<name>:<role>``
    - ``lang`` 为宿主语言（python/typescript/rust/go/c），不同语言的同名符号 ID 不同，
      因此跨语言可比较：相同 ID 表示同一符号，不同 ID 表示不同符号。
    - ``path`` 为源码来源定位（FunctionDraft/IRFunction 的 ``origin``）。
    - ``role`` ∈ {function, method, class, module}，用冒号分隔的末段承载。

用途：把符号身份与语义指纹分开——ID 是稳定锚点，指纹是可变字段。
两版符号集合对账时，据此区分
    - 重命名（同 path+role、name 变、指纹相近）
    - 移动（name 同、path 变）
    - 真语义漂移（ID 不变、语义字段变）
并用弱证据（params+effects 指纹的 Jaccard 相似度）给重命名判定设阈值，
避免把无关符号误判为「改名了」。这些分类是语义演化历史的锚点，
服务于诊断时间线与「区分重命名/移动与真漂移」，不是行为正确性的证明。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .crosslang import HostLanguage

#: role 枚举，ID 末段取值。
ROLES = frozenset({"function", "method", "class", "module"})

#: 重命名判定的指纹 Jaccard 相似度阈值（含等号）。0.6 ∈ [0,1]。
SIMILARITY_THRESHOLD = 0.6


def _lang_value(language: Any) -> str:
    """HostLanguage（str Enum）与纯字符串统一成字符串值。"""
    return getattr(language, "value", language)


def _normalize_path(path: str) -> str:
    """路径规范化：反斜杠转斜杠、去前导 ``./``，保证同符号 ID 稳定。"""
    normalized = str(path).replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def symbol_id(
    name: str,
    *,
    language: Any,
    path: str,
    role: str = "function",
) -> str:
    """构造确定性、跨语言可比较的 symbol ID。

    ``role`` 必须是 :data:`ROLES` 之一，否则 ``ValueError``。
    路径做规范化（``\\`` → ``/``、去前导 ``./``），同名同路径同语言同角色
    必定得到相同字符串。
    """
    if role not in ROLES:
        raise ValueError(f"unsupported role: {role!r}; expected one of {sorted(ROLES)}")
    lang = _lang_value(language)
    return f"ailang:{lang}:{_normalize_path(path)}:{name}:{role}"


def from_draft(
    fn: Any,
    *,
    language: Any,
    role: str = "function",
) -> str:
    """从 FunctionDraft / FunctionRecord / IRFunction 构造 ID，用 ``origin`` 作 path。

    FunctionRecord 没有 ``origin`` 字段，此时 path 为空字符串。
    """
    name = getattr(fn, "name", None)
    if name is None:
        name = getattr(fn, "function_name", "")
    path = getattr(fn, "origin", "") or ""
    return symbol_id(str(name), language=language, path=str(path), role=role)


@dataclass(frozen=True)
class ChangeSet:
    """两版符号集合的变化分类；所有字段为确定性排序的 tuple。

    - ``renamed``/``moved`` 元素为 ``"<old_id>-><new_id>"``
    - ``drifted``/``added``/``removed`` 元素为 symbol ID 字符串
    """

    renamed: tuple[str, ...] = ()
    moved: tuple[str, ...] = ()
    drifted: tuple[str, ...] = ()
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()


def _as_fingerprint(value: Any) -> frozenset[str]:
    """把指纹值归一化为集合，便于 Jaccard 计算。"""
    if isinstance(value, str):
        return frozenset({value})
    if isinstance(value, Iterable):
        return frozenset(value)
    return frozenset({str(value)})


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _parse(sid: str) -> tuple[str, str, str, str] | None:
    """拆 ID 为 ``(lang, path, name, role)``；格式非法返回 None。"""
    parts = sid.split(":", 4)
    if len(parts) != 5 or parts[0] != "ailang":
        return None
    return parts[1], parts[2], parts[3], parts[4]


def _fingerprints(
    symbols: Sequence[str] | Mapping[str, Any],
) -> dict[str, frozenset[str]]:
    """统一取出 ``id -> frozenset`` 指纹映射。"""
    if isinstance(symbols, Mapping):
        return {sid: _as_fingerprint(fp) for sid, fp in symbols.items()}
    return {sid: frozenset() for sid in symbols}


def classify_changes(
    before: Sequence[str] | Mapping[str, Any],
    after: Sequence[str] | Mapping[str, Any],
) -> ChangeSet:
    """对比两版符号集合，识别 renamed/moved/drifted/added/removed。

    ``before``/``after`` 可为 ``list[str]``（无指纹证据）或
    ``dict[id, fingerprint]``（指纹可驱动 renamed/drifted 判定）。

    判定顺序：
    1. ID 相同但指纹不同 → drifted；
    2. 同 path+role 且 name 不同、Jaccard >= 阈值 → renamed（弱证据）；
    3. 同 name（且同 lang+role）但 path 不同 → moved；
    4. 未被配对且只在 after → added；只在 before → removed。
    """
    has_old_fp = isinstance(before, Mapping)
    has_new_fp = isinstance(after, Mapping)
    old_fp = _fingerprints(before)
    new_fp = _fingerprints(after)
    old_ids = set(old_fp)
    new_ids = set(new_fp)

    drifted: list[str] = []
    for sid in old_ids & new_ids:
        has_old = sid in (before if isinstance(before, Mapping) else {})
        has_new = sid in (after if isinstance(after, Mapping) else {})
        if has_old and has_new and old_fp[sid] != new_fp[sid]:
            drifted.append(sid)

    # 候选配对：优先级 renamed > moved；遍历与选择均排序保证确定性。
    old_only = sorted(old_ids - new_ids)
    new_only = sorted(new_ids - old_ids)
    parsed_old = {sid: _parse(sid) for sid in old_only}
    parsed_new = {sid: _parse(sid) for sid in new_only}

    consumed_old: set[str] = set()
    consumed_new: set[str] = set()
    renamed: list[str] = []
    moved: list[str] = []

    def pick(oid: str, *, rename: bool) -> str | None:
        op = parsed_old[oid]
        if op is None:
            return None
        o_lang, o_path, o_name, o_role = op
        candidates: list[tuple[float, str]] = []
        for nid in new_only:
            if nid in consumed_new:
                continue
            np_ = parsed_new[nid]
            if np_ is None:
                continue
            n_lang, n_path, n_name, n_role = np_
            if rename:
                # 重命名依赖指纹弱证据：两版都必须提供指纹映射，否则不构成证据。
                if (
                    has_old_fp
                    and has_new_fp
                    and n_lang == o_lang
                    and n_path == o_path
                    and n_role == o_role
                    and n_name != o_name
                ):
                    score = _jaccard(old_fp[oid], new_fp[nid])
                    if score >= SIMILARITY_THRESHOLD:
                        candidates.append((score, nid))
            else:
                if n_lang == o_lang and n_role == o_role and n_path != o_path and n_name == o_name:
                    candidates.append((1.0, nid))
        if not candidates:
            return None
        # 分数高者优先，同分按 ID 字典序，保证确定性。
        candidates.sort(key=lambda pair: (-pair[0], pair[1]))
        return candidates[0][1]

    for oid in old_only:
        nid = pick(oid, rename=True)
        if nid is None:
            nid = pick(oid, rename=False)
        if nid is not None:
            consumed_old.add(oid)
            consumed_new.add(nid)
            transition = f"{oid}->{nid}"
            if parsed_old[oid] is not None and parsed_new[nid] is not None:
                if parsed_old[oid][2] != parsed_new[nid][2]:
                    renamed.append(transition)
                else:
                    moved.append(transition)

    added = sorted(nid for nid in new_ids if nid not in old_ids and nid not in consumed_new)
    removed = sorted(oid for oid in old_ids if oid not in new_ids and oid not in consumed_old)

    return ChangeSet(
        renamed=tuple(sorted(renamed)),
        moved=tuple(sorted(moved)),
        drifted=tuple(sorted(drifted)),
        added=tuple(added),
        removed=tuple(removed),
    )
