"""「快」维度：多轮 agent 探索实验。

模型每轮输出一个 JSON 动作，runner 按动作返回信息；对比多组达到正确答案
所需轮次/token：
  A   （无上下文）
  B2  （裸符号清单）
  BC  （反泄漏语义层，旧的全量 render_compact —— token +46% 根因）
  BC2 （默认 minimal + 预算 top-N + 按需 hydrate，本轮新增的纪律版）

协议：
  {"action":"query","target":"<符号名>"}  → 返回该符号的源码片段（真实 phone_ai.py）
  {"action":"deps","target":"<符号名>"}   → 返回该符号的直接依赖（仅 B/BC/BC2 组有数据）
  {"action":"answer","text":"<最终答案>"} → 结束，用 judge_explore 判定

每轮都把历史交互回传给模型；轮次上限 MAX_ROUNDS，超时判 FAIL。
BC 用 render_compact(clean_descriptions=True)（已验证无描述泄漏）；
BC2 用 render_budget_nav(NAV_BUDGET)，即 skill 的 budget/schema 纪律在实验侧的等价：
只给预算内 ranked 的 minimal 导航，依赖边通过 deps 动作按需 hydrate，不内联。

用法：
    .venv/bin/python experiments/run_speed.py --model glm-5-4-261123 \
        --label speed-budget-glm --groups B2,BC,BC2 --tasks 5
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.explore_tasks import EXPLORE_TASKS, judge_explore
from experiments.runtime import make_client, SYSTEM_PROMPT
from experiments.semantic_layer import (
    render_api_doc, render_bare_list, render_compact, render_budget_nav,
    _DEPENDENCIES, _SIGNATURES,
)
from datetime import datetime, timezone

MAX_ROUNDS = 6
# The original path was renamed during redaction; autodetect the real sample
# source so the experiment stays reproducible across workspaces.  Override
# with AILANG_SPEED_SOURCE if it lives elsewhere.
_PHONE_AI_CANDIDATES = (
    Path("/mnt/c/workspace/sample_app/app/services/phone_ai.py"),
    Path("/mnt/c/gotmp/tg-search/app/services/phone_ai.py"),
    Path("/mnt/c/gotmp/_tgprod-src/app/services/phone_ai.py"),
)


def _resolve_phone_ai() -> Path:
    override = os.environ.get("AILANG_SPEED_SOURCE")
    if override:
        return Path(override)
    for candidate in _PHONE_AI_CANDIDATES:
        if candidate.exists():
            return candidate
    return _PHONE_AI_CANDIDATES[0]


PHONE_AI = _resolve_phone_ai()
# Default context budget for the "BC2" budgeted-navigation group.  The map is
# only the first-turn navigation cost; the whole multi-turn run must stay
# below the experiment's target (≤2500 total tokens per task).
NAV_BUDGET = 400


def _fallback_source_index() -> dict[str, list[str]]:
    """Offline, leakage-free source index used when the original sample_app
    file is unavailable (post-redaction workspaces).

    Real excerpts come from `experiments.corruption.BASE_SNIPPETS` (the same
    source the other experiments use); remaining symbols get a neutral
    signature line only.  Every group (A/B2/BC/BC2) shares this index, so the
    context strategy remains the only variable under test.
    """
    from experiments.corruption import BASE_SNIPPETS

    index: dict[str, list[str]] = {}
    for name, snippet in BASE_SNIPPETS.items():
        index[name] = snippet.rstrip().splitlines()
    for name, params, effects, _desc in _SIGNATURES:
        if name in index:
            continue
        index[name] = [
            f"def {name}({', '.join(params)}):  # effects: {', '.join(effects)}",
            "    ...  # body omitted in this offline index",
        ]
    return index

# 不泄露答案的追问指令（要求 JSON，格式错时重问一次）
ACTION_SYSTEM = SYSTEM_PROMPT + """
你正在探索一个代码库来回答问题。每一轮只输出一个 JSON 对象，不要输出其他文字：
- 查询源码：{"action":"query","target":"<函数名>"}
- 查询依赖：{"action":"deps","target":"<函数名>"}
- 给出最终答案：{"action":"answer","text":"<你的完整答案>"}
探索时优先查询最相关的符号。准备好后输出 answer。
"""

_JSON_RE = re.compile(r"\{[^{}]*\}", re.DOTALL)


def parse_action(text: str) -> dict[str, str] | None:
    """从模型输出里解析动作 JSON；容错 markdown 代码块/前后文字。只接受已知 action。"""
    if not text:
        return None
    for m in _JSON_RE.finditer(text):
        try:
            obj = json.loads(m.group(0))
        except (ValueError, TypeError):
            continue
        if not isinstance(obj, dict):
            continue
        action = str(obj.get("action", "")).strip().lower()
        target = str(obj.get("target", "")).strip()
        answer = str(obj.get("text", "")).strip()
        if action in ("query", "deps") and target:
            return {"action": action, "target": target}
        if action == "answer" and answer:
            return {"action": "answer", "text": answer}
    return None


def load_source_index() -> dict[str, list[str]]:
    """把 phone_ai.py 切成 {符号名: [源码行]} 的索引（正则匹配 def/class/常量）。

    文件不存在时（脱敏后工作区）回退到内联片段索引，保证实验可复现。
    """
    if not PHONE_AI.exists():
        return _fallback_source_index()
    index: dict[str, list[str]] = {}
    # make_key lives in the sibling cache module; the original experiment
    # indexed it too, so include it to keep the symbol set identical.
    extra_sources = [PHONE_AI]
    cache_module = PHONE_AI.with_name("ai_judgment_cache.py")
    if cache_module.exists():
        extra_sources.append(cache_module)
    for source_file in extra_sources:
        lines = source_file.read_text(encoding="utf-8").splitlines()
        _index_lines(lines, index)
    return {k: v[:40] for k, v in index.items()}


def _index_lines(lines: list[str], index: dict[str, list[str]]) -> None:
    current: str | None = None
    for i, line in enumerate(lines):
        m = re.match(r"^(?:async\s+def|def|class)\s+([A-Za-z_]\w*)", line)
        if m:
            current = m.group(1)
            index[current] = [f"{i + 1:4d} {line}"]
        elif re.match(r"^[A-Z_][A-Z0-9_]*\s*=", line):
            m2 = re.match(r"^([A-Z_][A-Z0-9_]*)\s*=", line)
            current = m2.group(1) if m2 else None
            index[current] = [f"{i + 1:4d} {line}"]
        elif current is not None:
            index[current].append(f"{i + 1:4d} {line}")
    # 截断在 load_source_index 里统一做（每段最多 40 行）


def tool_response(action: dict[str, str], source: dict[str, list[str]],
                  group: str) -> str:
    target = action["target"]
    if action["action"] == "query":
        lines = source.get(target)
        if lines:
            return f"[源码 {target}]\n" + "\n".join(lines)
        return f"[未找到符号 {target}]"
    if action["action"] == "deps":
        if group == "A":
            return "[依赖查询不可用：本组无语义层]"
        deps = _DEPENDENCIES.get(target)
        if deps:
            return f"[{target} 的直接依赖] " + ", ".join(deps)
        return f"[{target} 无依赖记录]"
    return ""


def group_context(group: str) -> str:
    if group == "B2":
        return "项目符号清单（可用 query/deps 查询）：\n" + render_bare_list()
    if group == "BC":
        return "项目语义层（可用 query/deps 查询）：\n" + render_compact(clean_descriptions=True)
    if group == "B4":
        return "项目 API 文档（可用 query/deps 查询）：\n" + render_api_doc()
    if group == "BC2":
        # The skill's default discipline: minimal ranked map within a token
        # budget.  Dependencies/contracts/views are hydrated on demand via the
        # `deps` action instead of being inlined in every round.
        return "项目极简导航图（预算 top-N，按需用 deps/query 展开）：\n" + render_budget_nav(NAV_BUDGET)
    return ""


def estimate_context_tokens(system: str, first_user: str) -> int:
    """Deterministic estimate (chars // 4) of the first-turn injected context.

    This is the quantity the budget discipline controls and the one that is
    capped at 2500 tokens; unlike multi-turn totals it does not depend on model
    exploration choices.
    """
    return (len(system) + len(first_user)) // 4


def run_one_task(client: Any, model: str, task: Any, group: str,
                 source: dict[str, list[str]], *, max_rounds: int = MAX_ROUNDS) -> dict[str, Any]:
    """跑一个 (任务, 组) 的多轮探索，返回轮次/token/成功/答案。"""
    ctx = group_context(group)
    user_first = (
        f"问题：{task.question}\n\n{ctx}\n\n"
        "你现在可以开始探索。每轮只输出一个 JSON 动作。"
    )
    # Deterministic context-budget metric: the injected first-turn context
    # (system + navigation map + question), estimated at 4 chars/token.  This
    # is the quantity the "default minimal + budget top-N + hydrate on demand"
    # discipline actually controls; multi-turn totals also depend on how many
    # rounds the model chooses to explore.
    context_tokens = estimate_context_tokens(ACTION_SYSTEM, user_first)
    messages: list[dict[str, str]] = [
        {"role": "system", "content": ACTION_SYSTEM},
        {"role": "user", "content": user_first},
    ]
    input_tokens = output_tokens = 0
    rounds = 0
    final_answer = ""
    passed = False
    for rnd in range(1, max_rounds + 1):
        rounds = rnd
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0,
            extra_body={"thinking": {"type": "disabled"}},
        )
        usage = resp.usage
        input_tokens += usage.prompt_tokens if usage else 0
        output_tokens += usage.completion_tokens if usage else 0
        text = resp.choices[0].message.content or ""
        action = parse_action(text)
        if action is None:
            # 格式错误：重问一次（计入轮次）
            messages.append({"role": "assistant", "content": text})
            messages.append({"role": "user", "content": "格式错误。请只输出一个 JSON 动作对象。"})
            continue
        if action["action"] == "answer":
            final_answer = action["text"]
            passed, _checks = judge_explore(task.task_id, final_answer)
            break
        messages.append({"role": "assistant", "content": text})
        messages.append({"role": "user", "content": tool_response(action, source, group)})
    return {
        "task_id": task.task_id, "group": group, "model": model,
        "passed": passed, "rounds": rounds,
        "context_tokens": context_tokens,
        "input_tokens": input_tokens, "output_tokens": output_tokens,
        "answer": final_answer,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--label", default="speed")
    parser.add_argument("--groups", default="A,B2,BC")
    parser.add_argument("--tasks", type=int, default=5, help="题数（10 题全量用 10）")
    parser.add_argument("--rounds", type=int, default=MAX_ROUNDS)
    args = parser.parse_args()

    client, model = make_client()
    if args.model:
        model = args.model
    groups = tuple(g.strip().upper() for g in args.groups.split(",") if g.strip())
    source = load_source_index()
    tasks = EXPLORE_TASKS[: args.tasks]
    print(f"[speed] model={model} tasks={len(tasks)} groups={'/'.join(groups)} "
          f"max_rounds={args.rounds} source_symbols={len(source)}")

    results: list[dict[str, Any]] = []
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = _ROOT / "experiments" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{stamp}-{args.label}.json"

    def _save() -> None:
        path.write_text(json.dumps({
            "label": args.label, "created_utc": stamp,
            "layer_stats": {
                "task_set": "explore-speed", "groups": list(groups),
                "max_rounds": args.rounds, "tasks": len(tasks), "model": model,
                "note": (
                    "BC=render_compact(clean_descriptions=True), no description leak; "
                    f"BC2=render_budget_nav(budget={NAV_BUDGET}), minimal ranked map + on-demand deps hydrate"
                ),
            },
            "results": results,
        }, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        for task in tasks:
            for group in groups:
                started = time.monotonic()
                rec = run_one_task(client, model, task, group, source, max_rounds=args.rounds)
                rec["latency_sec"] = round(time.monotonic() - started, 3)
                results.append(rec)
                print(f"[{group}] {task.task_id}: "
                      f"{'PASS' if rec['passed'] else 'FAIL'} rounds={rec['rounds']} "
                      f"ctx≈{rec['context_tokens']} tok={rec['input_tokens']}+{rec['output_tokens']}",
                      flush=True)
                _save()
    finally:
        if results:
            _save()
            print(f"[结果文件] {path}")
    for group in groups:
        rs = [r for r in results if r["group"] == group]
        if not rs:
            continue
        ok = sum(1 for r in rs if r["passed"])
        avg_rounds = sum(r["rounds"] for r in rs) / len(rs)
        avg_tok = sum(r["input_tokens"] + r["output_tokens"] for r in rs) / len(rs)
        avg_ctx = sum(r["context_tokens"] for r in rs) / len(rs)
        print(f"[汇总 {group}] 成功 {ok}/{len(rs)} 平均轮次 {avg_rounds:.1f} "
              f"平均首轮语境≈{avg_ctx:.0f} 平均 token {avg_tok:.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
