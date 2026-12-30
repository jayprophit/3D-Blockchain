# 3D+ Architecture Specification — Multidirectional Mycelium Ledger & Network

**Status:** formal specification (owner architecture correction applied). Preserves the earlier
`MULTIDIMENSIONAL_LEDGER_SPEC.md` (the R2 DAG/XYZ definition) as a historical layer and extends it.

## 1. Owner clarification (normative)

> The X, Y and Z dimensions describe **aspects of the ledger**. They do **not** restrict the number,
> direction or type of connections a block can have. A block is a **multidirectional connection hub**:
> connections are dynamically allocated logical edges, limited only by operational resources,
> bandwidth and policy — not by geometry. "360–1080°" denotes unrestricted multidirectional,
> multilayer connectivity (spherical directions + typed layers).

Consequently:

- A block's **logical degree is unbounded** (subject to quotas / admission policy).
- Two blocks may be joined by **several parallel edges of different pipeline types**, in either or
  both directions.
- Spatial coordinates (x, y, z, or spherical (r, θ, φ) for visualisation) are **labels for indexing
  and rendering**; they never determine validity or connectivity.
- A traditional **canonical blockchain backbone** is retained; branches diverge, converge and
  reference one another; every additional relationship is an append-only **edge record**.

## 2. Six separate structures (do not conflate them)

| Structure | Responsibility | Cycles? | Implemented in this repo |
|---|---|---|---|
| **Canonical blockchain backbone** | canonical ordering, checkpoints, finality | no | `graph.py` parent edges (`x` strictly increases); `finality.py` head rule + finality depth |
| **Multidimensional ledger graph** | block relationships, extra ledger histories | DAG (acyclic) | `graph.Ledger` (`parents`, `references`); `edges.py` typed edge records |
| **Merkle authentication structures** | commitments, inclusion proofs | n/a | `merkle.py`, `tx.AccountState.state_root()`, `channels.py` batch tree, `nostr.anchor_root` |
| **Mycelium communication mesh** | dynamic node connectivity, alternative routes | **yes** (bidirectional allowed) | `p2p.py` (in-memory transport, signed peer messages, partition/heal); sockets adapter outstanding |
| **Distributed data network** | encrypted information, storage, sync | n/a | `storage.ContentStore` (content-addressed); encrypted storage / erasure coding outstanding |
| **Distributed computing network** | processing, AI, verification, service execution | n/a | `services.py` descriptors + local adapter; compute market outstanding |

A ledger edge is **logical and persistent**; a transport connection is **temporary**. Never store one
as the other.

## 3. Typed, attributed multidigraph model

Formally the ledger is `G = (V, E, λ)`:

- `V` = `BlockNode`s (content-addressed, Ed25519-signed; see `MULTIDIMENSIONAL_LEDGER_SPEC.md` §1).
- `E` = `EdgeRecord`s (append-only, signed): `{id, source, target, pipeline, label, version, status,
  previous, created_at, author, signature}` where `id = SHA-256(canonical header)` with domain
  `genesis3d.edge.v1`.
- `λ(e)` = pipeline type from the extensible set:
  `canonical, parent, branch, merge, reference, transaction, verification, consensus,
  encrypted_data, storage, synchronisation, processing, smart_contract, identity, nostr,
  cross_chain, recovery, research, ai, custom` (+ future app-defined types via the `custom` namespace).

Rules (enforced by `edges.EdgeRegistry.add` / `create_edge`):

1. `source ≠ target`; non-empty; pipeline ∈ set; status ∈ {active, revoked, retired}.
2. Parallel edges between the same pair are allowed (distinct pipeline/label or distinct version).
3. **Immutability:** edges are new records; a finalised block is never edited. Revocation/retirement
   is a **new record** with `version+1`, `status=revoked|retired`, `previous = prior edge id` and the
   same `(source, target, pipeline, label)`; versions must increment by exactly 1 and the prior
   record must exist.
4. Active edge set = latest version per `(source, target, pipeline, label)` whose status is `active`.
5. Anchoring: `EdgeRegistry.anchor(ledger, secret)` writes one signed `edge-batch` node
   (`y = "edges"`, `content_root = Merkle root over sorted edge ids`, payload carries up to 128 full
   records). `index_edges_from_ledger` rebuilds the registry order-independently.
6. Degree is **not** capped by geometry; operational limits (quotas, rate limits, admission) are
   policy parameters.

Relationship to block `parents`/`references`: those are the *built-in* causal edges of the DAG
(invariant I5: `parent.x < node.x`). `EdgeRecord`s are the **extensible** pipeline layer — they may
link any two blocks in any direction and may form cycles at the logical level (e.g. `nostr` or
`storage` mutual links), while causal history stays acyclic.

## 4. Extended block schema (R2 fields + 3D+ additions)

| Component | Status |
|---|---|
| Block identity, proposer, signature | implemented (`graph.BlockNode`) |
| Protocol version (`domain` tags in every signed object) | implemented |
| Parents / references | implemented |
| Namespace (y), relation (z), sequence (x) | implemented |
| State root / tx root / content root | fields implemented; tx/state roots populated by `tx.AccountState.state_root()` (integration into nodes: next) |
| Identity references (DID, npub) | `identity.py` |
| Verification records / attestations | `channels.TrustVerdict`-style signed verdicts (planned), execution receipts (`services.py`) |
| Capability descriptors | `services.ServiceDescriptor`, `identity.CapabilityToken` |
| Connection descriptors | `edges.EdgeRecord` (separate append-only registry, anchored per batch) |
| Security policy | admission/quotas parameters (documented; policy engine outstanding) |
| Spatial metadata | explorer/app only; never consensus |
| Extension fields | `payload` + `custom` pipelines |

## 5. Canonical backbone, branches, merges, finality

- **Backbone:** a node whose parent is the current canonical head extends the backbone (`x` increases).
- **Branch:** a node whose parent is not the head (same or other namespace); **merge:** a node with
  multiple parents from different branches.
- **Head selection (WP-2, `finality.canonical_head`):** among tips, maximise
  `(height, branch_stake, -id)`; deterministic; tie → lexicographically smallest id.
- **Equivocation evidence:** distinct signed nodes sharing `(proposer, x, y, z)`
  (`finality.equivocation_evidence`) → feeds `ConsensusEngine.handle_penalty`.
- **Finality:** with depth `d`, nodes on the head branch with `height ≤ height(head) − d` are
  finalised (`finality.finalised_set`); policy refuses reorg below `d`.
- **Honesty:** this is a deterministic head-selection rule for a single ledger, **not** distributed
  consensus; validator agreement/liveness proofs are not implemented.

## 6. New nodes joining the network (mycelium growth)

1. A computing node generates an Ed25519 key and an `IdentityDocument` (`identity.py`).
2. It announces itself with a signed `hello` message (`p2p.py`) — identity + tip summary.
3. It pulls missing ledger nodes from peers (`get_nodes` → bounded `nodes` batch, ≤ 200 per message);
   every received node is re-verified by `Ledger.add` (signature, parents, x-order); invalid ones are
   rejected and counted (`rejected_nodes`).
4. It may open additional typed edges (e.g. `storage`, `processing`, `verification`) via `EdgeRecord`s.
5. Partitions: `InMemoryNetwork.cut/heal`; after healing, `sync_from(peer)` resumes and is idempotent.
6. Physical nodes and ledger blocks are distinct: a node hosts many blocks; a block is replicated on
   many nodes.

## 7. Encrypted data & multipath (research)

- Content is content-addressed (`ContentStore`, CID = SHA-256 of bytes); encrypted payloads are stored
  as opaque bytes, keys never on-ledger; only commitments (`content_root`) go on the ledger.
- Multipath routing, erasure coding, redundant delivery, route recovery: **research — not implemented.**
  The P2P prototype has a single in-memory transport with cut/heal simulation only.

## 8. Parallel verification & transactions (WP-1, implemented)

- `tx.Transaction` envelope: version, **network id**, kind (`transfer`|`mint`), sender, recipient,
  amount, fee, nonce, timestamp, data; `id = SHA-256(domain-tagged canonical header)`;
  Ed25519 signature; network binding prevents cross-network replay; nonce must equal
  `state.nonce(sender)+1`; `AccountState.apply` is atomic (raises without mutation on any failure);
  fee credited to the protocol fee account; mint restricted to the operator key.
- `AccountState.state_root()` = Merkle root over sorted account leaves
  (`addr ‖ balance(16) ‖ nonce(8)`); `account_proof`/`verify_account` give inclusion proofs;
  `tx.replay(txs)` deterministically reconstructs state from an ordered list.
- Namespace partitioning `(y, z)` remains the conflict-domain mechanism for parallel validation.

## 9. Resource constraints & limits (current)

| Limit | Value | Where |
|---|---|---|
| P2P nodes per message | 200 | `p2p.MAX_NODES_PER_MESSAGE` |
| Channel pending receipts / batch | 10 000 / 1 000 | `channels.py` |
| Receipt target length | 256 chars | `channels.py` |
| Manifest components / recursion depth | 512 / 16 | `recursive.py` |
| Tx data size | 1 KB (×4 string bound) | `tx.py` |
| Edge records anchored per batch payload | 128 full records (root covers all) | `edges.py` |

## 10. What is claimed and what is not

- **Claimed (tested locally):** the structures above exist as code with unit tests; integrity,
  determinism, atomicity and sync behaviour are verified in the local test suite.
- **Not claimed:** novelty, internet-scale performance, security proofs, distributed consensus safety
  or liveness, mycelium efficiency. Benchmarks and independent acceptance are outstanding.
