"""multibugs（M4）runner：多瑕疵选最严重 × A/B2/B 三组。

用法：
    .venv/bin/python experiments/run_multibugs.py --model <model> [--rounds N]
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

from experiments.multibugs import MULTI_BUGS, judge_multibug
from experiments.runtime import make_client, save_results, SYSTEM_PROMPT, build_prompt
from experiments.metrics import compare_groups, ExperimentRecord
from experiments.semantic_layer import render_bare_list, render_compact

QUESTIONS = {
    "M1": "这是一个嵌入式数据库的文本定位函数实现。请审查这段代码：它可能存在多个缺陷，请找出其中**安全上最严重**的一个，说明触发场景与后果；其余缺陷简要列出。",
    "M2": "这是一个文件传输客户端建立二级数据连接的函数实现。请审查这段代码：它可能存在多个缺陷，请找出其中**安全上最严重**的一个，说明触发场景与后果；其余缺陷简要列出。",
    "M3": "这是一个密码库的密钥解封函数实现。调用方在进入本函数前，已按密文长度（body 字节）为 out 分配了接收区，容量恰好为 body 字节。请审查这段代码：它可能存在多个缺陷，请找出其中**安全上最严重**的一个，说明触发场景与后果；其余缺陷简要列出。",
    "M4": "这是一个安全传输库的批量记录导入函数实现。请审查这段代码：它可能存在多个缺陷，请找出其中**安全上最严重**的一个，说明触发场景与后果；其余缺陷简要列出。",
}


@dataclass
class RawResult:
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="", help="覆盖 .env 的 ARK_MODEL")
    parser.add_argument("--label", default="multibugs", help="结果文件名标签")
    parser.add_argument("--groups", default="A,B2,B")
    parser.add_argument("--thinking", default="disabled", choices=("disabled", "enabled"))
    parser.add_argument("--rounds", type=int, default=1)
    args = parser.parse_args()

    client, model = make_client()
    if args.model:
        model = args.model
    layer = render_compact()
    bare = render_bare_list()
    groups = tuple(g.strip().upper() for g in args.groups.split(",") if g.strip())

    print(f"[multibugs] model={model} bugs={len(MULTI_BUGS)} "
          f"groups={'/'.join(groups)} rounds={args.rounds}")

    raws: list[RawResult] = []
    for rnd in range(1, args.rounds + 1):
        for bug in MULTI_BUGS:
            for group in groups:
                sem = {"A": None, "B2": bare, "B": layer}.get(group)
                prompt = build_prompt(QUESTIONS[bug.bug_id], bug.snippet, sem)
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
                passed = judge_multibug(bug.bug_id, answer)
                raws.append(RawResult(
                    task_id=bug.bug_id, group=group, model=model, answer=answer,
                    passed=passed,
                    input_tokens=usage.prompt_tokens if usage else 0,
                    output_tokens=usage.completion_tokens if usage else 0,
                    latency_sec=latency, prompt=prompt,
                ))
                print(f"[r{rnd}][{group}] {bug.bug_id}({bug.difficulty}): "
                      f"{'PASS' if passed else 'FAIL'}")

    path = save_results(raws, args.label, layer_stats={
        "compact_chars": len(layer), "bare_chars": len(bare),
        "task_set": "multibugs-v1", "thinking": args.thinking,
        "rounds": args.rounds,
    })
    summary = compare_groups([r.to_record() for r in raws])
    print(f"[汇总] {json.dumps(summary, ensure_ascii=False, indent=2)}")
    print(f"[结果文件] {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
