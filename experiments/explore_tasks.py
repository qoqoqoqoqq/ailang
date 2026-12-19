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
