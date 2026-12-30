# Layer Model — 24 functional layers (mapped onto the 11-layer architecture)

**Status:** architecture catalogue extension. The original 11-layer model
(`docs/research/INTERNET_CENTRALISED_VS_DECENTRALISED.md` §1, `FULL_STACK_CATALOGUE.md` §1) is preserved
unchanged; the 24-layer model is a **subdivision/extension** of it, used for requirement tracking.

Maturity legend: `P` prototype implemented (this repo) · `D` documented/designed · `O` outstanding.
"Licence" = licence of the reference technology to reuse (verify before adopting).

| # | Layer | Subdivision of (11-layer) | Repo status | Reference standards / reusable tech | Licence (ref) | Acceptance criteria (functional) |
|---|-------|---------------------------|-------------|--------------------------------------|---------------|----------------------------------|
| L0 | Physical infrastructure | L0 | O | devices, networks, servers, energy | — | out of scope; hosts can run a node |
| L1 | Networking & transport | L0 | O | libp2p, QUIC, WebRTC, WebTransport, relays, gateways; Tor/I2P | MIT / Apache-2.0 / MPL-2.0 | two nodes exchange a signed node and a content CID |
| L2 | Consensus & verification | L2 | P | PoS/DPoS/PoA/PoC/PoH/PoW-lite engines (`consensus.py`); finality checkpoint | own code (MIT) | engine selected by governance; equivocation slashed; finality rule tested (WP) |
| L3 | Ledger & settlement | L2 | P | authenticated labelled DAG (`graph.py`); channels (`channels.py`); Nostr anchors; rollup commitments | own code (MIT) | causal order deterministic; integrity check; batch inclusion proofs |
| L4 | Naming & addressing | L1 | P/D | site ids, DID (`identity.py`), Nostr npub, domain aliases; ENS/Handshake/NIP-05 as interop | MIT/Apache-2.0 (ENS, Handshake) | resolve `domain → site_id → manifest → content root`; multi-source fallback (WP) |
| L5 | Identity & trust | L1 | P | DID doc + rotation + capability tokens (`identity.py`), credentials (VC/EAS pattern) | W3C specs; own code MIT | rotate key; verify rotation chain; capability allows/expires |
| L6 | Privacy & security | L6 | P/D | Ed25519/Schnorr (`crypto.py`), SHA-256 canonical hashing, capability tokens; ZK/TEE roadmap | own code MIT; libsodium/libsecp256k1 for prod | no float/secret on-chain; replay protection; constant-time libraries in prod (WP) |
| L7 | Storage & synchronisation | L3 | P | content-addressed store (`storage.py`), CIDs, content roots; IPFS/Arweave/Filecoin as backends | MIT/Apache-2.0 (IPFS, IPLD) | put/get by CID; content root commitment; restore after restart |
| L8 | Cloud & edge infrastructure | L4/L5 | O | Akash, Golem, iExec, Phala, ICP canisters, Cartesi, anycast gateways | Apache-2.0 / MIT (verify each) | execute a job on external compute and receive a verified receipt (WP) |
| L9 | Compute & execution | L4 | O | WASM/WASI runtime adapter; zkVM (RISC Zero, SP1), TEE; EVM/SVM compat as options | Apache-2.0/MIT (verify) | deterministic job executes; proof/attestation verifies; gas metering |
| L10 | Orchestration | L4/L5 | O | workload scheduling, service discovery (`services.py` initial registry), agents | — | scheduler assigns jobs; failover; discovery by capability |
| L11 | Data & knowledge | L5 | D | off-chain databases, schemas, knowledge graphs; Tableland/Ceramic/Kwil/CRDT options | MIT/Apache-2.0 (verify) | indexer projects ledger+relays into queryable state (WP) |
| L12 | Search & discovery | L5 | O | Meilisearch/Typesense/OpenSearch; client-selectable ranking; service directory | MIT/Apache-2.0 | query returns ledger-derived results with provenance pointer |
| L13 | Presentation & graphics | L6 | P | Three.js explorer (`explorer/index.html`), control panel (`app/index.html`), WebGPU/Canvas | MIT (three.js) | 2D/3D views render from snapshot; node inspect; filters |
| L14 | Operating environment | L6 | D | browser/PWA shell, WASI, **Aetherius OS** integration, native clients (Capacitor/Flutter) | MIT/Apache-2.0 | app bundle = CID + manifest; launch from on-chain name |
| L15 | Application framework | L7 | D/P | `sites` manifest field, service descriptors (`services.py`), capability tokens, SDK/API (CLI + Python API) | own code MIT | manifest validated; permission checked; API exposes node status/snapshot |
| L16 | Communication | L7 | P | Nostr bridge (`nostr.py`), NIP-01 events, anchor roots; Matrix/WebRTC/LiveKit as off-chain transport | MIT (nostr libs are MIT/Unlicense) | sign/verify NIP-01 event; anchor batch; verify against anchor |
| L17 | Marketplaces & commerce | L7/L9 | P/D | `economy.py`: TokenRegistry, ConstantProductPool, AffiliateProgramme; NIP-15/99 listings pattern | own code MIT | token create/mint/burn/approve; swap with slippage/min-out; split sums to sale |
| L18 | Finance & economics | L9 | P | `amount.py` integer money, `economy.py` (rewards, fiat adapter, tax lots), `channels.py` rewards | own code MIT | no float; sum conservation; fiat adapter boundary; tax FIFO |
| L19 | Governance & legal | L10 | D | DAO patterns (Safe/Snapshot/Tally), EAS attestations, dispute escalation; compliance notes | MIT (OZ, Safe) | proposal→vote→execute on a prototype contract; policy docs |
| L20 | Games & virtual worlds | L7/L8 | D | engines + WebGPU, rollup/channel for state (pattern exists), ERC-6551, VRF, TEE servers | MIT/BSD (Godot MIT, Three.js MIT) | game receipt batch anchors; provable randomness; item ownership state |
| L21 | Scientific & industrial services | L7/L11 | D | provenance records, datasets in content storage, supply-chain attestations (EAS pattern) | — | dataset hash anchored; experiment provenance verified; IoTE event anchored |
| L22 | Artificial intelligence | L4/L7 | D | NIP-90 DVMs, TEE-attested inference, agent identity (`identity.py`), service descriptors | MIT/Apache-2.0 (verify) | agent = DID + capability; job receipt signed & verified (`services.py`) |
| L23 | Applications & commercial ecosystems | L7 | P/D | sites + pages + tokens + services; app directory in control panel | own code MIT | publish site, page, service; discover; render |

## Cross-cutting requirements (all layers)

| Requirement | Implementation status |
|---|---|
| **Interoperability** (centralised · decentralised · federated · hybrid · offline) | Partial: gateway interop documented; Nostr + ledger built; Web2 SSO / OIDC bridge planned (WP-6). Offline operation: local state file; no sync yet. |
| **Recovery** (key recovery · backups · disaster recovery · service migration) | Partial: node snapshot save/load + replay-safe restart; DID key rotation + capability tokens; social recovery/KMS planned. |
| **Sustainability** (energy accounting, renewable scheduling, hardware reuse) | Outstanding (D only): schema for compute energy receipts proposed in WP-9. |
| **No mandating crypto for ordinary users** | Design requirement: ordinary sites can be "rung 1/2" (anchored/named) and still work through `https://` gateways with conventional login and payments; wallet optional. |

## Mapping summary (11 → 24)

| 11-layer | 24-layer children |
|---|---|
| L0 Physical & routing | L0, L1 |
| L1 Naming & identity | L4, L5 |
| L2 Ledger & consensus | L2, L3 |
| L3 Storage | L7 |
| L4 Compute | L8, L9, L10 |
| L5 Data services | L11, L12 |
| L6 Front-end runtime & OS | L13, L14 |
| L7 App model | L15, L16, L23 (+ L17, L20, L21 partially) |
| L8 Games | L20 |
| L9 Money | L18 (+ L17) |
| L10 Governance/legal/security | L19, L6 |
| — (new) | L22 Artificial intelligence; L21 Scientific/industrial; L17 Marketplaces (split from L7) |
