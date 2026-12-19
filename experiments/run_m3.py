import argparse
import json
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.multibugs import get_multibug, judge_multibug
from experiments.runtime import make_client, save_results, SYSTEM_PROMPT, build_prompt
from experiments.metrics import compare_groups, ExperimentRecord
from experiments.semantic_layer import render_bare_list, render_compact
from experiments.run_multibugs import QUESTIONS, RawResult


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--label", default="m3fix")
    parser.add_argument("--groups", default="A,B2,B")
    parser.add_argument("--thinking", default="disabled", choices=("disabled", "enabled"))
    parser.add_argument("--rounds", type=int, default=2)
    args = parser.parse_args()

    client, _ = make_client()
    model = args.model
    layer = render_compact()
    bare = render_bare_list()
    groups = tuple(g.strip().upper() for g in args.groups.split(",") if g.strip())
    bug = get_multibug("M3")

    print(f"[m3fix] model={model} groups={'/'.join(groups)} rounds={args.rounds}")

    raws: list[RawResult] = []
    for rnd in range(1, args.rounds + 1):
        for group in groups:
            sem = {"A": None, "B2": bare, "B": layer}.get(group)
            prompt = build_prompt(QUESTIONS["M3"], bug.snippet, sem)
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
            passed = judge_multibug("M3", answer)
            raws.append(RawResult(
                task_id="M3", group=group, model=model, answer=answer,
                passed=passed,
                input_tokens=usage.prompt_tokens if usage else 0,
                output_tokens=usage.completion_tokens if usage else 0,
                latency_sec=latency, prompt=prompt,
            ))
            print(f"[r{rnd}][{group}] M3: {'PASS' if passed else 'FAIL'}")

    path = save_results(raws, args.label, layer_stats={
        "compact_chars": len(layer), "bare_chars": len(bare),
        "task_set": "multibugs-v2-m3-disambiguated", "thinking": args.thinking,
        "rounds": args.rounds, "model": model,
    })
    summary = compare_groups([r.to_record() for r in raws])
    print(f"[汇总] {json.dumps(summary, ensure_ascii=False, indent=2)}")
    print(f"[结果文件] {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
