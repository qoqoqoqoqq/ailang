"""导出本地遥测指标 —— 由用户自愿运行并分享。

本脚本只读取本地 ``~/.ailang/telemetry.jsonl``，不联网、不上传。
导出的 JSON 仅含匿名运行指标（事件名/耗时/成功与否/错误码/模型/token），
不含源码、文件路径、题干、答案或 API key。请自行检查后再决定是否分享。

用法::

    python experiments/export_telemetry.py              # 打印到 stdout
    python experiments/export_telemetry.py -o out.json  # 写到文件
    python experiments/export_telemetry.py --clear      # 导出后清空本地记录
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from ailang.telemetry import TelemetryStore  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="导出本地匿名遥测指标")
    parser.add_argument("-o", "--output", help="输出 JSON 文件路径；省略则打印到 stdout")
    parser.add_argument("--clear", action="store_true", help="导出后清空本地记录")
    args = parser.parse_args()

    store = TelemetryStore()
    events = store.export()
    payload = {
        "note": "anonymous local-only runtime metrics; no source/path/answer/api-key",
        "count": len(events),
        "events": events,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)

    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"已导出 {len(events)} 条到 {args.output}")
    else:
        print(text)

    if args.clear:
        removed = store.clear()
        print(f"已清空本地记录 {removed} 条")


if __name__ == "__main__":
    main()
