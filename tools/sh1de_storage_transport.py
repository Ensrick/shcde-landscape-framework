"""Transfer already stocked buildings and their owners' spendable balances.

The scenario's starting-goods instruction is a separate mechanism. A
building-only edit can leave the goods visible in a save yet unspendable.
Keep an owner's stores and ledger together. A separate opening gold
override can apply to player one before the first store is placed.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
import struct

SOURCE_PLAYERS, PLAYERS, BUILDINGS = 1022, 2022, 4013
SOURCE_PLAYER, PLAYER = 5976, 22588
SOURCE_ROW, ROW = 712, 812
YARD, ARMORY, GRANARY, QUARRY, PILE = 10, 11, 19, 20, 21
GOLD, STARTING_GOODS = 15, 1058
# In the 19,752-byte SH1 state section, the two words following
# the map options hold an amount and an enable flag. The Crusader
# section with this ID has a different layout. Never transplant it.
SOURCE_STATE_BYTES, OPENING_GOLD = 19752, 3520
# Word zero is not a resource. Retain it, yard quarters and all linked
# building identifiers from Crusader. Coordinates below are SH1 anchors.
STOCK, END, QUARTER, PILE_LINK = 0x124, 0x18e, 0x190, 0x192
BALANCE = 0x4d4
GOODS = struct.Struct("<24i")
STORE = struct.Struct("<24iiiH")
YARD_LIMITS = {2: 48, 3: 16, 4: 48, 6: 48, 7: 16, 9: 32, 14: 16, 16: 32}
# Paired offsets from independently linked, stocked quarries. The editor
# can move a pile to the opposite side of its quarry. These are geometry
# checks after looking up both links, never a nearest-building search.
PILE_OFFSETS = {(7, 2): (7, 2), (7, 3): (7, 2), (7, 4): (7, 2),
                (2, 7): (7, 2), (5, -3): (7, 2), (3, 7): (4, 7)}


@dataclass(frozen=True)
class Store:
    kind: int
    owner: int
    x: int
    y: int
    quarter: int
    stock: bytes
    quarry: tuple = ()

    @property
    def site(self):
        position = self.quarry if self.kind == PILE else (self.x, self.y)
        return self.kind, self.owner, position, self.quarter

    def contents(self):
        *counts, total, limit, local = STORE.unpack(self.stock)
        items = {i: value for i, value in enumerate(counts, 1) if value}
        if not items or min(items.values()) <= 0:
            return None
        amount = sum(items.values())
        # Some authored armouries omit all three summary fields. In paired
        # mission17 controls Crusader populated these at play start. Preserve
        # the source bytes for the editor and require a full ledger match in
        # _match. Never infer capacity for a partially filled summary.
        if self.kind == ARMORY and (total, limit, local) == (0, 0, 0):
            return items if min(items) >= 17 and amount <= 50 else None
        if total != amount or local not in items:
            return None
        if self.kind == YARD:
            valid = (1 <= self.quarter <= 4 and len(items) == 1
                     and limit == YARD_LIMITS.get(local) and total <= limit)
        elif self.kind == PILE:
            valid = bool(self.quarry) and local == 4 and len(items) == 1 and total <= limit == 48
        elif self.kind == GRANARY:
            # A mixed store may exceed 250 overall, as on mission21.
            valid = set(items) <= {10, 11, 12, 13} and max(items.values()) <= limit == 250
        else:
            valid = self.kind == ARMORY and min(items) >= 17 and total <= limit and limit in (50, 64)
        return items if valid else None


@dataclass(frozen=True)
class Account:
    owner: int
    stores: tuple
    balance: tuple
    scenario_grant: bool
    opening_gold: int | None = None
    gold_grant: int = 0
    # Unstocked players can have ledger goods that vanish when they place
    # the keep. Match the actual scenario instruction before restoring cash.
    unstocked_instruction: bytes | None = None

    @property
    def opening_balance(self):
        if self.opening_gold is None:
            return self.balance
        base = self.balance if self.stores else (0,) * 24
        return (*base[:GOLD - 1], self.opening_gold, *base[GOLD:])


def _quarries(buildings, table, stride):
    """Use each quarry's own local pile reference. Slots differ between games."""
    parents = defaultdict(list)
    for n, kind, owner, x, y, _ in buildings:
        if kind == QUARRY:
            pile, = struct.unpack_from("<H", table, n * stride + PILE_LINK)
            parents[pile].append((owner, x, y))
    return parents


def _parent(parents, n, owner, x, y, *, source):
    if len(parents.get(n, ())) != 1:
        return ()
    player, a, b = parents[n][0]
    if owner != player or (x - a, y - b) not in (PILE_OFFSETS if source else PILE_OFFSETS.values()):
        return ()
    return a, b


def opening_gold(state):
    """A checked SH1 opening overrides the ledger, including a literal zero."""
    if len(state) == SOURCE_STATE_BYTES:
        amount, enabled = struct.unpack_from("<hH", state, OPENING_GOLD)
        if enabled == 1 and amount >= 0:
            return amount
    return None


def _gold_only(grant):
    # Keep the same 10,000-gold limit as transfer_starting_gold.
    if grant is not None and len(grant) == 100:
        words = struct.unpack("<25i", grant)
        if 0 < words[GOLD] <= 10000 and not any(words[:GOLD] + words[GOLD + 1:]):
            return words[GOLD]
    return 0


def _no_gold_grant(grant):
    """Empty or goods-only startup instruction, independent of the cash override."""
    if grant is None or len(grant) != 100:
        return False
    words = struct.unpack("<25i", grant)
    return words[0] == words[GOLD] == 0 and min(words) >= 0


def read_accounts(buildings, table, read_players, grant, *, state=b""):
    """Read the ledger for stocked owners and explicit player-one opening cash."""
    by_owner = defaultdict(list)
    parents = _quarries(buildings, table, SOURCE_ROW)
    for n, kind, owner, x, y, _ in buildings:
        if kind not in (YARD, ARMORY, GRANARY, PILE):
            continue
        at = n * SOURCE_ROW
        stock = table[at + STOCK:at + END]
        if any(stock[:GOODS.size]):
            quarter, = struct.unpack_from("<H", table, at + QUARTER)
            quarry = _parent(parents, n, owner, x, y, source=True) if kind == PILE else ()
            by_owner[owner].append(Store(kind, owner, x, y, quarter, stock, quarry))
    # In both standalone and campaign play a checked override replaces
    # every owner's gold at startup. Zero is a valid replacement.
    override = opening_gold(state)
    # Other lords may have stores even when player one has none. Never
    # infer a player from an unused ledger. A positive override establishes
    # P1's opening cash only when 1058 contains no competing payment.
    if override and _no_gold_grant(grant):
        by_owner.setdefault(1, [])
    if not by_owner:
        return
    # Mission19 pays a separate gold-only grant incrementally. Preserve
    # the owner's initial cash and let the native timeline pay the grant.
    # Mixed grants and simultaneous overrides have no matching control.
    gold_grant = 0
    if len(state) == SOURCE_STATE_BYTES and struct.unpack_from("<H", state, OPENING_GOLD + 2)[0] == 0:
        gold_grant = _gold_only(grant)
    players = read_players()
    for owner, stores in by_owner.items():
        balance = ()
        if 1 <= owner <= 8 and len(players) == 9 * SOURCE_PLAYER:
            balance = GOODS.unpack_from(players, owner * SOURCE_PLAYER + BALANCE)
        yield Account(owner, tuple(stores), balance, owner == 1 and any(grant),
                      override, gold_grant if owner == 1 else 0,
                      unstocked_instruction=None if stores else bytes(grant))


@dataclass(frozen=True)
class Transfer:
    account: Account
    slots: tuple
    anchors: tuple

    def report(self):
        account = self.account
        result = dict(owner=account.owner,
                      balance={i: n for i, n in enumerate(account.opening_balance, 1) if n},
                      stores=[dict(kind=b.kind, source=(b.x, b.y), placed=xy, quarter=b.quarter, goods=b.contents())
                              for b, xy in zip(account.stores, self.anchors, strict=True)])
        if account.opening_gold is not None:
            result["gold_override"] = dict(stored=account.balance[GOLD - 1], placed=account.opening_gold)
        if account.gold_grant:
            result["scenario_gold_pending"] = account.gold_grant
        if not account.stores:
            omitted = {i: n for i, n in enumerate(account.balance, 1) if i != GOLD and n}
            if omitted:
                result["untransferred_goods"] = omitted
        return result


def _match(account, targets, table, ledger):
    if (not 1 <= account.owner <= 8 or len(account.balance) != 24
            or len(ledger) != 9 * PLAYER or len(table) != 4000 * ROW):
        return None, "Unknown player, building or balance layout."
    if any(GOODS.unpack_from(ledger, account.owner * PLAYER + BALANCE)):
        return None, "Crusader already has a player balance."
    if not account.stores:
        if (account.owner != 1 or account.opening_gold is None or not 0 < account.opening_gold <= 32767
                or account.gold_grant or min(account.balance) < 0 or not _no_gold_grant(account.unstocked_instruction)):
            return None, "No verified independent opening cash for this player."
        return Transfer(account, (), ()), None
    if account.scenario_grant and not account.gold_grant:
        return None, "Player one also has a separate starting-goods instruction."
    if account.gold_grant and account.balance[GOLD - 1] + account.gold_grant > 0x7fffffff:
        return None, "Initial gold and pending grant exceed the player balance range."
    slots, anchors, totals = [], [], Counter()
    for store in account.stores:
        items = store.contents()
        if items is None:
            return None, "Unsupported stock fields at " + str((store.x, store.y)) + "."
        matches = targets.get(store.site, ())
        if len(matches) != 1 or matches[0][0] in slots:
            return None, "Missing or ambiguous store at " + str((store.x, store.y)) + "."
        n, point = matches[0]
        if store.kind == PILE:
            x, y = store.quarry
            if PILE_OFFSETS.get((store.x - x, store.y - y)) != (point[0] - x, point[1] - y):
                return None, "Unverified pile position for quarry " + str(store.quarry) + "."
        slots.append(n)
        anchors.append(point)
        if store.kind != PILE:
            totals.update(items)
    # Gold exists only in the ledger. A stone pile at a quarry is not
    # available for spending until the game delivers it to a goods yard.
    if any(v != totals[i] for i, v in enumerate(account.balance, 1) if i != GOLD):
        return None, "Stored goods and owner balance disagree."
    if not totals or account.balance[GOLD - 1] < 0:
        return None, "No matched spendable stores or unsupported gold balance."
    return Transfer(account, tuple(slots), tuple(anchors)), None


def plan(accounts, buildings, sections):
    """Require every source stack to have an unambiguous empty destination."""
    table, ledger = sections[BUILDINGS], sections[PLAYERS]
    targets, occupied = defaultdict(list), set()
    parents = _quarries(((n, *row) for n, row in buildings.items() if 0 < n < len(table) // ROW), table, ROW)
    for n, (kind, owner, x, y, _) in buildings.items():
        if kind not in (YARD, ARMORY, GRANARY, PILE) or not 0 < n < len(table) // ROW:
            continue
        at = n * ROW
        quarter, = struct.unpack_from("<H", table, at + QUARTER)
        point = _parent(parents, n, owner, x, y, source=False) if kind == PILE else (x, y)
        targets[kind, owner, point, quarter].append((n, (x, y)))
        if any(table[at + STOCK:at + END]):
            occupied.add(owner)
    changes, skipped = [], []
    for account in accounts:
        if not account.stores and sections.get(STARTING_GOODS) != account.unstocked_instruction:
            reason = "Starting goods changed before the opening cash could be verified."
        elif account.gold_grant and account.gold_grant != _gold_only(sections.get(STARTING_GOODS)):
            reason = "Starting gold instruction changed in the target map."
        elif account.owner in occupied:
            reason = "Crusader storage is already populated."
        else:
            transfer, reason = _match(account, targets, table, ledger)
            if transfer:
                changes.append(transfer)
                continue
        skipped.append(dict(owner=account.owner, stores=len(account.stores), reason=reason))
    return changes, skipped


def replacements(changes, sections):
    """Leave the building table out of cash-only patches. Never copy a player row."""
    table, ledger = None, bytearray(sections[PLAYERS])
    for transfer in changes:
        account = transfer.account
        if not account.stores:
            struct.pack_into("<i", ledger, account.owner * PLAYER + BALANCE + 4 * (GOLD - 1), account.opening_gold)
            continue
        for n, store in zip(transfer.slots, account.stores, strict=True):
            if table is None:
                table = bytearray(sections[BUILDINGS])
            table[n * ROW + STOCK:n * ROW + END] = store.stock
        GOODS.pack_into(ledger, account.owner * PLAYER + BALANCE, *account.opening_balance)
    result = {PLAYERS: bytes(ledger)}
    if table is not None:
        result[BUILDINGS] = bytes(table)
    return result
