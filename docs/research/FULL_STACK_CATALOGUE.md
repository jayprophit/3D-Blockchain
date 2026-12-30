# The Full Stack Catalogue
### What else has to exist alongside a blockchain + Nostr to rebuild the web — front end *through* back end, OSes, games, cloud services and everything in between

**Status:** RESEARCH / architecture synthesis for the GENESIS 3D Blockchain branch.
**Companions:** `INTERNET_CENTRALISED_VS_DECENTRALISED.md`, `BLOCKCHAIN_AND_NOSTR.md`.
**Question answered:** *"There's blockchain and Nostr — is there anything else that can be added so we get operating systems, games, websites, cloud services, other, etc. — the entire Web2 + Web3 as one combined, modified, advanced web network?"*

> **Answer in one line:** blockchain gives global agreement and money; Nostr gives portable keys and signed
> chatter. A whole internet also needs **transport, naming, storage, compute, data services, a browser/OS
> runtime, an app model, oracles, governance/legal rails and security** — ten families of building blocks, most
> of which already exist in some form and simply have to be chosen, bridged and standardised.

---

## 1. The eleven-layer map

| Layer | Job | Web2 incumbents | Decentralised building blocks (pick + standardise) | Still missing / hard | Genesis status (this repo) |
|-------|-----|-----------------|---------------------------------------------------|----------------------|---------------------------|
| **L0** Physical & routing | move packets | Tier-1 carriers, IXPs, CDNs | overlay meshes (Yggdrasil, cjdns), Tor/I2P, libp2p, QUIC, WebRTC | speed of light; DDoS economics; BGP itself | out of scope (assume internet transport) |
| **L1** Naming & identity | who is who, what is called what | ICANN/DNS, registrars, Google/Apple sign-in, CAs | DID/VC, SIWE, passkeys, **Nostr keys/NIP-05**, ENS, Handshake, ATProto handles | recovery, privacy-preserving attributes, browser-native resolution | `sites.SiteRegistry`, `crypto` Ed25519 keys; DID layer planned |
| **L2** Ledger & consensus | what happened, in what order | banks, clearing houses, databases | blockchains, DAGs, rollups (optimistic/ZK), channels, app-chains, PoH timestamps | light clients, state growth, MEV, governance capture | `graph.Ledger`, `consensus.py`, `amount.py` |
| **L3** Storage & data availability | keep the bytes | S3, GCS, Azure Blob, databases | IPFS/IPLD, Filecoin, Arweave, Swarm, Walrus, Storj, Sia, Hypercore; CRDT sync (Automerge, Yjs) | pinning incentives, pruning, GDPR erasure, permanent economics | `storage.ContentStore` (prototype) |
| **L4** Compute & execution | run logic | AWS Lambda, servers, VMs, GPU clouds | Wasm VMs (EVM, SVM, CosmWasm), zkVM (RISC Zero, SP1, Noir, Cairo), TEEs (SGX/TDX/SEV), compute markets (Akash, Golem, iExec, Phala), ICP canisters, Cartesi Linux | verifiable ML; general-purpose confidential compute; cost | deterministic unit tests only |
| **L5** Data services | find, index, feed, notify | Elasticsearch, Redis, Kafka, Algolia, FCM/APNs | The Graph, Subsquid, POKT, Waku, Push Protocol, Streamr, Nostr relays as pub/sub | decentralised search & ranking; mobile push without Apple/Google | none yet (needed early) |
| **L6** Front-end runtime | render + run apps | browsers, Chromium/WebKit/Gecko, app stores, ChromeOS | PWA, Service Workers, WebAssembly/WASI, WebGPU, WebContainers, **web desktops (orDOS)**, daedalOS/Puter-style shells | browser defaults; discovery/store; sandbox + permissions standard for dApps | `explorer/` (Three.js), no runtime yet |
| **L7** App model & modules | social, shop, learn, watch, chat | Meta, Amazon, Udemy, YouTube, WhatsApp, Discord | ActivityPub, ATProto, **Nostr/NIPs**, Matrix, WebRTC, Livepeer, PeerTube | unified app manifest + permissions; composable modules | manifest field in `sites`; modules to build |
| **L8** Games | play, own, trade | Steam, App Stores, XBL/PSN, cloud gaming | engines (Unity/Unreal/Godot, Three.js, WebGPU), rollups/channels for state, ERC-6551, MUD/Dojo, VRF (Chainlink, drand), Render/Theta | latency; fully-on-chain limits; anti-cheat; fair randomness standards | none yet (design in §4) |
| **L9** Money & economy | pay, earn, save, trade | Visa/Mastercard, PayPal, banks, Stripe | stablecoins, Lightning, L2 tokens, account abstraction (4337/7702), x402/L402, DEX/AMM, Superfluid/Sablier streams, on/off-ramps | fiat settlement, chargebacks, consumer protection, regulation | `economy.py` (tokens, AMM, rewards, affiliate, fiat adapter, tax) |
| **L10** Governance, legal, security | decide, enforce, audit | courts, regulators, terms of service, auditors | DAOs (Safe, Snapshot, Tally, OZ Governor), EAS attestations, Kleros/UMA disputes, legal wrappers, audits + Immunefi | liability, GDPR vs immutability, identity of legal persons, tax | `AGENTS.md` rules; governance planned |

**Reading rule:** *blockchain + Nostr cover L2 and half of L1/L7. Everything else on this list is a gap you
must fill to get OSes, games, websites and cloud services.*

---

## 2. Layer-by-layer: what to add and how it composes

### 2.1 Transport — the missing nervous system
- **P2P**: libp2p (DHT, gossipsub, hole-punching, QUIC, WebRTC/WebTransport); Holepunch/Hyperswarm; Iroh;
  Yggdrasil/cjdns meshes; Tor/I2P for anonymity; Waku for privacy-preserving messaging.
- **Browser side**: WebRTC + WebTransport + WebSockets to bootstrap relays; STUN/TURN (run by the community
  as relays); service-worker sync; offline-first queues.
- **Pattern for Genesis:** transport is *not* a ledger concern. The ledger carries identities, permissions,
  membership and payments; the transport layer moves bytes and events (Nostr relays for text, libp2p for
  content blocks, WebRTC for real-time, Matrix/Nostr for chat). Record transport endpoints inside the
  identity document / site manifest (like a DID `service` entry).

### 2.2 Naming & identity
- **Name = key, resolved through multiple resolvers**: Genesis `site_id` → (a) Genesis ledger record,
  (b) Nostr `kind 0` / `kind 30078` announcement, (c) ENS/Handshake/DNSLink fallback, (d) Nostr NIP-05 DNS
  handle. Give a human-friendly name layer on top (NIP-05 / DNS alias), never the other way round.
- **DID document** listing: Ed25519 keys (ledger), secp256k1 x-only npub (Nostr), service endpoints
  (`genesis://`, `ipfs://`, WebRTC relay, Nostr relay list), recovery commitments, attestations.
- **Credentials**: W3C VC + EAS-style attestations, ZK selective disclosure (prove "over 18", "degree",
  "member" without revealing the rest).
- **Recovery & custody**: social recovery / guardians, MPC wallets, remote signers (NIP-46), passkeys in
  Secure Enclave, hardware keys, session keys for apps (scoped capabilities like UCAN).
- **Anti-Sybil**: Proof-of-Contribution (already in `consensus.ProofOfContribution`), NIP-13 PoW on notes,
  relay membership, proof-of-personhood (research), reputation graphs.

### 2.3 Ledger & scaling — what a single 3D ledger cannot do alone
- **Rollups** (optimistic or validity) for high-frequency app state: social actions, game state, orders.
- **Payment/state channels** for instant micro-payments (Nostr zaps use Lightning; Genesis channels for
  interaction rewards).
- **App-chains / app-scoped namespaces**: `y` axis already models namespaces; a heavy app can get its own
  execution domain that periodically commits an anchor root to the main XYZ graph (exactly like Nostr
  anchoring).
- **Data availability**: blobs/commitment trees; sample-able availability; archival vs light nodes.
- **Time**: Proof-of-History tick chain for ordering within a namespace; ledger blocks give finality.
- **Implemented today:** `graph.Ledger` (authenticated DAG), `consensus` engines, `nostr.anchor_events`.
  **To add:** `rollup.py` (micro-interaction batches — implemented with this doc), state-root Merkleisation,
  light-client proofs.

### 2.4 Storage & data availability — "commit, don't embed"
- **Content-addressed storage**: IPFS/IPLD (directory CID = manifest root), Filecoin for persistence
  contracts, Arweave for permanent bundles (web desktops!), Swarm, Walrus/Sui, Storj/Sia; Hypercore for
  mutable per-user logs.
- **Incentives**: storage providers stake GEN/tokens; proof-of-retrievability/replication checks; storage
  rewards (spec §38); pinning as a paid service; erasure coding.
- **Private data**: client-side encryption (XChaCha20/Ed25519), threshold re-encryption (Lit-style), FHE /
  ZK for selective disclosure; keys never on-chain.
- **Structured data**: on-chain registries hold roots; relational/JSON data live in off-chain replicas; CRDTs
  (Automerge/Yjs) for collaborative documents synced P2P.
- **What can be embedded on chain**: `content_root`, manifests, permission roots, ownership, hashes of
  C2PA-like provenance records. Never the bytes.

### 2.5 Compute & execution — turning a ledger into a cloud
- **Deterministic state execution**: WASM VM (CosmWasm-style) or EVM/SVM compatibility layer for smart
  contracts; gas metering; deterministic arithmetic (`Amount`); state roots.
- **Verifiable off-chain compute**: TEE attestations (SGX/TDX/SEV) for confidential jobs; zkVMs (RISC Zero,
  SP1, Noir, Cairo) for proofs of correctness; optimistic challenge windows for big jobs; Cartesi-style
  Linux VM for full-stack apps; ICP canisters for web-serving Wasm.
- **Compute markets**: Akash/Golem/iExec/Phala style reverse auctions paid in GEN; GPU markets for AI
  (Render, io.net, Nosana); data vending machines (NIP-90) for agent jobs; Bittensor-style subnet incentives.
- **In-browser compute**: WebAssembly SIMD, WebGPU for rendering/ML, WebLLM/transformers.js for local
  inference; the user's device is the cheapest node.
- **Genesis side**: `consensus.ProofOfWorkLite` is mining, not general compute — add an `execution/` layer
  with a WASM runtime adapter and a job-market contract (research phase).

### 2.6 Data services — the part people forget
A blockchain is a terrible database to read from. Every real Web3 app has an **indexer**:
- **Indexers / query**: The Graph, Subsquid, Ponder, custom watchers; GraphQL/REST over projected state;
  reverse indexes built from ledger events + Nostr events.
- **Search**: open-source engines self-hosted (Meilisearch, Typesense, OpenSearch) fed by indexers; no
  decentralised web-scale search exists yet (open research problem).
- **Pub/sub & notifications**: Waku, Push Protocol, Nostr relays as fan-out; on iOS/Android push still
  routes through APNs/FCM (a real centralisation choke point — UnifiedPush/ntfy on Android only).
- **Feeds & recommendations**: off-chain ranking as *client-selectable algorithms* (ATProto-style custom
  feeds, Nostr clients, Genesis "feed modules") — not consensus.
- **Streams**: Streamr / Livepeer for media/data streams.
- **Implement in Genesis next:** an `indexer/` that watches ledger blocks + Nostr anchors and builds
  feeds/search/catalogue projections. Mark it clearly off-consensus.

### 2.7 Front-end runtime & operating systems
- **The browser is the OS now.** Everything below runs on WebAssembly + WebGPU + Service Workers.
- **Progressive Web Apps** (installable, offline, push where allowed) are the pragmatic "app store" unit.
- **WebAssembly/WASI + Component Model** is the portable OS ABI: one binary for desktop/mobile/web/edge.
- **Web desktops / shells**: orDOS, daedalOS, Puter.js-style, FriendOS — a desktop shell is just a static
  app bundle; pair it with a content-addressed bundle + on-chain name + manifest registry (§ `sites`).
- **Containerised web dev**: WebContainers/StackBlitz prove browsers can run Node/Linux toolchains — an
  IDE in a tab, backed by a bundle CID.
- **Native/mobile**: React Native/Flutter/Capacitor shell with embedded wallet SDK and local index; same
  bundle from content-addressed storage.
- **OS-level ideas**: immutable Linux + Wasm runtime + P2P filesystem (`genesisfs` over libp2p) + identity
  agent; a real desktop OS would be a Linux derivative with these daemons — feasible, big.
- **Missing standard:** an **application manifest + permission model for dApps** (routes, content roots,
  modules, requested capabilities: identity, payments, storage, notifications, camera…). Genesis `sites`
  manifest is a seed; formalise it as a spec.

### 2.8 Application modules (everything the web is used for)
| Web2 category | On-chain (ledger) | Off-chain (transport/storage) | Needed building blocks |
|---|---|---|---|
| Social / feeds | identity, follow roots, post commitments, rewards | Nostr notes, IPFS media, indexer feeds | relay lists, moderation lists, batched reactions |
| Messaging / calls | membership, payments, keys | NIP-17/44 DMs, Matrix rooms, WebRTC/LiveKit | push (APNs gap), spam control, MLS group encryption |
| Video / streaming | access rights, royalties, tips | HLS/DASH from IPFS/CDN, Livepeer transcode, P2P swarms | transcoding market, CDN peering, DRM-lite |
| E-commerce | orders, escrow, settlement, tokens, disputes | catalogue + images (IPFS), NIP-15/99 listings | buyer protection, shipping oracle, chargeback wrapper |
| Learning | certificates (VC/NFT), payments | video, PDFs, LMS state | assessment integrity, accreditation |
| Publishing / news | authorship, revision history, licences | HTML/CSS, IPFS/Arweave bundles | tip jars, paywalls via channels |
| Maps / local | place attestations, listings | MapLibre tiles, IPFS stores | geocoding, tile hosting |
| Email / calendar | key directory, payment | SMTP relays are centralised; alternatives (DMail, Waku mail, Nostr mail) immature | deliverability, spam, standards |
| Cloud / dev | payments, identity, permissions | compute/storage markets, Git (Forgejo, Radicle, NIP-34), CI runners | reproducible builds, secrets management (threshold), DDoS |
| AI services | agent identity, payment, attestation, model registry | inference on GPU markets, C2PA provenance, x402 payments | verifiable inference, privacy |
| Identity/B2B (SSO) | DID + VCs, capability tokens | OIDC bridge to Web2 (wallet-as-login, Web3Auth-style) | enterprise adoption, recovery |

### 2.9 Games — what to add to blockchain + Nostr
- **Ownership & economy on-chain**: items/characters/lands as tokens (ERC-721/1155-style; ERC-6551
  token-bound accounts let characters "own" inventory); marketplaces; royalties; guilds/tournaments stakes.
- **Game state off-chain, with periodic commitments**: rollups (Immutable/Ronin/Arbitrum Orbit-style),
  state channels for matches, peer-to-peer sync (Colyseus/WebRTC); commit batch roots to Genesis ledger
  (like `channels.py`).
- **Autonomous worlds**: MUD/Dojo-style on-chain state for small, composable worlds (Dark Forest lineage).
- **Provably fair randomness**: Chainlink VRF, drand — on-chain verifiable draws for loot boxes/matchmaking.
- **Identity & saves**: player identity = DID; save files encrypted in content-addressed storage; cloud
  saves via user-owned storage (no platform lock-in).
- **Engines**: Unity/Unreal/Godot → WebGPU/Three.js/PlayCanvas for in-browser; engine bundle = app CID.
- **Anti-cheat & anti-bot**: server-authoritative simulation with signed receipts; TEE-attested servers;
  proof-of-play receipts (signed inputs) committed per match.
- **Streaming / cloud gaming**: Huddle01/Livepeer/Theta/Render — closest thing to decentralised "GFN".
- **Latency truth**: competitive real-time gameplay will remain on centralised edge nodes; the chain holds
  ownership/settlement, not the 60 fps tick.

### 2.10 Cloud services — decentralising the back end piece by piece
| Cloud service | Web2 | Decentralised/alternative building blocks | Feasible at scale? |
|---|---|---|---|
| Compute / VMs | EC2, GCE, Droplets | Akash, Golem, iExec, Phala, Flux, IC canisters, Cartesi | partial (CPU yes; specialised/GPU improving) |
| Serverless functions | Lambda, Workers | Fluence, Phala, Hermes-style verifiable workers, Gelato/Chainlink Functions (oracle-style) | partial |
| Object storage | S3 | Filecoin, Arweave, Storj, Sia, Swarm, Walrus | yes for static content; latency higher |
| Databases | RDS, DynamoDB | Tableland, Ceramic, Kwil, OrbitDB; CRDT sync; self-hosted Postgres in compute markets | partial — indexing/latency are hard |
| CDN | Cloudflare, Akamai | anycast from community nodes, Pebble-CDN-like, Livepeer, IPFS gateways plural | partial |
| DNS | Route 53, registrars | Handshake, ENS, self-hosted resolvers, POKT-style | partial |
| RPC/indexing | Infura, Alchemy, Etherscan | light clients (Helios), POKT, The Graph, Subsquid | yes, already works |
| Secrets / key mgmt | KMS, Vault | threshold networks (Lit-style), MPC, Secure Enclave, capability tokens | partial |
| Auth | Auth0, Cognito | DID + SIWE + passkeys + OIDC bridges | yes (UX work) |
| Messaging | SQS, Pub/Sub | Waku, Nostr relays, Streamr | yes for events; queues immature |
| Email | SES, Gmail | no good decentralised email yet; DMail/Waku-based are research | no |
| Video conf | Zoom | Jitsi, LiveKit self-host, Huddle01 | yes for self-hosted rooms |
| CI/CD & code | GitHub Actions, GH | Forgejo/Gitea self-host, Radicle, NIP-34, Woodpecker | yes (self-hosted) |
| Analytics | GA, Mixpanel | off-chain indexers + Dune-style query; privacy-first count aggregators | partial |
| Notifications | FCM, APNs | Push Protocol, Waku, UnifiedPush (Android) | blocked on iOS |

### 2.11 Money & economy
Covered in `economy.py` and the handoff (§7–11): native GEN, token factory, AMM/DEX, staking/delegation,
interaction rewards with caps, affiliate revenue share, fiat adapters, capital-gains ledger.
**To add for "full Web2":** subscriptions/streaming payments (Superfluid/Sablier pattern), invoicing,
escrow & dispute arbitration, multisig treasuries (Safe pattern), stable-value unit (over-collateralised
or stablecoin adapter), account abstraction/relayers (gas sponsorship, session keys for games/apps),
on/off-ramp adapters, payments over HTTP (x402/L402), payroll.

### 2.12 Governance, legal, compliance
- **On-chain:** proposals, votes, delegation, treasuries, parameter modules, scoped governance (site-level
  vs protocol-level per handoff §52).
- **Dispute resolution:** optimistic escalation, arbitrator pools (Kleros-style, UMA-style), for marketplace
  and escrow conflicts.
- **Legal wrappers:** DAO LLCs (Wyoming, Marshall Islands), DUNA-style, foundations; terms of service per
  site; licence registry (Creative Commons, SPDX) on-chain.
- **Compliance reality:** KYC/AML for fiat adapters; MiCA-style stablecoin rules; securities law for
  tokens; GDPR conflict with immutability (store hashes + encrypted off-chain data, allow deletion of
  content while keeping commitments); content liability for gateways; CSAM/illegal-content processes;
  age assurance. **None of it is solved by a chain** — it is legal + product work.
- **Tax & accounting:** `economy.TaxLedger` FIFO lots; jurisdiction modules.

### 2.13 Security, verification, operations
- **Audit pipeline:** formal verification (Certora, K Framework), fuzzing (Foundry/Echidna-style),
  differential tests, threat modelling, third-party audits, bug bounties (Immunefi).
- **Key safety:** HSMs/secure enclaves, threshold signing, multisig, session scoping, revocation registries.
- **Runtime monitoring:** mempool watchers, MEV protection (commit-reveal, private orderflow), anomaly
  detection, incident response plan.
- **Dependency & supply-chain:** reproducible builds (SLSA), signed releases in manifests, SBOM.
- **Availability:** DDoS (anycast + rate limits), reorg handling, disaster recovery, multi-region gateways.

---

## 3. The Web2 ↔ Web3 bridge (so it works on day one for normal users)

1. **Progressive decentralisation ladder** (from the other research note): anchored → named on-chain →
   state on-chain → economy on-chain. Websites adopt one rung at a time.
2. **Gateways**: `https://domain → genesis://site/page` resolver; `*.eth.limo`-style gateways for
   ENS/IPFS; multiple independent gateway operators with DNS fallback.
3. **Dual-write / mirroring**: mirror Nostr posts and legacy web content; anchor content hashes in Genesis;
   export/import via standard formats (ActivityPub, ATProto, CSV, JSON).
4. **Wallets as login**: SIWE/SIWS, embedded wallets, passkeys, social recovery, sponsored gas
   (Paymaster), session keys — so Web2 users never see a seed phrase.
5. **Fiat & compliance bridges**: `FiatAdapter` to PSPs/banks/stablecoins; KYC on the fiat side only;
   tax reporting; merchant invoicing.
6. **Standards & manifests**: a single Genesis **App Manifest** (name, icon, routes, content root,
   permissions, modules, economy, privacy) — like `manifest.webmanifest` + OAuth scopes + app-store policy
   rolled into one. It is the missing "contract" between user, developer and gateway.

---

## 4. The gap list — what's genuinely still missing (research vs engineering)

| # | Gap | Type | Workaround today | Genesis candidate |
|---|-----|------|------------------|-------------------|
| 1 | Decentralised names resolved natively by browsers without gateways | engineering + browser politics | ENS/Handshake + gateway; browser extensions; PWA | site registry + resolver SDK + gateway pluralism |
| 2 | Light clients usable on phones | engineering | RPC providers (Helios, POKT) | Verkle/authenticated-DAG proofs; mobile light node |
| 3 | Search & discovery across a decentralised web | research | custom indexers | indexer layer + client-side ranking modules |
| 4 | Decentralised push notifications on iOS | platform block | Telegram/Discord bots; email | Waku/Push + email fallback |
| 5 | Verifiable AI inference & training | research | TEE attestation, opML, ZKML early | DVM + TEE attestation standards |
| 6 | Confidential smart contracts / private state | research | off-chain encrypted data + ZK proofs | FHE/ZK/TEE hybrid roadmap |
| 7 | Usable key recovery for billions | product + crypto | custodial wallets, smart accounts | social recovery / passkeys / MPC |
| 8 | Proof-of-personhood / Sybil resistance at scale | research | PoC caps, NIP-13 PoW, allow-lists | `ProofOfContribution` + reputation |
| 9 | Permanent storage economics | engineering | Filecoin deals, Arweave endowments | storage provider market with stakes |
| 10 | Decentralised email that delivers | engineering + deliverability | none good | DON'T — bridge to Web2 email |
| 11 | Legal identity + liability for DAOs/sites | legal | LLC wrappers, foundations | legal toolkit + terms registry |
| 12 | Privacy compliance (erasure) vs immutability | legal + design | hashes + encrypted blobs | `content_root` + deletable off-chain payloads |
| 13 | Real-time latency parity with CDNs | physics | edge CDNs; centralised relays | accept it — use CDNs as commodity anycast |
| 14 | Interoperability between chains & Nostr/ATProto/ActivityPub | engineering | bridges (often trusted), HTLC, IBC | bridge registry + proof-of-settlement |
| 15 | App store / discovery + permission model | engineering | wallets, DappRadar, GitHub | Genesis App Manifest + registry + storefront |
| 16 | Stable everyday money | economics + regulation | stablecoins (regulated) | fiat adapters + native token economy |

---

## 5. What to add to *this repository* — concrete backlog (priority order)

| Priority | Module | What it does | Depends on | Status |
|---|---|---|---|---|
| P0 | `genesis3d/channels.py` | Micro-interaction/session rollup: signed receipts → anchor root → `interaction-batch` ledger node; replay protection; reward claim via `InteractionRewards` | graph, crypto, economy | **implemented with this doc** |
| P0 | `genesis3d/identity.py` | DID document + service endpoints (Ed25519 key, Nostr npub, relays, gateway) + signed key rotation + capability tokens | crypto | next |
| P0 | `indexer/` (off-chain) | Watch ledger + Nostr anchors → feeds, search, catalogue, timelines | graph, nostr | next |
| P1 | `genesis3d/manifest.py` | App manifest spec + validator (modules, permissions, economy, privacy, content roots) | sites | next |
| P1 | `gateway/` (off-chain) | `genesis://` ↔ `https://` resolver serving site pages from CIDs; multi-gateway | sites, storage | next |
| P1 | `genesis3d/state.py` | Merkle/Verkle state roots and inclusion proofs per namespace | graph, crypto | next |
| P2 | `genesis3d/storage_market.py` | Storage provider registry, staking, retrieval receipts | economy | later |
| P2 | `genesis3d/execution/` | WASM runtime adapter + job market (compute) | state, economy | later |
| P2 | `genesis3d/disputes.py` | Escrow + optimistic dispute arbitration (kleros-lite) | economy, consensus | later |
| P2 | `genesis3d/names.py` | Domain ↔ site_id ↔ npub ↔ DID resolver with multi-source fallback | sites, nostr, identity | later |
| P3 | `genesis3d/rollup.py` (generalised) | Batch any signed txs, commit root, verify inclusion | channels, state | later |
| P3 | `genesis3d/bridge.py` | HTLC cross-chain / bridge registry | crypto, economy | research |
| P3 | `genesis3d/ai_agent.py` | Agent identity + NIP-90 DVM job descriptors + payments | nostr, economy | research |
| P3 | `apps/` modules | Social, marketplace, LMS, video, messaging, games reference apps | everything | later |

---

## 6. Reference projects (the "else" that already exists)

- **Transport/P2P:** libp2p, WebRTC, WebTransport, QUIC, Iroh, Hyperswarm, Yggdrasil, cjdns, Tor, I2P, Waku, Matrix, Nostr relays
- **Naming/identity:** DID Core, VC Data Model, SIWE, WebAuthn/passkeys, UCAN, ENS, Handshake, Namecoin, NIP-05, ATProto handles, EAS
- **Storage/DA:** IPFS/IPLD, Filecoin, Arweave, Swarm, Walrus, Storj, Sia, Hypercore, Automerge, Yjs, C2PA
- **Compute:** EVM, SVM, CosmWasm, ICP canisters, Cartesi, RISC Zero, SP1, Succinct, Noir, Cairo, TEEs (SGX/TDX/SEV), Akash, Golem, iExec, Phala, Fluence, Render, io.net, Bittensor, Gensyn, Phala, WebGPU, WebLLM, transformers.js
- **Data services:** The Graph, Subsquid, Ponder, POKT, Helios, Streamr, Push Protocol, UnifiedPush, Meilisearch, Typesense, OpenSearch, ntfy
- **Front-end/OS:** PWA, Service Workers, WASI Component Model, WebContainers, WebGPU, orDOS, daedalOS, Puter.js, Forgejo, Radicle, NIP-34, Git/CI runners
- **Apps/social:** ActivityPub (Mastodon, Pixelfed, PeerTube, Lemmy), ATProto (Bluesky), Nostr (Damus, Amethyst, Primal, Coracle), Farcaster, Lens, Matrix, Jitsi, LiveKit, Huddle01, Livepeer, Theta
- **Money:** Lightning, stablecoins, ERC-4337, EIP-7702, x402, L402, Superfluid, Sablier, Safe, L2 rollups (Optimism, Arbitrum, Base, zkSync, Scroll, Linea, Starknet)
- **Games:** Unity, Unreal, Godot, Three.js, PlayCanvas, MUD, Dojo, ERC-6551, Chainlink VRF, drand, Immutable, Ronin, Arbitrum Orbit
- **Oracles/bridges:** Chainlink, Pyth, API3, Redstone, UMA, Wormhole, CCIP, LayerZero, IBC, HTLC
- **Governance/legal:** Snapshot, Tally, OZ Governor, Safe, Kleros, Aragon, Gitcoin, Optimism RetroPGF, DAO LLC / DUNA wrappers
- **Security:** Foundry, Echidna, Certora, K Framework, Immunefi, OpenZeppelin Defender, Tenderly
- **Research:** Mob rule vs DHTs, Verkle trees/EIP-6800, Portal Network, EigenLayer AVS, restaking, FHE (Zama, Fhenix), ZKML/opML, proof-of-personhood (World ID, BrightID, Gitcoin Passport)

---

## 7. How it all clicks together for a single end-user scenario

**A user opens an orDOS-style web desktop on their phone:**
1. Resolver reads `alice.genesis` → Genesis ledger `Site` → manifest root → IPFS/Arweave bundle CID (L1/L3).
2. Service Worker caches the bundle; WebGPU renders the desktop; the shell's apps are listed in the manifest (L6).
3. "Log in" = passkey-unlocked Ed25519 key in Secure Enclave; DID ↔ Nostr npub linked by signature (L1).
4. She opens a game: engine bundle loads from the same CID; match state syncs over WebRTC/rollup; loot draw uses verifiable randomness; item ownership is on the ledger; save file is encrypted in content-addressed storage (L8).
5. She buys an item with GEN: sponsored gas, account abstraction; the seller's affiliate split runs via `AffiliateProgramme`; receipt anchored to the XYZ ledger (L9).
6. She chats with a friend: encrypted Nostr DM / Matrix room; membership and payments are on-chain; the message bytes never touch the chain (L7).
7. She posts in the desktop's social app: a kind-1 note on relays; every 5 minutes a `nostr-anchor` node records the batch root; her contribution score yields a small GEN reward, capped by `InteractionRewards` + `channels` (L2/L7/L9).
8. A dispute over an order goes to an optimistic arbiter contract; the merchant's reputation is an EAS-style attestation (L10).
9. All of it is discoverable through an off-chain indexer; a fallback `https://` gateway serves the same site on rungs 1–2 (L5).

That is the **combined modified advanced web network**: nothing new invented at the base — the new thing is
the *standard way the pieces fit*, with the ledger owning facts, Nostr owning speech, content-addressed
storage owning bytes, P2P owning transport, rollups/channels owning speed, and indexers owning discovery.
