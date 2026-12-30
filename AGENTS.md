# AGENTS.md — rules for coding agents (Codex and others)

These instructions come from the Genesis 3D Blockchain handoff (§55–60) and are **binding** for any
autonomous work in this repository.

## Workflow

1. **Inspect before modifying.** Read this file, `README.md`, `docs/` and the relevant source and tests.
2. **Search for existing functionality first.** Extend working abstractions; do not duplicate modules.
3. **Preserve backwards compatibility.** Do not delete code without a written justification.
4. **Small, staged changes.** One subsystem at a time, each with tests:

   requirements → spec → audit → gap analysis → architecture mapping → implementation plan →
   small implementation → tests → review → next implementation.

5. **Run tests after every change:** `python3 -m unittest discover -s tests -v`.
6. **Classify everything.** Each capability is one of `PRODUCTION`, `PROTOTYPE`, `EXPERIMENTAL`,
   `RESEARCH`, `SPECULATIVE` (see `docs/specifications/GENESIS_MASTER_SPEC.md`). Research ideas never
   silently become security-critical code.

## Safety

- Never expose secrets; never hard-code credentials or private keys outside throwaway test fixtures.
- Avoid destructive git operations (no force-push, no history rewriting).
- Keep `.pi/`, caches and local environment files out of commits.

## Engineering rules (corrections from the feed)

- **XYZ is a graph.** `x` = sequence/temporal, `y` = namespace/application/domain,
  `z` = relationship/context/branch/shard; edges are `parents` / `references`. Visualisation is
  separate from the consensus-critical structure.
- **Deterministic money.** Never use binary floats for balances or fees. Use `genesis3d.amount.Amount`
  (integer atomic units, 18 decimals). Amounts are `u128`-equivalent in Rust.
- **Content-addressed storage.** Large content (HTML, media, apps, files) never goes inside consensus
  blocks; blocks hold `content_root` / content hashes and ownership/permission state.
- **Consensus is pluggable, not cumulative.** All engines implement `ConsensusEngine`
  (`initialize`, `validate_transaction`, `select_proposer`, `validate_block`, `finalize_block`,
  `calculate_reward`, `handle_penalty`); governance selects the active engine.
- **Fiat needs explicit settlement.** `FiatAdapter` only records externally settled flows
  (bank / PSP / stablecoin / regulated issuer).
- **No recruitment pyramids.** Referral/revenue engines pay on genuine economic activity
  (`AffiliateProgramme`), never on recruitment alone.
- **Privacy is encryption, not hashing.** Never store private messages as "private" by hash only.
- **State commitments.** Blocks carry `state_root`, `tx_root`, `content_root` (Merkle / authenticated
  DAG roots) so validators need not compare whole datasets.

## Repository layout intent

`genesis3d/` is the Python prototype of the core; `docs/` holds architecture and specification; the
target layout for a full implementation (from handoff §46) is:

```
core/ (ledger, block, transaction, consensus, state, networking)
web/  (site-chain, page-block, routing, storage, browser-gateway)
economy/ (native-token, token-factory, staking, mining, rewards, dex, defi)
identity/ cryptography/ p2p/ api/ sdk/ apps/ explorer/ tests/ tools/
```
