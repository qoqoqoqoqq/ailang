"""探测账号实际可用（已开通）的模型。

与旧版不同：候选不再硬编码，而是从 Models API 动态读取全部模型，逐个发极短请求，
只打印开通状态。这样火山方舟上架/下架模型都不需要改脚本。

用法：
    .venv/bin/python experiments/probe_models.py            # 探测全部模型
    .venv/bin/python experiments/probe_models.py --limit 10 # 只探测前 N 个
    .venv/bin/python experiments/probe_models.py --stop-first  # 命中第一个可用即停止

不打印 key，不打印完整响应内容。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, _, v = line.partition("=")
    os.environ.setdefault(k.strip(), v.strip())

from openai import OpenAI  # noqa: E402

client = OpenAI(
    api_key=os.environ["ARK_API_KEY"],
    base_url=os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3"),
    timeout=30.0,
    max_retries=0,
)

# 优先探测：轻量/便宜的模型先测，方便快速找到可用且省钱的主力模型。
PREFERRED_PREFIXES = (
    "doubao-seed-2-1-lite",
    "doubao-seed-2-1-pro",
    "doubao-seed-2-2-turbo",
    "deepseek-v4-1-flash-economy",
    "deepseek-v4-1-flash",
    "glm-5-3-flash",
    "kimi-k3-1-pro",
)


def _preference_key(model_id: str) -> int:
    for i, prefix in enumerate(PREFERRED_PREFIXES):
        if model_id.startswith(prefix):
            return i
    return len(PREFERRED_PREFIXES)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="最多探测多少个模型（0=全部）")
    parser.add_argument("--stop-first", action="store_true", help="命中第一个可用模型即停止")
    args = parser.parse_args()

    try:
        models = client.models.list()
    except Exception as exc:
        print(f"[失败] 列出模型失败: {type(exc).__name__}: {str(exc)[:200]}")
        return 1

    ids = [m.id for m in models.data]
    ids.sort(key=lambda x: (_preference_key(x), x))
    if args.limit > 0:
        ids = ids[: args.limit]

    print(f"[信息] Models API 返回 {len(models.data)} 个模型，本次探测 {len(ids)} 个")
    usable: list[str] = []
    for model in ids:
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": "回：1"}],
                extra_body={"thinking": {"type": "disabled"}},
            )
            content = (resp.choices[0].message.content or "").strip()
            print(f"[可用] {model} -> {content!r}")
            usable.append(model)
            if args.stop_first:
                break
        except Exception as exc:
            msg = str(exc).lower()
            if "not activated" in msg or "not open" in msg:
                status = "NOT_ACTIVATED"
            elif "rate" in msg:
                status = "RATE_LIMITED"
            else:
                status = type(exc).__name__
            print(f"[不可用] {model} -> {status}")

    print(f"[汇总] 可用 {len(usable)} 个" + (f": {usable}" if usable else ""))
    return 0 if usable else 1


if __name__ == "__main__":
    sys.exit(main())
