"""R8 tests: FIN-011 late ancestor vs rollback, FIN-010 scope authority, FIN-012 restored-state validation; tamper-evident audit chain."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from genesis3d import consensus_finality as cf, gateway as gw, voting
from genesis3d.crypto import new_keypair, public_key
from genesis3d.graph import BlockNode, Coordinate, Ledger
from genesis3d.node import GenesisNode


class TestFinalityR8(unittest.TestCase):
    def setUp(self):
        self.keys = [new_keypair()[0] for _ in range(3)]
        self.vset = voting.ValidatorSet({public_key(k).hex(): 1 for k in self.keys}, quorum_bps=6667)
        sk, _ = new_keypair()
        lg = Ledger()
        self.g = BlockNode.create(Coordinate(0, "genesis", "root"), secret=sk); lg.add(self.g)
        self.a = BlockNode.create(Coordinate(1, "app", "a"), parents=(self.g.id,), secret=sk); lg.add(self.a)
        self.b = BlockNode.create(Coordinate(2, "app", "a"), parents=(self.a.id,), secret=sk); lg.add(self.b)
        self.sib = BlockNode.create(Coordinate(1, "app", "s"), parents=(self.g.id,), secret=sk); lg.add(self.sib)
        self.c = BlockNode.create(Coordinate(3, "app", "a"), parents=(self.b.id,), secret=sk); lg.add(self.c)
        self.ledger = lg

    def cert(self, block_id, height, view=0):
        votes = [voting.sign_vote(k, block_id, height=height, view=view) for k in self.keys]
        return voting.collect_certificate(self.vset, votes, block_id, height, view)

    def test_late_ancestor_persisted_and_validated_against_ledger(self):
        tr = cf.FinalityTracker(self.vset)
        tr.submit(self.cert(self.b.id, 2), self.ledger)
        # ancestor certificate arrives late: accepted as evidence, no conflict, head unchanged
        self.assertEqual(tr.submit(self.cert(self.a.id, 1), self.ledger), (True, "late ancestor certificate accepted"))
        self.assertEqual(tr.highest_certificate().block_id, self.b.id)
        self.assertEqual(tr.conflicts, [])
        self.assertEqual(len(tr.certificates), 2)
        ok, problems = tr.validate(self.ledger)
        self.assertTrue(ok); self.assertEqual(problems, [])
        # FIN-012: restored state is validated against the authoritative ledger
        restored = cf.FinalityTracker.from_dict(json.loads(json.dumps(tr.to_dict())))
        self.assertEqual(restored.late_ancestors, tr.late_ancestors)
        self.assertTrue(restored.validate(self.ledger)[0])
        # ledger that is missing a certified block flags a problem
        lg2 = Ledger()
        lg2.add(self.g)
        ok2, problems2 = restored.validate(lg2)
        self.assertFalse(ok2); self.assertTrue(any("missing from ledger" in p for p in problems2))
        # FIN-005: on an uncertified lower height, a non-ancestor block is a rollback rejection
        tr2 = cf.FinalityTracker(self.vset)
        tr2.submit(self.cert(self.c.id, 3), self.ledger)          # head certified at height 3
        ok3, reason = tr2.submit(self.cert(self.sib.id, 1), self.ledger)   # height 1 uncertified, not an ancestor
        self.assertFalse(ok3)
        self.assertEqual(reason, "certificate below highest certified height rejected")
        self.assertEqual(tr2.conflicts[-1]["kind"], "rollback")
        # a late ancestor at height 1 on the same branch is accepted instead
        ok4, reason4 = tr2.submit(self.cert(self.a.id, 1), self.ledger)
        self.assertTrue(ok4); self.assertEqual(reason4, "late ancestor certificate accepted")


class TestAuditChainR8(unittest.TestCase):
    def test_tamper_evident_audit_chain(self):
        node = GenesisNode(); node.bootstrap(timestamp=1)
        g = gw.Gateway(node, None, clock=lambda: 100.0)
        for _ in range(3):
            g.handle("GET", "/v1/status")
        g.handle("GET", "/v1/unknown")
        ok, msg = g.verify_audit()
        self.assertTrue(ok, msg)
        self.assertEqual(g.audit[0]["prev"], "0" * 64)
        self.assertEqual(g.audit[1]["prev"], g.audit[0]["hash"])
        # altering an entry breaks the chain
        g.audit[1]["path"] = "/v1/forged"
        ok2, msg2 = g.verify_audit()
        self.assertFalse(ok2); self.assertIn("hash mismatch", msg2)
        # deleting an entry breaks the prev link
        g2 = gw.Gateway(node, None, clock=lambda: 100.0)
        for _ in range(3):
            g2.handle("GET", "/v1/state-root")
        del g2.audit[1]
        ok3, msg3 = g2.verify_audit()
        self.assertFalse(ok3); self.assertIn("broken prev link", msg3)


if __name__ == "__main__":
    unittest.main()
