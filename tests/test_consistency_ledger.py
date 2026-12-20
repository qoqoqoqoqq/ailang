"""一致性守护升级：逐文件哈希账本 + 结构化漂移定位。

承接腐化实验暴露的边界：粗粒度 ``observed_source_hash`` 只能报"整体漂移"，
无法指出是哪个文件/函数腐化、也无法区分与语义无关的正常演化。

这里用 RED-GREEN 验证新能力；旧调用方式（只传 observed_source_hash）
的兼容性由既有 test_p1_features / test_spec_revisions / test_server 覆盖。
"""
from __future__ import annotations

from ailang.consistency import (
    ConsistencyGuard,
    SemanticSnapshot,
    SourceFingerprint,
)
from ailang.diagnostics import DiagnosticCode


def _snap(function="add", path="math.py", recorded="h1", semantic="h1"):
    return SemanticSnapshot(
        function=function,
        semantic_hash=semantic,
        source=SourceFingerprint(path=path, content_hash=recorded),
        update_succeeded=True,
    )


# ── 1. 逐文件哈希账本对账 ─────────────────────────────────────────────────

def test_ledger_identifies_exact_changed_file():
    """账本里只有 math.py 变了 → 诊断精确指向 math.py，而非笼统漂移。"""
    snaps = [_snap("add", "math.py", "h1", "h1"), _snap("sub", "util.py", "k1", "k1")]
    ledger = {"math.py": "h2", "util.py": "k1"}  # 独立重算的当前文件哈希

    report = ConsistencyGuard().check(snaps, per_file_observed=ledger)

    assert report.has_drift is True
    assert len(report.drifts) == 1
    d = report.drifts[0]
    assert d.code == DiagnosticCode.CONSISTENCY_DRIFT
    assert "add" in d.message and "math.py" in d.message
    assert "sub" not in d.message and "util.py" not in d.message


def test_ledger_reports_each_changed_file_separately():
    snaps = [_snap("add", "math.py"), _snap("sub", "util.py")]
    ledger = {"math.py": "h2", "util.py": "k2"}

    report = ConsistencyGuard().check(snaps, per_file_observed=ledger)

    affected = {d.location.function for d in report.drifts}
    assert affected == {"add", "sub"}


def test_ledger_clean_when_all_files_match():
    snaps = [_snap("add", "math.py"), _snap("sub", "util.py", recorded="k1", semantic="k1")]
    ledger = {"math.py": "h1", "util.py": "k1"}

    report = ConsistencyGuard().check(snaps, per_file_observed=ledger)

    assert report.has_drift is False


# ── 2. 结构化定位与陈旧信号 ───────────────────────────────────────────────

def test_drift_carries_structured_metadata():
    """新诊断带 machine-readable 的 path / observed / recorded / affected 字段。"""
    snaps = [_snap("add", "math.py")]
    report = ConsistencyGuard().check(snaps, per_file_observed={"math.py": "h2"})

    meta = report.drifts[0].metadata
    assert meta["path"] == "math.py"
    assert meta["observed_hash"] == "h2"
    assert meta["recorded_hash"] == "h1"
    assert meta["affected_functions"] == ["add"]


def test_affected_functions_grouped_by_path():
    """同一文件多个函数腐化 → 归入同一条诊断的 affected_functions。"""
    snaps = [_snap("add", "math.py"), _snap("neg", "math.py")]
    report = ConsistencyGuard().check(snaps, per_file_observed={"math.py": "h2"})

    assert len(report.drifts) == 1
    assert sorted(report.drifts[0].metadata["affected_functions"]) == ["add", "neg"]


def test_stale_signal_when_update_reported_success():
    """自报更新成功却仍漂移 → 显式陈旧信号，提醒不可盲信。"""
    snaps = [_snap("add", "math.py")]
    report = ConsistencyGuard().check(snaps, per_file_observed={"math.py": "h2"})

    assert report.drifts[0].metadata["update_succeeded"] is True
    assert report.drifts[0].metadata["stale_signal"] == "update_reported_success_but_drifted"


def test_failure_signal_when_update_step_failed():
    # 更新失败 → 语义层停留在旧哈希 h0，而源码已独立重算为 h1。
    snap = SemanticSnapshot("add", "h0", SourceFingerprint("math.py", "h1"),
                            update_succeeded=False)
    report = ConsistencyGuard().check([snap], per_file_observed={"math.py": "h1"})

    assert report.drifts[0].metadata["stale_signal"] == "update_step_failed"


# ── 3. 区分正常演化，不误报 ───────────────────────────────────────────────

def test_unrelated_file_change_is_not_false_positive():
    """语义快照引用的文件没变、但账本记录了另一无关文件的变化 → 不报漂移。"""
    snaps = [_snap("add", "math.py")]
    ledger = {"math.py": "h1", "readme.md": "changed-but-irrelevant"}

    report = ConsistencyGuard().check(snaps, per_file_observed=ledger)

    assert report.has_drift is False


def test_missing_file_in_ledger_falls_back_to_recorded_hash():
    """账本没有该文件条目时退回快照自报哈希，保持旧行为不误报。"""
    snaps = [_snap("add", "math.py")]

    report = ConsistencyGuard().check(snaps, per_file_observed={})

    assert report.has_drift is False


# ── 4. 向后兼容 ────────────────────────────────────────────────────────────

def test_legacy_observed_source_hash_still_works():
    snaps = [_snap("add", "math.py")]
    report = ConsistencyGuard().check(snaps, observed_source_hash="h2")

    assert report.has_drift is True
    assert report.drifts[0].metadata.get("observed_hash") == "h2"


def test_empty_snapshots_with_ledger_is_clean():
    report = ConsistencyGuard().check([], per_file_observed={"math.py": "h2"})
    assert report.has_drift is False
