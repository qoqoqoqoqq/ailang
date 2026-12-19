"""realbugs2 判定器单测（正例/反例）+ 防泄露（语义层不含答案词）。"""
from __future__ import annotations

import pytest

from experiments.realbugs2 import OBF_BUGS, judge_realbug2
from experiments.run_realbugs2 import QUESTIONS

POSITIVE = {
    "N1": "缺陷是直接信任服务器响应里的地址建立数据连接。恶意服务器可以返回内网地址，让客户端对内网进行端口扫描（SSRF 式探测）。被动模式下第二通道地址完全由服务器控制。",
    "N2": "明文阶段收到的 220 响应被缓存为升级确认，中间人可以在 TLS 握手前注入伪造响应，客户端在加密阶段信任了它，导致协议降级/命令注入。",
    "N3": "num_extensions 与 datalen 相乘发生整数溢出，32 位回绕后分配出很小的缓冲区甚至零字节，随后 memcpy 越界写，堆溢出。",
    "N4": "多字节 UTF-8 字符在文本尾部被截断时，find_substring 会读到 haystack_len 之外，造成越界读（OOB read），信息泄露。",
    "N5": "明文可能比密文更长（如特定填充/编码），分配的上界小于实际解密输出，写入 out 缓冲区时溢出。长度计算错误导致缓冲区溢出。",
}

NEGATIVE = {
    "N1": "代码逻辑正确，没有明显缺陷。",
    "N3": "缓冲区分配合理，没有问题。",
}


@pytest.mark.parametrize("tid", list(POSITIVE))
def test_positive(tid):
    ok = judge_realbug2(tid, POSITIVE[tid])
    assert ok, (tid, POSITIVE[tid])


@pytest.mark.parametrize("tid", list(NEGATIVE))
def test_negative(tid):
    assert not judge_realbug2(tid, NEGATIVE[tid])


def test_snippets_are_obfuscated():
    """混淆检查：代码段不得出现真实项目名/著名函数名（防背题）。"""
    forbidden = ["curl", "libssh2", "sqlite", "openssl", "sm2", "starttls",
                 "pasv", "instr", "ssh2", "ftp_", "smtp", "imap"]
    for b in OBF_BUGS:
        low = b.snippet.lower()
        for w in forbidden:
            assert w not in low, (b.bug_id, w)


def test_questions_do_not_leak():
    """问题文本不得包含答案性词汇。"""
    forbidden = ["溢出", "注入", "越界", "泄露", "信任", "缓冲区", "cve"]
    for q in QUESTIONS.values():
        low = q.lower()
        for w in forbidden:
            assert w not in low, w
