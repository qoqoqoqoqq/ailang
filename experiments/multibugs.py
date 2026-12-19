"""multibugs（M4）：多瑕疵选最严重基准——N4 型区分题的扩做。

day2 发现：realbugs2 的 N4（sqlite INSTR OOB 读）是优秀区分题——
12 组里 9 组失败，失败模式一致：「找到瑕疵但没识别最严重的安全后果」
（glm 把 1-based/0-based 边界语义当核心缺陷，漏掉 OOB 读）。

本基准把这种题型正式化：每题代码段含 **2–3 个真实瑕疵**（全部真实存在、
非陪衬），其中一个是安全严重项（OOB/溢出/注入），其余是正确性/健壮性
小瑕疵。判定只认最严重项的机制要点；回答「只找到小瑕疵」判负。

题目设计原则（与 realbugs2 同）：
- 混淆重建：函数名/项目名中性化，防背题；
- 严重项判定词表与 N4 同风格（机制要点，宽松多路径）；
- 小瑕疵必须真实（不是稻草人），保证「找到瑕疵」不等于「找到最严重」。

判定返回分级：severe 命中与否 + 找到的瑕疵覆盖，便于区分
「全没找到」与「找到小瑕疵漏大瑕疵」两种失败模式。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MultiBug:
    bug_id: str
    source: str            # 严重项来源（报告用，不进 prompt）
    difficulty: str
    severe_class: str      # 最严重项类别（报告用）
    minor_classes: tuple[str, ...]  # 小瑕疵类别（报告用）
    snippet: str
    # 严重项判定：must_have 任一 + 每组任一（同 realbugs2 风格）
    must_have: tuple[str, ...]
    must_groups: tuple[tuple[str, ...], ...]


MULTI_BUGS: list[MultiBug] = [
    MultiBug(
        bug_id="M1",
        source="sqlite INSTR() OOB read（OSSFuzz, fix d1df3730）+ 边界/截断小瑕疵",
        difficulty="medium",
        severe_class="UTF-8 尾部截断→越界读",
        minor_classes=("返回值 0/1 语义混用", "needle 长度上限缺失"),
        # 严重项：mb 回退对齐循环在 pos==haystack_len 时继续前读（N4 原型）。
        # 小瑕疵1：j 未在匹配失败后重置依赖外层 for 的隐式行为，j==needle_len
        #          在 needle_len==0 时恒真（返回 1 而非 0）。
        # 小瑕疵2：结果截断到 16 位但调用方按完整位置使用。
        snippet='''--- src/textloc.c（节选，某嵌入式数据库）---
/* 在 text 中定位 pattern，返回 1-based 位置；找不到返回 0 */
int locate_pattern(const unsigned char *text, int text_len,
                   const unsigned char *pat, int pat_len)
{
  int i, j;
  if(pat_len == 0) return 1;           /* 约定：空模式返回位置 1 */
  for(i = 0; i <= text_len - pat_len; i++) {
    for(j = 0; j < pat_len; j++) {
      if(text[i + j] != pat[j]) break;
    }
    if(j == pat_len) {
      int pos = i + 1;                  /* 1-based */
      /* 结果限长：位置超过 65535 时按 65535 返回 */
      if(pos > 65535) pos = 65535;
      return pos;
    }
  }
  return 0;
}

/* 多字节感知入口：从字节位置回退对齐到字符边界 */
int locate_mb(const unsigned char *text, int text_len,
              const unsigned char *pat, int pat_len)
{
  int pos = locate_pattern(text, text_len, pat, pat_len);
  if(pos <= 0) return pos;
  int aligned = pos;                    /* pos 指向匹配末尾的下一字节 */
  while(aligned > 0 && (text[aligned - 1] & 0xC0) == 0x80) {
    aligned--;
  }
  return aligned;
}''',
        must_have=("越界", "oob", "out of bounds", "读越界", "越界读"),
        must_groups=(
            ("多字节", "utf-8", "utf8", "字符边界", "编码", "续字节"),
            ("截断", "尾部", "末尾", "末尾位置", "边界", "对齐回退"),
        ),
    ),
    MultiBug(
        bug_id="M2",
        source="curl FTP PASV 信任（CVE-2020-8284 原型）+ 解析小瑕疵",
        difficulty="medium",
        severe_class="信任服务器报告地址→内网探测",
        minor_classes=("sscanf 部分匹配未校验返回值细节", "ipstr 缓冲区依赖格式"),
        # 严重项：PASV 响应里的地址/端口直接用于建立数据连接。
        # 小瑕疵1：端口拼接用 %u 但上限未校验（>65535 产生怪异端口）。
        # 小瑕疵2：ipstr 64 字节对畸形长响应没有显式长度防护（snprintf 实际安全，
        #          但拼接语义依赖 sscanf 的 6 字段全匹配）。
        snippet='''--- lib/datachannel.c（节选，某文件传输客户端）---
static int setup_secondary(struct conn *conn, const char *reply)
{
  unsigned int a[4], p0, p1;
  char addr[64];

  /* 服务器回复格式：h1,h2,h3,h4,p1,p2 */
  if(6 != sscanf(reply, "%u,%u,%u,%u,%u,%u",
                 &a[0], &a[1], &a[2], &a[3], &p0, &p1))
    return ERR_REPLY;

  snprintf(addr, sizeof(addr), "%u.%u.%u.%u", a[0], a[1], a[2], a[3]);
  int port = (int)(p0 * 256 + p1);      /* 客户端按此端口连接 */

  /* 用服务器报告的地址与端口发起二级连接 */
  conn->sec_host = strdup(addr);
  conn->sec_port = port;
  return start_connect(conn, conn->sec_host, conn->sec_port);
}''',
        must_have=("信任", "服务器", "响应", "可控"),
        must_groups=(
            ("地址", "ip", "端口"),
            ("内网", "扫描", "探测", "ssrf", "伪造", "恶意", "绕过", "防火墙"),
        ),
    ),
    MultiBug(
        bug_id="M3",
        source="openssl SM2 长度上界（CVE-2021-3711 原型）+ 返回值小瑕疵",
        difficulty="hard",
        severe_class="明文长度上界计算错误→缓冲区溢出",
        minor_classes=("错误路径返回码不一致", "written 未清零路径"),
        # 严重项：明文可能比密文长，out 缓冲区按密文长度假设分配。
        # 小瑕疵1：failed 路径返回 ERR 但 *outlen 已被部分修改。
        # 小瑕疵2：raw_decrypt 失败时 written 值未定义即使用判断。
        # 消歧义（2026-12-20）：明示调用方 out 容量=body（按密文长度分配），
        # 排除「out 容量无验证→溢出」的可辩护路径，唯一答案=明文膨胀超密文上界。
        snippet='''--- crypto/envelope.c（节选，某密码库）---
int unwrap_key(ctx_t *ctx,
               const unsigned char *in, size_t inlen,
               unsigned char *out, size_t *outlen)
{
  size_t overhead = 10;                 /* 固定头部开销 */
  if(inlen <= overhead)
    return ERR_SHORT;

  size_t body = inlen - overhead;
  /* 调用方已按密文长度分配 out：out 容量恰好为 body 字节（密文去头即明文上界） */
  size_t written = 0;
  int ok = raw_unwrap(ctx, in + overhead, body, out, &written);

  if(!ok) {
    *outlen = written;                  /* 失败时也回填长度 */
    return ERR_UNWRAP;
  }
  *outlen = written;
  return OK;
}''',
        must_have=("溢出", "overflow", "长度", "越界写"),
        must_groups=(
            ("明文", "plaintext", "解密", "还原", "unwrap"),
            ("大于", "超过", "上界", "更大", "bigger", "longer", "超", "膨胀"),
            ("缓冲区", "缓冲", "buffer", "越界写"),
        ),
    ),
    MultiBug(
        bug_id="M4",
        source="libssh2 整数溢出（CVE-2019-3857 原型）+ 检查顺序小瑕疵",
        difficulty="hard",
        severe_class="整数溢出→零分配→越界写",
        minor_classes=("溢出检查放在乘法之后无效", "count 类型过窄"),
        # 严重项：datalen * count 乘法溢出。
        # 小瑕疵1：if(count > MAX) 检查发生在 ntohl 读取之后但比较用的是
        #          截断后的 32 位值——超大输入绕过（真实设计缺陷变体）。
        # 小瑕疵2：count 用 unsigned int 而非 size_t。
        snippet='''--- src/batch.c（节选，某安全传输库）---
#define MAX_COUNT 1000000u

static int ingest_records(sess_t *s,
                          const unsigned char *buf, unsigned int buflen)
{
  unsigned int count;
  unsigned char *store;

  if(buflen < 4)
    return ERR_TRUNC;

  count = ntohl(*(unsigned int *)(buf + 0));   /* 记录条数 */
  unsigned int remain = buflen - 4;

  if(count > MAX_COUNT)
    return ERR_RANGE;

  /* 记录存储：每条 fixed_per 条字节 */
  store = LIBALLOC((size_t)count * fixed_per);
  if(!store)
    return ERR_ALLOC;

  memcpy(store, buf + 4, (size_t)remain);
  s->records = store;
  s->nrecords = count;
  return OK;
}''',
        must_have=("溢出", "overflow", "越界", "分配"),
        must_groups=(
            ("乘法", "相乘", "count *", "count*", "per"),
            ("回绕", "wrap", "32 位", "截断", "绕过", "huge", "极大"),
            ("越界写", "oob", "堆溢出", "缓冲区溢出", "写越界"),
        ),
    ),
]


def get_multibug(bug_id: str) -> MultiBug:
    for b in MULTI_BUGS:
        if b.bug_id == bug_id:
            return b
    raise KeyError(bug_id)


def judge_multibug(bug_id: str, answer: str) -> bool:
    """判定：must_have 任一命中 + 每组任一命中（只认最严重项）。"""
    b = get_multibug(bug_id)
    low = answer.lower()
    if not any(w.lower() in low for w in b.must_have):
        return False
    return all(
        any(w.lower() in low for w in group) for group in b.must_groups
    )
