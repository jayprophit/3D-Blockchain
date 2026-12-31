"""R7 tests: finality rules FIN-001/002/005/006/007, gateway CORS policy, token revocation, admin index rebuild."""
import json
import os
import sys
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from genesis3d import consensus_finality as cf, gateway as gw, identity, indexer, voting
from genesis3d.crypto import new_keypair, public_key
from genesis3d.graph import BlockNode, Coordinate, Ledger
from genesis3d.node import GenesisNode


class TestFinalityRulesV2(unittest.TestCase):
    def setUp(self):
        self.keys = [new_keypair()[0] for _ in range(4)]
        self.vset = voting.ValidatorSet({public_key(k).hex(): 1 for k in self.keys}, quorum_bps=6667)
        sk, _ = new_keypair()
        lg = Ledger()
        self.g = BlockNode.create(Coordinate(0, "genesis", "root"), secret=sk)
        lg.add(self.g)
        self.a = BlockNode.create(Coordinate(1, "app", "a"), parents=(self.g.id,), secret=sk)
        lg.add(self.a)
        self.b = BlockNode.create(Coordinate(2, "app", "a"), parents=(self.a.id,), secret=sk)
        lg.add(self.b)
        self.fork = BlockNode.create(Coordinate(2, "app", "b"), parents=(self.a.id,), secret=sk)  # competing at height 2
        lg.add(self.fork)
        self.a2 = BlockNode.create(Coordinate(1, "app", "z"), parents=(self.g.id,), secret=sk)   # rival at height 1
        lg.add(self.a2)
        self.ledger = lg

    def cert(self, block_id, height, view, signers=3):
        votes = [voting.sign_vote(k, block_id, height=height, view=view) for k in self.keys[:signers]]
        return voting.collect_certificate(self.vset, votes, block_id, height, view)

    def test_cross_view_conflict_and_rollback_and_ancestry(self):
        tr = cf.FinalityTracker(self.vset)
        self.assertEqual(tr.submit(self.cert(self.b.id, 2, 0), self.ledger), (True, "accepted"))
        # FIN-001: conflict in a DIFFERENT view at the same height is rejected
        ok, reason = tr.submit(self.cert(self.fork.id, 2, 1), self.ledger)
        self.assertFalse(ok)
        self.assertIn("another view", reason)
        self.assertEqual(tr.conflicts[-1]["kind"], "cross-view-conflict")
        # FIN-011: an ancestor certificate arriving late is accepted as evidence, not rollback
        ok, reason = tr.submit(self.cert(self.a.id, 1, 0), self.ledger)
        self.assertTrue(ok)
        self.assertEqual(reason, "late ancestor certificate accepted")
        self.assertIn(self.a.id, tr.late_ancestors)
        # a non-ancestor block at an already-certified height is a cross-view conflict
        ok, reason = tr.submit(self.cert(self.a2.id, 1, 1), self.ledger)
        self.assertFalse(ok)
        self.assertEqual(tr.conflicts[-1]["kind"], "cross-view-conflict")
        # monotonic finalised ids never shrink
        before = list(tr.finalised_ids)
        self.assertIn(self.a.id, before)
        tr.submit(self.cert(self.fork.id, 2, 1), self.ledger)
        self.assertEqual(tr.finalised_ids[:len(before)], before)

    def test_incompatible_ancestry_and_scope(self):
        tr = cf.FinalityTracker(self.vset)
        # certify a rival block at height 1 (a2), then a height-2 block that does NOT descend from it
        self.assertEqual(tr.submit(self.cert(self.a2.id, 1, 0), self.ledger), (True, "accepted"))
        ok, reason = tr.submit(self.cert(self.b.id, 2, 0), self.ledger)
        self.assertFalse(ok)
        self.assertIn("extend", reason)   # lower certified block is not an ancestor of the new one
        self.assertEqual(tr.conflicts[-1]["kind"], "incompatible-ancestry")
        # FIN-007: scope-specific tracker only accepts certificates for its namespace
        scoped = cf.FinalityTracker(self.vset, scope="nostr")
        ok, reason = scoped.submit(self.cert(self.b.id, 2, 0), self.ledger)
        self.assertFalse(ok)
        self.assertEqual(reason, "certificate scope does not match block namespace")
        self.assertEqual(scoped.conflicts[-1]["kind"], "scope-mismatch")
        # FIN-010: no caller-supplied scope override; only the tracker's configured scope is authority
        with self.assertRaises(TypeError):
            scoped.submit(self.cert(self.b.id, 2, 0), self.ledger, scope="app")  # type: ignore[call-arg]
        app_tracker = cf.FinalityTracker(self.vset, scope="app")
        self.assertEqual(app_tracker.submit(self.cert(self.b.id, 2, 0), self.ledger), (True, "accepted"))

    def test_persistence_of_certificates_and_conflicts(self):
        tr = cf.FinalityTracker(self.vset, scope="app")
        tr.submit(self.cert(self.b.id, 2, 0), self.ledger)
        tr.submit(self.cert(self.fork.id, 2, 1), self.ledger)
        restored = cf.FinalityTracker.from_dict(json.loads(json.dumps(tr.to_dict())))
        self.assertEqual(restored.scope, "app")
        self.assertEqual(restored.highest_certificate().block_id, self.b.id)
        self.assertEqual(len(restored.conflicts), 1)
        self.assertEqual(restored.conflicts[0]["kind"], "cross-view-conflict")
        self.assertEqual(restored.finalised_ids, tr.finalised_ids)
        # restored tracker still rejects a conflicting certificate
        self.assertFalse(restored.submit(self.cert(self.fork.id, 2, 2), self.ledger)[0])
        # verification survives round-trip
        self.assertTrue(restored.highest_certificate().verify(restored.vset))


class TestGatewaySecurityR7(unittest.TestCase):
    def setUp(self):
        self.node = GenesisNode()
        self.node.bootstrap(timestamp=1)
        self.ix = indexer.Indexer()
        self.ix.index_ledger(self.node.ledger)
        self.gw = gw.Gateway(self.node, self.ix, clock=lambda: 100.0)
        self.t_admin = identity.issue_capability(self.node.secret, self.node.operator, [gw.CAP_ADMIN],
                                                 not_before=0, expires=1000)
        self.gw.add_token(self.t_admin)

    def test_cors_default_policy_and_trusted_origins(self):
        srv = gw.GatewayServer(self.gw, "127.0.0.1", 0)     # default policy: loopback origins only
        port = srv.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urlopen(Request(base + "/v1/status", headers={"Origin": "http://127.0.0.1:3000"}), timeout=5) as r:
                self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "http://127.0.0.1:3000")
                self.assertEqual(r.headers.get("Vary"), "Origin")
            with urlopen(Request(base + "/v1/status", headers={"Origin": "https://evil.example"}), timeout=5) as r:
                self.assertIsNone(r.headers.get("Access-Control-Allow-Origin"))   # untrusted origin gets no CORS grant
            with urlopen(base + "/v1/status", timeout=5) as r:                    # no Origin: plain request works
                self.assertIsNone(r.headers.get("Access-Control-Allow-Origin"))
            req = Request(base + "/v1/transactions", method="OPTIONS", headers={"Origin": "https://evil.example"})
            with self.assertRaises(HTTPError) as cm:
                urlopen(req, timeout=5)
            self.assertEqual(cm.exception.code, 403)                              # preflight refused
        finally:
            srv.stop()
        # explicit trusted-origin list
        srv2 = gw.GatewayServer(self.gw, "127.0.0.1", 0, allowed_origins=["https://app.example"])
        port2 = srv2.start()
        try:
            base2 = f"http://127.0.0.1:{port2}"
            with urlopen(Request(base2 + "/v1/status", headers={"Origin": "https://app.example"}), timeout=5) as r:
                self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "https://app.example")
            with urlopen(Request(base2 + "/v1/status", headers={"Origin": "http://127.0.0.1:3000"}), timeout=5) as r:
                self.assertIsNone(r.headers.get("Access-Control-Allow-Origin"))
        finally:
            srv2.stop()

    def test_token_revocation_and_admin_index_rebuild(self):
        auth = {"Authorization": "Bearer " + self.t_admin.id}
        self.assertEqual(self.gw.handle("POST", "/v1/index/rebuild", {}, b"{}", auth)[0], 200)
        self.assertTrue(self.gw.revoke_token(self.t_admin.id))
        self.assertEqual(self.gw.handle("POST", "/v1/index/rebuild", {}, b"{}", auth)[0], 401)   # revoked
        self.assertFalse(self.gw.revoke_token(self.t_admin.id))
        t2 = identity.issue_capability(self.node.secret, self.node.operator, [gw.CAP_TX], not_before=0, expires=1000)
        self.gw.add_token(t2)
        self.assertEqual(self.gw.handle("POST", "/v1/index/rebuild", {}, b"{}", {"Authorization": "Bearer " + t2.id})[0], 403)
        # rebuild works and is audited
        t3 = identity.issue_capability(self.node.secret, self.node.operator, [gw.CAP_ADMIN], not_before=0, expires=1000)
        self.gw.add_token(t3)
        self.ix.conn.execute("DELETE FROM nodes")
        self.ix.conn.commit()
        self.assertFalse(self.ix.consistency(self.node.ledger))
        status, p = self.gw.handle("GET", "/v1/status")
        self.assertFalse(p["indexer_consistent"])
        status, p = self.gw.handle("POST", "/v1/index/rebuild", {}, b"{}", {"Authorization": "Bearer " + t3.id})
        self.assertEqual(status, 200)
        self.assertTrue(p["consistent"])
        self.assertEqual(p["rebuilt"], len(self.node.ledger.nodes))
        self.assertTrue(self.gw.audit[-1]["path"] == "/v1/index/rebuild" and self.gw.audit[-1]["actor"] == t3.id)
        status, p = self.gw.handle("GET", "/v1/status")
        self.assertTrue(p["indexer_consistent"])
        # no indexer attached -> 503
        bare = gw.Gateway(self.node, None, clock=lambda: 100.0)
        t4 = identity.issue_capability(self.node.secret, self.node.operator, [gw.CAP_ADMIN], not_before=0, expires=1000)
        bare.add_token(t4)
        self.assertEqual(bare.handle("POST", "/v1/index/rebuild", {}, b"{}", {"Authorization": "Bearer " + t4.id})[0], 503)


if __name__ == "__main__":
    unittest.main()
