# CHECKPOINT R8 — history-preserving publication package, finality findings FIN-009…012, tamper-evident audit, first benchmarks

**Date:** 2026-12-30 · **Author:** Pi · **Spend:** £0 · **Publication:** paused (3DP-F001 open)

## 1. Track A — alternative publication package (history-preserving)

- `~/backups/3D-Blockchain-R8-3327f85.tar.gz` (672 368 bytes, sha256 `bcc1e42b81c04dd4…`) — full repo
  **including `.git`** so all local commits (`0289b3e → c3612b6 → d52599b → 3327f85`, parent `7e66ab0d`) keep
  their original Git identities; plus `~/backups/3D-Blockchain-R8-3327f85-manifest.json` containing the head
  SHA, remote baseline SHA, 65 per-file SHA-256 digests and restore/publish instructions for an authorised
  writer (`git push origin refs/heads/main:refs/heads/main`, fast-forward from `7e66ab0d`).
- `gh_api_push` remains available (expected-base, deletion safety, read-back, ambiguous-outcome recovery,
  provenance trailer) but is **not** used: credential rotation is pending and it flattens history.
- Preferred route stays: owner rotates PAT → replace secret → dry-run (`expected_head=7e66ab0d…`) → publish.
  If the owner prefers, the package above can be handed to any authorised writer without touching Pi's secret.
- Projects Pi / Agent-Bridge canonical adapter: not reachable from this device; not reconciled.

## 2. Track B — hosted CI

No change observed by this device (runs #1–#3 were queued at last check). Kai reports no runs returned for
`7e66ab0d`; nothing re-dispatched; no hosted claim.

## 3. Local qualification

`python3 tools/ci_report.py` → **68/68 tests pass, 26/26 gates PASS**; evidence manifest refreshed (**65 hashed artifacts**).
New gates: `finality_r8`, `audit_chain`.

## 4. Track E — finality findings addressed in R8

| Finding | Resolution |
|---|---|
| FIN-009 height scoping | documented: `height` = global parent-edge chain height (`ledger.height`); pipeline scope = namespace `y`, checked against the tracker's scope |
| FIN-010 scope overrides | **caller-supplied scope override removed** — the tracker's configured `scope` is the only authority; attempting to pass one is a `TypeError` (tested) |
| FIN-011 late ancestor vs rollback | a certificate below the highest certified height for a block that **is an ancestor** of the certified head is accepted as *late ancestor evidence* (`late_ancestors`, persisted) and does not move the head; a non-ancestor block below the head is still rejected as `rollback` (both tested) |
| FIN-012 restored-state validation | new `validate(ledger) -> (ok, problems)`: every stored certificate re-verifies, block exists, height matches, finalised ids exist and are ancestors of the certified head; tested against a ledger missing the certified block |
| FIN-003/004/008/013/014/015 | **outstanding** — epochs/validator-set transitions, vote locking/view-change, multi-process partitions, convergence semantics, cross-pipeline atomicity — documented as gaps, not claimed |

## 5. Track G — gateway (tamper-evident audit)

- Audit entries now form a **hash chain**: each entry carries `prev` (previous entry hash, `0…0` at genesis)
  and `hash = SHA-256(canonical entry)`. `Gateway.verify_audit()` recomputes the chain; altering an entry or
  deleting one is detected (both tested). Still in-memory (durable append-only file: outstanding).

## 6. Track K — first raw benchmarks (`tools/bench.py` → `evidence/bench-latest.json`)

Measured on this device (pure-Python crypto; **not** production performance, no extrapolation):

| Operation | Result |
|---|---|
| Ed25519 sign / verify | ~3.8 / ~3.9 ops/s |
| BIP-340 Schnorr sign / verify | ~12.4 / ~7.5 ops/s |
| tx sign + apply | ~1.9 ops/s |
| block create + add | ~2.0 ops/s |
| `causal_order` (31 nodes) | ~24 900 nodes/s |
| Merkle root (1000 leaves) | ~582 000 leaves/s |
| manifest build (32 components) | ~125 ops/s |
| manifest resolve tree | ~9 900 ops/s |
| indexer ingest ledger / search | ~108 000 nodes/s · ~7 600 searches/s |

**Finding:** the pure-Python Ed25519/Schnorr implementations are the dominant cost (~4–12 signature
ops/s) — a further concrete argument for qualifying native crypto (libsodium / libsecp256k1) as P0.
Non-crypto data structures (graph, Merkle, indexer, manifests) are already fast.

## 7. Not done in R8

Multi-process node harness (Track F); epochs/vote locking/view-change; HTTPS non-loopback; durable audit
file; unified 2D/3D explorer; WP-7 adapters; WP-8 reference apps beyond the benchmark; Nostr↔ledger trust
boundary note only (no code change needed: anchor nodes never mutate state); UHEF/AUIE/AMAF integration.

## 8. Next ready packages

1. Owner rotation / package hand-off → publish R4–R8, verify remote + CI.
2. Track F: `tools/multinode.py` — N independent Node instances on localhost sockets (separate stores),
   partition/restart/duplicate tests with structured evidence.
3. Consensus: vote locking + epoch records + validator-set transition certificates (FIN-003/004/014).
4. Gateway: durable audit file, HTTPS reverse-proxy guidance, resource-aware rate limits.
5. Explorer merge (index.html + live.html) with 2D/3D graph view.
