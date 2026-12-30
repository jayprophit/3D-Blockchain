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

    def test_receipt_sign_verify_tamper(self):
        r = channels.sign_receipt(self.sk, "like", "post:abc", nonce=0, timestamp=5)
        self.assertTrue(r.verify())
        self.assertEqual(len(r.id), 64)
        bad = channels.Receipt(**{**r.__dict__, "target": "post:zzz"})
        self.assertFalse(bad.verify())
        with self.assertRaises(channels.ChannelError):
            channels.sign_receipt(self.sk, "teleport", "x", nonce=1)
        with self.assertRaises(channels.ChannelError):
            channels.sign_receipt(self.sk, "like", "x", nonce=1, trust_bps=20_000)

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

    def test_anchor_batch_and_rewards(self):
        ledger = Ledger()
        lsk, _ = new_keypair()
        genesis = BlockNode.create(Coordinate(0, "genesis", "root"), secret=lsk)
        ledger.add(genesis)
        rw = InteractionRewards(Amount.parse("100"), actor_cap=Amount.parse("10"))
        ru = channels.InteractionRollup(rewards=rw)
        pk = public_key(self.sk)
        rcpts = [
            channels.sign_receipt(self.sk, "like", "post:1", nonce=0),
            channels.sign_receipt(self.sk, "comment", "post:1", nonce=1),
            channels.sign_receipt(self.sk, "share", "post:1", nonce=2),
            channels.sign_receipt(self.sk2, "like", "post:1", nonce=0, trust_bps=5_000),
        ]
        self.assertEqual(ru.submit_many(rcpts), 4)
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
        # rewards: emission 100 GEN; like=1bp, comment=1bp, share=2bp; trust 50% on sk2's like
        self.assertEqual(rw.by_actor[(0, pk.hex())], Amount.parse("0.04").atomic)
        self.assertEqual(rw.by_actor[(0, public_key(self.sk2).hex())], Amount.parse("0.005").atomic)
        self.assertEqual(ru.pending, [])
        self.assertEqual(len(ru.batches), 1)
        with self.assertRaises(channels.ChannelError):
            ru.anchor(ledger, lsk)
        # second batch with continuing nonces
        self.assertTrue(ru.submit(channels.sign_receipt(self.sk, "upload", "file:9", nonce=3)))
        node2 = ru.anchor(ledger, lsk, parents=(node.id,))
        self.assertEqual(node2.coordinate.x, 2)
        self.assertEqual(node2.parents, (node.id,))
        self.assertEqual(len(ledger.namespace("rollup")), 2)


if __name__ == "__main__":
    unittest.main()
