# CHECKPOINT R2 — 3D Blockchain engineering report

**Date:** 2026-12-30 · **Author:** Pi · **Budget:** £0 · **Scope:** response to the KAI → PI work order.

## 1. Remote publication

| Item | State |
|---|---|
| Remote baseline verified | `origin = https://github.com/jayprophit/3D-Blockchain`, `main` at `dbca0f0` (17 files, 20/20 checksum entries) — verified through the GitHub API before this phase |
| Local commits pending publication | `fda753d` research: internet centralised vs decentralised · `95fef1a` Nostr bridge + doc · `db5449f` full-stack catalogue + channels · plus the R2 commits listed in §8 |
| Push mechanism | GitHub device-flow authorisation was re-initiated for this round (GitHub CLI OAuth client, `repo` scope). **One tap on "Authorize github" in the browser card is required** — GitHub never grants repo write scopes to automated clicks (observed: button disabled for scripted interaction). The pull/push itself then runs with `git push` via a token held only in memory, deleted immediately after use. |
| Non-destructive | Fast-forward only, no force push, no fetch-overwrite of unrelated remote changes; remote was verified empty-of-other-commits on `main` |

## 2. CI and qualification results

Command: `python3 tools/ci_report.py` → **`evidence/ci-report.json`** (machine-readable manifest with per-test results, gate verdicts, environment, git head, and SHA-256 of every tracked artifact).

| Gate | Result | Evidence |
|---|---|---|
| unit_tests | PASS — **41/41** in 109 s (on-device) | `test_results` array |
| cryptographic_correctness | PASS | Ed25519 (sign/verify/tamper), BIP-340 Schnorr vector 0, NIP-01 ids, receipt domain separation, DID rotation |
| consensus_invariants | PASS | PoS/DPoS/PoA/PoC/PoH/PoW-lite, graph x-monotonicity, ordering, integrity |
| ledger_persistence | PASS | `GenesisNode.save/load` atomic JSON snapshot |
| restart_recovery | PASS | pending receipts, nonces, anchored locks, rewards, identity survive restart |
| dependency_check | PASS | stdlib-only import scan, zero third-party runtime deps |
| licence_check | PASS | MIT LICENSE present; three.js (MIT, CDN) listed |
| artifact_integrity | PASS | all required modules/docs/workflow present |
| explorer_functionality | PASS | embedded graph JSON parses; xyz present; ids unique; links resolve |
| cross_platform_api | PASS | all modules import & export cleanly; matrix in `.github/workflows/ci.yml` (3.11–3.13 × ubuntu/macos/windows) |

CI workflow: `.github/workflows/ci.yml` runs the same report on push/PR and uploads evidence artifacts. (First remote run will be observable once the commits are pushed.)

## 3. Formal 3D ledger architecture

→ `docs/architecture/MULTIDIMENSIONAL_LEDGER_SPEC.md`. Summary:

- **Classification:** authenticated, partially ordered **labelled DAG**; `x` = strict sequence rank along parent edges, `y` = namespace partition (conflict domain), `z` = relation tag; two edge kinds (`parents` = ordering, `references` = dependency); Ed25519-signed content-addressed nodes; content roots commit off-chain bytes.
- **Six validity invariants** I1–I6; whole-graph integrity check implemented (`verify_integrity`).
- **Ordering:** causal partial order `≺` via parents; deterministic total `causal_order()` (Kahn + `(x,id)` tie-break) — implemented & tested.
- **Conflict domains:** `(y,z)`; parallel validation = commutativity of independent domains; cross-domain `references` create one-way dependencies.
- **Fork choice / finality:** specified (height + stake + equivocation evidence) — **not yet wired** to `consensus.py` (declared gap).
- **Comparison** against linear chains, account chains, DAG ledgers, block-lattices, sharded ledgers, rollups/app-chains, content-addressed DAGs.
- **No novelty/performance claims**; benchmark plan is WP-2.

## 4. Interaction channel qualification

→ `docs/reviews/CHANNEL_QUALIFICATION.md`. Verdict: **signed-receipt batching + anchoring, not a qualified rollup.**
Hardening completed this round: domain separation, Merkle batch tree + inclusion proofs, validator-supplied (not self-declared) trust verdict, duplicate-anchoring lock, atomic reward accounting, bounded queues/batches/field sizes, persistent state + restart recovery, explicit "test assets only".

## 5. Catalogue mapping (11 → 24 layers)

→ `docs/architecture/LAYER_MODEL_24.md`: all 24 layers mapped onto the existing 11, with repo status (P/D/O), reference standards/technologies, licence notes and functional acceptance criteria; cross-cutting requirements (interoperability, recovery, sustainability, "no mandatory crypto").

## 6. Initial Agent Bridge integration

- `genesis3d/services.py`: signed, versioned `ServiceDescriptor` (name, version, provider, capabilities, endpoints, contracts) anchored in the ledger `services` namespace; `ServiceRegistry.index_ledger` rebuilds discovery; `get`/`find`/`has_contract`.
- `LocalAgentBridgeAdapter` (shared execution interface): deterministic tools `echo`, `sum`, `hash`; every task returns a signed `ExecutionReceipt` verified offline.
- Published in the demo node: `agent-bridge 1.0.0` with capability `execute`, endpoint `genesis://services/agent-bridge`.
- Tests: `TestServicesAndAgentBridge`.
- **Next:** real adapter bound to the Agent Bridge service, versioned contract digests (currently example hashes), Agent Bridge Comm for signed messaging (Nostr transport ready), and per-ecosystem service descriptors (11 repos) — WP-7.

## 7. Explorer and backend functionality

- `tools/genesis_cli.py` = backend: `init`, `demo`, `status`, `verify`, `snapshot`, `build-app`; state = atomic JSON snapshot of the whole `GenesisNode`.
- `app/index.html` = control panel generated from a live snapshot: Overview stats + integrity, Ledger table with filter/kind/search + node detail, **projected 3D map** (drag-rotate, tap node), Sites (pages/revisions/CIDs/manifest), Identity (DID, keys, endpoints), Storage & Channels (batches, rewards), Services, Tokens, Tools (snapshot inspector + CLI reference).
- Original `explorer/index.html` remains as the standalone 3D graph demo (graph JSON validated by CI).
- **Limitation (stated):** the panel is a snapshot view; mutating operations go through the CLI (commands shown in the UI). No server is hosted from the device.

## 8. New modules & commits in R2

| Module | Purpose |
|---|---|
| `genesis3d/identity.py` | DID doc, services, rotation chain (dual signature), capability tokens (UCAN-lite) |
| `genesis3d/services.py` | service descriptors/registry + Agent Bridge adapter + execution receipts |
| `genesis3d/node.py` | `GenesisNode` facade, `explorer_snapshot()`, atomic save/load, restart recovery |
| `genesis3d/graph.py` (+`sites.py`, `crypto.py`) | `next_x`, `height`, `tips`, `causal_order`, `verify_integrity`, archive codec, pubkey cache |
| `genesis3d/channels.py` | re-qualified implementation (see §4) |
| `tools/ci_report.py`, `.github/workflows/ci.yml`, `evidence/ci-report.json` | mandatory CI + evidence manifest |
| `tools/genesis_cli.py`, `tools/build_app.py`, `app/index.html` | backend CLI + control panel |
| docs: ledger spec, 24-layer model, channel review, this report | architecture/evidence |

## 9. Requirements coverage (work order §1–§11)

| WP | Requirement | Status |
|---|---|---|
| 1 | Publish commits | **Blocked on one user tap** (device flow re-issued); local ready |
| 2 | Mandatory CI | **Done** (workflow + report + evidence); remote run after push |
| 3 | Formalise 3D ledger | **Done** (spec; ordering/integrity code + tests); fork-choice integration outstanding |
| 4 | Expand catalogue to 24 layers | **Done** (`LAYER_MODEL_24.md`) |
| 5 | Qualify channels | **Done** (hardening + review); rollup backlog documented |
| 6 | Decentralised internet infrastructure | **Partial**: naming (site ids/DID/domain aliases), identity, Nostr, content-addressed storage, services, API/CLI, snapshot backup. Outstanding: P2P transport, indexer/search, gateway, persistence backend beyond JSON, package distribution, general backups |
| 7 | Full-stack application (explorer → management env) | **Partial/Done for snapshot scope**: control panel with 9 views; controls are read-only (CLI backend); needs live backend server & write actions |
| 8 | Ecosystem integration (11 repos) | **Initial**: descriptors + adapter + registry; real adapters/contracts outstanding |
| 9 | Apps & industries | **Documented**; no reference apps built yet |
| 10 | Security/privacy/governance | Threat model & secrets policy: docs; capability tokens + recovery basics; governance module outstanding |
| 11 | Continuous engineering | CI gates + per-test results + evidence; tracking table below |

## 10. Security and licensing findings

- **Secrets:** node state file (prototype wallet key) is git-ignored; the GitHub token never written to disk (in-memory env, file deleted); no secrets in commits (scanned file list).
- **Crypto:** pure-Python Ed25519/secp256k1 are correct (RFC 8032 / BIP-340 vector 0) but **not constant-time** — replace with libsodium/libsecp256k1 before production.
- **Channels:** trust verdict is operator-supplied (single-operator risk bounded by caps); batch bodies held by the operator until DA integration.
- **Privacy:** no personal data on-ledger; content is hashed; reminder that ledger data is permanent.
- **Test assets only:** GEN has no monetary value; no live issuance or transfer authorised.
- **Licences:** repo MIT; all runtime code original, stdlib only; three.js (MIT) via CDN for the explorer; reference projects listed with indicative licences (MIT/Apache-2.0/MPL-2.0) to be verified before reuse.

## 11. Blockers and next executable work packages

| Blocker | Impact | Mitigation / next |
|---|---|---|
| GitHub push tap not yet done | commits local only | one user tap on the open Authorize page; then push + verify CI |
| No P2P networking | single node only | WP-3: libp2p-style TCP/WS gossip prototype (or reference libp2p) + nodes exchange |
| No indexer/search | feeds/query missing | WP-5: `indexer/` projecting ledger+Nostr into feeds/search (off-consensus) |
| Transactions not serialised in nodes | `tx_root` unused | WP-1: signed tx envelope + state root Merkle (`state.py`) |
| Fork-choice/finality not integrated | multi-producer unsafe | WP-2: wire fork choice to consensus; equivocation slashing; benchmarks |
| Panel read-only | write ops need CLI | WP-6: local HTTP API (gateway/service) so the panel becomes fully interactive |
| Ecosystem repos not inspected | integration assumed | WP-7: probe the 11 repos for API contracts; add adapters |
| No reference apps | "apps & industries" documented only | WP-8: minimal social + marketplace reference app on the node |

### Next ready order
WP-1 (state/transactions) → WP-2 (fork choice + benchmarks) → WP-3 (P2P) → WP-4 (validator-attested trust verdicts) → WP-5 (indexer) → WP-6 (local gateway API + interactive panel) → WP-7 (Agent Bridge real adapter).
