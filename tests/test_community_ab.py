"""众包 A/B 验证工具链核心模块的 TDD 测试。

TDD：先写失败测试亲眼见红，再用最少代码转绿。
口径对齐 experiments/metrics.py（compare_groups 三组任意组名）与
experiments/runtime.py（judge 字符级判定、token/latency 记录）。
"""
from __future__ import annotations

from experiments.community.experiment import (
    CommunityRecord,
    build_contexts,
    make_bundle,
    redact,
    run_ab,
    summarize,
    to_experiment_records,
)
from experiments.community.cli import (
    build_parser,
    cmd_collect,
    cmd_run,
    cmd_submit,
    print_model_summary,
    validate_bundle,
)
from experiments.metrics import compare_groups


SOURCE = "def alpha():\n    return 1\n\ndef beta(x):\n    return x + 1\n"
SYMBOLS = ["alpha", "beta"]
SEMANTIC_XML = (
    '<ailang_context schema_version="1">\n'
    "  <skeleton>\n"
    '    <function name="alpha" origin="demo.py" line="1">\n'
    '      <effect value="network" />\n'
    "    </function>\n"
    "  </skeleton>\n"
    "</ailang_context>\n"
)
QUESTION = "哪个函数有网络副作用？"


def _rec(**kw):
    base = dict(
        task_id="T1",
        group="A",
        model="m",
        passed=True,
        input_tokens=10,
        output_tokens=2,
        latency_sec=0.5,
        answer="answer at /mnt/c/wwwroot/x.py with sk-secretkey123456",
    )
    base.update(kw)
    return CommunityRecord(**base)


# ── 1. 三组题面 ────────────────────────────────────────────────────────────


def test_build_contexts_three_groups_distinct_and_share_question():
    ctx = build_contexts(SOURCE, SYMBOLS, SEMANTIC_XML, question=QUESTION)
    assert set(ctx) == {"A", "B2", "B"}
    a, b2, b = ctx["A"], ctx["B2"], ctx["B"]
    assert a != b2 and b2 != b and a != b
    for prompt in (a, b2, b):
        assert QUESTION in prompt  # 三组共用同一个问题
        assert SOURCE in prompt  # 三组共用同一份源码


def test_build_contexts_b2_has_only_symbol_names():
    b2 = build_contexts(SOURCE, SYMBOLS, SEMANTIC_XML, question=QUESTION)["B2"]
    assert "[ailang bare symbol list]" in b2
    for name in SYMBOLS:
        assert name in b2
    # B2 只有函数名：不得带 effect / 依赖 / 契约 / 语义 XML 内容
    for leaked in ("effect", "network", "contract", "dependency", "依赖", "契约"):
        assert leaked not in b2.lower()
    assert "<ailang_context" not in b2


def test_build_contexts_b_has_full_semantic_xml():
    b = build_contexts(SOURCE, SYMBOLS, SEMANTIC_XML, question=QUESTION)["B"]
    assert "<ailang_context" in b
    assert "network" in b  # 语义 XML 里的 effect 标签内容
    assert SOURCE in b
    # B 含语义 XML，但没有 B2 的裸清单标记
    assert "[ailang bare symbol list]" not in b


def test_build_contexts_a_has_no_aids():
    a = build_contexts(SOURCE, SYMBOLS, SEMANTIC_XML, question=QUESTION)["A"]
    assert SOURCE in a
    assert "[ailang bare symbol list]" not in a
    assert "<ailang_context" not in a
    assert "network" not in a


# ── 2. redact ──────────────────────────────────────────────────────────────


def test_redact_paths_and_secrets():
    text = (
        "src at /mnt/c/wwwroot/app/services/phone_ai.py and "
        r"C:\Users\陈\secret\key.py "
        "key sk-abcdefghijklmnopqrstuvwxyz "
        "aws AKIAIOSFODNN7EXAMPLE "
        "config ARK_API_KEY=sk-mysecretvalue123"
    )
    out = redact(text)
    assert "/mnt/c/wwwroot" not in out
    assert r"C:\Users" not in out
    assert "[path]" in out
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in out
    assert "AKIAIOSFODNN7EXAMPLE" not in out
    assert "sk-mysecretvalue123" not in out
    assert out.count("[redacted]") >= 3
    assert out.count("[path]") >= 2


def test_redact_leaves_plain_text():
    assert redact("hello world, no secrets here") == "hello world, no secrets here"


# ── 3. make_bundle ─────────────────────────────────────────────────────────


def test_make_bundle_default_excludes_answers_and_prompt():
    bundle = make_bundle([_rec()])
    assert bundle["schema_version"] == 1
    assert isinstance(bundle["created_utc"], str) and bundle["created_utc"]
    assert len(bundle["records"]) == 1
    r = bundle["records"][0]
    assert set(r) == {
        "task_id", "group", "model", "passed",
        "input_tokens", "output_tokens", "latency_sec",
    }
    assert "answer" not in r and "prompt" not in r
    assert "answer" not in bundle and "prompt" not in bundle


def test_make_bundle_include_answers_only_when_requested_and_redacted():
    bundle = make_bundle([_rec()], include_answers=True)
    r = bundle["records"][0]
    assert "answer" in r
    assert "/mnt/c/wwwroot" not in r["answer"]
    assert "[path]" in r["answer"]
    assert "sk-secretkey123456" not in r["answer"]
    assert "[redacted]" in r["answer"]
    # prompt 默认永不进 bundle
    assert "prompt" not in r and "prompt" not in bundle


# ── 4. run_ab 与判定口径 ───────────────────────────────────────────────────


def test_run_ab_runs_each_group_once_with_correct_fields():
    ctx = build_contexts(SOURCE, SYMBOLS, SEMANTIC_XML, question=QUESTION)
    calls = []

    def call_model(prompt):
        calls.append(prompt)
        if "<ailang_context" in prompt:
            return ("semantic answer", 30, 5, 0.3)
        if "[ailang bare symbol list]" in prompt:
            return ("bare answer", 20, 4, 0.2)
        return ("plain answer", 10, 3, 0.1)

    def judge(task_id, answer):
        return "semantic" in answer

    records = run_ab("T1", call_model, ctx, judge, model="m1")
    assert len(records) == 3
    assert [r.group for r in records] == ["A", "B2", "B"]
    assert len(calls) == 3
    by = {r.group: r for r in records}
    assert by["A"].answer == "plain answer" and by["B2"].answer == "bare answer"
    assert by["A"].passed is False
    assert by["B2"].passed is False
    assert by["B"].passed is True  # passed 来自 judge 返回值
    assert by["B"].input_tokens == 30 and by["B"].output_tokens == 5
    assert by["B"].latency_sec == 0.3
    assert all(r.task_id == "T1" and r.model == "m1" for r in records)


def test_run_ab_passed_comes_from_judge_not_answer_text():
    ctx = {"A": "p"}
    calls = []

    def call_model(prompt):
        calls.append(prompt)
        return ("anything", 1, 1, 0.1)

    def judge(task_id, answer):
        return answer == "anything" and task_id == "X"

    rec = run_ab("X", call_model, ctx, judge)[0]
    assert rec.passed is True
    assert rec.model == ""  # 默认空 model
    assert len(calls) == 1


# ── 5. summarize 与 compare_groups 一致 ────────────────────────────────────


def test_summarize_matches_compare_groups_across_bundles():
    recs = [
        _rec(task_id="T1", group="A", passed=True, input_tokens=100, output_tokens=10),
        _rec(task_id="T2", group="A", passed=False, input_tokens=100, output_tokens=10),
        _rec(task_id="T1", group="B2", passed=True, input_tokens=120, output_tokens=10),
        _rec(task_id="T2", group="B2", passed=True, input_tokens=120, output_tokens=10),
        _rec(task_id="T1", group="B", passed=True, input_tokens=150, output_tokens=10),
        _rec(task_id="T2", group="B", passed=True, input_tokens=150, output_tokens=10),
    ]
    bundle1 = make_bundle(recs[:2], include_answers=True)
    bundle2 = make_bundle(recs[2:])
    result = summarize([bundle1, bundle2])
    expected = compare_groups(to_experiment_records(recs))
    assert result == expected
    assert result["A"]["solve_rate"] == 0.5
    assert result["B"]["solve_rate"] == 1.0
    assert result["solve_rate_delta"] == 0.5


def test_to_experiment_records_token_fields_preserved():
    rec = _rec(group="B", input_tokens=150, output_tokens=7, passed=True)
    exp = to_experiment_records([rec])[0]
    assert exp.task_id == "T1" and exp.group == "B" and exp.passed is True
    assert exp.input_tokens == 150 and exp.output_tokens == 7
    assert exp.model == "m"
    assert not exp.expected and not exp.located  # 众包不做定位判定


# ── 6. 空输入边界 ──────────────────────────────────────────────────────────


def test_empty_inputs():
    assert not run_ab("T", lambda p: ("x", 0, 0, 0.0), {}, lambda t, a: True)
    bundle = make_bundle([])
    assert not bundle["records"]
    assert summarize([]) == compare_groups([])
    assert not to_experiment_records([])
    ctx = build_contexts("", [], "")
    assert set(ctx) == {"A", "B2", "B"}


# ── 7. CLI：模型名必填、收集侧可见 ───────────────────────────────────────────


def test_run_requires_model_and_submit_rejects_blank_model(tmp_path):
    tasks = tmp_path / "tasks.json"
    tasks.write_text(
        '[{"task_id":"T1","question":"q","source_snippet":"def f(): pass",'
        '"symbols":["f"],"semantic_xml":"<ailang_context/>"}]',
        encoding="utf-8",
    )
    adapter = tmp_path / "adapter.py"
    adapter.write_text(
        "def call_model(prompt): return ('f', 10, 2, 0.1)\n"
        "def judge(task_id, answer): return True\n",
        encoding="utf-8",
    )
    out = tmp_path / "bundle.json"
    # --model 为必填
    try:
        build_parser().parse_args(["run", "--tasks", str(tasks), "--adapter", str(adapter), "--out", str(out)])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("缺少 --model 时不应通过参数解析")

    # submit 拒绝空模型名
    bundle = make_bundle([_rec(model="")])
    errors, _ = validate_bundle(bundle)
    assert any("model" in e for e in errors)

    # 正常写入并校验
    assert cmd_run(build_parser().parse_args([
        "run", "--tasks", str(tasks), "--adapter", str(adapter),
        "--model", "qwen3-coder-30b (local)", "--out", str(out),
    ])) == 0
    assert cmd_submit(build_parser().parse_args(["submit", str(out)])) == 0
    import json
    data = json.loads(out.read_text(encoding="utf-8"))
    assert {r["model"] for r in data["records"]} == {"qwen3-coder-30b (local)"}


def test_collect_reports_model_sources(capsys):
    bundles = [make_bundle([_rec(model="doubao-seed-2-1-lite"), _rec(model="qwen3-coder-30b (local)")])]
    print_model_summary(bundles)
    text = capsys.readouterr().out
    assert "模型来源" in text
    assert "doubao-seed-2-1-lite" in text
    assert "qwen3-coder-30b (local)" in text
