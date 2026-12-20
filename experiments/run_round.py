"""第一轮 A/B 实验：固定模型、成对任务、A=无语义层 / B=有语义层。

用法：
    .venv/bin/python experiments/run_round.py --model doubao-seed-2-1-lite-260915

安全：只读 .env；结果落盘到 experiments/results/，不含 key。
方法学：每个任务在 A/B 两组各跑一次，同一 model、同一 system prompt，
唯一变量 = 是否附带 ailang 语义层。源码片段两组完全相同。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 直接运行脚本时保证项目根在 sys.path（pytest 下由 pyproject 的 pythonpath 提供）。
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.metrics import compare_groups
from experiments.runtime import (
    make_client,
    run_one,
    save_results,
)
from experiments.semantic_layer import render_bare_list, render_compact, stats

ROOT = Path(__file__).resolve().parent.parent
TASKS_PATH = Path(__file__).resolve().parent / "tasks_v2.json"
PHONE_AI = Path("/mnt/c/workspace/sample_app/app/services/phone_ai.py")

# 两组共用的源码片段：任务相关函数的完整实现（不含文档顶部的"兜底铁律"摘要，
# 因为那是 sample_app 自己的说明文档，会不公平地让 A 组也拿到答案）。
# 这里按任务注入对应函数的源码；A/B 完全一致。
SNIPPET_RANGES = {
    "T1": [(107, 198)],            # _cloud_configured / _call_cloud / _fallback_or_raise
    "T2": [(66, 67), (199, 235)],  # _DECISIONS / RiskyDecision / parse_decision
    "T3": [(572, 640)],            # scrub / translate_prompt / _parse_translation / translate_text（含空文本抛错分支）
    "T4": [(405, 480)],            # 分类常量 / parse_channel_category / classify_channel
    "T5": [(251, 320), (320, 345), (457, 481), (595, 625), (755, 790)],
    "T6": [(69, 104)],             # 异常类层级
    "T7": [(320, 344), (457, 472)],  # classify_review / classify_channel 缓存键
    "T8": [(695, 745)],            # _LABEL / QualityDecision / parse_quality
    "T9": [(236, 249)],            # build_prompt
    "T10": [(546, 570)],           # TRANSLATE_TARGET 理由注释 / MAX_TRANSLATE_CHARS
    "T11": [(251, 260), (345, 365)],  # classify_risky / _classify_review_uncached 文本构造
    "T12": [(405, 455)],           # _CHANNEL_CATEGORIES / parse_channel_category
    "T13": [(625, 640)],           # translate_text 请求体构造
    "T14": [(707, 744)],           # parse_quality 映射
    "T15": [(251, 320), (481, 550), (595, 690)],  # 三个函数的超时处理
}


def load_source_snippets() -> dict[str, str]:
    lines = PHONE_AI.read_text(encoding="utf-8").splitlines()
    out: dict[str, str] = {}
    for task_id, ranges in SNIPPET_RANGES.items():
        chunks = []
        for start, end in ranges:
            chunk = "\n".join(
                f"{i:4d} {lines[i - 1]}" for i in range(start, min(end, len(lines)) + 1)
            )
            chunks.append(f"--- phone_ai.py:{start}-{end} ---\n{chunk}")
        out[task_id] = "\n".join(chunks)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="", help="覆盖 .env 的 ARK_MODEL")
    parser.add_argument("--label", default="round1", help="结果文件名标签")
    args = parser.parse_args()

    client, model = make_client()
    if args.model:
        model = args.model
    tasks = json.loads(TASKS_PATH.read_text(encoding="utf-8"))["tasks"]
    snippets = load_source_snippets()
    layer = render_compact()
    bare = render_bare_list()
    layer_stats = stats()

    print(f"[实验] model={model} tasks={len(tasks)} groups=A/B2/B")
    print(f"[语义层] functions={layer_stats.function_count} deps={layer_stats.dependency_count} "
          f"contracts={layer_stats.contract_count} obligations={layer_stats.obligation_count} "
          f"chars={len(layer)} bare_chars={len(bare)}")

    results = []
    for task in tasks:
        task_id = task["id"]
        question = task["question"]
        snippet = snippets[task_id]
        for group in ("A", "B2", "B"):
            sem = {"A": None, "B2": bare, "B": layer}[group]
            raw = run_one(client, model, task_id, question, group, snippet, sem)
            results.append(raw)
            print(f"[{group}] {task_id}: {'PASS' if raw.passed else 'FAIL'} "
                  f"tokens={raw.input_tokens}+{raw.output_tokens} "
                  f"latency={raw.latency_sec:.1f}s")

    path = save_results(
        results, args.label,
        layer_stats={
            "function_count": layer_stats.function_count,
            "dependency_count": layer_stats.dependency_count,
            "contract_count": layer_stats.contract_count,
            "obligation_count": layer_stats.obligation_count,
            "compact_chars": len(layer),
            "bare_chars": len(bare),
        },
    )
    summary = compare_groups([r.to_record() for r in results])
    print(f"\n[汇总] {json.dumps(summary, ensure_ascii=False, indent=2)}")
    print(f"[结果文件] {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
