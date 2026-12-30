#!/usr/bin/env python3
"""Genesis local node CLI — the backend behind the control panel.

    python3 tools/genesis_cli.py init        [--state node-state.json]
    python3 tools/genesis_cli.py status      [--state node-state.json]
    python3 tools/genesis_cli.py verify      [--state node-state.json]
    python3 tools/genesis_cli.py snapshot    [--state node-state.json] [--out app/snapshot.json]
    python3 tools/genesis_cli.py demo        [--state node-state.json]   (populate a demo node)
    python3 tools/genesis_cli.py build-app   [--state node-state.json] [--out app/index.html]

The state file contains a prototype wallet secret: keep it local, never commit it
(node-state.json is git-ignored). TEST ASSETS ONLY — no live financial issuance.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from genesis3d import channels, nostr  # noqa: E402
from genesis3d.amount import Amount  # noqa: E402
from genesis3d.crypto import new_keypair  # noqa: E402
from genesis3d.node import GenesisNode  # noqa: E402

DEFAULT_STATE = os.path.join(ROOT, "node-state.json")


def load_or_init(path: str) -> GenesisNode:
    if os.path.exists(path):
        return GenesisNode.load(path)
    node = GenesisNode()
    node.bootstrap()
    return node


def populate_demo(node: GenesisNode) -> None:
    """Add a small, deterministic demo: site + pages, tokens, nostr note, service, receipts."""
    if node.boot_node_id is None:
        node.bootstrap(timestamp=1)
    if node.sites.sites:
        return
    site = node.register_site("Explore", domain="explore.genesis", timestamp=2,
                              manifest={"modules": {"social": True, "shop": False, "learn": True},
                                        "economy": {"native_rewards": True}, "privacy": {"default": "public"}})
    node.publish_page(site.site_id, "/", "Home", "<h1>Explore the 3D Blockchain</h1>", timestamp=3)
    node.publish_page(site.site_id, "/about", "About", "<p>GENESIS prototype node</p>", timestamp=4)
    node.mint_test_tokens(amount="1000")
    node.tokens.create_token("WebsiteCoin", "WSC", node.operator, Amount.parse("50000"), website=site.site_id)
    note = nostr.sign_event(0xD3E0, 5, nostr.KIND_NOTE, [["t", "genesis3d"], ["site", site.site_id]],
                            "Hello from the Genesis 3D prototype node")
    node.anchor_nostr([note], relays=["wss://relay.example"], timestamp=5)
    node.publish_service("agent-bridge", "1.0.0", ["execute", "capabilities"],
                         {"bridge": "genesis://services/agent-bridge"},
                         [{"method": "execute", "input": "sha256:schema-in", "output": "sha256:schema-out"}], timestamp=6)
    consumer, _ = new_keypair()
    rcpts = [channels.sign_receipt(consumer, "like", "post:hello", nonce=0),
             channels.sign_receipt(consumer, "comment", "post:hello", nonce=1),
             channels.sign_receipt(consumer, "share", "post:hello", nonce=2),
             channels.sign_receipt(consumer, "liquidity", "pool:GEN/WSC", nonce=3)]
    node.submit_receipts(rcpts, trust_bps=9_000)
    node.anchor_interactions(timestamp=7)


def cmd_init(a) -> int:
    node = load_or_init(a.state)
    node.save(a.state)
    print(f"node ready: did={node.identity.did} state={a.state}")
    return 0


def cmd_demo(a) -> int:
    node = load_or_init(a.state)
    populate_demo(node)
    node.save(a.state)
    print(json.dumps(node.status(), indent=1, sort_keys=True))
    return 0


def cmd_status(a) -> int:
    node = GenesisNode.load(a.state)
    print(json.dumps(node.status(), indent=1, sort_keys=True))
    return 0


def cmd_verify(a) -> int:
    node = GenesisNode.load(a.state)
    ok = node.ledger.verify_integrity()
    print(json.dumps({"integrity": ok, "nodes": len(node.ledger.nodes),
                      "causal_order_len": len(node.ledger.causal_order())}, indent=1))
    return 0 if ok else 1


def cmd_snapshot(a) -> int:
    node = GenesisNode.load(a.state)
    snap = node.explorer_snapshot()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(snap, f, indent=1)
    print(f"snapshot written: {a.out} ({len(snap['nodes'])} nodes)")
    return 0


def cmd_build_app(a) -> int:
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import build_app  # type: ignore
    node = GenesisNode.load(a.state)
    build_app.write_app(node.explorer_snapshot(), a.out)
    print(f"control panel written: {a.out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="genesis_cli")
    ap.add_argument("command", choices=["init", "demo", "status", "verify", "snapshot", "build-app"])
    ap.add_argument("--state", default=DEFAULT_STATE)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    if a.command == "snapshot" and not a.out:
        a.out = os.path.join(ROOT, "app", "snapshot.json")
    if a.command == "build-app" and not a.out:
        a.out = os.path.join(ROOT, "app", "index.html")
    try:
        return {"init": cmd_init, "demo": cmd_demo, "status": cmd_status, "verify": cmd_verify,
                "snapshot": cmd_snapshot, "build-app": cmd_build_app}[a.command](a)
    except FileNotFoundError:
        print("no state file — run: python3 tools/genesis_cli.py init  (or: demo)", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
