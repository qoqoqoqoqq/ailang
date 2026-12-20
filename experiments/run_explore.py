"""M3 探索任务 runner：不给源码片段，A=裸提示 / B2=裸符号清单 / B=完整语义层。

build_prompt 在 semantic_layer=None 时也会拼 prompt 头，这里自定义轻量拼装：
A 组只有问题（"请在 sample_app 项目中定位并回答"），B2/B 组附加索引文本。

用法：
    .venv/bin/python experiments/run_explore.py --model <model> [--label explore]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.explore_tasks import EXPLORE_TASKS, judge_explore
from experiments.semantic_layer import (
    render_api_doc, render_bare_list, render_compact,
)


def main() -> int:
    from experiments.runtime import make_client, SYSTEM_PROMPT, RESULTS_DIR
    from experiments.metrics import compare_groups, ExperimentRecord

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="", help="覆盖 .env 的 ARK_MODEL")
    parser.add_argument("--label", default="explore", help="结果文件名标签")
    parser.add_argument("--thinking", default="disabled", choices=("disabled", "enabled"))
    parser.add_argument("--rounds", type=int, default=1, help="重复轮数（轮与轮回答可区分）")
    parser.add_argument("--groups", default="A,B2,B",
                        help="实验组，逗号分隔：A/B2/B/B4/BC（B4=普通 API 文档对照，"
                             "BC=反泄漏语义层）")
    args = parser.parse_args()

    client, model = make_client()
    if args.model:
        model = args.model

    layer = render_compact()
    layer_clean = render_compact(clean_descriptions=True)
    bare = render_bare_list()
    apidoc = render_api_doc()
    groups = tuple(g.strip().upper() for g in args.groups.split(",") if g.strip())
    print(f"[explore] model={model} tasks={len(EXPLORE_TASKS)} rounds={args.rounds} "
          f"groups={'/'.join(groups)}")

    @dataclass
    class _Raw:
        task_id: str
        group: str
        model: str
        answer: str
        passed: bool
        input_tokens: int
        output_tokens: int
        latency_sec: float
        prompt: str

        def to_record(self):
            return ExperimentRecord(
                self.task_id, self.group, self.passed, located=set(),
                input_tokens=self.input_tokens, output_tokens=self.output_tokens,
                expected=set(), model=self.model)

        def to_dict(self):
            return {
                "task_id": self.task_id, "group": self.group, "model": self.model,
                "passed": self.passed, "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens, "latency_sec": round(self.latency_sec, 3),
                "answer": self.answer, "prompt": self.prompt,
            }

    results: list[_Raw] = []
    for rnd in range(1, args.rounds + 1):
        for task in EXPLORE_TASKS:
            for group in groups:
                prefix = {
                    "A": "项目：sample_app（Telegram 搜索引擎，Python）。以下问题需要你凭对该类项目的常识推理定位；你无法看到源码，请给出最可能的答案并说明推理。",
                    "B2": "项目：sample_app（Telegram 搜索引擎，Python）。该项目符号索引：\n" + bare,
                    "B": "项目：sample_app（Telegram 搜索引擎，Python）。该项目语义层：\n" + layer,
                    "B4": "项目：sample_app（Telegram 搜索引擎，Python）。该项目 API 文档（函数签名与描述）：\n" + apidoc,
                    "BC": "项目：sample_app（Telegram 搜索引擎，Python）。该项目语义层：\n" + layer_clean,
                }[group]
                prompt = f"{prefix}\n\n问题：{task.question}"
                started = time.monotonic()
                try:
                    resp = client.chat.completions.create(
                        model=model,
                        messages=[
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0,
                        extra_body={"thinking": {"type": args.thinking}},
                    )
                    answer = resp.choices[0].message.content or ""
                    usage = resp.usage
                except Exception as e:
                    answer = f"[API ERROR] {e!r}"
                    usage = None
                latency = time.monotonic() - started
                passed, checks = judge_explore(task.task_id, answer)
                results.append(_Raw(
                    task_id=task.task_id, group=group, model=model, answer=answer,
                    passed=passed,
                    input_tokens=usage.prompt_tokens if usage else 0,
                    output_tokens=usage.completion_tokens if usage else 0,
                    latency_sec=latency, prompt=prompt,
                ))
                print(f"[r{rnd}][{group}] {task.task_id}: "
                      f"{'PASS' if passed else 'FAIL'} {checks}")

    from experiments.runtime import save_results
    path = save_results(results, args.label, layer_stats={
        "compact_chars": len(layer), "bare_chars": len(bare),
        "apidoc_chars": len(apidoc), "layer_clean_chars": len(layer_clean),
        "groups": list(groups),
        "task_set": "explore-v1", "thinking": args.thinking,
        "rounds": args.rounds,
    })
    summary = compare_groups([r.to_record() for r in results])
    print(f"[汇总] {json.dumps(summary, ensure_ascii=False, indent=2)}")
    print(f"[结果文件] {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
