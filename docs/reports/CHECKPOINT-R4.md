# CHECKPOINT R4 — security remediation, transaction integration, validator voting, indexer

**Date:** 2026-12-30 · **Author:** Pi · **Spend:** £0

## 1. Security incident 3DP-F001 (credential exposure) — status

→ `docs/security/INCIDENT-3DP-F001.md`

| Item | State |
|---|---|
| Token exposure in R3 push error output | recorded; treated as compromised |
| `gh_push` extension hardened | token trimmed; never passed as a CLI argument (remote URL set → push → restored); stdout/stderr/exception text redacted (raw + URL-encoded forms) |
| Residual scan | no `github_pat_` / `x-access-token` strings in repo files; `.git/config` remote clean |
| Backup integrity / restore | sha256 of `~/backups/3D-Blockchain-R2-2284718.tar.gz` matches; extracted to temp: 138 files, valid `.git/HEAD`, tests present; no token inside |
| **Publication** | **paused by policy** — no push performed with the exposed credential this round; R4 commits are local |
| **Owner action required** | revoke exposed PAT, create minimal replacement, replace the `GITHUB_TOKEN` secret in Settings → Extensions and skills → Secrets, then say "push" |

## 2. Hosted CI (R3 runs)

- Run #1 (`2284718`) and run #2 (`7e66ab0d`): **queued** (9 matrix jobs each: ubuntu/macos/windows × py3.11–3.13);
  a third run (#3, head `0e292356`) also appears queued — that SHA is not one of this device's commits
  (remote head remains `7e66ab0d`; investigate if unexpected).
- **No hosted qualification is claimed.** Hosted runners have not picked up the jobs (account-level
  Actions availability/queue — owner may need to check Actions settings/billing).
- Local qualification continues to be the only executed evidence.

## 3. Local qualification

`python3 tools/ci_report.py` → `evidence/ci-report.json`

- **53/53 tests pass** (49 R3 + 4 R4).
- **18/18 gates PASS** — new: `tx_integration`, `trust_verdicts`, `validator_voting`, `indexer`.
- Evidence manifest: per-test results, gate verdicts, artifact SHA-256 list.

## 4. Engineering delivered in R4

| WP | Module | What was implemented | Tests |
|---|---|---|---|
| **WP-1b** | `genesis3d/node.py` (+`tx.py`) | transaction pool (`submit_tx`, bounded, duplicate/network rejection), `anchor_txs()` → `tx-batch` node with `tx_root` (Merkle over applied tx ids) and `state_root` (Merkle over accounts), per-tx atomic apply with skipped/rejected count, protocol issuance via signed `mint` tx (`mint_test_tokens`), supply conservation check (100 = 69 + 30 + 1 fee), state inclusion proof against anchored root, pool + seen + history + batches persisted (restart recovery), deterministic replay reproduces state root | `TestTxIntegration` |
| **WP-4** | `genesis3d/channels.py` | `TrustVerdict` (signed by validator: receipt id, trust bps, policy id, time; domain `genesis3d.trust-verdict.v1`); `sign_verdict`; rollup `validators` allow-list + `require_verdicts`; `submit(receipt, verdict=…)` verifies signature/receipt binding/membership; verdict ids recorded in batch payload; persisted | `TestTrustVerdicts` |
| **WP-2b** | `genesis3d/voting.py` + `docs/architecture/CONSENSUS_SPEC.md` | `ValidatorSet` (power, quorum bps, quorum power), signed `Vote` (block id, height, view), `tally` (unique members only), `collect_certificate` (quorum or None), `VoteCertificate.verify`; safety/liveness assumptions stated; partition → no certificate → recovery | `TestValidatorVoting` |
| **WP-5** | `genesis3d/indexer.py` | SQLite indexer: tables nodes/edges/txs/manifests/services; `index_ledger/edges/txs/manifests/services`; `search(q, kind, namespace, limit, offset)`, `txs_by_account`, `get_node`, `count`; `consistency(ledger)` detects drift; `rebuild()` deterministic; file-backed reopen (restart) | `TestIndexer` |

## 5. Owner architecture — preserved

- Canonical backbone + branches/merges unchanged; **typed attributed multidigraph** (`edges.py`) with
  parallel, bidirectional, unbounded-degree relationships and append-only versioned records; X/Y/Z
  remain ledger aspects, not limits.
- Recursive manifests (`recursive.py`) unchanged (nested manifests, versions, shared components,
  cycle rejection).
- Six structures remain separated; deterministic head selection remains labelled as *not consensus*.

## 6. Investigation priorities (3DP-F001 … F015) — position

| ID | Status this round |
|---|---|
| F001 credential exposure | mitigated on device; owner rotation pending |
| F002 production crypto libraries | not started (pure-Python reference only; libsodium/libsecp256k1 qualification plan pending) |
| F003 tx state integration | **addressed** (WP-1b) |
| F004 supply conservation / mint authorisation | **tested** (mint restricted to operator; conservation asserted) |
| F005 distributed validator agreement | **prototype** (voting.py + spec); network vote transport, view-change outstanding |
| F006 finality safety under partition | **tested at tally level** (no quorum → no certificate); end-to-end finality integration outstanding |
| F007 peer identity / resource exhaustion | partial: signed peer messages, bounded messages/pool; rate limiting, peer scoring outstanding |
| F008 recursive manifest limits | addressed (512 components, depth 16, cycle rejection) |
| F009 edge retirement / reconstruction | addressed (versioned revocation, rebuild from ledger) |
| F010 distributed storage availability | outstanding |
| F011 domain ownership / update authorisation | partial (manifest owner signature, site owner transfer); DNS/gateway outstanding |
| F012 encrypted data & key lifecycle | outstanding |
| F013 indexer consistency & recovery | **addressed** (WP-5) |
| F014 independent qualification | outstanding (local CI only) |
| F015 cross-platform interoperability | CI matrix defined (queued); local runs on iOS Python only |

## 7. Remaining blockers / next work packages

1. **Owner:** rotate PAT, replace secret → then `gh_push` publishes R4 commits and hosted CI can be re-run.
2. **Hosted CI:** jobs queued — owner to check GitHub Actions availability.
3. **WP-3b** real socket/WebSocket transport for `p2p.py`, vote gossip, reconnect/backoff.
4. **WP-6** HTTP gateway (auth via capability tokens, rate limits, audit log) + write-enabled panel.
5. **WP-7** real Agent-Bridge / Agent-Bridge-Comm interface inspection (not yet possible from this device).
6. **WP-1c** integrate `tx-batch` state root + indexer into `GenesisNode.status/explorer_snapshot` and the control panel.
7. **Reference apps**, benchmarks, independent acceptance; AUIE/AMAF/UHEF mapping (not started).
