"""WP-2c (R7): certificate finality tracker with cross-view conflict, ancestry and rollback rules.

Extends the R6 tracker (API preserved) to address review findings 3DP-FIN-001..006:

* FIN-001 **cross-view conflicts**: at most ONE certified block per **height** — a
  certificate for a different block at the same height in *any* view is rejected and
  recorded as a conflict (not only same view).
* FIN-002 **incompatible ancestry**: a certificate for a lower-height block that is
  not an ancestor of an already certified higher block is rejected.
* FIN-005 **rollback prevention**: certificates below the highest certified height
  are rejected; the finalised set is monotonic (`finalised_ids` only grows).
* FIN-006 **persistence**: `to_dict()` / `from_dict()` persist certificates and
  conflict evidence (for restart recovery).
* FIN-007 **pipeline / namespace scope**: finality is tracked per `scope` (default
  "backbone"); `scope_for(block)` = (y) namespace so independent pipelines can be
  certified separately; certificates carry a scope string, mixed scopes rejected.
* Confirmation **depth** is *not* protocol finality: `finalised(ledger, depth)` marks
  the certified block itself and its ancestors at least `depth` below as confirmed
  in this tracker's opinion; it is not an irreversible guarantee.

Still NOT production BFT: no epochs, no vote locking, no view-change protocol,
no slashing execution, no network transport of certificates, no formal proof.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .graph import Ledger
from .voting import ValidatorSet, Vote, VoteCertificate


class FinalityError(ValueError):
    pass


def _is_ancestor(ledger: Ledger, anc: str, desc: str) -> bool:
    """True if anc is desc or reachable from desc via parent edges."""
    seen = {desc}
    stack = [desc]
    while stack:
        cur = stack.pop()
        if cur == anc:
            return True
        for p in ledger.nodes[cur].parents:
            if p not in seen:
                seen.add(p)
                stack.append(p)
    return False


@dataclass
class FinalityTracker:
    vset: ValidatorSet
    scope: str = ""            # "" or "*" = any namespace; otherwise certificates must match this y
    certificates: Dict[Tuple[int, int], VoteCertificate] = field(default_factory=dict)  # (height, view) -> cert
    conflicts: List[Dict[str, Any]] = field(default_factory=list)
    finalised_ids: List[str] = field(default_factory=list)   # monotonic, ordered
    late_ancestors: List[str] = field(default_factory=list)  # certificates for ancestors that arrived late

    # ---- queries ------------------------------------------------------
    def highest_certificate(self) -> Optional[VoteCertificate]:
        if not self.certificates:
            return None
        return max(self.certificates.values(), key=lambda c: (c.height, c.view))

    def certified_at(self, height: int) -> List[VoteCertificate]:
        return [c for c in self.certificates.values() if c.height == height]

    def _reject(self, cert: VoteCertificate, kind: str, reason: str, extra: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
        rec = {"kind": kind, "height": cert.height, "view": cert.view, "block_id": cert.block_id,
               "reason": reason}
        if extra:
            rec.update(extra)
        self.conflicts.append(rec)
        return False, reason

    # ---- submit -------------------------------------------------------
    def submit(self, cert: VoteCertificate, ledger: Ledger) -> Tuple[bool, str]:
        """Validate and store a certificate. Returns (accepted, reason).

        FIN-010: there is no caller-supplied scope override — the tracker's configured
        `scope` is the only authority; certificates cannot claim a different scope.
        FIN-009: `height` is the global parent-edge chain height (ledger.height); pipeline
        scope is the namespaced `y` and is checked against the tracker's scope.
        """
        if not isinstance(cert, VoteCertificate) or not cert.verify(self.vset):
            return False, "invalid certificate"
        if cert.block_id not in ledger.nodes:
            return False, "certified block unknown to this ledger"
        node = ledger.nodes[cert.block_id]
        if ledger.height(cert.block_id) != cert.height:
            return False, "certificate height does not match ledger"
        cert_scope = self.scope
        if cert_scope not in ("", "*") and node.coordinate.y != cert_scope:
            return self._reject(cert, "scope-mismatch", "certificate scope does not match block namespace")
        key = (cert.height, cert.view)
        existing = self.certificates.get(key)
        if existing is not None:
            if existing.block_id == cert.block_id:
                return True, "duplicate certificate ignored"
            return self._reject(cert, "same-view-conflict", "conflicting certificate rejected",
                                {"kept": existing.block_id})
        # FIN-001: only one certified block per height, across all views
        same_height = self.certified_at(cert.height)
        if same_height:
            kept = same_height[0]
            if kept.block_id != cert.block_id:
                return self._reject(cert, "cross-view-conflict",
                                    "conflicting certificate in another view rejected",
                                    {"kept": kept.block_id, "kept_view": kept.view})
        # FIN-005/FIN-011: below the highest certified height — accept only as late-arriving
        # ancestor evidence (block IS an ancestor of the certified head), otherwise rollback.
        top = self.highest_certificate()
        if top is not None and cert.height < top.height:
            if _is_ancestor(ledger, cert.block_id, top.block_id):
                self.certificates[key] = cert
                if cert.block_id not in self.late_ancestors:
                    self.late_ancestors.append(cert.block_id)
                return True, "late ancestor certificate accepted"
            return self._reject(cert, "rollback", "certificate below highest certified height rejected",
                                {"highest": top.height, "kept": top.block_id})
        # FIN-002: ancestry compatibility with already certified blocks
        for other in self.certificates.values():
            if other.height > cert.height and not _is_ancestor(ledger, cert.block_id, other.block_id):
                return self._reject(cert, "incompatible-ancestry",
                                    "certified block is not an ancestor of the higher certified block",
                                    {"kept": other.block_id, "kept_height": other.height})
            if other.height < cert.height and not _is_ancestor(ledger, other.block_id, cert.block_id):
                return self._reject(cert, "incompatible-ancestry",
                                    "new certificate does not extend the lower certified block",
                                    {"kept": other.block_id, "kept_height": other.height})
        self.certificates[key] = cert
        self._extend_finalised(ledger, cert)
        return True, "accepted"

    def _extend_finalised(self, ledger: Ledger, cert: VoteCertificate) -> None:
        """Monotonic finalised set: parents of the certified block (never removed)."""
        known = set(self.finalised_ids)
        for p in ledger.nodes[cert.block_id].parents:
            if p not in known:
                self.finalised_ids.append(p)
                known.add(p)

    # ---- finality view ------------------------------------------------
    def finalised(self, ledger: Ledger, depth: int = 1) -> Dict[str, Any]:
        """Certified block at highest certified height + ancestors confirmed below `depth`.

        `depth` here is *confirmation depth* relative to the certified block — it is
        NOT protocol-level irreversible finality.
        """
        cert = self.highest_certificate()
        if cert is None:
            return {"certified": None, "finalised": [], "finalised_ids": list(self.finalised_ids), "depth": depth}
        if cert.block_id not in ledger.nodes:
            raise FinalityError("certified block missing from ledger")
        # full parent closure of the certified block
        chain: List[str] = []
        seen = set()
        stack = [cert.block_id]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            chain.append(cur)
            stack.extend(ledger.nodes[cur].parents)
        cutoff = ledger.height(cert.block_id) - depth
        below = {nid for nid in chain if ledger.height(nid) <= cutoff}
        # monotonic: previously finalised ids stay finalised
        below |= set(self.finalised_ids)
        return {"certified": {"block_id": cert.block_id, "height": cert.height, "view": cert.view,
                              "weight": cert.weight, "scope": self.scope},
                "finalised": sorted(below, key=lambda i: (ledger.nodes[i].coordinate.x, i)),
                "finalised_ids": list(self.finalised_ids), "depth": depth,
                "note": "depth = confirmation depth, not irreversible protocol finality"}

    def validate(self, ledger: Ledger) -> Tuple[bool, List[str]]:
        """FIN-012: validate restored finality state against the authoritative ledger."""
        problems: List[str] = []
        for c in self.certificates.values():
            if not c.verify(self.vset):
                problems.append(f"certificate {c.block_id[:12]}… invalid signature set")
            if c.block_id not in ledger.nodes:
                problems.append(f"certified block {c.block_id[:12]}… missing from ledger")
            elif ledger.height(c.block_id) != c.height:
                problems.append(f"certificate height mismatch for {c.block_id[:12]}…")
        for nid in self.finalised_ids:
            if nid not in ledger.nodes:
                problems.append(f"finalised id {nid[:12]}… missing from ledger")
        top = self.highest_certificate()
        if top is not None and top.block_id in ledger.nodes:
            for nid in self.finalised_ids:
                if nid in ledger.nodes and not _is_ancestor(ledger, nid, top.block_id):
                    problems.append(f"finalised id {nid[:12]}… not an ancestor of certified head")
        return (not problems), problems

    # ---- persistence --------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {"vset": self.vset.to_dict(), "scope": self.scope,
                "certificates": [{"height": c.height, "view": c.view, "block_id": c.block_id,
                                  "weight": c.weight, "votes": [v.__dict__ for v in c.votes]}
                                 for c in self.certificates.values()],
                "conflicts": list(self.conflicts), "finalised_ids": list(self.finalised_ids),
                "late_ancestors": list(self.late_ancestors)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FinalityTracker":
        tr = cls(vset=ValidatorSet.from_dict(d["vset"]), scope=str(d.get("scope", "")))
        for c in d.get("certificates", []):
            votes = tuple(Vote(**v) for v in c["votes"])
            cert = VoteCertificate(block_id=c["block_id"], height=int(c["height"]), view=int(c["view"]),
                                   votes=votes, weight=int(c["weight"]))
            tr.certificates[(cert.height, cert.view)] = cert
        tr.conflicts = list(d.get("conflicts", []))
        tr.finalised_ids = list(d.get("finalised_ids", []))
        tr.late_ancestors = list(d.get("late_ancestors", []))
        return tr
