# GENESIS MASTER SPEC — 3D Blockchain Branch

Distilled from the ChatGPT conversation *"3D Blockchain Development Proposal"* and its
**Genesis 3D Blockchain — Complete Chat Handoff** (73 sections). Section numbers in brackets refer to
the handoff. Where the conversation corrected itself, the corrected architecture is normative.

**Status vocabulary** — `PRODUCTION` · `PROTOTYPE` · `EXPERIMENTAL` · `RESEARCH` · `SPECULATIVE`,
and delivery readiness: `IMPLEMENT NOW` · `IMPLEMENT LATER` · `RESEARCH` · `REJECTED/OBSOLETE`.

---

## 1. Vision [§1, §53, §72]

An experimental **decentralised internet and financial infrastructure layer**, not just a coin:
distributed ledger + website infrastructure + application platform + identity system + financial
network + token platform + communications infrastructure + content provenance + developer platform +
3D graph explorer. It must support crypto, interface with fiat, differ from linear chains (X/Y/Z),
be visualisable as a 3D spider/network diagram, run across mobile/tablet/desktop/web, host dApps,
DEX, APIs, plugins, monitoring, mining, staking, minting, DeFi, swaps, user tokens, websites-in-chain,
participation rewards and a Web2↔Web3 bridge.

## 2. The XYZ model [§2–3]

- `x` = sequence / transaction / temporal dimension (integer order).
- `y` = namespace / application / domain / state dimension.
- `z` = relationship / context / branch / shard dimension.
- A block is a **node** in a multidimensional graph with explicit `parents`, `children`, `references`,
  state roots (`state_root`, `tx_root`, `content_root`), `proposer` and `signature`.
- **Rule:** visual 3D representation and consensus-critical ledger structure stay separate.
- *Implemented:* `genesis3d/graph.py` (`Coordinate`, `BlockNode`, `Ledger`).

## 3. Website = blockchain address [§4–5, §65–67]

- Website → persistent blockchain identity/address; pages live under it.
- Better model than "one mutable page in one block": distinct **site identity, page identity, page
  state, page revision, content object, interaction, transaction**.
- Page update event: `page_id, site_id, route, title, revision, content_hash, metadata_hash,
  previous_revision, permissions, author, timestamp, signature`.
- Site record: `site_id, owner_key, administrators, domain_aliases, created_at, current_state_root,
  content_root, permissions, token_id, application_manifest, signature`. Ownership transfers require
  signed state transitions.
- Addressing: `genesis://site-address/page`; gateways expose `https://domain/page` resolving
  `domain → site identity → site state → page identity → content`.
- *Implemented:* `genesis3d/sites.py`.

## 4. Content-addressed storage [§6]

Blocks carry hashes/ownership/permissions/state; storage carries HTML, CSS, JS, images, video, audio,
files. *Implemented:* `genesis3d/storage.py`.

## 5. Web2 + Web3 bridge and universal platform [§7, §8–12]

Interfaces: HTTP/S gateway, REST, GraphQL, WebSocket, WebRTC, JSON-RPC, SDK, CLI, plugin, extension,
native API. Applications comparable to: social (Facebook/Instagram/X/Snapchat), video (YouTube),
e-commerce (Amazon/Shopify), education (Udemy/Moodle), communication (WhatsApp/Zoom/Discord/Telegram).
Real-time media travels P2P (WebRTC/Matrix); only state/provenance is anchored.

## 6. Privacy and identity [§13–14]

Visibility: public, private, permissioned, invite-only, subscription-only, token-gated, enterprise,
community-controlled. Identity layer: wallet identity, DID, keypairs, profiles, app/site/organisation
identity, role-based permissions, reputation, reusable across apps. Private comms require real
encryption.

## 7. Native currency, mining, staking, DPoS, consensus [§15–19]

- Native currency earned for participation; anti-spam/anti-Sybil required (bots, fake engagement,
  wash trading).
- Mining: base block reward + fees. Staking: lock, eligibility, delegation, rewards, penalties,
  slashing, reputation.
- DPoS: users delegate to validators; rewards split validator + delegators.
- Consensus engines: PoW, PoS, DPoS, PoA, BFT family, PoC, PoH, hybrid — behind one
  `ConsensusEngine` interface; selected, not stacked.
- *Implemented:* `genesis3d/consensus.py`.

## 8. Tokens, swaps, liquidity, cross-chain [§20–26]

- Token factory: name, symbol, decimals, initial/max supply, mintable, burnable, transferable,
  owner, admins, metadata, website/product association, permissions, governance.
- Token ops: transfer, approve, transferFrom, mint, burn, balance, allowance, metadata.
  Standards: fungible, NFT, semi-fungible, membership, governance, utility, asset-backed, creator,
  reward.
- Website ↔ token registry: a site can have its own economy (private/transferable/tradable/
  governance/reward/redeemable).
- AMM for swaps: constant product `x*y=k` (also stable-swap, concentrated liquidity, order books,
  RFQ, routing); LP shares, slippage, min output, price impact, oracle protection, MEV.
- Cross-chain: bridges must have verifiable settlement — no invented balances. HTLC/atomic swaps:
  secret → hash → lock → reveal → settle/refund.
- *Implemented:* `genesis3d/economy.py` (`TokenFactory`, `ConstantProductPool`).

## 9. Speed, fees, rollups, precision [§27–30]

Parallel validation, batching, rollups (optimistic or validity proofs), L2/state channels,
sharding, graph execution. Fee components: base, execution, storage, priority, cross-chain, liquidity.
**Precision:** integer atomic units only (`Amount`, 18 decimals; Rust `u128`).

## 10. DeFi and fiat [§31–32]

DeFi modules: staking, pools, DEX, swaps, lending, collateral, yield, governance — modular, not welded
into the ledger. Fiat enters via a **Fiat Adapter Layer** (bank integration, payment provider,
stablecoin/tokenised deposit, regulated issuer); one wallet interface, explicit settlement boundary.
*Implemented (adapter interface + mock):* `genesis3d/economy.py`.

## 11. Capital gains and referrals [§33–35]

- Tax: configurable, versioned jurisdiction modules tracking asset, quantity, acquisition/disposal
  dates, cost, proceeds, fees, currency conversion, realised gain/loss, tax year. Off-consensus.
  *Implemented (FIFO lots, UK-style sample):* `economy.TaxLedger`.
- Referrals: rewards tied to genuine purchase/activity. **No unrestricted recruitment pyramids** —
  affiliate programmes, creator revenue share, merchant commissions, customer rewards.
  Example split of £100: merchant £94, network £1, affiliate £3, customer reward £2 (configurable).
  *Implemented:* `economy.AffiliateProgramme`.

## 12. Participation economy and creator economy [§36–38]

Emission limits, reward pools, anti-fraud scoring (PoC), reputation, rate limits, sinks, fees, burns,
governance. Creators monetise content via purchase, subscription, tips, token rewards, ads,
affiliate, royalties, NFT ownership, licensing. Validators earn block rewards, fees, storage,
validation, availability, delegation rewards.

## 13. Smart contracts, plug-and-play, platforms, APIs [§39–43]

Deterministic VM/runtime; Solidity compatibility, Rust, WebAssembly, Python tooling, TypeScript SDK.
Usable as API, SDK, plugin, extension, library, service, monitor, node, gateway, embedded component.
Cross-platform: Windows, Linux, macOS, Android, iOS/iPadOS, browsers, servers, cloud. APIs: REST,
GraphQL, JSON-RPC, WebSocket, gRPC, P2P, SDK. Endpoints: `/accounts /sites /pages /content
/transactions /tokens /swaps /staking /validators /marketplace /messages /governance`.
3D explorer: Three.js / WebGL / Babylon.js / WebGPU. *Implemented:* `explorer/index.html`.

## 14. Security, state roots, modularity [§44–51]

Canonical encoding, signatures (Ed25519), nonces, replay protection, chain/network IDs, deterministic
state transitions, secure randomness, rate limiting, anti-spam/Sybil, permissions, key storage,
auditing, limits, DoS protection. State commitments: Merkle trees / Verkle / authenticated DAGs.
Target layout in handoff §46. Early Python prototypes (Block, Blockchain, WebsiteBlockchain,
Transaction, CustomToken, TokenFactory, WebsiteTokenRegistry, TokenStaking, LiquidityPool,
CrossChainBridge, HTLC, ReferralSystem, Rollup, UserManagement, ContentManagement, Marketplace,
MessagingSystem) are **requirements, not production code** — known flaws: in-memory dicts, no P2P,
weak crypto, float balances, simplistic AMM/mining, no BFT, no VM, no serialisation.
Indexing and analytics are separate services; consensus core stays deterministic.

## 15. Governance [§52]

DAO-style, scoped: protocol upgrades, economic parameters, validator policy, treasury, community
rules, supported assets, grants, app governance. Sites govern themselves without controlling the
protocol.

## 16. Codex integration workflow [§54–60, §70, §73]

Existing Genesis repo is the target; do not build a disconnected project. Order: audit (no code
changes) → duplicate detection → gap analysis → architecture mapping → plan → small implementation →
tests → review → commit. Git safety: commit, tag `pre-genesis-integration`, branch
`genesis-integration`. Classify PRODUCTION/PROTOTYPE/EXPERIMENTAL/RESEARCH/SPECULATIVE. Provenance of
patented/external ideas must be documented.

## 17. Scale, node roles, application modularity [§61–64, §68]

Light clients, full nodes, archive, validators, storage, app nodes, indexers, gateways, relays.
Roles are capabilities. Developers compose modules (identity, profiles, feed, messaging, marketplace,
token, courses, video, DeFi) from an application manifest, without rebuilding the blockchain.

## 18. Delivery phases [§69]

0 audit & spec · 1 ledger primitives · 2 transactions & crypto · 3 state engine · 4 P2P ·
5 consensus · 6 site/page addressing · 7 content storage · 8 identity · 9 native token ·
10 token factory · 11 SDK/API · 12 website gateway · 13 3D explorer · 14 application modules ·
15 DEX/DeFi · 16 cross-chain · 17 fiat adapters · 18 security audit.

---

## Traceability matrix — what exists in this repository

| Capability | Handoff § | Code | Status |
|---|---|---|---|
| XYZ graph ledger | §2–3 | `graph.py` | PROTOTYPE (IMPLEMENT NOW) |
| Ed25519 signatures, canonical hashing | §2, §44 | `crypto.py` | PROTOTYPE |
| Deterministic Amount (18 dp) | §30 | `amount.py` | PROTOTYPE |
| Site/page revisions, ownership transfer | §3, §65–67 | `sites.py` | PROTOTYPE |
| Content-addressed storage | §4 | `storage.py` | PROTOTYPE |
| Consensus engines (PoS/DPoS/PoA/PoC/PoH/PoW-lite) | §7 | `consensus.py` | PROTOTYPE |
| Token factory + balances/allowances | §8 | `economy.py` | PROTOTYPE |
| Constant-product AMM | §8 | `economy.py` | PROTOTYPE |
| Interaction rewards w/ emission cap & anti-fraud | §7, §12 | `economy.py` | PROTOTYPE |
| Affiliate revenue share (compliant) | §11 | `economy.py` | PROTOTYPE |
| Fiat adapter interface | §10 | `economy.py` | PROTOTYPE |
| Capital-gains lots | §11 | `economy.py` | PROTOTYPE |
| 3D explorer | §1, §13 | `explorer/index.html` | PROTOTYPE |
| P2P, networking, persistence, VM, gateway, SDK/API, rollups, bridges, HTLC, identity/DID, DeFi lending, governance | §5–18 | — | RESEARCH / IMPLEMENT LATER |
| Unrestricted pyramid referrals | §11 | — | **REJECTED** |
| Float money, all-consensus-at-once, content-in-blocks | — | — | **OBSOLETE** |
