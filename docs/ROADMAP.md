# Roadmap — Handoff §69 phases

Do not attempt the entire system at once. Each phase ends with tests and a review.

| Phase | Scope | State in this repo |
|---|---|---|
| 0 | Audit, specification corpus | ✅ `docs/` (this repo is the standalone 3D branch; the audit against the local Genesis repo is the next step when it is attached) |
| 1 | Ledger primitives: coordinates, block nodes, graph | ✅ prototype `graph.py` |
| 2 | Transactions & cryptography: canonical encoding, Ed25519, nonces/replay | ◐ Ed25519 + canonical JSON done; tx envelope + nonces next |
| 3 | State engine: state roots, balances | ◐ Amount + token ledger done; Merkle state root next |
| 4 | P2P networking | ☐ |
| 5 | Consensus: pluggable engines, finality, slashing | ◐ single-node engine prototypes done |
| 6 | Site/page addressing | ✅ prototype `sites.py` |
| 7 | Content-addressed storage | ✅ prototype `storage.py` (local dict store; IPFS-style backend later) |
| 8 | Identity (DID, profiles, permissions) | ☐ keys exist; DID layer next |
| 9 | Native token | ✅ prototype in `economy.py` |
| 10 | Custom token factory | ✅ prototype in `economy.py` |
| 11 | SDK / API (REST, JSON-RPC, GraphQL…) | ☐ |
| 12 | Website gateway (`https://domain → genesis://`) | ☐ |
| 13 | 3D explorer | ✅ static Three.js prototype `explorer/index.html` |
| 14 | Application modules (social, marketplace, courses, video, messaging) | ☐ |
| 15 | DEX / DeFi (AMM done; lending, yield) | ◐ AMM prototype |
| 16 | Cross-chain interoperability (HTLC, bridges) | ☐ research |
| 17 | Fiat adapters | ◐ interface + mock settlement |
| 18 | Production security / auditing | ☐ |

Legend: ✅ prototype present · ◐ partial · ☐ not started.
