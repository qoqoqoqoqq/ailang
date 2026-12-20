"""演示用极小 Python 项目：被 ailang 解析/查询/漂移检测的对象。"""


def fetch(url):
    """从远端取数据（含网络 effect）。"""
    return _request(url)


def _request(url):
    """底层请求（演示用，返回占位值）。"""
    return f"data:{url}"


def normalize(raw):
    """清洗输入（纯函数）。"""
    return raw.strip().lower()
