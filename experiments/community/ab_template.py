"""贡献者适配器模板：复制本文件，改 call_model / judge 即可被 CLI 加载。

只依赖 stdlib，不含任何真实 API key。CLI 用 importlib.util 动态加载本文件，
从模块里取两个 callable：

    call_model(prompt) -> (answer, input_tokens, output_tokens, latency_sec)
    judge(task_id, answer) -> bool

参与三步（详见 docs/community-ab.md）：
  1) 准备题库 JSON（结构见下方 EXAMPLE_TASKS，可用 dump_example_tasks() 写出）
     和本适配器（填入你自己的模型端点与字符级判定）；
  2) 跑 `python -m experiments.community.cli run --tasks 题库.json
     --adapter 本文件.py --model 你的模型名 --out bundle.json
     [--include-answers]`；
  3) 提交 bundle：GitHub issue 附件或 PR（务必写明 --model 模型名）；别人用
     `python -m experiments.community.cli collect bundle1.json bundle2.json`
     汇总对比（会列出每个 bundle 的 model 字段，确认贡献者所用模型）。
     若你使用的 fork/副本未配远程，先本地 collect 留档。

隐私：key 只从环境变量读取，绝不写进本文件；prompt 永不进 bundle；
答案默认不收，只有显式 --include-answers 才脱敏附带。
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from pathlib import Path
from typing import Any

# ── 1. 题库 JSON 的 schema 示例 ───────────────────────────────────────────────
# 顶层可以是数组，也可以是 {"tasks": [...]}（下面用后者）。
# 每条任务字段：
#   task_id              必填，唯一标识
#   question             问模型的问题（三组共用）
#   source_snippet       裸源码片段（A 组只给这个）
#   symbols              B2 组的裸符号清单，只放函数名，建议约 200 token
#   semantic_xml         B 组语义层；给出它时 CLI 原样使用，不做处理
#   semantic_project_root 可选替代：项目根目录，CLI 用 ailang.schema.render_context
#                         从源码生成无损语义层（与 semantic_xml 二选一）
EXAMPLE_TASKS: dict[str, Any] = {
    "tasks": [
        {
            "task_id": "T1",
            "question": "哪个函数会发起网络请求？只回答函数名。",
            "source_snippet": (
                "def fetch_user(uid):\n"
                "    resp = http_get('/users/' + uid)\n"
                "    return resp.json()\n"
            ),
            "symbols": ["fetch_user"],
            "semantic_xml": (
                "<ailang_context schema_version=\"1\">\n"
                "  <skeleton>\n"
                "    <function name=\"fetch_user\">\n"
                "      <effect value=\"network\" />\n"
                "    </function>\n"
                "  </skeleton>\n"
                "</ailang_context>\n"
            ),
        },
        {
            "task_id": "T2",
            "question": "项目里哪个函数负责解析项目结构？只回答函数名。",
            "source_snippet": "def main():\n    draft = parse_project('.')\n    return draft\n",
            "symbols": ["main", "parse_project"],
            # 没有 semantic_xml 时，CLI 用下面的项目根生成 B 组语义层；
            # 相对路径先按 cwd 解析，再按题库文件所在目录解析。
            "semantic_project_root": "./sample_project",
        },
    ],
}


def dump_example_tasks(path: str = "example_tasks.json") -> Path:
    """把 EXAMPLE_TASKS 写成 JSON 文件，方便贡献者照着改（stdlib only）。"""
    target = Path(path)
    target.write_text(
        json.dumps(EXAMPLE_TASKS, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"已写示例题库: {target}")
    return target


# ── 2. call_model：调用你自己的模型 ─────────────────────────────────────────
# 下面是 stdlib urllib 的骨架。把 endpoint / 请求体 / 返回解析改成你自己的
# 模型即可；key 从环境变量读，不要写进文件、不要打印。
EXPECTED_ENV_KEY = "MY_MODEL_API_KEY"       # 占位名，换成你自己的环境变量名
EXPECTED_ENV_ENDPOINT = "MY_MODEL_ENDPOINT"  # 同上
EXPECTED_ENV_MODEL = "MY_MODEL_NAME"        # 同上


def call_model(prompt: str) -> tuple[str, int, int, float]:
    """把题面发给模型，返回 (答案, 输入 token, 输出 token, 耗时秒)。

    必须返回四元组；CLI 会把它们写进 bundle 的对应字段。
    token 口径与现有实验一致：B 组的语义层 token 已包含在输入里，
    所以 collect 的 token 差就是语义层的净成本，不要额外加。
    """
    api_key = os.environ.get(EXPECTED_ENV_KEY, "")
    if not api_key:
        raise RuntimeError(
            f"请先设置环境变量 {EXPECTED_ENV_KEY}（只在 shell 里设，不要写进文件）"
        )
    endpoint = os.environ.get(EXPECTED_ENV_ENDPOINT, "https://your-endpoint.example/v1/chat")
    model_name = os.environ.get(EXPECTED_ENV_MODEL, "your-model")

    payload = json.dumps(
        {
            "model": model_name,
            "messages": [{"role": "user", "content": prompt}],
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )

    started = time.monotonic()
    with urllib.request.urlopen(request, timeout=120) as response:
        data = json.loads(response.read().decode("utf-8"))
    latency_sec = time.monotonic() - started

    # 按你所用服务的返回结构调整这三行：
    answer = data["choices"][0]["message"]["content"]
    usage = data.get("usage", {})
    input_tokens = int(usage.get("prompt_tokens", 0))
    output_tokens = int(usage.get("completion_tokens", 0))
    return answer, input_tokens, output_tokens, latency_sec


# ── 3. judge：字符级判定（贡献者自带，CLI 不强加题库） ───────────────────────
# 不同代码库无法共用 runtime.py 里 T1-T15 的字符规则，所以判定由你本地完成。
# 包里只带 passed 布尔值，不带判定细则。
EXPECTED_BY_TASK: dict[str, tuple[str, ...]] = {
    # task_id: (必须出现在答案里的标记, ...)
    "T1": ("fetch_user",),
    "T2": ("parse_project",),
}
NEGATION_MARKERS = ("没有", "不是", "none", "no ")


def judge(task_id: str, answer: str) -> bool:
    """字符级判定示例：答案含全部预期标记，且不含否定标记。

    可改成你自己的规则，例如只接受纯函数名、正则匹配、或调用另一个
    本地校验器。返回 True/False 即可，CLI 据此写 passed 字段。
    """
    expected = EXPECTED_BY_TASK.get(task_id, ())
    if not expected:
        raise ValueError(f"没有为任务 {task_id} 配置预期标记，请在 EXPECTED_BY_TASK 中补充")
    lowered = answer.lower()
    if any(marker in lowered for marker in NEGATION_MARKERS):
        return False
    return all(marker.lower() in lowered for marker in expected)


if __name__ == "__main__":
    dump_example_tasks()
