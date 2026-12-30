# Blockchain *and* Nostr — two different decentralisation machines

**Status:** RESEARCH / architecture note for the GENESIS 3D Blockchain branch.
**Companion to:** `INTERNET_CENTRALISED_VS_DECENTRALISED.md`.
**Implemented prototype:** `genesis3d/nostr.py` (BIP-340 Schnorr + NIP-01 events + ledger anchoring).

> **Short version:** a blockchain gives the world a *shared, ordered, costly-to-rewrite state*.
> Nostr gives the world *portable identities and signed messages anyone can relay*. They are
> complementary: **the ledger is the court of record; Nostr is the postal service and the
> bulletin board.** Nostr is not a blockchain and should not be forced to be one.

---

## 1. What Nostr is

Nostr = **Notes and Other Stuff Transmitted by Relays** — a minimal open protocol (NIP-01) for
signed events.

An event is JSON:

```json
{
  "id": "<sha256 of [0,pubkey,created_at,kind,tags,content]>",
  "pubkey": "<32-byte x-only secp256k1 public key, hex>",
  "created_at": 1760000000,
  "kind": 1,
  "tags": [["t", "genesis3d"]],
  "content": "hello nostr",
  "sig": "<64-byte BIP-340 Schnorr signature over the id>"
}
```

- **Identity** = a secp256k1 keypair (`npub…` / `nsec…` in bech32, NIP-19). No registrar, no
  account, no email. A DNS handle (`name@domain`, NIP-05) is optional convenience.
- **Publishing** = send the signed event to any number of **relays** (`wss://…`). Relays are
  commodity: they accept events, store them and answer subscription filters. Anyone can run one;
  anyone can switch relays; clients keep a relay list (NIP-65).
- **Verification** = anyone can check the signature and id locally. You never need to trust a relay
  to know an event is authentic — only for its availability/history.
- **Nothing about order or money is built in.** Relays may deliver events in any order; there is no
  global ledger, no double-spend check, no token.

### The NIP map (what people already build on Nostr)

| Area | NIPs / mechanisms |
|------|-------------------|
| Core event model, replaceable/parameterised-replaceable events | NIP-01 |
| Identifiers & handles | NIP-19 (bech32), NIP-05 (DNS handle) |
| Social graph, notes, reactions, comments, reposts, deletion request | NIP-01 kinds 0/1/3, NIP-22, NIP-25, NIP-18, NIP-09 |
| Long-form articles | NIP-23 |
| Direct messages | NIP-04 (legacy) → NIP-44 encryption, NIP-17 private DMs, NIP-59 gift wrap, NIP-46 remote signer |
| Lightweight payments | NIP-57 zaps (Lightning payments attached to notes), NIP-47 Nostr Wallet Connect |
| Marketplaces | NIP-15 stalls & products, NIP-99 classified listings |
| Groups & channels | NIP-28 public channels, NIP-29 relay-based groups, NIP-72 moderated communities, NIP-53 live activities |
| Files | NIP-94 file metadata, NIP-96 HTTP file storage |
| Reputation & creds | NIP-58 badges, NIP-51 lists |
| Apps & data | NIP-78 app-specific data (kind 30078), NIP-89 app handlers, NIP-90 data vending machines (paid compute) |
| Auth & anti-spam | NIP-42 relay auth, NIP-98 HTTP auth, NIP-13 proof-of-work on notes |
| Other | NIP-34 git patch repos, NIP-52 calendar, NIP-50 search, NIP-64 chess |

Relays already carry a lot of what Genesis's spec lists as "social / messaging / marketplace / app
ecosystem". A relay is a cheap, replaceable infra component; a validator set is not.

---

## 2. Blockchain vs Nostr — side by side

| Question | Blockchain (e.g. GENESIS 3D ledger) | Nostr |
|----------|---------------------------------------|-------|
| What is it? | Replicated state machine with global consensus | Signed-event protocol over relays |
| Identity | Public key + account/state (balance, nonce, storage) | Public key only (stateless) |
| Main guarantee | One canonical history; ordering; double-spend prevention; finality | Authenticity of each event; portability of identity and data |
| Global state / tokens | Yes — balances, ownership, sites, registries | No — no native state, no tokens |
| Ordering | Strict, consensus-defined | None (timestamps are self-asserted; relays may reorder) |
| Who stores data | Every node keeps state; content in referenced storage | Relays (many, replaceable) — availability is per-relay |
| Censorship | Censorship-resistant given honest validators; expensive to attack | Relay-level censorship is trivial, but **exit is trivial** — publish to other relays |
| Permanence | Immutable by consensus | Relays may drop events; NIP-09 "delete" is a request |
| Cost per event | Fee + ledger bloat; limited throughput | Free (or relay membership/subscription) |
| Latency | Seconds (blocks) | Milliseconds (relay push) |
| Payments | Native: accounts, tokens, contracts | None native; zaps via **Lightning** (Bitcoin) |
| Smart contracts | Yes (VM / modules) | None (data vending machines sell compute off-protocol) |
| Failure mode | Consensus split / governance capture / state bloat | Relay disappearance; key loss; spam floods |
| Ideal workload | Ownership, money, registries, commitments, rules | Posts, follows, DMs, announcements, discovery, streaming metadata, live signalling |

**Read it this way:**

- Blockchain = *agreement about facts* (expensive, slow, global, valuable).
- Nostr = *authenticity of statements* (cheap, fast, local, replaceable).

---

## 3. Where each shines for Genesis

| Genesis need | On the ledger | On Nostr | Off-chain plain |
|--------------|---------------|----------|-----------------|
| Site identity & name | `site_id` (hash of owner key+name), owner, domain aliases, ownership transfers | announce/publish site include an event with `["site", site_id]` tag and `["p", pubkey]`; `kind:1` or parameterised `30078` | gateway resolution |
| Page / app releases | signed `PageRevision` nodes (rev, prev, content_root, sig) | `kind 30078` announcement with content hash, version, URL/CID | bundle bytes in IPFS/Arweave |
| Posts & comments | only batched commitments (anchor root) | full text as `kind:1` / NIP-22 comments | indexer for feeds |
| Likes / zaps / rewards | reward minting, anti-fraud score (PoC) | reactions (`kind:7`) and zap receipts (`kind 9735`) as evidence | analytics |
| Identity / DID | DID document + key roots + recovery records | `kind:0` metadata, NIP-05 handle; npub as a service endpoint | avatar/file storage |
| Marketplace | escrow, orders, settlement, disputes, tokens | NIP-15 / NIP-99 listings, product media as events | images, catalogue index |
| Messaging | membership, payments | NIP-44/NIP-17 encrypted DMs; NIP-29 groups; or Matrix/WebRTC for live media | message content never on ledger |
| Governance | proposals, votes, treasury | announce links to proposal events; discussion as notes | forum |
| AI / agents | identity, payments, permissions, attestations | DVM job requests/results (`kind 5xxx/6xxx` NIP-90) as signed receipts | actual compute |

**Nostr replaces none of `sites.py`, `economy.py` or `graph.py`; it replaces the "notify everyone"
and "host the text cheaply" parts that a ledger is bad at.**

---

## 4. The bridge, concretely — implemented in `genesis3d/nostr.py`

What the prototype now does (real crypto, real NIP-01 ids, tests included):

1. **NIP-01 events** — `sign_event(secret_key, created_at, kind, tags, content)` builds the exact
   `[0,pubkey,created_at,kind,tags,content]` id and signs it with BIP-340 Schnorr over secp256k1;
   `verify_event(event)` recomputes the id and checks the signature.
2. **Anchor root** — `anchor_root(events)` = SHA-256 over the sorted unique event ids of a batch.
   It is a *commitment*: anyone who later gets the events can prove they are the same ones.
3. **Anchoring into the XYZ ledger** — `anchor_events(ledger, events, secret, coordinate, relays,
   timestamp, parents)` verifies every event and adds a signed `nostr-anchor` `BlockNode` whose
   `content_root` is the anchor root and whose `y` namespace is `nostr` (e.g.
   `Coordinate(x, "nostr", "relay:relay.example")`). The events themselves stay on the relays.
4. **Verification against the anchor** — `verify_against_anchor(events, root)` trusts nothing
   until every signature checks out and the root matches the ledger node.

That is the whole pattern: **cheap event stream off-chain (Nostr) + periodic commitment on-chain
(the 3D ledger)**. It is the same architecture as a rollup data-availability commitment, applied to
social data.

### Key-handling rule

- **Use separate keys.** A Nostr `nsec` signs notes; it should never be the same secret as a
  ledger/wallet key or a site owner key. Secp256k1 (Nostr) and Ed25519 (this repo's `crypto.py`)
  are different curves anyway — link them *by signature*, not by key reuse: e.g. the DID document
  in Genesis lists the Nostr `npub` as a service endpoint, and an event can prove ownership of a
  site by including `["site", site_id]` plus a signed Genesis record.
- Remote signing (NIP-46) and passkeys/secure enclave keep the key off the client.

### A canonical anchor event (kind 30078, parameterised replaceable)

```json
{
  "kind": 30078,
  "tags": [["d", "genesis3d:anchor"], ["y", "nostr"], ["z", "relay:relay.example"], ["x", "17"]],
  "content": "{\\"nostr_anchor\\":\\"<hex root>\\",\\"count\\":5,\\"ledger_node\\":\\"<node id>\\"}"
}
```

Clients can discover "which ledger node commits to these relay events" straight from the relay,
and verify against the ledger.

---

## 5. Limits and risks (do not paper over them)

- **No availability guarantee:** an event is reachable only if at least one relay still has it.
  Persistent apps should pin/blast to several relays and store a copy in content-addressed storage.
- **Spam and cost-free writes:** relays use PoW (NIP-13), subscriptions, allow-lists, or
  payment-on-admission. That is a *relay policy*, not a global rule.
- **Relay concentration:** popular relays can become gates (like CDNs). Keep relay lists plural and
  clients opportunistic; give users easy relay switching (NIP-65).
- **No deletions:** NIP-09 is advisory. Assume anything signed is forever — same as the ledger.
- **Key loss is total loss of identity:** recovery is a product problem (NIP-46 signers, backups,
  social recovery schemes) — the same problem as wallets.
- **Self-asserted timestamps:** a `created_at` can be wrong; relay order is not consensus. If time
  order matters (who had the name first?), the ledger's anchor is what counts.
- **Money is not Nostr's job:** zaps are Lightning; marketplace settlement belongs on the ledger
  (or another payment rail) — Nostr only announces, signs and coordinates.
- **Same privacy caveat:** public notes are public forever; DMs need NIP-17/NIP-59 gift wrap and
  still leak metadata to relays. Never put PII there.

---

## 6. Why this matters for "applications on-chain" (orDOS-style web desktops)

A static web desktop (like orDOS) or any social/e-commerce/learning app has two unequally-sized
parts:

1. **The bytes and chatter** — huge, fast, ephemeral → content-addressed storage + Nostr relays /
   WebRTC / Matrix.
2. **The facts that matter** — who owns the app, which release is canonical, who paid whom, what
   the rules are → the 3D blockchain.

Nostr gives the "plain web" half a decentralised, signature-bearing transport that is *already
understood by real clients* (Damus, Amethyst, Primal, Coracle, Gossip, Snort, Plebstr…), and the
ledger gives the half that Nostr cannot: **global agreement, money and permanence**. Use both.

---

## 7. Sources

- Nostr protocol repository and NIP index (nips@nostr.com): NIP-01, 05, 17, 19, 23, 25, 44, 46, 47,
  53, 57, 58, 65, 72, 78, 89, 90, 94, 96, 98
- BIP-340 (Schnorr Signatures for secp256k1) test vectors — implemented and tested here
- Lightning Network / BOLT 11 zaps (NIP-57)
- Genesis handoff sections 5–6 (content vs chain), 7, 36–37 (social/creator economy), 40–43 (APIs)
