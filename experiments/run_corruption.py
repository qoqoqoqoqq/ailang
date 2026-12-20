"""腐化闭环实验 runner：4 类腐化 × 2 变体 × 2 模型 × 2 轮。

用法（WSL）：
    cd /mnt/c/wwwroot && .venv/bin/python experiments/run_corruption.py \
        --models ds-261214,glm-5-4-261123 --rounds 2

只写 experiments/results/*corruption*.json；不碰宿主源码与 src/ailang。
单模型/单轮可用 --models/--rounds 控制；API 失败记录为 ERROR 行，不中断。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.corruption import (  # noqa: E402
    build_corruption_prompt,
    generate_cases,
    judge_corruption,
    machine_detect,
    summarize_detections,
    summarize_judgements,
)
from experiments.runtime import (  # noqa: E402
    RESULTS_DIR,
    SYSTEM_PROMPT,
    make_client,
)


@dataclass
class CorruptionResult:
    case_id: str
    kind: str
    model: str
    round: int
    answer: str
    found: bool
    fix_quality: bool
    located: list[str]
    input_tokens: int
    output_tokens: int
    latency_sec: float
    prompt: str
    error: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id, "kind": self.kind, "model": self.model,
            "round": self.round, "answer": self.answer, "found": self.found,
            "fix_quality": self.fix_quality, "located": self.located,
            "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
            "latency_sec": round(self.latency_sec, 3), "prompt": self.prompt,
            "error": self.error,
        }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--models", default="ds-261214,glm-5-4-261123")
    p.add_argument("--rounds", type=int, default=2)
    p.add_argument("--variants", type=int, default=2)
    args = p.parse_args()

    cases = generate_cases(variants=args.variants)
    detections = [machine_detect(c) for c in cases]
    machine_summary = summarize_detections(detections)
    print("[machine]", json.dumps(machine_summary, ensure_ascii=False))

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    client, env_model = make_client()
    rows: list[CorruptionResult] = []
    for model in models:
        for rnd in range(1, args.rounds + 1):
            for c in cases:
                prompt = build_corruption_prompt(c)
                started = time.monotonic()
                answer, err, usage = "", "", None
                try:
                    resp = client.chat.completions.create(
                        model=model,
                        messages=[
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0,
                        extra_body={"thinking": {"type": "disabled"}},
                    )
                    answer = resp.choices[0].message.content or ""
                    usage = resp.usage
                except Exception as e:  # 额度/网络问题：记录ERROR继续
                    err = f"{type(e).__name__}: {str(e)[:200]}"
                latency = time.monotonic() - started
                j = judge_corruption(c, answer)
                rows.append(CorruptionResult(
                    case_id=c.case_id, kind=c.kind.value, model=model, round=rnd,
                    answer=answer, found=j.found, fix_quality=j.fix_quality,
                    located=list(j.located), error=err, prompt=prompt,
                    input_tokens=usage.prompt_tokens if usage else 0,
                    output_tokens=usage.completion_tokens if usage else 0,
                    latency_sec=latency,
                ))
                print(f"[{model}][r{rnd}] {c.case_id}: "
                      f"{'FOUND' if j.found else 'MISS'} "
                      f"{'FIX' if j.fix_quality else '-'}"
                      f"{' ERROR=' + err[:60] if err else ''}", flush=True)

    # 按 case 聚合模型发现率（多轮取多数）
    agg: dict[str, dict[str, Any]] = {}
    for c in cases:
        subset = [r for r in rows if r.case_id == c.case_id]
        agg[c.case_id] = {
            "kind": c.kind.value,
            "model_found": {
                m: sum(1 for r in subset if r.model == m and r.found)
                for m in models
            },
            "model_fix": {
                m: sum(1 for r in subset if r.model == m and r.fix_quality)
                for m in models
            },
            "total_per_model": args.rounds,
        }

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / f"{stamp}-corruption.json"
    payload = {
        "label": "corruption",
        "created_utc": stamp,
        "models": models,
        "rounds": args.rounds,
        "variants": args.variants,
        "machine_detections": [d.to_dict() for d in detections],
        "machine_summary": machine_summary,
        "model_aggregate": agg,
        "model_results": [r.to_dict() for r in rows],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[结果文件] {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
