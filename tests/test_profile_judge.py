"""tasks_profile.judge_code 的判定器单测：正例/反例都固化。"""
from __future__ import annotations

import pytest

from experiments.tasks_profile import judge_code


CODE_OK = {
    "C1": "```python\ndef dedup(lines):\n    out = []\n    for x in lines:\n        if not out or out[-1] != x:\n            out.append(x)\n    return out\n```",
    "C2": "```python\ndef lis(nums):\n    import bisect\n    d = []\n    for x in nums:\n        i = bisect.bisect_left(d, x)\n        if i == len(d):\n            d.append(x)\n        else:\n            d[i] = x\n    return len(d)\n```",
    "J1": "```python\nimport ast\ndef fix(s):\n    return ast.literal_eval(s)\n```",
    "J2": "```python\nimport re\ndef extract(s):\n    return re.findall(r'id=(\\d+)', s)\n```",
}

BAD = {
    "C1": "```python\ndef dedup(lines):\n    return list(set(lines))\n```",  # 破坏顺序与相邻语义
    "C2": "```python\ndef lis(nums):\n    return len(set(nums))\n```",
    "J1": "```python\nimport json\ndef fix(s):\n    return json.loads(s)\n```",  # 对 True/None 会失败
}


@pytest.mark.parametrize("tid", list(CODE_OK))
def test_code_positive(tid):
    ok, checks = judge_code(tid, CODE_OK[tid])
    assert ok, checks


@pytest.mark.parametrize("tid", list(BAD))
def test_code_negative(tid):
    ok, _ = judge_code(tid, BAD[tid])
    assert not ok


def test_f1_positive():
    ok, checks = judge_code("F1", "bug 在 else 分支缩进层级：它属于 for 循环体内部，第一次不匹配就提前 return/raise，导致没遍历完就抛 LookupError。应去掉 else，把 raise 移到循环后。")
    assert ok, checks


def test_f1_positive_else_attribution():
    """所有实测模型都正确指出 else 属于 if 而非 for——词表须覆盖该表述。"""
    ok, checks = judge_code("F1", "根因：raise 被放进了 for 循环的 else 分支。else 属于 if，不是 for，所以只要第一个元素不匹配就会立刻抛异常，循环不会继续。修复：删除 else。")
    assert ok, checks


def test_f1_negative():
    ok, _ = judge_code("F1", "代码看起来没有 bug，逻辑正确。")
    assert not ok


def test_f2_positive():
    ok, checks = judge_code("F2", "bug 是可变默认参数被多个调用共享，tags 列表会跨调用累积。修复：默认改为 None，函数内 tags = tags or []。")
    assert ok, checks


def test_t1_strict():
    ok, _ = judge_code("T1", '{"status": "ok"}')
    assert ok
    ok2, _ = judge_code("T1", '好的！\n{"status": "ok"}')
    assert not ok2


def test_t2_format():
    ok, checks = judge_code("T2", "1. name=张三\n2. age=28\n3. city=杭州")
    assert ok, checks
    ok2, _ = judge_code("T2", "1. name=张三\n2. age=28\n3. city=杭州\n4. extra")
    assert not ok2


def test_l1_count():
    """i=7: 7%3=1→用户1；7%2=1→长版本。反例=答成短。"""
    ok, checks = judge_code("L1", "用户1，长")
    assert ok, checks
    ok2, _ = judge_code("L1", "用户1，短")
    assert not ok2


def test_l2_json():
    ok, checks = judge_code("L2", '{"total": 10, "items": [{"name": "苹果", "qty": 3}]}')
    assert ok, checks


def test_l2_json_fenced():
    """glm 实测用 ```json 围栏——剥围栏后应判过。"""
    ok, checks = judge_code("L2", "```json\n{\"total\": 10, \"items\": [{\"name\": \"苹果\", \"qty\": 3}]}\n```")
    assert ok, checks


def test_j2_int_or_str():
    ok, _ = judge_code("J2", "```python\nimport re\ndef extract(s):\n    return [int(x) for x in re.findall(r'id=(\\d+)', s)]\n```")
    assert ok
