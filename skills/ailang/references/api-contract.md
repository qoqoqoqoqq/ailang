# ailang HTTP Kernel Contract

All entry points (Web UI / Skill / editor) share this kernel; the default address is `http://127.0.0.1:8765`.
The complete machine-readable contract is available at `GET /openapi.json`.

## GET /health

```json
{"status": "ok", "version": "0.1.0", "cached_projects": 0}
```

## POST /api/parse

Request: `{"root": "/abs/path", "max_files": 500, "language": null}`
- `language` omitted or null → auto-detected by extension (Python/TS/Rust/Go/C)
- Specified → `python|typescript|rust|go|c`

Response: `{"root":..., "files_scanned":N, "parse_errors":[...], "functions":[{name,params,dependencies,effects,docstring,origin,line}]}`

## POST /api/query

Request: `{"root": null, "field": "dependencies", "op": "contains", "value": "helper"}`
- `field` ∈ `function_name|dependencies|effects`
- `op` ∈ `equals|contains`

Response: `{"count":N, "results":[{function_name,dependencies,effects}]}`

## POST /api/check-drift

Request: `{"root": null, "observed_source_hash": "sha256...", "snapshots": [{function, semantic_hash, source_path, source_hash, update_succeeded}]}`
- `observed_source_hash` is a hash **independently recomputed** from the current source; if omitted, the snapshot's self-reported value is used (weak verification)
- Response: `{"has_drift":bool, "drift_count":N, "diagnostics":[{code, severity, message, location, fixes}]}`

## POST /api/symbols

Classify two symbol-set versions (zero logic divergence).
Request: `{"before": [...], "after": [...]}`
- `before` / `after` are each a `list[id]` or `{id: fingerprint_tokens}`; the latter enables rename and drift detection
- Response: `{"renamed":[...], "moved":[...], "drifted":[...], "added":[...], "removed":[...]}`

## GET /api/effect-rules

Inspect the externalized effect rules (`rules/effects.yaml`), purely read-only; the response is the rule table dictionary.

## POST /api/effect-rules/match

Request: `{"call_name": "requests.get"}`
- Response: `{"call_name": "requests.get", "effects": [...]}`; consistent with `adapter._infer_effects`

## POST /api/drift-report

Drift report + reproducible assertions + timeline + SARIF subset (reuses the consistency guardian).
Request:
```json
{"snapshots": [{function, semantic_hash, source_path, source_hash, update_succeeded}],
 "observed_source_hash": "sha256...", "per_file_observed": {"path": "sha256..."},
 "at_utc": "2026-01-01T00:00:00Z", "fail_on_any_drift": true, "max_drifts": null}
```
- `snapshots` is required; `observed_source_hash` is the global independently observed fingerprint (if omitted, the snapshots' self-reported value is used, weak verification)
- `per_file_observed` is a per-file ledger of current hashes; when provided, reconciliation is done per file and affected functions are located
- `fail_on_any_drift` defaults to true; `max_drifts` is an optional assertion on the drift count ceiling
- Response: `{"report":{...}, "suite":{"passed":bool,"reason":...}, "timeline_markdown":"...", "sarif":{...}}`

## POST /api/ledger

Contract ledger reconciliation (three-state accounting + two-level vacuousness + anti-cheating, composed from TrustChecker).
Request:
```json
{"contract": {"function": "f", "obligations": [{"name": "post", "state": "proved"}],
              "generated_in_separate_step": true, "cross_validated": true, "vacuous": false},
 "verifier_environments": {"post": "env-name"},
 "before": null, "strict": true}
```
- `obligations[].state` ∈ `proved|runtime_check|assumed`
- `verifier_environments`: obligation name → verifier environment; a value = checked, explicit `null` = skipped, missing = unknown
- Providing `before` (the pre-fix contract) enables anti-cheating weakening detection; `strict` defaults to true (ASSUMED obligations are treated as ERROR)
- Response: `{"ledger": {"entries":[...], "counts":{...}}, "diagnostics":[{code, severity, message, ...}]}`

## Telemetry endpoints (off by default, local only)

- `GET /api/telemetry/status` — toggle, event count, storage location
- `GET /api/telemetry/export` — export anonymous metrics
- `DELETE /api/telemetry/clear` — clear

## Errors

HTTP 400: invalid parameters (not a directory, invalid language/field/op); HTTP 404: root not yet parsed.
