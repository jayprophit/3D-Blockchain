# CHECKPOINT R6 — finality tracker, live explorer wired to gateway, header-only publish adapter

**Date:** 2026-12-30 · **Author:** Pi · **Spend:** £0 · **Publication:** paused (3DP-F001 open)

## 1. Track A — credential incident

- Exposed credential NOT used; no publication this round (R4 `0289b3e`, R5 `c3612b6`, R6 local only; remote `main` = `7e66ab0d`).
- **`gh_api_push` implemented** in the `gh_push` extension (loads cleanly). Mechanics: GitHub REST Git Data
  API — GET ref/commit/tree to diff against the local working tree (only changed files are blobbed),
  POST blobs → tree (with `base_tree` + `sha:null` deletions) → commit (parent = remote head) → PATCH ref
  (no force). Token is read from the secret and sent **only** as `Authorization: Bearer …`; it never
  appears in a URL, git config, file, or process argument; all error text is redacted. Returns a
  publication receipt (commit, tree, parent, changed, deleted, URL). Idempotent: "nothing to publish"
  when the tree matches. **Status: unqualified — cannot be exercised until the owner rotates the PAT.**
- Owner action unchanged: revoke exposed PAT → new fine-grained PAT (only `jayprophit/3D-Blockchain`,
  Contents R/W) → replace `GITHUB_TOKEN` secret → say "push".

## 2. Track B — hosted CI

Runs #1–#3 still **queued**; `main` = `7e66ab0d`; `dot/recursive-manifest-integrity-20261230` (`0e292356`)
reconciled as a concurrent branch (not from this device). No hosted qualification claimed; no repeated
dispatch.

## 3. Local qualification

`python3 tools/ci_report.py` → **61/61 tests pass, 22/22 gates PASS**; evidence manifest refreshed.
New gates: `finality_tracker`, `live_explorer`.

## 4. Delivered in R6

| WP | Deliverable | Detail |
|---|---|---|
| **WP-2c** | `genesis3d/consensus_finality.py` | `FinalityTracker(vset)`: accepts a `VoteCertificate` only if it verifies against the validator set, the block exists in the ledger and the certificate height matches the ledger height; **at most one certificate per (height, view)** — a conflicting certificate for another block is rejected and recorded in `conflicts` (quorum-honesty assumption: < quorum equivocates); duplicate identical certificate is a no-op; `highest_certificate()`; `finalised(ledger, depth)` = highest certified block + ancestors at least `depth` below. Explicitly bounded prototype — no epochs, no view-change, no slashing execution, no vote transport for certs, no formal proof |
| **WP-6b** | `gateway.py` | New endpoints `GET /v1/validators` (members, power, quorum bps/power/total) and `GET /v1/peers` (peer table), 503 when not attached; **CORS** (`Access-Control-Allow-Origin: *`, allow-headers Authorization/Content-Type, OPTIONS preflight → 204) so a browser page can call the gateway |
| **WP-6b** | `app/live.html` | **Live explorer** — a real fetch-based frontend against the `/v1` gateway: base-URL connect + status pill; tabs Overview (status + state root), Blocks (search box, table from `/v1/blocks`), Account (balance/nonce/**inclusion proof**), Validators, Peers, Search (`/v1/search` via indexer), Submit tx (capability-token `Authorization`, POST `/v1/transactions`, Anchor batch), Audit (admin token → `/v1/audit`). Responsive CSS, light/dark, graceful offline errors. (Not run in a real browser from this device — see limits.) |
| tests | `tests/test_r6.py` | FinalityTracker: accept/duplicate/conflict-rejected + conflict record, wrong height, unknown block, wrong validator set, depth finality, below-quorum; gateway: validators/peers content, CORS header + OPTIONS 204, bare-gateway 503; live.html artifact uses all required `/v1` endpoints and `fetch(` |

## 5. Tracks C–H status

- **C architecture:** unchanged (backbone + typed multidigraph + recursive manifests; no geometric limits).
- **D WP-1c:** accounts/tx-batches/proofs are reachable live through the gateway and the new live page; snapshot control panel (`app/index.html`) still separate.
- **E consensus:** certificate finality + conflict handling now present at module level; still **not production BFT**; multi-device/multi-process, epochs, view-change, slashing loop outstanding.
- **F explorer:** live frontend exists and is wired to the gateway API; browser-interaction qualification outstanding (no browser automation on this device against a live local server).
- **G/H:** ecosystem adapters, reference apps, benchmarks — not started.

## 6. Next ready packages

1. Owner rotates credential → run `gh_api_push` (dry-run first) to publish R4–R6, verify remote head + CI.
2. Wire `app/index.html` panels to the live gateway (or retire snapshot panel in favour of `live.html`).
3. WP-2c cont.: validator epochs, view-change, votes over `transport` to a multi-process node harness.
4. WP-5b: indexer rebuild endpoint in gateway + consistency status in `/v1/status`.
5. WP-10/11: reference app (wallet + manifest site + Nostr note) and benchmark script with raw measurements.
