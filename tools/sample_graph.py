"""Build a deterministic sample XYZ graph for the 3D explorer.

Usage:  python3 tools/sample_graph.py > explorer/data.json
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from genesis3d.crypto import new_keypair, sha256
from genesis3d.graph import BlockNode, Coordinate, Ledger
from genesis3d.sites import SiteRegistry


def build() -> dict:
    seed = sha256(b"genesis-3d-explorer-demo-seed")
    pk_hex_fake = None
    ledger = Ledger()
    root = BlockNode.create(Coordinate(0, "genesis", "root"), kind="genesis",
                            payload={"note": "genesis block of the 3D blockchain"}, secret=seed)
    ledger.add(root)
    last = root.id
    seq = 1

    # social / market / dex chains with cross references
    chains = [("social", "feed", 6), ("market", "orders", 4), ("dex", "pool", 4), ("learn", "courses", 4)]
    tips = [root.id]
    for y, z, n in chains:
        parent = root.id
        for i in range(n):
            refs = (tips[-1],) if i == 0 and tips[-1] != root.id else ()
            node = BlockNode.create(
                Coordinate(seq, y, z), kind=y, parents=(parent,), references=refs,
                payload={"step": i, "chain": y}, secret=seed)
            ledger.add(node)
            parent = node.id
            seq += 1
        tips.append(parent)

    # a website anchored under its own blockchain address (namespace = site_id)
    site_sk = seed
    registry = SiteRegistry(ledger=ledger, store=None)
    registry._seq = seq
    site = registry.register_site("Explore", site_sk, domain="explore.genesis", timestamp=1)
    for route, title, body in [("/", "Home", "<h1>Explore</h1>"),
                               ("/about", "About", "<p>About Genesis</p>"),
                               ("/learn", "Learn", "<p>Courses</p>")]:
        registry.set_page(site.site_id, route, title, body, site_sk, timestamp=seq)

    return ledger.to_explorer_json(limit=200)


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
