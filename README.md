# ailang — An attachable semantic language for AI to read and write

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)
[![CI](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml/badge.svg)](https://github.com/qoqoqoqoqq/ailang/actions/workflows/ci.yml)

**English** | [简体中文](README.zh-CN.md)

> **What it is** — ailang is an attachable semantic layer that gives AI agents structured, function-level knowledge (contracts, dependencies, side effects, design decisions) about an existing codebase. AI is the first reader and first author of that layer; humans only review.
>
> **Why it exists** — Unlike approaches that require migrating to a new language or toolchain, ailang attaches to your existing code incrementally, without touching host source code. It rides on host languages (Python first, plus TypeScript/Rust/Go/C via tree-sitter) instead of building yet another language.
>
> **Honest status** — This is an experimental first release. Our core hypothesis — that an AI-maintained semantic layer makes agents faster and more accurate — is **not yet fully validated on real, long-lived codebases**. Early isolated experiments suggest gains come mainly from navigation effects. Community A/B replication is explicitly requested: negative results are equally welcome.

## Core differences

- **Attaches to existing codebases**: layer semantics onto any function progressively, without modifying host source — the key advantage over Onus. Ships a real Python AST adapter (`adapter.py`) and tree-sitter adapters for TS/Rust/Go/C (`multilang.py`).
- **For AI to read**: structured function/API-level semantics (contracts, dependencies, effects, design decisions).
- **For AI to write**: well-formed output, machine-readable errors, AI can self-repair.
- **Trustworthy contracts**: three-state obligations (proved / runtime-checked / assumed), strict/lenient modes, vacuous-contract alerts.
- **AI-maintained**: the semantic layer is updated incrementally by AI as code changes; humans review diffs; a consistency guardian independently checks for drift.

## Three entry points (one shared kernel)

All entry points call the same unified HTTP kernel `ailang-server`, avoiding logic forks:

| Entry point | Status | How to start | Notes |
|---|---|---|---|
| **Local web app** | ✅ | `ailang-server --ui` → `/gui` | NiceGUI mounted on the existing FastAPI kernel; browse functions/dependencies/effects, drift visualization |
| **Agent Skill package** | ✅ | load `skills/ailang/` | Standard `SKILL.md` (agentskills spec) + stdlib script for Claude Code / DSH / Cursor etc. |
| **Editor interface** | ✅ | `ailang-lsp --root <path>` | pygls LSP server (hover shows semantic skeleton) + HTTP/OpenAPI; concrete plugins left to the community |
| **MCP tool layer** | ✅ | `ailang-mcp` | Thin stdio JSON-RPC 2.0 tool layer (parse/query/schema/budget), zero logic forks; for MCP clients |

Host language support: Python (stdlib `ast`), TypeScript/TSX, Rust, Go, C (tree-sitter, optional extra `pip install -e '.[multilang]'`). `/api/parse` auto-detects the primary language by extension, or pass `language` explicitly (`python`/`typescript`/`rust`/`go`/`c`). LLM-based contract enrichment has a `ContractEnricher` extension point, not yet implemented.

## Installation

```bash
# Core library (includes the HTTP kernel)
pip install -e .

# Experiment scripts (needs openai / pytest)
pip install -e '.[experiments]'

# Development
pip install -e '.[dev]'

# Multi-language parsing (TS/Rust/Go/C)
pip install -e '.[multilang]'

# Local web UI
pip install -e '.[webui]'

# Editor LSP interface
pip install -e '.[lsp]'

# Everything
pip install -e '.[all]'
```

Requires Python ≥ 3.11. In mainland China, add `-i https://pypi.tuna.tsinghua.edu.cn/simple`.

## Quick start

```bash
# 1. Cold-start the semantic layer in an existing project (read-only, host source untouched)
cd /path/to/your/existing-project
ailang-init .                      # generates .ailang/semantic-layer.json + .md

# 2. Start the kernel
ailang-server --host 127.0.0.1 --port 8765

# 3. Parse a real Python project (another terminal)
curl -X POST http://127.0.0.1:8765/api/parse \
  -H 'Content-Type: application/json' \
  -d '{"root": "/absolute/path/to/your/python/project"}'

# 4. Structured query: who calls helper
curl -X POST http://127.0.0.1:8765/api/query \
  -H 'Content-Type: application/json' \
  -d '{"field": "dependencies", "op": "contains", "value": "helper"}'

# 5. Explicitly parse a TypeScript project (or omit language to auto-detect)
curl -X POST http://127.0.0.1:8765/api/parse \
  -H 'Content-Type: application/json' \
  -d '{"root": "/absolute/path/to/your/ts/project", "language": "typescript"}'
```

### Semantic layer files (cold start & persistence)

`ailang-init` generates an `.ailang/` directory in any existing project — **no host source modification, no migration or rewrite required**:

| File | Role | Notes |
|---|---|---|
| `semantic-layer.json` | **Single source of truth** | Machine read/write, AI incrementally updates, diffable, verifiable; programs only read it |
| `semantic-layer.md` | Human review view | Deterministically rendered from JSON, marked "auto-generated, do not hand-edit"; manual edits are overwritten by the next sync |

After a restart, `query` / `check-drift` load from `.ailang/` first, so the semantic layer survives. Pass `"persist": true` to `/api/parse` to persist while parsing. This balances "machine-friendly, diffable" with "human-readable, reviewable", consistent with `tokenopt.py`'s compact-encoding / pretty-rendering approach.

API contracts: see the auto-generated `/openapi.json`. Full endpoint list: `/health`, `/api/parse`, `/api/query`, `/api/check-drift`, `/api/budget`, `/api/schema`, P1 additions `/api/symbols`, `/api/effect-rules`, `/api/effect-rules/match`, `/api/drift-report`, `/api/ledger`, plus telemetry `/api/telemetry/status|export|clear`.

### Using each entry point

```bash
# ① Local web UI (needs pip install -e '.[webui]')
ailang-server --ui                     # open http://127.0.0.1:8765/gui/
#   enter project root → click "Parse project" → view function table & drift panel

# ② Agent Skill (kernel must be running; script uses stdlib only)
#   Load the skills/ailang/ directory into an agent that supports Agent Skills, or run manually:
export AILANG_KERNEL_URL=http://127.0.0.1:8765
python skills/ailang/scripts/ailang.py parse /abs/path/to/project
python skills/ailang/scripts/ailang.py query --field effects --op contains --value network

# ③ Editor LSP (needs pip install -e '.[lsp]')
ailang-lsp --root /abs/path/to/project  # stdio JSON-RPC, mount in your editor; hover shows semantic skeleton
```

### End-to-end demo

No services or API keys needed — run "parse → query → drift → diagnostics" right after cloning:

```bash
python examples/end_to_end.py
```

## Library usage example

```python
from ailang.contracts import Contract, ContractVerifier
from ailang.diagnostics import DiagnosticStream

contract = Contract("add", postconditions=[lambda r, a, b: r == a + b])
result = ContractVerifier().repair(
    lambda a, b: a - b,  # the AI-written broken version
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
assert result.trusted is False  # ERROR: assumed obligations are rejected in strict mode
assert result.diagnostics[0].code.value == "CONTRACT_UNTRUSTED"
```

## Feature list (18 modules, all implemented)

<details>
<summary>P0 (MVP core)</summary>

| Module | Feature | Basis |
|---|---|---|
| `diagnostics.py` | Machine-readable error protocol (structured JSON diagnostics, severity filtering, fix suggestions) | Rust diagnostics + Dafny verification feedback |
| `contracts.py` | Function-level contract verification (pre/post/invariants) + auto-repair loop | Dafny/Lean/AlphaVerus |
| `trust.py` | Contract trust: three-state obligations, stepwise generation, cross-validation, vacuous-contract alerts | Onus obligations + Calor |
| `effects.py` | Effect annotations (explicit side effects, access control, parallel conflict analysis) | Quasar (COLM 2026) |
| `constraints.py` | Constrained decoding grammar (validates AI semantic-layer output; **semantic layer only, never host code**) | LMQL / Outlines / Guidance |

</details>

<details>
<summary>P1 / P2</summary>

| Module | Feature | Basis |
|---|---|---|
| `uncertainty.py` | Uncertainty quantification (bound to obligation states + confidence + review queue) | Quasar conformal prediction |
| `consistency.py` | Consistency guardian (independent source-fingerprint comparison, detects semantic drift) | AOCI + arXiv:2607.25431 |
| `query.py` | Structured queries (by dependencies/effects, reproducible) | AOCI |
| `taskview.py` | Task-conditioned views (slice semantics by tags) | Addy Osmani's analysis of AGENTS.md |
| `tokenopt.py` | Token optimization grammar (compact encoding + human-review pretty rendering) | SimPy (ISSTA'24) |
| `crosslang.py` | Cross-language unified semantic IR (multi-host emission + platform support) | BAML |
| `history.py` | Semantic evolution history (decision versions and rationale) | ASE 2026 misleading-comment inference |

</details>

<details>
<summary>Architecture hardening (P1 level)</summary>

| Module | Feature | Basis |
|---|---|---|
| `ledger.py` | Contract ledger three-state reconciliation + two-level vacuity + anti-cheating weakening detection | Onus ledger + vacuity |
| `symbols.py` | Cross-language stable symbol IDs + rename/move/drift classification | SCIP `symbol:role` |
| `drift_report.py` | Drift Report/Test Suite/timeline + SARIF subset | Evidently three-layer architecture (structure only) |
| `effect_rules.py` | Externally-defined effect rules, pure-stdlib parsing | ast-grep YAML rules |
| `mcp_server.py` | Thin stdio MCP tool layer (zero logic forks) | MCP dual transports |
| `server.py` / `webui.py` / `lsp.py` | Unified HTTP kernel + three entry-point adapters | Research §3/§6 |

</details>

## Experimental evidence (honest version)

`experiments/results/*.md` are evaluation reports for the core hypothesis. Core hypothesis = **an AI-maintained semantic layer lets agents complete tasks faster or more accurately**.

| Scenario | Conclusion | Key numbers |
|---|---|---|
| Exploration / blind localization | ✅ Preliminary positive, reproduced across models | A 0% → B2 55–80% → B/BC ~100%; after anti-leak measures, beats plain API docs by +6(ds)/+3(glm) |
| Multi-turn exploration speed | ⚠️ Partially holds; token overhead being fixed | Average turns 3.4→2.4 (−29%); full-layer context cost +46% (2424→3530) — context-side root cause fixed 2026-12-22 with budgeted minimal + on-demand hydrate (first-turn context 465 vs 909 tokens, −49%); partial re-run shows the same directional token saving |
| Semantic-layer decay loop | ✅ Machine backstop reliable | Machine detected 8/8 (including silent decay that self-reported success); AI fix suggestions 40/40 actionable |
| Review with source / missing-defect tasks | ❌ No gain, slightly negative | realbugs series: bare symbol list ≥ full layer; multibugs glm-5-3-flash B 62% < A 75% |

**Limitations you must know**:
- Small samples (mostly 5–15 tasks), a single self-built sample project, some model quota interruptions; the core hypothesis is **not yet fully validated on real, long-lived codebases**.
- Historical FAIL rates are "character-level vocab judgment rates": LLM re-judging found 38.7% of 238 FAILs were vocab false positives; same-weight endpoint re-testing is still pending.
- Domain mismatch carries negative-transfer risk (the semantic layer needs scope metadata).

**Details**: [experiment report index](experiments/results/) and the [LLM judge re-weighting plan](experiments/results/llm-judge-reweight-plan.md).

## How the community can help

This first release is experimental. The following are most needed (see `help wanted` issues):

1. **Crowdsourced A/B validation**: run the three-arm comparison — bare source / bare symbol list / full semantic layer — with your own codebase and model, and submit a sanitized result package (with `--model` filled in). Toolchain and three-step guide: [docs/community-ab.md](docs/community-ab.md) (`python -m experiments.community.cli --help`). **Both positive and negative results are welcome**: the hypothesis is unvalidated, and isolated experiments already found "gains come mainly from navigation effects, with no incremental evidence for semantic mechanisms" — crowdsourcing exists precisely to separate the two. Results are submitted via GitHub issues/PRs (no automatic telemetry); **we especially welcome local-model results** — because strong cloud models may infer semantics from bare source, a locally deployed model might benefit more from an explicit semantic layer. This is an open question, not a premise.
2. **Same-weight endpoint re-judging**: complete the 8 outstanding LLM-judge re-evaluations.
3. **Python adapter enhancements**: support more complex project structures and contract inference in the AST adapter.
4. **Editor plugins**: VS Code / JetBrains plugins based on the HTTP/LSP interfaces.
5. **Token cost control**: the context-side +46% overhead is addressed via the default-minimal / budget-top-N / on-demand-hydrate discipline (see the `ailang` skill); a full A/B re-run is still blocked by the volunteer model quota. Never hand the semantic layer to lossy compression.

## Telemetry & privacy (optional, off by default)

To improve experiments and tooling, the software can record **anonymous runtime metrics** — entirely your choice:

- **Off by default**: without opting in, nothing is recorded and nothing leaves your machine.
- **Local storage only**: when enabled, data is written only to `~/.ailang/telemetry.jsonl`; the software **never uploads**.
- **Minimal fields**: only event name, duration, ok/fail, error-code category, model name, token counts. **Never collected**: source code, file paths, task prompts, model answers, API keys, or environment variables.
- **You stay in control**: view status/counts, clear, export and decide yourself whether to share.

Enable (either):
```bash
export AILANG_TELEMETRY=1            # environment variable
# or write {"enabled": true} to ~/.ailang/telemetry.json
```

View / export / clear:
```bash
curl http://127.0.0.1:8765/api/telemetry/status
curl http://127.0.0.1:8765/api/telemetry/export
curl -X DELETE http://127.0.0.1:8765/api/telemetry/clear
python experiments/export_telemetry.py -o my-metrics.json   # review before deciding to share
```

## Development

```bash
.venv/bin/python -m pytest tests/ -q          # 504 tests
.venv/bin/python -m pytest tests/ -q --cov=ailang  # 18 modules
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Be aware this project uses **MITNC-1.0** ("MIT + No Claude"), which is **not OSI-approved** (source-available): it excludes Anthropic, PBC and affiliates from any use, training, fine-tuning, distillation, or evaluation of this project, while granting everyone else MIT-based permissive rights. The clause also constitutes a machine-readable TDM opt-out under EU DSM Directive Art. 4(3). GitHub will display it as a custom license.

## Design document

See [docs/superpowers/specs/2026-12-19-ai-language-design.md](docs/superpowers/specs/2026-12-19-ai-language-design.md) (in Chinese).
