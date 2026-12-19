"""真实 bug 基准 runner：只给修复前代码，三组 A/B2/B，判定用 realbugs.judge_realbug。

用法：
    .venv/bin/python experiments/run_realbugs.py --model <model> --label rb-lite
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.realbugs import REAL_BUGS, judge_realbug
from experiments.runtime import build_prompt, make_client, save_results
from experiments.metrics import compare_groups, ExperimentRecord
from experiments.semantic_layer import render_bare_list, render_compact, stats

import re
import time

QUESTIONS = {
    "R1": "这是一个开源 HTTP 库 Session 类的 rebuild_proxies 方法实现（修复某个安全公告之前的版本）。请审查这段代码：它存在什么安全缺陷？缺陷的触发场景是什么？会造成什么后果？",
    "R2": "这是一个 HTTP 重试策略类的实现（修复某个安全公告之前的版本）。请审查这段代码：它存在什么安全缺陷？触发场景是什么？会造成什么后果？",
    "R3": "这是一个 ORM 的 SQL 查询构造器内部实现（修复某个安全公告之前的版本）。请审查这段代码：它存在什么安全缺陷？触发场景是什么？会造成什么后果？",
    "R4": "这是一个图像库 GIF 格式解码器的 _seek 方法实现（修复某个安全公告之前的版本）。请审查这段代码：它存在什么资源类缺陷？触发场景是什么？会造成什么后果？",
    "R5": "这是一个 asyncio 子进程 transport 的实现（修复某个 bug 之前的版本）。请审查这段代码：它存在什么缺陷？触发场景是什么？会造成什么后果？",
}

# B3 组定向提示：只给"对照契约做缺失校验检查"的方法论指令，
# 不包含任何具体缺陷内容（不提 Cookie/凭据/SQL 等答案性词汇）。
B3_HINT = (
    "补充指令：请先读上面语义层中列出的契约（contract）与义务（obligation）条目，"
    "逐条思考：这段代码的调用方/下游依赖哪个约束？当前实现是否缺失了该约束对应的"
    "校验或剥离动作？特别检查：敏感信息在跨边界（重定向/转发/缓存/子组件）传递时"
    "是否缺少清理步骤；外部输入进入拼接/存储路径时是否缺少白名单校验。"
)


def run_one(client, model, bug_id, question, group, snippet, semantic_layer,
            extra_instruction: str = "", thinking: str = "disabled"):
    from experiments.runtime import SYSTEM_PROMPT
    prompt = build_prompt(question, snippet, semantic_layer)
    if extra_instruction:
        prompt = prompt + "\n" + extra_instruction
    started = time.monotonic()
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        temperature=0,
        extra_body={"thinking": {"type": thinking}},
    )
    latency = time.monotonic() - started
    answer = resp.choices[0].message.content or ""
    usage = resp.usage
    from dataclasses import dataclass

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

    passed = judge_realbug(bug_id, answer)
    return _Raw(
        task_id=bug_id, group=group, model=model, answer=answer, passed=passed,
        input_tokens=usage.prompt_tokens if usage else 0,
        output_tokens=usage.completion_tokens if usage else 0,
        latency_sec=latency, prompt=prompt,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="", help="覆盖 .env 的 ARK_MODEL")
    parser.add_argument("--label", default="realbugs", help="结果文件名标签")
    parser.add_argument("--groups", default="A,B2,B,B3", help="逗号分隔的实验组")
    parser.add_argument("--thinking", default="disabled", choices=("disabled", "enabled"),
                        help="thinking 开关（火山方舟 extra_body）")
    args = parser.parse_args()

    client, model = make_client()
    if args.model:
        model = args.model
    layer = render_compact()
    bare = render_bare_list()
    layer_stats = stats()

    print(f"[realbugs] model={model} bugs={len(REAL_BUGS)} groups=A/B2/B/B3")
    groups = tuple(g.strip().upper() for g in args.groups.split(",") if g.strip())
    print(f"[语义层] chars={len(layer)} bare_chars={len(bare)}")

    results = []
    for bug in REAL_BUGS:
        question = QUESTIONS[bug.bug_id]
        for group in groups:
            sem = {"A": None, "B2": bare, "B": layer, "B3": layer}[group]
            hint = B3_HINT if group == "B3" else ""
            raw = run_one(client, model, bug.bug_id, question, group, bug.snippet, sem,
                          extra_instruction=hint, thinking=args.thinking)
            results.append(raw)
            print(f"[{group}] {bug.bug_id}({bug.difficulty}): "
                  f"{'PASS' if raw.passed else 'FAIL'} "
                  f"tokens={raw.input_tokens}+{raw.output_tokens}")

    path = save_results(
        results, args.label,
        layer_stats={
            "compact_chars": len(layer), "bare_chars": len(bare),
            "task_set": "realbugs-v1",
            "thinking": args.thinking,
        },
    )
    summary = compare_groups([r.to_record() for r in results])
    print(f"\n[汇总] {json.dumps(summary, ensure_ascii=False, indent=2)}")

    # 按难度分档统计
    by_diff = {}
    for r in results:
        d = get_bug_diff(r.task_id)
        key = (r.group, d)
        by_diff.setdefault(key, [0, 0])
        by_diff[key][0] += 1 if r.passed else 0
        by_diff[key][1] += 1
    print("[分难度] " + json.dumps(
        {f"{g}/{d}": f"{p}/{n}" for (g, d), (p, n) in sorted(by_diff.items())},
        ensure_ascii=False))
    print(f"[结果文件] {path}")
    return 0


def get_bug_diff(bug_id: str) -> str:
    from experiments.realbugs import get_bug
    return get_bug(bug_id).difficulty


if __name__ == "__main__":
    sys.exit(main())
