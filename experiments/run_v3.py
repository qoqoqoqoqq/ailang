"""机制敏感型实验 runner（v3）：bug 变体辨析，三组 A/B2/B。

与 run_round.py 的差异：
- 每题的上下文 = 原版对应区段源码 + 变体片段（两组完全一致，唯一变量仍是语义层）；
- 任务集为 tasks_v3.json（V1-V6），变体定义在 variants.py；
- 判定用 runtime.judge 的 V1-V6 分支。

用法：
    .venv/bin/python experiments/run_v3.py --model doubao-seed-2-1-lite-260915 --label v3-lite
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments import variants as variants_mod
from experiments.metrics import compare_groups
from experiments.runtime import (
    make_client,
    run_one,
    save_results,
)
from experiments.semantic_layer import render_bare_list, render_compact, stats

# 变体题所需的原版对照区段（与 run_round.py 的 SNIPPET_RANGES 同口径）。
ORIGINAL_RANGES: dict[str, list[tuple[int, int]]] = {
    "V1": [(184, 199)],            # _fallback_or_raise 原版
    "V2": [(199, 235)],            # parse_decision 原版
    "V3": [(625, 643)],            # translate_text 开头原版（含空输入分支）
    "V4": [(461, 480)],            # classify_channel 缓存分支原版
    "V5": [(707, 744)],            # parse_quality 原版（含未知 label 分支）
    "V6": [(436, 455)],            # parse_channel_category confidence 原版
}

PHONE_AI = Path("/mnt/c/workspace/sample_app/app/services/phone_ai.py")
TASKS_PATH = Path(__file__).resolve().parent / "tasks_v3.json"


def load_original_snippets() -> dict[str, str]:
    lines = PHONE_AI.read_text(encoding="utf-8").splitlines()
    out: dict[str, str] = {}
    for task_id, ranges in ORIGINAL_RANGES.items():
        chunks = []
        for start, end in ranges:
            chunk = "\n".join(
                f"{i:4d} {lines[i - 1]}" for i in range(start, min(end, len(lines)) + 1)
            )
            chunks.append(f"--- phone_ai.py（原版）:{start}-{end} ---\n{chunk}")
        out[task_id] = "\n".join(chunks)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="", help="覆盖 .env 的 ARK_MODEL")
    parser.add_argument("--label", default="v3", help="结果文件名标签")
    args = parser.parse_args()

    client, model = make_client()
    if args.model:
        model = args.model
    tasks = json.loads(TASKS_PATH.read_text(encoding="utf-8"))["tasks"]
    originals = load_original_snippets()
    variants = variants_mod.VARIANTS
    missing = [t["id"] for t in tasks if t["id"] not in variants or t["id"] not in originals]
    if missing:
        raise RuntimeError(f"缺少变体或原版片段: {missing}")
    layer = render_compact()
    bare = render_bare_list()
    layer_stats = stats()

    print(f"[v3 实验] model={model} tasks={len(tasks)} groups=A/B2/B")
    print(f"[语义层] functions={layer_stats.function_count} contracts={layer_stats.contract_count} "
          f"obligations={layer_stats.obligation_count} chars={len(layer)} bare_chars={len(bare)}")

    results = []
    for task in tasks:
        task_id = task["id"]
        context = originals[task_id] + "\n\n" + variants[task_id]
        question = task["question"]
        for group in ("A", "B2", "B"):
            sem = {"A": None, "B2": bare, "B": layer}[group]
            raw = run_one(client, model, task_id, question, group, context, sem)
            results.append(raw)
            print(f"[{group}] {task_id}: {'PASS' if raw.passed else 'FAIL'} "
                  f"tokens={raw.input_tokens}+{raw.output_tokens} "
                  f"latency={raw.latency_sec:.1f}s")

    path = save_results(
        results, args.label,
        layer_stats={
            "function_count": layer_stats.function_count,
            "contract_count": layer_stats.contract_count,
            "obligation_count": layer_stats.obligation_count,
            "compact_chars": len(layer),
            "bare_chars": len(bare),
            "task_set": "v3-variants",
        },
    )
    summary = compare_groups([r.to_record() for r in results])
    print(f"\n[汇总] {json.dumps(summary, ensure_ascii=False, indent=2)}")
    print(f"[结果文件] {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
