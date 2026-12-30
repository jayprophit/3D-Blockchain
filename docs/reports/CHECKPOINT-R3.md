# CHECKPOINT R3 — publication resolved, 3D+ architecture, WP-1/2/3 prototypes

**Date:** 2026-12-30 · **Author:** Pi · **Spend:** £0

## 1. Publication — RESOLVED

| Item | Result |
|---|---|
| Recovery archive (preserve R2 before publishing) | `~/backups/3D-Blockchain-R2-2284718.tar.gz` (359 043 bytes, sha256 `88c018129772c513…`) + `.sha256` file. `git bundle` is not supported by the device's libgit2 build (`Command not found: bundle`), so a full tar.gz of repo + `.git` was used. |
| Credential used | existing `GITHUB_TOKEN` secret the owner stored for the `gh_push` extension (no device flow needed) |
| Remote baseline verified before push | `main` = `dbca0f0` (only commit) via GitHub API |
| Push | fast-forward only, `refs/heads/main` |
| **Remote head after push** | **`228471802145a064c536a9e96d693d98c49bc0e8`** — chain `dbca0f0 → fda753d → 95fef1a → db5449f → 2284718` (all four commits confirmed on GitHub via API) |
| Hosted CI | workflow `ci` run **#1** created for `2284718` (run id 52797235724); status at checkpoint time: **queued**. Hosted results are NOT yet claimed — verify at `/actions` after completion |

**Security note (action for owner):** on the first push attempt the extension's error output printed the
`GITHUB_TOKEN` value once (it was also trimmed of a leading space). The extension has been fixed to
redact the token, but the exposed PAT should be **rotated/revoked** in GitHub settings and re-added as a
secret. The token was never written to a file or committed.

## 2. Local qualification

`python3 tools/ci_report.py` → `evidence/ci-report.json`

- **49/49 tests pass** (41 R2 + 8 R3) in 164 s on device.
- **14/14 gates PASS**: unit_tests, cryptographic_correctness, consensus_invariants, ledger_persistence,
  restart_recovery, dependency_check, licence_check, artifact_integrity, explorer_functionality,
  cross_platform_api, **state_integrity, typed_edges, recursive_manifests, p2p_sync** (new).
- 45 artifacts hashed in the evidence manifest.

## 3. New engineering (R3)

| Module | What it does |
|---|---|
| `genesis3d/merkle.py` | domain-separated Merkle tree, roots, inclusion proofs (sizes 1…13 tested) |
| `genesis3d/tx.py` | **WP-1**: signed versioned tx envelope (domain tag, network id, nonce, fee, data), `Transaction.id`, Ed25519 sig, `AccountState.apply` atomic transfer/mint with fee account, `state_root()` Merkle commitment, account inclusion proofs, deterministic `replay()`, persistence codec |
| `genesis3d/edges.py` | **3D+**: append-only signed `EdgeRecord`s = typed attributed multidigraph: 20 pipeline types, parallel edges, both directions, unbounded degree, revocation/retirement as new versions, anchoring to ledger (`edge-batch`), rebuild from ledger |
| `genesis3d/recursive.py` | **R3 recursive blocks**: signed `Manifest` (components = file/asset/table/manifest…), recursive `resolve_tree` (depth cap, cycle rejection), versioned updates with `parent`, shared-component detection, `commit_manifest` → `domain-root` node, rebuild from ledger |
| `genesis3d/finality.py` | **WP-2 (part)**: deterministic head selection `(height, branch_stake, -id)`, branch/ancestor helpers, equivocation evidence, finality depth set. Explicitly **not** distributed consensus |
| `genesis3d/p2p.py` | **WP-3**: signed peer envelopes (`hello`, `get_nodes`, `nodes`), peer table, pull-based bounded sync (≤200 nodes/msg), idempotent, forged-message and forged-node rejection, in-memory transport with cut/heal partitions and byte accounting; 3-node sync + partition recovery tested |
| `tests/test_r3.py` | 8 tests covering the above |
| docs | `3DPLUS_MYCELIUM_SPEC.md`, `RECURSIVE_BLOCK_SPEC.md`, `LAYER_MODEL_48.md` (all earlier specs preserved) |

## 4. Owner architecture correction — status

- X/Y/Z = ledger aspects; **no connection-count or geometric limit** — recorded as normative in
  `3DPLUS_MYCELIUM_SPEC.md` §1; implemented via `edges.EdgeRecord` (degree unbounded; test: hub with 30
  typed edges; parallel + bidirectional edges between a pair).
- Six structures separated: canonical backbone (`graph` parents + `finality`), ledger graph (`graph` +
  `edges`), Merkle auth (`merkle`, `tx`, `channels`, `nostr`), communication mesh (`p2p` prototype),
  data network (`storage` prototype), computing network (`services` prototype).
- Block immutability: edges are new records (versioned, revocable); nothing edits finalised nodes.
- Recursive blocks: implemented as domain manifests (nested manifests, shared components, versions).
- 48-layer taxonomy: documented and mapped to 24/11 layers with status.

## 5. Work-package status

| WP | Status |
|---|---|
| Publication | **Done** (remote head 2284718; hosted CI run queued) |
| WP-1 tx envelope + state roots | **Done (core)** — tx/state module + proofs + replay; wiring tx roots into ledger nodes + GenesisNode integration outstanding |
| WP-2 consensus/fork choice | **Partial** — deterministic head rule + equivocation evidence + finality depth implemented; distributed validator agreement/liveness, partitions under consensus, slashing loop outstanding |
| WP-3 P2P network | **Partial** — signed messages, sync, partitions, rejection, in-memory transport; real sockets/WebSocket transport, peer discovery, gossip push, reconnect backoff outstanding |
| WP-4 trust/crypto | **Partial** — validator-signed verdict records outstanding; production crypto libs (libsodium/libsecp256k1) outstanding; PQ agility = research note only |
| WP-5 indexing/storage | **Outstanding** — indexer/search, SQLite persistence, pruning/archival modes |
| WP-6 gateway | **Outstanding** — HTTP API, auth/permissions/rate limits/audit, interactive write panel |
| WP-7 ecosystem federation | **Initial only** — service descriptors + local Agent Bridge adapter; real repo interfaces not yet inspected |
| Reference apps | **Outstanding** |
| Benchmarks | **Outstanding** — throughput/latency/bandwidth/storage/energy measurements not yet run |

## 6. Next executable work packages

1. **WP-1b** — integrate `tx.AccountState` into `GenesisNode`: pending tx pool, `tx-batch` ledger node
   with `tx_root` + `state_root`, persistence + tests; namespace-conflict rules for parallel domains.
2. **WP-2b** — validator set + signed votes → engine-backed fork choice, equivocation slashing loop,
   partition/delay simulation in a deterministic test harness.
3. **WP-3b** — socket/WebSocket transport adapter for `P2PService` (loopback multi-process qualification
   where the platform permits; otherwise a documented simulation harness), gossip push, reconnect.
4. **WP-4** — signed `TrustVerdict` records (validator key, policy id) bound into channel batches;
   crypto library qualification plan (libsodium via platform APIs, PQ roadmap note).
5. **WP-5** — SQLite-backed indexer (nodes, edges, txs, manifests) + query API + CLI search.
6. **WP-6** — local gateway HTTP server (`http.server`), token-auth writes via capability tokens,
   rate limits, audit log; wire control panel to the gateway.
7. **Reference apps** — wallet + identity + Nostr note + domain manifest demo script with test assets.
