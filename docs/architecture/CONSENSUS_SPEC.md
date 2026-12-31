# Consensus Specification — bounded validator agreement prototype (WP-2b)

**Status:** specification + bounded prototype (`genesis3d/voting.py`), controlled test environments only.
**Not production consensus.** No liveness/safety proof, no independent qualification, no slashing execution.

## 1. Two layers, kept distinct

| Layer | Question | Implementation |
|---|---|---|
| **Head selection** (deterministic, local) | Given the valid nodes I hold, which tip is canonical? | `finality.canonical_head`: max `(height, branch_stake, −id)` |
| **Validator agreement** (distributed, authenticated) | Which blocks have a quorum of validators behind them? | `voting.Vote`, `VoteCertificate`, `ValidatorSet` |

Deterministic head selection is **not** consensus. Agreement requires votes from a validator set.

## 2. Validator set

- `ValidatorSet(members: {hex_ed25519_pubkey → integer power ≥ 1}, quorum_bps)` — default quorum
  `6667` bps (> 2/3). `quorum_power = ceil(total_power × quorum_bps / 10 000)`.
- Membership is configuration in the prototype; on-chain validator-set registration (governance) is
  outstanding (L19 governance layer).

## 3. Votes

- `Vote{validator, block_id (64-hex), height, view, timestamp, signature}` with domain
  `genesis3d.vote.v1`; `id = SHA-256(canonical header)`; Ed25519 signature over `id`.
- A vote is valid for a certificate only if: signature verifies, `block_id` matches, `view`
  matches, `height` matches, validator ∈ set, and each validator counted **once**.

## 4. Quorum certificate

- `VoteCertificate{block_id, height, view, votes[], weight}` — produced by
  `collect_certificate` only when the summed power of valid unique member votes ≥ `quorum_power`;
  otherwise **None** (no partial certificate).
- `certificate.verify(vset)` re-checks signatures, membership, uniqueness, weight equality and quorum.
- Safety rule: at most one certificate per `(height, view)` can exist **if** fewer than quorum power
  equivocates (standard quorum-intersection argument; assumed, not proven).
- Equivocation detection: `finality.equivocation_evidence` finds distinct signed nodes with the same
  `(proposer, x, y, z)`; slashing hook is `ConsensusEngine.handle_penalty` (policy only — not executed
  automatically).

## 5. Fault model & assumptions (stated)

- **Assumption A1 (quorum honesty):** < quorum_power of validators equivocate.
- **Assumption A2 (liveness):** > total_power − quorum_power validators are online and messages
  eventually arrive. Under a partition that isolates ≥ quorum_power − (total − quorum) validators no
  certificate is produced — **safety over liveness** (tested: 2 of 4 offline → no certificate; back
  online → certificate).
- **Delayed messages:** votes carry `view`; certificates are view-specific; cross-view logic is
  outstanding.
- **Validator loss/recovery:** tested via tally with subsets.

## 6. Prototype limits / what is not implemented

1. No network layer for votes (votes are passed to `collect_certificate` directly; `p2p.py` has no
   vote message type yet).
2. No view-change / leader schedule / timeouts.
3. No on-chain validator registry or stake-weighted selection integration with `consensus.py`.
4. No automatic slashing; `handle_penalty` must be called by policy code.
5. No formal proof, no model checking, no adversarial testing beyond unit tests.
6. Finality rule: a node may be treated as final when a certificate exists for it and depth ≥ `d`
   on the certified branch (`finality.finalised_set`); integration into `GenesisNode` outstanding.

## 7. Test evidence (`tests/test_r4.py::TestValidatorVoting`)

quorum certificate issue + verify · below-quorum → None · duplicate votes not double counted ·
non-member ignored · tampered certificate rejected · cross-block mixing rejected · offline
validators → no certificate → recovery produces certificate · validator-set persistence round-trip.
