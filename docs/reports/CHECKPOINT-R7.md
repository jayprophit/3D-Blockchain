# CHECKPOINT R7 — publication adapter hardening, finality rules v2, gateway security

**Date:** 2026-12-30 · **Author:** Pi · **Spend:** £0 · **Publication:** paused (3DP-F001 open)

## 1. Track A — publication adapter hardening

`gh_api_push` (extension, loads cleanly) hardened against the review findings; **still unqualified
against a live token** (owner rotation pending):

| Review item | Mechanism now in the adapter |
|---|---|
| Expected-base enforcement | `expected_head` parameter: if the remote `main` head ≠ the expected SHA the adapter **refuses** and writes nothing (no tree/commit/ref call) |
| Deletion safety | any remote file absent locally causes **REFUSED (deletion safety)** unless `allow_delete:true` is passed explicitly |
| Concurrent-change preservation | diff is computed against the *actual* remote tree + `base_tree`; combined with `expected_head` a stale base cannot overwrite newer remote work |
| Flattened history | acknowledged — the API commit is a single commit; provenance preserved via a `trailer` parameter (e.g. `Local commits: 0289b3e c3612b6 d52599b <r7>`) recorded in the commit message; original local git history remains in the local repo and the backup archive |
| Ambiguous outcome recovery | if the ref PATCH fails/times out the adapter re-reads the ref; if the new commit actually landed it reports success with `ambiguous_outcome_recovered:true` |
| Remote read-back verification | after the update it GETs the ref and returns `readback_verified` + the publication receipt (commit, tree, parent, changed, deleted, URL) |
| Idempotency | unchanged: "nothing to publish" when the working tree matches |
| Credentials | token only in the `Authorization` header; redacted from all output; never in URL/config/file/arguments |

**Dot/Agent-Bridge reconciliation:** `dot/recursive-manifest-integrity-20261230` (`0e292356`) remains a
separate branch (not from this device); the R7 working tree is based on local `d52599b`
(`main` @ `7e66ab0d` on GitHub). Reuse of the Projects Pi / Agent-Bridge adapter cannot be performed
from this device (their repos not reachable); this adapter is explicitly a stopgap until then.

**Owner action unchanged:** revoke exposed PAT → fine-grained replacement (only
`jayprophit/3D-Blockchain`, Contents R/W) → replace the `GITHUB_TOKEN` secret → say **"push"**
(I will run `gh_api_push` dry-run with `expected_head=7e66ab0d…` first, then publish R4–R7).

## 2. Track B — hosted CI

Runs #1–#3 remain **queued**; nothing re-dispatched; no hosted claim.

## 3. Local qualification

`python3 tools/ci_report.py` → **66/66 tests pass, 24/24 gates PASS**; evidence manifest refreshed (**62 hashed artifacts**, `evidence/ci-report.json`). New gates: `finality_rules_v2`,
`gateway_security`.

## 4. Delivered in R7

### Track E — finality tracker v2 (`consensus_finality.py`, API preserved)
| Finding | Rule implemented |
|---|---|
| 3DP-FIN-001 cross-view conflict | at most **one certified block per height** — a certificate for a different block at the same height in *any* view is rejected and recorded (`cross-view-conflict`) |
| 3DP-FIN-002 incompatible ancestry | a certificate for a block that is not an ancestor of an already certified higher block (or a new certificate that does not extend a lower certified block) is rejected (`incompatible-ancestry`) |
| 3DP-FIN-003 epochs | **not implemented** (documented gap) |
| 3DP-FIN-004 vote locking / safe view-change | **not implemented** (documented gap) |
| 3DP-FIN-005 finality rollback | certificates below the highest certified height are refused (`rollback`); `finalised_ids` is monotonic and only grows |
| 3DP-FIN-006 persistence | `to_dict()/from_dict()` persist certificates (with votes), conflicts and `finalised_ids`; restored tracker keeps rejecting conflicts |
| 3DP-FIN-007 pipeline scope | optional `scope` (namespace): certificates must match the block's namespace, or be submitted with an explicit scope; mixed scope → `scope-mismatch` |
| depth vs finality | `finalised(ledger, depth)` explicitly documented as **confirmation depth**, not irreversible protocol finality; note included in the response |
| 3DP-FIN-008 partition/recovery | unchanged from R5/R6 (tally-level and loopback tests only) |

### Track G — gateway security
- **CORS policy:** default is now **loopback origins only** (`http://127.0.0.1…`, `http://localhost…`) with the
  origin echoed and `Vary: Origin`; untrusted origins receive no CORS grant and their preflight is refused
  (403); `allowed_origins=["…"]` for an explicit allow-list; `["*"]` only as an explicit development opt-in.
- **Token revocation:** `Gateway.revoke_token(token_id)` — takes effect immediately (401 afterwards).
- **Admin index rebuild:** `POST /v1/index/rebuild` requires `gateway:admin` capability, rebuilds the
  SQLite index from the authoritative ledger, returns `{rebuilt, consistent}` and is audited; 503 if no
  indexer is attached. `GET /v1/status` now includes `indexer_consistent` when an indexer is attached.
- Tests (`tests/test_r7.py`, 5 tests): finality v2 rules + persistence; CORS default/explicit policies,
  preflight refusal; revocation; admin-gated rebuild; no-indexer 503.

## 5. Not done in R7 (honest list)

- HTTPS termination for non-loopback deployment, durable tamper-evident audit, browser token storage
  (keep tokens in session memory — no persistence implemented), per-client resource-aware rate limits.
- Explorer integration of `index.html` + `live.html` into one interface with 2D/3D graph navigation.
- Multi-process node harness; epochs, vote locking, view-change; state-sync protocol.
- WP-7 ecosystem adapters, WP-8 reference apps, WP-9 benchmarks, WP-12 independent qualification.

## 6. Next ready packages

1. Owner rotation → `gh_api_push` dry-run (`expected_head` = `7e66ab0d…`) → publish with trailer → verify
   read-back + CI.
2. Gateway: durable audit (append-only file + hash chain), HTTPS guidance, indexer rebuild UI in live.html.
3. Consensus: vote locking + epoch/validator-set transition records; multi-process harness (separate
   interpreter processes on localhost sockets).
4. Explorer: merge snapshot panel into live explorer; graph view of edges/nodes from `/v1/blocks`.
5. WP-8/9: bounded reference app (provenance receipt chain) + benchmark script (raw measurements).
