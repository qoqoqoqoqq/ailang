"""Consistency guardian: when code changes and the semantic layer lags behind, report drift, pinpointing the file/function.

Corresponds to the design document: consistency guardian (AOCI
incremental maintenance) -- the safety net for "AI maintains the
semantic layer", preventing semantic decay as code evolves.

Independent verification (arXiv:2607.25431): incremental indexing may
"report success on every update yet return wrong results". The guardian
therefore must not just check whether the update step succeeded; it must
**re-compare the actual source state** (``observed_source_hash`` /
``per_file_observed``) against the semantic snapshots.

Two reconciliation modes (backward compatible):
- Coarse-grained (old): pass only ``observed_source_hash`` -> any
  whole-hash mismatch is reported as drift.
- Per-file ledger (new, ROADMAP P0 "consistency guardian upgrade"): pass
  ``per_file_observed`` (path -> independently recomputed hash mapping)
  -> reconcile per file exactly, report affected functions, and
  distinguish "normal evolution" (unrelated file changes do not cause
  false positives). This is the differentiator versus competitors.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    SourceLocation,
    SuggestedFix,
)


@dataclass(frozen=True)
class SourceFingerprint:
    path: str
    content_hash: str


@dataclass(frozen=True)
class SemanticSnapshot:
    function: str
    semantic_hash: str
    source: SourceFingerprint
    update_succeeded: bool = True


@dataclass(frozen=True)
class ConsistencyReport:
    drifts: tuple[Diagnostic, ...] = field(default_factory=tuple)

    @property
    def has_drift(self) -> bool:
        return bool(self.drifts)


class ConsistencyGuard:
    """Compare semantic snapshots against source fingerprints to detect whether the semantic layer lags behind the code."""

    def check(
        self,
        snapshots: list[SemanticSnapshot],
        *,
        observed_source_hash: str | None = None,
        per_file_observed: dict[str, str] | None = None,
    ) -> ConsistencyReport:
        """Independently verify whether the semantic layer matches the actual source state.

        ``observed_source_hash`` is a whole-tree fingerprint **recomputed
        independently** from the current source; ``per_file_observed`` is
        a per-file fingerprint ledger (path -> independently recomputed
        hash).

        When ``per_file_observed`` is provided, exact per-file
        reconciliation runs (new); otherwise it falls back to coarse
        whole-tree comparison (old behavior). When neither is provided,
        the snapshot's self-reported hash is used, which is equivalent to
        "trusting the snapshot".
        """
        if per_file_observed is not None:
            return self._check_ledger(snapshots, per_file_observed)
        return self._check_coarse(snapshots, observed_source_hash)

    # ---- Coarse-grained (old behavior, kept for compatibility) ----

    @staticmethod
    def _check_coarse(
        snapshots: list[SemanticSnapshot],
        observed_source_hash: str | None,
    ) -> ConsistencyReport:
        drifts: list[Diagnostic] = []
        for snapshot in snapshots:
            actual_hash = observed_source_hash or snapshot.source.content_hash
            # Independent verification: even if the update step reported success, report drift whenever re-comparison reveals a hash mismatch.
            if snapshot.semantic_hash != actual_hash:
                detail = (
                    f"independent source hash mismatch "
                    f"(expected {actual_hash}, semantic {snapshot.semantic_hash})"
                    if snapshot.update_succeeded
                    else "semantic update step did not succeed"
                )
                drifts.append(
                    Diagnostic(
                        code=DiagnosticCode.CONSISTENCY_DRIFT,
                        severity=DiagnosticSeverity.ERROR,
                        message=(
                            f"function '{snapshot.function}' semantic layer is stale "
                            f"relative to {snapshot.source.path}: {detail}"
                        ),
                        location=SourceLocation(function=snapshot.function, line=0),
                        fixes=(
                            SuggestedFix(
                                description=(
                                    "regenerate semantic layer from updated source"
                                ),
                                patch="",
                            ),
                        ),
                        metadata={
                            "path": snapshot.source.path,
                            "observed_hash": actual_hash,
                            "recorded_hash": snapshot.semantic_hash,
                            "affected_functions": [snapshot.function],
                            "update_succeeded": snapshot.update_succeeded,
                            "stale_signal": (
                                "update_reported_success_but_drifted"
                                if snapshot.update_succeeded
                                else "update_step_failed"
                            ),
                        },
                    )
                )
        return ConsistencyReport(tuple(drifts))

    # ---- Per-file ledger (new behavior) ----

    @staticmethod
    def _check_ledger(
        snapshots: list[SemanticSnapshot],
        per_file_observed: dict[str, str],
    ) -> ConsistencyReport:
        """Reconcile per file: one diagnostic per file, with affected functions and a stale signal.

        When a file is missing from the ledger, fall back to the
        snapshot's self-reported hash (no false positive); changes in
        files unrelated to the semantic snapshots in the ledger (such as
        readme.md) are ignored -- this is the key to "distinguishing
        normal evolution".
        """
        # Group by path, collecting functions whose semantic layer mismatches the observed hash for each file.
        by_path: dict[str, list[SemanticSnapshot]] = {}
        for snapshot in snapshots:
            observed = per_file_observed.get(
                snapshot.source.path, snapshot.source.content_hash
            )
            if snapshot.semantic_hash != observed:
                by_path.setdefault(snapshot.source.path, []).append(snapshot)

        drifts: list[Diagnostic] = []
        for path, stale_snaps in by_path.items():
            observed_hash = per_file_observed.get(path, stale_snaps[0].source.content_hash)
            recorded_hash = stale_snaps[0].semantic_hash
            affected = [s.function for s in stale_snaps]
            # If any function under this file self-reported a successful update, mark it as "reported success but drifted".
            reported_success = any(s.update_succeeded for s in stale_snaps)
            all_failed = all(not s.update_succeeded for s in stale_snaps)
            signal = (
                "update_step_failed" if all_failed
                else "update_reported_success_but_drifted"
            )
            detail = (
                "update step failed" if all_failed
                else "update reported success but independent file hash changed"
            )
            drifts.append(
                Diagnostic(
                    code=DiagnosticCode.CONSISTENCY_DRIFT,
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"semantic layer stale for {path}: {detail} "
                        f"(observed {observed_hash}, recorded {recorded_hash}); "
                        f"affected functions: {', '.join(affected)}"
                    ),
                    location=SourceLocation(function=affected[0], line=0),
                    fixes=(
                        SuggestedFix(
                            description=(
                                "regenerate semantic layer for affected functions "
                                "from updated source"
                            ),
                            patch="",
                        ),
                    ),
                    metadata={
                        "path": path,
                        "observed_hash": observed_hash,
                        "recorded_hash": recorded_hash,
                        "affected_functions": affected,
                        "update_succeeded": reported_success,
                        "stale_signal": signal,
                    },
                )
            )
        return ConsistencyReport(tuple(drifts))
