#!/usr/bin/env python3
"""ailang 内核的命令行封装（仅用 stdlib，无额外依赖）。

用法见 SKILL.md。内核地址可用 AILANG_KERNEL_URL 覆盖，默认 http://127.0.0.1:8765。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

KERNEL_URL = os.environ.get("AILANG_KERNEL_URL", "http://127.0.0.1:8765").rstrip("/")


def _post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        KERNEL_URL + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"kernel HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"cannot reach ailang kernel at {KERNEL_URL}: {exc}; "
            "start it with `ailang-server`"
        ) from exc


def _health() -> dict:
    try:
        with urllib.request.urlopen(KERNEL_URL + "/health", timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - 给用户清晰提示
        raise RuntimeError(f"kernel not reachable at {KERNEL_URL}: {exc}") from exc


def cmd_parse(args: argparse.Namespace) -> None:
    data = _post("/api/parse", {"root": args.root, "max_files": args.max_files})
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_query(args: argparse.Namespace) -> None:
    data = _post(
        "/api/query",
        {"root": args.root, "field": args.field, "op": args.op, "value": args.value},
    )
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_check_drift(args: argparse.Namespace) -> None:
    with open(args.snapshot, encoding="utf-8") as fh:
        payload = json.load(fh)
    # 快照文件可以是 {"observed_source_hash": ..., "snapshots": [...]} 或直接列表
    if isinstance(payload, list):
        payload = {"snapshots": payload}
    if getattr(args, "root", None):
        payload["root"] = args.root
    data = _post("/api/check-drift", payload)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_status(args: argparse.Namespace) -> None:
    print(json.dumps(_health(), ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="ailang kernel CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("parse", help="解析项目为语义层草案")
    sp.add_argument("root", help="项目根目录绝对路径")
    sp.add_argument("--max-files", type=int, default=500)
    sp.set_defaults(func=cmd_parse)

    sq = sub.add_parser("query", help="结构化查询")
    sq.add_argument("--root", default=None, help="已解析的 root；省略用最近缓存")
    sq.add_argument("--field", required=True, choices=["function_name", "dependencies", "effects"])
    sq.add_argument("--op", required=True, choices=["equals", "contains"])
    sq.add_argument("--value", required=True)
    sq.set_defaults(func=cmd_query)

    sd = sub.add_parser("check-drift", help="检查语义层漂移")
    sd.add_argument("--snapshot", required=True, help="快照 JSON 文件")
    sd.add_argument("--root", default=None)
    sd.set_defaults(func=cmd_check_drift)

    ss = sub.add_parser("status", help="检查内核健康")
    ss.set_defaults(func=cmd_status)
    return p


def main() -> None:
    args = build_parser().parse_args()
    try:
        args.func(args)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
