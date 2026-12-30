"""WP-2 (part): deterministic fork choice, equivocation evidence, finality depth.

NOTE: this is a **single-ledger deterministic head-selection rule**, not distributed
consensus. It defines how a node that already holds a set of valid nodes picks the
canonical tip among competing tips:

    head = argmax over tips of (height(tip), stake_weight(branch(tip)), -lexicographic id)

* `height` = longest parent-path length from a root (graph.Ledger.height).
* `stake_weight` = sum of the stakes of the proposers on the tip's ancestor branch
  (when a stake map is supplied; otherwise 0 for all — then height + id decide).
* ties break toward the lexicographically **smallest** id.

Equivocation evidence: two distinct signed nodes with the same (proposer, x, y, z).
Such evidence is what `ConsensusEngine.handle_penalty` consumes.

Finality: with `depth` d, the nodes with height <= height(head) - d on the head's
ancestor branch are considered finalised (reorg below d is refused by policy).
"""
from __future__ import annotations

from typing import Dict, List, Optional, Set

from .amount import Amount, ZERO
from .graph import Ledger


def _stake_of(proposer: str, stakes: Optional[Dict[str, Amount]]) -> Amount:
    if not stakes:
        return ZERO
    v = stakes.get(proposer)
    return v if isinstance(v, Amount) else ZERO


def branch_nodes(ledger: Ledger, tip_id: str) -> List[str]:
    """The tip and all of its ancestors (parents closure only — references excluded)."""
    out: List[str] = [tip_id]
    seen = {tip_id}
    stack = list(ledger.nodes[tip_id].parents)
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        out.append(cur)
        stack.extend(ledger.nodes[cur].parents)
    return out


def branch_stake(ledger: Ledger, tip_id: str, stakes: Optional[Dict[str, Amount]] = None) -> Amount:
    total = ZERO
    for nid in branch_nodes(ledger, tip_id):
        total = total + _stake_of(ledger.nodes[nid].proposer, stakes)
    return total


def canonical_head(ledger: Ledger, stakes: Optional[Dict[str, Amount]] = None) -> Optional[str]:
    tips = ledger.tips()
    if not tips:
        return None
    best: Optional[str] = None
    best_key = None
    for tip in tips:
        key = (ledger.height(tip), branch_stake(ledger, tip, stakes).atomic)
        if best_key is None or key > best_key or (key == best_key and tip < best):  # type: ignore[operator]
            best, best_key = tip, key
    return best


def equivocation_evidence(ledger: Ledger) -> List[Dict[str, object]]:
    """Groups of distinct signed nodes sharing (proposer, x, y, z)."""
    groups: Dict[tuple, List[str]] = {}
    for n in ledger.nodes.values():
        key = (n.proposer, n.coordinate.x, n.coordinate.y, n.coordinate.z)
        groups.setdefault(key, []).append(n.id)
    out = []
    for (proposer, x, y, z), ids in groups.items():
        if len(ids) > 1:
            out.append({"proposer": proposer, "x": x, "y": y, "z": z, "ids": sorted(ids)})
    return sorted(out, key=lambda e: (e["x"], e["y"], e["z"], e["proposer"]))


def finalised_set(ledger: Ledger, head_id: str, depth: int) -> Set[str]:
    """Nodes on the head branch at least `depth` blocks below the head."""
    if depth < 0:
        raise ValueError("depth must be >= 0")
    h = ledger.height(head_id)
    cutoff = h - depth
    return {nid for nid in branch_nodes(ledger, head_id) if ledger.height(nid) <= cutoff}


def is_finalised(ledger: Ledger, node_id: str, head_id: str, depth: int) -> bool:
    return node_id in finalised_set(ledger, head_id, depth)
