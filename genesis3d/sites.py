"""Websites as blockchain addresses (handoff sections 4-5, 65-67).

    website  -> persistent site identity (address)
    page     -> a named route under that site
    page_edit-> a signed, immutable revision record (content is in content-addressed storage)

Optionally every revision is anchored into the XYZ ledger as a node with
    y = site_id (namespace), z = "page:<route>" (relation), x = next sequence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .crypto import hash_obj, public_key, sign, verify
from .graph import BlockNode, Coordinate, Ledger
from .storage import ContentStore


class SiteError(ValueError):
    pass


@dataclass(frozen=True)
class Site:
    site_id: str
    name: str
    owner: str                    # hex public key
    created_at: int
    domain: str = ""
    administrators: Tuple[str, ...] = ()
    domain_aliases: Tuple[str, ...] = ()
    token_id: Optional[str] = None
    manifest: Dict[str, Any] = field(default_factory=dict)
    permissions: Dict[str, Any] = field(default_factory=lambda: {"read": "public"})
    created_sig: str = ""

    def header(self) -> Dict[str, Any]:
        return {
            "name": self.name, "owner": self.owner, "created_at": self.created_at,
            "domain": self.domain, "manifest": self.manifest,
        }

    def verify(self) -> bool:
        if hash_obj(self.header()) != self.site_id:
            return False
        try:
            return verify(bytes.fromhex(self.owner), bytes.fromhex(self.site_id), bytes.fromhex(self.created_sig))
        except ValueError:
            return False


@dataclass(frozen=True)
class PageRevision:
    rev_id: str
    site_id: str
    page_id: str
    route: str
    title: str
    revision: int
    content_cid: str
    metadata_cid: str
    previous: str                 # previous rev_id, "" for the first
    author: str                   # hex public key
    timestamp: int
    permissions: Dict[str, Any] = field(default_factory=dict)
    signature: str = ""

    def header(self) -> Dict[str, Any]:
        return {
            "site_id": self.site_id, "page_id": self.page_id, "route": self.route,
            "title": self.title, "revision": self.revision, "content_cid": self.content_cid,
            "metadata_cid": self.metadata_cid, "previous": self.previous, "author": self.author,
            "timestamp": self.timestamp, "permissions": self.permissions,
        }

    def verify(self) -> bool:
        if hash_obj(self.header()) != self.rev_id:
            return False
        try:
            return verify(bytes.fromhex(self.author), bytes.fromhex(self.rev_id), bytes.fromhex(self.signature))
        except ValueError:
            return False


@dataclass(frozen=True)
class OwnershipTransfer:
    site_id: str
    from_owner: str
    to_owner: str
    timestamp: int
    signature: str

    def message(self) -> bytes:
        return bytes.fromhex(hash_obj({"site_id": self.site_id, "from": self.from_owner,
                                       "to": self.to_owner, "timestamp": self.timestamp}))

    def verify(self) -> bool:
        try:
            return verify(bytes.fromhex(self.from_owner), self.message(), bytes.fromhex(self.signature))
        except ValueError:
            return False


class SiteRegistry:
    def __init__(self, ledger: Optional[Ledger] = None, store: Optional[ContentStore] = None) -> None:
        self.ledger = ledger
        self.store = store or ContentStore()
        self.sites: Dict[str, Site] = {}
        self.domains: Dict[str, str] = {}
        self.revisions: Dict[str, PageRevision] = {}
        self.current: Dict[Tuple[str, str], str] = {}     # (site_id, route) -> rev_id
        self.history: Dict[Tuple[str, str], List[str]] = {}
        self.anchors: Dict[str, str] = {}                 # site_id -> last ledger node id
        self._seq: int = 1

    # ---- sites --------------------------------------------------------
    def register_site(self, name: str, owner_secret: bytes, *, domain: str = "",
                      timestamp: int = 0, manifest: Optional[Dict[str, Any]] = None,
                      token_id: Optional[str] = None) -> Site:
        owner = public_key(owner_secret).hex()
        header = {"name": name, "owner": owner, "created_at": timestamp,
                  "domain": domain, "manifest": manifest or {}}
        site_id = hash_obj(header)
        sig = sign(owner_secret, bytes.fromhex(site_id)).hex()
        site = Site(site_id=site_id, name=name, owner=owner, created_at=timestamp, domain=domain,
                    manifest=manifest or {}, token_id=token_id, created_sig=sig)
        self.sites[site_id] = site
        if domain:
            self.domains[domain.lower()] = site_id
        return site

    def resolve_domain(self, domain: str) -> Optional[Site]:
        sid = self.domains.get(domain.lower())
        return None if sid is None else self.sites[sid]

    def _require_admin(self, site_id: str, author_secret: bytes) -> Site:
        site = self.sites.get(site_id)
        if site is None:
            raise SiteError("unknown site")
        author = public_key(author_secret).hex()
        if author != site.owner and author not in site.administrators:
            raise SiteError("not authorised to edit this site")
        return site

    def transfer_owner(self, site_id: str, new_owner_hex: str, owner_secret: bytes, timestamp: int = 0) -> Site:
        site = self.sites.get(site_id)
        if site is None:
            raise SiteError("unknown site")
        if site.owner != public_key(owner_secret).hex():
            raise SiteError("only the owner may transfer ownership")
        if len(new_owner_hex) != 64:
            raise SiteError("new owner must be a 32-byte hex public key")
        msg = bytes.fromhex(hash_obj({"site_id": site_id, "from": site.owner,
                                      "to": new_owner_hex, "timestamp": timestamp}))
        transfer = OwnershipTransfer(site_id, site.owner, new_owner_hex, timestamp, sign(owner_secret, msg).hex())
        if not transfer.verify():
            raise SiteError("transfer failed verification")
        updated = Site(**{**site.__dict__, "owner": new_owner_hex})
        self.sites[site_id] = updated
        return updated

    # ---- pages --------------------------------------------------------
    def set_page(self, site_id: str, route: str, title: str, content: bytes | str,
                 author_secret: bytes, *, timestamp: int = 0,
                 permissions: Optional[Dict[str, Any]] = None,
                 metadata: Optional[Dict[str, Any]] = None,
                 anchor: bool = True) -> PageRevision:
        """Publish a new revision of a page. Returns the signed revision record."""
        self._require_admin(site_id, author_secret)
        if not route.startswith("/"):
            route = "/" + route
        cid = self.store.put(content)
        meta_cid = self.store.put(hash_obj(metadata or {}))
        prev_id = self.current.get((site_id, route), "")
        rev_no = 1 if not prev_id else self.revisions[prev_id].revision + 1
        page_id = hash_obj({"site_id": site_id, "route": route})
        author = public_key(author_secret).hex()
        header = {
            "site_id": site_id, "page_id": page_id, "route": route, "title": title,
            "revision": rev_no, "content_cid": cid, "metadata_cid": meta_cid,
            "previous": prev_id, "author": author, "timestamp": timestamp,
            "permissions": permissions or {},
        }
        rev_id = hash_obj(header)
        rev = PageRevision(rev_id=rev_id, site_id=site_id, page_id=page_id, route=route, title=title,
                           revision=rev_no, content_cid=cid, metadata_cid=meta_cid, previous=prev_id,
                           author=author, timestamp=timestamp, permissions=permissions or {},
                           signature=sign(author_secret, bytes.fromhex(rev_id)).hex())
        self.revisions[rev_id] = rev
        self.current[(site_id, route)] = rev_id
        self.history.setdefault((site_id, route), []).append(rev_id)
        if anchor and self.ledger is not None:
            self._anchor(site_id, rev, author_secret)
        return rev

    def _anchor(self, site_id: str, rev: PageRevision, author_secret: bytes) -> str:
        assert self.ledger is not None
        parent = self.anchors.get(site_id)
        parents = (parent,) if parent else ()
        node = BlockNode.create(
            Coordinate(self.ledger.next_x(), site_id, f"page:{rev.route}"),
            kind="page-revision",
            parents=parents,
            content_root=rev.content_cid,
            timestamp=rev.timestamp,
            payload={"route": rev.route, "revision": rev.revision, "rev_id": rev.rev_id},
            secret=author_secret,
        )
        self._seq += 1
        self.ledger.add(node)
        self.anchors[site_id] = node.id
        return node.id

    # ---- reads --------------------------------------------------------
    def page(self, site_id: str, route: str) -> Optional[PageRevision]:
        if not route.startswith("/"):
            route = "/" + route
        rid = self.current.get((site_id, route))
        return None if rid is None else self.revisions[rid]

    def page_content(self, site_id: str, route: str) -> Optional[bytes]:
        rev = self.page(site_id, route)
        return None if rev is None else self.store.get(rev.content_cid)

    def page_history(self, site_id: str, route: str) -> List[PageRevision]:
        if not route.startswith("/"):
            route = "/" + route
        return [self.revisions[i] for i in self.history.get((site_id, route), [])]

    def pages(self, site_id: str) -> List[PageRevision]:
        return [self.revisions[self.current[(s, r)]] for (s, r) in self.current if s == site_id]

    def verify_history(self, site_id: str, route: str) -> bool:
        """Check every revision signature and the previous-revision links."""
        prev = ""
        for rev in self.page_history(site_id, route):
            if not rev.verify() or rev.previous != prev:
                return False
            prev = rev.rev_id
        return True
