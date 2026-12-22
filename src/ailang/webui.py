"""Local Web UI (NiceGUI), mounted onto the unified HTTP kernel with zero
logic divergence.

See the official example
https://github.com/zauberzeug/nicegui/tree/main/examples/fastapi :
``ui.run_with(app, mount_path='/gui')`` mounts NiceGUI onto an existing
FastAPI app. Page logic calls kernel functions directly
(parse_project / query / ConsistencyGuard) without issuing its own HTTP
requests, avoiding port/process dependencies.

Dependency: nicegui (optional; setup_webui raises a clear error when missing,
leaving the pure API kernel unaffected).
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from .adapter import parse_project
from .consistency import ConsistencyGuard, SemanticSnapshot, SourceFingerprint
from .crosslang import HostLanguage
from .ledger import ContractLedger
from .query import Query, QueryField, QueryOperator
from .trust import ContractSource, Obligation, ObligationState

_LANGUAGE_LABELS = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".rs": "Rust",
    ".go": "Go",
    ".c": "C",
    ".h": "C",
}


def _language_of(origin: str) -> str:
    """Infer a display label from the file suffix of ``origin`` (unknown → '?')."""
    return _LANGUAGE_LABELS.get(Path(origin).suffix.lower(), "?")


def build_ledger_demo() -> tuple[Any, list[Any]]:
    """Build the contract ledger demo data (pure computation, for page
    display and test reuse).

    Only calls the kernel module ContractLedger; reconciliation/vacuity logic
    is not reimplemented.
    """
    contract = ContractSource(
        function="fetch",
        obligations=[Obligation("post", ObligationState.PROVED)],
    )
    ledger = ContractLedger()
    result = ledger.reconcile(contract, {"post": "ci"})
    vacuous = ContractSource(function="fetch_anything", vacuous=True)
    diags = ledger.check_vacuity(vacuous)
    return result, diags


def setup_webui(app: Any, *, mount_path: str = "/gui") -> None:
    """Mount the ailang Web UI onto an existing FastAPI app. Requires
    nicegui to be installed.

    Note: NiceGUI's ``ui.run_with`` is a global singleton operation and can
    only be called once per process; calling it again raises
    ``Cannot add middleware after an application has started``.
    """
    try:
        from nicegui import ui
    except ImportError as exc:  # pragma: no cover - dependency-missing path
        raise RuntimeError(
            "nicegui is not installed; install ailang[webui] to enable the GUI"
        ) from exc

    @ui.page("/")
    def index() -> None:
        ui.label("ailang · 语义层工作台").classes("text-2xl font-bold")
        ui.markdown(
            "外挂式语义层：解析真实项目（Python / TypeScript / Rust / Go / C），"
            "查看函数/依赖/effect，检测语义层漂移。"
        )

        root_input = ui.input(
            "项目根目录（绝对路径）",
            placeholder="/absolute/path/to/project",
        ).classes("w-full")
        language_select = ui.select(
            {None: "自动识别（按文件扩展名）", **{h.value: h.value for h in HostLanguage}},
            value=None,
            label="语言",
        ).classes("w-64")
        status = ui.label("").classes("text-sm text-grey")

        result_area = ui.column().classes("w-full")

        def do_parse() -> None:
            result_area.clear()
            root_text = (root_input.value or "").strip()
            if not root_text:
                status.text = "请先填写项目根目录"
                return
            root = Path(root_text).expanduser().resolve()
            if not root.is_dir():
                status.text = f"不是有效目录：{root}"
                return
            try:
                if language_select.value:
                    host = HostLanguage(language_select.value)
                    if host == HostLanguage.PYTHON:
                        draft = parse_project(root)
                    else:
                        from .multilang import parse_project as parse_multilang

                        draft = parse_multilang(root, host)
                else:
                    draft = parse_project(root)
            except Exception as exc:  # Shown to the user; never swallowed
                status.text = f"解析失败：{exc}"
                return
            status.text = (
                f"已解析 {draft.files_scanned} 个文件，{len(draft.functions)} 个函数"
            )
            with result_area:
                ui.label(f"函数（{len(draft.functions)}）").classes("font-bold")
                columns = [
                    {"name": "name", "label": "函数", "field": "name", "sortable": True},
                    {"name": "lang", "label": "语言", "field": "lang", "sortable": True},
                    {"name": "params", "label": "参数", "field": "params"},
                    {"name": "effects", "label": "effect", "field": "effects"},
                    {
                        "name": "deps",
                        "label": "依赖(前5)",
                        "field": "deps",
                    },
                ]
                rows = [
                    {
                        "name": f.name,
                        "lang": _language_of(f.origin),
                        "params": ", ".join(f.params),
                        "effects": ", ".join(f.effects) or "—",
                        "deps": ", ".join(f.dependencies[:5]) or "—",
                    }
                    for f in draft.functions
                ]
                ui.table(columns=columns, rows=rows, row_key="name").classes("w-full")
                _render_drift_panel(root, draft)
                _render_ledger_panel()

        ui.button("解析项目", on_click=do_parse).classes("mt-2")

    def _render_drift_panel(root: Path, draft: Any) -> None:
        """Drift detection panel: demonstrates per-file ledger reconciliation
        plus structured localization."""
        with ui.expansion("语义层漂移检测", icon="shield").classes("w-full"):
            ui.markdown(
                "独立校验：用 `per_file_observed` 逐文件账本对账，"
                "语义快照停留在旧哈希；即使 `update_succeeded=True`，"
                "也应精确报出变化文件与受影响函数（`CONSISTENCY_DRIFT`）。"
            )
            if not draft.functions:
                ui.label("（无函数可演示）")
                return
            sample = draft.functions[0]
            fp = hashlib.sha256(
                (root / sample.origin).read_bytes()
            ).hexdigest()
            snapshot = SemanticSnapshot(
                function=sample.name,
                semantic_hash="STALE_SNAPSHOT",
                source=SourceFingerprint(sample.origin, fp),
                update_succeeded=True,
            )
            # The ledger records the file with a freshly recomputed hash while
            # the snapshot still holds the old value → drift is triggered.
            report = ConsistencyGuard().check(
                [snapshot], per_file_observed={sample.origin: "OBSERVED_NEW_HASH"}
            )
            if report.has_drift:
                ui.label("检测到漂移：").classes("text-red-500")
                for diag in report.drifts:
                    ui.code(diag.message)
                    meta = diag.metadata
                    ui.label(
                        f"定位：{meta['path']} · 受影响函数：{', '.join(meta['affected_functions'])} "
                        f"· 信号：{meta['stale_signal']}"
                    ).classes("text-sm")
            else:
                ui.label("未检测到漂移").classes("text-green-500")

    def _render_ledger_panel() -> None:
        """Contract ledger panel: demonstrates three-state reconciliation and
        vacuity detection with ContractLedger (display only)."""
        with ui.expansion("契约账本", icon="fact_check").classes("w-full"):
            ui.markdown(
                "用 `ContractLedger` 对示例契约做三态对账："
                "义务 `post`（PROVED）在验证环境 `ci` 下记为 `checked`；"
                "声明状态本身不是证据，缺验证环境则为 `unknown`。"
            )
            result, diags = build_ledger_demo()
            counts = result.counts
            ui.label(
                f"三态计数：checked={counts['checked']} · "
                f"skipped={counts['skipped']} · unknown={counts['unknown']}"
            ).classes("font-bold")
            for entry in result.entries:
                ui.code(
                    f"[{entry.state.value}] {entry.location.function}."
                    f"{entry.reason} (verifier={entry.verifier}, "
                    f"env={entry.last_verified_env})"
                )

            ui.label("空洞契约检测（check_vacuity）").classes("font-bold mt-2")
            if diags:
                for diag in diags:
                    ui.code(f"[{diag.code.value}] {diag.message}")
            else:
                ui.label("未检测到空洞契约").classes("text-green-500")

    ui.run_with(app, mount_path=mount_path, storage_secret="ailang-local-ui")
