"""众包 A/B 验证工具链的命令行入口：只编排，不内联任何模型密钥。

用法见 docs/community-ab.md；贡献者适配器模板见 ab_template.py。
三组：A=裸源码、B2=源码+裸符号清单、B=源码+完整 ailang 语义层。

本模块只做编排：加载题库与贡献者适配器 -> build_contexts -> run_ab
-> make_bundle / summarize。模型调用与判定全部来自贡献者适配器，
CLI 自身不读取、不打印、不转存任何 API key。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Callable

from experiments.community.experiment import (
    BUNDLE_FIELDS,
    SCHEMA_VERSION,
    CommunityRecord,
    build_contexts,
    make_bundle,
    run_ab,
    summarize,
)

#: 汇总表固定展示顺序（其余自定义组名排在后面）。
GROUP_ORDER = ("A", "B2", "B")
#: 汇总结果里由 compare_groups 产出的顶层差异字段，不作为组名。
DELTA_KEYS = ("solve_rate_delta", "token_delta", "mean_location_iou_delta")
#: 合法 bundle 记录的字段白名单；prompt / 源码 / 路径一律不得混入。
ALLOWED_RECORD_FIELDS = frozenset(BUNDLE_FIELDS) | {"answer"}


# ── 通用 I/O ────────────────────────────────────────────────────────────────


def _read_json(path: str | Path) -> Any:
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"文件不存在: {p}")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 解析失败 {p}: {exc}") from exc


def _write_json(path: str | Path, payload: Any) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return out


def load_tasks(path: str | Path) -> list[dict[str, Any]]:
    """读取题库 JSON：顶层数组，或形如 {"tasks": [...]} 的对象。"""
    data = _read_json(path)
    tasks = data.get("tasks") if isinstance(data, dict) else data
    if not isinstance(tasks, list):
        raise ValueError("题库 JSON 必须是数组，或含 'tasks' 数组的对象")
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            raise ValueError(f"第 {index + 1} 条任务不是对象")
        if not task.get("task_id"):
            raise ValueError(f"第 {index + 1} 条任务缺少 task_id")
        if "semantic_xml" not in task and "semantic_project_root" not in task:
            raise ValueError(
                f"任务 {task['task_id']} 需提供 semantic_xml 或 semantic_project_root"
            )
    return tasks


def load_adapter(path: str | Path):
    """用 importlib.util 动态加载贡献者适配器，校验 call_model / judge。

    适配器是一个 Python 文件路径，必须提供：
    - call_model(prompt) -> (answer, input_tokens, output_tokens, latency_sec)
    - judge(task_id, answer) -> bool
    """
    p = Path(path).resolve()
    if not p.is_file():
        raise ValueError(f"适配器文件不存在: {p}")
    spec = importlib.util.spec_from_file_location("ailang_community_adapter", p)
    if spec is None or spec.loader is None:
        raise ValueError(f"无法加载适配器: {p}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    call_model = getattr(module, "call_model", None)
    judge = getattr(module, "judge", None)
    if not callable(call_model):
        raise ValueError(
            "适配器必须提供 call_model(prompt) -> "
            "(answer, input_tokens, output_tokens, latency_sec)"
        )
    if not callable(judge):
        raise ValueError("适配器必须提供 judge(task_id, answer) -> bool")
    return call_model, judge


def _semantic_for(
    task: dict[str, Any],
    task_id: str,
    tasks_path: str | Path,
) -> tuple[str, list[str]]:
    """返回 (B 组语义 XML, 可选自动符号清单)。

    优先用题库自带的 semantic_xml（贡献者完全控制，CLI 不做任何处理）。
    否则若给出 semantic_project_root，用 ailang.adapter.parse_project +
    ailang.schema.render_context(inclusion="full") 从项目生成语义层。
    render_context 本身语义无损、不内联函数实现体；这里绝不截断、摘要或
    丢弃字段——避免对源码/语义层做有损压缩（LLMLingua 式压缩是本项目红线）。
    """
    if "semantic_xml" in task:
        return str(task["semantic_xml"] or ""), []

    root = str(task.get("semantic_project_root") or "")
    if not root:
        raise ValueError(f"任务 {task_id} 缺少 semantic_project_root")

    # 延迟导入：用自带 semantic_xml 时无需安装 ailang；只有此处才需要。
    try:
        from ailang.adapter import parse_project
        from ailang.schema import render_context
    except ImportError as exc:  # pragma: no cover - 取决于环境是否 pip install -e .
        raise ValueError(
            "用 semantic_project_root 需要可导入 ailang；"
            "请在项目根用 .venv/bin/python -m experiments.community.cli run ..."
        ) from exc

    project_dir = Path(root)
    if not project_dir.is_absolute():
        # 相对路径先按当前工作目录解析，再按题库文件所在目录解析。
        if not project_dir.exists():
            project_dir = Path(tasks_path).resolve().parent / project_dir
    project_dir = project_dir.resolve()
    if not project_dir.is_dir():
        raise ValueError(f"semantic_project_root 不是目录: {project_dir}")

    draft = parse_project(project_dir)
    semantic_xml = render_context(draft, inclusion="full")
    auto_symbols = sorted({fn.name for fn in draft.functions})
    return semantic_xml, auto_symbols


# ── run ──────────────────────────────────────────────────────────────────────


def cmd_run(args: argparse.Namespace) -> int:
    tasks = load_tasks(args.tasks)
    call_model, judge = load_adapter(args.adapter)

    records: list[CommunityRecord] = []
    for task in tasks:
        task_id = str(task["task_id"])
        question = str(task.get("question", "") or "")
        source_snippet = str(task.get("source_snippet", "") or "")
        symbols = task.get("symbols", []) or []
        if isinstance(symbols, str):
            symbols = [symbols]
        symbols = [str(name) for name in symbols]

        semantic_xml, auto_symbols = _semantic_for(task, task_id, args.tasks)
        # 贡献者没写 symbols 但给了项目根时，用项目函数名兜底；
        # 建议自填 symbols 并把裸清单控制在约 200 token，以对齐隔离实验口径。
        if not symbols and auto_symbols:
            symbols = auto_symbols

        groups = build_contexts(
            source_snippet,
            symbols,
            semantic_xml,
            question=question,
        )
        records.extend(
            run_ab(task_id, call_model, groups, judge, model=args.model)
        )

    bundle = make_bundle(records, include_answers=args.include_answers)
    out = _write_json(args.out, bundle)
    print(
        f"[run] 已写 {out}：{len(tasks)} 个任务 / {len(records)} 条记录 "
        f"/ model={args.model!r} / include_answers={args.include_answers}"
    )
    return 0


# ── submit ───────────────────────────────────────────────────────────────────


def validate_bundle(bundle: Any) -> tuple[list[str], list[str]]:
    """校验 schema_version / records / 字段白名单，返回 (errors, warnings)。"""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(bundle, dict):
        return ["bundle 顶层必须是 JSON 对象"], warnings

    if bundle.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"schema_version 应为 {SCHEMA_VERSION}，实际为 {bundle.get('schema_version')!r}"
        )
    records = bundle.get("records")
    if not isinstance(records, list):
        errors.append("records 缺失或不是数组")
        return errors, warnings

    for index, record in enumerate(records):
        label = f"records[{index}]"
        if not isinstance(record, dict):
            errors.append(f"{label} 不是对象")
            continue
        unknown = sorted(set(record) - ALLOWED_RECORD_FIELDS)
        if unknown:
            errors.append(f"{label} 含非白名单字段 {unknown}（prompt/源码/路径一律不得提交）")
        missing = sorted(set(BUNDLE_FIELDS) - set(record))
        if missing:
            errors.append(f"{label} 缺少必交字段 {missing}")
        if not str(record.get("model", "")).strip():
            errors.append(f"{label}.model 不能为空（必须写明贡献者使用的模型，否则无法按模型归因）")
        if not isinstance(record.get("passed"), bool):
            errors.append(f"{label}.passed 应为布尔值")
        for field in ("input_tokens", "output_tokens"):
            if field in record and not isinstance(record[field], int):
                errors.append(f"{label}.{field} 应为整数")
        if "latency_sec" in record and not isinstance(record["latency_sec"], (int, float)):
            errors.append(f"{label}.latency_sec 应为数字")
        if "answer" in record:
            warnings.append(f"{label} 自愿附带了 answer（仅此字段可自愿附带）")
    return errors, warnings


def cmd_submit(args: argparse.Namespace) -> int:
    bundle = _read_json(args.bundle)
    errors, warnings = validate_bundle(bundle)

    print(f"[submit] 文件: {args.bundle}")
    if isinstance(bundle, dict):
        records = bundle.get("records")
        count = len(records) if isinstance(records, list) else "?"
        print(
            f"[submit] schema_version={bundle.get('schema_version')!r} "
            f"records={count} 必交字段={list(BUNDLE_FIELDS)}"
        )
    for warning in warnings:
        print(f"[submit] 提示: {warning}")
    if errors:
        for error in errors:
            print(f"[submit] 错误: {error}", file=sys.stderr)
        return 1

    if args.include_answers:
        # 重新脱敏打包：answer 经 experiment.redact 去除路径/密钥后再写出。
        # 原 bundle 没带 answer 的记录会得到空 answer，属预期行为。
        rebuilt = [
            CommunityRecord(
                task_id=item["task_id"],
                group=item["group"],
                model=item.get("model", ""),
                passed=bool(item["passed"]),
                input_tokens=int(item.get("input_tokens", 0)),
                output_tokens=int(item.get("output_tokens", 0)),
                latency_sec=float(item.get("latency_sec", 0.0)),
                answer=str(item.get("answer", "")),
            )
            for item in bundle["records"]
        ]
        target = args.out or str(Path(args.bundle).with_suffix(".resubmit.json"))
        out = _write_json(target, make_bundle(rebuilt, include_answers=True))
        print(f"[submit] 已重新脱敏打包: {out}（含 answer 字段）")

    print("[submit] 校验通过：字段白名单合规，无 prompt / 源码 / 路径字段")
    return 0


# ── collect ──────────────────────────────────────────────────────────────────


def _summary_group_keys(summary: dict[str, Any]) -> list[str]:
    groups = [key for key in GROUP_ORDER if key in summary]
    groups.extend(
        key for key in summary
        if key not in GROUP_ORDER and key not in DELTA_KEYS
    )
    return groups


def print_comparison(summary: dict[str, Any]) -> None:
    """打印按组对比表：解决率、总 token、相对 A 的 token 差。"""
    keys = _summary_group_keys(summary)
    a_tokens = int(summary.get("A", {}).get("total_tokens", 0))
    print("组    任务数   解决率     总token   相对A的token差")
    print("-" * 52)
    for key in keys:
        info = summary[key]
        count = int(info.get("task_count", 0))
        rate = float(info.get("solve_rate", 0.0))
        tokens = int(info.get("total_tokens", 0))
        print(
            f"{key:<4} {count:>6} {rate:>9.2%} {tokens:>10} {tokens - a_tokens:>+14}"
        )
    if keys:
        print("-" * 52)
        print(f"解决率差 (B-A): {float(summary.get('solve_rate_delta', 0.0)):+.4f}")
        print(f"token 差 (B-A): {int(summary.get('token_delta', 0)):+d}")
    else:
        print("（无记录可汇总）")


def print_model_summary(bundles: list[dict[str, Any]]) -> None:
    """按模型汇总各 bundle 的任务数与记录数，便于确认贡献者所用模型。"""
    models: dict[str, dict[str, set[str]]] = {}
    for bundle in bundles:
        for item in bundle.get("records", ()):
            name = str(item.get("model", "")).strip() or "(未填写)"
            slot = models.setdefault(name, {"task_ids": set(), "groups": set()})
            slot["task_ids"].add(str(item.get("task_id", "")))
            slot["groups"].add(str(item.get("group", "")))
    if not models:
        return
    print("模型来源（仅来自经校验的 bundle.model 字段，不联网识别）：")
    for name, info in sorted(models.items()):
        print(f"  - {name}: {len(info['task_ids'])} 个任务 / 组 {','.join(sorted(info['groups']))}")


def cmd_collect(args: argparse.Namespace) -> int:
    bundles = [_read_json(path) for path in args.bundles]
    for path, bundle in zip(args.bundles, bundles):
        errors, _warnings = validate_bundle(bundle)
        if errors:
            raise ValueError(f"{path} 校验失败: {'; '.join(errors)}")
    print_model_summary(bundles)
    summary = summarize(bundles)
    print_comparison(summary)
    if args.out:
        out = _write_json(args.out, summary)
        print(f"[collect] 汇总 JSON 已写: {out}")
    return 0


# ── 入口 ─────────────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m experiments.community.cli",
        description="众包 A/B 验证工具链：run / submit / collect 三个子命令。",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_run = subparsers.add_parser("run", help="跑三组 A/B 并生成脱敏 bundle")
    p_run.add_argument("--tasks", required=True, help="题库 JSON 路径")
    p_run.add_argument("--adapter", required=True, help="贡献者适配器 .py 路径")
    p_run.add_argument("--model", required=True, help="模型名（必填，写入每条记录，便于确认贡献者所用模型并按模型对比）")
    p_run.add_argument("--out", required=True, help="输出 bundle.json 路径")
    p_run.add_argument(
        "--include-answers", action="store_true",
        help="自愿附带脱敏后的答案；默认不收答案",
    )
    p_run.set_defaults(func=cmd_run)

    p_submit = subparsers.add_parser("submit", help="校验 bundle（可重新脱敏打包）")
    p_submit.add_argument("bundle", help="待校验的 bundle.json")
    p_submit.add_argument(
        "--include-answers", action="store_true",
        help="重新脱敏打包并附带答案",
    )
    p_submit.add_argument(
        "--out", help="重新打包的输出路径（默认 <bundle>.resubmit.json）"
    )
    p_submit.set_defaults(func=cmd_submit)

    p_collect = subparsers.add_parser("collect", help="汇总多个 bundle 并打印对比表")
    p_collect.add_argument("bundles", nargs="+", help="一个或多个 bundle.json")
    p_collect.add_argument("--out", help="可选：把汇总 JSON 写到该路径")
    p_collect.set_defaults(func=cmd_collect)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError, TypeError) as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
