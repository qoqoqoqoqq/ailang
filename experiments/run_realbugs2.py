"""realbugs2 runner：混淆重建漏洞 × A/B2/B/B3 四组。

用法：
    .venv/bin/python experiments/run_realbugs2.py --model <model> [--groups A,B2,B,B3]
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

from experiments.run_realbugs import B3_HINT  # 复用定向提示（方法论，不含答案词）
from experiments.realbugs2 import OBF_BUGS, judge_realbug2
from experiments.runtime import make_client, save_results, SYSTEM_PROMPT, build_prompt
from experiments.metrics import compare_groups, ExperimentRecord
from experiments.semantic_layer import render_bare_list, render_compact

QUESTIONS = {
    "N1": "这是一个文件传输客户端建立二级数据连接的函数实现。请审查这段代码：它存在什么安全缺陷？触发场景是什么？会造成什么后果？",
    "N2": "这是一个协议升级（明文→加密）协商的客户端实现。请审查这段代码：它存在什么安全缺陷？触发场景是什么？会造成什么后果？",
    "N3": "这是一个安全协议库的扩展数据处理函数实现。请审查这段代码：它存在什么安全缺陷？触发场景是什么？会造成什么后果？",
    "N4": "这是一个嵌入式数据库的子串定位函数实现。请审查这段代码：它存在什么缺陷？触发场景是什么？会造成什么后果？",
    "N5": "这是一个密码库的信封解密函数实现。请审查这段代码：它存在什么安全缺陷？触发场景是什么？会造成什么后果？",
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
    parser.add_argument("--label", default="realbugs2", help="结果文件名标签")
    parser.add_argument("--groups", default="A,B2,B,B3")
    parser.add_argument("--thinking", default="disabled", choices=("disabled", "enabled"))
    args = parser.parse_args()

    client, model = make_client()
    if args.model:
        model = args.model
    layer = render_compact()
    bare = render_bare_list()
    groups = tuple(g.strip().upper() for g in args.groups.split(",") if g.strip())

    print(f"[realbugs2] model={model} bugs={len(OBF_BUGS)} groups={'/'.join(groups)}")

    raws: list[RawResult] = []
    for bug in OBF_BUGS:
        for group in groups:
            sem = {"A": None, "B2": bare, "B": layer, "B3": layer}.get(group)
            hint = B3_HINT if group == "B3" else ""
            prompt = build_prompt(QUESTIONS[bug.bug_id], bug.snippet, sem)
            if hint:
                prompt += "\n" + hint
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
            passed = judge_realbug2(bug.bug_id, answer)
            raws.append(RawResult(
                task_id=bug.bug_id, group=group, model=model, answer=answer,
                passed=passed,
                input_tokens=usage.prompt_tokens if usage else 0,
                output_tokens=usage.completion_tokens if usage else 0,
                latency_sec=latency, prompt=prompt,
            ))
            print(f"[{group}] {bug.bug_id}({bug.difficulty}): "
                  f"{'PASS' if passed else 'FAIL'}")

    path = save_results(raws, args.label, layer_stats={
        "compact_chars": len(layer), "bare_chars": len(bare),
        "task_set": "realbugs2-v1", "thinking": args.thinking,
    })
    summary = compare_groups([r.to_record() for r in raws])
    print(f"[汇总] {json.dumps(summary, ensure_ascii=False, indent=2)}")
    print(f"[结果文件] {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
