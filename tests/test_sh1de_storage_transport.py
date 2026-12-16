"""Synthetic stock, ledger and storage-identity regressions. No game needed."""
from dataclasses import replace
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_storage_transport as inv
try:
    import sh1de_convert_map as convert
except ImportError as error:
    if error.name != "numpy":
        raise
    convert = None


def goods(items):
    return tuple(items.get(i, 0) for i in range(1, 25))


class StorageTransport(unittest.TestCase):
    def setUp(self):
        source = bytearray(712 * 6)
        players = bytearray(5976 * 9)
        self.table = bytearray(812 * 4000)
        self.ledger = bytearray(22588 * 9)
        self.sites = {}
        rows = []
        # The yard and quarry each have stone. Only the yard's stock can
        # already be spent. The other player's granary is deliberately mixed.
        stack = ((10, 1, 3, {4: 24}, 48), (21, 1, 0, {4: 48}, 48),
                 (11, 1, 0, {17: 6}, 50), (19, 5, 0, {10: 92, 11: 91, 12: 42, 13: 41}, 250))
        for i, (kind, owner, quarter, items, cap) in enumerate(stack, 1):
            rows.append((i, kind, owner, i + 10, i + 30, 0))
            at = 712 * i
            struct.pack_into("<25iiiH", source, at + 288, 1, *goods(items), sum(items.values()), cap, min(items))
            struct.pack_into("<HH", source, at + 400, quarter, 95)
            n = 8 - i
            self.sites[n] = rows[-1][1:]
            struct.pack_into("<HH", self.table, 812 * n + 400, quarter, 77)
        rows.append((5, 20, 1, 5, 30, 0))
        struct.pack_into("<H", source, 712 * 5 + 402, 2)
        self.sites[12] = (20, 1, 5, 30, 0)
        struct.pack_into("<H", self.table, 812 * 12 + 402, 6)
        for owner, items in ((1, {4: 24, 17: 6, 15: 100}), (5, stack[3][3])):
            struct.pack_into("<25i", players, owner * 5976 + 1232, 1, *goods(items))
            struct.pack_into("<i", self.ledger, owner * 22588 + 1232, 1)
        self.source = bytes(source)
        self.players = bytes(players)
        self.rows = rows
        self.before = {4013: bytes(self.table), 2022: bytes(self.ledger)}
        self.accounts = tuple(inv.read_accounts(rows, source, lambda: players, bytes(100)))

    def test_both_representations_and_no_copying_of_reserved_fields(self):
        changes, skipped = inv.plan(self.accounts, self.sites, self.before)
        self.assertFalse(skipped)
        output = inv.replacements(changes, self.before)
        self.assertEqual(changes[0].report()["balance"], {4: 24, 15: 100, 17: 6})
        for i in range(1, 5):
            start = 812 * (8 - i)
            self.table[start + 292:start + 398] = self.source[712 * i + 292:712 * i + 398]
        for p in (1, 5):
            start = p * 22588 + 1236
            self.ledger[start:start + 96] = self.players[p * 5976 + 1236:p * 5976 + 1332]
        self.assertEqual(output, {4013: self.table, 2022: self.ledger})
        self.assertEqual(len(inv.plan(self.accounts, self.sites, output)[1]), 2)

    def test_do_not_duplicate_a_scenario_grant_or_infer_money_from_an_empty_account(self):
        accounts = tuple(inv.read_accounts(self.rows, self.source, lambda: self.players,
                                           bytes([0] * 8 + [1] + [0] * 91)))
        self.assertEqual(self.accounts[1], accounts[1])
        for first in (accounts[0], replace(self.accounts[0], balance=()),
                      replace(self.accounts[0], balance=goods({4: 72, 17: 6})),
                      replace(self.accounts[0], balance=goods({4: 24, 17: 6, 15: -1}))):
            self.check_isolated(first)

    def test_initial_gold_replaces_only_the_gold_word_of_each_matched_account(self):
        state = bytearray(19752)
        for amount, flag, expected in ((736, 1, 736), (0, 1, 0), (650, 0, None),
                                       (650, 2, None), (-1, 1, None)):
            with self.subTest(amount=amount, flag=flag):
                struct.pack_into("<hH", state, 3520, amount, flag)
                accounts = list(inv.read_accounts(self.rows, self.source, lambda: self.players, bytes(100), state=state))
                changes, skipped = inv.plan(accounts, self.sites, self.before)
                self.assertFalse(skipped)
                output = inv.replacements(changes, self.before)
                for transfer, old in zip(changes, self.accounts, strict=True):
                    report = transfer.report()
                    actual = inv.GOODS.unpack_from(output[2022], old.owner * 22588 + 1236)
                    balance = list(old.balance)
                    if expected is not None:
                        self.assertEqual(report["gold_override"], dict(stored=balance[14], placed=expected))
                        balance[14] = expected
                    else:
                        self.assertNotIn("gold_override", report)
                    self.assertEqual(actual, tuple(balance))
                    self.assertEqual(report["balance"].get(15, 0), balance[14])
        struct.pack_into("<hH", state, 3520, 736, 1)
        for unknown in (state[:-1], state + bytes(1)):
            self.assertEqual(tuple(inv.read_accounts(self.rows, self.source, lambda: self.players,
                                                     bytes(100), state=unknown)), self.accounts)

    def test_preserve_existing_gold_without_prepaying_a_gold_only_grant(self):
        state = bytearray(19752)
        grant = bytearray(100)
        struct.pack_into("<i", grant, 60, 1000)

        def accounts():
            return tuple(inv.read_accounts(self.rows, self.source, lambda: self.players, grant, state=state))

        target = {**self.before, 1058: bytes(grant)}
        changes, skipped = inv.plan(accounts(), self.sites, target)
        self.assertFalse(skipped)
        self.assertEqual(changes[0].report()["scenario_gold_pending"], 1000)
        self.assertNotIn("scenario_gold_pending", changes[1].report())
        original, _ = inv.plan(self.accounts, self.sites, self.before)
        self.assertEqual(inv.replacements(changes, self.before), inv.replacements(original, self.before))
        # Unknown grant combinations must not fill part of the account.
        verified = accounts()
        for override, cash, wood in ((1, 1000, 0), (0, 1000, 1), (0, -1, 0), (0, 10001, 0)):
            with self.subTest(override=override, cash=cash, wood=wood):
                struct.pack_into("<hH", state, 3520, 650, override)
                struct.pack_into("<i", grant, 60, cash)
                struct.pack_into("<i", grant, 8, wood)
                changes, skipped = inv.plan(accounts(), self.sites, {**self.before, 1058: bytes(grant)})
                self.assertEqual([item["owner"] for item in skipped], [1])
                self.assertEqual([change.account.owner for change in changes], [5])
        for wrong in (None, bytes(100), struct.pack("<15xi", 1000), struct.pack("<60xi36x", 900),
                      struct.pack("<8xi48xi36x", 1, 1000)):
            native = self.before if wrong is None else {**self.before, 1058: wrong}
            changes, skipped = inv.plan(verified, self.sites, native)
            self.assertEqual([item["owner"] for item in skipped], [1])
            self.assertEqual([change.account.owner for change in changes], [5])

    def check_isolated(self, first, sections=None, sites=None):
        changes, skipped = inv.plan((first, self.accounts[1]), sites or self.sites, sections or self.before)
        self.assertEqual([q["owner"] for q in skipped], [1])
        self.assertEqual([q.account.owner for q in changes], [5])

    def test_do_not_partially_fill_a_player_with_an_ambiguous_or_occupied_store(self):
        owner = self.accounts[0]
        kind, _, x, y, look = self.sites[5]
        for wrong in ((kind, 2, x, y, look), (kind, 1, x + 1, y, look), (19, 1, x, y, look)):
            self.check_isolated(owner, sites={**self.sites, 5: wrong})
        self.check_isolated(owner, sites={**self.sites, 8: self.sites[5]})
        for section, offset in ((4013, 7 * 812 + 400), (4013, 6 * 812 + 304), (2022, 22588 + 1248)):
            bad = bytearray(self.before[section])
            bad[offset] ^= 1
            self.check_isolated(owner, sections={**self.before, section: bytes(bad)})

    def test_empty_stores_do_not_require_a_readable_ledger(self):
        def unavailable():
            self.fail("The optional ledger was read on an empty map.")

        self.assertEqual(list(inv.read_accounts(self.rows, bytes(len(self.source)), unavailable, b"")), [])

    def test_player_one_gold_without_stores_is_independent_of_other_owners(self):
        # Mission10 replaces the old 500 with 700. Mission12 starts at zero
        # in the file and opens with 1000. Both have stores for another lord.
        state = bytearray(19752)
        rows = [r for r in self.rows if r[2] != 1]
        before = {**self.before, 1058: bytes(100)}
        for stored, amount in ((500, 700), (0, 1000)):
            with self.subTest(stored=stored, amount=amount):
                struct.pack_into("<hH", state, 3520, amount, 1)
                players = bytearray(self.players)
                struct.pack_into("<24i", players, 5976 + 1236, *goods({15: stored}))
                for buildings in (rows, []):
                    accounts = tuple(inv.read_accounts(buildings, self.source, lambda: players, bytes(100), state=state))
                    changes, skipped = inv.plan(accounts, self.sites, before)
                    self.assertFalse(skipped)
                    self.assertEqual({c.account.owner for c in changes}, {1, 5} if buildings else {1})
                    first, = [c for c in changes if c.account.owner == 1]
                    self.assertEqual(first.report()["gold_override"], dict(stored=stored, placed=amount))
                    self.assertEqual(first.report()["stores"], [])
                    # Isolate P1's contribution. Preserve the reserved word,
                    # every other balance and all empty building records.
                    expected = self.ledger.copy()
                    struct.pack_into("<i", expected, 22588 + 1236 + 14 * 4, amount)
                    self.assertEqual(inv.replacements([first], before), {2022: expected})

    def test_opening_cash_does_not_create_goods_from_an_unbacked_ledger(self):
        state = bytearray(19752)
        players = bytearray(5976 * 9)
        # Mission11 replaces the early ledger with a physical starter grant.
        # Mission21 permits building in SH1. Without a store, Crusader
        # clears a transplanted balance on the first press and builds nothing.
        for amount, stored, resources in ((700, {4: 50, 8: 10, 12: 50}, {2: 96, 4: 20, 12: 50, 17: 10, 19: 10}),
                                          (1000, {4: 45, 15: 1000}, {})):
            struct.pack_into("<hH", state, 3520, amount, 1)
            struct.pack_into("<24i", players, 5976 + 1236, *goods(stored))
            grant = struct.pack("<25i", 0, *goods(resources))
            accounts = tuple(inv.read_accounts([], b"", lambda: players, grant, state=state))
            target = {**self.before, 1058: grant}
            changes, skipped = inv.plan(accounts, self.sites, target)
            self.assertFalse(skipped)
            transfer, = changes
            self.assertEqual(transfer.report()["balance"], {15: amount})
            self.assertEqual(transfer.report()["untransferred_goods"], {k: v for k, v in stored.items() if k != 15})
            expected = self.ledger.copy()
            struct.pack_into("<i", expected, 22588 + 1236 + 14 * 4, amount)
            self.assertEqual(inv.replacements(changes, target), {2022: expected})
            other = struct.pack("<25i", 0, *goods({4: 15}))
            self.assertFalse(inv.plan(accounts, self.sites, {**target, 1058: other})[0])

    def test_gold_without_stock_requires_an_empty_destination_and_no_competing_cash(self):
        state = bytearray(19752)
        struct.pack_into("<hH", state, 3520, 700, 1)
        source = bytes(9 * 5976)
        before = {**self.before, 1058: bytes(100)}
        grant = struct.pack("<60xi36x", 100)

        def accounts(players=source, instruction=bytes(100)):
            return tuple(inv.read_accounts([], b"", lambda: players, instruction, state=state))

        owner, = accounts()
        for target in (self.before, {**before, 1058: grant}, {**before, 1058: bytes(99)}):
            self.assertFalse(inv.plan([owner], self.sites, target)[0])
        for key, position in ((4013, 7 * 812 + 292), (2022, 22588 + 1236 + 14 * 4)):
            block = bytearray(before[key])
            block[position] = 1
            self.assertFalse(inv.plan([owner], self.sites, {**before, key: block})[0])
        for group in (accounts(instruction=grant), accounts(instruction=b""), accounts(bytes(9 * 5976 - 1)),
                      [replace(owner, opening_gold=None)], [replace(owner, owner=5)],
                      [replace(owner, balance=goods({4: -1}))]):
            self.assertFalse(inv.plan(group, self.sites, before)[0])
        for wrong in (grant, bytes(101), struct.pack("<i96x", 1), struct.pack("<8xi88x", -1)):
            self.assertFalse(inv.plan(accounts(instruction=wrong), self.sites, {**before, 1058: wrong})[0])
        # A changed instruction blocks only P1. The other owner's goods
        # still have a matching destination and balanced inventory.
        self.check_isolated(owner, {**before, 1058: grant})

    @unittest.skipIf(convert is None, "NumPy unavailable")
    def test_editor_must_preserve_the_instruction_and_every_other_ledger_word(self):
        trial = convert.StoragePass(SimpleNamespace(grid=None))
        state = bytearray(19752)
        struct.pack_into("<hH", state, 3520, 700, 1)
        grant = struct.pack("<8xi88x", 96)
        accounts = tuple(inv.read_accounts([], b"", lambda: bytes(9 * 5976), grant, state=state))
        baseline = {**self.before, 1058: grant, 3015: bytes(2 * 1168),
                    convert.SIGNPOSTS: bytes(convert.ARRIVALS + 16), convert.TREES: bytes(convert.TREE_STRIDE)}
        changes, skipped = inv.plan(accounts, {}, baseline)
        self.assertFalse(skipped)
        candidate = {**baseline, **inv.replacements(changes, baseline)}
        self.assertEqual(trial.verify(changes, baseline, candidate)[0]["balance"], {15: 700})
        for section, offset in ((1058, 8), (2022, 22588 + 1236), (2022, 5 * 22588 + 1236)):
            damaged = bytearray(candidate[section])
            damaged[offset] ^= 1
            with self.assertRaises(trial.Mismatch):
                trial.verify(changes, baseline, {**candidate, section: damaged})
        with self.assertRaises(trial.Mismatch):
            trial.verify(changes, {**baseline, 1058: bytes(100)}, candidate)

    def test_move_local_stone_only_with_the_same_quarry_and_its_native_link(self):
        rows = self.rows.copy()
        rows[1] = (2, 21, 1, 12, 34, 0)
        accounts = tuple(inv.read_accounts(rows, self.source, lambda: self.players, bytes(100)))
        changes, skipped = inv.plan(accounts, self.sites, self.before)
        self.assertFalse(skipped)
        pile = changes[0].report()["stores"][1]
        self.assertEqual(pile, dict(kind=21, source=(12, 34), placed=(12, 32), quarter=0, goods={4: 48}))
        self.check_isolated(accounts[0], sites={**self.sites, 12: (20, 1, 5, 31, 0)})
        self.check_isolated(accounts[0], sites={**self.sites, 12: (20, 2, 5, 30, 0)})
        struct.pack_into("<H", self.table, 812 * 12 + 402, 2)  # Old map's slot is not authoritative.
        self.check_isolated(accounts[0], sections={**self.before, 4013: bytes(self.table)})

    def test_pile_links_allow_only_paired_editor_positions(self):
        # A second quarry on The Gauntlet keeps its pile on the south
        # side. A valid position for some other pile is insufficient.
        rows = self.rows.copy()
        rows[1] = (2, 21, 1, 8, 37, 0)
        accounts = tuple(inv.read_accounts(rows, self.source, lambda: self.players, b""))
        self.check_isolated(accounts[0])
        sites = {**self.sites, 6: (21, 1, 9, 37, 0)}
        changes, skipped = inv.plan(accounts, sites, self.before)
        self.assertFalse(skipped)
        self.assertEqual(changes[0].anchors[1], (9, 37))
        rows[1] = (2, 21, 1, 8, 38, 0)
        unknown = tuple(inv.read_accounts(rows, self.source, lambda: self.players, b""))
        self.check_isolated(unknown[0], sites=sites)

    @unittest.skipIf(convert is None, "Native map comparison requires numpy.")
    def test_paired_reloads_cannot_hide_changed_links_or_quarters(self):
        trial = convert.StoragePass(SimpleNamespace(grid=None))
        table = self.table
        for slot, (kind, owner, x, y, _) in self.sites.items():
            struct.pack_into("<HH2xH", table, 812 * slot + 208, 2, kind, owner)
            struct.pack_into("<HH", table, 812 * slot + 238, x + 200, y + 200)
        control = {**self.before, 4013: bytes(table), 3015: bytes(2 * 1168),
                   convert.SIGNPOSTS: bytes(convert.ARRIVALS + 16), convert.TREES: bytes(convert.TREE_STRIDE)}
        changes, skipped = inv.plan(self.accounts, trial.buildings(control), control)
        self.assertFalse(skipped)
        candidate = {**control, **inv.replacements(changes, control)}
        self.assertEqual(len(trial.verify(changes, control, candidate)), 2)
        for offset in (812 * 12 + 402, 812 * 7 + 400):
            changed = bytearray(table)
            changed[offset] ^= 1
            wrong = {**control, 4013: bytes(changed)}
            with self.assertRaises(trial.Mismatch):
                trial.verify(changes, wrong, {**wrong, **inv.replacements(changes, wrong)})
        for k in (4013, 2022):
            with self.assertRaises(trial.Mismatch):
                trial.verify(changes, control, {**candidate, k: control[k]})

    def test_armoury_with_blank_summary_requires_bounded_matching_goods(self):
        # Mission17 has stock but all three derived values are blank until play.
        player = self.accounts[0]
        armoury = player.stores[-1]
        items = {20: 10, 24: 10}

        def stack(values, summary=(0, 0, 0)):
            return replace(armoury, stock=inv.STORE.pack(*goods(values), *summary))

        def account(store):
            return replace(player, stores=(*player.stores[:-1], store),
                           balance=goods({4: 24, 15: 100, **items}))

        original = stack(items)
        changes, skipped = inv.plan([account(original)], self.sites, self.before)
        self.assertFalse(skipped)
        self.assertEqual(changes[0].report()["stores"][-1]["goods"], items)
        output = inv.replacements(changes, self.before)
        at = 5 * inv.ROW + inv.STOCK
        self.assertEqual(output[4013][at:at + inv.STORE.size], original.stock)
        self.check_isolated(account(stack({20: 11, 24: 9})))
        for summary in ((20, 0, 20), (0, 50, 20), (20, 50, 0), (5, 64, 20)):
            self.assertIsNone(stack(items, summary).contents())
        for values in ({20: 26, 24: 25}, {16: 1}, {20: 2, 24: -1}, {}):
            self.assertIsNone(stack(values).contents())
        self.assertIsNone(replace(original, kind=inv.GRANARY).contents())

    def test_bad_id_totals_and_stack_sizes_cannot_create_goods(self):
        first = self.accounts[0]
        yard = first.stores[0]
        for items, total, cap, local in (({4: 1}, 24, 48, 4), ({4: 24}, 24, 48, 3),
                                          ({4: 60}, 60, 48, 4), ({17: 24}, 24, 48, 17),
                                          ({4: 24}, 24, 49, 4), ({4: 25, 3: -1}, 24, 48, 4)):
            stock = struct.pack("<24iiiH", *goods(items), total, cap, local)
            self.assertIsNone(replace(yard, stock=stock).contents())


if __name__ == "__main__":
    unittest.main()
