# ailang Diagnostic Codes and Fix Actions

Source: `src/ailang/diagnostics.py::DiagnosticCode` (stable, machine-readable error codes).

## Severity

| severity | Meaning | Agent action |
|---|---|---|
| `error` | Must be fixed | Produce a fix per the corresponding diagnostic code; ERROR with no fixes sets `needs_fix=True` |
| `warning` | For human review | Flag for human confirmation; do not change on your own (especially ASSUMED obligations) |
| `info` | Notice | Generally ignore |

## Diagnostic codes

| code | Trigger | Fix action |
|---|---|---|
| `SYNTAX_ERROR` | Semantic layer syntax error | Fix the syntax per `fixes[].description`; do not guess semantics |
| `TYPE_ERROR` | Type mismatch | Fix the type against the function signature |
| `CONTRACT_VIOLATION` | Precondition / postcondition / invariant failure | Inspect the counterexample input and judge whether the contract is too strict or the implementation is wrong; **do not weaken the contract directly** (anti-cheating) |
| `CONTRACT_UNTRUSTED` | Strict mode with ASSUMED obligations or missing cross-validation | Add cross-validation evidence and upgrade ASSUMED to PROVED/RUNTIME_CHECK, or switch to lenient mode and hand it to a human for review |
| `CONTRACT_WEAKENED` | An obligation was downgraded or deleted while fixing the contract (compared with `before`) — anti-cheating signal of a weakened contract | **Do not treat it as fixed**: restore the downgraded/deleted obligation, or add genuine verification evidence; quietly weakening the contract does not count |
| `VACUOUS_CONTRACT` | Vacuous contract (always true / carries no information) | Add real constraints; do not write `lambda: True` just to satisfy a check |
| `EFFECT_VIOLATION` | Unauthorized effect (e.g. undeclared network access) | Add the effect annotation to the semantic layer, or adjust the access-control policy |
| `CONSISTENCY_DRIFT` | Semantic layer out of sync with the source hash | Regenerate the semantic layer from the current source. **Note**: this is a coarse-grained signal; it does not indicate the drift type, nor distinguish unrelated normal evolution — human judgment is required |
| `QUERY_ERROR` | Invalid field/operator in a structured query | Check field ∈ {function_name,dependencies,effects}, op ∈ {equals,contains} |

## Three-state obligations (trust.py)

| State | Meaning |
|---|---|
| `PROVED` | Proven (cross-validation passed) |
| `RUNTIME_CHECK` | Runtime-checked (may carry uncertainty) |
| `ASSUMED` | Assumed only (rejected in strict mode; WARNING in lenient mode) |

## Snapshot format (used by `check-drift` / `drift-report`)

A snapshot file consumed by `check-drift --snapshot` may be either a plain JSON list of
snapshot objects, or an object wrapper:

```json
{"observed_source_hash": "sha256...",
 "snapshots": [{"function": "f", "semantic_hash": "sha256...",
                "source_path": "src/f.py", "source_hash": "sha256...",
                "update_succeeded": true}]}
```

- `semantic_hash` / `source_hash` are hashes the semantic layer recorded; `observed_source_hash`
  should be independently recomputed from the current source (self-reported values are weak).
- For the full request/response contract see `references/api-contract.md` (`POST /api/check-drift`).

## Anti-self-deception notes

- Hitting a diagnostic code at character level ≠ a real fix. For example, `CONSISTENCY_DRIFT` only says "it drifted" without saying whether the contract is stale, a dependency is missing, or a symbol was renamed.
- After any fix you must re-verify (re-run check-drift with an updated source hash); do not just look at "I changed it".
