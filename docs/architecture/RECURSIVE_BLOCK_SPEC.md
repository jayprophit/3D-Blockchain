# Recursive Block / Domain Manifest Specification (R3)

**Status:** implemented prototype (`genesis3d/recursive.py`) + spec. Extends the 3D+ model with
*recursive blocks*: a block may represent an entire system, a subsystem or a single component.

## 1. Model

```
Domain root (ledger node, kind="domain-root", y="domain:<name>", z="root:v<N>")
  content_root = Manifest.id
  payload.manifest = signed Manifest
        │
        ├── Component{path:"index.html", kind:"file",     content_cid:<blob cid>}
        ├── Component{path:"assets/logo.png", kind:"asset", content_cid:<blob cid>}
        └── Component{path:"libs/ui", kind:"manifest",    content_cid:<child Manifest.id>}  ← recursion
                                                                 │
                                                                 ├── Component{path:"lib.js", kind:"file", cid}
                                                                 └── …
```

- **Manifest** = `{name, owner (hex Ed25519 key), version (int ≥ 1), components[], parent, created_at, signature}`.
  `id = SHA-256(canonical header)` with domain `genesis3d.manifest.v1`; `signature` = Ed25519 by owner over `id`.
- **Component** = `{path, kind, content_cid, version}`; `kind` is open (`file`, `dir`, `asset`, `table`,
  `chunk`, `service`, `manifest`, …). `content_cid` is a 64-hex content id — or, when `kind == "manifest"`,
  the id of a child manifest.
- **Validation (`Manifest.verify`)**: non-empty name, ≥1 component, ≤512 components, unique paths,
  paths sorted (canonical form), all CIDs 64 hex, owner signature valid.
- **Versions**: updates use `update_manifest(owner_secret, prev, components)` → `version+1`,
  `parent = prev.id`; anchored as a new node in the same domain namespace. Historical nodes are never modified.
- **Recursion**: `resolve_tree(manifest, manifests_by_id)` expands nested `manifest` components to a tree;
  depth capped at 16; **cyclic references are rejected**; missing children are flagged `missing: true`.
- **Shared building blocks**: the same `content_cid` referenced by several manifests is detected by
  `shared_components(manifests)` → dedup/provenance signal (the bytes exist once in content-addressed storage).
- **Commit**: `commit_manifest(ledger, owner_secret, manifest)` writes a signed `domain-root` node;
  only the owner key may commit.
- **Rebuild**: `manifests_from_ledger(ledger[, namespace])` reconstructs every committed manifest
  (re-verifies signature and that `manifest.id == node.content_root`).

## 2. Scales supported by the same schema

| Scale | Example |
|---|---|
| Network / organisation | manifest listing domains, members, policies |
| Domain / website | `shop.example` root manifest → pages, assets, libs, services |
| Application / subsystem / module | nested manifests (`libs/ui`, `payments/checkout`) |
| Data collection / object / fragment | `table`, `chunk`, `file` components (chunking = several components) |

## 3. Addresses and interoperability

| Addressing system | Use here |
|---|---|
| Genesis domain manifest | `domain:<name>` namespace + `content_root` = manifest id |
| Content identifiers | `content_cid` (SHA-256 CID; IPFS/IPLD CIDs can be stored as the cid string) |
| DNS / DNSSEC | alias in `sites.Site` (`domain`); DNSLink/HTTPS gateway mapping outstanding |
| W3C DID | `identity.py` (`did:genesis:<pubkey>`) |
| Nostr pubkey | `IdentityDocument.nostr_pubkey`; `kind 30078` release announcements |
| Service identifiers | `services.ServiceDescriptor` |

## 4. Not yet implemented (gaps)

- HTTPS/`genesis://` gateway resolving `domain → latest domain-root → manifest tree → content`.
- Content storage backend beyond in-memory `ContentStore` (IPFS/Arweave adapter).
- Manifest-level access policies, signatures by multiple admins, revocation records.
- Chunking / erasure coding (components can reference chunks; chunker not written).
- Right-to-erasure: manifests are immutable commitments; deletable content stays off-ledger (by design).
