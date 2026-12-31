# CHECKPOINT R5 — socket transport, vote gossip, authenticated HTTP gateway

**Date:** 2026-12-30 · **Author:** Pi · **Spend:** £0 · **Publication:** paused (3DP-F001 open)

## 1. Track A — credential incident (open)

- No use of the exposed credential. Publication remains paused; R4 (`0289b3e`) and R5 commits are local.
- Residual scan repeated: no token-shaped strings in repo or `.git/config`; backup archive verified + test-restored (138 files, no token).
- **Mechanism replacement: designed, not yet implemented.** Planned: `gh_api_push` using the GitHub REST Git Data API (blobs → tree → commit → update ref) with the token sent only as an `Authorization` header via `fetch` — no credential ever placed in a URL, git config, or child-process arguments. It can only be qualified after the owner rotates the PAT and replaces the `GITHUB_TOKEN` secret.
- **Owner action still required:** revoke exposed PAT → new fine-grained PAT (only `jayprophit/3D-Blockchain`, Contents R/W) → replace secret → say "push".

## 2. Track B — hosted CI reconciliation

- `0e2923568fb2…` reconciled: commit **"Validate recursive manifest integrity and version lineage. Exact locally tested"**, parent `7e66ab0d`, on branch **`dot/recursive-manifest-integrity-20261230`** — not produced by this device; `main` remains `7e66ab0d`. Treat its evidence separately from main.
- Runs #1/#2/#3 remain **queued**; no hosted qualification claimed.

## 3. Local qualification

`python3 tools/ci_report.py` → **58/58 tests pass, 20/20 gates PASS**, evidence manifest refreshed.
New gates: `socket_transport`, `gateway_api`.

## 4. Delivered in R5

| WP | Module | What was implemented | Tests |
|---|---|---|---|
| **WP-3b** | `genesis3d/transport.py` | `SocketNetwork`: real TCP loopback transport with 4-byte length-prefixed JSON frames (max 1 MiB), per-node listener threads, directory routing, `cut/heal` partitions, byte/message accounting, malformed-frame rejection; drop-in compatible with `p2p.P2PService` | `TestSocketTransportAndVoteGossip` |
| **WP-3b** | `genesis3d/p2p.py` | `vote` message type (signed `PeerMessage` carrying a `Vote`), `broadcast_vote()` gossip, deduplicated vote store, `collect()` → quorum certificate via `voting.collect_certificate` | same |
| **WP-6** | `genesis3d/gateway.py` | Versioned JSON API **v1**: `Gateway.handle()` (pure) + `GatewayServer` (threaded HTTP on 127.0.0.1). Reads: status, state-root, blocks (filter/search/pagination), block by id, account (balance/nonce/**inclusion proof**), transaction, tx-batches, sites, page by route, services, identity, indexer search. Writes (capability-token `Bearer` auth): `POST /v1/transactions`, `/v1/transactions/anchor`, `/v1/receipts` (optional signed verdict), `/v1/receipts/anchor`. Per-token sliding-window rate limit (429), body limit 64 KB (413), 401/403/404/405 semantics, **audit log** (admin-only endpoint) | `TestGateway` |
| fix | `indexer.py` | thread-safe SQLite connection (`check_same_thread=False` + lock around search) so the HTTP gateway can query it | — |

## 5. Track C/D/E/F status

- **C architecture:** unchanged — canonical backbone + typed multidigraph edges + recursive manifests preserved; no geometric limits introduced by tx/vote/gateway work.
- **D ledger integration (WP-1c):** partial — tx state, tx-batches, accounts and proofs are now reachable through the gateway API; snapshot/panel wiring of tx-batches and indexer results is still outstanding.
- **E network/consensus:** sockets + vote gossip + certificate collection over the wire demonstrated on a single host (loopback, threads). **Not** qualified: multi-process/multi-device, view-change, finality integration, byzantine adversarial testing. Tally-level + loopback evidence only.
- **F interface:** gateway backend exists; the HTML control panel is still snapshot-based (not yet wired to the gateway; no write UI).

## 6. Blockers / next

1. Owner: rotate credential & replace secret → publish R4+R5 commits; implement & qualify `gh_api_push` (header-only auth).
2. WP-6b: wire `app/index.html` to the gateway (live fetch, write forms), add `/v1/validators`, `/v1/peers` endpoints (need P2PService/voting attachments).
3. WP-2c: validator set + view/epoch fields, votes over transport in multi-node harness, finality rule binding certificates.
4. WP-7: real Agent-Bridge / Agent-Bridge-Comm interfaces (repos not accessible from this device yet).
5. Benchmarks (WP-11) and reference applications (WP-10) — not started.
