"""LLM 裁判解析/边界/容错的纯单测（不调用任何 API）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from experiments.llm_judge import (  # noqa: E402
    JUDGE_MODEL,
    JUDGE_SYSTEM_PROMPT,
    Verdict,
    build_judge_user_prompt,
    classify,
    collect_failures,
    dump_cache,
    extract_question,
    judge_answer,
    load_cache,
    parse_verdict,
    rejudge_failures,
    save_rejudged,
    verdict_key,
)


class FakeCompletions:
    """记录调用参数并按顺序返回预设文本；可抛异常。"""

    def __init__(self, responses: list[str | Exception]):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=item))])


def fake_client(completions: FakeCompletions):
    return SimpleNamespace(chat=SimpleNamespace(completions=completions))


# ── parse_verdict 正常/容错 ───────────────────────────────────────────────

def test_parse_plain_json_pass():
    v = parse_verdict('{"verdict":"PASS","reason":"核心正确","confidence":0.9}')
    assert v == Verdict("PASS", "核心正确", 0.9)
    assert v.is_pass() is True


def test_parse_plain_json_fail():
    v = parse_verdict('{"verdict":"FAIL","reason":"答错了","confidence":0.8}')
    assert v.is_pass() is False
    assert classify(v) == "真失败"


def test_parse_markdown_fenced_json():
    text = '判定如下：\n```json\n{"verdict":"PASS","reason":"同义表述","confidence":0.85}\n```\n以上。'
    assert parse_verdict(text).verdict == "PASS"


def test_parse_surrounded_text_with_json():
    text = '先说一句。{"verdict": "FAIL", "reason": "关键缺失", "confidence": 0.7} 后记。'
    assert parse_verdict(text) == Verdict("FAIL", "关键缺失", 0.7)


def test_parse_alias_and_missing_fields():
    v = parse_verdict('{"verdict":"passed","reason":"ok"}')
    assert v.verdict == "PASS"
    assert v.confidence == 0.5  # 默认置信度


def test_parse_bad_confidence_clamped():
    v = parse_verdict('{"verdict":"FAIL","reason":"x","confidence":"abc"}')
    assert v.confidence == 0.5
    v2 = parse_verdict('{"verdict":"PASS","reason":"x","confidence":5}')
    assert v2.confidence == 1.0
    v3 = parse_verdict('{"verdict":"PASS","reason":"x","confidence":-2}')
    assert v3.confidence == 0.0


def test_parse_text_fallback_pass_fail():
    assert parse_verdict("综合判断：PASS，答案实质正确。").verdict == "PASS"
    assert parse_verdict("结论：FAILED，核心错误。").verdict == "FAIL"


def test_parse_ambiguous_text_prefers_fail():
    # 同时出现 PASS/FAIL 的关键字且无 JSON 时，保守判 FAIL
    assert parse_verdict("既不是 PASS 也不是完全 FAIL，但倾向不通过").verdict == "FAIL"


@pytest.mark.parametrize("bad", ["", "   ", "无法理解", "{}", '{"reason":"没给结论"}', "null"])
def test_parse_invalid_raises(bad):
    with pytest.raises(ValueError):
        parse_verdict(bad)


# ── prompt 构造：不得泄露词表 ────────────────────────────────────────────

def test_prompt_only_question_and_answer():
    prompt = build_judge_user_prompt("题目内容", "模型答案内容")
    assert "题目内容" in prompt and "模型答案内容" in prompt
    assert "=== 题目 ===" in prompt and "=== 模型答案 ===" in prompt
    # 不含判定词表/答案要点线索
    assert "must_have" not in prompt and "判定词表" not in prompt


def test_system_prompt_has_no_answer_key():
    assert "判定词表" not in JUDGE_SYSTEM_PROMPT
    assert "答案要点" not in JUDGE_SYSTEM_PROMPT


# ── judge_answer：模型、温度、重试 ──────────────────────────────────────

def test_judge_answer_uses_fixed_model_and_temp_zero():
    comp = FakeCompletions(['{"verdict":"PASS","reason":"ok","confidence":0.9}'])
    v = judge_answer(fake_client(comp), "Q", "A")
    assert v.verdict == "PASS"
    call = comp.calls[0]
    assert call["model"] == JUDGE_MODEL == "deepseek-v4-1-flash-economy-261214"
    assert call["temperature"] == 0
    assert call["messages"][0]["content"] == JUDGE_SYSTEM_PROMPT
    assert "Q" in call["messages"][1]["content"] and "A" in call["messages"][1]["content"]


def test_judge_answer_model_override():
    comp = FakeCompletions(['{"verdict":"PASS","reason":"ok","confidence":0.9}'])
    judge_answer(fake_client(comp), "Q", "A", model="custom-model")
    assert comp.calls[0]["model"] == "custom-model"


def test_judge_answer_retries_once_on_api_error():
    comp = FakeCompletions([
        RuntimeError("network"),
        '{"verdict":"FAIL","reason":"重试成功","confidence":0.6}',
    ])
    v = judge_answer(fake_client(comp), "Q", "A")
    assert v.verdict == "FAIL"
    assert len(comp.calls) == 2


def test_judge_answer_retries_once_on_bad_output():
    comp = FakeCompletions([
        "完全无法解析",
        '{"verdict":"PASS","reason":"二次解析","confidence":0.7}',
    ])
    assert judge_answer(fake_client(comp), "Q", "A").verdict == "PASS"
    assert len(comp.calls) == 2


def test_judge_answer_raises_after_two_failures():
    comp = FakeCompletions([RuntimeError("boom"), "still garbage"])
    with pytest.raises(RuntimeError, match="重试"):
        judge_answer(fake_client(comp), "Q", "A")
    assert len(comp.calls) == 2


def test_judge_answer_respects_max_attempts():
    comp = FakeCompletions(['{"verdict":"PASS","reason":"ok","confidence":0.9}'])
    judge_answer(fake_client(comp), "Q", "A", max_attempts=1)
    assert len(comp.calls) == 1


# ── 批量复判：去重、落盘 ────────────────────────────────────────────────

def _make_result_file(tmp_path: Path, passed_flags: list[bool]) -> Path:
    results = []
    for i, passed in enumerate(passed_flags):
        results.append({
            "task_id": f"N{i}",
            "group": "A" if i % 2 else "B",
            "model": "test-model",
            "passed": passed,
            "input_tokens": 1,
            "output_tokens": 2,
            "latency_sec": 0.1,
            "answer": "same-answer" if i < 2 else f"answer-{i}",
            "prompt": "=== 源码 ===\nsnippet\n=== 问题 ===\n请审查这段代码？\n请回答：",
        })
    path = tmp_path / "fake-results.json"
    path.write_text(json.dumps({"results": results}, ensure_ascii=False), encoding="utf-8")
    return path


def test_extract_question():
    p = "=== 源码 ===\nx\n=== 问题 ===\n什么问题？\n请回答："
    assert extract_question(p) == "什么问题？\n请回答："
    assert extract_question("裸问题") == "裸问题"


def test_collect_failures_only_failed(tmp_path):
    path = _make_result_file(tmp_path, [True, False, False, True])
    failures, total = collect_failures([path])
    assert total == 4
    assert [f["task_id"] for f in failures] == ["N1", "N2"]


def test_collect_failures_skips_rejudge_artifacts(tmp_path):
    path = _make_result_file(tmp_path, [False, False])
    artifact = path.with_name(path.stem + "-rejudge-llm-20260101T000000Z.json")
    artifact.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    failures, total = collect_failures([path, artifact])
    assert total == 2  # 只统计原始文件，复判产物被跳过
    assert len(failures) == 2


def test_rejudge_deduplicates_by_task_and_answer(tmp_path):
    comp = FakeCompletions([
        '{"verdict":"PASS","reason":"冤案","confidence":0.9}',
        '{"verdict":"FAIL","reason":"真失败","confidence":0.8}',
        '{"verdict":"PASS","reason":"冤案2","confidence":0.9}',
        '{"verdict":"FAIL","reason":"真失败2","confidence":0.8}',
    ])
    path = _make_result_file(tmp_path, [False, False, False, False])
    failures, _ = collect_failures([path])
    rejudged, cache = rejudge_failures(failures, fake_client(comp))
    # N0/N1 同 task? 否：task 不同但 answer 相同；key 含 task_id，故 N0 与 N1 不共享
    # 构造里 i<2 的 answer 相同但 task_id 不同 => 2 个缓存键（N0/N1）+ N2+N3 = 4
    assert len(cache) == 4
    assert len(rejudged) == 4
    assert len(comp.calls) == 4


def test_rejudge_cache_same_task_same_answer():
    comp = FakeCompletions(['{"verdict":"PASS","reason":"只判一次","confidence":0.9}'])
    item = {"task_id": "N1", "answer": "A", "question": "Q"}
    failures = [dict(item), dict(item)]
    rejudged, cache = rejudge_failures(failures, fake_client(comp))
    assert len(cache) == 1
    assert len(comp.calls) == 1
    assert all(r["llm_verdict"]["verdict"] == "PASS" for r in rejudged)


def test_save_rejudged_preserves_original_fields(tmp_path):
    comp = FakeCompletions(['{"verdict":"PASS","reason":"ok","confidence":0.9}'])
    path = _make_result_file(tmp_path, [False, True])
    failures, _ = collect_failures([path])
    rejudged, _ = rejudge_failures(failures, fake_client(comp))
    out = save_rejudged(path, path, rejudged, stamp="20260101T000000Z")
    assert out.name == "fake-results-rejudge-llm-20260101T000000Z.json"
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["judge_model"] == JUDGE_MODEL
    assert data["source"] == str(path)
    assert len(data["results"]) == 1
    rec = data["results"][0]
    assert rec["task_id"] == "N0" and rec["answer"] == "same-answer"
    assert rec["llm_verdict"]["verdict"] == "PASS"


def test_save_rejudged_records_custom_judge_model(tmp_path):
    comp = FakeCompletions(['{"verdict":"PASS","reason":"ok","confidence":0.9}'])
    path = _make_result_file(tmp_path, [False, True])
    failures, _ = collect_failures([path])
    rejudged, _ = rejudge_failures(failures, fake_client(comp), model="custom-model")
    out = save_rejudged(path, path, rejudged, stamp="20260101T000000Z", judge_model="custom-model")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["judge_model"] == "custom-model"


def test_classify_mapping():
    assert classify(Verdict("PASS", "", 1.0)) == "词表冤案"
    assert classify(Verdict("FAIL", "", 1.0)) == "真失败"


# ── 断点续判：缓存读写、429 优雅中断 ───────────────────────────────────

def test_verdict_key():
    assert verdict_key("N1", "ans") == "N1||ans"
    assert verdict_key("N1", "ans2") != verdict_key("N1", "ans")


def test_cache_roundtrip(tmp_path):
    path = tmp_path / "cache.json"
    cache = {"N1||ans": Verdict("PASS", "ok", 0.9), "N2||ans": Verdict("FAIL", "bad", 0.7)}
    dump_cache(path, cache)
    loaded = load_cache(path)
    assert loaded == cache
    assert load_cache(tmp_path / "missing.json") == {}


def test_cache_skips_existing_calls():
    comp = FakeCompletions([])  # 无任何预设响应：若调用会立刻抛错
    items = [{"task_id": "N1", "answer": "ans", "question": "Q"}]
    cache = {"N1||ans": Verdict("PASS", "cached", 0.9)}
    rejudged, out_cache = rejudge_failures(items, fake_client(comp), cache=cache)
    assert len(comp.calls) == 0
    assert rejudged[0]["llm_verdict"]["verdict"] == "PASS"
    assert out_cache == cache


def test_rejudge_progress_callback_fires_per_new_verdict():
    comp = FakeCompletions([
        '{"verdict":"PASS","reason":"ok","confidence":0.9}',
        '{"verdict":"FAIL","reason":"bad","confidence":0.8}',
    ])
    items = [
        {"task_id": "N1", "answer": "a1", "question": "Q"},
        {"task_id": "N2", "answer": "a2", "question": "Q"},
    ]
    snapshots = []
    rejudge_failures(items, fake_client(comp), progress_cb=lambda c: snapshots.append(dict(c)))
    assert [len(s) for s in snapshots] == [1, 2]


def test_stop_on_limit_returns_partial():
    comp = FakeCompletions([
        RuntimeError("Error code: 429 - usage limit"),
        RuntimeError("Error code: 429 - usage limit"),
    ])
    items = [
        {"task_id": "N1", "answer": "a1", "question": "Q"},
        {"task_id": "N2", "answer": "a2", "question": "Q"},
        {"task_id": "N3", "answer": "a3", "question": "Q"},
    ]
    rejudged, cache = rejudge_failures(items, fake_client(comp), stop_on_limit=True)
    assert cache == {}  # 429 直接中断，零完成
    assert len(rejudged) == 3
    assert all(r["llm_verdict"] is None for r in rejudged)


def test_stop_on_limit_keeps_completed():
    comp = FakeCompletions([
        '{"verdict":"PASS","reason":"ok","confidence":0.9}',
        RuntimeError("Error code: 429 - usage limit"),
    ])
    items = [
        {"task_id": "N1", "answer": "a1", "question": "Q"},
        {"task_id": "N2", "answer": "a2", "question": "Q"},
        {"task_id": "N3", "answer": "a3", "question": "Q"},
    ]
    rejudged, cache = rejudge_failures(items, fake_client(comp), stop_on_limit=True)
    assert list(cache) == ["N1||a1"]
    assert rejudged[0]["llm_verdict"]["verdict"] == "PASS"
    assert rejudged[1]["llm_verdict"] is None
