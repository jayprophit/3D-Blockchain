# GENESIS — 3D Blockchain

> A multidimensional **X / Y / Z** distributed ledger, **websites-as-blockchain-addresses** web layer,
> and application infrastructure — plus an economy layer (tokens, DEX, staking, rewards, fiat adapters).

This repository is built from the ChatGPT design feed **"3D Blockchain Development Proposal"**
(Chapters 7–9) and its companion **ChatGPT Conversation Inheritance Handoff** (73 sections),
with the feed's later architectural corrections applied:

- **XYZ is a graph, not just three coordinate columns.** A block/node carries `x` (sequence),
  `y` (namespace / application / domain) and `z` (relationship / branch / shard), plus explicit
  `parents`, `children` and `references` edges. The 3D picture is a *view*; the ledger is an
  authenticated DAG.
- **Content lives off-consensus.** Consensus blocks carry hashes and state, never videos, images or
  whole websites (content-addressed storage carries the bulk).
- **No floating point money.** All balances are integer `Amount` values in atomic units (18 decimals).
- **One consensus interface, many engines.** PoS / DPoS / PoA / PoC / PoH / PoW-lite plug in behind a
  common `ConsensusEngine`; they are not all run at once.
- **Fiat is an adapter, not magic.** Fiat enters through explicit settlement adapters.
- **Referrals are tied to real sales** (affiliate revenue sharing), not recruitment pyramids.
- **Production vs. prototype vs. research** is stated explicitly everywhere.

Status of this repository: **prototype / specification stage** (feed §55–60, §69). The Python package
is a clean-room implementation of the feed's early prototypes with the corrections above so it can be
tested, not a production node.

## Repository map

| Path | What it is |
|------|------------|
| `docs/architecture/3D_Blockchain_Design_Overview.md` | Chapters 7–9 from the feed (multi-dimensional chain logic, universal coin economy, multi-proof consensus, blockchain-backed websites, app ecosystem, communication layer) + implementation notes |
| `docs/specifications/GENESIS_MASTER_SPEC.md` | The full handoff (73 sections) distilled into a requirements specification with status classification and delivery phases |
| `docs/ROADMAP.md` | Phase 0–18 plan from the handoff |
| `docs/architecture/MULTIDIMENSIONAL_LEDGER_SPEC.md` | Formal spec: what "3D" actually is (authenticated labelled DAG, X/Y/Z semantics, ordering, conflict domains, finality, commitments, pruning, comparison, gaps) |
| `docs/architecture/LAYER_MODEL_24.md` | 24-layer functional model mapped onto the 11-layer architecture, with status, reference standards, licences and acceptance criteria |
| `docs/reviews/CHANNEL_QUALIFICATION.md` | Review of `channels.py`: what it is / is not, 18 findings and resolutions, rollup backlog |
| `docs/architecture/3DPLUS_MYCELIUM_SPEC.md` | 3D+ owner correction: multidirectional mycelium ledger, typed multidigraph, six structures, canonical backbone + branches, limits |
| `docs/architecture/RECURSIVE_BLOCK_SPEC.md` | Recursive block / domain manifest spec |
| `docs/architecture/LAYER_MODEL_48.md` | 48-layer capability taxonomy mapped to 24/11 layers |
| `docs/architecture/CONSENSUS_SPEC.md` | WP-2b consensus spec: validator set, votes, quorum certificates, fault/liveness assumptions, limits |
| `docs/security/INCIDENT-3DP-F001.md` | Credential exposure incident: what happened, mitigation, residual risk, owner actions |
| `docs/reports/CHECKPOINT-R8.md` | R8 report: history-preserving publication package, FIN-009…012, tamper-evident audit chain, first raw benchmarks |
| `docs/reports/CHECKPOINT-R7.md` | R7 report: hardened `gh_api_push` (expected-base, deletion safety, read-back), finality rules v2 (FIN-001/002/005/006/007), gateway CORS policy + revocation + admin rebuild |
| `docs/reports/CHECKPOINT-R6.md` | R6 report: finality tracker, live explorer, header-only `gh_api_push` (unqualified until rotation) |
| `docs/reports/CHECKPOINT-R5.md` | R5 report: socket transport + vote gossip, HTTP gateway, incident status, blockers |
| `docs/reports/CHECKPOINT-R4.md` | R4 report: security remediation, WP-1b/2b/4/5 delivery, investigation positions, blockers |
| `docs/reports/CHECKPOINT-R3.md` | R3 report: publication, CI, new modules, WP status, next packages |
| `docs/reports/CHECKPOINT-R2.md` | Checkpoint report: publication, CI, coverage, security/licence findings, blockers, next work packages |
| `docs/research/FULL_STACK_CATALOGUE.md` | What else is needed beyond blockchain + Nostr to cover the whole web (front end & back end), OSes, games and cloud: 11-layer map, gaps, backlog |
| `docs/research/BLOCKCHAIN_AND_NOSTR.md` | Blockchain vs Nostr: what each guarantees, the NIP map, where each fits in Genesis, the anchoring bridge, limits |
| `docs/research/INTERNET_CENTRALISED_VS_DECENTRALISED.md` | Deep dive: where the internet is centralised per layer, the decentralised toolbox, what can be embedded on-chain (and what shouldn't), orDOS-style web-desktop case study, rules for Genesis |
| `AGENTS.md` | Instructions for Codex / coding agents operating on this repo (handoff §58–59) |
| `genesis3d/amount.py` | Deterministic money: `Amount` in integer atomic units, 18 decimals |
| `genesis3d/crypto.py` | Pure-Python Ed25519 signatures + canonical JSON + SHA-256 helpers |
| `genesis3d/graph.py` | `Coordinate`, `BlockNode`, authenticated-DAG `Ledger` (add, ancestry, queries) |
| `genesis3d/sites.py` | Websites as addresses: `SiteRegistry`, pages as revisions, ownership transfers |
| `genesis3d/storage.py` | Content-addressed storage (`ContentStore`) + content roots |
| `genesis3d/nostr.py` | Nostr bridge: BIP-340 Schnorr, NIP-01 signed events, anchor roots, anchoring relay events into the XYZ ledger |
| `genesis3d/channels.py` | Interaction rollup: signed receipts with replay protection → one `interaction-batch` ledger node per batch → capped rewards |
| `genesis3d/identity.py` | DID document (`did:genesis:<key>`), service endpoints, key rotation with dual signatures, capability tokens |
| `genesis3d/services.py` | Versioned signed service descriptors, capability discovery, Agent Bridge execution adapter + signed receipts |
| `genesis3d/merkle.py` | Domain-separated Merkle tree, roots and inclusion proofs |
| `genesis3d/tx.py` | WP-1 signed transaction envelope (network id, nonce, fee), atomic `AccountState`, Merkle state root + account proofs, deterministic replay |
| `genesis3d/edges.py` | 3D+ typed attributed multidigraph: append-only signed edge records, 20 pipelines, parallel/unbounded connections, revocation/versioning, anchoring |
| `genesis3d/recursive.py` | Recursive domain manifests: nested manifests, versions, shared components, cycle rejection, `domain:<name>` roots |
| `genesis3d/finality.py` | Deterministic head selection `(height, branch stake, -id)`, equivocation evidence, finality depth (single-ledger rule, not consensus) |
| `genesis3d/voting.py` | WP-2b: `ValidatorSet`, signed votes, quorum certificates, verification (bounded agreement prototype; not production consensus) |
| `genesis3d/transport.py` | WP-3b: TCP loopback transport with length-prefixed signed frames, partitions (cut/heal), accounting |
| `genesis3d/consensus_finality.py` | WP-2c: certificate-based `FinalityTracker` — conflict rejection per (height, view), depth finality, conflict records |
| `app/live.html` | Live explorer wired to the HTTP gateway (`/v1/status`, blocks, accounts + proofs, validators, peers, search, tx submit, audit) |
| `genesis3d/gateway.py` | WP-6: authenticated HTTP JSON API v1 (capability-token writes, rate limit, audit log) + threaded local server |
| `genesis3d/indexer.py` | WP-5: SQLite indexer (nodes, edges, txs, manifests, services), search/filter/pagination, consistency check, deterministic rebuild |
| `genesis3d/p2p.py` | Authenticated peer messages, pull-based bounded ledger sync, partition/heal simulation, forged-message rejection |
| `genesis3d/node.py` | `GenesisNode` facade: ledger + store + sites + tokens + rewards + rollup + identity + services, JSON snapshot persistence (atomic save / restart recovery), explorer snapshot |
| `app/index.html` | Control panel: overview, ledger explorer, projected 3D map, sites, identity, storage & channels, services, tokens, snapshot inspector (generated by `tools/build_app.py`) |
| `tools/genesis_cli.py` | Backend CLI: `init`, `demo`, `status`, `verify`, `snapshot`, `build-app` |
| `tools/bench.py` | WP-9 prototype benchmark (raw local numbers → `evidence/bench-latest.json`) |
| `tools/ci_report.py` | Qualification run: test-by-test results, dependency/licence/artifact/explorer/API gates, evidence manifest -> `evidence/ci-report.json` |
| `.github/workflows/ci.yml` | CI: matrix Python 3.11-3.13 x ubuntu/macos/windows running `tools/ci_report.py`, uploading evidence artifacts |
| `genesis3d/consensus.py` | `ConsensusEngine` interface + PoS, DPoS, PoA, PoC, PoH, PoW-lite |
| `genesis3d/economy.py` | Native token, token factory, constant-product AMM, staking/delegation, interaction rewards with anti-fraud caps, affiliate revenue share, fiat adapters, capital-gains lots |
| `tests/test_genesis3d.py` | unittest suite (`python3 -m unittest discover -s tests`) |
| `explorer/index.html` | 3D graph explorer (Three.js): the "spider diagram" — X sequence, Y namespace, Z relation |

## Quick start

```sh
python3 -m unittest discover -s tests -v      # 68 tests
python3 tools/ci_report.py                    # full qualification -> evidence/ci-report.json
python3 tools/genesis_cli.py demo             # create + populate node-state.json (test assets)
python3 tools/genesis_cli.py build-app        # regenerate app/index.html control panel
```
(The local node state file holds a prototype wallet key — it is git-ignored; never commit it.)

```python
from genesis3d.graph import Ledger, Coordinate, BlockNode
from genesis3d.crypto import new_keypair
from genesis3d.amount import Amount

sk, pk = new_keypair()
ledger = Ledger()
b0 = BlockNode.create(Coordinate(0, "genesis", "root"), payload={"hello": "3d"}, proposer=pk, secret=sk)
ledger.add(b0)
print(Amount.parse("1.5").atomic)   # 1500000000000000000
```

Open `explorer/index.html` in any browser to see a sample XYZ graph rendered in 3D.

## Design statement (handoff §72)

Genesis's 3D blockchain aims to be a multidimensional distributed ledger and application
infrastructure where a website has a persistent cryptographic identity; its pages, apps, content and
revisions are verifiable blockchain state; users own identities, content and assets; developers build
websites, dApps and communication systems on one infrastructure; participants earn rewards for
legitimate contribution; validators/stakers secure the network; users create tokens; assets trade
through native DEX/DeFi; and everything interoperates with Web2, Web3 and fiat — with the
relationships between transactions, applications, websites and state represented as an **X/Y/Z graph**
rather than a linear chain.

## License

MIT
