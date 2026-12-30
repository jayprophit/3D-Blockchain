# Layer Model — 48-layer reference taxonomy (capability catalogue)

**Status:** proposed capability taxonomy; extends the 11-layer and 24-layer models (both preserved).
48 logical capabilities, **not** 48 services. Status: P prototype (this repo) · D designed/documented · O outstanding.

| Band | Layers | Map to 24-layer | Status / notes |
|---|---|---|---|
| **Physical & virtual infrastructure (1–6)** | 1 Physical hardware · 2 Virtual hardware · 3 Operating systems · 4 Virtual machines · 5 Containers · 6 Edge & IoT computing | L0, L8, L9, L14 | O/D (out of scope; targets: Linux, WASI, OCI, edge) |
| **Networking & communication (7–12)** | 7 Internet transport · 8 P2P networking · 9 Mycelium mesh routing · 10 Nostr communication · 11 Multipath encrypted transport · 12 Network discovery | L1, L16, L6 | P: 8 (`p2p.py` in-memory transport, signed envelopes, sync, partition/heal), 10 (`nostr.py`); O: 7 sockets adapter, 9 adaptive mesh, 11 multipath/erasure, 12 discovery (peer table only) |
| **Blockchain & verification (13–18)** | 13 Canonical blockchain · 14 Recursive domain ledgers · 15 Multidimensional graph · 16 Consensus & finality · 17 Merkle authentication · 18 Cross-domain settlement | L2, L3, L4 | P: 13 (`graph.py` + `finality.py` head rule), 14 (`recursive.py`), 15 (`edges.py` typed multidigraph), 17 (`merkle.py`, `tx.py` state roots); partial: 16 (single-node rule, not distributed consensus); O: 18 |
| **Data & storage (19–24)** | 19 Content addressing · 20 Distributed file systems · 21 Databases · 22 Object storage · 23 Indexing & search · 24 Replication & recovery | L7, L11, L12 | P: 19 (`storage.py`, CIDs), 24 (`GenesisNode` snapshot save/load, restart recovery); O: 20/21/22/23 (IPFS adapter, SQLite indexer, gateway) |
| **Identity & security (25–30)** | 25 Decentralised identity · 26 Domain ownership · 27 Authentication · 28 Authorisation · 29 Cryptographic key management · 30 Privacy & governance | L5, L6, L19 | P: 25 (`identity.py` DID + rotation), 26 (site owner + manifest owner), 27/28 (signatures, capability tokens), 29 (Ed25519 reference; native libs outstanding), 30 (docs + hashing policy) |
| **Computing & intelligence (31–36)** | 31 Distributed computation · 32 Smart contracts · 33 Serverless functions · 34 AI inference & training · 35 Collective intelligence · 36 Resource scheduling | L9, L10, L22 | P: 31/33 local adapter (`services.LocalAgentBridgeAdapter`); O: 32 VM, 34–36 |
| **Application infrastructure (37–42)** | 37 Web hosting · 38 Application hosting · 39 API gateways · 40 Component registries · 41 Cloud services · 42 Developer environments | L15, L14, L13 | P: 40 (`recursive.py` manifests + shared components), 39 (CLI + snapshot; HTTP gateway outstanding); O: 37/38/41/42 |
| **User & economic services (43–48)** | 43 Browsers & explorers · 44 Digital marketplaces · 45 Financial services · 46 Social & collaboration · 47 Multimedia & streaming · 48 Administration & analytics | L13, L17, L18, L23 | P: 43 (`explorer/index.html`, `app/index.html` control panel), 45 (`economy.py`, `tx.py` test assets), 46 (`nostr.py`, `channels.py`), 48 (`tools/ci_report.py` evidence, CLI); O: 44/47 |

## Cross-cutting requirements

| Requirement | Status |
|---|---|
| Centralised + decentralised + federated + hybrid + offline | D: gateway rung 1–2 lets ordinary sites work over HTTPS with conventional login; offline = local snapshot; federation = P2P sync prototype |
| Cross-platform | CI matrix Python 3.11–3.13 × ubuntu/macos/windows; frontends are browser HTML |
| Sustainability | O (schema proposed; no energy accounting yet) |
| Recovery | P: restart recovery + snapshot; O: key recovery/social recovery |
| Independent acceptance | O: local CI only; investigate Ergynth verification infrastructure |
