"""豆包 API 最小冒烟测试：只打印成功/失败与脱敏信息，绝不打印 key。

用法：
    .venv/bin/python experiments/smoke_ark.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# 从项目根目录的 .env 读取配置（不打印值）
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, _, value = line.partition("=")
    os.environ.setdefault(key.strip(), value.strip())

from openai import OpenAI  # noqa: E402

api_key = os.environ.get("ARK_API_KEY", "")
base_url = os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
model = os.environ.get("ARK_MODEL", "").strip()

print(f"[配置] base_url={base_url}")
print(f"[配置] api_key={'(已设置, 长度%d)' % len(api_key) if api_key else '(未设置)'}")
print(f"[配置] model={model or '(未设置)'}")

if not api_key:
    print("[失败] ARK_API_KEY 未设置")
    sys.exit(1)

client = OpenAI(api_key=api_key, base_url=base_url, timeout=60.0, max_retries=1)

# 没指定模型时，先用 Models API 列出可用模型，帮用户确认该填哪个 ARK_MODEL
if not model:
    try:
        models = client.models.list()
        ids = [m.id for m in models.data]
        print(f"[信息] 可用模型（前 20 个）: {ids[:20]}")
        print("[提示] 请把其中一个填进 .env 的 ARK_MODEL= 后重试")
        sys.exit(0)
    except Exception as exc:  # 脱敏：只打印类型
        print(f"[失败] 列出模型失败: {type(exc).__name__}: {str(exc)[:200]}")
        sys.exit(1)

try:
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "你是简洁的中文助手。"},
            {"role": "user", "content": "只回复两个字：收到"},
        ],
        extra_body={"thinking": {"type": "disabled"}},
    )
    content = resp.choices[0].message.content
    usage = resp.usage
    print(f"[成功] 模型回复: {content!r}")
    if usage:
        print(
            f"[用量] prompt={usage.prompt_tokens} completion={usage.completion_tokens} "
            f"total={usage.total_tokens}"
        )
except Exception as exc:
    print(f"[失败] 调用失败: {type(exc).__name__}: {str(exc)[:300]}")
    sys.exit(1)
