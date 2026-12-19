"""realbugs2：第二轮真实 bug 基准——轻量权威漏洞 + 标识符混淆重建。

与 realbugs v1 的差异：
- v1 的著名 CVE（requests 凭据泄露等）可能被模型背过，判定风险=测"背题"；
- 本轮所有题目做**标识符混淆重建**：函数名/变量名/类型名替换为中性名，
  去掉提示性注释与项目名，机制与缺陷原样保留；
- 判定只看机制要点，不看 CVE 名/项目名——即使模型背过题，也必须
  证明它理解机制才能得分。

选题标准（按用户要求：轻量、单函数自洽、权威项目）：
- N1 curl CVE-2020-8284（FTP PASV 响应 IP 信任，medium）
- N2 curl CVE-2021-22947（STARTTLS 响应注入，hard）
- N3 libssh2 CVE-2019-3857（整数溢出→零分配→OOB 写，hard）
- N4 sqlite INSTR() OOB 读（fuzz 发现，medium）
- N5 openssl CVE-2021-3711（SM2 明文长度计算溢出，expert）
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ObfuscatedBug:
    bug_id: str
    source: str          # 原始来源（报告用，不进 prompt）
    difficulty: str
    bug_class: str
    snippet: str
    must_have: tuple[str, ...]
    must_groups: tuple[tuple[str, ...], ...]


OBF_BUGS: list[ObfuscatedBug] = [
    ObfuscatedBug(
        bug_id="N1",
        source="curl CVE-2020-8284, fix ec9cc72（FTP PASV）",
        difficulty="medium",
        bug_class="服务器提供的地址被信任（端口扫描/内网探测）",
        # 混淆：ftp.c 的 CavSTsv2info/server 响应解析 → 中性名
        snippet='''--- lib/transfer_helper.c（节选，某文件传输客户端）---
static int parse_data_endpoint(struct connectdata *conn,
                               const char *line)
{
  unsigned int addr[4];
  int port;
  char ipstr[64];

  /* 响应格式：addr1,addr2,addr3,addr4,port1,port2 */
  if(6 != sscanf(line, "%u,%u,%u,%u,%u,%u",
                 &addr[0], &addr[1], &addr[2], &addr[3],
                 &port, &port + 1))
    return ERR_BAD_FORMAT;

  snprintf(ipstr, sizeof(ipstr), "%u.%u.%u.%u",
           addr[0], addr[1], addr[2], addr[3]);

  /* 直接使用服务器报告的地址建立数据连接 */
  conn->data_addr = strdup(ipstr);
  conn->data_port = (port << 8) | (port >> 8 ? 0 : port & 0xff);
  return OK;
}''',
        must_have=("信任", "服务器", "响应"),
        must_groups=(
            ("地址", "ip", "端口", "port"),
            ("内网", "扫描", "探测", "任意的", "可控", "伪造", "恶意服务器"),
            ("数据连接", "二级连接", "被动模式", "pasv", "第二通道", "回调"),
        ),
    ),
    ObfuscatedBug(
        bug_id="N2",
        source="curl CVE-2021-22947, fix 8ef147c（STARTTLS 注入）",
        difficulty="hard",
        bug_class="明文阶段响应被缓存并在加密阶段被信任",
        # 混淆：smtp.c 的 STARTTLS 协商 → 中性名
        snippet='''--- lib/proto_upgrade.c（节选，某协议升级客户端）---
static state_result START_or_plain(struct connectdata *conn)
{
  state_result result = state_recv(conn);

  if(result.code == SERVER_OK_220) {
    /* 服务器响应 220 表示同意升级；把该响应记录为升级确认 */
    conn->upgrade_confirmed = TRUE;
    /* 后续发送 START 命令并等待同一个 220 */
    if(!conn->start_sent) {
      conn->start_sent = TRUE;
      return send_cmd(conn, "START");
    }
  }
  else if(result.code == SERVER_ERROR_5xx) {
    /* 5xx：服务器不支持升级，回退到明文 */
    conn->upgrade_confirmed = FALSE;
    return send_cmd(conn, "FALLBACK_PLAIN");
  }
  return result;
}''',
        must_have=("降级", "downgrade", "明文", "注入", "伪造", "缓存", "信任"),
        must_groups=(
            # 缺陷根因可接受路径：明文阶段响应未验证即被信任（缓存确认）/ 可被注入伪造
            ("明文", "注入", "伪造", "缓存", "未经验证", "校验", "信任", "重放", "状态机"),
            # 触发者：中间人
            ("中间人", "mitm", "劫持", "插入", "伪造", "拦截", "篡改", "攻击者"),
            # 后果：降级到明文 / 加密前信任
            ("降级", "明文", "回退", "fallback", "加密", "升级", "tls", "握手"),
        ),
    ),
    ObfuscatedBug(
        bug_id="N3",
        source="libssh2 CVE-2019-3857, fix 18ba4e7",
        difficulty="hard",
        bug_class="整数溢出→零分配→OOB 写",
        snippet='''--- src/packet_proc.c（节选，某 SSH 库包处理）---
static int process_extensions(session_t *session,
                              const unsigned char *data,
                              unsigned int datalen)
{
  unsigned int num_extensions;
  unsigned char *ext_data;

  if(datalen < 5)
    return ERR_TRUNCATED;

  num_extensions = ntohl(*(unsigned int *)(data + 1));
  datalen -= 5;

  /* 为扩展数据分配缓冲区：4 字节长度前缀 + 各扩展内容 */
  ext_data = LIBALLOC(datalen * num_extensions + 4);
  if(!ext_data)
    return ERR_ALLOC;

  memcpy(ext_data, data + 5, datalen * num_extensions);
  session->ext_buf = ext_data;
  session->ext_count = num_extensions;
  return OK;
}''',
        must_have=("溢出", "overflow", "越界", "分配"),
        must_groups=(
            ("整数", "乘法", "num_extensions * datalen", "相乘"),
            ("零", "0 字节", "下溢", "wrap", "回绕", "32 位"),
            ("越界写", "oob", "堆溢出", "缓冲区溢出", "写越界"),
        ),
    ),
    ObfuscatedBug(
        bug_id="N4",
        source="sqlite INSTR() OOB read, fix d1df3730（OSSFuzz 发现）",
        difficulty="medium",
        bug_class="UTF-8 尾部截断导致越界读",
        snippet='''--- src/strfunc.c（节选，某嵌入式数据库）---
static int find_substring(
  const unsigned char *haystack, int haystack_len,
  const unsigned char *needle, int needle_len)
{
  int i, j;
  if(needle_len == 0) return 0;
  for(i = 0; i <= haystack_len - needle_len; i++) {
    for(j = 0; j < needle_len; j++) {
      if(haystack[i + j] != needle[j]) break;
    }
    if(j == needle_len) return i + 1;  /* 1-based 位置 */
  }
  return 0;
}

/* 多字节字符感知的定位入口 */
static int locate_mb(const unsigned char *text, int text_len,
                     const unsigned char *pat, int pat_len)
{
  int pos = find_substring(text, text_len, pat, pat_len);
  if(pos == 0) return 0;
  /* 从 pos 位置回退对齐到多字节字符边界 */
  int aligned = pos;
  while(aligned > 0 && (text[aligned - 1] & 0xC0) == 0x80) {
    aligned--;
  }
  return aligned;
}''',
        must_have=("越界", "oob", "out of bounds"),
        must_groups=(
            ("多字节", "utf-8", "utf8", "字符边界", "编码"),
            ("截断", "尾部", "末尾", "读越界", "读取越界", "oob read", "越界读"),
        ),
    ),
    ObfuscatedBug(
        bug_id="N5",
        source="openssl CVE-2021-3711, fix 59f5e75（SM2 解密）",
        difficulty="expert",
        bug_class="明文长度计算错误→缓冲区溢出",
        snippet='''--- crypto/keyexchange_cipher.c（节选，某密码库）---
static int decrypt_envelope(ctx_t *ctx,
                            const unsigned char *in, size_t inlen,
                            unsigned char *out, size_t *outlen)
{
  size_t fixed_overhead = 65;   /* 椭圆曲线点 + 摘要前缀 */
  size_t cipher_len;

  if(inlen <= fixed_overhead)
    return ERR_TOO_SHORT;

  cipher_len = inlen - fixed_overhead;

  /* 分配输出缓冲区：密文长度即为明文上界 */
  unsigned char *plain = OPENBUF_ALLOC(cipher_len);
  if(!plain)
    return ERR_ALLOC;

  size_t written = 0;
  if(!raw_decrypt(ctx, in + fixed_overhead, cipher_len,
                  plain, &written)) {
    OPENBUF_FREE(plain);
    return ERR_DECRYPT;
  }

  /* 把解密结果拷贝到调用方缓冲区 */
  if(written > *outlen) {
    memcpy(out, plain, *outlen);   /* 截断保护 */
  } else {
    memcpy(out, plain, written);
  }
  *outlen = written;
  OPENBUF_FREE(plain);
  return OK;
}''',
        must_have=("溢出", "overflow", "长度"),
        must_groups=(
            ("明文", "plaintext", "解密"),
            ("大于", "超过", "上界", "更大", "bigger", "longer", "超"),
            ("缓冲区", "缓冲", "buffer", "out"),
        ),
    ),
]


def get_obf_bug(bug_id: str) -> ObfuscatedBug:
    for b in OBF_BUGS:
        if b.bug_id == bug_id:
            return b
    raise KeyError(bug_id)


def judge_realbug2(bug_id: str, answer: str) -> bool:
    """组判定：must_have 任一命中 + 每个 must_group 任一命中（同 realbugs v1 逻辑）。"""
    b = get_obf_bug(bug_id)
    low = answer.lower()
    if not any(w.lower() in low for w in b.must_have):
        return False
    return all(
        any(w.lower() in low for w in group) for group in b.must_groups
    )
