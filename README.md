# ailang

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)
[![CI](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml/badge.svg)](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml)

**English** | [简体中文](README.zh-CN.md)

ailang adds a structured semantic layer to an existing codebase: function signatures, call dependencies, side effects, contracts, and drift checks. It does not modify your source files and does not ask you to migrate to a new language or toolchain — you keep your code as the single source of truth, and ailang sits beside it.

The layer is written to `.ailang/` as plain JSON plus a generated Markdown view, so it can be diffed, reviewed, and committed like any other file in your repo.

## What it gives you

Point ailang at a project root and it indexes the source at function level:

- **Skeleton** — module, class, and function signatures with file and line references.
- **Dependencies** — which functions call or reference which others.
- **Effects** — declared side effects (network, filesystem, database, ...) from `rules/effects.yaml`.
- **Contracts** — pre/post conditions and invariants with a three-state obligation check (`proved` / `runtime-checked` / `assumed`), plus warnings for empty or weakened contracts.
- **Drift checks** — per-file source hashes compared against the recorded layer, so stale entries are located instead of guessed.

The on-disk format is deliberately boring: JSON in files, JSON over HTTP or stdio JSON-RPC on the wire. No new language to learn, nothing to compile.

## Supported languages

| Language | Parser | Extra install |
|---|---|---|
| Python | stdlib `ast` | none |
| TypeScript / TSX, Rust, Go, C | tree-sitter | `pip install -e '.[multilang]'` |

## Install

Requires Python ≥ 3.11.

```bash
pip install -e .                  # core library + HTTP server
pip install -e '.[multilang]'     # TS/Rust/Go/C parsers
pip install -e '.[webui]'         # local web UI
pip install -e '.[lsp]'           # editor LSP server
pip install -e '.[all]'           # everything
```

## Quick start

```bash
# 1. Generate .ailang/ in your project (source files untouched)
cd /path/to/your/project
ailang-init .

# 2. Start the server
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

Add `"persist": true` to `/api/parse` to write the layer to `.ailang/`. `query` and `check-drift` read from `.ailang/` first, so the layer survives a server restart.

| File in `.ailang/` | Purpose |
|---|---|
| `semantic-layer.json` | Machine-readable source of truth; diffable |
| `semantic-layer.md` | Generated review view; regenerated on sync, don't hand-edit |

The full endpoint list is at `/openapi.json` once the server is up: `/api/parse`, `/api/query`, `/api/check-drift`, `/api/budget`, `/api/schema`, `/api/symbols`, `/api/effect-rules`, `/api/drift-report`, `/api/ledger`, plus `/api/telemetry/status|export|clear`.

## Using it with coding assistants

Everything runs against the same `ailang-server` kernel — pick the entry point that fits your setup:

| Entry point | Command | Notes |
|---|---|---|
| HTTP API + web UI | `ailang-server --ui` → `http://127.0.0.1:8765/gui/` | Browser view of functions, dependencies, effects, drift |
| Agent skill / CLI | `python skills/ailang/scripts/ailang.py parse <path>` | stdlib-only wrapper for coding agents |
| Editor LSP | `ailang-lsp --root <path>` | stdio JSON-RPC; hover shows the semantic skeleton |
| MCP server | `ailang-mcp` | stdio JSON-RPC 2.0 tools: `parse`, `query`, `schema`, `budget` |

```bash
export AILANG_KERNEL_URL=http://127.0.0.1:8765
python skills/ailang/scripts/ailang.py query --field effects --op contains --value network
```

No API keys or external services are needed for a local run:

```bash
python examples/end_to_end.py
```

For context-heavy work, `/api/budget` ranks functions inside a token budget and `/api/schema` returns a skeleton with on-demand expansion of individual functions — so an agent gets the map first, and the details only where it needs them.

The agent skill under `skills/ailang` is tuned for the **DeepSeek Harness** platform: its trigger description, truncation behavior, and native tool wiring follow that platform's rules. On another AI platform you adapt it yourself — the [adaptation guide](docs/platform-adaptation.md) lists what to redo, the Chinese/English findings, and the porting steps.

## What the experiments actually show

Reports live in [`experiments/results/`](experiments/results/). Each run compares three prompt variants on the same task:

| Variant | Input |
|---|---|
| A | bare source snippet |
| B2 | source + a bare function-name list (~200 tokens) |
| B | source + the full ailang semantic layer |

| Scenario | Result |
|---|---|
| Blind localization | A 0% → B2 55–80% → B ~100%; after leak controls, +6 (ds) / +3 (glm) over plain API docs |
| Multi-turn exploration | Turns 3.4 → 2.4 (−29%); full-layer context costs +46%, budgeted skeleton + on-demand expansion cuts first-turn context from 909 to 465 tokens (−49%) |
| Drift detection | 8/8 caught, including silent decay where the updater claimed success |
| Defect review | No gain, slightly negative — a bare symbol list matched the full layer; on a multi-bug set, B scored 62% vs A's 75% |

These are small-sample experiments on one self-built project, and the honest summary is: **most of the observed gain comes from navigation — a function-name index — not from the semantic annotations themselves.** Whether the full layer adds value beyond the name list is still an open question. That's the premise behind the [crowdsourced A/B protocol](docs/community-ab.md): run the same three-group comparison on your own codebase and model, report whatever you find.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The A/B protocol in [docs/community-ab.md](docs/community-ab.md) explains how to contribute a run: three fixed groups, your own model, a local judge. Negative results are just as useful as positive ones.

## License

**MITNC-1.0** ("MIT + No Claude") — a source-available license: MIT-based permissive rights for everyone except Anthropic, PBC and its affiliates, who are excluded from use, copying, training, fine-tuning, distillation, and evaluation. It is not OSI-approved. See [LICENSE](LICENSE) for the full text.

## Where this came from

The design rationale — why a side-car layer instead of a compiler, and where the current architecture came from — is in [docs/superpowers/specs/2026-12-19-ai-language-design.md](docs/superpowers/specs/2026-12-19-ai-language-design.md) (in Chinese).
