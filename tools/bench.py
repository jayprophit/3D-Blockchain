#!/usr/bin/env python3
"""WP-9 prototype benchmark — raw local measurements on this device (no extrapolation claims).

    python3 tools/bench.py --out evidence/bench-latest.json

Measures: Ed25519 sign/verify, BIP-340 Schnorr sign/verify, tx sign+apply, ledger add,
causal ordering, Merkle root, indexer ingest+search, manifest build/resolve.
Results are wall-clock single-process numbers on this device's Python interpreter;
pure-Python crypto dominates and does not represent production native-library speed.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from genesis3d import nostr, tx, merkle, recursive, indexer  # noqa: E402
from genesis3d.amount import Amount  # noqa: E402
from genesis3d.crypto import new_keypair, public_key, sign, verify  # noqa: E402
from genesis3d.graph import BlockNode, Coordinate, Ledger  # noqa: E402


def timed(fn, n):
    t0 = time.perf_counter()
    fn()
    dt = time.perf_counter() - t0
    return {"operations": n, "seconds": round(dt, 4), "ops_per_sec": round(n / dt, 1) if dt > 0 else None}


def bench():
    out = {"schema": "genesis3d.bench.v1", "environment":
           {"python": platform.python_version(), "platform": platform.platform(), "machine": platform.machine()},
           "note": "pure-Python crypto on-device; not production performance; raw wall-clock single-process"}
    sk, pk = new_keypair()
    msg = b"x" * 32
    sig = sign(sk, msg)
    n = 50
    out["ed25519_sign"] = timed(lambda: [sign(sk, msg) for _ in range(n)], n)
    out["ed25519_verify"] = timed(lambda: [verify(pk, msg, sig) for _ in range(n)], n)
    n = 20
    ssch = 0x1234567890ABCDEF
    spk = nostr.schnorr_pubkey(ssch)
    ssig = nostr.schnorr_sign(ssch, msg)
    out["schnorr_sign"] = timed(lambda: [nostr.schnorr_sign(ssch, msg) for _ in range(n)], n)
    out["schnorr_verify"] = timed(lambda: [nostr.schnorr_verify(spk, msg, ssig) for _ in range(n)], n)

    # tx: sign + apply
    op, _ = new_keypair()
    op_hex = public_key(op).hex()
    user, _ = new_keypair()
    user_hex = public_key(user).hex()
    other, _ = new_keypair()
    other_hex = public_key(other).hex()
    st = tx.AccountState(operator=op_hex)
    st.apply(tx.sign_transaction(op, "mint", user_hex, Amount.parse("1000000"), nonce=1))
    n = 30
    txs = []
    def run_tx():
        nonce = 1
        for _ in range(n):
            t = tx.sign_transaction(user, "transfer", other_hex, Amount(10 ** 18), nonce=nonce)
            nonce += 1
            txs.append(t)
            st.apply(t)
    out["tx_sign_and_apply"] = timed(run_tx, n)
    if txs:
        out["tx_verify"] = timed(lambda: [t.verify() for t in txs], n)

    # ledger add + causal order
    lg = Ledger()
    g = BlockNode.create(Coordinate(0, "genesis", "root"), secret=op)
    lg.add(g)
    parent = g.id
    n = 30
    def run_chain():
        nonlocal parent
        for i in range(1, n + 1):
            node = BlockNode.create(Coordinate(i, "app", "main"), parents=(parent,), secret=op)
            lg.add(node)
            parent = node.id
    out["block_create_and_add"] = timed(run_chain, n)
    out["causal_order"] = timed(lambda: lg.causal_order(), len(lg.nodes))

    # merkle
    items = [bytes.fromhex(h) for h in [__import__("hashlib").sha256(str(i).encode()).hexdigest() for i in range(1000)]]
    out["merkle_root_1000"] = timed(lambda: merkle.merkle_root(items), 1000)
    out["merkle_proof_1000"] = timed(lambda: merkle.verify_inclusion(items[500], merkle.inclusion_proof(items, 500), merkle.merkle_root(items), 1000, 500), 1)

    # manifest build + resolve
    comps = [{"path": f"f{i}.txt", "kind": "file", "content_cid": items[i].hex()} for i in range(32)]
    man = recursive.build_manifest(op, "bench", comps)
    child = recursive.build_manifest(op, "lib", comps[:8])
    parent_m = recursive.build_manifest(op, "app", [{"path": "lib", "kind": "manifest", "content_cid": child.id},
                                                    {"path": "index.html", "kind": "file", "content_cid": items[9].hex()}])
    ms = {child.id: child, parent_m.id: parent_m}
    out["manifest_build_32"] = timed(lambda: recursive.build_manifest(op, "bench", comps), 32)
    out["manifest_resolve_tree"] = timed(lambda: recursive.resolve_tree(parent_m, ms), 2)

    # indexer ingest + search
    ix = indexer.Indexer()
    out["indexer_ingest_ledger"] = timed(lambda: ix.rebuild(lg), len(lg.nodes))
    out["indexer_search"] = timed(lambda: [ix.search(q="app", limit=50) for _ in range(10)], 10)
    ix.close()
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "evidence", "bench-latest.json"))
    a = ap.parse_args()
    res = bench()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1, sort_keys=True)
    for k, v in res.items():
        if isinstance(v, dict) and "ops_per_sec" in v:
            print(f"{k:28s} {v['ops_per_sec']:>10} ops/s  ({v['operations']} ops, {v['seconds']} s)")
    print("written:", a.out)
