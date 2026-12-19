"""realbugs 判定器测试：真实 bug 基准的词表判定可复现、不过严。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from experiments.realbugs import REAL_BUGS, get_bug, judge_realbug  # noqa: E402


def test_all_bugs_have_metadata():
    for b in REAL_BUGS:
        assert b.difficulty in ("medium", "hard", "expert"), b.bug_id
        assert b.snippet and b.must_have and b.must_groups, b.bug_id
        # 片段不得含修复后的结论（防答案泄露：不含 fix 注释/patch 的新增行）
        assert "_decompression_bomb_check" not in b.snippet, b.bug_id
        assert "startswith('https')" not in b.snippet, b.bug_id
        assert '"Cookie", "Authorization"' not in b.snippet, b.bug_id


def test_judge_r1_leak():
    good = ("每次请求都把 Proxy-Authorization 重新写回 headers。"
            "https 隧道时凭据会被泄露给目标服务器或中间代理。")
    assert judge_realbug("R1", good)
    # 另一条可接受触发路径：环境代理与显式代理混合（复核 B 组回答后确认）
    alt = ("环境变量代理的凭据被写入 Proxy-Authorization，"
           "又被显式代理覆盖时没有清理，代理账号密码泄露给非预期的第三方代理。")
    assert judge_realbug("R1", alt)
    assert not judge_realbug("R1", "代码没问题")


def test_judge_r2_cookie_redirect():
    good = ("Cookie 不在 remove_headers_on_redirect 默认集合里，"
            "跨域重定向时 Cookie 会被发送到新主机，造成会话凭据泄露。")
    assert judge_realbug("R2", good)
    assert not judge_realbug("R2", "重试次数太多")


def test_judge_r3_sql_injection():
    good = ("extra select 的字典 key 与 annotate 的 alias 直接拼进 SQL，"
            "攻击者可用带引号/分号的别名实现 SQL 注入。")
    assert judge_realbug("R3", good)
    assert not judge_realbug("R3", "性能不好")


def test_judge_r4_gif_bomb():
    good = ("GIF 帧 extents 超出画布时 _size 被改写且没有做 decompression bomb 检查，"
            "特制 GIF 会导致内存分配放大，OOM。")
    assert judge_realbug("R4", good)
    assert not judge_realbug("R4", "解码速度慢")


def test_judge_r5_race():
    good = ("_process_exited 可能在 _connect_pipes 之前触发，p.pipe 为 None，"
            "close() 抛 AttributeError；并发竞态。")
    assert judge_realbug("R5", good)
    assert not judge_realbug("R5", "代码风格不好")


def test_get_bug_unknown():
    import pytest
    with pytest.raises(KeyError):
        get_bug("R99")


def test_b3_hint_has_no_answer_leak():
    """B3 定向提示只能是方法论指令，不得含任何具体缺陷内容。"""
    from experiments.run_realbugs import B3_HINT
    for forbidden in ("cookie", "authorization", "凭据泄露", "sql 注入", "sql注入",
                      "内存", "竞态", "bomb", "重试", "隧道"):
        assert forbidden not in B3_HINT.lower(), forbidden
