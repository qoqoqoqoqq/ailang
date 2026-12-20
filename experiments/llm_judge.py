"""LLM 裁判：复检历史 FAIL，区分「真失败」与「词表冤案」。

 设计要点（用户明确约束）：
- 裁判 prompt 只包含「题目」与「模型答案」，**绝不泄露**任何判定词表 / 答案要点；
- 裁判模型默认 deepseek-v4-1-flash-economy-261214（与 deepseek-v4-1-flash-261214
  权重完全相同，仅更便宜更慢；标准端点免费额度已耗尽且不会恢复，故改用 economy），
  temperature=0；可用 --model 覆盖；
- 复用 experiments.runtime.make_client —— 只读环境变量，不打印 key；
- 结构化输出：JSON {verdict, reason, confidence}，verdict ∈ {PASS, FAIL}；
  PASS = 模型答案实质回答了题目、应判通过；FAIL = 答案确实错误/未完成题目要求；
- 解析带容错：纯 JSON、markdown 代码块、夹杂前后文字、大小写、PASSED/FAILED 别名；
- 每次调用最多重试 1 次（网络异常 / 解析失败）。

注意：这是「裁判」而不是原判定器。它看的是题目 + 答案，不看 answer_key，
因此能识别字符级词表因同义表述误判的「词表冤案」，也能识别词表因照抄错误
描述而漏判的「假阳性通过」（后者不在本轮复检范围，本轮只重判历史 FAIL）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.runtime import make_client  # noqa: E402

# 与 deepseek-v4-1-flash-261214 同权重；后者免费额度已耗尽且不会恢复。
JUDGE_MODEL = "deepseek-v4-1-flash-economy-261214"
RESULTS_DIR = Path(__file__).resolve().parent / "results"
MAX_RETRIES = 1

# 固化裁判 prompt —— 只给题目和答案，不给任何判定词表/答案要点。
JUDGE_SYSTEM_PROMPT = """你是一个严格的答案质量裁判。你会收到一道题目和某模型对该题的回答。
请独立判断该回答是否实质上正确地回答了题目要求。

判定标准：
- PASS：回答针对题目给出了正确、实质性的内容；表述方式、用词、同义改写、语言风格都不应影响判定。答案即使不够精炼，只要核心结论正确、没有与题目正确方向相反的主张，就判 PASS。
- FAIL：回答的核心结论错误、答非所问、明确给出了与题目所需相反的答案、或关键要求缺失。若回答明确断言了错误的前提或错误的结论，即使局部细节正确，也判 FAIL。

只输出一个 JSON 对象，格式严格如下（不要输出任何其他文字）：
{"verdict": "PASS或FAIL", "reason": "一句话理由", "confidence": 0.0到1.0之间的数字}
"""


@dataclass(frozen=True)
class Verdict:
    verdict: str          # "PASS" 或 "FAIL"
    reason: str
    confidence: float

    def is_pass(self) -> bool:
        return self.verdict == "PASS"


def build_judge_user_prompt(question: str, answer: str) -> str:
    """仅拼装题目与答案——不得在此加入判定词表或答案要点。"""
    return (
        "=== 题目 ===\n" + question.strip() + "\n\n"
        "=== 模型答案 ===\n" + answer.strip() + "\n\n"
        "请按系统指令输出 JSON 判定："
    )


_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
_JSON_OBJ_RE = re.compile(r"\{[^{}]*\}", re.DOTALL)
_VERDICT_ALIASES = {
    "PASS": "PASS", "PASSED": "PASS", "TRUE": "PASS", "YES": "PASS", "对": "PASS", "通过": "PASS",
    "FAIL": "FAIL", "FAILED": "FAIL", "FALSE": "FAIL", "NO": "FAIL", "错": "FAIL", "不通过": "FAIL",
}


def parse_verdict(text: str | None) -> Verdict:
    """从 LLM 输出中解析结构化判定；不合法抛 ValueError。

    容错顺序：
    1) markdown 代码块里的 JSON；
    2) 文本中第一个平衡的 JSON 对象；
    3) 无 JSON 时，从文本中找 PASS/FAIL 关键字（保底，不推荐但兼容）。
    """
    if not text or not text.strip():
        raise ValueError("empty judge output")

    candidates: list[str] = []
    candidates.extend(m.group(1) for m in _JSON_BLOCK_RE.finditer(text))
    candidates.extend(m.group(0) for m in _JSON_OBJ_RE.finditer(text))

    for candidate in candidates:
        try:
            obj = json.loads(candidate)
        except (TypeError, ValueError):
            continue
        if not isinstance(obj, dict):
            continue
        raw_verdict = obj.get("verdict", obj.get("verdict_result", obj.get("result")))
        if raw_verdict is None:
            continue
        key = str(raw_verdict).strip().upper().rstrip("。.!！")
        # 中文别名不到 upper 变化，另作映射
        verdict = _VERDICT_ALIASES.get(key) or _VERDICT_ALIASES.get(str(raw_verdict).strip())
        if verdict is None:
            continue
        reason = str(obj.get("reason", obj.get("explanation", ""))).strip()
        try:
            confidence = float(obj.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5
        confidence = max(0.0, min(1.0, confidence))
        return Verdict(verdict=verdict, reason=reason, confidence=confidence)

    # 保底：从纯文本里找 PASS/FAIL 关键字（存在歧义时以 FAIL 优先，避免误捞）
    upper = text.upper()
    has_fail = bool(re.search(r"\bFAIL(?:ED)?\b|不通过|不通过", text, re.IGNORECASE))
    has_pass = bool(re.search(r"\bPASS(?:ED)?\b|通过(?!不)", text, re.IGNORECASE))
    if has_fail:
        return Verdict("FAIL", "从非结构化输出中识别到 FAIL", 0.35)
    if has_pass:
        return Verdict("PASS", "从非结构化输出中识别到 PASS", 0.35)
    raise ValueError(f"cannot parse verdict from judge output: {text[:120]!r}")


def judge_answer(client: Any, question: str, answer: str, *, model: str = JUDGE_MODEL,
                 max_attempts: int = MAX_RETRIES + 1) -> Verdict:
    """调用 LLM 裁判；失败重试 1 次。client 必须有 chat.completions.create。"""
    last_error: Exception | None = None
    prompt = build_judge_user_prompt(question, answer)
    for _ in range(max(1, max_attempts)):
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                temperature=0,
            )
            text = resp.choices[0].message.content or ""
            return parse_verdict(text)
        except Exception as exc:  # API 异常 / 解析异常统一重试
            # 429 额度限制不可重试：重试只会浪费时间且必然再次失败
            if "429" in str(exc) or "usage limit" in str(exc).lower():
                raise RuntimeError(f"LLM 裁判额度受限: {exc}") from exc
            last_error = exc
    raise RuntimeError(f"LLM 裁判调用失败（重试 {max_attempts - 1} 次后）: {last_error}")


# ── 批量复判 ───────────────────────────────────────────────────────────────

def extract_question(prompt: str) -> str:
    """从结果记录的 prompt 中提取「=== 问题 ===」之后的题目文本。

    题目文本是给被测模型的输入，不含判定词表/答案要点，可以安全给裁判。
    """
    if "=== 问题 ===" in prompt:
        return prompt.split("=== 问题 ===", 1)[1].strip()
    return prompt.strip()


def collect_failures(paths: list[Path]) -> tuple[list[dict[str, Any]], int]:
    """收集目标文件中所有 passed=False 的记录；返回 (失败记录列表, 总记录数)。"""
    failures: list[dict[str, Any]] = []
    total = 0
    for path in paths:
        # 跳过本模块自己生成的复判产物，避免历史复判文件被再次收集导致重复计数。
        if "-rejudge-llm" in path.stem:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for rec in data.get("results", []):
            total += 1
            if rec.get("passed") is not False:
                continue
            failures.append({
                "source_file": str(path),
                "task_id": rec.get("task_id", ""),
                "group": rec.get("group", ""),
                "model": rec.get("model", ""),
                "answer": rec.get("answer", ""),
                "question": extract_question(rec.get("prompt", "")),
                "record": rec,
            })
    return failures, total


def verdict_key(task_id: str, answer: str) -> str:
    """去重键：task_id + 答案原文。"""
    return f"{task_id}||{answer}"


def rejudge_failures(failures: list[dict[str, Any]], client: Any, *,
                     model: str = JUDGE_MODEL,
                     cache: dict[str, Verdict] | None = None,
                     stop_on_limit: bool = False,
                     progress_cb: Callable[[dict[str, Verdict]], None] | None = None
                     ) -> tuple[list[dict[str, Any]], dict[str, Verdict]]:
    """按 (task_id, answer) 去重调用裁判；返回 (每条记录的判定, 缓存)。

    - cache 可传入已有判定，实现断点续判；
    - stop_on_limit=True 时遇到 429 额度限制立即停止，返回已完成的判定（不丢结果）。
    """
    cache = cache if cache is not None else {}
    pending: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in failures:
        key = verdict_key(item["task_id"], item["answer"])
        if key in cache or key in seen:
            continue
        seen.add(key)
        pending.append(item)

    for item in pending:
        key = verdict_key(item["task_id"], item["answer"])
        try:
            cache[key] = judge_answer(client, item["question"], item["answer"], model=model)
            if progress_cb:
                progress_cb(cache)
        except Exception as exc:
            if stop_on_limit and "429" in str(exc):
                print(f"[额度中断] 已完成 {len(cache)} 条，缓存可续判剩余条目")
                break
            raise
    # 第二遍：所有已有判定的条目都填充（含中断前的部分）
    out = []
    for item in failures:
        key = verdict_key(item["task_id"], item["answer"])
        if key in cache:
            out.append({**item, "llm_verdict": asdict(cache[key])})
        else:
            out.append({**item, "llm_verdict": None})
    return out, cache


def load_cache(path: Path | None) -> dict[str, Verdict]:
    """从 JSON 文件加载断点缓存。"""
    if not path or not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    cache: dict[str, Verdict] = {}
    for key, v in data.items():
        try:
            cache[key] = Verdict(v["verdict"], v.get("reason", ""), float(v.get("confidence", 0.5)))
        except (KeyError, TypeError, ValueError):
            continue
    return cache


def dump_cache(path: Path, cache: dict[str, Verdict]) -> None:
    """保存断点缓存（每轮调用后增量写，避免中断丢失）。"""
    path.write_text(
        json.dumps({k: asdict(v) for k, v in cache.items()}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def save_rejudged(path: Path, source: Path, rejudged: list[dict[str, Any]], *,
                   stamp: str | None = None,
                   judge_model: str = JUDGE_MODEL) -> Path:
    """落盘复判文件：保留原始字段 + llm_verdict + 复判元信息。"""
    stamp = stamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    results = []
    for item in rejudged:
        rec = dict(item["record"])
        rec["llm_verdict"] = item["llm_verdict"]
        results.append(rec)
    payload = {
        "label": f"{source.stem}-rejudge-llm-{stamp}",
        "source": str(source),
        "judge_model": judge_model,
        "created_utc": stamp,
        "results": results,
    }
    out = source.with_name(f"{source.stem}-rejudge-llm-{stamp}.json")
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def classify(verdict: Verdict) -> str:
    """PASS => 词表冤案；FAIL => 真失败。"""
    return "词表冤案" if verdict.is_pass() else "真失败"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patterns", nargs="+", help="结果文件 glob，如 'experiments/results/*rb2*.json'")
    parser.add_argument("--dry-run", action="store_true", help="只统计 FAIL 数量，不调用 API")
    parser.add_argument("--model", default=JUDGE_MODEL, help=f"裁判模型（默认 {JUDGE_MODEL}）")
    parser.add_argument("--cache-file", type=Path, default=None, help="断点缓存 JSON：保存/复用 (task_id,答案) 判定")
    parser.add_argument("--stop-on-limit", action="store_true", help="遇 429 额度限制时优雅停止并落盘已完成部分")
    args = parser.parse_args(argv)

    paths: list[Path] = []
    for pattern in args.patterns:
        paths.extend(sorted(Path().glob(pattern)))
    paths = sorted(set(paths))
    failures, total = collect_failures(paths)
    print(f"[复检] 文件 {len(paths)} 个，记录 {total} 条，字符级 FAIL {len(failures)} 条")
    if args.dry_run:
        return 0

    client, _ = make_client()
    cache = load_cache(args.cache_file)
    print(f"[缓存] 复用已有判定 {len(cache)} 条", flush=True)
    def _save_progress(c: dict[str, Verdict]) -> None:
        if args.cache_file:
            dump_cache(args.cache_file, c)
    rejudged, cache = rejudge_failures(failures, client, model=args.model, cache=cache,
                                       stop_on_limit=args.stop_on_limit,
                                       progress_cb=_save_progress)
    if args.cache_file:
        dump_cache(args.cache_file, cache)
    # 按来源文件分组落盘
    by_file: dict[str, list[dict[str, Any]]] = {}
    for item in rejudged:
        by_file.setdefault(item["source_file"], []).append(item)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    total_pass = total_done = 0
    for src, items in by_file.items():
        done = [i for i in items if i["llm_verdict"] is not None]
        out = save_rejudged(Path(src), Path(src), done, stamp=stamp, judge_model=args.model)
        passed = sum(1 for i in done if i["llm_verdict"]["verdict"] == "PASS")
        total_pass += passed
        total_done += len(done)
        print(f"[输出] {out}  已判 {len(done)}/{len(items)} 条 -> 词表冤案 {passed} / 真失败 {len(done)-passed}")
    print(f"[去重] 唯一(task_id,答案) {len(cache)} 条；已完成 {total_done} 条，词表冤案 {total_pass}，真失败 {total_done-total_pass}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
