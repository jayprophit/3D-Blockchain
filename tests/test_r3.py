"""R3 tests: 3D+ typed multigraph edges, recursive manifests, WP-1 transactions + state roots,
WP-2 fork choice, WP-3 authenticated P2P sync."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from genesis3d import edges, finality, merkle, p2p, recursive, tx
from genesis3d.amount import Amount
from genesis3d.crypto import hash_obj, new_keypair, public_key
from genesis3d.graph import BlockNode, Coordinate, Ledger
from genesis3d.node import GenesisNode


def _chain(ledger, sk, n, y="app", z="main", start_x=0):
    ids = []
    parent = None
    for i in range(n):
        node = BlockNode.create(Coordinate(start_x + i, y, z), parents=(parent,) if parent else (), secret=sk)
        ledger.add(node)
        ids.append(node.id)
        parent = node.id
    return ids


class TestMerkle(unittest.TestCase):
    def test_roots_and_proofs(self):
        for n in (1, 2, 3, 4, 5, 8, 13):
            items = [f"item-{i}".encode() for i in range(n)]
            root = merkle.merkle_root(items)
            self.assertEqual(len(root), 64)
            for i in range(n):
                proof = merkle.inclusion_proof(items, i)
                self.assertTrue(merkle.verify_inclusion(items[i], proof, root, n, i), f"n={n} i={i}")
                self.assertTrue(merkle.verify_inclusion(items[i], proof, root, n))  # index-less search
            self.assertFalse(merkle.verify_inclusion(b"other", merkle.inclusion_proof(items, 0), root, n, 0))
        self.assertEqual(merkle.merkle_root([]), merkle.EMPTY_ROOT)
        with self.assertRaises(ValueError):
            merkle.inclusion_proof([b"a"], 1)


class TestTransactions(unittest.TestCase):
    def setUp(self):
        self.op, _ = new_keypair()
        self.a, _ = new_keypair()
        self.b, _ = new_keypair()
        self.op_hex = public_key(self.op).hex()
        self.a_hex = public_key(self.a).hex()
        self.b_hex = public_key(self.b).hex()

    def test_signed_envelope_and_network_binding(self):
        t = tx.sign_transaction(self.a, "transfer", self.b_hex, Amount.parse("5"), nonce=1,
                                fee=Amount.parse("0.01"), network="net-A", timestamp=7)
        self.assertTrue(t.verify("net-A"))
        self.assertFalse(t.verify("net-B"))                     # replay across networks impossible
        self.assertNotEqual(t.id, tx.sign_transaction(self.a, "transfer", self.b_hex, Amount.parse("5"), nonce=1,
                                                      fee=Amount.parse("0.01"), network="net-B", timestamp=7).id)
        bad = tx.Transaction(**{**t.__dict__, "amount": 6 * 10 ** 18})
        self.assertFalse(bad.verify("net-A"))
        bad2 = tx.Transaction(**{**t.__dict__, "network": "net-B"})
        self.assertFalse(bad2.verify("net-B"))                  # header changed -> signature invalid
        # round trip
        t2 = tx.Transaction.from_dict(json.loads(json.dumps(t.to_dict())))
        self.assertEqual(t2.id, t.id)
        self.assertTrue(t2.verify("net-A"))

    def test_state_transitions_nonce_atomicity_and_roots(self):
        net = "net-A"
        st = tx.AccountState(network=net, operator=self.op_hex)
        mint = tx.sign_transaction(self.op, "mint", self.a_hex, Amount.parse("100"), nonce=1, network=net)
        st.apply(mint)
        self.assertEqual(st.balance(self.a_hex), Amount.parse("100"))
        self.assertEqual(st.nonce(self.op_hex), 1)
        # wrong nonce (expected 1) -> rejected atomically
        bad = tx.sign_transaction(self.a, "transfer", self.b_hex, Amount.parse("10"), nonce=5, network=net)
        with self.assertRaises(tx.TxError):
            st.apply(bad)
        self.assertEqual(st.balance(self.a_hex), Amount.parse("100"))
        # insufficient balance -> no mutation
        big = tx.sign_transaction(self.a, "transfer", self.b_hex, Amount.parse("1000"), nonce=1, network=net)
        with self.assertRaises(tx.TxError):
            st.apply(big)
        self.assertEqual(st.nonce(self.a_hex), 0)
        # non-operator mint rejected
        fake_mint = tx.sign_transaction(self.a, "mint", self.a_hex, Amount.parse("1000"), nonce=1, network=net)
        with self.assertRaises(tx.TxError):
            st.apply(fake_mint)
        # valid transfer + fee
        ok = tx.sign_transaction(self.a, "transfer", self.b_hex, Amount.parse("10"), nonce=1,
                                 fee=Amount.parse("1"), network=net)
        st.apply(ok)
        self.assertEqual(st.balance(self.a_hex), Amount.parse("89"))
        self.assertEqual(st.balance(self.b_hex), Amount.parse("10"))
        self.assertEqual(st.balance(tx.FEE_ACCOUNT), Amount.parse("1"))
        # replay same tx -> nonce error
        with self.assertRaises(tx.TxError):
            st.apply(ok)
        # state root + inclusion proof
        root = st.state_root()
        proof, idx = st.account_proof(self.a_hex)
        self.assertTrue(st.verify_account(self.a_hex, proof, idx, root))
        self.assertFalse(st.verify_account(self.b_hex, proof, idx, root))
        self.assertNotEqual(root, tx.AccountState(network=net).state_root())
        # deterministic reconstruction from the ordered tx list
        st2 = tx.replay([mint, ok], network=net, operator=self.op_hex)
        self.assertEqual(st2.state_root(), root)
        # persistence round-trip
        st3 = tx.AccountState.from_dict(json.loads(json.dumps(st.to_dict())))
        self.assertEqual(st3.state_root(), root)
        self.assertEqual(st3.balance(self.a_hex), Amount.parse("89"))


class TestTypedMultigraphEdges(unittest.TestCase):
    def test_parallel_typed_edges_and_unbounded_degree(self):
        sk, _ = new_keypair()
        a, b = "node:a", "node:b"
        reg = edges.EdgeRegistry()
        e1 = edges.create_edge(sk, a, b, "canonical", timestamp=1)
        e2 = edges.create_edge(sk, a, b, "storage", label="blob", timestamp=1)
        e3 = edges.create_edge(sk, b, a, "nostr", timestamp=1)         # bidirectional allowed
        for e in (e1, e2, e3):
            self.assertTrue(e.verify())
            reg.add(e)
        self.assertEqual(len(reg.edges_between(a, b)), 3)             # parallel + bidirectional
        # no geometric degree limit: a hub with 30 typed pipelines to distinct targets
        hub_edges = [edges.create_edge(sk, "hub", f"leaf-{i}", edges.PIPELINES[i % len(edges.PIPELINES)]) for i in range(30)]
        for e in hub_edges:
            reg.add(e)
        self.assertEqual(reg.degree("hub"), 30)
        self.assertEqual(len(reg.neighbours("hub")), 30)
        self.assertEqual(len(reg.by_pipeline("canonical")), 1 + sum(1 for i in range(30) if i % len(edges.PIPELINES) == 0))
        with self.assertRaises(edges.EdgeError):
            edges.create_edge(sk, a, a, "canonical")                  # no self loops
        with self.assertRaises(edges.EdgeError):
            edges.create_edge(sk, a, b, "telepathy")                  # unknown pipeline
        bad = edges.EdgeRecord(**{**e1.__dict__, "pipeline": "storage"})
        self.assertFalse(bad.verify())
        with self.assertRaises(edges.EdgeError):
            reg.add(bad)

    def test_revocation_versioning_and_anchoring(self):
        sk, _ = new_keypair()
        reg = edges.EdgeRegistry()
        e1 = edges.create_edge(sk, "a", "b", "storage", label="x")
        reg.add(e1)
        e2 = edges.revoke_edge(sk, e1, status="revoked", timestamp=5)
        self.assertEqual(e2.version, 2)
        self.assertEqual(e2.previous, e1.id)
        self.assertEqual(e2.status, "revoked")
        reg.add(e2)
        self.assertEqual(reg.edges_between("a", "b"), [])            # revoked -> not active
        self.assertEqual(len(reg.records), 2)                         # history preserved
        with self.assertRaises(edges.EdgeError):
            reg.add(edges.create_edge(sk, "a", "b", "storage", label="x", version=5, previous=e1.id))
        # anchor + rebuild from ledger
        lg = Ledger()
        lsk, _ = new_keypair()
        lg.add(BlockNode.create(Coordinate(0, "genesis", "root"), secret=lsk))
        reg.add(edges.create_edge(sk, "a", "c", "ai"))
        node = reg.anchor(lg, lsk, timestamp=9)
        self.assertEqual(node.kind, "edge-batch")
        self.assertEqual(node.coordinate.y, "edges")
        rebuilt = edges.index_edges_from_ledger(lg)
        self.assertEqual(len(rebuilt.records), len(reg.records))
        self.assertEqual([e.id for e in rebuilt.active()], [e.id for e in reg.active()])


class TestRecursiveManifests(unittest.TestCase):
    def test_recursive_domains_versions_and_shared_components(self):
        sk, _ = new_keypair()
        lg = Ledger()
        lsk, _ = new_keypair()
        lg.add(BlockNode.create(Coordinate(0, "genesis", "root"), secret=lsk))
        lib_cid = hash_obj({"lib": "react-lite", "v": "1.0"})
        img_cid = hash_obj({"img": "logo"})
        # child manifest (a shared library / subsystem)
        lib = recursive.build_manifest(sk, "ui-lib", [{"path": "lib.js", "kind": "file", "content_cid": lib_cid}],
                                       version=1, timestamp=1)
        self.assertTrue(lib.verify())
        recursive.commit_manifest(lg, sk, lib, timestamp=1)
        # domain manifest referencing the child manifest (recursion) + own files
        site = recursive.build_manifest(sk, "shop.example", [
            {"path": "index.html", "kind": "file", "content_cid": hash_obj("html")},
            {"path": "assets/logo.png", "kind": "asset", "content_cid": img_cid},
            {"path": "libs/ui", "kind": "manifest", "content_cid": lib.id},
        ], version=1, timestamp=2)
        root_node = recursive.commit_manifest(lg, sk, site, timestamp=2)
        self.assertEqual(root_node.coordinate.y, "domain:shop.example")
        self.assertEqual(root_node.content_root, site.id)
        manifests = recursive.manifests_from_ledger(lg)
        self.assertEqual(len(manifests), 2)
        tree = recursive.resolve_tree(site, manifests)
        child = [c for c in tree["components"] if c["kind"] == "manifest"][0]
        self.assertEqual(child["manifest"]["name"], "ui-lib")
        self.assertEqual(child["manifest"]["components"][0]["content_cid"], lib_cid)
        # another site shares the same lib cid -> dedup detection
        site2 = recursive.build_manifest(sk, "blog.example", [
            {"path": "lib.js", "kind": "file", "content_cid": lib_cid}], version=1)
        shared = recursive.shared_components([lib, site, site2])
        self.assertEqual(shared.get(lib_cid), 2)
        # update: version 2 with parent = v1 id
        site_v2 = recursive.update_manifest(sk, site, [
            {"path": "index.html", "kind": "file", "content_cid": hash_obj("html-v2")},
            {"path": "libs/ui", "kind": "manifest", "content_cid": lib.id},
        ], timestamp=3)
        self.assertEqual(site_v2.version, 2)
        self.assertEqual(site_v2.parent, site.id)
        recursive.commit_manifest(lg, sk, site_v2, timestamp=3)
        self.assertEqual(len(lg.namespace("domain:shop.example")), 2)
        # tamper / wrong owner / cycle detection
        tampered = recursive.Manifest(**{**site.__dict__, "version": 9})
        self.assertFalse(tampered.verify())
        other, _ = new_keypair()
        with self.assertRaises(recursive.ManifestError):
            recursive.update_manifest(other, site, [{"path": "x", "kind": "file", "content_cid": hash_obj("x")}])
        # cyclic manifest references are rejected by resolve_tree
        loop_id = hash_obj("loop")
        loop = recursive.build_manifest(sk, "loop", [{"path": "self", "kind": "manifest", "content_cid": loop_id}])
        with self.assertRaises(recursive.ManifestError):
            recursive.resolve_tree(loop, {loop_id: loop})


    def test_manifest_rejects_malformed_typed_fields_and_duplicate_paths(self):
        sk, _ = new_keypair()
        comp = {"path": "index.html", "kind": "file", "content_cid": hash_obj("page")}
        for fields in ({"content_cid": "z" * 64}, {"path": " "}, {"kind": ""}, {"version": 1}):
            with self.subTest(fields=fields), self.assertRaises(recursive.ManifestError):
                recursive.build_manifest(sk, "domain", [{**comp, **fields}])
        for kw in ({"version": True}, {"version": 2}, {"parent": "a" * 64}, {"timestamp": -1}):
            with self.subTest(kw=kw), self.assertRaises(recursive.ManifestError):
                recursive.build_manifest(sk, "domain", [comp], **kw)
        with self.assertRaises(recursive.ManifestError):
            recursive.build_manifest(sk, "domain", [comp, comp])
        m = recursive.build_manifest(sk, "domain", [comp])
        for fields in ({"version": "1"}, {"domain": "other"}, {"id": "a" * 64}):
            with self.subTest(fields=fields), self.assertRaises(recursive.ManifestError):
                recursive.Manifest.from_dict({**m.to_dict(), **fields})

    def test_resolution_verifies_child_identity_signature_and_missing_state(self):
        sk, _ = new_keypair()
        child = recursive.build_manifest(sk, "child", [{"path": "a", "kind": "file", "content_cid": hash_obj("a")}])
        other = recursive.build_manifest(sk, "other", [{"path": "a", "kind": "file", "content_cid": hash_obj("b")}])
        root = recursive.build_manifest(sk, "root", [{"path": "sub", "kind": "manifest", "content_cid": child.id}])
        self.assertTrue(recursive.resolve_tree(root, {})["components"][0]["missing"])
        with self.assertRaisesRegex(recursive.ManifestError, "content id"):
            recursive.resolve_tree(root, {child.id: other})
        invalid = recursive.Manifest(**{**child.__dict__, "signature": "0" * 128})
        with self.assertRaisesRegex(recursive.ManifestError, "signature"):
            recursive.resolve_tree(root, {child.id: invalid})
        self.assertEqual(recursive.resolve_tree(root, {child.id: child})["components"][0]["manifest"]["id"], child.id)

    def test_resolution_bounds_total_shared_component_expansion(self):
        from unittest.mock import patch
        sk, _ = new_keypair()
        child = recursive.build_manifest(sk, "child", [{"path": "a", "kind": "file", "content_cid": hash_obj("a")}])
        root = recursive.build_manifest(sk, "root", [{"path": p, "kind": "manifest", "content_cid": child.id} for p in ("one", "two")])
        with patch.object(recursive, "MAX_RESOLVED_COMPONENTS", 3):
            with self.assertRaisesRegex(recursive.ManifestError, "component limit"):
                recursive.resolve_tree(root, {child.id: child})
        with patch.object(recursive, "MAX_RESOLVED_COMPONENTS", 4):
            self.assertEqual(len(recursive.resolve_tree(root, {child.id: child})["components"]), 2)

    def test_rebuild_continues_after_malformed_record_and_requires_exact_binding(self):
        sk, _ = new_keypair()
        other, _ = new_keypair()
        lg = Ledger()
        c = [{"path": "a", "kind": "file", "content_cid": hash_obj("a")}]
        good = recursive.build_manifest(sk, "good", c)
        m = recursive.build_manifest(sk, "orphan", c, version=2, parent=hash_obj("not committed"))
        def anchor(manifest, signer, **overrides):
            payload = overrides.pop("payload", manifest.to_dict())
            y = overrides.pop("y", f"domain:{manifest.name}")
            z = overrides.pop("z", f"root:v{manifest.version}")
            lg.add(BlockNode.create(Coordinate(lg.next_x(), y, z), kind="domain-root", content_root=manifest.id,
                                    payload={"manifest": payload}, secret=signer))
        anchor(good, sk, payload={**good.to_dict(), "version": "invalid"})
        anchor(good, other)
        anchor(good, sk, y="domain:wrong")
        anchor(m, sk)
        self.assertEqual(recursive.manifests_from_ledger(lg), {})
        recursive.commit_manifest(lg, sk, good)
        self.assertEqual(set(recursive.manifests_from_ledger(lg)), {good.id})
        rev = recursive.update_manifest(sk, good, c)
        recursive.commit_manifest(lg, sk, rev)
        self.assertEqual(set(recursive.manifests_from_ledger(lg)), {good.id, rev.id})
        with self.assertRaisesRegex(recursive.ManifestError, "committed previous version"):
            recursive.commit_manifest(lg, sk, m)


class TestForkChoice(unittest.TestCase):
    def test_head_selection_equivocation_and_finality(self):
        sk, _ = new_keypair()
        sk2, _ = new_keypair()
        lg = Ledger()
        g = BlockNode.create(Coordinate(0, "genesis", "root"), secret=sk)
        lg.add(g)
        a = BlockNode.create(Coordinate(1, "app", "a"), parents=(g.id,), secret=sk)
        lg.add(a)
        b = BlockNode.create(Coordinate(2, "app", "a"), parents=(a.id,), secret=sk)      # longer branch
        lg.add(b)
        c = BlockNode.create(Coordinate(1, "app", "b"), parents=(g.id,), secret=sk2)     # shorter branch
        lg.add(c)
        self.assertEqual(finality.canonical_head(lg), b.id)                              # height wins
        # equal height: stake weight decides
        d = BlockNode.create(Coordinate(2, "app", "b"), parents=(c.id,), secret=sk2)
        lg.add(d)
        head_default = finality.canonical_head(lg)
        self.assertIn(head_default, (b.id, d.id))
        # heavy stake on sk2's branch -> d wins
        head = finality.canonical_head(lg, {public_key(sk2).hex(): Amount.parse("100")})
        self.assertEqual(head, d.id)
        # finality depth: with depth 1 the head is not yet finalised, its parent is
        fin = finality.finalised_set(lg, d.id, 1)
        self.assertNotIn(d.id, fin)
        self.assertIn(c.id, fin)
        self.assertIn(g.id, fin)
        self.assertTrue(finality.is_finalised(lg, g.id, d.id, 2))
        self.assertFalse(finality.is_finalised(lg, d.id, d.id, 1))
        # equivocation: two distinct signed nodes, same (proposer, x, y, z)
        e1 = BlockNode.create(Coordinate(1, "app", "x"), parents=(g.id,), payload={"v": 1}, secret=sk)
        e2 = BlockNode.create(Coordinate(1, "app", "x"), parents=(g.id,), payload={"v": 2}, secret=sk)
        lg.add(e1)
        lg.add(e2)
        ev = finality.equivocation_evidence(lg)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["proposer"], public_key(sk).hex())
        self.assertEqual(set(ev[0]["ids"]), {e1.id, e2.id})


class TestP2PSync(unittest.TestCase):
    def test_three_node_authenticated_sync_and_partition_recovery(self):
        net = p2p.InMemoryNetwork()
        n1, n2, n3 = GenesisNode(), GenesisNode(), GenesisNode()
        s1 = p2p.P2PService("node-1", n1.ledger, n1.secret, net)
        s2 = p2p.P2PService("node-2", n2.ledger, n2.secret, net)
        s3 = p2p.P2PService("node-3", n3.ledger, n3.secret, net)
        # node-1 builds a ledger
        n1.bootstrap(timestamp=1)
        site = n1.register_site("Acme", domain="acme.test", timestamp=2)
        n1.publish_page(site.site_id, "/", "Home", "<h1>Acme</h1>", timestamp=3)
        n1.publish_page(site.site_id, "/about", "About", "<p>About</p>", timestamp=4)
        # announce -> everyone learns peer identities
        self.assertEqual(s1.announce(), 2)
        self.assertIn(n1.operator, s2.peers)
        self.assertIn(n1.operator, s3.peers)
        # node-2 syncs from node-1
        got = s2.sync_from(n1.operator)
        self.assertEqual(got, len(n1.ledger.nodes))
        self.assertEqual(set(n2.ledger.nodes), set(n1.ledger.nodes))
        self.assertTrue(n2.ledger.verify_integrity())
        self.assertEqual(n2.ledger.causal_order(), n1.ledger.causal_order())
        # sync is idempotent
        self.assertEqual(s2.sync_from(n1.operator), 0)
        # partition: cut node-3 from node-1, then heal and retry
        net.cut("node-3", "node-1")
        self.assertEqual(s3.sync_from(n1.operator), 0)
        self.assertGreater(net.dropped, 0)
        net.heal("node-3", "node-1")
        self.assertEqual(s3.sync_from(n1.operator), len(n1.ledger.nodes))
        self.assertEqual(set(n3.ledger.nodes), set(n1.ledger.nodes))
        # forged/tampered peer message is rejected
        bad = p2p.PeerMessage(**{**p2p.sign_message(n1.secret, "hello", {"node_id": "node-1"}).__dict__,
                                 "payload": {"node_id": "node-evil"}})
        self.assertFalse(bad.verify())
        before = s2.invalid_messages
        net.send("node-3", "node-2", bad)
        self.assertEqual(s2.invalid_messages, before + 1)
        # tampered node inside a valid envelope is rejected by the ledger, not applied
        forged_node = BlockNode.from_archive(json.loads(json.dumps(n1.ledger.nodes[n1.boot_node_id].archive())))
        d = forged_node.archive()
        d["payload"] = {"evil": True}
        d["id"] = hash_obj({"forged": "new-id"})   # new id so it is not deduped; must fail verification
        msg = p2p.sign_message(n3.secret, "nodes", {"nodes": [d]})
        rejected_before = s2.rejected_nodes
        net.send("node-3", "node-2", msg)
        self.assertEqual(s2.rejected_nodes, rejected_before + 1)
        self.assertEqual(set(n2.ledger.nodes), set(n1.ledger.nodes))
        # network accounting
        self.assertGreater(net.bytes_total, 0)
        self.assertGreaterEqual(net.messages_total, 6)


if __name__ == "__main__":
    unittest.main()
