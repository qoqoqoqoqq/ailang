# ailang HTTP 内核契约

所有入口（Web UI / Skill / 编辑器）共用此内核，地址默认 `http://127.0.0.1:8765`。
完整机器可读契约见 `GET /openapi.json`。

## GET /health

```json
{"status": "ok", "version": "0.1.0", "cached_projects": 0}
```

## POST /api/parse

请求：`{"root": "/abs/path", "max_files": 500, "language": null}`
- `language` 省略或 null → 按扩展名自动探测（Python/TS/Rust/Go/C）
- 指定 → `python|typescript|rust|go|c`

响应：`{"root":..., "files_scanned":N, "parse_errors":[...], "functions":[{name,params,dependencies,effects,docstring,origin,line}]}`

## POST /api/query

请求：`{"root": null, "field": "dependencies", "op": "contains", "value": "helper"}`
- `field` ∈ `function_name|dependencies|effects`
- `op` ∈ `equals|contains`

响应：`{"count":N, "results":[{function_name,dependencies,effects}]}`

## POST /api/check-drift

请求：`{"root": null, "observed_source_hash": "sha256...", "snapshots": [{function, semantic_hash, source_path, source_hash, update_succeeded}]}`
- `observed_source_hash` 是从当前源码**独立重算**的哈希；省略则用快照自报值（弱校验）
- 响应：`{"has_drift":bool, "drift_count":N, "diagnostics":[{code, severity, message, location, fixes}]}`

## 遥测端点（默认关闭，仅本地）

- `GET /api/telemetry/status` — 开关、事件数、存储位置
- `GET /api/telemetry/export` — 导出匿名指标
- `DELETE /api/telemetry/clear` — 清空

## 错误

HTTP 400：参数非法（非目录、非法 language/field/op）；HTTP 404：未 parse 的 root。
