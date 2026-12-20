---
name: ailang
description: Parse, query, and diagnose the attachable semantic layer of a codebase (effects, dependencies, three-state obligations, drift detection). Load this skill when an agent needs to quickly understand the function structure, call dependencies, or side effects of an unfamiliar Python/TS/Rust/Go/C project, or needs to check whether the semantic layer is rotting as the code evolves. Also use it to turn ailang diagnostic codes into actionable fix recommendations.
---

# ailang Semantic Layer Skill

AI as the first reader: use structured semantics (instead of raw source reading) to quickly locate and understand code.

## When to Use

- Taking over an unfamiliar codebase and needing a structured map of functions / dependencies / effects
- Querying by dependency or side effect: "who calls X", "which functions have network effects"
- Checking whether the AI-maintained semantic layer has fallen behind the source code (drift)
- Turning ailang's structured diagnostics into fix actions
- Comparing two versions of symbols to classify them as renamed / moved / drifted / added / removed (use `symbols`)
- Inspecting externalized effect rules, or inferring an effect category from a call name (use `effect-rules`)
- Producing a drift timeline / SARIF report / reproducible assertions (use `drift-report`, more complete than `check-drift`)
- Running a trust reconciliation after contract changes, so a "fix" cannot quietly weaken contracts (use `ledger`)

## Prerequisites

The ailang kernel must be running (default `http://127.0.0.1:8765`):
```bash
ailang-server --host 127.0.0.1 --port 8765
```
Override the kernel address with the environment variable `AILANG_KERNEL_URL`.

## Workflow

1. **Parse the project** (one-time):
   ```bash
   python scripts/ailang.py parse /absolute/path/to/project
   ```
   You get a function list (with params, dependency edges, effect hints). Polyglot projects are dispatched automatically by file extension.

2. **Structured queries** (avoid blind grep-style search):
   ```bash
   python scripts/ailang.py query --field dependencies --op contains --value helper
   python scripts/ailang.py query --field effects --op contains --value network
   ```
   Supports `field = function_name | dependencies | effects`, `op = equals | contains`.

3. **Drift detection** (is the semantic layer rotting):
   ```bash
   python scripts/ailang.py check-drift --snapshot snapshot.json
   ```
   See `references/diagnostic-codes.md` for the snapshot format.

4. **Fix according to diagnostics**: read `references/diagnostic-codes.md` and take the action matching each diagnostic code.

5. **Symbol change classification**: compare two symbol sets (arrays or `{id: fingerprint_tokens}`):
   ```bash
   python scripts/ailang.py symbols --before @before.json --after @after.json
   ```
   Returns five categories: `renamed / moved / drifted / added / removed`. Rename and drift
   can only be detected when fingerprint tokens are included in the sets; a plain
   `list[id]` can only detect moved / added / removed.

6. **Effect rules**: inspect the externalized rules (`rules/effects.yaml`), or match by call name:
   ```bash
   python scripts/ailang.py effect-rules
   python scripts/ailang.py effect-rules --match requests.get
   ```
   Returns `{call_name, effects}`; consistent with the effect inference used at parse time.

7. **Drift report**: generate a report + assertions + timeline + SARIF (adds timeline and SARIF on top of `check-drift`):
   ```bash
   python scripts/ailang.py drift-report --snapshots @snapshots.json \
       --observed-source-hash <sha256> --max-drifts 0
   ```
   `--snapshots` takes a snapshot list; `--per-file-observed` accepts per-file current hashes for precise reconciliation;
   by default any drift fails the check, and `--no-fail-on-any-drift` disables that.
   Returns `{report, suite, timeline_markdown, sarif}`.

8. **Contract trust reconciliation**: check three-state obligations and vacuousness, and detect contract weakening when `before` is provided:
   ```bash
   python scripts/ailang.py ledger --contract @contract.json \
       --verifier-environments @envs.json --before @before.json
   ```
   `contract` looks like `{"function": "f", "obligations": [{"name": "post", "state": "proved"}]}`;
   `state` ∈ `proved|runtime_check|assumed`, and `null` in `verifier_environments` means skipped.
   Strict mode is the default; disable it with `--no-strict`. Returns `{ledger, diagnostics}`.

## Anti-self-deception checklist (must follow)

- The semantic layer is a **draft**: it contains only the skeleton objectively derivable from source; do not speculate about behavioral conclusions; semantic completion of contracts/effects needs separate verification.
- Character-level matching is not correctness: diagnostic code `CONSISTENCY_DRIFT` says "where it drifted" but **not the drift type**, and it cannot distinguish unrelated normal evolution — human judgment is required.
- If a contract fix triggers `CONTRACT_WEAKENED` (an obligation was downgraded or deleted), that is an anti-cheating signal — **do not treat it as fixed**; restore the original obligation or add genuine verification.
- All pytest tests passing and a successful parse ≠ the semantic layer is actually useful to AI; that is an unverified hypothesis, see "Experimental Evidence" in the project README.

## Resources

- `scripts/ailang.py`: command-line wrapper around the kernel (stdlib urllib, no extra dependencies)
- `references/diagnostic-codes.md`: diagnostic codes, severities, and the matching fix actions
- `references/api-contract.md`: HTTP endpoints and request/response formats
