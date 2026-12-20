"""ailang 统一 HTTP 内核。

三入口（本地 Web UI / Agent Skill 包 / 编辑器接口）共用这一套 API，
避免各自直连 ailang 库导致逻辑分叉、口径不一致。

端点：
- GET  /health                 健康检查
- POST /api/parse              解析 Python 项目 → 语义层草案
- POST /api/query              在草案上做结构化查询
- POST /api/check-drift        独立校验语义层是否漂移
- POST /api/budget             语义字段排名 + token 预算选择
- POST /api/schema             稳定 XML 语义上下文（三级 inclusion + 按需 hydrate）
- POST /api/symbols            两版符号集合分类（重命名/移动/漂移/增删）
- GET  /api/effect-rules       查看外置 effect 规则（rules/effects.yaml）
- POST /api/effect-rules/match 调用名 → effect 类别（按规则文件）
- POST /api/drift-report       漂移报告 + 断言 + 时间线 + SARIF 子集
- POST /api/ledger             契约账本对账（三态/空洞/反作弊）
- GET  /api/telemetry/status   查看遥测开关与本地事件数
- GET  /api/telemetry/export   导出本地匿名指标（用户自愿分享）
- DELETE /api/telemetry/clear  清空本地遥测事件
- GET  /openapi.json           FastAPI 自动生成（编辑器接口契约）

遥测默认关闭、仅本地存储、只记匿名指标；见 telemetry.py 与 README「遥测与隐私」。

启动：``ailang-server --host 127.0.0.1 --port 8765``
"""

from __future__ import annotations

import argparse
import hashlib
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .adapter import ProjectDraft, parse_project
from .budget import select_within_budget
from .consistency import ConsistencyGuard, ConsistencyReport, SemanticSnapshot, SourceFingerprint
from .crosslang import HostLanguage
from .drift_report import (
    DriftReport,
    DriftTestSuite,
    DriftTimeline,
    as_sarif_subset,
    render_timeline_markdown,
)
from .effect_rules import EffectRuleSet
from .ledger import ContractLedger
from .multilang import language_for_suffix, parse_project as parse_multilang
from .query import Query, QueryField, QueryOperator
from .schema import InclusionLevel, hydrate_function, render_context
from .storage import SemanticLayerStore
from .symbols import classify_changes
from .telemetry import TelemetryEvent, TelemetryStore
from .trust import ContractSource, Obligation, ObligationState

app = FastAPI(
    title="ailang kernel",
    version="0.1.0",
    description="Unified semantic-layer kernel for ailang GUI / skills / editor plugins.",
)

# 进程内缓存：最近一次 parse 的草案，供 query / check-drift 复用。
_CACHE: dict[str, ProjectDraft] = {}

# 遥测存储（默认关闭；见 telemetry.py）。用函数获取以便测试隔离与热更新开关。
def _telemetry() -> TelemetryStore:
    return TelemetryStore()


def _record(event: str, started: float, *, ok: bool, error_code: str | None = None) -> None:
    """记录一条匿名运行指标；未开启时静默跳过。"""
    _telemetry().record(
        TelemetryEvent(
            event=event,
            duration_ms=int((time.monotonic() - started) * 1000),
            ok=ok,
            error_code=error_code,
        )
    )


class ParseRequest(BaseModel):
    root: str = Field(..., description="Python 项目根目录的绝对路径")
    max_files: int = Field(500, ge=1, le=10000, description="最多扫描的 .py 文件数")
    language: str | None = Field(
        None, description="python | typescript | rust | go | c；省略则按文件扩展名自动探测"
    )
    persist: bool = Field(False, description="是否把语义层写入 .ailang/（JSON 权威 + Markdown 人读视图）")


class QueryRequest(BaseModel):
    root: str | None = Field(None, description="已 parse 的项目 root；省略则用最近一次")
    field: str = Field(..., description="function_name | dependencies | effects")
    op: str = Field(..., description="equals | contains")
    value: str = Field(..., description="匹配值")


class SnapshotInput(BaseModel):
    function: str
    semantic_hash: str
    source_path: str
    source_hash: str
    update_succeeded: bool = True


class DriftRequest(BaseModel):
    root: str | None = Field(None, description="已 parse 的项目 root；省略则用最近一次")
    observed_source_hash: str | None = Field(
        None, description="从当前源码独立重算的指纹；省略则用快照自报值"
    )
    snapshots: list[SnapshotInput] = Field(..., description="语义层快照列表")
    per_file_observed: dict[str, str] | None = Field(
        None, description="逐文件当前哈希账本（路径→独立重算哈希）；提供时按文件精确对账并定位受影响函数"
    )


class BudgetRequest(BaseModel):
    root: str | None = Field(None, description="已 parse 的项目 root；省略则用最近一次")
    budget: int = Field(..., ge=0, description="token 预算（选中项估算总量绝不突破）")
    query: dict[str, str] | None = Field(
        None, description="可选查询命中 {field, op, value}，作为 personalization 加分（与 /api/query 同口径）"
    )


class SchemaRequest(BaseModel):
    root: str | None = Field(None, description="已 parse 的项目 root；省略则用最近一次")
    inclusion: str = Field(
        InclusionLevel.STANDARD.value,
        description="minimal | standard | full；默认 standard",
    )
    hydrate: str | None = Field(
        None, description="按函数名展开完整语义（返回 <hydrated_function>）；提供时忽略 inclusion"
    )


class SymbolsRequest(BaseModel):
    before: dict[str, list[str]] | list[str] = Field(
        ..., description="旧版符号：list[id] 或 {id: fingerprint_tokens}（后者可驱动重命名判定）"
    )
    after: dict[str, list[str]] | list[str] = Field(
        ..., description="新版符号：格式同 before"
    )


class EffectMatchRequest(BaseModel):
    call_name: str = Field(..., description="调用名字符串，如 requests.get")


class DriftReportRequest(BaseModel):
    snapshots: list[SnapshotInput] = Field(..., description="语义层快照列表")
    observed_source_hash: str | None = Field(None, description="全局独立观测指纹")
    per_file_observed: dict[str, str] | None = Field(None, description="逐文件当前哈希账本")
    at_utc: str = Field("", description="可选时间戳（ISO 字符串）")
    fail_on_any_drift: bool = Field(True, description="断言：有任何漂移即失败")
    max_drifts: int | None = Field(None, ge=0, description="断言：漂移数上限")


class ObligationInput(BaseModel):
    name: str
    state: str = Field(..., description="proved | runtime_check | assumed")


class ContractInput(BaseModel):
    function: str
    obligations: list[ObligationInput] = Field(default_factory=list)
    generated_in_separate_step: bool = True
    cross_validated: bool = True
    vacuous: bool = False


class LedgerRequest(BaseModel):
    contract: ContractInput = Field(..., description="当前契约")
    verifier_environments: dict[str, str | None] = Field(
        default_factory=dict,
        description="义务名→验证环境；有值=checked，显式 null=skipped，缺失=unknown",
    )
    before: ContractInput | None = Field(None, description="修复前的契约，提供时做反作弊放宽检测")
    strict: bool = Field(True, description="严格模式：仅假定义务视为 ERROR")


def _contract_from_input(data: ContractInput) -> ContractSource:
    """把 pydantic 输入转成 trust.ContractSource；非法 state 抛 ValueError。"""
    obligations = tuple(
        Obligation(name=o.name, state=ObligationState(o.state))
        for o in data.obligations
    )
    return ContractSource(
        function=data.function,
        obligations=obligations,
        generated_in_separate_step=data.generated_in_separate_step,
        cross_validated=data.cross_validated,
        vacuous=data.vacuous,
    )


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "version": "0.1.0", "cached_projects": len(_CACHE)}


@app.post("/api/parse")
def parse(req: ParseRequest) -> dict[str, Any]:
    started = time.monotonic()
    root = Path(req.root).resolve()
    if not root.is_dir():
        _record("parse", started, ok=False, error_code="NOT_A_DIRECTORY")
        raise HTTPException(400, f"not a directory: {root}")
    if req.language:
        try:
            host = HostLanguage(req.language)
        except ValueError:
            _record("parse", started, ok=False, error_code="INVALID_LANGUAGE")
            raise HTTPException(400, f"unsupported language: {req.language}")
        if host == HostLanguage.PYTHON:
            draft = parse_project(root, max_files=req.max_files)
        else:
            try:
                draft = parse_multilang(root, host, max_files=req.max_files)
            except RuntimeError as exc:
                _record("parse", started, ok=False, error_code="GRAMMAR_MISSING")
                raise HTTPException(400, str(exc))
    else:
        draft = _parse_auto(root, req.max_files)
    _CACHE[str(root)] = draft
    if req.persist:
        SemanticLayerStore(root).save(draft)
    _record("parse", started, ok=True)
    return draft.to_dict()


def _parse_auto(root: Path, max_files: int) -> ProjectDraft:
    """按文件扩展名自动探测主语言，合并所有支持语言的语义草案。

    确定性：语言按固定顺序处理（Python 优先），不依赖 set 遍历顺序——
    否则混合项目里 Python 草案可能因 set 顺序被跳过（历史 Heisenbug）。
    """
    seen: set[HostLanguage] = set()
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        lang = language_for_suffix(path.suffix) or (
            HostLanguage.PYTHON if path.suffix.lower() == ".py" else None
        )
        if lang is not None:
            seen.add(lang)
        if len(seen) >= 5:  # 已覆盖全部支持语言
            break
    if not seen:
        return parse_project(root, max_files=max_files)

    # 固定顺序处理，Python 永远在列表里（若被探测到）。
    ordered: list[HostLanguage] = [h for h in HostLanguage if h in seen]
    drafts: list[ProjectDraft] = []
    if HostLanguage.PYTHON in seen:
        drafts.append(parse_project(root, max_files=max_files))
    for host in ordered:
        if host == HostLanguage.PYTHON:
            continue
        drafts.append(parse_multilang(root, host, max_files=max_files))
    if not drafts:
        drafts.append(parse_project(root, max_files=max_files))
    first = drafts[0]
    return ProjectDraft(
        root=first.root,
        functions=tuple(f for d in drafts for f in d.functions),
        files_scanned=sum(d.files_scanned for d in drafts),
        parse_errors=tuple(e for d in drafts for e in d.parse_errors),
    )


@app.post("/api/query")
def query(req: QueryRequest) -> dict[str, Any]:
    started = time.monotonic()
    try:
        draft = _resolve_draft(req.root)
        try:
            q = Query(
                QueryField(req.field),
                QueryOperator(req.op),
                req.value,
            )
        except ValueError as exc:
            _record("query", started, ok=False, error_code="INVALID_QUERY")
            raise HTTPException(400, f"invalid query field/op: {exc}")
        matches = draft.project_index().query(q)
        _record("query", started, ok=True)
        return {
            "count": len(matches),
            "results": [
                {
                    "function_name": r.function_name,
                    "dependencies": list(r.dependencies),
                    "effects": list(r.effects),
                }
                for r in matches
            ],
        }
    except HTTPException as exc:
        if exc.status_code == 404:
            _record("query", started, ok=False, error_code="NOT_PARSED")
        raise


@app.post("/api/check-drift")
def check_drift(req: DriftRequest) -> dict[str, Any]:
    started = time.monotonic()
    snapshots = [
        SemanticSnapshot(
            function=s.function,
            semantic_hash=s.semantic_hash,
            source=SourceFingerprint(s.source_path, s.source_hash),
            update_succeeded=s.update_succeeded,
        )
        for s in req.snapshots
    ]
    report = ConsistencyGuard().check(
        snapshots,
        observed_source_hash=req.observed_source_hash,
        per_file_observed=req.per_file_observed,
    )
    _record("check_drift", started, ok=True)
    return {
        "has_drift": report.has_drift,
        "drift_count": len(report.drifts),
        "diagnostics": [d.to_dict() for d in report.drifts],
    }


@app.post("/api/budget")
def budget(req: BudgetRequest) -> dict[str, Any]:
    """语义字段排名 + token 预算选择（零逻辑分叉，复用内核草案）。"""
    started = time.monotonic()
    draft = _resolve_draft(req.root)
    hits: Query | None = None
    if req.query:
        try:
            hits = Query(QueryField(req.query["field"]), QueryOperator(req.query["op"]),
                         req.query["value"])
        except (KeyError, ValueError) as exc:
            _record("budget", started, ok=False, error_code="INVALID_QUERY")
            raise HTTPException(400, f"invalid query: {exc}")
    selection = select_within_budget(draft.functions, req.budget, query_hits=hits)
    _record("budget", started, ok=True)
    return {
        "budget": req.budget,
        "estimated_tokens": selection.estimated_tokens,
        "total_score": selection.total_score,
        "selected": [
            {
                "name": item.name,
                "score": item.score,
                "reasons": list(item.reasons),
                "token_cost": item.token_cost,
                "text": item.text,
            }
            for item in selection.selected
        ],
    }


@app.post("/api/schema")
def schema(req: SchemaRequest) -> dict[str, Any]:
    """稳定 XML 语义上下文：三级 inclusion 或按函数名按需 hydrate。"""
    started = time.monotonic()
    draft = _resolve_draft(req.root)
    if req.hydrate is not None:
        try:
            xml = hydrate_function(draft.functions, req.hydrate)
        except KeyError as exc:
            _record("schema", started, ok=False, error_code="UNKNOWN_FUNCTION")
            raise HTTPException(404, str(exc))
        _record("schema", started, ok=True)
        return {"mode": "hydrate", "function": req.hydrate, "xml": xml}
    try:
        level = InclusionLevel(req.inclusion)
    except ValueError as exc:
        _record("schema", started, ok=False, error_code="INVALID_INCLUSION")
        raise HTTPException(400, f"invalid inclusion: {req.inclusion!r}")
    xml = render_context(draft, inclusion=level)
    _record("schema", started, ok=True)
    return {"mode": "context", "inclusion": level.value, "xml": xml}


@app.post("/api/symbols")
def symbols(req: SymbolsRequest) -> dict[str, Any]:
    """两版符号集合分类：重命名/移动/漂移/新增/删除（零逻辑分叉）。"""
    started = time.monotonic()
    try:
        changes = classify_changes(req.before, req.after)
    except (TypeError, ValueError) as exc:
        _record("symbols", started, ok=False, error_code="INVALID_INPUT")
        raise HTTPException(400, f"invalid symbols input: {exc}")
    _record("symbols", started, ok=True)
    return {
        "renamed": list(changes.renamed),
        "moved": list(changes.moved),
        "drifted": list(changes.drifted),
        "added": list(changes.added),
        "removed": list(changes.removed),
    }


@app.get("/api/effect-rules")
def effect_rules() -> dict[str, Any]:
    """查看外置 effect 规则文件（rules/effects.yaml），纯只读。"""
    return EffectRuleSet.load().to_dict()


@app.post("/api/effect-rules/match")
def effect_rules_match(req: EffectMatchRequest) -> dict[str, Any]:
    """调用名 → effect 类别，口径与 adapter._infer_effects 对齐。"""
    return {"call_name": req.call_name, "effects": list(
        EffectRuleSet.load().match(req.call_name)
    )}


@app.post("/api/drift-report")
def drift_report(req: DriftReportRequest) -> dict[str, Any]:
    """漂移报告 + 可复现断言 + 时间线 + SARIF 子集（复用一致性守护）。"""
    started = time.monotonic()
    snapshots = [
        SemanticSnapshot(
            function=s.function,
            semantic_hash=s.semantic_hash,
            source=SourceFingerprint(s.source_path, s.source_hash),
            update_succeeded=s.update_succeeded,
        )
        for s in req.snapshots
    ]
    consistency = ConsistencyGuard().check(
        snapshots,
        observed_source_hash=req.observed_source_hash,
        per_file_observed=req.per_file_observed,
    )
    report = DriftReport.from_consistency(consistency, at_utc=req.at_utc)
    suite = DriftTestSuite(
        fail_on_any_drift=req.fail_on_any_drift, max_drifts=req.max_drifts
    )
    result = suite.evaluate(report)
    timeline_md = render_timeline_markdown(DriftTimeline().append(report))
    _record("drift_report", started, ok=True)
    return {
        "report": report.to_dict(),
        "suite": {"passed": result.passed, "reason": result.reason},
        "timeline_markdown": timeline_md,
        "sarif": as_sarif_subset(consistency),
    }


@app.post("/api/ledger")
def ledger(req: LedgerRequest) -> dict[str, Any]:
    """契约账本对账：三态计账 + 两级空洞 + 反作弊，组合 TrustChecker。"""
    started = time.monotonic()
    try:
        contract = _contract_from_input(req.contract)
        before = _contract_from_input(req.before) if req.before is not None else None
    except ValueError as exc:
        _record("ledger", started, ok=False, error_code="INVALID_CONTRACT")
        raise HTTPException(400, f"invalid contract: {exc}")
    ledger_api = ContractLedger(strict=req.strict)
    result, diagnostics = ledger_api.check_all(
        contract, req.verifier_environments, before=before
    )
    _record("ledger", started, ok=True)
    return {
        "ledger": result.to_dict(),
        "diagnostics": [d.to_dict() for d in diagnostics],
    }


@app.get("/api/telemetry/status")
def telemetry_status() -> dict[str, Any]:
    """查看遥测开关与本地事件数（不联网）。"""
    return _telemetry().status()


@app.get("/api/telemetry/export")
def telemetry_export() -> dict[str, Any]:
    """导出本地匿名指标，供用户自愿分享。"""
    events = _telemetry().export()
    return {"count": len(events), "events": events}


@app.delete("/api/telemetry/clear")
def telemetry_clear() -> dict[str, Any]:
    """清空本地遥测事件。"""
    removed = _telemetry().clear()
    return {"removed": removed}


def _resolve_draft(root: str | None) -> ProjectDraft:
    # 优先从 .ailang/ 持久化层加载（服务重启后仍可用），其次才是进程内缓存。
    if root:
        store = SemanticLayerStore(root)
        if store.exists():
            return store.load_draft()
    if root and str(Path(root).resolve()) in _CACHE:
        return _CACHE[str(Path(root).resolve())]
    if root:
        raise HTTPException(404, f"project not parsed yet: {root}; call /api/parse first")
    if not _CACHE:
        raise HTTPException(400, "no parsed project; call /api/parse first")
    # 最近一次插入的草案
    return next(reversed(_CACHE.values()))


def _file_hash(path: str | Path) -> str:
    """计算文件内容的 sha256（供 check-drift 的独立观测指纹使用）。"""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main() -> None:
    """CLI 入口：ailang-server。"""
    parser = argparse.ArgumentParser(description="ailang unified HTTP kernel")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--ui", action="store_true", help="挂载 NiceGUI Web UI 到 /gui（需 ailang[webui]）"
    )
    args = parser.parse_args()
    if args.ui:
        from .webui import setup_webui

        setup_webui(app)  # 挂载到 /gui；页面直接调内核函数，零逻辑分叉
    import uvicorn

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
