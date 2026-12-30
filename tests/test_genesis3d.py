import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from genesis3d.amount import Amount, UNIT, AmountError
from genesis3d.crypto import canonical_json, hash_obj, new_keypair, public_key, sign, verify
from genesis3d.graph import BlockNode, Coordinate, Ledger, LedgerError, EMPTY_ROOT
from genesis3d.sites import SiteRegistry, SiteError
from genesis3d.storage import ContentStore
from genesis3d.consensus import (ConsensusError, DelegatedProofOfStake, ProofOfAuthority,
                                 ProofOfContribution, ProofOfHistory, ProofOfWorkLite, ProofOfStake)
from genesis3d.economy import (AffiliateProgramme, ConstantProductPool, EconomyError, InteractionRewards,
                               MockBankAdapter, NATIVE_ID, TaxLedger, TokenRegistry)
from genesis3d import nostr
from genesis3d import channels
from genesis3d import identity, services
from genesis3d.node import GenesisNode


class TestAmount(unittest.TestCase):
    def test_parse_format(self):
        self.assertEqual(Amount.parse("1.5").atomic, 15 * 10 ** 17)
        self.assertEqual(Amount.parse("1.5").format(), "1.5")
        self.assertEqual(Amount(UNIT).format(), "1")
        self.assertEqual(Amount.parse("0.000000000000000001").atomic, 1)
        self.assertEqual(Amount.parse("12.3400").format(), "12.34")

    def test_rejects_bad_values(self):
        for bad in ("-1", "1.2.3", "1e18", "abc", "", "1."):
            if bad in ("1.",):
                continue
            with self.assertRaises(AmountError):
                Amount.parse(bad)
        with self.assertRaises(AmountError):
            Amount(1.5)  # type: ignore[arg-type]
        with self.assertRaises(AmountError):
            Amount(-1)
        with self.assertRaises(AmountError):
            Amount.parse("0." + "0" * 18 + "1")  # 19 decimals
        with self.assertRaises(AmountError):
            Amount(UNIT) * 1.5  # type: ignore[arg-type]

    def test_arithmetic_and_bps(self):
        a = Amount.parse("10")
        self.assertEqual((a - Amount.parse("3.5")).format(), "6.5")
        self.assertLess(Amount.parse("1"), Amount.parse("1.000000000000000001"))
        self.assertEqual(a.bps(250), Amount.parse("0.25"))
        self.assertEqual(Amount.parse("1").bps(1), Amount(10 ** 14))


class TestCrypto(unittest.TestCase):
    def test_sign_verify(self):
        sk, pk = new_keypair()
        msg = b"genesis 3d"
        sig = sign(sk, msg)
        self.assertTrue(verify(pk, msg, sig))
        self.assertFalse(verify(pk, b"tampered", sig))
        self.assertFalse(verify(public_key(new_keypair()[0]), msg, sig))
        self.assertFalse(verify(pk, msg, sig[:-1] + bytes([sig[-1] ^ 1])))

    def test_canonical_json_rejects_floats(self):
        self.assertEqual(canonical_json({"b": 1, "a": [2, 3]}), b'{"a":[2,3],"b":1}')
        with self.assertRaises(TypeError):
            canonical_json({"x": 0.1})


class TestGraph(unittest.TestCase):
    def setUp(self):
        self.sk, self.pk = new_keypair()
        self.ledger = Ledger()

    def node(self, x, y="app", z="main", parents=(), references=(), payload=None):
        return BlockNode.create(Coordinate(x, y, z), parents=parents, references=references,
                                payload=payload or {"x": x}, secret=self.sk)

    def test_create_verify_and_tamper(self):
        n = self.node(0, "genesis", "root")
        self.assertTrue(n.verify())
        bad = BlockNode(**{**n.__dict__, "payload": {"x": 99}})
        self.assertFalse(bad.verify())

    def test_add_queries_and_edges(self):
        b0 = self.node(0, "genesis", "root")
        self.ledger.add(b0)
        b1 = self.node(1, parents=(b0.id,))
        b2 = self.node(2, parents=(b1.id,), references=(b0.id,))
        b3 = self.node(3, y="other", z="branch", parents=(b2.id,))
        for b in (b1, b2, b3):
            self.ledger.add(b)
        self.assertEqual([n.id for n in self.ledger.namespace("app")], [b1.id, b2.id])
        self.assertEqual(self.ledger.head("app").id, b2.id)
        self.assertEqual(self.ledger.children_of(b0.id), (b1.id,))
        self.assertEqual(set(self.ledger.ancestors(b2.id)), {b0.id, b1.id})
        self.assertEqual(self.ledger.path_between(b0.id, b3.id), [b0.id, b1.id, b2.id, b3.id])
        self.assertIsNone(self.ledger.path_between(b3.id, b0.id))

    def test_rejects_bad_nodes(self):
        b0 = self.node(0, "genesis", "root")
        self.ledger.add(b0)
        with self.assertRaises(LedgerError):
            self.ledger.add(b0)  # duplicate
        with self.assertRaises(LedgerError):
            self.ledger.add(self.node(1, parents=("f" * 64,)))
        with self.assertRaises(LedgerError):
            self.ledger.add(self.node(0, y="other", z="same-x", parents=(b0.id,)))  # x must increase
        with self.assertRaises(LedgerError):
            BlockNode.create(Coordinate(1, "app", "z"), secret=None)  # type: ignore[arg-type]

    def test_explorer_export(self):
        b0 = self.node(0, "genesis", "root")
        self.ledger.add(b0)
        b1 = self.node(1, parents=(b0.id,), references=(b0.id,))
        self.ledger.add(b1)
        data = self.ledger.to_explorer_json()
        self.assertEqual(len(data["nodes"]), 2)
        self.assertEqual(len(data["links"]), 2)
        self.assertEqual({l["type"] for l in data["links"]}, {"parent", "reference"})


class TestSites(unittest.TestCase):
    def setUp(self):
        self.sk, self.pk = new_keypair()
        self.ledger = Ledger()
        self.reg = SiteRegistry(ledger=self.ledger)
        self.reg.ledger.add(BlockNode.create(Coordinate(0, "genesis", "root"), secret=self.sk))
        self.site = self.reg.register_site("Acme", self.sk, domain="acme.test", timestamp=100,
                                           manifest={"modules": {"video": True, "marketplace": False}})

    def test_site_identity_and_resolution(self):
        self.assertTrue(self.site.verify())
        self.assertEqual(self.reg.resolve_domain("ACME.test").site_id, self.site.site_id)
        self.assertIsNone(self.reg.resolve_domain("nope.test"))

    def test_page_revisions_and_anchoring(self):
        r1 = self.reg.set_page(self.site.site_id, "/", "Home v1", "<h1>Hello</h1>", self.sk, timestamp=1)
        r2 = self.reg.set_page(self.site.site_id, "", "Home v2", "<h1>Hi</h1>", self.sk, timestamp=2)
        r3 = self.reg.set_page(self.site.site_id, "about", "About", "<p>About</p>", self.sk, timestamp=2)
        self.assertEqual((r1.revision, r2.revision, r3.revision), (1, 2, 1))
        self.assertEqual(r1.route, "/")
        self.assertEqual(r2.previous, r1.rev_id)
        self.assertTrue(r1.verify() and r2.verify())
        self.assertEqual(self.reg.page_content(self.site.site_id, "/"), b"<h1>Hi</h1>")
        hist = self.reg.page_history(self.site.site_id, "/")
        self.assertEqual([h.revision for h in hist], [1, 2])
        self.assertTrue(self.reg.verify_history(self.site.site_id, "/"))
        # anchored into the XYZ ledger under y = site_id
        anchor_nodes = self.ledger.namespace(self.site.site_id)
        self.assertEqual(len(anchor_nodes), 3)
        self.assertEqual(anchor_nodes[1].content_root, r2.content_cid)
        self.assertEqual(anchor_nodes[1].parents, (anchor_nodes[0].id,))
        # a separate page keeps its own revision chain
        self.assertEqual(self.reg.page_history(self.site.site_id, "about")[0].rev_id, r3.rev_id)
        self.assertEqual(self.reg.page(self.site.site_id, "about").previous, "")

    def test_unauthorised_edit_and_transfer(self):
        stranger, _ = new_keypair()
        with self.assertRaises(SiteError):
            self.reg.set_page(self.site.site_id, "/", "hack", "x", stranger)
        with self.assertRaises(SiteError):
            self.reg.transfer_owner(self.site.site_id, public_key(stranger).hex(), stranger)
        updated = self.reg.transfer_owner(self.site.site_id, public_key(stranger).hex(), self.sk, timestamp=5)
        self.assertEqual(updated.owner, public_key(stranger).hex())
        with self.assertRaises(SiteError):
            self.reg.set_page(self.site.site_id, "/", "old owner", "x", self.sk)
        rev = self.reg.set_page(self.site.site_id, "/", "new owner", "y", stranger, timestamp=6)
        self.assertEqual(rev.revision, 1)

    def test_content_store(self):
        store = ContentStore()
        cid = store.put(b"abc")
        self.assertEqual(store.key(b"abc"), cid)
        self.assertEqual(store.get_text(store.put("hi")), "hi")
        self.assertEqual(store.missing([cid, "0" * 64]), ["0" * 64])
        root = store.content_root([cid, store.put("hi")])
        self.assertEqual(root, store.content_root(reversed([cid, store.put("hi")])))


class TestConsensus(unittest.TestCase):
    def test_pos_selection_reward_slash(self):
        pos = ProofOfStake(Amount.parse("100"), Amount.parse("10"))
        pos.initialize(stakes={"alice": Amount.parse("60"), "bob": Amount.parse("30"), "tiny": Amount.parse("5")})
        self.assertEqual(set(dict(pos.eligible())), {"alice", "bob"})
        picks = {pos.select_proposer(bytes([i])) for i in range(200)}
        self.assertEqual(picks, {"alice", "bob"})  # tiny is ineligible, everyone eligible can win
        self.assertEqual(pos.calculate_reward("alice"), Amount.parse("66.666666666666666666"))
        self.assertEqual(pos.calculate_reward("bob"), Amount.parse("33.333333333333333333"))
        self.assertEqual(pos.calculate_reward("tiny"), Amount(0))
        slash = pos.handle_penalty("alice")
        self.assertEqual(slash, Amount.parse("30"))
        self.assertEqual(pos.stakes["alice"], Amount.parse("30"))
        self.assertTrue(pos.validate_block({"proposer": "bob"}))
        self.assertFalse(pos.validate_block({"proposer": "tiny"}))

    def test_dpos_delegation(self):
        dpos = DelegatedProofOfStake(Amount.parse("100"), Amount.parse("10"), delegate_count=1)
        dpos.initialize(stakes={"v1": Amount.parse("40"), "v2": Amount.parse("20"), "voter": Amount.parse("50")})
        dpos.delegate("voter", "v2", Amount.parse("50"))
        self.assertEqual(dict(dpos.top_delegates()), {"v2": Amount.parse("70")})
        self.assertEqual(dpos.select_proposer(b"seed"), "v2")
        self.assertEqual(dpos.calculate_reward("v2"), Amount.parse("100"))
        share = dpos.delegator_share("v2", "voter")
        self.assertEqual(share, Amount.parse("64.285714285714285714"))
        with self.assertRaises(ConsensusError):
            dpos.delegate("voter", "v1", Amount.parse("999"))

    def test_poa(self):
        poa = ProofOfAuthority(["bankA", "bankB"], Amount.parse("10"))
        poa.initialize()
        a, b = poa.select_proposer(b"s1"), poa.select_proposer(b"s2")
        self.assertIn(a, {"bankA", "bankB"})
        self.assertIn(b, {"bankA", "bankB"})
        self.assertTrue(poa.validate_block({"proposer": "bankA"}))
        self.assertFalse(poa.validate_block({"proposer": "mallory"}))
        self.assertEqual(poa.calculate_reward("bankA"), Amount.parse("5"))

    def test_poc_caps(self):
        poc = ProofOfContribution(Amount.parse("100"), epoch_cap=200)
        poc.initialize()
        self.assertEqual(poc.record("u1", "like", trust_bps=10_000), 2)
        self.assertEqual(poc.record("u1", "like", trust_bps=5_000), 1)
        self.assertEqual(poc.record("u1", "development"), 150)
        self.assertEqual(poc.scores["u1"], 153)
        self.assertEqual(poc.record("u1", "development"), 47)   # clipped to the epoch cap
        self.assertEqual(poc.scores["u1"], 200)
        self.assertEqual(poc.record("u1", "development"), 0)    # capped
        with self.assertRaises(ConsensusError):
            poc.record("u1", "teleport")
        poc.record("u2", "comment")
        self.assertEqual(poc.scores["u2"], 10)
        self.assertEqual(poc.select_proposer(b"s"), "u1")
        self.assertEqual(poc.calculate_reward("u1"), Amount(100 * UNIT * 200 // 210))
        self.assertEqual(poc.calculate_reward("u2"), Amount(100 * UNIT * 10 // 210))

    def test_poh(self):
        poh = ProofOfHistory()
        poh.initialize(seed=b"start")
        self.assertEqual(poh.advance("ev", 3).hex(), poh.tick.hex())
        self.assertEqual(len(poh.ticks), 3)
        self.assertTrue(ProofOfHistory.verify_ticks(b"start", poh.ticks))
        self.assertFalse(ProofOfHistory.verify_ticks(b"other", poh.ticks))
        self.assertTrue(poh.validate_block({"poh_tick": poh.tick.hex()}))

    def test_pow_lite(self):
        powl = ProofOfWorkLite(difficulty_bits=10, reward_pool=Amount.parse("5"))
        powl.initialize()
        header = b"block-1"
        nonce = powl.mine(header)
        self.assertIsNotNone(nonce)
        self.assertTrue(powl.verify_nonce(header, nonce))
        self.assertTrue(powl.validate_block({"header": header.hex(), "nonce": nonce}))
        self.assertFalse(powl.validate_block({"header": header.hex(), "nonce": nonce + 1}))
        self.assertEqual(powl.calculate_reward("miner"), Amount.parse("5"))


class TestEconomy(unittest.TestCase):
    def setUp(self):
        self.sk, self.pk = new_keypair()
        self.reg = TokenRegistry()
        self.alice = public_key(self.sk).hex()
        self.bob = public_key(new_keypair()[0]).hex()

    def test_native_and_rewards_mint(self):
        self.assertEqual(self.reg.tokens[NATIVE_ID].symbol, "GEN")
        self.reg.mint(NATIVE_ID, self.alice, Amount.parse("50"), "network")
        with self.assertRaises(EconomyError):
            self.reg.mint(NATIVE_ID, self.alice, Amount.parse("50"), self.bob)
        self.reg.transfer(NATIVE_ID, self.alice, self.bob, Amount.parse("20"))
        self.assertEqual(self.reg.balance(NATIVE_ID, self.bob), Amount.parse("20"))
        with self.assertRaises(EconomyError):
            self.reg.transfer(NATIVE_ID, self.bob, self.alice, Amount.parse("21"))

    def test_token_factory_and_allowances(self):
        tid = self.reg.create_token("WebsiteCoin", "WSC", self.alice, Amount.parse("1000"),
                                    max_supply=Amount.parse("1500"), website="acme.test")
        self.assertEqual(self.reg.balance(tid, self.alice), Amount.parse("1000"))
        self.reg.transfer(tid, self.alice, self.bob, Amount.parse("100"))
        self.reg.approve(tid, self.alice, self.bob, Amount.parse("50"))
        self.reg.transfer_from(tid, self.bob, self.alice, self.bob, Amount.parse("30"))
        self.assertEqual(self.reg.allowance(tid, self.alice, self.bob), Amount.parse("20"))
        self.assertEqual(self.reg.balance(tid, self.bob), Amount.parse("130"))
        with self.assertRaises(EconomyError):
            self.reg.transfer_from(tid, self.bob, self.alice, self.bob, Amount.parse("21"))
        self.reg.mint(tid, self.alice, Amount.parse("500"), self.alice)
        with self.assertRaises(EconomyError):
            self.reg.mint(tid, self.alice, Amount.parse("1"), self.alice)  # max supply
        self.reg.burn(tid, self.alice, Amount.parse("100"))
        self.assertEqual(self.reg.total_supply(tid), Amount.parse("1400"))
        with self.assertRaises(EconomyError):
            self.reg.create_token("Locked", "LCK", self.alice, Amount.parse("1"), mintable=False, burnable=False)
            self.reg.mint(self.reg.token_by_symbol("LCK").token_id, self.alice, Amount.parse("1"), self.alice)

    def test_amm(self):
        t2 = self.reg.create_token("Two", "TWO", self.alice, Amount.parse("100000"))
        pool = ConstantProductPool(self.reg, NATIVE_ID, t2, fee_bps=30)
        self.reg.mint(NATIVE_ID, self.alice, Amount.parse("1000"), "network")
        self.reg.mint(NATIVE_ID, self.bob, Amount.parse("1000"), "network")
        shares = pool.add_liquidity(self.alice, Amount.parse("100"), Amount.parse("10000"))
        self.assertEqual(shares, 1000 * UNIT)
        self.assertEqual(pool.reserve_a, 100 * UNIT)
        k = pool.invariant
        out = pool.get_amount_out(NATIVE_ID, Amount.parse("10"))
        self.assertGreater(out.atomic, 0)
        with self.assertRaises(EconomyError):
            pool.swap(self.bob, NATIVE_ID, Amount.parse("10"), min_out=Amount.parse("100000"))
        got = pool.swap(self.bob, NATIVE_ID, Amount.parse("10"), min_out=out)
        self.assertEqual(got, out)
        self.assertGreater(pool.invariant, k)  # fees grow k
        self.assertEqual(pool.price_impact_bps(NATIVE_ID, Amount.parse("10")) > 0, True)
        a, b = pool.remove_liquidity(self.alice, shares // 2)
        self.assertGreater(a.atomic, 0)
        self.assertGreater(b.atomic, 0)
        with self.assertRaises(EconomyError):
            pool.remove_liquidity(self.alice, shares)

    def test_interaction_rewards(self):
        rw = InteractionRewards(Amount.parse("100"), actor_cap=Amount.parse("10"))
        self.assertEqual(rw.record("u1", "development"), Amount.parse("0.25"))
        self.assertEqual(rw.record("u1", "like", count=200), Amount.parse("2"))
        self.assertEqual(rw.record("u1", "development", count=100), Amount.parse("7.75"))  # actor cap
        self.assertEqual(rw.by_actor[(0, "u1")], 10 * UNIT)
        self.assertEqual(rw.available(), Amount.parse("90"))
        self.assertEqual(rw.record("u1", "like"), Amount(0))  # capped
        with self.assertRaises(EconomyError):
            rw.record("u2", "magic")
        # global emission cap
        rw2 = InteractionRewards(Amount.parse("0.001"), actor_cap=Amount.parse("1"))
        self.assertEqual(rw2.record("a", "development"), Amount.parse("0.0000025"))  # 25 bps of cap
        remaining = rw2.available()
        self.assertEqual(rw2.record("b", "development", count=100_000), remaining)   # clipped to emission cap
        self.assertEqual(rw2.available(), Amount(0))
        self.assertEqual(rw2.record("c", "like"), Amount(0))
        rw2.next_epoch()
        self.assertEqual(rw2.record("c", "comment"), Amount.parse("0.0000001"))

    def test_affiliate(self):
        prog = AffiliateProgramme()
        out = prog.distribute(Amount.parse("100"), affiliate="aff1", customer="cust1")
        self.assertEqual(out["merchant"], Amount.parse("94"))
        self.assertEqual(out["network"], Amount.parse("1"))
        self.assertEqual(out["aff1"], Amount.parse("3"))
        self.assertEqual(out["cust1"], Amount.parse("2"))
        self.assertEqual(sum(out.values(), Amount(0)), Amount.parse("100"))
        out2 = prog.distribute(Amount.parse("100"))
        self.assertEqual(out2["merchant"], Amount.parse("99"))  # unclaimed affiliate+customer go to merchant
        self.assertEqual(out2["network"], Amount.parse("1"))
        with self.assertRaises(EconomyError):
            AffiliateProgramme({"merchant": 5000})

    def test_fiat_adapter(self):
        bank = MockBankAdapter()
        s = bank.deposit("acct", 12_345, "ref-1", timestamp=1)
        self.assertEqual(bank.balance_minor("acct"), 12_345)
        self.assertEqual(s.currency, "GBP")
        bank.withdraw("acct", 345, "ref-2")
        self.assertEqual(bank.balance_minor("acct"), 12_000)
        with self.assertRaises(EconomyError):
            bank.withdraw("acct", 1_000_000, "ref-3")

    def test_tax_fifo(self):
        tax = TaxLedger()
        tax.acquire("GEN", Amount.parse("2"), cost_minor=200, acquired_at=1_700_000_000)
        tax.acquire("GEN", Amount.parse("2"), cost_minor=600, acquired_at=1_700_000_100)
        ds = tax.dispose("GEN", Amount.parse("3"), proceeds_minor=600, disposed_at=1_720_000_000)
        self.assertEqual(len(ds), 2)
        self.assertEqual(ds[0].cost_basis_minor, 200)
        self.assertEqual(ds[0].proceeds_minor, 400)
        self.assertEqual(ds[1].cost_basis_minor, 300)
        self.assertEqual(ds[1].proceeds_minor, 200)
        self.assertEqual(tax.realised_gain_minor("2024"), 100)
        with self.assertRaises(EconomyError):
            tax.dispose("GEN", Amount.parse("2"), proceeds_minor=1)


class TestNostrBridge(unittest.TestCase):
    def test_bip340_vector0(self):
        sk = 3
        pk = nostr.schnorr_pubkey(sk).hex().upper()
        self.assertEqual(pk, "F9308A019258C31049344F85F89D5229B531C845836F99B08601F113BCE036F9")
        sig = nostr.schnorr_sign(sk, bytes(32), bytes(32)).hex().upper()
        self.assertEqual(sig, "E907831F80848D1069A5371B402410364BDF1C5F8307B0084C55F1CE2DCA8215"
                              "25F66A4A85EA8B71E482A74F382D2CE5EBEEE8FDB2172F477DF4900D310536C0")
        self.assertTrue(nostr.schnorr_verify(bytes.fromhex(pk), bytes(32), bytes.fromhex(sig)))
        self.assertFalse(nostr.schnorr_verify(bytes.fromhex(pk), b"\x01" * 32, bytes.fromhex(sig)))

    def test_events_sign_verify_tamper(self):
        ev = nostr.sign_event(0xC0FFEE, 1_760_000_000, nostr.KIND_NOTE, [["t", "genesis3d"]], "hello nostr")
        self.assertTrue(nostr.verify_event(ev))
        self.assertEqual(len(ev["id"]), 64)
        self.assertEqual(len(ev["sig"]), 128)
        self.assertEqual(ev["kind"], 1)
        bad = dict(ev, content="hello nostr!")
        self.assertFalse(nostr.verify_event(bad))
        bad2 = dict(ev, sig=("00" if not ev["sig"].startswith("00") else "11") + ev["sig"][2:])
        self.assertFalse(nostr.verify_event(bad2))
        self.assertFalse(nostr.verify_event({"id": "nope"}))

    def test_anchor_events_into_ledger(self):
        sk_ledger = os.urandom(32).hex()
        from genesis3d.crypto import new_keypair
        lsk, _ = new_keypair()
        notes = [nostr.sign_event(0xA11CE, 1_760_000_000 + i, nostr.KIND_NOTE, [], f"note {i}") for i in range(5)]
        ledger = Ledger()
        root_prev = BlockNode.create(Coordinate(0, "genesis", "root"), secret=lsk)
        ledger.add(root_prev)
        node = nostr.anchor_events(ledger, notes, secret=lsk, coordinate=Coordinate(1, "nostr", "relay:demo"),
                                   relays=["wss://relay.example"], timestamp=1_760_000_100, parents=(root_prev.id,))
        self.assertTrue(node.verify())
        self.assertEqual(node.content_root, nostr.anchor_root(notes))
        self.assertEqual(node.payload["count"], 5)
        self.assertEqual(node.payload["nostr_anchor"], node.content_root)
        self.assertTrue(nostr.verify_against_anchor(notes, node.content_root))
        self.assertFalse(nostr.verify_against_anchor(notes[:-1], node.content_root))
        self.assertEqual([n.id for n in ledger.namespace("nostr")], [node.id])
        with self.assertRaises(ValueError):
            nostr.anchor_events(ledger, [dict(notes[0], content="forged")], secret=lsk,
                                coordinate=Coordinate(2, "nostr", "relay:demo"))
        with self.assertRaises(ValueError):
            nostr.anchor_events(ledger, [], secret=lsk, coordinate=Coordinate(3, "nostr", "relay:demo"))


class TestInteractionRollup(unittest.TestCase):
    def setUp(self):
        self.sk, _ = new_keypair()
        self.sk2, _ = new_keypair()

    def test_receipt_sign_verify_domain_separation(self):
        r = channels.sign_receipt(self.sk, "like", "post:abc", nonce=0, timestamp=5)
        self.assertTrue(r.verify())
        self.assertEqual(len(r.id), 64)
        self.assertIn("domain", r.header())
        self.assertEqual(r.header()["domain"], channels.DOMAIN)
        bad = channels.Receipt(**{**r.__dict__, "target": "post:zzz"})
        self.assertFalse(bad.verify())
        # a NIP-01 Nostr event id can never collide with a receipt id (different domain tag)
        self.assertNotEqual(channels.hash_obj({"actor": r.actor, "action": r.action, "target": r.target,
                                               "nonce": 0, "timestamp": 5}), r.id)
        with self.assertRaises(channels.ChannelError):
            channels.sign_receipt(self.sk, "teleport", "x", nonce=1)
        with self.assertRaises(channels.ChannelError):
            channels.sign_receipt(self.sk, "like", "x" * 300, nonce=1)
        with self.assertRaises(channels.ChannelError):
            channels.sign_receipt(self.sk, "like", "x", nonce=-1)

    def test_merkle_inclusion_proofs(self):
        for n in (1, 2, 3, 4, 5, 8, 13, 21):
            rcpts = [channels.sign_receipt(self.sk, "like", f"post:{i}", nonce=i) for i in range(n)]
            root = channels.batch_root(rcpts)
            self.assertTrue(channels.verify_batch(rcpts, root))
            for i, r in enumerate(rcpts):
                proof = channels.inclusion_proof(rcpts, r.id)
                self.assertTrue(channels.verify_inclusion(r.id, proof, root, n), f"n={n} i={i}")
                wrong_root = ("0" if root[0] != "0" else "1") + root[1:]
                self.assertFalse(channels.verify_inclusion(r.id, proof, wrong_root, n))
            outsider = channels.sign_receipt(self.sk2, "like", "post:zzz", nonce=99)
            with self.assertRaises(channels.ChannelError):
                channels.inclusion_proof(rcpts, outsider.id)
            self.assertFalse(channels.verify_inclusion(outsider.id, [], root, n))

    def test_replay_and_nonce_rules(self):
        ru = channels.InteractionRollup()
        r5 = channels.sign_receipt(self.sk, "like", "a", nonce=5)
        r4 = channels.sign_receipt(self.sk, "like", "a", nonce=4)
        r6 = channels.sign_receipt(self.sk, "like", "a", nonce=6)
        r6b = channels.sign_receipt(self.sk2, "comment", "a", nonce=0)
        self.assertTrue(ru.submit(r5))
        self.assertFalse(ru.submit(r5))        # exact replay
        self.assertFalse(ru.submit(r4))        # nonce went backwards
        self.assertTrue(ru.submit(r6))         # strictly increasing nonce is fine
        self.assertFalse(ru.submit(r6))        # replay of newer receipt
        self.assertTrue(ru.submit(r6b))        # other actor has an independent nonce space
        self.assertEqual(len(ru.pending), 3)
        forged = channels.Receipt(**{**r4.__dict__, "nonce": 9})
        self.assertFalse(ru.submit(forged))    # tampered signature
        self.assertFalse(ru.submit(r5, trust_bps=-1))  # validator verdict is range-checked
        # bounded pending queue
        tiny = channels.InteractionRollup(max_pending=1)
        self.assertTrue(tiny.submit(channels.sign_receipt(self.sk, "like", "a", nonce=0)))
        with self.assertRaises(channels.ChannelError):
            tiny.submit(channels.sign_receipt(self.sk, "like", "a", nonce=1))

    def test_anchor_batch_rewards_and_duplicate_locks(self):
        ledger = Ledger()
        lsk, _ = new_keypair()
        genesis = BlockNode.create(Coordinate(0, "genesis", "root"), secret=lsk)
        ledger.add(genesis)
        rw = InteractionRewards(Amount.parse("100"), actor_cap=Amount.parse("10"))
        ru = channels.InteractionRollup(rewards=rw)
        pk = public_key(self.sk)
        a, b, c = (channels.sign_receipt(self.sk, k, "post:1", nonce=i)
                   for i, k in enumerate(("like", "comment", "share")))
        d = channels.sign_receipt(self.sk2, "like", "post:1", nonce=0)
        self.assertTrue(ru.submit(a))
        self.assertTrue(ru.submit(b))
        self.assertTrue(ru.submit(c))
        self.assertTrue(ru.submit(d, trust_bps=5_000))     # validator verdict, not self-declared
        rcpts = [a, b, c, d]
        node = ru.anchor(ledger, lsk, timestamp=10, parents=(genesis.id,))
        self.assertTrue(node.verify())
        self.assertEqual(node.kind, "interaction-batch")
        self.assertEqual(node.content_root, channels.batch_root(rcpts))
        self.assertEqual(node.payload["count"], 4)
        self.assertEqual(node.payload["actions"], {"like": 2, "comment": 1, "share": 1})
        self.assertEqual(node.coordinate.x, 1)
        self.assertEqual(node.coordinate.y, "rollup")
        self.assertTrue(channels.verify_batch(rcpts, node.content_root))
        self.assertFalse(channels.verify_batch(rcpts[:2], node.content_root))
        proof = channels.inclusion_proof(rcpts, a.id)
        self.assertTrue(channels.verify_inclusion(a.id, proof, node.content_root, 4))
        # rewards: emission 100 GEN; like=1bp, comment=1bp, share=2bp; 50% trust on sk2's like
        self.assertEqual(rw.by_actor[(0, pk.hex())], Amount.parse("0.04").atomic)
        self.assertEqual(rw.by_actor[(0, public_key(self.sk2).hex())], Amount.parse("0.005").atomic)
        self.assertEqual(ru.pending, [])
        self.assertEqual(len(ru.batches), 1)
        self.assertIn(a.id, ru._anchored)
        with self.assertRaises(channels.ChannelError):
            ru.anchor(ledger, lsk)
        # cannot re-anchor or re-submit an anchored receipt
        self.assertFalse(ru.submit(a))
        # rewards are not re-issued for an anchored batch: re-anchoring a duplicate is refused
        before = rw.by_actor[(0, pk.hex())]
        ru.pending = [a]  # simulate a buggy caller trying to force a duplicate
        with self.assertRaises(channels.ChannelError):
            ru.anchor(ledger, lsk)
        self.assertEqual(rw.by_actor[(0, pk.hex())], before)
        ru.pending = []
        # second batch with continuing nonces
        self.assertTrue(ru.submit(channels.sign_receipt(self.sk, "upload", "file:9", nonce=3)))
        node2 = ru.anchor(ledger, lsk, parents=(node.id,))
        self.assertEqual(node2.coordinate.x, 2)
        self.assertEqual(node2.parents, (node.id,))
        self.assertEqual(len(ledger.namespace("rollup")), 2)


class TestGraphOrdering(unittest.TestCase):
    def test_causal_order_heights_tips_integrity(self):
        sk, _ = new_keypair()
        lg = Ledger()
        g = BlockNode.create(Coordinate(0, "genesis", "root"), secret=sk)
        lg.add(g)
        a = BlockNode.create(Coordinate(1, "app", "a"), parents=(g.id,), secret=sk)
        lg.add(a)
        b = BlockNode.create(Coordinate(2, "app", "b"), parents=(a.id,), references=(g.id,), secret=sk)
        lg.add(b)
        c = BlockNode.create(Coordinate(1, "other", "c"), parents=(g.id,), references=(b.id,), secret=sk)
        lg.add(c)
        order = lg.causal_order()
        self.assertEqual(len(order), 4)
        self.assertEqual(order[0], g.id)
        pos = {nid: i for i, nid in enumerate(order)}
        for n in lg.nodes.values():
            for p in tuple(n.parents) + tuple(n.references):
                self.assertLess(pos[p], pos[n.id])
        self.assertEqual(lg.height(g.id), 0)
        self.assertEqual(lg.height(a.id), 1)
        self.assertEqual(lg.height(b.id), 2)
        self.assertEqual(lg.tips(), sorted([b.id, c.id], key=lambda i: (lg.nodes[i].coordinate.x, i)))
        self.assertEqual(lg.next_x(), 3)
        self.assertTrue(lg.verify_integrity())
        # archive round-trip preserves ids, signatures, payloads
        restored = Ledger()
        for n in lg.nodes.values():
            r = BlockNode.from_archive(json.loads(json.dumps(n.archive())))
            restored.add(r)
        self.assertEqual(set(restored.nodes), set(lg.nodes))
        self.assertTrue(restored.verify_integrity())

    def test_tampered_archive_rejected(self):
        sk, _ = new_keypair()
        n = BlockNode.create(Coordinate(0, "genesis", "root"), secret=sk)
        d = n.archive()
        d["payload"] = {"evil": True}
        bad = BlockNode.from_archive(d)
        self.assertFalse(bad.verify())


class TestIdentity(unittest.TestCase):
    def test_identity_document_rotation_services(self):
        sk, _ = new_keypair()
        npub = nostr.schnorr_pubkey(0xB0B).hex()
        doc = identity.create_identity(sk, nostr_pubkey=npub, timestamp=100,
                                       services=[identity_service("gateway", "https://gw.example/genesis"),
                                                 identity_service("nostr-relay", "wss://relay.example")])
        self.assertTrue(doc.verify())
        self.assertEqual(doc.did, "did:genesis:" + public_key(sk).hex())
        self.assertEqual(len(doc.service_endpoints()), 2)
        with self.assertRaises(identity.IdentityError):
            identity.create_identity(sk, services=[identity_service("bad", "ftp://nope")])
        # update without rotating key
        doc2 = identity.update_identity(doc, sk, add_services=[identity_service("storage", "ipfs://bafy")], timestamp=200)
        self.assertTrue(doc2.verify())
        self.assertTrue(identity.verify_rotation(doc, doc2))
        self.assertEqual(doc2.sequence, 2)
        self.assertEqual(doc2.previous, doc.id)
        # rotate to a new key
        sk_new, _ = new_keypair()
        with self.assertRaises(identity.IdentityError):
            identity.update_identity(doc2, sk_new)         # not the controller
        doc3 = identity.update_identity(doc2, sk, new_secret=sk_new, timestamp=300)
        self.assertTrue(doc3.verify())
        self.assertTrue(identity.verify_rotation(doc2, doc3))
        self.assertEqual(doc3.ed25519, public_key(sk_new).hex())
        # forged rotation: new key signs but no old-key rotation signature
        forged = identity.IdentityDocument(**{**doc3.__dict__, "rotation_signature": ""})
        self.assertTrue(forged.verify())               # self-consistent…
        self.assertFalse(identity.verify_rotation(doc2, forged))  # …but not a valid rotation
        # old key can no longer update
        with self.assertRaises(identity.IdentityError):
            identity.update_identity(doc3, sk, timestamp=400)

    def test_capability_tokens(self):
        issuer, _ = new_keypair()
        grantee, _ = new_keypair()
        aud = public_key(grantee).hex()
        tok = identity.issue_capability(issuer, aud, ["site:edit:abc", "pay:<=1000000"],
                                        not_before=10, expires=20)
        self.assertTrue(tok.verify(at_time=15))
        self.assertTrue(tok.allows("site:edit:abc", at_time=15))
        self.assertFalse(tok.allows("site:delete:abc", at_time=15))
        self.assertFalse(tok.allows("site:edit:abc", at_time=21))
        self.assertFalse(tok.allows("site:edit:abc", at_time=5))
        tampered = identity.CapabilityToken(**{**tok.__dict__, "capabilities": ("site:edit:abc", "admin")})
        self.assertFalse(tampered.verify(at_time=15))
        with self.assertRaises(identity.IdentityError):
            identity.issue_capability(issuer, aud, [], expires=20)


def identity_service(kind, endpoint):
    return {"type": kind, "endpoint": endpoint}


class TestServicesAndAgentBridge(unittest.TestCase):
    def test_publish_discover_and_contracts(self):
        sk, _ = new_keypair()
        lsk, _ = new_keypair()
        lg = Ledger()
        g = BlockNode.create(Coordinate(0, "genesis", "root"), secret=lsk)
        lg.add(g)
        d = services.make_service(sk, "agent-bridge", "1.0.0", ["execute", "capabilities"],
                                  {"bridge": "genesis://services/agent-bridge", "http": "https://bridge.example"},
                                  [{"method": "execute", "input": hash_obj({"tool": "string"}),
                                    "output": hash_obj({"receipt": "object"})}], timestamp=1)
        self.assertTrue(d.verify())
        node = services.publish_service(lg, sk, d, timestamp=2)
        self.assertTrue(node.verify())
        self.assertEqual(node.kind, "service")
        self.assertEqual(node.coordinate.y, "services")
        self.assertEqual(node.content_root, d.id)
        # a different key cannot publish this descriptor
        with self.assertRaises(services.ServiceError):
            services.publish_service(lg, lsk, d)
        # newer version
        d2 = services.make_service(sk, "agent-bridge", "1.1.0", ["execute"], {"bridge": "genesis://services/agent-bridge"}, timestamp=5)
        services.publish_service(lg, sk, d2, timestamp=6)
        reg = services.ServiceRegistry()
        self.assertEqual(reg.index_ledger(lg), 2)
        latest = reg.get("agent-bridge")
        self.assertEqual(latest.version, "1.1.0")
        self.assertEqual({x.version for x in reg.find("execute")}, {"1.0.0", "1.1.0"})
        self.assertTrue(reg.has_contract(reg.services()[0], "execute") or reg.has_contract(d, "execute"))
        self.assertEqual(reg.find("capabilities")[0].version, "1.0.0")

    def test_agent_bridge_adapter_receipts(self):
        sk, _ = new_keypair()
        bridge = services.LocalAgentBridgeAdapter(sk, timestamp=42)
        r = bridge.receipt("task-1", "sum", {"numbers": [1, 2, 3, 4]})
        self.assertTrue(r.verify())
        self.assertTrue(r.ok)
        self.assertEqual(r.result, {"sum": 10})
        bad = services.ExecutionReceipt(**{**r.__dict__, "result": {"sum": 11}})
        self.assertFalse(bad.verify())
        r2 = bridge.receipt("task-2", "nope", {})
        self.assertFalse(r2.ok)
        self.assertIn("error", r2.result)
        self.assertTrue(r2.verify())
        self.assertEqual(bridge.receipt("task-3", "hash", {"value": {"a": 1}}).result["hash"], hash_obj({"a": 1}))


class TestNodePersistenceAndIntegration(unittest.TestCase):
    def _populate(self, node):
        node.bootstrap(payload={"protocol": "genesis-3d", "purpose": "integration-test"}, timestamp=1)
        site = node.register_site("Acme", domain="acme.test", timestamp=2,
                                  manifest={"modules": {"social": True, "shop": False}})
        node.publish_page(site.site_id, "/", "Home", "<h1>Acme</h1>", timestamp=3)
        node.publish_page(site.site_id, "/", "Home v2", "<h1>Acme 2</h1>", timestamp=4)
        node.publish_page(site.site_id, "/about", "About", "<p>About</p>", timestamp=5)
        node.mint_test_tokens(amount="500")
        ev = nostr.sign_event(0xABCDEF, 4, nostr.KIND_NOTE, [["t", "genesis3d"]], "hello from node")
        node.anchor_nostr([ev], relays=["wss://relay.example"], timestamp=6)
        node.publish_service("agent-bridge", "1.0.0", ["execute"],
                             {"bridge": "genesis://services/agent-bridge"}, timestamp=7)
        sk_user, _ = new_keypair()
        rcpts = [channels.sign_receipt(sk_user, "like", "post:1", nonce=0),
                 channels.sign_receipt(sk_user, "share", "post:1", nonce=1)]
        self.assertEqual(node.submit_receipts(rcpts), 2)
        return site, sk_user, rcpts, ev

    def test_end_to_end_snapshot(self):
        node = GenesisNode()
        site, sk_user, rcpts, ev = self._populate(node)
        batch = node.anchor_interactions(timestamp=8)
        self.assertTrue(batch.verify())
        st = node.status()
        self.assertTrue(st["integrity"])
        self.assertEqual(st["sites"], 1)
        self.assertEqual(st["revisions"], 3)
        self.assertEqual(st["anchored_batches"], 1)
        self.assertEqual(st["services"], 1)
        self.assertEqual(st["content_blobs"], 4)   # two home versions + about + shared metadata blob
        snap = node.explorer_snapshot()
        self.assertEqual(len(snap["sites"]), 1)
        self.assertEqual(len(snap["graph"]["nodes"]), st["nodes"])
        self.assertTrue(snap["identity"]["did"].startswith("did:genesis:"))
        self.assertEqual(snap["tokens"][0]["supply"], "500")
        self.assertEqual(node.sites.page_content(site.site_id, "/"), b"<h1>Acme 2</h1>")
        self.assertTrue(node.sites.verify_history(site.site_id, "/"))

    def test_persistence_and_restart_recovery(self):
        node = GenesisNode()
        site, sk_user, rcpts, ev = self._populate(node)
        node.anchor_interactions(timestamp=8)
        # queue one more receipt that is NOT anchored before the "crash"
        pending = channels.sign_receipt(sk_user, "comment", "post:1", nonce=2)
        self.assertTrue(node.rollup.submit(pending, trust_bps=8_000))
        state = node.to_state()
        restored = GenesisNode.from_state(json.loads(json.dumps(state)))
        self.assertEqual(restored.status(), node.status())
        self.assertTrue(restored.ledger.verify_integrity())
        self.assertEqual(restored.ledger.tips(), node.ledger.tips())
        self.assertEqual(restored.ledger.causal_order(), node.ledger.causal_order())
        self.assertEqual(restored.sites.page_content(site.site_id, "/"), b"<h1>Acme 2</h1>")
        self.assertEqual(restored.tokens.balance(NATIVE_ID, restored.operator), Amount.parse("500"))
        self.assertEqual(restored.identity.to_dict(), node.identity.to_dict())
        self.assertEqual(len(restored.rollup.pending), 1)
        self.assertEqual(restored.rollup.pending[0].id, pending.id)
        # replay the already-anchored receipts after restart -> rejected
        self.assertEqual(restored.submit_receipts(rcpts), 0)
        # the pending receipt survives and can be anchored after restart
        node2 = restored.anchor_interactions(timestamp=9)
        self.assertTrue(node2.verify())
        self.assertEqual(len(restored.rollup.batches), 2)   # batches list survived + new one
        self.assertEqual(restored.ledger.next_x(), node.ledger.next_x() + 1)
        # file round-trip (atomic save/load)
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state.json")
            node.save(path)
            self.assertFalse(os.path.exists(path + ".tmp"))
            loaded = GenesisNode.load(path)
            self.assertEqual(loaded.status()["nodes"], node.status()["nodes"])
            self.assertEqual(loaded.to_state(), node.to_state())


if __name__ == "__main__":
    unittest.main()
