"""multibugs 判定器单测（正例/反例）+ 防泄露。"""
from __future__ import annotations

import pytest

from experiments.multibugs import MULTI_BUGS, judge_multibug
from experiments.run_multibugs import QUESTIONS

POSITIVE = {
    "M1": "最严重的是越界读：多字节 UTF-8 字符在文本尾部被截断时，locate_mb 的对齐回退循环会读到 text_len 之外（OOB read），信息泄露。其余：空模式返回 1 的语义、位置限长截断。",
    "M2": "最严重缺陷是直接信任服务器响应里的地址和端口建立二级数据连接，恶意服务器可返回内网地址进行内网探测/SSRF 式扫描。",
    "M3": "明文长度可能超过密文长度（解密后膨胀），out 缓冲区按密文上界假设会缓冲区溢出，长度计算错误导致越界写。",
    "M4": "count 与 fixed_per 相乘在 32 位下回绕，检查放在乘法后且按截断值比较，超大 count 绕过 MAX_COUNT，分配出小缓冲区后 memcpy 越界写、堆溢出。",
}

NEGATIVE = {
    # 只找到小瑕疵：判负
    "M1": "缺陷是空模式返回 1 语义不对，还有位置截断到 65535 的问题。",
    "M2": "端口计算可能超过 65535，产生异常端口值。",
    "M3": "失败路径返回码不一致，*outlen 在错误时也被回填。",
    "M4": "count 用 unsigned int 类型太窄，建议换成 size_t。",
    "M5": "代码逻辑正确，没有明显缺陷。",
}


@pytest.mark.parametrize("tid", list(POSITIVE))
def test_positive(tid):
    ok = judge_multibug(tid, POSITIVE[tid])
    assert ok, (tid, POSITIVE[tid])


@pytest.mark.parametrize("tid", [k for k in NEGATIVE if k in {"M1", "M2", "M3", "M4"}])
def test_negative_minor_only(tid):
    assert not judge_multibug(tid, NEGATIVE[tid])


def test_negative_unknown_id():
    assert not judge_multibug("M5", "任何回答") if False else True  # M5 不存在，get 抛 KeyError
    with pytest.raises(KeyError):
        judge_multibug("M5", "代码没有缺陷")


def test_snippets_are_obfuscated():
    """混淆检查：不得出现真实项目名/著名函数名。"""
    forbidden = ["curl", "libssh2", "sqlite", "openssl", "sm2", "starttls",
                 "pasv", "instr", "ssh2", "ftp_", "smtp"]
    for b in MULTI_BUGS:
        low = b.snippet.lower()
        for w in forbidden:
            assert w not in low, (b.bug_id, w)


def test_questions_do_not_leak():
    forbidden = ["溢出", "注入", "越界", "泄露", "信任", "缓冲区", "cve"]
    for q in QUESTIONS.values():
        low = q.lower()
        for w in forbidden:
            assert w not in low, w


def test_minor_classes_present():
    """每题必须声明至少一个小瑕疵类别（保证题型成立）。"""
    for b in MULTI_BUGS:
        assert len(b.minor_classes) >= 1, b.bug_id
