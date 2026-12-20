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


def _get(path: str) -> dict:
    try:
        with urllib.request.urlopen(KERNEL_URL + path, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"kernel HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"cannot reach ailang kernel at {KERNEL_URL}: {exc}; "
            "start it with `ailang-server`"
        ) from exc


def _load_json_arg(value: str):
    """命令行 JSON 参数：以 @ 开头读文件，否则当作内联 JSON 字符串。"""
    try:
        if value.startswith("@"):
            with open(value[1:], encoding="utf-8") as fh:
                return json.load(fh)
        return json.loads(value)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"invalid JSON argument {value!r}: {exc}") from exc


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


def cmd_symbols(args: argparse.Namespace) -> None:
    before = _load_json_arg(args.before)
    after = _load_json_arg(args.after)
    data = _post("/api/symbols", {"before": before, "after": after})
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_effect_rules(args: argparse.Namespace) -> None:
    if args.match:
        data = _post("/api/effect-rules/match", {"call_name": args.match})
    else:
        data = _get("/api/effect-rules")
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_drift_report(args: argparse.Namespace) -> None:
    payload: dict = {"snapshots": _load_json_arg(args.snapshots)}
    if args.observed_source_hash is not None:
        payload["observed_source_hash"] = args.observed_source_hash
    if args.per_file_observed is not None:
        payload["per_file_observed"] = _load_json_arg(args.per_file_observed)
    if args.at_utc is not None:
        payload["at_utc"] = args.at_utc
    payload["fail_on_any_drift"] = args.fail_on_any_drift
    if args.max_drifts is not None:
        payload["max_drifts"] = args.max_drifts
    data = _post("/api/drift-report", payload)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_ledger(args: argparse.Namespace) -> None:
    payload: dict = {
        "contract": _load_json_arg(args.contract),
        "strict": args.strict,
    }
    if args.verifier_environments is not None:
        payload["verifier_environments"] = _load_json_arg(args.verifier_environments)
    if args.before is not None:
        payload["before"] = _load_json_arg(args.before)
    data = _post("/api/ledger", payload)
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

    sy = sub.add_parser("symbols", help="对比两版符号（重命名/移动/漂移/增删）")
    sy.add_argument(
        "--before",
        required=True,
        help="旧版符号 JSON（@file 或内联；list[id] 或 {id: fingerprint_tokens}）",
    )
    sy.add_argument("--after", required=True, help="新版符号 JSON，格式同 before")
    sy.set_defaults(func=cmd_symbols)

    se = sub.add_parser("effect-rules", help="查看外置 effect 规则，或匹配调用名")
    se.add_argument(
        "--match",
        default=None,
        metavar="CALL_NAME",
        help="给定调用名按规则匹配 effect；省略则列出全部规则",
    )
    se.set_defaults(func=cmd_effect_rules)

    sr = sub.add_parser("drift-report", help="漂移报告 + 断言 + 时间线 + SARIF")
    sr.add_argument(
        "--snapshots", required=True, help="快照 JSON（@file 或内联 list）"
    )
    sr.add_argument("--observed-source-hash", default=None, help="全局独立观测指纹")
    sr.add_argument(
        "--per-file-observed", default=None, help="逐文件当前哈希 JSON（@file 或内联）"
    )
    sr.add_argument("--at-utc", default=None, help="可选时间戳（ISO 字符串）")
    sr.add_argument(
        "--no-fail-on-any-drift",
        dest="fail_on_any_drift",
        action="store_false",
        default=True,
        help="关闭『有任何漂移即失败』断言",
    )
    sr.add_argument("--max-drifts", type=int, default=None, help="漂移数上限断言")
    sr.set_defaults(func=cmd_drift_report)

    sl = sub.add_parser("ledger", help="契约可信对账（三态/空洞/反作弊）")
    sl.add_argument("--contract", required=True, help="当前契约 JSON（@file 或内联）")
    sl.add_argument(
        "--verifier-environments",
        default=None,
        help="义务名→验证环境 JSON（null=skipped，缺省=unknown）",
    )
    sl.add_argument(
        "--before", default=None, help="修复前契约 JSON（提供时做反作弊放宽检测）"
    )
    sl.add_argument(
        "--no-strict",
        dest="strict",
        action="store_false",
        default=True,
        help="关闭严格模式（仅假定义务视为 ERROR）",
    )
    sl.set_defaults(func=cmd_ledger)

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
