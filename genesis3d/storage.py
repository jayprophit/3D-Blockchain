"""Content-addressed storage (handoff section 6).

The ledger stores hashes and state; bulk content (HTML, media, apps, files)
lives here. The prototype keeps blobs in an in-memory dict keyed by SHA-256;
a production node swaps this class for IPFS / libp2p / an object store with
the same tiny interface.
"""
from __future__ import annotations

import hashlib
from typing import Dict, Iterable, List, Optional


class ContentStore:
    def __init__(self) -> None:
        self._blobs: Dict[str, bytes] = {}
        self.pinned: set[str] = set()

    @staticmethod
    def key(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def put(self, data: bytes | str, pin: bool = False) -> str:
        if isinstance(data, str):
            data = data.encode("utf-8")
        cid = self.key(data)
        self._blobs.setdefault(cid, bytes(data))
        if pin:
            self.pinned.add(cid)
        return cid

    def get(self, cid: str) -> Optional[bytes]:
        return self._blobs.get(cid)

    def get_text(self, cid: str) -> Optional[str]:
        b = self._blobs.get(cid)
        return None if b is None else b.decode("utf-8", errors="replace")

    def has(self, cid: str) -> bool:
        return cid in self._blobs

    def size(self, cid: str) -> int:
        b = self._blobs.get(cid)
        return -1 if b is None else len(b)

    @staticmethod
    def content_root(cids: Iterable[str]) -> str:
        """Deterministic root over an ordered set of content ids (sorted, unique)."""
        h = hashlib.sha256()
        for cid in sorted(set(cids)):
            h.update(bytes.fromhex(cid))
        return h.hexdigest()

    def missing(self, cids: Iterable[str]) -> List[str]:
        return [c for c in cids if not self.has(c)]
