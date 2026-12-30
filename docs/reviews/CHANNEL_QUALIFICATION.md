# Qualification Review — `genesis3d/channels.py` (interaction channels)

**Review date:** 2026-12-30 · **Reviewer:** Pi (self-review against work package 5)
**Verdict:** **signed-receipt batching + ledger anchoring** — **NOT** a qualified optimistic or validity
rollup. Hardened in response to the review; 4 new/updated tests; all gates pass.

## 1. What it is / is not

| Is | Is not |
|---|---|
| Canonical, domain-separated Ed25519-signed receipts | A layer-2 chain with its own state transition function |
| Per-actor strict nonce ordering and replay rejection | A fraud-proof / challenge game (optimistic rollup) |
| Merkle batch tree with inclusion proofs | Validity proofs (zk) of batch correctness |
| One signed `interaction-batch` ledger node per batch (anchor root) | A sequencer with DA guarantees; no DA committee, no data withholding game |
| Validator-supplied trust verdict driving capped reward issuance | A trustless reward oracle (verdicts are operator-attested, off-chain anti-fraud scoring) |
| Persistable state (nonces, seen set, anchored locks, pending receipts, batches) | Cross-node consensus on batch ordering |

## 2. Findings and resolutions

| # | Review item | Finding (before) | Resolution (now) |
|---|---|---|---|
| 1 | Canonical receipt serialization | header had no domain tag; payload order via `hash_obj` canonical JSON | header is canonical JSON with `"domain":"genesis3d.receipt.v1","kind":"receipt"` and fixed fields; floats still rejected by `canonical_json` |
| 2 | Signature verification | Ed25519 over 32-byte id | unchanged; `Receipt.verify()` re-derives id and verifies |
| 3 | Signer identity | `actor` = pubkey hex, bound in header | unchanged; `verify()` rejects actor/id mismatch (id is over header incl. actor) |
| 4 | Domain separation | **missing** — a receipt id could collide conceptually with other signed objects | added `DOMAIN` to receipt header; DID docs `genesis3d.did-doc.v1`, capabilities `genesis3d.capability.v1`, service `genesis3d.service.v1`, execution `genesis3d.execution.v1`; Nostr uses its own NIP-01 domain |
| 5 | Nonce handling | `nonce > last_nonce[actor]` | unchanged; nonce must be a non-negative int; per-actor independent space; verified by test |
| 6 | Replay prevention | in-memory `_seen` set | kept; persisted in `to_dict()/from_dict()`; receipts anchored are also locked in `_anchored`; re-submission and re-anchoring rejected; restart test replays anchored receipts → 0 accepted |
| 7 | Persistent receipt state | **absent** | `InteractionRollup.to_dict/from_dict`; `GenesisNode.save/load` includes pending receipts + trust verdicts; tested |
| 8 | Batch integrity | flat SHA-256 over sorted ids | **Merkle tree**: leaves `SHA256(0x00‖id_bytes)`, inner `SHA256(0x01‖L‖R)`, carried odd node; deterministic order = sorted ids |
| 9 | Inclusion verification | none | `inclusion_proof()` and `verify_inclusion(rid, proof, root, leaf_count[, index])`; level-indexed proof with `""` for carried positions; verified for sizes 1,2,3,4,5,8,13,21 and wrong-root rejection |
| 10 | Duplicate anchoring prevention | none (same receipt could be re-queued after anchor by resetting pending) | `_anchored[rid] = node_id`; `anchor()` refuses if any id already anchored; `submit()` refuses seen ids; test simulates forced duplicate pending → `ChannelError`, no extra rewards |
| 11 | Atomic reward accounting | rewards were recorded *before* `ledger.add` (could mint on failed add) | now `ledger.add(node)` first — if it raises, no rewards; reward loop then runs only for accepted batch |
| 12 | Restart recovery | none | pending receipts with trust verdicts, nonces, seen set, anchors, batches all restored; tested |
| 13 | Bounded resource consumption | unbounded pending queue / batch size / target length | `max_pending` (default 10 000) raises `ChannelError`; `max_batch` (1 000); target ≤ 256 chars; trust range 0..10 000; count caps on payload `receipt_ids` (64) |
| 14 | Trust score self-declaration | **actor signed `trust_bps` in the receipt** — self-asserted | removed from the receipt; `submit(receipt, trust_bps)` takes the **operator/validator verdict**; not signed by actor; range-checked; persisted with the pending receipt; receipt no longer contains trust |
| 15 | Reward eligibility & abuse | flat reward per action | unchanged caps from `InteractionRewards` (emission cap + per-actor cap); trust verdict scales reward; receipts are validated by the operator before submission (application-level anti-fraud) |
| 16 | Duplicate reward issuance | possible only via duplicate anchoring (fixed, #10) | anchored lock + seen set + `batches` record of issued rewards |
| 17 | Issuance caps | `InteractionRewards` caps per epoch | unchanged; `epoch` persisted |
| 18 | Test vs real assets | not stated | explicit: GEN is a **test asset**, `status()["test_assets_only"] = True`, docs + panel say so; no live issuance authorised |

## 3. What a full rollup would still need (research/engineering backlog)

1. A deterministic state-transition function for the batch (so a verifier can recompute post-state from pre-state + receipts).
2. A bonded operator set + **challenge window** with fraud proofs (optimistic) or validity proofs (zk).
3. Data availability: batch bodies published to content-addressed storage/DA layer so anyone can verify (currently they are held by the operator; only the Merkle root is anchored).
4. Fork choice + finality integration with `consensus.py` (reorg handling of anchored batches).
5. Fee / ordering policy and MEV considerations.
6. Reward eligibility oracle with protocol-level anti-Sybil (proof-of-contribution scoring, not operator discretion alone).

## 4. Qualification test evidence

- `TestInteractionRollup.test_receipt_sign_verify_domain_separation`
- `TestInteractionRollup.test_merkle_inclusion_proofs`
- `TestInteractionRollup.test_replay_and_nonce_rules`
- `TestInteractionRollup.test_anchor_batch_rewards_and_duplicate_locks`
- `TestNodePersistenceAndIntegration.test_persistence_and_restart_recovery`

Run: `python3 tools/ci_report.py` → gates `unit_tests`, `cryptographic_correctness`, `restart_recovery` = PASS.

**Security note:** `trust_bps` is now an operator verdict. In a multi-operator deployment, the
verdict must be attested (signed) by the validator and recorded in the batch payload — that is
scheduled (WP-4). Until then, a single operator could favour itself; the emission caps bound the loss.
