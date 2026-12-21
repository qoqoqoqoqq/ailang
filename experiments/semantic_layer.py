"""A/B 实验用的语义层：由 ailang 的数据结构承载，而不是手写"答案纸"。

方法学要点（设计文档「给后续 AI 的提醒」）：
- 语义层是**外挂到 sample_app 上的一份独立产物**，不修改宿主源码——体现核心差异
  "可挂到现有代码库、渐进采用"。
- 语义层的内容由 AI 在**独立步骤**生成（见 `generate_layer.py`），本模块只负责
  把它编码成 ailang 的 IR/契约/查询/任务视图，再渲染成给 LLM 读的紧凑文本。
- 语义层**不包含任何任务问题的答案**：只描述函数契约、effect、调用关系等
  可从源码客观得到的事实。判定用的标准答案在 `tasks.json`，不喂给 LLM。
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

# 直接运行脚本（非 pytest）时把 src 加入路径，保证 ailang 可导入。
_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from ailang.contracts import Contract
from ailang.crosslang import HostLanguage, IRFunction, SemanticIR
from ailang.diagnostics import DiagnosticCode, DiagnosticSeverity
from ailang.query import FunctionRecord, ProjectIndex, Query, QueryField, QueryOperator
from ailang.taskview import SemanticUnit, TaskContext, TaskView
from ailang.tokenopt import CompactSyntax
from ailang.trust import ContractSource, Obligation, ObligationState
from ailang.budget import select_within_budget

# ── 语义事实（由 AI 从 sample_app 源码独立提炼；不含任务答案）──────────────────
# 每条都是"函数签名 + 副作用 + 关键行为"层面的客观描述。任务问题要求模型
# 回答的正是这些事实，所以语义层只提供"从哪里找/有哪些函数"的索引，不直接
# 写出结论（例如不写"429 会不会兜底"，只写"存在这两个函数及异常类型"）。

_SIGNATURES: list[tuple[str, list[str], list[str], str]] = [
    ("_call_cloud", ["settings", "prompt", "parser", "wrap_text=False"],
     ["network", "budget:claim", "parse"], "OpenAI 兼容云端调用"),
    ("_fallback_or_raise", ["settings", "prompt", "parser", "local_error", "wrap_text=False"],
     ["dispatch", "raise"], "本地失败时按需转云端或原样抛错"),
    ("PhoneAiError", [], ["exception"], "网关不可达/超时/输出非法"),
    ("PhoneAiRateLimited", [], ["exception"], "HTTP 429 限流异常（PhoneAiError 子类）"),
    ("CloudAiBudgetExhausted", [], ["exception"], "云端小时配额耗尽（RateLimited 子类）"),
    ("RiskyDecision", ["decision", "confidence", "category", "reason"],
     ["dataclass"], "风险判定结果结构"),
    ("parse_decision", ["raw"], ["parse", "validate", "coerce"], "严格解析模型输出"),
    ("classify_risky", ["settings", "item"], ["dispatch", "parse"], "风险判定公开入口"),
    ("classify_review", ["settings", "item"], ["dispatch", "parse"], "合规审核公开入口"),
    ("_classify_review_uncached", ["settings", "item"], ["network", "parse"], "合规审核实际请求"),
    ("ChannelCategoryDecision", ["category", "confidence", "reason"], ["dataclass"], "频道分类结果"),
    ("parse_channel_category", ["raw"], ["parse", "validate"], "频道分类严格解析"),
    ("classify_channel", ["settings", "title", "about"], ["cache:get", "cache:set", "dispatch"], "带缓存的频道分类"),
    ("_classify_channel_uncached", ["settings", "title", "about"], ["network", "parse"], "频道分类实际请求"),
    ("_parse_translation", ["data"], ["parse", "validate"], "翻译响应严格解析"),
    ("translate_text", ["settings", "text", "source", "target"], ["scrub", "network", "parse"], "翻译公开入口"),
    ("parse_quality", ["raw"], ["parse", "validate", "coerce"], "质量判定严格解析"),
    ("classify_quality", ["settings", "item", "extra_text"], ["network", "parse"], "质量判定公开入口"),
    ("build_prompt", ["item"], ["serialize", "truncate"], "审核 prompt 拼装"),
    ("_scrub", ["text"], ["normalize", "truncate"], "翻译输入清洗"),
    ("make_key", ["kind", "text"], ["hash"], "缓存键生成"),
    ("SYSTEM_PROMPT", [], ["constant"], "审核系统提示词常量"),
    ("_CATEGORIES", [], ["constant"], "风险类别常量集合"),
    ("_CHANNEL_CATEGORIES", [], ["constant"], "频道类别常量集合"),
    ("_DECISIONS", [], ["constant"], "风险决策常量集合"),
    ("_LABEL_LOW", [], ["constant"], "低质标签常量"),
    ("_LABEL_OK", [], ["constant"], "正常标签常量集合"),
    ("TRANSLATE_TARGET", [], ["constant"], "翻译目标语言常量"),
    ("MAX_TRANSLATE_CHARS", [], ["constant"], "翻译输入长度常量"),
    ("RATE_LIMIT_COOLDOWN_SEC", [], ["constant"], "限流冷却常量"),
    ("cloud_ai_budget", [], ["resource"], "云端小时配额资源"),
    ("ai_judgment_cache", [], ["resource"], "AI 判断缓存资源"),
]

# 调用依赖（结构化查询用）：只记录"谁调用谁"，不写行为结论。
_DEPENDENCIES: dict[str, list[str]] = {
    "_call_cloud": ["cloud_ai_budget"],
    "_fallback_or_raise": ["_call_cloud", "PhoneAiRateLimited"],
    "classify_risky": ["build_prompt", "SYSTEM_PROMPT", "_fallback_or_raise", "parse_decision"],
    "classify_review": ["build_prompt", "make_key", "ai_judgment_cache", "_classify_review_uncached"],
    "_classify_review_uncached": ["build_prompt", "_fallback_or_raise", "parse_decision"],
    "classify_channel": ["make_key", "ai_judgment_cache", "parse_channel_category", "_classify_channel_uncached"],
    "_classify_channel_uncached": ["_fallback_or_raise", "parse_channel_category"],
    "translate_text": ["_scrub", "make_key", "_fallback_or_raise", "_parse_translation"],
    "classify_quality": ["_fallback_or_raise", "parse_quality", "_LABEL_LOW", "_LABEL_OK"],
}

# 每个函数对应的任务标签（任务条件化视图用）。
_TAGS: dict[str, frozenset[str]] = {
    "_call_cloud": frozenset({"cloud", "fallback", "429"}),
    "_fallback_or_raise": frozenset({"cloud", "fallback", "429"}),
    "PhoneAiRateLimited": frozenset({"cloud", "fallback", "429"}),
    "RiskyDecision": frozenset({"decision", "parse"}),
    "parse_decision": frozenset({"decision", "parse", "ability"}),
    "classify_risky": frozenset({"ability", "decision"}),
    "classify_review": frozenset({"ability", "decision"}),
    "parse_channel_category": frozenset({"channel", "parse", "ability"}),
    "classify_channel": frozenset({"channel", "ability", "cache"}),
    "_parse_translation": frozenset({"translation", "parse", "ability"}),
    "translate_text": frozenset({"translation", "ability"}),
    "parse_quality": frozenset({"quality", "parse", "ability"}),
    "classify_quality": frozenset({"quality", "ability"}),
    "PhoneAiError": frozenset({"cloud", "fallback", "exception"}),
    "CloudAiBudgetExhausted": frozenset({"cloud", "fallback", "exception"}),
    "build_prompt": frozenset({"prompt", "ability"}),
    "SYSTEM_PROMPT": frozenset({"prompt", "ability"}),
    "_scrub": frozenset({"translation", "normalize"}),
    "make_key": frozenset({"cache"}),
    "cache_set": frozenset({"cache"}),
    "ai_judgment_cache": frozenset({"cache"}),
    "cloud_ai_budget": frozenset({"cloud", "resource"}),
    "_CATEGORIES": frozenset({"constant"}),
    "_CHANNEL_CATEGORIES": frozenset({"constant"}),
    "_DECISIONS": frozenset({"constant"}),
    "_LABEL_LOW": frozenset({"constant", "quality"}),
    "_LABEL_OK": frozenset({"constant", "quality"}),
    "TRANSLATE_TARGET": frozenset({"constant", "translation"}),
    "MAX_TRANSLATE_CHARS": frozenset({"constant", "translation"}),
    "RATE_LIMIT_COOLDOWN_SEC": frozenset({"constant", "cloud"}),
}

# 通用功能视图（不按 T1/T2 编号切片——那会把任务答案喂给模型）。
# 语义层只提供"按主题浏览"的能力，具体用哪个主题由模型自己判断。
_VIEW_TAGS: dict[str, frozenset[str]] = {
    "cloud": frozenset({"cloud", "fallback"}),
    "parse": frozenset({"parse"}),
    "cache": frozenset({"cache"}),
    "prompt": frozenset({"prompt"}),
    "constant": frozenset({"constant"}),
    "quality": frozenset({"quality"}),
    "translation": frozenset({"translation"}),
}

# 契约来源：每条义务都标三态。演示用宽松模式（ASSUMED 保留 WARNING）。
# 🔴 反作弊：义务名只标"此处存在某类约束"，**不写约束的具体结论**。
# 语义层是导航索引（告诉你去哪看），不是答案纸（直接告诉你结论）。
_CONTRACTS: list[ContractSource] = [
    ContractSource(
        function="parse_decision",
        obligations=(
            Obligation("decision 取值约束", ObligationState.PROVED),
            Obligation("confidence 数值范围约束", ObligationState.PROVED),
            Obligation("category 白名单约束", ObligationState.PROVED),
            Obligation("reason 长度约束", ObligationState.PROVED),
        ),
    ),
    ContractSource(
        function="_fallback_or_raise",
        obligations=(
            Obligation("限流异常分流约束", ObligationState.PROVED),
            Obligation("兜底触发条件约束", ObligationState.PROVED),
        ),
    ),
    ContractSource(
        function="_parse_translation",
        obligations=(Obligation("译文非空约束", ObligationState.PROVED),),
    ),
    ContractSource(
        function="parse_channel_category",
        obligations=(Obligation("category 白名单约束", ObligationState.PROVED),),
    ),
    ContractSource(
        function="parse_quality",
        obligations=(Obligation("label 白名单约束", ObligationState.PROVED),),
    ),
]


@dataclass(frozen=True)
class LayerStats:
    """语义层的客观统计（用于报告 token 净成本）。"""

    function_count: int
    dependency_count: int
    contract_count: int
    obligation_count: int

    def compact_tokens(self) -> int:
        """用紧凑编码渲染后的字符数（近似 token，报告里注明是近似）。"""
        return len(render_compact())


def build_ir() -> SemanticIR:
    ir = SemanticIR()
    for name, params, effects, _desc in _SIGNATURES:
        ir.add(IRFunction(name=name, params=params, effects=effects,
                          origin="phone_ai.py"))
    return ir


def build_query_index() -> ProjectIndex:
    index = ProjectIndex()
    for name, _params, effects, _desc in _SIGNATURES:
        index.add(FunctionRecord(name, _DEPENDENCIES.get(name, []), effects))
    return index


def build_task_view() -> TaskView:
    return TaskView([SemanticUnit(name, tags) for name, tags in _TAGS.items()])


def render_compact(clean_descriptions: bool = False) -> str:
    """给 AI 读的紧凑语义层：签名 + effect + 依赖 + 任务切片。

    clean_descriptions=True（2026-12-20 反泄漏修正）：用中性描述替换
    _SIGNATURES 中含答案结论的 desc（"429 限流异常（PhoneAiError 子类）"等）。
    历史实验的 B 组因这些描述泄漏，E2/E7 满分被模型逐字引用 desc 文本证实为
    泄漏所致，非语义层机制贡献。B-clean 组用本参数测真实净贡献。
    """
    ir = build_ir()
    index = build_query_index()
    view = build_task_view()
    neutral = _api_doc_neutral_desc()
    lines = ["[ailang semantic layer] compact; source=app/services/phone_ai.py"]
    for name, _params, _effects, desc in _SIGNATURES:
        compact = CompactSyntax.encode(ir.get(name))  # type: ignore[arg-type]
        deps = ",".join(_DEPENDENCIES.get(name, []))
        shown_desc = neutral.get(name, desc) if clean_descriptions else desc
        lines.append(f"{compact} | {shown_desc}" + (f" | calls:{deps}" if deps else ""))
    for view_name in sorted(_VIEW_TAGS):
        units = view.load(TaskContext(view_name, _VIEW_TAGS[view_name]))
        names = ",".join(u.name for u in units)
        lines.append(f"view[{view_name}]={names}")
    for c in _CONTRACTS:
        states = ",".join(f"{o.name}={o.state.value}" for o in c.obligations)
        lines.append(f"contract[{c.function}]={states}")
    return "\n".join(lines)


def stats() -> LayerStats:
    return LayerStats(
        function_count=len(_SIGNATURES),
        dependency_count=sum(len(v) for v in _DEPENDENCIES.values()),
        contract_count=len(_CONTRACTS),
        obligation_count=sum(len(c.obligations) for c in _CONTRACTS),
    )


def render_budget_nav(budget: int = 600, *, clean_descriptions: bool = True) -> str:
    """Token-budgeted minimal navigation map (the skill's default discipline).

    This is the experiment-side twin of ``/api/budget`` + ``schema --inclusion
    minimal``: only the highest-value functions that fit ``budget`` are shown,
    as ``CompactSyntax`` lines (name|params|effects).  Dependency edges,
    contracts and view slices are deliberately **not** inlined -- they are
    hydrated on demand via the ``deps`` action (see ``tool_response``), which
    is the protocol equivalent of `schema --hydrate <fn>`.

    ``clean_descriptions=True`` keeps the anti-leak guarantee (no answer
    wording); in fact no descriptions at all are emitted, only objective
    fields, so the map cannot leak an answer through prose.
    """
    ir = build_ir()
    selection = select_within_budget(list(ir._functions.values()), budget)
    lines = [
        "[ailang minimal nav] source=app/services/phone_ai.py "
        f"(budget={budget}, ranked top-{len(selection.selected)}; "
        "use deps/query to hydrate on demand)"
    ]
    for item in selection.selected:
        lines.append(item.text)
    return "\n".join(lines)


def render_bare_list() -> str:
    """B2 组（隔离实验）用的裸函数名清单：与完整语义层**完全相同的符号集**，
    但去掉描述、effect、依赖、契约、视图——只剩名字。

    用途：区分"导航效应"（知道有哪些符号可查）与"语义机制效应"
    （契约/依赖/视图带来的额外信息）。B2−A = 导航效应；B−B2 = 语义机制效应。
    """
    names = [name for name, _p, _e, _d in _SIGNATURES]
    return "[ailang bare symbol list] symbols defined in app/services/phone_ai.py:\n" + "\n".join(names)


def _api_doc_neutral_desc() -> dict[str, str]:
    """答案结论性描述的脱敏映射（E2/E7 的异常类型/继承/429/配额结论）。

    这些词出现在 _SIGNATURES 的 desc 里，模型在 B 组答案中逐字引用它们
    （"语义层标注为 RateLimited 子类"），证明历史 E2/E7 满分来自描述泄漏。
    """
    return {
        "PhoneAiRateLimited": "网关侧异常类型",
        "CloudAiBudgetExhausted": "云端资源相关异常类型",
        "classify_channel": "频道分类公开入口",
        "make_key": "缓存键生成",
        "RATE_LIMIT_COOLDOWN_SEC": "时间相关常量",
        "ai_judgment_cache": "AI 判断结果存储资源",
    }


def render_api_doc() -> str:
    """B4 对照组（2026-12-20）：普通 API 文档——同等符号集 + 签名 + docstring 描述，
    但**刻意去掉语义层特有的信息**：effect 标注、calls: 依赖、contract[...] 三态、
    view[...] 任务切片。

    用途：区分"语义层特有信息"与"任何结构化上下文都行"。
    - B4 − B2 = 函数签名/描述带来的增量（普通文档价值）；
    - B − B4 = 语义层特有信息（effect/依赖/契约/视图）的净贡献。
    若 B4 ≈ B，则 ailang 相对普通 API 文档没有差异化证据；
    若 B4 < B，才证明语义层机制确实带来额外价值。
    """
    neutral = _api_doc_neutral_desc()
    lines = ["[project API doc] app/services/phone_ai.py — function signatures and descriptions"]
    for name, params, _effects, desc in _SIGNATURES:
        lines.append(f"{name}({', '.join(params)}) — {neutral.get(name, desc)}")
    return "\n".join(lines)
