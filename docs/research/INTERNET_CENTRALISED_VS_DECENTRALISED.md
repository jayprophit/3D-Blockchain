# The Internet: Centralised vs Decentralised — and What Can Live On-Chain

**Status:** RESEARCH / orientation document for the GENESIS 3D Blockchain branch.
**Purpose:** Before deciding what Genesis should put on a ledger, describe honestly where the
internet is centralised today, what "decentralised" actually means at each layer, what already
exists, and which application functions belong on-chain versus off-chain.

> Rule of thumb used throughout:
> **On-chain = who, what happened, who owns it, what it costs, what the rules are, and a commitment
> to bytes. Off-chain = the bytes themselves, streams, secrets, speed, search.**

---

## 1. What "the internet" actually is

"The internet" is not one system. It is a stack of independent layers that were designed to be
federated at some layers and ended up concentrated at others.

| # | Layer | Examples of protocols / actors | Designed as | Reality today |
|---|-------|-------------------------------|-------------|---------------|
| 0 | Physical & routing | submarine/terrestrial fibre, IXPs, Tier-1 carriers, data centres, BGP, RPKI | network of networks | ~dozens of carrier groups; a misconfigured BGP announcement or a fibre cut reaches millions; route hijacks still happen (RPKI improves but is partial) |
| 1 | Numbering | IANA → 5 RIRs (ARIN, RIPE, APNIC, LACNIC, AFRINIC) → ISPs, IPv4 scarcity/NAT, IPv6 | delegated registry | functional delegation for IPs, but many ISPs and cloud IP ranges concentrate access |
| 2 | Naming | ICANN, 13 root-server identities (hundreds of anycast instances), ~1,500 TLDs, registrars, DNSSEC | delegated, hierarchical | root and TLD are single points of governance; registrar concentration; DNS filtering by ISPs |
| 3 | Transport | TCP/UDP/QUIC, TLS 1.3 | end-to-end | middleboxes, CGNAT, protocol ossification; the WebSocket/WebRTC/WebTransport players are browser-vendor-controlled |
| 4 | Trust / certificates | WebPKI, CAs, Certificate Transparency logs, Let's Encrypt, browser root stores | many CAs | a few CAs issue the bulk of certificates; browser vendors (Google, Apple, Mozilla, Microsoft) are the effective root-policy makers |
| 5 | Hosting & compute | AWS, Azure, GCP, Cloudflare, OVH, Hetzner, DigitalOcean… | many providers | three hyperscalers dominate cloud; a single `us-east-1` incident takes down a large slice of the web; the 2024 CrowdStrike outage showed how one software update can halt the world economy |
| 6 | Delivery | Cloudflare, Akamai, Fastly, AWS CloudFront, Google Global Cache | CDN peering | the majority of top websites sit behind a handful of CDNs/reverse proxies — centralisation of availability *and* of TLS termination |
| 7 | Content & apps | Google Search, Meta, X, TikTok, YouTube, Amazon, Shopify, WhatsApp, Discord, Spotify, Steam, Apple/Google app stores | platform | winner-take-most network effects; APIs and ranking are private; deplatforming or a ban decision is a single point of control |
| 8 | Identity & payments | Google/Apple/Facebook "Sign in", SMS OTP, passkey sync; Visa/Mastercard, SWIFT, PayPal, Stripe, banks | federated but platform-led | identity is rented from platforms; payments are reversible and permissioned with heavy KYC/AML |
| 9 | AI & compute | frontier model APIs (OpenAI, Anthropic, Google, Meta, xAI), GPU clouds | platform | inference concentrated in a few providers; weights and policies are closed |

### Three axes of decentralisation (Vitalik Buterin)

Useful for evaluating any claim:

- **Architectural** — how many independent computers can break the system if they stop working?
  (Bitcoin/Ethereum: thousands of nodes; a web app on one AWS region: one.)
- **Political** — how many people or organisations control the rules? (Bitcoin Core + miner
  ecosystem; a DAO; a company.)
- **Logical** — does the system behave like one single computer (a single state) or many
  independent ones? (A blockchain is logically centralised: one shared state; email is logically
  federated.)

**Key insight:** *No real system is fully decentralised.* Each layer makes a trade-off. The
important questions are (1) *who can unilaterally change or stop it?* and (2) *how easily can
users exit?* (fork the code, move the domain, export the data, port the identity).

### Why centralisation happens

- **Network effects** — a feed is valuable because the people you know are on it.
- **Economies of scale** — one data centre with cheap power and fibre beats many.
- **Latency physics** — CDNs push caches close to users; replication is costly.
- **Trust bootstrapping** — CAs and payment rails need recognised authority.
- **Convenience & recovery** — password resets, chargebacks, app-store curation.
- **Cheap compute and "free" services** — paid for by data and advertising.

### What centralisation costs

- **Single points of failure** (outages, cable cuts, bad config, BGP incidents).
- **Censorship and deplatforming** (payment processors, app stores, CDNs, registrars, DNS).
- **Surveillance and lock-in** (logs, metadata, proprietary APIs, non-portable data).
- **Governance risk** (terms change by one company; platform risk for businesses built on it).

---

## 2. The decentralised toolbox — what already exists at each layer

| Layer | Decentralised or federated options | What they actually decentralise | Limits |
|-------|-----------------------------------|----------------------------------|--------|
| Routing / transport | Tor, I2P, Yggdrasil, cjdns, libp2p, QUIC + WebRTC/WebTransport, Nostr relays, Matrix homeservers | who sees/passes your traffic | relay bottlenecks, latency, DDoS/NAT traversal, exit nodes scarce |
| Naming | ENS (.eth, L2 resolvers), Handshake (alternative DNS root), Namecoin, Unstoppable Domains, GNS (GNUnet) | who assigns names; records resolvable to keys | gateway/browser support; human-readable names still need resolvers; squatting |
| Content addressing | IPFS/IPLD, Filecoin, Arweave, Swarm, Hypercore/Dat, BitTorrent, Storj | one URL → one hash; content independent of server | availability needs pinning/incentives; gateways are centralised choke points |
| Compute / state | Bitcoin, Ethereum + L2s (rollups), Solana, ICP, Polkadot, Cosmos IBC chains, Near, Tezos | who validates state; one ledger not owned by a company | cost, throughput, privacy, MEV, governance capture by large staker/validator pools |
| Storage / databases | OrbitDB, GunDB, Ceramic, Tableland, Automerge/Yjs CRDTs, Hypercore | who owns and syncs the data | conflict resolution at scale, indexing |
| Identity | W3C DIDs + Verifiable Credentials, Sign-in with Ethereum (SIWE), passkeys (device-held, often synced via cloud), UCAN, Nostr pubkeys | who issues/controls the credential | recovery, key loss, privacy of correlation, verifier adoption |
| Social | ActivityPub (Mastodon, Pixelfed, Lemmy, PeerTube), AT Protocol (Bluesky), Nostr, Farcaster, Lens | who can ban you, who owns your graph | federation quirks, relay moderation, small user base, data portability is partial |
| Messaging | Matrix (+ bridges), XMPP, Nostr DMs, SimpleX, Session, Signal (server-side centralised, E2EE), Briar | who hosts the account | metadata, spam, push notifications depend on Google/Apple |
| Video/media | PeerTube (ActivityPub + P2P), Livepeer (transcoding), Theta, Streamr, IPFS + HLS, WebRTC swarms | distribution and reward | bandwidth, discoverability, lucrative ads still favour YouTube |
| Payments | Bitcoin + Lightning, stablecoins, L2 tokens, x402 / HTTP 402 style pay-per-request, account abstraction (ERC-4337) | who moves value, settlement | volatility, UX, off-ramps and KYC remain centralised |
| Governance | DAOs (ENS DAO, Onchain, Optimism, Arbitrum, Uniswap), Gitcoin, retro funding, Polkadot OpenGov | who decides protocol rules | voter apathy, whales, treasury capture |
| Web hosting | IPFS + ENS/IPNS gateways (eth.limo, dweb.link), Arweave + ArNS, Swarm, Freenet/Hypercore, "web desktop" SPAs like orDOS (see §5) | where the site's bytes live and who can take them down | gateway dependence (Cloudflare's IPFS gateway = centralised convenience again), performance, browser defaults |

**The pattern:** every decentralised system is *more federated at the edge* (many clients, many
nodes, many keys) and *still needs some concentrators* (gateways, relays, RPC providers, pinning
services, indexers, validators). The honest design goal is **reducing irreplaceable
intermediaries**, not eliminating all infrastructure.

---

## 3. What makes something a good "on-chain" citizen

A function is worth putting on-chain only when at least one of these is true:

1. **Shared state that untrusted parties must agree on** (ownership, balances, votes, order of events).
2. **Verifiability by anyone, without trusting an operator** (provenance, notarisation, audits).
3. **Censorship-resistant control of an asset or name** (keys → ownership can't be revoked by a platform).
4. **Programmable money and rules** (payments, splits, escrow, rewards, tokenisation).
5. **Public registry / directory** (names, manifests, identity roots, certificate registries).

And it should NOT go on-chain when:

- the data is **large** (media, page HTML, datasets) → use content-addressed storage + a hash on-chain;
- the data is **private or personal** (messages, PHI, PII) → encrypt or keep off-chain; a ledger is forever;
- it is **high-frequency ephemeral state** (cursor moves, game ticks, presence, keystrokes) → off-chain,
  maybe batched in state channels or rollups;
- it needs **speed and cheap mutation** (search indexes, feeds, recommendations) → off-chain indexer;
- it is a **secret** (keys, seeds, API tokens) → never on-chain, never in a block, never in a log.

### Cost intuition (order of magnitude, 2020s public chains)

- Writing **one 32-byte hash** (a content commitment) on a well-chosen L2 costs a fraction of a cent;
  on Ethereum L1 in calldata it has been tens of cents to a few dollars depending on gas and
  blob markets (EIP-4844 blobs, March 2024, cut L2 data costs by ~10–100×).
- Storing the **bytes of a 1 MB image on L1** would cost on the order of tens–hundreds of millions
  of times more than storing its hash — hence the "commit, don't embed" architecture.
- Dedicated storage networks (Filecoin, Arweave, Swarm) sell permanent or duration-based storage far
  cheaper, in exchange for their own trust assumptions (oracles, replication deals, bundling).

**Therefore:** the chain stores the *commitment* (`content_root`), the *ownership*, and the *rules*;
the data lives in content-addressed storage (IPFS/Arweave/Swarm or a community of pinned nodes).

---

## 4. What can be embedded on-chain — taxonomy

### 4.1 Fits well on-chain (embed / anchor)

| Function | What goes on-chain | What stays off-chain | Genesis module today |
|----------|--------------------|----------------------|----------------------|
| Site identity & naming | site address (= key), owner, admins, domain aliases, created_at, manifest root | DNS-like resolution UX, gateway | `sites.SiteRegistry` |
| Page / post revisions | signed revision record: route, title, rev no., content hash, metadata hash, prev rev, author, permissions | HTML, CSS, JS, images, video | `sites.PageRevision` + `graph` anchor nodes |
| App manifests | module flags (identity, feed, shop, courses, messaging…), economy settings, privacy defaults, version | app bundle (code, assets) | `sites` manifest field |
| Ownership & permissions | owner key, admin list, transfer signatures, token-gated rules, ACL roots | enforcement UX in clients/gateways | `sites.transfer_owner` |
| Tokens & memberships | token configs, balances, allowances, NFT/credential ownership | metadata JSON, images (hash referenced) | `economy.TokenRegistry` |
| Money flows | transfers, swaps, pools, split rules (affiliate), escrow, staking, rewards | bank/fiat rails via adapters | `economy.*` |
| Provenance & attestations | hashes + signatures + timestamps: "file X existed with author A at time T", edits history, licence grants | the file | `graph`, `crypto` |
| Identity roots | DID document / public keys, service endpoints, credential roots, revocation | profile fields, avatars, private claims (ZK proofs on demand) | planned (phase 8) |
| Governance | proposals, votes, delegation, treasuries, parameter changes | discussion forum | planned |
| Registry pointers | app directories, validator sets, oracle feeds, price data, bridge receipts | bulk data | planned |
| Micro-interactions (likes, views, rewards) | batched commitments in rollups/channels; anti-fraud scores | raw events stream, graphs | `economy.InteractionRewards`, `consensus.ProofOfContribution` |
| Time-stamping | Proof-of-History-style tick hashes, checkpoints | wall-clock display | `consensus.ProofOfHistory` |
| Credentials | verifiable certificates (education, memberships, licences) as signed records/NFTs | course content, exams | planned (phase 14) |

### 4.2 Poor fits — keep off-chain

| Function | Why not | Correct pattern |
|----------|---------|-----------------|
| Video, audio, large images, whole websites, datasets | size/cost; ledger bloat; permanent replication | content-addressed storage; store CID/hash + ownership on-chain |
| Real-time chat, voice, video calls | latency, volume, privacy | WebRTC/Matrix/Nostr + E2EE; anchor identity, payments, membership, or message-root hashes if needed |
| Private messages, personal data, health records | immutable public ledger conflicts with privacy law (GDPR erasure) | E2EE; ZK proofs; store nothing or only salted commitments |
| Passwords, private keys, API secrets | catastrophic leakage; immutable | never; keys live in wallets/secure enclaves |
| Search, recommendations, timelines, analytics | high write rate, bespoke logic, no consensus need | off-chain indexers fed by the ledger |
| Game ticks, editor state, presence | high frequency, ephemeral | state channels, rollups, client-side CRDTs |
| Heavy computation (ML training/inference, video transcode) | consensus cannot replicate it economically | off-chain compute + proofs (TEE/ZK) or optimistic challenge windows; pay on-chain |
| Fiat balances | a chain cannot settle fiat itself | `FiatAdapter` to bank/PSP/stablecoin rails |

### 4.3 The embedding ladder (from least to most on-chain)

1. **Anchored** — normal web app; periodically publish a hash/manifest on-chain (provenance only).
2. **Named on-chain** — the site is addressed by an on-chain name (ENS-like) that resolves to the
   manifest + content roots; content served over IPFS/Arweave from any gateway.
3. **State on-chain** — the app's core business state (accounts, posts, orders, credentials) is
   signed transactions on the ledger; the front-end is a static bundle in content-addressed storage
   (like a "web desktop" PWA).
4. **Economy on-chain** — tokens, payments, rewards, staking, governance in addition.
5. **Fully on-chain** — only possible for tiny apps (e.g., a pure on-chain game with small state) or
   with a chain designed for it (ICP-style WebAssembly canisters, app-chains, L2s).

Most real applications should sit at **level 2–4**. Trying to reach level 5 for a social network or
video platform is how projects burn money and die.

---

## 5. Case study — orDOS (ordos.io) and "web desktops" as on-chain apps

`ordos.io` presents itself as **orDOS — a Web Desktop**: a browser-based operating-system shell
containing Documents, Sheets, Slides, Notepad, Files & Backup, Image Editor, Media Player, Radio,
TV, notFLIX, Audiobooks, Stremio, BitChat, Emulators, Sync and Settings. It is a user-supplied
example of "an app/website on chain".

Why this class of app is a natural fit for on-chain embedding:

- **The entire application is static front-end assets + client-side logic.** Everything a
  "web desktop" shows (windows, apps, editors, players) runs in the browser; there is no bespoke
  server-side state machine needed to *deliver* it. That means the whole shell can be addressed as
  a **content bundle** (a directory CID on IPFS/Arweave/Swarm) and referenced by an **on-chain name**.
- **Apps inside it are themselves web apps.** Each mini-app is a bundle with a manifest; the desktop
  is a launcher. A registry mapping `app -> content hash + version + permissions` is exactly a
  Genesis **application manifest** and a `SiteRegistry` entry.
- **User data is separate from the app.** Files/notes belong to the user (encrypted or content-
  addressed), and the ledger only needs to carry *identity, ownership, sharing permissions, payments,
  and version hashes* — not the files.
- **The on-chain part can be thin and legible:** a name record (who owns `desktop.example`), a
  manifest root (what the desktop is), signed page/app revisions (what changed), optional tokens
  (premium apps, storage, subscriptions) and attestations (this build is signed by the publisher).

What would be embedded, concretely, for an orDOS-like app on the Genesis 3D Blockchain:

| Element | On-chain (ledger) | Off-chain (storage / P2P) |
|---------|-------------------|---------------------------|
| Shell identity | `site_id` = hash(owner key + name); domain alias record | — |
| App bundle (HTML/CSS/JS, wasm) | `content_root` of directory manifest | IPFS/Arweave blocks |
| Each revision/release | signed `PageRevision`/manifest node anchored in the XYZ ledger | bundle bytes |
| Mini-app registry | manifest entries: name, version, content root, permissions | icons, descriptions |
| User files/notes | ownership + permission records + hashes (optional) | encrypted blobs (user-held or pinned) |
| Chat (BitChat-like) | identity keys, payments, membership | P2P/E2EE messages (Matrix/Nostr/WebRTC) |
| Media streaming (TV, Radio, notFLIX) | access rights, payments, royalty splits | adaptive streams via CDN/P2P |
| Sync & backup | identity root, storage deals/incentives | encrypted chunk storage |
| Economy | tokens for apps/subscriptions/storage; affiliate splits; rewards | fiat via adapters |

**Lesson:** orDOS is evidence that a full desktop can be *packaged as a website*. The blockchain
does not need to run the desktop — it needs to **name it, version it, own it, pay for it and prove
it**. This is precisely the Genesis split: `sites.py` + `storage.py` + `graph.py` + `economy.py`.

---

## 6. Design rules this deep-dive yields for Genesis

1. **Commit, don't embed.** Block = hashes + state + signatures; content = content-addressed storage.
   (Already implemented: `BlockNode.content_root`, `ContentStore`.)
2. **XYZ addresses the graph, not the bytes.** `y` namespaces group site/app/domain state; `z`
   separates relations (pages, branches, shards). A "3D explorer" is a view over committed state.
3. **Keep a thin on-chain core and rich off-chain edges.** Static bundles (web desktops, dApps,
   PWAs) are the ideal first-class on-chain sites; media and real-time flows stay P2P/CDN.
4. **Indexers are not optional.** Feeds, search, timelines, app registries and analytics are
   off-chain projections of ledger events; never put them in consensus.
5. **Intents, not interactions, go on-chain per event.** Likes/comments/views are batched (rollup,
   channel, or periodic root). Rewards are computed from validated contribution with caps
   (`InteractionRewards`, `ProofOfContribution`).
6. **Identity is keys + DIDs; recovery is a social/legal problem**, not a protocol afterthought.
7. **Privacy by encryption, erasure by non-immutability.** Don't store personal data on-chain; store
   salted commitments or zero-knowledge proofs if a claim is needed.
8. **Fiat is a rail, not a token state** (`FiatAdapter`); bridges must prove external settlement.
9. **Every claim of decentralisation should name its concentrators** (gateway, relay, RPC provider,
   pinning service, indexer, validator set) and give an exit path.
10. **No pyramids.** Affiliate/revenue sharing tied to genuine sales (`AffiliateProgramme`).

---

## 7. Open research questions for Genesis

- **Availability layer:** Which content-addressed storage (IPFS + Filecoin, Arweave, Swarm) with
  which incentives for "pinning" by validated storage providers? (Phase 7)
- **Gateway decentralisation:** How do browsers resolve `genesis://site/page` without a single
  gateway? (browser extension? service worker? native resolver? DNSLink fallback?) (Phase 12)
- **State growth & light clients:** Verkle/authenticated-DAG proofs for mobile light clients;
  how much of the XYZ graph does a phone need? (Phase 3/13)
- **Rollup design for social micro-interactions:** validity vs optimistic vs channel-based; where
  do rewards get minted and how are Sybil scores proven? (Phase 15/18)
- **Identity recovery & key rotation without a central registrar** (social recovery, guardians,
  hardware enclaves). (Phase 8)
- **Legal:** GDPR vs immutability; content liability of gateways and storage providers; fiat
  adapter licensing. (Phase 18)
- **Measurement:** define metrics for "exit-ability" (time to migrate a site, number of independent
  gateways/validators, fraction of state reconstructible from user-held data).

---

## 8. Further reading (primary sources)

- Vitalik Buterin, "The Meaning of Decentralization" (2017)
- W3C DID Core & Verifiable Credentials data model
- IPFS / IPLD specifications; Filecoin & Arweave whitepapers; EIP-4844 (blob transactions)
- Handshake and ENS documentation; DNSSEC / RPKI RFCs (6480, 6811) for the centralised baseline
- ActivityPub (W3C REC), AT Protocol, Nostr NIPs, Matrix specification, Signal protocol
- Ethereum whitepaper; rollup-centrics roadmap; account abstraction (ERC-4337)
- "Internet Society" / Cloudflare Radar outage reports; BGP incident post-mortems
- orDOS — https://ordos.io/ (web desktop example, user-supplied)
- Ordinal/on-chain web projects: IPFS + ENS sites, Arweave "permaweb" apps, ICP canisters
