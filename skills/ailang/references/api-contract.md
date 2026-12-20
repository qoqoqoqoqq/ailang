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

## POST /api/symbols

两版符号集合分类（零逻辑分叉）。
请求：`{"before": [...], "after": [...]}`
- `before` / `after` 均为 `list[id]` 或 `{id: fingerprint_tokens}`；后者可驱动重命名与漂移判定
- 响应：`{"renamed":[...], "moved":[...], "drifted":[...], "added":[...], "removed":[...]}`

## GET /api/effect-rules

查看外置 effect 规则（`rules/effects.yaml`），纯只读；响应为规则表字典。

## POST /api/effect-rules/match

请求：`{"call_name": "requests.get"}`
- 响应：`{"call_name": "requests.get", "effects": [...]}`；口径与 `adapter._infer_effects` 一致

## POST /api/drift-report

漂移报告 + 可复现断言 + 时间线 + SARIF 子集（复用一致性守护）。
请求：
```json
{"snapshots": [{function, semantic_hash, source_path, source_hash, update_succeeded}],
 "observed_source_hash": "sha256...", "per_file_observed": {"path": "sha256..."},
 "at_utc": "2026-01-01T00:00:00Z", "fail_on_any_drift": true, "max_drifts": null}
```
- `snapshots` 必填；`observed_source_hash` 全局独立观测指纹（省略则用快照自报值，弱校验）
- `per_file_observed` 逐文件当前哈希账本，提供时按文件精确对账并定位受影响函数
- `fail_on_any_drift` 默认 true；`max_drifts` 可选，漂移数上限断言
- 响应：`{"report":{...}, "suite":{"passed":bool,"reason":...}, "timeline_markdown":"...", "sarif":{...}}`

## POST /api/ledger

契约账本对账（三态计账 + 两级空洞 + 反作弊，组合 TrustChecker）。
请求：
```json
{"contract": {"function": "f", "obligations": [{"name": "post", "state": "proved"}],
              "generated_in_separate_step": true, "cross_validated": true, "vacuous": false},
 "verifier_environments": {"post": "env-name"},
 "before": null, "strict": true}
```
- `obligations[].state` ∈ `proved|runtime_check|assumed`
- `verifier_environments`：义务名→验证环境；有值=checked，显式 `null`=skipped，缺失=unknown
- `before` 提供修复前契约时启用反作弊放宽检测；`strict` 默认 true（仅假定义务视为 ERROR）
- 响应：`{"ledger": {"entries":[...], "counts":{...}}, "diagnostics":[{code, severity, message, ...}]}`

## 遥测端点（默认关闭，仅本地）

- `GET /api/telemetry/status` — 开关、事件数、存储位置
- `GET /api/telemetry/export` — 导出匿名指标
- `DELETE /api/telemetry/clear` — 清空

## 错误

HTTP 400：参数非法（非目录、非法 language/field/op）；HTTP 404：未 parse 的 root。
