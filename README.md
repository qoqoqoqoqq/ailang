# ailang

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)
[![CI](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml/badge.svg)](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml)

**English** | [简体中文](README.zh-CN.md)

ailang attaches a structured semantic layer to an existing codebase: function signatures, call dependencies, side effects, contracts, and drift checks. It does not modify host source files and does not require migrating to a new language or toolchain.

The layer lives in `.ailang/` alongside the code it describes. It is plain JSON plus a generated Markdown view, so it can be diffed, reviewed, and kept under version control like any other artifact.

> **Status**: early experimental release. The core claim — that a structured semantic layer helps coding assistants work faster or more accurately — is not yet validated on long-lived, multi-contributor codebases. Some of our own experiments show gains; others show no benefit over a plain list of function names. See [Experimental results](#experimental-results) for the numbers, including the negative ones.

## What it does

Given a project root, ailang parses the source and produces a function-level index:

- **Skeleton**: module/class/function signatures with file and line references.
- **Dependencies**: which functions call or reference which others.
- **Effects**: declared side effects (network, filesystem, database, etc.), driven by `rules/effects.yaml`.
- **Contracts**: preconditions, postconditions, invariants, plus a three-state obligation check (`proved` / `runtime-checked` / `assumed`) and warnings for vacuous or weakened contracts.
- **Drift detection**: per-file source hashes compared against the recorded layer, so stale entries can be located rather than guessed.

The syntax is intentionally boring: JSON on disk, HTTP JSON / XML / stdio JSON-RPC on the wire. There is no new host language to learn and no compiler to replace.

## Supported languages

| Language | Parser | Extra |
|---|---|---|
| Python | stdlib `ast` | none |
| TypeScript / TSX, Rust, Go, C | tree-sitter | `pip install -e '.[multilang]'` |

`/api/parse` detects the primary language by file extension, or accepts an explicit `language` field (`python`, `typescript`, `rust`, `go`, `c`).

## Install

Requires Python ≥ 3.11.

```bash
pip install -e .                    # core library + HTTP server
pip install -e '.[multilang]'       # TS/Rust/Go/C parsers
pip install -e '.[webui]'           # local web UI
pip install -e '.[lsp]'             # editor LSP server
pip install -e '.[dev]'             # test dependencies
pip install -e '.[all]'             # everything
```

In mainland China, add `-i https://pypi.tuna.tsinghua.edu.cn/simple`.

## Quick start

```bash
# 1. Generate .ailang/ in an existing project (host source is left untouched)
cd /path/to/your/project
ailang-init .

# 2. Start the HTTP server
ailang-server --host 127.0.0.1 --port 8765

# 3. Parse a project from another terminal
curl -X POST http://127.0.0.1:8765/api/parse \
  -H 'Content-Type: application/json' \
  -d '{"root": "/absolute/path/to/your/project"}'

# 4. Query the layer
curl -X POST http://127.0.0.1:8765/api/query \
  -H 'Content-Type: application/json' \
  -d '{"field": "dependencies", "op": "contains", "value": "helper"}'
```

To write the parsed layer to disk during parsing, pass `"persist": true` to `/api/parse`. `query` and `check-drift` load from `.ailang/` first, so the layer survives a server restart.

| File in `.ailang/` | Purpose |
|---|---|
| `semantic-layer.json` | Machine-readable source of truth; diffable and verifiable |
| `semantic-layer.md` | Generated review view; regenerated on sync, do not hand-edit |

The full endpoint list is available at `/openapi.json`: `/health`, `/api/parse`, `/api/query`, `/api/check-drift`, `/api/budget`, `/api/schema`, `/api/symbols`, `/api/effect-rules`, `/api/effect-rules/match`, `/api/drift-report`, `/api/ledger`, and `/api/telemetry/status|export|clear`.

## Interfaces

All interfaces call the same `ailang-server` kernel — no separate business logic.

| Interface | Command | Notes |
|---|---|---|
| HTTP API + Web UI | `ailang-server --ui` → `http://127.0.0.1:8765/gui/` | NiceGUI view of functions, dependencies, effects, and drift |
| CLI for coding agents | `python skills/ailang/scripts/ailang.py parse <path>` | stdlib-only wrapper; needs the kernel running |
| Editor LSP | `ailang-lsp --root <path>` | stdio JSON-RPC; hover shows the semantic skeleton |
| MCP stdio | `ailang-mcp` | JSON-RPC 2.0 tools: `parse`, `query`, `schema`, `budget` |

```bash
export AILANG_KERNEL_URL=http://127.0.0.1:8765
python skills/ailang/scripts/ailang.py query --field effects --op contains --value network
```

No API keys or external services are needed for a local run:

```bash
python examples/end_to_end.py
```

## Library usage

```python
from ailang.contracts import Contract, ContractVerifier

contract = Contract("add", postconditions=[lambda r, a, b: r == a + b])
result = ContractVerifier().repair(
    lambda a, b: a - b,
    contract,
    args=(2, 3),
    fixer=lambda diags, fn: (lambda a, b: a + b),
)
assert result.outcome.value == "fixed"
```

```python
from ailang.trust import ContractSource, Obligation, ObligationState, TrustChecker

contract = ContractSource(
    function="fetch",
    obligations=(
        Obligation("post", ObligationState.PROVED),
        Obligation("network-safe", ObligationState.ASSUMED),
    ),
)
result = TrustChecker(strict=True).check(contract)
assert result.trusted is False  # assumed obligations are rejected in strict mode
assert result.diagnostics[0].code.value == "CONTRACT_UNTRUSTED"
```

## Modules

<details>
<summary>Core</summary>

| Module | Responsibility |
|---|---|
| `diagnostics.py` | Structured JSON diagnostics, severity filtering, repair hints |
| `contracts.py` | Function-level pre/post/invariant checks and repair loop |
| `trust.py` | Three-state obligations, vacuity alerts, cross-validation |
| `effects.py` | Side-effect annotations, access control, parallel conflict analysis |
| `constraints.py` | Grammar validation for generated semantic-layer output (never host code) |
| `adapter.py` / `multilang.py` | Python AST and tree-sitter parsers |

</details>

<details>
<summary>Indexing, drift, and interfaces</summary>

| Module | Responsibility |
|---|---|
| `consistency.py` | Per-file source fingerprint reconciliation; detects stale layer entries |
| `query.py` | Structured queries over dependencies and effects |
| `budget.py` | Token-budgeted function ranking with explainable reasons |
| `schema.py` | Fixed XML layout (`minimal` / `standard` / `full`), skeleton-first with on-demand hydrate |
| `ledger.py` | Obligation ledger reconciliation, two-level vacuity, weakened-contract detection |
| `symbols.py` | Stable cross-language symbol IDs; rename/move/drift classification |
| `drift_report.py` | Drift report, test suite, timeline, SARIF subset |
| `effect_rules.py` | External YAML effect rules, stdlib-only parser |
| `uncertainty.py` | Confidence and review queue tied to obligation state |
| `taskview.py` | Tag-based slicing of the semantic layer |
| `tokenopt.py` | Compact encoding with pretty rendering for review |
| `crosslang.py` | Shared semantic IR across host languages |
| `history.py` | Decision version history |
| `server.py` / `webui.py` / `lsp.py` / `mcp_server.py` | Unified kernel and interface adapters |

</details>

## Experimental results

Reports live in [`experiments/results/`](experiments/results/). We test three prompt variants on the same tasks:

| Variant | Contents |
|---|---|
| A | bare source snippet |
| B2 | source + bare function-name list (~200 tokens) |
| B | source + full ailang semantic layer |

| Scenario | Result | Notes |
|---|---|---|
| Exploration / blind localization | Preliminary positive | A 0% → B2 55–80% → B/BC ~100%; after anti-leak controls, +6(ds)/+3(glm) over plain API docs |
| Multi-turn exploration speed | Mixed | Turns 3.4→2.4 (−29%), but full-layer context cost +46% (2424→3530); budgeted minimal + on-demand hydrate reduced first-turn context from 909 to 465 tokens (−49%) |
| Drift detection | Reliable | 8/8 detected, including silent decay where the updater reported success |
| Review / missing-defect tasks | No gain, slightly negative | realbugs: bare symbol list ≥ full layer; multibugs glm-5-3-flash B 62% < A 75% |

**Limitations**: small samples (mostly 5–15 tasks), one self-built sample project, some interrupted model runs. Historical FAIL rates used character-level vocabulary matching; LLM re-judging flagged 38.7% of 238 FAILs as false positives from the vocabulary, and same-weight re-evaluation is still pending. Do not treat a green test suite as evidence that the semantic layer improves accuracy.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/community-ab.md](docs/community-ab.md) for the crowdsourced A/B protocol. Both positive and negative results are welcome.

## Telemetry (optional, off by default)

- Disabled unless you set `AILANG_TELEMETRY=1` or write `{"enabled": true}` to `~/.ailang/telemetry.json`.
- When enabled, metrics are written only to `~/.ailang/telemetry.jsonl`; nothing is uploaded.
- Fields: event name, duration, ok/fail, error-code category, model name, token counts. No source code, file paths, prompts, answers, API keys, or environment variables.

```bash
curl http://127.0.0.1:8765/api/telemetry/status
curl http://127.0.0.1:8765/api/telemetry/export
curl -X DELETE http://127.0.0.1:8765/api/telemetry/clear
python experiments/export_telemetry.py -o my-metrics.json
```

## Development

```bash
.venv/bin/python -m pytest tests/ -q               # 504 tests
.venv/bin/python -m pytest tests/ -q --cov=ailang  # 18 modules
```

## License

**MITNC-1.0** ("MIT + No Claude"), a source-available license: MIT-based permissive rights for everyone except Anthropic, PBC and its affiliates, who are excluded from use, copying, training, fine-tuning, distillation, and evaluation. It is not OSI-approved and includes a machine-readable TDM opt-out under EU DSM Directive Art. 4(3). GitHub displays it as a custom license. See [LICENSE](LICENSE).

## Design notes

[docs/superpowers/specs/2026-12-19-ai-language-design.md](docs/superpowers/specs/2026-12-19-ai-language-design.md) (in Chinese).
