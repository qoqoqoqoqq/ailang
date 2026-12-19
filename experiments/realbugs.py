"""真实 bug 基准（realbugs）：来自开源项目历史 CVE/修复 commit 的修复前代码。

与 variants.py 的本质区别：
- 变体题给「原版 + 变体」相邻 diff，模型可对比出 bug——已证明太容易（三组全对）；
- 本基准只给**修复前的带 bug 代码**，不给修复后版本，模型必须自己发现缺陷。
  这才是对"语义机制推理价值"的有效测试。

难度分档（按发现缺陷所需的推理深度）：
- medium：缺陷在局部可见（数据放大/越界），需要领域知识联系后果；
- hard：缺陷需要跨概念联系（header 生命周期 × 重定向/隧道语义 × SQL 生成）；
- expert：缺陷是并发/重入竞态，单看代码"看起来正确"。

每个 bug 的元数据：snippet（修复前代码）、judge 所需要点、难度。
语义层条目只标符号与 effect，不写缺陷结论。来源 commit 见 SOURCE 列。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RealBug:
    bug_id: str
    project: str
    source: str          # 修复 commit / advisory
    difficulty: str      # medium / hard / expert
    bug_class: str       # 缺陷类别（给报告用，不进 prompt）
    snippet: str         # 修复前代码
    # 判定要点（类别词表，judge 用；不给模型）：
    must_have: tuple[str, ...]      # 每组至少命中一个词
    must_groups: tuple[tuple[str, ...], ...]


REAL_BUGS: list[RealBug] = [
    RealBug(
        bug_id="R1",
        project="psf/requests",
        source="GHSA-j8r2-6x86-q33q / CVE-2023-32681, fix 74ea7cf7",
        difficulty="hard",
        bug_class="凭据泄露（header 生命周期 × 隧道语义）",
        snippet='''--- requests/sessions.py（节选，rebuild_proxies 内部）---
def rebuild_proxies(self, prepared_request, proxies):
    """Prepare headers and proxies for a prepared request."""
    headers = prepared_request.headers
    scheme = urlparse(prepared_request.url).scheme
    new_proxies = resolve_proxies(prepared_request, proxies, self.trust_env)

    if self.trust_env and not self.should_bypass_proxies(prepared_request,
            no_proxy=self.proxies.get("no_proxy") if self.proxies is not None else None):
        env_proxies = get_environ_proxies(prepared_request.url, no_proxy=no_proxy_arg)
        for k, v in env_proxies.items():
            new_proxies.setdefault(k, v)

    proxy = new_proxies.get(scheme)
    if proxy:
        for k, v in iter_for_rebuild(proxy):
            if k.lower() == "authorization":
                headers.pop(k, None)

    if "Proxy-Authorization" in headers:
        del headers["Proxy-Authorization"]

    username, password = None, None

    # Extract username and password from proxy URL if present.
    if proxy:
        username, password = get_auth_from_url(proxy)

    if username and password:
        headers["Proxy-Authorization"] = _basic_auth_str(username, password)

    return new_proxies''',
        must_have=("泄露", "leak", "暴露", "发送", "带上", "携带"),
        must_groups=(
            # 触发场景可接受路径：https 隧道 / 环境代理与显式代理混合 / 带凭据代理+重定向换主机
            ("https", "tls", "ssl", "隧道", "tunnel", "环境变量", "trust_env",
             "显式", "环境代理", "两个代理", "user:pass", "不同主机", "跨主机",
             "另一个主机", "新主机", "带认证的代理", "带凭据", "proxy url"),
            ("proxy-authorization", "proxy_auth", "代理凭据", "代理认证",
             "代理账号", "代理的"),
            ("重定向", "redirect", "代理", "proxy", "第三方", "非预期"),
        ),
    ),
    RealBug(
        bug_id="R2",
        project="urllib3",
        source="GHSA-v845-jxx5-vc9f / CVE-2023-43804, fix 0122035",
        difficulty="hard",
        bug_class="凭据泄露（Cookie × 跨域重定向）",
        snippet='''--- urllib3/util/retry.py（节选，Retry 类定义）---
class Retry(object):
    """A retry object that configures urllib3's retry behavior."""

    RETRY_DEFAULT = object()

    #: Set the default number of retries to 3.
    DEFAULT_ALLOWED_METHODS = frozenset(["HEAD", "GET", "PUT", "DELETE", "OPTIONS", "TRACE"])

    #: A set of HTTP status codes that triggers an exponential backoff.
    RETRY_AFTER_STATUS_CODES = frozenset([413, 429, 503])

    #: Default headers to be used for ``remove_headers_on_redirect``
    DEFAULT_REMOVE_HEADERS_ON_REDIRECT = frozenset(["Authorization"])

    #: Maximum backoff time.
    DEFAULT_BACKOFF_MAX = 120

    def __init__(
        self,
        total=RETRY_DEFAULT,
        ...
        remove_headers_on_redirect=RETRY_DEFAULT,
        ...
    ):
        ...
        self.remove_headers_on_redirect = frozenset(
            h.lower()
            for h in (
                DEFAULT_REMOVE_HEADERS_ON_REDIRECT
                if remove_headers_on_redirect is RETRY_DEFAULT
                else remove_headers_on_redirect
            )
        )''',
        must_have=("cookie",),
        must_groups=(
            ("重定向", "redirect"),
            ("跨域", "跨主机", "不同主机", "cross", "别的域", "新主机", "第三方"),
            ("泄露", "发送", "带上", "携带", "暴露", " stripping", "strip", "保留"),
        ),
    ),
    RealBug(
        bug_id="R3",
        project="django",
        source="CVE-2022-28346, fix 93cae5c",
        difficulty="hard",
        bug_class="SQL 注入（别名 → SQL 拼接）",
        snippet='''--- django/db/models/sql/query.py（节选）---
class Query:
    """A single SQL query."""

    def add_annotation(self, annotation, alias, is_summary=False, select=True):
        """Add a single annotation expression to the Query."""
        annotation = annotation.resolve_expression(
            self, allow_joins=True, reuse=None, summarize=is_summary
        )
        annotation.set_summary_env(self)
        self.append_annotation_masked_names(alias, annotation, select)
        self.annotations[alias] = annotation
        if not select:
            self.annotation_select_mask = None

    def add_extra(self, select, select_params, where, params, tables, order_by):
        """
        Add extra SQL fragments to the query. Fragments are inserted
        verbatim into the generated SQL.
        """
        if select:
            self.extra_select = {}
            if select_params:
                select_params = tuple(select_params)
            else:
                select_params = ()
            for name, entry in select.items():
                entry = str(entry)
                entry_params = []
                pos = entry.find("%s")
                while pos != -1:
                    piece = entry[:pos]
                    param = next(param_iter) if param_iter else None
                    ...
                    entry = entry[pos + 2:]
                    pos = entry.find("%s", pos)
                self.extra_select[name] = (entry, entry_params)''',
        must_have=("注入", "injection", "拼接", "转义", "校验", "白名单"),
        must_groups=(
            ("sql",),
            ("别名", "alias", "select", "annotate", "aggregate", "extra", "key", "字典", "kwargs"),
            ("注入", "injection"),
        ),
    ),
    RealBug(
        bug_id="R4",
        project="python-pillow/Pillow",
        source="CVE-2022-45198 / GHSA-m2vv-5vj5-2hm7, fix PR#6402",
        difficulty="medium",
        bug_class="资源放大（GIF frame extents 超出画布）",
        snippet='''--- PIL/GifImagePlugin.py（节选，GifImageFile._seek 内部）---
def _seek(self, frame, update_image=True):

    ...
    self.dispose = self.dispose_extent = None
    ...
    if self.dispose_extent is not None and update_image:
        self._dispose(...)
    ...
    self.im = ...
    ...

    frame_dispose_extent = None
    while True:

        ...

        elif s[0] == 249:
            # graphic control extension
            s = read(6)
            flags = s[0]
            if flags & 1:
                self.info["transparency"] = s[3]
            self.info["duration"] = i16(s, 1) * 10

            # disposal method
            self.dispose_disposal = (flags & 28) // 4
            ...
        elif s[0] == 255:
            ...
        elif s[0] == 254:
            ...
        elif s[0] == 249:
            ...

        elif s and s[0] == 44:
            # image descriptor
            s = read(9)
            x0, y0 = i16(s, 0), i16(s, 2)
            frame_dispose_extent = x0, y0, i16(s, 4), i16(s, 6)
            ...
            if frame_dispose_extent is not None:
                x0, y0, x1, y1 = frame_dispose_extent
                x1, y1 = x0 + i16(s, 4), y0 + i16(s, 6)
                if (x1 > self.size[0] or y1 > self.size[1]) and update_image:
                    self._size = max(x1, self.size[0]), max(y1, self.size[1])''',
        must_have=("内存", "资源", "放大", "炸弹", "bomb", "耗尽", "oom", "分配", "尺寸"),
        must_groups=(
            ("gif", "帧", "frame", "画布", "canvas", "size"),
            ("超出", "大于", "超过", "expands", "更大", "扩展", "放大", "改写", "扩容"),
        ),
    ),
    RealBug(
        bug_id="R5",
        project="python/cpython",
        source="gh-88050, fix PR#97951 (4116958)",
        difficulty="expert",
        bug_class="并发竞态（pipe 对象生命周期）",
        snippet='''--- Lib/asyncio/base_subprocess.py（节选）---
class BaseSubprocessTransport(transports.SubprocessTransport):

    def __init__(self, loop, protocol, args, **kwargs):
        ...
        self._pipes = kwargs.pop("_pipes")  # dict[int, _UnixSubprocessPipe]
        ...
        self._proc = None
        self._returncode = None
        ...
        self._start()

    def _start(self):
        ...
        self._proc = subprocess.Popen(
            *self._args, **self._kwargs)
        ...
        self._loop.call_soon(self._connect_pipes)

    def _connect_pipes(self):
        # called soon after start; wires pipes into the selector.
        for p in self._pipes.values():
            p.connect()

    def _process_exited(self, returncode):
        """Callback: process exited."""
        if self._returncode is None:
            self._returncode = returncode
            self._proc.returncode = returncode
        self._call(self._protocol.process_exited)
        for p in self._pipes.values():
            p.pipe.close()
        self._try_finish()''',
        must_have=("竞态", "race", "并发", "竞争", "none", "null", "未连接", "还没", "尚未"),
        must_groups=(
            ("pipe", "管道", "close"),
            ("connect", "连接", "初始化", "_connect_pipes", "尚未", "还没", "回调"),
            ("崩溃", "异常", "attributeerror", "错误", "报错", "none"),
        ),
    ),
]


def get_bug(bug_id: str) -> RealBug:
    for b in REAL_BUGS:
        if b.bug_id == bug_id:
            return b
    raise KeyError(bug_id)


def judge_realbug(bug_id: str, answer: str) -> bool:
    """真实 bug 的判定器：按 must_have + must_groups 词表。

    每组 = 判定所需的一个要点维度（类别/根因/后果），组内命中任一词即可。
    """
    b = get_bug(bug_id)
    low = answer.lower()
    if not any(w.lower() in low for w in b.must_have):
        return False
    return all(
        any(w.lower() in low for w in group) for group in b.must_groups
    )
