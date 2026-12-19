"""M3 探索型任务（无片段）：不给源码，只给语义层/裸清单，问"实现 X 的机制在哪、是什么"。

与此前任务的差异：
- 之前所有任务都直接给相关源码片段（导航价值被片段抵消）；
- 本基准**不给任何源码**，模型必须凭语义索引/裸符号清单"盲定位"，
  回答函数名 + 机制描述。这是符号索引定位下唯一还没验证的正面价值。

判定：函数名精确匹配（结构化），机制描述用要点词表（宽松多路径）。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExploreTask:
    task_id: str
    question: str
    # 判定：必须出现的函数/符号名（全部），机制要点词组（每组至少命中一个词）
    must_symbols: tuple[str, ...]
    must_groups: tuple[tuple[str, ...], ...]


EXPLORE_TASKS: list[ExploreTask] = [
    ExploreTask(
        task_id="E1",
        question=(
            "项目里 AI 判断结果做了缓存。请回答：缓存键是用哪个函数生成的？"
            "缓存命中后返回前，解析步骤是否仍然执行？简要说明机制。"
        ),
        must_symbols=("make_key", "ai_judgment_cache"),
        must_groups=(
            ("缓存", "cache", "命中"),
            ("解析", "parse", "校验", "验证"),
        ),
    ),
    ExploreTask(
        task_id="E2",
        question=(
            "云端调用受小时配额限制。请回答：配额耗尽抛的是什么异常？它继承自哪个异常？"
            "本地失败转云端时，什么异常会阻止兜底？简要说明机制。"
        ),
        must_symbols=("CloudAiBudgetExhausted", "_fallback_or_raise"),
        must_groups=(
            ("配额", "budget", "小时"),
            ("429", "限流", "RateLimited"),
        ),
    ),
    ExploreTask(
        task_id="E3",
        question=(
            "翻译功能在把文本发给云端前做了清洗。请回答：清洗函数是哪个？"
            "翻译响应由哪个函数解析？输入长度受哪个常量限制？简要说明机制。"
        ),
        must_symbols=("_scrub", "_parse_translation"),
        must_groups=(
            ("清洗", "normalize", "scrub", "截断"),
            ("长度", "MAX_TRANSLATE_CHARS", "字符"),
        ),
    ),
    ExploreTask(
        task_id="E4",
        question=(
            "风险判定公开入口的完整调用链是什么？从入口到云端请求、再到解析，"
            "按顺序列出涉及的函数名。"
        ),
        must_symbols=("classify_risky", "build_prompt", "_fallback_or_raise", "parse_decision"),
        must_groups=(
            ("入口", "调用链", "顺序", "链路"),
        ),
    ),
    ExploreTask(
        task_id="E5",
        question=(
            "合规审核结果做了缓存。请回答：审核的缓存键由哪个函数、用哪些部分构成？"
            "（提示：键里有一个用来区分不同端点的 kind 标识。）简要说明机制。"
        ),
        must_symbols=("make_key", "build_prompt"),
        must_groups=(
            ("review", "审核"),
            ("缓存", "key", "键", "指纹"),
        ),
    ),
    ExploreTask(
        task_id="E6",
        question=(
            "低质检测把网关的二分类结果映射成质量建议。请回答：负责解析与映射的函数是哪个？"
            "「垃圾广告」标签对应哪个常量？简要说明机制。"
        ),
        must_symbols=("parse_quality", "_LABEL_LOW"),
        must_groups=(
            ("垃圾广告", "label", "标签"),
            ("映射", "score", "质量", "low_quality"),
        ),
    ),
    ExploreTask(
        task_id="E7",
        question=(
            "云端兜底调用在真正发 HTTP 请求之前有一个配额动作。请回答："
            "配额耗尽时抛的是什么异常？它继承自哪个异常？此时请求发出去了吗？简要说明机制。"
        ),
        must_symbols=("CloudAiBudgetExhausted",),
        must_groups=(
            ("配额", "budget", "claim", "小时"),
            ("RateLimited", "限流", "继承"),
            ("没发", "不发", "未发", "没有发出", "不会发出", "请求不会", "没有。", "跳过", "拦截"),
        ),
    ),
    ExploreTask(
        task_id="E8",
        question=(
            "频道主题分类的完整调用链是什么？从带缓存的公开入口、到实际发请求的函数、"
            "再到解析与兜底，按顺序列出涉及的函数名。"
        ),
        must_symbols=("classify_channel", "_classify_channel_uncached",
                      "parse_channel_category", "_fallback_or_raise"),
        must_groups=(
            ("入口", "调用链", "顺序", "链路"),
        ),
    ),
    ExploreTask(
        task_id="E9",
        question=(
            "频道分类的模型输出有严格校验。请回答：解析函数是哪个？"
            "合法类别受哪个常量集合约束？类别大小写是怎么处理的？简要说明机制。"
        ),
        must_symbols=("parse_channel_category", "_CHANNEL_CATEGORIES"),
        must_groups=(
            ("白名单", "类别", "常量"),
            ("upper", "大写", "转换"),
        ),
    ),
    ExploreTask(
        task_id="E10",
        question=(
            "合规审核缓存命中后返回之前，解析校验步骤是否仍然执行？"
            "由哪个函数执行校验？缓存内容损坏时会被怎么处理？简要说明机制。"
        ),
        must_symbols=("parse_decision", "classify_review"),
        must_groups=(
            ("缓存", "命中"),
            ("校验", "parse", "解析"),
            ("未命中", "重新", "丢弃", "忽略", "当未命中", "重新真调"),
        ),
    ),
]


def judge_explore(task_id: str, answer: str) -> tuple[bool, dict]:
    """结构化判定：符号名全命中 + 要点词组至少一组命中。"""
    checks: dict[str, bool] = {}
    task = next(t for t in EXPLORE_TASKS if t.task_id == task_id)
    low = answer.lower()
    checks["symbols"] = all(s.lower() in low for s in task.must_symbols)
    # 每个词组内任一命中即算该组通过；所有组通过才算机制命中。
    checks["mechanism"] = all(
        any(w.lower() in low for w in grp) for grp in task.must_groups
    )
    return all(checks.values()), checks
