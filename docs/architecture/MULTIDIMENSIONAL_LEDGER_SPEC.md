# Formal Specification — the Multidimensional (X/Y/Z) Ledger

**Status:** engineering specification of the *actual* structure implemented in `genesis3d/graph.py`
(and the surrounding modules), written to answer the review question: *is 3D Blockchain a DAG, a
spatially indexed ledger, a multidimensional state graph, or something else?*

**Answer, precisely:** the current implementation is an **authenticated, partially ordered labelled
DAG with typed nodes and two edge kinds**, where every node carries a three-coordinate *label*
`(x, y, z)`. `x` is a **strictly increasing sequence rank along parent edges**, `y` is a **namespace
partition**, `z` is a **relation / branch / shard tag**. It is *not* a new consensus mechanism; it is
a graph-structured ledger that can host several consensus engines, and the "3D" is an addressing
and indexing scheme over that graph (visualised by the explorer). Novelty, security and performance
are **not** claimed; comparison against existing systems is in §9.

---

## 1. Definitions

| Symbol | Definition |
|--------|------------|
| `Node` | `BlockNode(id, coordinate, kind, parents, references, state_root, tx_root, content_root, timestamp, payload, proposer, signature)` |
| `Coordinate` | `(x: ℕ, y: string ≠ ∅, z: string ≠ ∅)` — `x` sequence, `y` namespace, `z` relation |
| `id` | `SHA-256(canonical_json(header))` where `header` excludes `id` and `signature` and includes `proposer` |
| `proposer` | 32-byte Ed25519 public key (hex) |
| `signature` | Ed25519 signature over the 32 raw bytes of `id` |
| `EMPTY_ROOT` | `0x00…00` (32 bytes) used for absent commitments |
| `parents ⊆ Nodes` | the **ordering edges** (the "chain" direction) |
| `references ⊆ Nodes` | the **dependency / citation edges** (cross-links; no ordering claim) |
| `kind` | semantic tag (`genesis`, `block`, `page-revision`, `nostr-anchor`, `interaction-batch`, `service`, …) |
| `Ledger` | finite set of nodes plus derived indexes: children, namespace index, relation index, reference-in index |

`canonical_json` rejects floats (deterministic integers only).

## 2. Validity invariants (checked on `Ledger.add`)

A node `n` is admissible iff:

- **I1 (encoding)** `n.id = H(header(n))`.
- **I2 (signature)** `verify_ed25519(n.proposer, n.id, n.signature)`.
- **I3 (uniqueness)** `n.id ∉ Ledger`.
- **I4 (referential integrity)** every `p ∈ n.parents ∪ n.references` exists in `Ledger`.
- **I5 (monotone sequence)** for every `p ∈ n.parents`: `p.x < n.x`. (References impose *no* x-order.)
- **I6 (payload determinism)** `payload` is canonical-JSON encodable (no floats, string keys).

`Ledger.verify_integrity()` re-checks I1–I5 for the whole graph and **reachability**: every node is
reachable from some root (node with no parents) through child edges.

> Consequence: the parent sub-graph is acyclic (x strictly increases), and cycles can only appear
> through `references`; the canonical ordering in §4 handles both.

## 3. Block and transaction structure

**BlockNode** is the ledger's atomic record (see §1). It deliberately carries only:

- commitments — `state_root`, `tx_root`, `content_root` (32-byte hex):
  - `content_root`: CID/root of off-chain bytes (page content, app bundle, Nostr anchor root, service descriptor id, batch Merkle root);
  - `tx_root`, `state_root`: reserved for transaction sets and post-state roots (prototype leaves them `EMPTY_ROOT`).
- `payload`: *small*, consensus-relevant metadata (e.g. route/title/revision of a page anchor, action counts of a batch, service descriptor JSON).
- No bulk content, no private data, no secrets.

**Transactions** are not yet a separate first-class object in `graph.py`; they exist in two forms:

1. **Signed records anchored by nodes**: `PageRevision` (`sites.py`), Nostr `anchor_events`, `Receipt` batches (`channels.py`), `ServiceDescriptor` (`services.py`), `IdentityDocument` (`identity.py`). Each record is canonical-JSON hashed and Ed25519-secured; the node commits to a root over them.
2. **Economic state transitions** in `economy.py` (token transfers, mints, swaps, staking) — currently a state-machine module with an in-memory ledger, **not yet serialised as signed tx envelopes inside blocks**. That is a declared gap (see §11 and the checkpoint report).

## 4. Causal ordering

Two orderings are defined and deterministic:

- **Partial order (happened-before):** `a ≺ b` iff there is a directed path of `parents` edges from `a` to `b`. It is a strict partial order (irreflexive, transitive, acyclic by I5). This is the *causal* order.
- **Canonical total order:** `Ledger.causal_order()` — Kahn's algorithm over the graph where **each node has in-degree = |parents| + |references|**, breaking ties by the lexicographically smallest `(x, id)`. It is a deterministic topological order that respects both parents and references; it is the order used for state replay and indexing. Implemented and tested (`TestGraphOrdering`).
- `height(n)` = longest parent-path length from a root to `n` (root = 0). `tips()` = leaf frontier sorted by `(x, id)`.

**Note:** `causal_order` is a *view*, not a consensus rule; two nodes with concurrent `x` in different
namespaces are ordered for replay determinism only.

## 5. Conflict resolution and fork choice

The prototype ledger accepts any valid node whose parents exist (it is a DAG that can branch). There
is no economic fork-choice inside `graph.py`. Finality and fork choice are delegated to a
`ConsensusEngine` (`consensus.py`) and are **not yet wired to the graph**. The specification for the
next phase:

- **Fork choice rule (proposed, deterministic):** given tips `T`, the canonical head is the tip
  maximising `(height, total_proposer_stake_of_parent_chain, -lowest_id)`; a node conflicts with
  another if they share a parent (or ancestor) and occupy the same `(y, z)` with equal `x`.
- **Conflict domain:** `(y, z)` namespaces are independent *conflict domains*. Two blocks may
  conflict only inside one domain; cross-domain blocks are commutative and may be produced in
  parallel (this is what "parallel validation" means here).
- **Equivocation:** two distinct signed blocks for the same `(x, y, z)` by the same proposer chain
  constitute equivocation evidence → `ConsensusEngine.handle_penalty`.
- **Finality:** engine-defined (PoS checkpoint after `k` blocks; PoA instant; PoH tick ordering;
  PoW-lite depth). Until the engine integration lands, finality is "whatever the operator accepts".

## 6. State transitions and state commitments

- Node acceptance is the only state transition in the graph layer (invariant-preserving, monotone).
- Higher-level state machines (`sites`, `tokens`, `rollup`, `identity`, `services`) are **replayable
  projections**: `GenesisNode.from_state` + `causal_order` can rebuild every index from the node
  stream. Their roots are `content_root` values; `state_root` is reserved for the Merkle/Verkle
  commitment over projections (work package P1 `state.py`).
- A `GenesisNode` snapshot (`to_state`) is a *full node* export: ledger + content store + registries.
  Restart recovery is tested (`TestNodePersistenceAndIntegration`).

## 7. Data availability

- Ledger nodes are tiny and fully replicated by every full node.
- Bulk data lives off-ledger in content-addressed storage (`ContentStore` = local map in the
  prototype); nodes hold `content_root` only.
- Availability scope today: **single node** (no P2P). Planned: content-addressed blobs fetched by CID
  from storage providers, with retrieval receipts; batch/anchor events available via relays (Nostr)
  or content storage.
- Because the ledger stores roots, a batch's bytes are **not** required for validation of later
  blocks — only for consumers who verify the batch (`verify_batch`, `verify_inclusion`).

## 8. Verification, pruning, archival, replication

- **Verification:** `BlockNode.verify()` per node; `Ledger.verify_integrity()` for the graph;
  `SiteRegistry.verify_history`, `verify_inclusion`, `verify_event`, `verify_rotation` for records.
- **Archival:** `BlockNode.archive()` / `from_archive()` is a lossless JSON form (no floats).
  `GenesisNode.save/load` is an atomic snapshot (tmp + rename).
- **Pruning (planned):** nodes below a finalised checkpoint `x` may be collapsed to a checkpoint
  root; non-final tips and unsigned content remain. `Ledger.to_explorer_json(limit)` is a *view*
  limit, not pruning.
- **Replication/sync (planned):** gossip of nodes (push/pull by id; parents-first), compare by `id`
  set; no block-body fraud proofs yet.
- **Scalability assumptions:** per-node validation cost is linear in `|parents|+|references|` plus
  signature verification; namespace `y` supports **sharding by conflict domain** (independent
  ordering per `(y,z)` is valid, cross-domain references only create dependencies, not global
  serialisation). Throughput is bounded by signature verification (~thousands/s per core with native
  Ed25519; far lower with the pure-Python prototype) and by whatever consensus layer is attached.
  These are **engineering assumptions to be benchmarked**, not measured claims.

## 9. Comparison with existing architectures

| System class | Ordering | Structure | What the 3D ledger adds / lacks |
|---|---|---|---|
| Linear blockchain (Bitcoin) | total, by PoW | chain | lacks: fork choice, economic finality, difficulty, peer network |
| Account chain (Ethereum) | total per block | chain + state trie | lacks: VM, state trie, gas, serialised transactions |
| DAG ledger (Nano, HBAR, IOTA) | partial / gossip | DAG of blocks or txs | differs: here the DAG is *explicitly typed and labelled* with `(x,y,z)` + namespaces; lacks: gossip protocol & consensus arbitration |
| Block-lattice (Nano) | per-account chains | one chain per account | similar idea: `y` could act per-account/per-namespace chain; prototype has single-operator signing (no per-account chains yet) |
| Sharded ledger (e.g. Polkadot, Eth shards) | per-shard total + cross-shard messages | shards + relay | `(y)` plays the partition role in a single ledger; cross-shard dependency = references; lacks: relay consensus |
| Rollup / app-chain | sequential batches | chain + commitments | **this is how the prototype scales**: batches (channels, Nostr, services) anchor roots as nodes, same commit-don't-embed idea (rollup data availability commitments), without fraud proofs |
| Multidimensional indexing (e.g. Git DAG, IPLD) | partial | content-addressed DAG | the ledger is in this family: content-addressed ids, DAG, references; adds signatures, x-monotonicity, namespaces |
| Spatial databases | n/a | index | the 3D explorer is a view; coordinates are not a spatial index in the R-tree sense (could be indexed offline) |

**Conclusion:** the honest classification is an **authenticated labelled DAG ledger with namespace
partitions and commit-based (rollup-like) anchoring**; novelty lies in the *combination* (explicit
X/Y/Z labels + namespaces + anchoring of off-chain records), not in a new consensus primitive.

## 10. What "parallel validation" means here

Nodes in distinct conflict domains that do not reference each other are independent: a validator can
apply their projections in any order and obtain the same state (commutativity holds for the current
projections: per-site pages, per-token balances are keyed by namespace/asset). Same-domain nodes are
ordered by `x` and sequential. Cross-domain `references` create one-way dependencies. This is a
**partitioned state machine** with no global lock — the property a sharded ledger exploits.

## 11. Known gaps in this specification's implementation

1. No serialised transaction envelope (`tx_root` unused), no `state.py` Merkle roots.
2. No fork-choice/finality integration with `consensus.py`; single-operator signing in `GenesisNode`.
3. No P2P replication, gossip, or network sync; no pruning.
4. `causal_order` complexity is O(E log V) with a heap; fine for the prototype; needs streaming/indexed variant for large graphs.
5. Benchmarks (signature throughput, graph sizes) **not yet run**; see checkpoint work package WP-2.
