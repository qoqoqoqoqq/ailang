"""本地 Web UI（NiceGUI），挂载到统一 HTTP 内核，零逻辑分叉。

用法见官方示例 https://github.com/zauberzeug/nicegui/tree/main/examples/fastapi ：
``ui.run_with(app, mount_path='/gui')`` 把 NiceGUI 挂到现有 FastAPI app。
页面逻辑直接调用内核函数（parse_project / query / ConsistencyGuard），
不自己起 HTTP 请求，避免端口/进程依赖。

依赖：nicegui（可选；缺失时 setup_webui 抛清晰错误，不影响纯 API 内核）。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from .adapter import parse_project
from .consistency import ConsistencyGuard, SemanticSnapshot, SourceFingerprint
from .ledger import ContractLedger
from .query import Query, QueryField, QueryOperator
from .trust import ContractSource, Obligation, ObligationState


def build_ledger_demo() -> tuple[Any, list[Any]]:
    """构造「契约账本」演示数据（纯计算，供页面展示与测试复用）。

    只调用内核模块 ContractLedger，不重写对账/空洞判定逻辑。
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
    """把 ailang Web UI 挂到现有 FastAPI app。需要 nicegui 已安装。

    注意：NiceGUI 的 ``ui.run_with`` 是全局单例操作，同一进程只能调用一次；
    重复调用会抛 ``Cannot add middleware after an application has started``。
    """
    try:
        from nicegui import ui
    except ImportError as exc:  # pragma: no cover - 依赖缺失路径
        raise RuntimeError(
            "nicegui is not installed; install ailang[webui] to enable the GUI"
        ) from exc

    @ui.page("/")
    def index() -> None:
        ui.label("ailang · 语义层工作台").classes("text-2xl font-bold")
        ui.markdown(
            "外挂式语义层：解析真实 Python 项目，查看函数/依赖/effect，检测语义层漂移。"
        )

        root_input = ui.input(
            "项目根目录（绝对路径）",
            placeholder="/absolute/path/to/python/project",
        ).classes("w-full")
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
                draft = parse_project(root)
            except Exception as exc:  # 展示给用户的错误，不吞
                status.text = f"解析失败：{exc}"
                return
            status.text = (
                f"已解析 {draft.files_scanned} 个文件，{len(draft.functions)} 个函数"
            )
            with result_area:
                ui.label(f"函数（{len(draft.functions)}）").classes("font-bold")
                columns = [
                    {"name": "name", "label": "函数", "field": "name", "sortable": True},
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
        """漂移检测面板：演示逐文件账本对账 + 结构化定位。"""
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
            # 账本把该文件记为"独立重算后的新哈希"，快照仍是旧值 → 触发漂移。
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
        """契约账本面板：用 ContractLedger 演示三态对账 + 空洞检测（纯展示）。"""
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
