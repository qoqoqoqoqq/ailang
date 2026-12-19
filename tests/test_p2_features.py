"""P2 功能：任务条件化视图 / Token 优化 / 跨语言 IR / 演化历史。TDD 测试。"""

from ailang.taskview import SemanticUnit, TaskContext, TaskView
from ailang.tokenopt import CompactSyntax, Renderer
from ailang.crosslang import HostLanguage, IRFunction, SemanticIR, TargetPlatform
from ailang.history import DecisionRecord, EvolutionHistory


# ---------- P2-1 任务条件化视图 ----------

def build_units():
    return [
        SemanticUnit("render_ui", tags={"frontend", "ui"}),
        SemanticUnit("run_migration", tags={"database", "backend"}),
        SemanticUnit("fetch_api", tags={"frontend", "network"}),
    ]


def test_task_view_loads_only_relevant_semantics():
    view = TaskView(build_units())
    ctx = TaskContext(task="fix-button", tags={"frontend"})

    loaded = view.load(ctx)

    assert {u.name for u in loaded} == {"render_ui", "fetch_api"}


def test_task_view_empty_for_unknown_tag():
    view = TaskView(build_units())
    ctx = TaskContext(task="unknown", tags={"quantum"})

    assert view.load(ctx) == []


# ---------- P2-2 Token 优化语法 ----------

def test_compact_syntax_is_shorter_than_rendered():
    fn = IRFunction("compute_total", ["items", "tax"], ["PURE"], "python")

    compact = CompactSyntax.encode(fn)
    rendered = Renderer.render(fn)

    assert len(compact) < len(rendered)
    assert "compute_total" in compact


def test_renderer_produces_human_readable_output():
    fn = IRFunction("compute_total", ["items", "tax"], ["PURE"], "python")

    rendered = Renderer.render(fn)

    assert "compute_total" in rendered
    assert "items" in rendered
    assert "PURE" in rendered


# ---------- P2-3 跨语言统一语义 IR ----------

def test_ir_is_host_language_agnostic():
    ir = SemanticIR()
    ir.add(IRFunction("parse", ["text"], ["PURE"], "python"))

    fn = ir.get("parse")

    assert fn is not None
    assert fn.params == ["text"]


def test_ir_maps_to_multiple_host_languages():
    ir = SemanticIR()
    ir.add(IRFunction("parse", ["text"], ["PURE"], "python"))

    py = ir.emit(HostLanguage.PYTHON, "parse")
    ts = ir.emit(HostLanguage.TYPESCRIPT, "parse")

    assert "def parse" in py
    assert "function parse" in ts


def test_ir_targets_deployment_platform():
    ir = SemanticIR()
    ir.add(IRFunction("serve", ["port"], ["NETWORK"], "python"))

    assert ir.supports(TargetPlatform.SERVERLESS) is True


# ---------- P2-4 语义演化历史 ----------

def test_evolution_history_records_decision_with_reason():
    history = EvolutionHistory()
    history.record(
        DecisionRecord(
            function="fetch",
            version=1,
            decision="use retries with backoff",
            reason="network was flaky",
        )
    )

    decisions = history.for_function("fetch")

    assert len(decisions) == 1
    assert decisions[0].reason == "network was flaky"


def test_evolution_history_orders_by_version():
    history = EvolutionHistory()
    history.record(DecisionRecord("fetch", 1, "no retries", "simple"))
    history.record(DecisionRecord("fetch", 2, "add retries", "flaky network"))

    versions = [d.version for d in history.for_function("fetch")]

    assert versions == [1, 2]
