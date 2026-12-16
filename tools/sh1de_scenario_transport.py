"""Carry a whole Stronghold 1 scenario into Crusader's section layouts.

Pure byte transport: no native code, no file writes. The layouts below were
measured by setting one field at a time in both native editors and reading the
saved sections back, and by comparing the managed record definitions:

* starting date, goods, popularity, traded goods, the special start and the
  troop and weapon flags share one layout;
* event and message records keep their 188 bytes and gain 40 zero bytes;
* the ten map markers keep their slots and states, but need new coordinates
  and cell indices in Crusader's larger diamond;
* invasion records do NOT: 17 troop slots became 33, so every later field moved;
* the building list gained the water pot at slot 29, which shifts the rest, and
  slot 12 (the wooden barracks) became the mercenary post.
"""
from collections import Counter
from pathlib import Path
import struct

EVENT_CAPACITY, SOURCE_STRIDE, TARGET_STRIDE = 200, 188, 228
EVENT_COUNT, EVENT_RECORDS = 1062, 1063
# Offsets include Crusader's table prefix. A troop's color at +16 can be
# zero or a different faction even when a player controls it.
TARGET_UNIT_PLAYER = 150
MAP_MARKERS, MARKER_SLOTS = 1096, 10
MARKER_ROW = struct.Struct("<4i")  # x, y, cell in file order, visibility
MARKER_BYTES = MARKER_SLOTS * MARKER_ROW.size
START_TROOPS, SIEGE_EQUIPMENT, BUILDINGS, MERCENARIES = 1059, 1067, 1073, 1102
# special start, year, month, goods, popularity, traded goods, troops, crossbow, sword, pike
SAME_LAYOUT = {1074: 4, 1056: 4, 1057: 4, 1058: 100, 1061: 4, 1065: 100, 1085: 14, 1086: 2, 1087: 2, 1088: 2}
EXTENTS = {**SAME_LAYOUT, START_TROOPS: 40, SIEGE_EQUIPMENT: 24, BUILDINGS: 200,
           EVENT_COUNT: 4, EVENT_RECORDS: EVENT_CAPACITY * SOURCE_STRIDE}
# Map versions before the troop and weapon flags allowed everything, which is Crusader's blank default.
LATER_SECTIONS = (1085, 1086, 1087, 1088)
SOURCE_SECTIONS = tuple(sorted(EXTENTS))

INVASION, MESSAGE, EVENT = 1, 2, 3
SPECIAL1 = 23
# Crusader has no mission message library, so these show no text and play no speech there.
LIBRARY_ACTIONS = {2: "message", 26: "win message", 27: "lose message"}
WOODEN_BARRACKS, STONE_BARRACKS, WATER_POT, SOURCE_BUILDINGS = 12, 13, 29, 64
LORD_KILLED, NO_ENEMY_ON_MAP = 2, 8
ENEMY_LORD_KILLED, NO_PEOPLE_LEFT = 3, 12
# Stronghold 1 attacking-force slots in sections 1059 and 1067 respectively.
# These are map unit kinds, distinct from invasion slots and editor tools.
ASSAULT_KINDS = (22, 23, 24, 25, 26, 27, 28, 29, 30, 37, 39, 40, 58, 59, 60, 5)
KINDS = ("siege", "invasion", "economic", "free build")


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def transport_markers(payload, grid, offset):
    """Translate the marker prefix of section 1096. Its unrelated tail varies by game and version.

    Events reference slot numbers, so retain gaps. A player can set visibility
    before placing a marker, leaving a state with three zero position fields.
    """
    _need(len(payload) >= MARKER_BYTES, "Source section 1096 has a truncated map marker table.")
    translated, placed = bytearray(payload[:MARKER_BYTES]), 0
    for slot in range(MARKER_SLOTS):
        start = slot * MARKER_ROW.size
        x, y, cell, state = MARKER_ROW.unpack_from(translated, start)
        _need(0 <= state <= 3, f"Map marker {slot + 1} has unknown visibility {state}.")
        if (x, y, cell) == (0, 0, 0):
            continue
        _need(cell > 0 and grid.cell(x, y) == cell and grid.active[cell],
              f"Map marker {slot + 1} has an invalid or inactive cell at ({x}, {y}).")
        MARKER_ROW.pack_into(translated, start, x + offset, y + offset, int(grid.target[cell]), state)
        placed += 1
    return bytes(translated), placed


def with_markers(target, markers):
    """Replace only the ten marker slots, retaining Crusader's native section tail."""
    _need(len(markers) == MARKER_BYTES and len(target) >= MARKER_BYTES, "Truncated map marker table.")
    return markers + target[MARKER_BYTES:]


def upgrade_conditions(records):
    """Event rows of the oldest maps, rewritten as Stronghold 1 itself does when it loads them.

    Twenty on/off numbers came first and twenty limits after them. Later maps keep both in one
    number per condition. Left alone, no condition counts as set and the event fires at once.
    """
    target = bytearray(records)
    for start in range(0, len(records), SOURCE_STRIDE):
        if struct.unpack_from("<i", records, start + 8)[0] != EVENT:
            continue
        switches = struct.unpack_from("<20i", records, start + 28)
        limits = struct.unpack_from("<20I", records, start + 28 + 80)
        struct.pack_into("<40I", target, start + 28, *(limit & 0xFFFFFF | bool(on) << 24 for on, limit in zip(switches, limits)), *[0] * 20)
    return bytes(target)


def transport_events(count_payload, records):
    """Return (target records, Counter of row kinds, message uses)."""
    _need(len(count_payload) == 4 and len(records) == EVENT_CAPACITY * SOURCE_STRIDE, "Unexpected source event table.")
    count, = struct.unpack("<i", count_payload)
    _need(0 <= count <= EVENT_CAPACITY, "Source event count exceeds the table.")
    target, kinds, messages = bytearray(EVENT_CAPACITY * TARGET_STRIDE), Counter(), []
    for index in range(count):
        row = records[index * SOURCE_STRIDE:(index + 1) * SOURCE_STRIDE]
        kind, = struct.unpack_from("<i", row, 8)
        _need(kind in (INVASION, MESSAGE, EVENT), f"Event {index + 1} has unknown type {kind}.")
        start = index * TARGET_STRIDE
        if kind == INVASION:
            # The 17th source slot has no troop in Stronghold 1; Crusader uses it for Arabian bowmen.
            _need(not any(row[84:88]), f"Invasion {index + 1} uses an unnamed troop slot.")
            target[start:start + 84] = row[:84]
            target[start + 152:start + 172] = row[88:108]
        else:
            target[start:start + SOURCE_STRIDE] = row
        kinds[{INVASION: "invasion", MESSAGE: "message", EVENT: "event"}[kind]] += 1
        data, action = struct.unpack_from("<2i", row, 16)
        if kind == MESSAGE:
            messages.append((index, "message", data))
        elif kind == EVENT and action in LIBRARY_ACTIONS:
            messages.append((index, LIBRARY_ACTIONS[action], data))
    return bytes(target), kinds, messages


def prepare_ale_delivery(count, records, markers, point):
    """Add the two dormant allied groups for the first campaign's eighth map.

    The caller authenticates the source and verifies the projected walkable
    entry. This step does not collect ale, schedule troops or award credit.
    All authored records retain their bytes and relative order.
    """
    _need(count == struct.pack("<I", 23) and len(records) == EVENT_CAPACITY * TARGET_STRIDE
          and not any(records[23 * TARGET_STRIDE:]), "Expected the untouched mission8 timeline.")
    _need(len(markers) >= MARKER_BYTES and not any(markers[:MARKER_BYTES]), "Expected empty mission8 markers.")

    def event(slot, month, year, action, repeat, conditions):
        row = bytearray(TARGET_STRIDE)
        struct.pack_into("<7I", row, 0, month, year, EVENT, 0, 0, action, 1 | (repeat << 24))
        for condition, value in conditions.items():
            struct.pack_into("<I", row, 28 + 4 * condition, (1 << 24) | value)
        _need(records[slot * TARGET_STRIDE:(slot + 1) * TARGET_STRIDE] == row,
              f"Unexpected mission8 event in slot {slot}.")
        return row

    ale = (14 << 16) | 20
    event(15, 11, 1134, SPECIAL1, 10, {7: ale})
    event(17, 11, 1134, 0, 0, {7: ale, 8: 0})
    automatic = event(20, 5, 1500, SPECIAL1, 10, {0: 0})
    groups = bytearray()
    for preset in (2, 10):  # Twenty archers, then twenty spearmen, both at marker one.
        struct.pack_into("<2I", automatic, 16, (preset << 16) | 1, 32)
        groups.extend(automatic)
    split = 21 * TARGET_STRIDE
    return {EVENT_COUNT: struct.pack("<I", 25),
            EVENT_RECORDS: records[:split] + bytes(groups) + records[split:-len(groups)],
            MAP_MARKERS: MARKER_ROW.pack(*point, 1) + markers[MARKER_ROW.size:]}


def campaign_specials(count, records):
    """Identify campaign hooks in a validated target timeline before native sorting.

    Standalone invasions can mark SPECIAL1 done without running the original
    campaign action. Its role depends on the mission, even within the same map.
    Offset 20 in an invasion instead contains the first troop count.
    """
    for slot in range(count):
        month, year, kind, _, _, action = struct.unpack_from("<6i", records, slot * TARGET_STRIDE)
        if kind == EVENT and action == SPECIAL1:
            yield dict(slot=slot, action=action, year=year, month=month)


def transport_buildings(payload):
    """Return (target availability, whether only the wooden barracks was allowed)."""
    _need(len(payload) == EXTENTS[BUILDINGS], "Unexpected building availability table.")
    source, target = struct.unpack("<100h", payload), [0] * 100
    target[:WATER_POT] = source[:WATER_POT]
    target[WATER_POT + 1:SOURCE_BUILDINGS + 1] = source[WATER_POT:SOURCE_BUILDINGS]
    wooden_only = bool(source[WOODEN_BARRACKS] and not source[STONE_BARRACKS])
    if wooden_only:
        target[STONE_BARRACKS] = 1
    target[WOODEN_BARRACKS] = 0
    return struct.pack("<100h", *target), wooden_only


def _event(month, year, action, condition):
    row = bytearray(SOURCE_STRIDE)
    struct.pack_into("<3i2h2ih2B", row, 0, month, year, EVENT, 0, 0, 0, action, 1, 0, 0)
    row[28 + 4 * condition + 3] = 1
    return bytes(row)


def defend_siege(sections):
    """Turn an authored siege into the defence of its castle, as source event sections.

    Crusader's menus start no sieges. In every Stronghold 1 siege player one
    owns the castle and the attackers exist only as a troop list, so that list
    becomes an invasion at the start date. Most original sieges with events use
    the same two: lose when the lord dies, and win from the next month when no
    enemy is left. A siege without its own win or loss gets those.
    """
    year, = struct.unpack("<i", sections[1056])
    month, = struct.unpack("<i", sections[1057])
    troops = struct.unpack("<10i", sections[START_TROOPS])
    engines = struct.unpack("<6i", sections[SIEGE_EQUIPMENT])
    if not any(troops + engines):
        return sections, False
    sizes = [0] * 17
    sizes[:9], sizes[14] = troops[:9], troops[9]
    # Section 1067 lists type 58 before 59. Both games' invasion records
    # put 59 in slot 11 and 58 in slot 12. Only a newly built wave needs
    # this translation. Authored events and the assault roster keep their order.
    for slot, amount in zip((9, 10, 12, 11, 13, 15), engines):
        sizes[slot] = amount
    invasion = bytearray(SOURCE_STRIDE)
    struct.pack_into("<3i2h18i", invasion, 0, month, year, INVASION, 0, 0, sum(sizes), *sizes)
    struct.pack_into("<i", invasion, 92, year)
    count, = struct.unpack("<i", sections[EVENT_COUNT])
    rows = [bytes(invasion)] + [sections[EVENT_RECORDS][i * SOURCE_STRIDE:(i + 1) * SOURCE_STRIDE] for i in range(count)]
    actions = {struct.unpack_from("<i", row, 20)[0] for row in rows if struct.unpack_from("<i", row, 8)[0] == EVENT}
    if not actions & {1, 27}:
        rows.append(_event(month, year, 1, LORD_KILLED))
    if not actions & {0, 26}:
        rows.append(_event((month + 1) % 12, year + (month + 1) // 12, 0, NO_ENEMY_ON_MAP))
    rows.sort(key=lambda row: (struct.unpack_from("<i", row, 4)[0], struct.unpack_from("<i", row, 0)[0]))
    _need(len(rows) <= EVENT_CAPACITY, "The siege has no room for its attackers.")
    return {**sections, START_TROOPS: bytes(40), SIEGE_EQUIPMENT: bytes(24), EVENT_COUNT: struct.pack("<i", len(rows)),
            EVENT_RECORDS: b"".join(rows).ljust(EVENT_CAPACITY * SOURCE_STRIDE, b"\0")}, True


def attack_siege(sections):
    """Use the same opening rules as Crusader's single-castle assault invasions.

    The converter places the roster on the ground. Leaving it in the starting
    tables or also creating a wave would give the wrong player an extra army.
    Refuse other scripting rather than dropping or inverting custom events.
    """
    count, = struct.unpack("<i", sections[EVENT_COUNT])
    _need(count in (0, 2), "Expected an unscripted siege or a defence win/loss pair.")
    if count:
        rules = set()
        for index in range(count):
            row = struct.unpack_from("<47I", sections[EVENT_RECORDS], index * SOURCE_STRIDE)
            active = [(slot, value) for slot, value in enumerate(row[7:]) if value >> 24]
            _need(row[2] == EVENT and len(active) == 1 and active[0][1] == 1 << 24,
                  "Unsupported scripted siege. Cannot infer attack objectives.")
            rules.add((row[5], active[0][0]))
        _need(rules == {(1, LORD_KILLED), (0, NO_ENEMY_ON_MAP)}, "Unsupported defence objectives.")
    counts = struct.unpack("<10i", sections[START_TROOPS]) + struct.unpack("<6i", sections[SIEGE_EQUIPMENT])
    _need(min(counts) >= 0 and 0 < sum(counts) < 10_000, "Invalid or empty siege assault force.")
    roster = {kind: n for kind, n in zip(ASSAULT_KINDS, counts) if n}
    year, = struct.unpack("<i", sections[1056])
    month, = struct.unpack("<i", sections[1057])
    rows = _event(month, year, 1, NO_PEOPLE_LEFT) + _event(month, year, 0, ENEMY_LORD_KILLED)
    return {**sections, START_TROOPS: bytes(40), SIEGE_EQUIPMENT: bytes(24), EVENT_COUNT: struct.pack("<i", 2),
            EVENT_RECORDS: rows.ljust(EXTENTS[EVENT_RECORDS], b"\0")}, roster


def transport(sections, *, siege=False, attack=False):
    """Map source sections {id: bytes} to Crusader replacements plus a report."""
    absent = [identity for identity in LATER_SECTIONS if identity not in sections]
    for identity, size in EXTENTS.items():
        _need(identity in absent or len(sections.get(identity, b"")) == size, f"Source section {identity} is missing or resized.")
    defended = False
    if absent:
        sections = {**sections, EVENT_RECORDS: upgrade_conditions(sections[EVENT_RECORDS])}
    if attack:
        _need(siege, "Only a single-player siege can be converted for the attacking side.")
        sections, roster = attack_siege(sections)
    elif siege:
        sections, defended = defend_siege(sections)
    replacements = {identity: bytes(sections[identity]) for identity in SAME_LAYOUT if identity not in absent}
    replacements[EVENT_COUNT] = bytes(sections[EVENT_COUNT])
    replacements[EVENT_RECORDS], kinds, messages = transport_events(sections[EVENT_COUNT], sections[EVENT_RECORDS])
    replacements[START_TROOPS] = sections[START_TROOPS] + bytes(40)
    replacements[SIEGE_EQUIPMENT] = sections[SIEGE_EQUIPMENT] + bytes(4)
    replacements[BUILDINGS], wooden_only = transport_buildings(sections[BUILDINGS])
    replacements[MERCENARIES] = bytes(14)  # Stronghold 1 has no mercenaries.
    report = {"timeline": dict(kinds), "silent_messages": messages,
              "stone_barracks_for_wooden": wooden_only, "defaulted_sections": absent,
              "siege_as_defence": defended}
    specials = list(campaign_specials(sum(kinds.values()), replacements[EVENT_RECORDS]))
    if specials:
        report["unhandled_campaign_actions"] = specials
    if attack:
        report["attack_roster"] = roster
    return replacements, report


def read_header(path):
    """Map kind, players and multiplayer flag from the directory both games share."""
    data = Path(path).read_bytes()

    def word(offset):
        _need(0 <= offset <= len(data) - 4, "Map directory is truncated.")
        return struct.unpack_from("<i", data, offset)[0]
    radar = word(4)
    _need(word(0) < 0 and 0 < radar < len(data), "Not a Stronghold map directory.")
    offset = 8 + radar
    for _ in range(2):  # mission text, then the save time and checksum
        size = word(offset)
        _need(size > 0, "Map directory has no mission fields.")
        offset += 4 + size
    size = word(offset)
    _need(size >= 28, "Map directory has no map type.")
    map_type, players = word(offset + 4), word(offset + 28)
    offset += 32
    size = word(offset)
    _need(size >= 8, "Map directory has no mission kind.")
    kind = word(offset + 8)
    _need(0 <= kind < len(KINDS), f"Unknown mission kind {kind}.")
    return {"kind": KINDS[kind], "multiplayer": map_type != 0, "players": players}
