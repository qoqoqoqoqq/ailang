"""Cross-language stable symbol IDs: historical anchors for semantic
evolution (ROADMAP P1-2).

Design-first, then code. Borrow the ``symbol:role`` format idea from SCIP,
but without protobuf bindings — stdlib and existing types only, keeping the
add-on lightweight.

ID format: ``ailang:<lang>:<path>:<name>:<role>``
    - ``lang`` is the host language (python/typescript/rust/go/c); the same
      symbol in different languages gets different IDs, making IDs
      cross-language comparable: same ID means the same symbol, different ID
      means a different symbol.
    - ``path`` locates the source origin (``origin`` of FunctionDraft/IRFunction).
    - ``role`` ∈ {function, method, class, module}, carried by the colon-separated
      last segment.

Purpose: separate symbol identity from semantic fingerprints — the ID is the
stable anchor, the fingerprint is a mutable field. When reconciling two
versions of a symbol set, this distinguishes:
    - rename (same path+role, name changed, similar fingerprint)
    - move (same name, path changed)
    - true semantic drift (same ID, semantic fields changed)
and uses weak evidence (fingerprint Jaccard similarity of params+effects) to
threshold the rename decision, avoiding misclassifying unrelated symbols as
"renamed". These categories anchor the semantic-evolution history, serving
the diagnostic timeline and "distinguish rename/move from true drift"; they
are not a proof of behavioral correctness.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .crosslang import HostLanguage

#: Role enumeration; values for the ID's last segment.
ROLES = frozenset({"function", "method", "class", "module"})

#: Fingerprint Jaccard similarity threshold for the rename decision
#: (inclusive). 0.6 ∈ [0,1].
SIMILARITY_THRESHOLD = 0.6


def _lang_value(language: Any) -> str:
    """Normalize a HostLanguage (str Enum) or plain string to its string value."""
    return getattr(language, "value", language)


def _normalize_path(path: str) -> str:
    """Normalize a path: backslashes to slashes, strip leading ``./``, keeping
    the same symbol's ID stable."""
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
    """Build a deterministic, cross-language comparable symbol ID.

    ``role`` must be one of :data:`ROLES`, otherwise ``ValueError``.
    The path is normalized (``\\`` → ``/``, strip leading ``./``); the same
    name, path, language and role always yield the same string.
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
    """Build an ID from FunctionDraft / FunctionRecord / IRFunction, using
    ``origin`` as the path.

    FunctionRecord has no ``origin`` field; the path is then an empty string.
    """
    name = getattr(fn, "name", None)
    if name is None:
        name = getattr(fn, "function_name", "")
    path = getattr(fn, "origin", "") or ""
    return symbol_id(str(name), language=language, path=str(path), role=role)


@dataclass(frozen=True)
class ChangeSet:
    """Change classification between two symbol-set versions; every field is a
    deterministically sorted tuple.

    - ``renamed``/``moved`` elements are ``"<old_id>-><new_id>"``
    - ``drifted``/``added``/``removed`` elements are symbol ID strings
    """

    renamed: tuple[str, ...] = ()
    moved: tuple[str, ...] = ()
    drifted: tuple[str, ...] = ()
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()


def _as_fingerprint(value: Any) -> frozenset[str]:
    """Normalize a fingerprint value into a set for Jaccard computation."""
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
    """Split an ID into ``(lang, path, name, role)``; return None for a
    malformed format."""
    parts = sid.split(":", 4)
    if len(parts) != 5 or parts[0] != "ailang":
        return None
    return parts[1], parts[2], parts[3], parts[4]


def _fingerprints(
    symbols: Sequence[str] | Mapping[str, Any],
) -> dict[str, frozenset[str]]:
    """Extract a uniform ``id -> frozenset`` fingerprint mapping."""
    if isinstance(symbols, Mapping):
        return {sid: _as_fingerprint(fp) for sid, fp in symbols.items()}
    return {sid: frozenset() for sid in symbols}


def classify_changes(
    before: Sequence[str] | Mapping[str, Any],
    after: Sequence[str] | Mapping[str, Any],
) -> ChangeSet:
    """Compare two symbol-set versions and identify
    renamed/moved/drifted/added/removed.

    ``before``/``after`` may be a ``list[str]`` (no fingerprint evidence) or
    a ``dict[id, fingerprint]`` (fingerprints can drive renamed/drifted
    decisions).

    Decision order:
    1. Same ID but different fingerprint → drifted;
    2. Same path+role, different name, Jaccard >= threshold → renamed (weak
       evidence);
    3. Same name (and same lang+role) but different path → moved;
    4. Unpaired and only in after → added; only in before → removed.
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

    # Candidate pairing: renamed > moved in priority; both iteration and
    # selection are sorted for determinism.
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
                # Renaming relies on weak fingerprint evidence: both versions
                # must provide fingerprint mappings, otherwise there is no evidence.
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
        # Highest score first; ties broken by ID lexicographic order for determinism.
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
