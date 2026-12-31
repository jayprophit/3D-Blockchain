"""WP-2c: certificate-based finality tracker (bounded consensus prototype).

Sits on top of `voting.py` (signed votes → quorum certificate) and `finality.py`
(deterministic head selection):

* accepts a `VoteCertificate` only if it verifies against the configured
  `ValidatorSet` **and** its block exists in the ledger;
* **conflict resolution:** at most one certificate per `(height, view)` is kept —
  a certificate for a different block at the same `(height, view)` is rejected
  and recorded as conflict evidence (safety rule under the quorum-honesty
  assumption);
* **finality:** `finalised(ledger, depth)` returns the certificate-certified
  block at the highest height together with the ancestors at least `depth` below.

Explicitly NOT production consensus: no epochs/view-change, no slashing execution,
no network transport of certificates (they are passed in directly), no formal proof.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from . import finality as fin
from .graph import Ledger
from .voting import ValidatorSet, VoteCertificate


class FinalityError(ValueError):
    pass


@dataclass
class FinalityTracker:
    vset: ValidatorSet
    certificates: Dict[Tuple[int, int], VoteCertificate] = field(default_factory=dict)  # (height, view) -> cert
    conflicts: List[Dict[str, Any]] = field(default_factory=list)

    def submit(self, cert: VoteCertificate, ledger: Ledger) -> Tuple[bool, str]:
        """Validate and store a certificate. Returns (accepted, reason)."""
        if not isinstance(cert, VoteCertificate) or not cert.verify(self.vset):
            return False, "invalid certificate"
        if cert.block_id not in ledger.nodes:
            return False, "certified block unknown to this ledger"
        node = ledger.nodes[cert.block_id]
        if ledger.height(cert.block_id) != cert.height:
            return False, "certificate height does not match ledger"
        key = (cert.height, cert.view)
        existing = self.certificates.get(key)
        if existing is not None:
            if existing.block_id == cert.block_id:
                return True, "duplicate certificate ignored"
            self.conflicts.append({"height": cert.height, "view": cert.view,
                                   "kept": existing.block_id, "rejected": cert.block_id})
            return False, "conflicting certificate rejected"
        self.certificates[key] = cert
        return True, "accepted"

    def highest_certificate(self) -> Optional[VoteCertificate]:
        if not self.certificates:
            return None
        return max(self.certificates.values(), key=lambda c: (c.height, c.view))

    def finalised(self, ledger: Ledger, depth: int = 1) -> Dict[str, Any]:
        """Certified block at the highest certified height + its depth-finalised ancestors."""
        cert = self.highest_certificate()
        if cert is None:
            return {"certified": None, "finalised": []}
        if cert.block_id not in ledger.nodes:
            raise FinalityError("certified block missing from ledger")
        ancestors = fin.finalised_set(ledger, cert.block_id, depth)
        return {"certified": {"block_id": cert.block_id, "height": cert.height, "view": cert.view,
                              "weight": cert.weight},
                "finalised": sorted(ancestors, key=lambda i: (ledger.nodes[i].coordinate.x, i)),
                "depth": depth}
