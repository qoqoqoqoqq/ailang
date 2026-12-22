---
name: ailang
description: "Understand, audit, review, or navigate any codebase by its structure — use this skill whenever an agent must figure out what a project or module does, map functions, call/dependency edges, and side effects (effects), even if the user never mentions 'ailang' or 'semantic layer'. Also load it for the preparation/investigation step of development: BEFORE implementing, changing, or delegating work in an unfamiliar module or large project — e.g. user says '继续开发/实现 X/改这个功能/继续推进' — map the target module first (budget/schema) and hand precise function paths to the implementation subagent; AFTER code changes, refresh a stale semantic snapshot (drift). Triggers include: 'audit/review a codebase/PR', '审计/审查/审核代码', '接手陌生项目/梳理结构/这段代码干嘛', 'who calls X / 谁调用了 X', 'which functions have network effects / 哪些函数有网络副作用', 'is the semantic layer / docs out of sync with source (drift)', 'turn diagnostics into fixes', and 'large project, context too big — give me a token-budgeted function map then expand on demand'. Covers Python/TS/Rust/Go/C. Use this instead of blind grep or reading raw source when the task is structural understanding. Do NOT use for writing marketing copy, UI wording, fixing an already-understood bug, pure style refactors, or a one-off small script / single-file tweak (plain grep suffices; no kernel needed)."
---

# ailang Semantic Layer Skill

AI as the first reader: use structured semantics (instead of raw source reading) to quickly locate and understand code.

## When to Use

- **Before implementing, changing, or delegating code changes in an unfamiliar module or large project**: map the target module first (budget / capped schema), then hand precise function paths to the implementation subagent — do not substitute blind grep.
- **When an execution skill (e.g. subagent-driven-development) is loaded**: still use this skill for the investigation step of each task.
- **After code changes to a tracked module**: refresh the semantic snapshot (check-drift / drift-report) so the layer does not rot.
- Taking over an unfamiliar codebase and needing a structured map of functions / dependencies / effects
- Querying by dependency or side effect: "who calls X", "which functions have network effects"
- Checking whether the AI-maintained semantic layer has fallen behind the source code (drift)
- Turning ailang's structured diagnostics into fix actions
- Comparing two versions of symbols to classify them as renamed / moved / drifted / added / removed (use `symbols`)
- Inspecting externalized effect rules, or inferring an effect category from a call name (use `effect-rules`)
- Producing a drift timeline / SARIF report / reproducible assertions (use `drift-report`, more complete than `check-drift`)
- Running a trust reconciliation after contract changes, so a "fix" cannot quietly weaken contracts (use `ledger`)
- **Keeping context small on a large codebase**: get a ranked, token-budgeted compact function map (`budget`) or a minimal XML skeleton, then expand only the functions you actually need (`schema --hydrate`). Use this instead of dumping the full semantic layer — the full layer is known to inflate token usage by ~46% in experiments.

## Prerequisites

The ailang kernel must be running (default `http://127.0.0.1:8765`):
```bash
ailang-server --host 127.0.0.1 --port 8765
```
Override the kernel address with the environment variable `AILANG_KERNEL_URL`.

**First, verify the kernel is reachable** before any other command:
```bash
python scripts/ailang.py status   # expect {"status": "ok", ...}
```

### Troubleshooting

- `cannot reach ... start it with ailang-server` → start the kernel with the command above, or fix `AILANG_KERNEL_URL` if it points at the wrong host/port.
- HTTP `400 not a directory: ...` on `parse` of a Windows path → path-style mismatch. The CLI converts `C:\foo` to `/mnt/c/foo` by default (WSL kernel). If your kernel runs natively on Windows, set `AILANG_KERNEL_PATH_STYLE=windows` to disable conversion.
- Port already in use → pick another port, e.g. `ailang-server --port 8766` and set `AILANG_KERNEL_URL=http://127.0.0.1:8766`.

### Other entry points (same kernel, no logic forks)

The HTTP kernel has three adapters; this skill is the Agent-Skill adapter. Choose by context:
- **MCP clients** (preferred when your client supports MCP — avoids shelling out to this CLI): `ailang-mcp` is a stdio JSON-RPC 2.0 server exposing four read-only tools `parse / query / schema / budget`. Configure your client to launch `ailang-mcp` and call those tools directly.
- **Local Web UI**: `ailang-server --ui` then open `http://127.0.0.1:8765/gui/` to parse a project and view the function table / drift panel / ledger panel.
- **Editor LSP**: `ailang-lsp` (stdio) shows the semantic skeleton on hover.

Note: `contracts` / `obligations` are **not** available through the HTTP kernel or MCP — the semantic-layer JSON does not carry them. For contract logic use `ledger` (step 9) or the Python library API (see "Capability boundary"). `ContractEnricher` (LLM-based contract enrichment) is an unimplemented extension point.

## Workflow

1. **Parse the project** (one-time):
   ```bash
   python scripts/ailang.py parse /absolute/path/to/project
   ```
   You get a function list (with params, dependency edges, effect hints). Polyglot projects are dispatched automatically by file extension.
   Windows paths such as `C:\repo\app` are auto-converted to `/mnt/c/repo/app` for the WSL kernel (see Troubleshooting).

2. **Read the semantic layer on a budget (DEFAULT for large projects).** Do NOT dump the full
   layer into context — experiments measured ~46% more tokens for no accuracy gain over a
   bare symbol list. Use the two ranking/inclusion tools instead:
   ```bash
   # (a) ranked compact map: only the highest-value functions that fit the budget
   python scripts/ailang.py budget --budget 800 --query '{"field":"effects","op":"contains","value":"network"}'
   # (b) stable XML skeleton: ALWAYS cap on large projects (--max-functions), or hydrate one function
   python scripts/ailang.py schema --inclusion minimal --max-functions 40   # capped skeleton
   python scripts/ailang.py schema --hydrate <function_name>      # expand ONE function on demand
   ```
   Discipline:
   - **Large projects (hundreds of functions): use `budget` only, or `schema --max-functions N`.** `schema` context mode without a cap emits the *entire* skeleton: on a 1035-function project even `minimal` is ~770 KB (~190k tokens) and `standard` ~830 KB. `minimal` only drops the contracts/obligations sections — it does **not** limit project size. Never run uncapped `schema` on a large project.
   - Start with `budget` (suggested 800–1500 tokens); use capped `schema` only when you need the XML skeleton form. Never default to `full`.
   - Add `--query` to bias ranking toward the current task (matched functions get a bonus; output carries explainable `reasons`).
   - Only call `schema --hydrate <fn>` when you actually need one function's full semantics.
   - `budget` `estimated_tokens` is a hard cap (chars // 4); `schema --max-functions` keeps the top-N by the same semantic ranking and reports `total_functions` / `selected_functions` in `--json` mode. `schema` prints plain XML to save escaping overhead (use `--json` for the full response).
   - Note: the HTTP `/api/schema` does not yet populate the `<contracts>` / `<obligations>` sections (they are empty in the response); hydrate still returns skeleton + effects. For real contract logic use `ledger` (step 9) or the library API (see "Capability boundary").

3. **Structured queries** (avoid blind grep-style search):
   ```bash
   python scripts/ailang.py query --field dependencies --op contains --value helper
   python scripts/ailang.py query --field effects --op contains --value network
   ```
   Supports `field = function_name | dependencies | effects`, `op = equals | contains`.

4. **Drift detection** (is the semantic layer rotting):
   ```bash
   python scripts/ailang.py check-drift --snapshot snapshot.json
   ```
   The snapshot file may be a plain list of snapshot objects, or an object
   `{"observed_source_hash": "...", "snapshots": [...]}`. See
   `references/api-contract.md` (`POST /api/check-drift`) for the exact format.

5. **Fix according to diagnostics**: read `references/diagnostic-codes.md` and take the action matching each diagnostic code.

6. **Symbol change classification**: compare two symbol sets (arrays or `{id: fingerprint_tokens}`):
   ```bash
   python scripts/ailang.py symbols --before @before.json --after @after.json
   ```
   Returns five categories: `renamed / moved / drifted / added / removed`. Rename and drift
   can only be detected when fingerprint tokens are included in the sets; a plain
   `list[id]` can only detect moved / added / removed.

7. **Effect rules**: inspect the externalized rules, or match by call name:
   ```bash
   python scripts/ailang.py effect-rules
   python scripts/ailang.py effect-rules --match requests.get
   ```
   The rule table lives in the kernel repository (`rules/effects.yaml`) and is served
   by `GET /api/effect-rules` as parsed JSON; this command requires the kernel online
   and the plugin package does not carry a local copy. Returns `{call_name, effects}`;
   consistent with the effect inference used at parse time.

8. **Drift report**: generate a report + assertions + timeline + SARIF (adds timeline and SARIF on top of `check-drift`):
   ```bash
   python scripts/ailang.py drift-report --snapshots @snapshots.json \
       --observed-source-hash <sha256> --max-drifts 0
   ```
   `--snapshots` takes a JSON **array** of snapshot objects (`@file` or inline); an object wrapper
   `{"observed_source_hash": ..., "snapshots": [...]}` is also accepted. `--per-file-observed` accepts per-file current hashes for precise reconciliation;
   by default any drift fails the check, and `--no-fail-on-any-drift` disables that.
   Returns `{report, suite, timeline_markdown, sarif}`.

9. **Contract trust reconciliation**: check three-state obligations and vacuousness, and detect contract weakening when `before` is provided:
   ```bash
   python scripts/ailang.py ledger --contract @contract.json \
       --verifier-environments @envs.json --before @before.json
   ```
   `contract` looks like `{"function": "f", "obligations": [{"name": "post", "state": "proved"}]}`;
    `state` ∈ `proved|runtime_check|assumed`, and `null` in `verifier_environments` means skipped.
    Strict mode is the default; disable it with `--no-strict`. Returns `{ledger, diagnostics}`.

   **Two orthogonal three-state systems — do not confuse them:** the ledger states
   (`checked/skipped/unknown`) are decided solely by `verifier_environments` (a string value →
   `checked`, `null` → `skipped`, missing → `unknown`); they do **not** read the obligation's
   declared `state`. An obligation declared `assumed` but with a verifier env will show
   `state: checked` in the ledger while `CONTRACT_UNTRUSTED` is still reported separately —
   this is by design (declared states cannot pass as evidence). Never read `assumed + checked`
   as "verified".

## Capability boundary (what the skill does NOT expose)

This CLI covers the HTTP kernel endpoints. Some ailang capabilities are **Python library APIs
only** (no HTTP endpoint, no skill command) — they are available when working inside a Python
process with `pip install -e .`, not through this skill. If you need one of them, call the
library directly and tell the user it requires the Python package:

- `contracts.py` — function-level contract verification + auto-repair loop (`ContractVerifier().repair(...)`). Distinct from `ledger` (which uses `trust.py` three-state obligations).
- `trust.py` — `TrustChecker` three-state obligation trust check (the `ledger` command surfaces its reconciliation; the raw checker is library-only).
- `constraints.py` — compile semantic-layer output constraints to JSON Schema / regex and validate (semantic layer only, never host code).
- `uncertainty.py` — confidence markers bound to obligation states + human review queue.
- `taskview.py` — task-conditioned slices of semantic units by tags (experiments use it to inject ~400-char task-relevant context; no HTTP entry yet).
- `history.py` — semantic evolution history (decision versions and rationale).
- `tokenopt.py` — `CompactSyntax` compact encoding (also surfaced via `budget` output `text`) and `Renderer` human-review pretty rendering.
- `crosslang.py` — `SemanticIR.emit()` multi-host signature stubs and `supports()` platform checks.

When a task genuinely needs one of these, use the Python API; do not claim the skill exposes it.

## Anti-self-deception checklist (must follow)

- The semantic layer is a **draft**: it contains only the skeleton objectively derivable from source; do not speculate about behavioral conclusions; semantic completion of contracts/effects needs separate verification.
- Character-level matching is not correctness: diagnostic code `CONSISTENCY_DRIFT` says "where it drifted" but **not the drift type**, and it cannot distinguish unrelated normal evolution — human judgment is required.
- If a contract fix triggers `CONTRACT_WEAKENED` (an obligation was downgraded or deleted), that is an anti-cheating signal — **do not treat it as fixed**; restore the original obligation or add genuine verification.
- All pytest tests passing and a successful parse ≠ the semantic layer is actually useful to AI; that is an unverified hypothesis, see "Experimental Evidence" in the project README.

## Resources

- `scripts/ailang.py`: command-line wrapper around the kernel (stdlib urllib, no extra dependencies)
- `references/diagnostic-codes.md`: diagnostic codes, severities, and the matching fix actions
- `references/api-contract.md`: HTTP endpoints and request/response formats (includes `POST /api/budget` and `POST /api/schema`)
