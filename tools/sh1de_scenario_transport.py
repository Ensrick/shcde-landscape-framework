"""Carry a whole Stronghold 1 scenario into Crusader's section layouts.

Pure byte transport: no native code, no file writes. The layouts below were
measured by setting one field at a time in both native editors and reading the
saved sections back, and by comparing the managed record definitions:

* starting date, goods, popularity, traded goods, the special start and the
  troop and weapon flags share one layout;
* event and message records keep their 188 bytes and gain 40 zero bytes;
* invasion records do NOT: 17 troop slots became 33, so every later field moved;
* the building list gained the water pot at slot 29, which shifts the rest, and
  slot 12 (the wooden barracks) became the mercenary post.
"""
from collections import Counter
from pathlib import Path
import struct

EVENT_CAPACITY, SOURCE_STRIDE, TARGET_STRIDE = 200, 188, 228
EVENT_COUNT, EVENT_RECORDS = 1062, 1063
START_TROOPS, SIEGE_EQUIPMENT, BUILDINGS, MERCENARIES = 1059, 1067, 1073, 1102
# special start, year, month, goods, popularity, traded goods, troops, crossbow, sword, pike
SAME_LAYOUT = {1074: 4, 1056: 4, 1057: 4, 1058: 100, 1061: 4, 1065: 100, 1085: 14, 1086: 2, 1087: 2, 1088: 2}
EXTENTS = {**SAME_LAYOUT, START_TROOPS: 40, SIEGE_EQUIPMENT: 24, BUILDINGS: 200,
           EVENT_COUNT: 4, EVENT_RECORDS: EVENT_CAPACITY * SOURCE_STRIDE}
# Map versions before the troop and weapon flags allowed everything, which is Crusader's blank default.
LATER_SECTIONS = (1085, 1086, 1087, 1088)
SOURCE_SECTIONS = tuple(sorted(EXTENTS))

INVASION, MESSAGE, EVENT = 1, 2, 3
# Crusader has no mission message library, so these show no text and play no speech there.
LIBRARY_ACTIONS = {2: "message", 26: "win message", 27: "lose message"}
WOODEN_BARRACKS, STONE_BARRACKS, WATER_POT, SOURCE_BUILDINGS = 12, 13, 29, 64
LORD_KILLED, NO_ENEMY_ON_MAP = 2, 8
KINDS = ("siege", "invasion", "economic", "free build")


def _need(condition, message):
    if not condition:
        raise ValueError(message)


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
    for slot, amount in zip((9, 10, 11, 12, 13, 15), engines):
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


def transport(sections, *, siege=False):
    """Map source sections {id: bytes} to Crusader replacements plus a report."""
    absent = [identity for identity in LATER_SECTIONS if identity not in sections]
    for identity, size in EXTENTS.items():
        _need(identity in absent or len(sections.get(identity, b"")) == size, f"Source section {identity} is missing or resized.")
    defended = False
    if absent:
        sections = {**sections, EVENT_RECORDS: upgrade_conditions(sections[EVENT_RECORDS])}
    if siege:
        sections, defended = defend_siege(sections)
    replacements = {identity: bytes(sections[identity]) for identity in SAME_LAYOUT if identity not in absent}
    replacements[EVENT_COUNT] = bytes(sections[EVENT_COUNT])
    replacements[EVENT_RECORDS], kinds, messages = transport_events(sections[EVENT_COUNT], sections[EVENT_RECORDS])
    replacements[START_TROOPS] = sections[START_TROOPS] + bytes(40)
    replacements[SIEGE_EQUIPMENT] = sections[SIEGE_EQUIPMENT] + bytes(4)
    replacements[BUILDINGS], wooden_only = transport_buildings(sections[BUILDINGS])
    replacements[MERCENARIES] = bytes(14)  # Stronghold 1 has no mercenaries.
    return replacements, {"timeline": dict(kinds), "silent_messages": messages,
                          "stone_barracks_for_wooden": wooden_only, "defaulted_sections": absent,
                          "siege_as_defence": defended}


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
