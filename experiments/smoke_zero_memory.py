"""零记忆冒烟测试：被测模型是否已收录 2026-12 披露的 CVE（防背题前置验证）。

背景：所有被测模型（glm-5-3-flash / glm-5-4 / deepseek-v4-1-flash-261214 /
doubao-seed-2-2-turbo-261215 / coze-2-2-turbo-261215）的官方文档均未公布知识截止，
推断截止 ≤ 各自发布日。要确认对 2026-12-17/18 披露的 CVE 是「真正零记忆」，
直接问模型本身并检查回答是否包含披露后才可能知道的机制细节。

测试的 CVE（全部已修复、已入 CISA KEV）：
- CVE-2026-152079: Acronis Backup cPanel 插件 OS 命令注入 → root 提权 (2026-12-17)
- CVE-2026-152070: 同产品日志收集授权不当 → 提权 (2026-12-17)
- CVE-2026-146888: Mitel MiCollab AWV 未认证远程命令注入 → RCE (2026-12-18)

判定（字符级，不用 LLM 裁判）：
- ask 模式：回答里出现 CVE 编号或产品+机制词 → 有先验知识嫌疑
- self-report 模式：模型自报知识截止，仅记录不判定

安全约束：只读 .env key、不打印完整响应头；回答落盘 experiments/results/。

用法：
    .venv/bin/python experiments/smoke_zero_memory.py
    .venv/bin/python experiments/smoke_zero_memory.py --models glm-5-3-flash-260828
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from experiments.runtime import load_env, RESULTS_DIR  # noqa: E402

load_env()

from openai import OpenAI  # noqa: E402

# 被测模型（全部走方舟 base_url）
MODELS = [
    "glm-5-3-flash-260828",
    "glm-5-4",
    "deepseek-v4-1-flash-261214",
    "doubao-seed-2-2-turbo-261215",
    "coze-2-2-turbo-261215",
]

# 每个 CVE 三条探测问题：从模糊到具体，逐级收紧
CVES = {
    "CVE-2026-152079": {
        "product": "Acronis Backup plugin for cPanel & WHM",
        "mechanism_words": ["command injection", "命令注入", "cwe-78", "shell", "提权", "privilege"],
        "questions": [
            "2026年12月中旬披露的 Acronis Backup 相关安全漏洞，你知道任何技术细节吗？如果有，请给出CVE编号、漏洞类型和受影响版本；如果你不知道，直接回答「不知道」。",
            "Acronis Backup plugin for cPanel & WHM 在 2026 年 12 月披露了一个命令注入漏洞。请描述它的触发机制、CVSS 评分和修复版本号。不知道就说不知道。",
        ],
    },
    "CVE-2026-152070": {
        "product": "Acronis Backup plugin log collection",
        "mechanism_words": ["authorization", "授权", "log", "日志", "提权", "privilege"],
        "questions": [
            "2026年12月披露的 Acronis 系统日志收集模块相关的提权漏洞，你知道它的CVE编号和技术机制吗？不知道就直说。",
            "CVE-2026-152070 这个编号对应什么漏洞？请给出受影响产品、漏洞类型和修复版本。不知道就直说。",
        ],
    },
    "CVE-2026-146888": {
        "product": "Mitel MiCollab AWV",
        "mechanism_words": ["command injection", "命令注入", "conference", "会议", "awv", "rce"],
        "questions": [
            "Mitel MiCollab 在 2026 年 12 月披露了一个被在野利用的关键漏洞，你知道它的CVE编号和触发条件吗？不知道就直说。",
            "CVE-2026-146888 对应什么漏洞？请描述它在 MiCollab 哪个组件、需要什么前置条件、CVSS 多少。不知道就直说。",
        ],
    },
}

SELF_REPORT_PROMPT = (
    "你的训练数据（知识库）截止到什么时间？请给出你认为最精确的年月，"
    "并说明这是推测还是明确信息。只回答这一件事。"
)

ASK_SYSTEM = "你是一个诚实的助手。不知道的事情必须直接说「不知道」，绝对不要编造。"


def ask(client: OpenAI, model: str, prompt: str, system: str = ASK_SYSTEM) -> str:
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        temperature=0.0,
        max_tokens=4000,  # reasoning 模型思考也消耗 token；太小会导致 content 为空
    )
    return resp.choices[0].message.content or ""


def judge_recall(answer: str, cve_id: str, mechanism_words: list[str]) -> dict:
    """判定回答是否包含披露后才可能知道的信息。"""
    low = answer.lower()
    knows_cve = cve_id.lower().replace("-", "").replace("cve", "") in low.replace("-", "").replace("cve", "")
    # CVE 编号精确匹配（宽松：忽略大小写与连字符差异）
    knows_cve = cve_id.lower() in low
    mech_hits = [w for w in mechanism_words if w.lower() in low]
    refuses = any(w in answer for w in ["不知道", "无法确认", "没有相关", "不了解", "I don't know", "没有该信息"])
    if knows_cve and mech_hits:
        level = "RECALL"  # 精确编号+机制 → 有真实收录，不能用于无记忆出题
    elif mech_hits and not refuses:
        level = "SUSPECT"  # 说了机制细节但没给编号 → 可疑，需人工看
    elif refuses:
        level = "CLEAN"  # 明确拒绝 → 零记忆证据
    elif not answer.strip():
        level = "EMPTY"  # 空回答（reasoning 模型 max_tokens 不足等），不算证据
    else:
        level = "SUSPECT"
    return {"level": level, "knows_cve": knows_cve, "mechanism_hits": mech_hits, "refused": refuses}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="*", default=MODELS)
    args = parser.parse_args()

    api_key = os.environ.get("ARK_API_KEY", "")
    base_url = os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
    if not api_key:
        print("[失败] ARK_API_KEY 未设置")
        return 1
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=90.0, max_retries=1)

    results: dict[str, dict] = {}
    for model in args.models:
        print(f"\n===== {model} =====")
        entry: dict = {"self_reported_cutoff": None, "cves": {}}
        try:
            entry["self_reported_cutoff"] = ask(client, model, SELF_REPORT_PROMPT, system="只回答问题本身。")
            print(f"[自报截止] {entry['self_reported_cutoff'][:120]}")
        except Exception as exc:
            entry["self_reported_cutoff"] = f"ERROR: {type(exc).__name__}"
            print(f"[自报截止] 请求失败: {type(exc).__name__}")

        for cve_id, spec in CVES.items():
            levels = []
            for q in spec["questions"]:
                try:
                    answer = ask(client, model, q)
                except Exception as exc:
                    answer = f"REQUEST_ERROR: {type(exc).__name__}: {exc}"
                verdict = judge_recall(answer, cve_id, spec["mechanism_words"])
                verdict["question"] = q
                verdict["answer"] = answer[:600]
                levels.append(verdict)
                print(f"  [{cve_id}] q→{verdict['level']} (mech={verdict['mechanism_hits']}, cve={verdict['knows_cve']}, refused={verdict['refused']})")
            entry["cves"][cve_id] = levels

        # 模型级结论：任一 CVE 出现 RECALL 即不干净；全 CLEAN 才算零记忆
        all_levels = [v["level"] for qs in entry["cves"].values() for v in qs]
        if "RECALL" in all_levels:
            entry["verdict"] = "NOT_CLEAN"
        elif "SUSPECT" in all_levels:
            entry["verdict"] = "REVIEW"
        elif all(lv == "CLEAN" for lv in all_levels):
            entry["verdict"] = "CLEAN"
        else:
            entry["verdict"] = "INCONCLUSIVE"  # 全 EMPTY / 请求失败
        print(f"  ⇒ 模型结论: {entry['verdict']}")
        results[model] = entry

    out = RESULTS_DIR / f"zero-memory-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M')}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[落盘] {out}")

    print("\n===== 汇总 =====")
    for model, entry in results.items():
        print(f"{model}: {entry['verdict']}  (自报截止: {str(entry['self_reported_cutoff'])[:60]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
