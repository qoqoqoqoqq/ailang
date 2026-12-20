#!/usr/bin/env python3
"""Command-line wrapper around the ailang kernel (stdlib only, no extra dependencies).

See SKILL.md for usage. Override the kernel address with AILANG_KERNEL_URL;
default http://127.0.0.1:8765.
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
    """CLI JSON argument: a leading @ reads a file; otherwise treat as inline JSON."""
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
    except Exception as exc:  # noqa: BLE001 - give the user a clear message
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
    # The snapshot file may be {"observed_source_hash": ..., "snapshots": [...]} or a plain list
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

    sp = sub.add_parser("parse", help="parse a project into a semantic layer draft")
    sp.add_argument("root", help="absolute path of the project root")
    sp.add_argument("--max-files", type=int, default=500)
    sp.set_defaults(func=cmd_parse)

    sq = sub.add_parser("query", help="structured query")
    sq.add_argument("--root", default=None, help="a parsed root; omit to use the most recent cache")
    sq.add_argument("--field", required=True, choices=["function_name", "dependencies", "effects"])
    sq.add_argument("--op", required=True, choices=["equals", "contains"])
    sq.add_argument("--value", required=True)
    sq.set_defaults(func=cmd_query)

    sd = sub.add_parser("check-drift", help="check semantic layer drift")
    sd.add_argument("--snapshot", required=True, help="snapshot JSON file")
    sd.add_argument("--root", default=None)
    sd.set_defaults(func=cmd_check_drift)

    sy = sub.add_parser("symbols", help="compare two symbol versions (renamed/moved/drifted/added/removed)")
    sy.add_argument(
        "--before",
        required=True,
        help="old symbol set JSON (@file or inline; list[id] or {id: fingerprint_tokens})",
    )
    sy.add_argument("--after", required=True, help="new symbol set JSON, same format as before")
    sy.set_defaults(func=cmd_symbols)

    se = sub.add_parser("effect-rules", help="view externalized effect rules, or match a call name")
    se.add_argument(
        "--match",
        default=None,
        metavar="CALL_NAME",
        help="match effects for the given call name; omit to list all rules",
    )
    se.set_defaults(func=cmd_effect_rules)

    sr = sub.add_parser("drift-report", help="drift report + assertions + timeline + SARIF")
    sr.add_argument(
        "--snapshots", required=True, help="snapshot JSON (@file or inline list)"
    )
    sr.add_argument("--observed-source-hash", default=None, help="global independently observed fingerprint")
    sr.add_argument(
        "--per-file-observed", default=None, help="per-file current hash JSON (@file or inline)"
    )
    sr.add_argument("--at-utc", default=None, help="optional timestamp (ISO string)")
    sr.add_argument(
        "--no-fail-on-any-drift",
        dest="fail_on_any_drift",
        action="store_false",
        default=True,
        help="disable the 'fail on any drift' assertion",
    )
    sr.add_argument("--max-drifts", type=int, default=None, help="assertion on the drift count ceiling")
    sr.set_defaults(func=cmd_drift_report)

    sl = sub.add_parser("ledger", help="contract trust reconciliation (three-state/vacuous/anti-cheating)")
    sl.add_argument("--contract", required=True, help="current contract JSON (@file or inline)")
    sl.add_argument(
        "--verifier-environments",
        default=None,
        help="obligation name → verifier environment JSON (null=skipped, missing=unknown)",
    )
    sl.add_argument(
        "--before", default=None, help="pre-fix contract JSON (enables anti-cheating weakening detection)"
    )
    sl.add_argument(
        "--no-strict",
        dest="strict",
        action="store_false",
        default=True,
        help="disable strict mode (ASSUMED obligations are treated as ERROR)",
    )
    sl.set_defaults(func=cmd_ledger)

    ss = sub.add_parser("status", help="check kernel health")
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
