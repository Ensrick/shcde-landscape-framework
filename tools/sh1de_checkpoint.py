"""Read isolated single-player Crusader saves and compare persisted scenario rows.

The saved timeline is independent of drawing notifications and outcomes. A
changed row establishes only a change in stored state, not its gameplay effect.
"""
import hashlib
import io
from pathlib import Path
import struct

import sh1de_scenario_transport as scenario
import shcde_map_rewrite as rewrite


LIMIT = 16 * 1024 * 1024
CONDITION_RESULTS = 1064
_RESULT_ROW = struct.Struct("<40I")


def read_save(path, *tags):
    """Read requested sections from one bounded worker-owned invasion save.

    The map reader deliberately refuses restart data. Validate the invasion
    envelope and expose an empty restart field in memory only. Keep section
    offsets relative to the unchanged directory and verify compressed CRCs.
    """
    with Path(path).open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if not 8 <= len(data) <= LIMIT:
        raise ValueError("Invalid invasion save length.")
    at = 4
    for _ in range(6):
        size, = struct.unpack_from("<I", data, at)
        at += 4 + size
        if at > len(data) - 4:
            raise ValueError("Truncated save preamble.")
    length, = struct.unpack_from("<I", data, at)
    if not 12 < length <= 4096 or at + length + 8 >= len(data):
        raise ValueError("Unexpected restart field.")
    header = struct.unpack_from("<BiBBBi", data, at + 4)
    if header != (5, 1, 0, 0, 0, length - 12) or data[at + length + 4:at + length + 8] != bytes(4):
        raise ValueError("Unexpected invasion restart data.")
    normalized = data[:at] + bytes(4) + data[at + length + 8:]
    stream = io.BytesIO(normalized)
    layout = rewrite.inspect_stream(stream, len(normalized))
    return {tag: rewrite._read(stream, rewrite._row(layout, tag), LIMIT)[0] for tag in dict.fromkeys(tags)}


def timeline(count_payload, records):
    """Describe sections 1062 and 1063. Slots and months are zero-based.

    Each date is the row's scheduled [year, month], not the game clock.
    Flags are the two raw words at offsets 12 and 14. Only type 3 stores a
    repeat interval and remaining count at 26 and 27. Other kinds use the
    same region for different payloads, including invasion troop counts.
    """
    stride = scenario.TARGET_STRIDE
    if len(count_payload) != 4 or len(records) != scenario.EVENT_CAPACITY * stride:
        raise ValueError("Unexpected Crusader timeline section length.")
    count, = struct.unpack("<I", count_payload)
    if count > scenario.EVENT_CAPACITY:
        raise ValueError("Saved event count exceeds the table.")
    rows = []
    for slot in range(count):
        raw = records[slot * stride:(slot + 1) * stride]
        month, year, kind, flag12, flag14, data = struct.unpack_from("<3i2Hi", raw)
        row = {"slot": slot, "kind": kind, "date": [year, month], "flags": [flag12, flag14]}
        # Retain kind, conditions, interval and every opaque byte in the
        # matching key. Exclude only the date, flags and remaining repeats.
        if kind == scenario.EVENT:
            action, = struct.unpack_from("<i", raw, 20)
            row.update(action=action, data=data, repeat_interval=raw[26], repeat_count=raw[27])
            payload = raw[16:27] + raw[28:]
        else:
            payload = raw[16:]
            if kind == scenario.INVASION:
                row["troop_count"] = data
            elif kind == scenario.MESSAGE:
                row["message_id"] = data
        row["payload_sha256"] = hashlib.sha256(raw[8:12] + payload).hexdigest()
        rows.append(row)
    return {"count": count, "sha256": hashlib.sha256(records).hexdigest(),
            "tail_sha256": hashlib.sha256(records[count * stride:]).hexdigest(), "rows": rows}


def condition_results(payload, count):
    """Nonzero [event slot, condition index, raw result] entries in a gameplay save.

    Section 1064 is separate from the event definitions. A cleared or
    updated objective can change here while the scheduled rows still match.
    Compare only active slots, without assuming every result is a Boolean.
    """
    if not 0 <= count <= scenario.EVENT_CAPACITY or len(payload) != scenario.EVENT_CAPACITY * _RESULT_ROW.size:
        raise ValueError("Unexpected Crusader condition results table.")
    return [[slot, index, value] for slot in range(count)
            for index, value in enumerate(_RESULT_ROW.unpack_from(payload, slot * _RESULT_ROW.size)) if value]


def compare_timeline(before, after):
    """Compare two timeline() results without assuming slots stay fixed.

    Only unique payloads on both sides are paired. A pair can move, change
    its date or repeat count, and change flags in the same comparison.
    'unchanged' counts pairs with none of those changes. 'identical' tests
    the complete table and count even if some identities are ambiguous.
    """
    def groups(table):
        result = {}
        for row in table["rows"]:
            result.setdefault(row["payload_sha256"], []).append(row)
        return result

    old, new = groups(before), groups(after)
    report = {"before_count": before["count"], "after_count": after["count"],
              "identical": before["count"] == after["count"] and before["sha256"] == after["sha256"],
              "tail_unchanged": before["tail_sha256"] == after["tail_sha256"],
              "unchanged": 0, "moved": [], "rescheduled": [], "flag_changes": [],
              "unmatched": {"before": [], "after": []}, "ambiguous": []}
    for identity in dict.fromkeys((*old, *new)):
        left, right = old.get(identity, []), new.get(identity, [])
        if not left or not right:
            report["unmatched"]["before"].extend(r["slot"] for r in left)
            report["unmatched"]["after"].extend(r["slot"] for r in right)
            continue
        if len(left) != 1 or len(right) != 1:
            report["ambiguous"].append({"before": [r["slot"] for r in left], "after": [r["slot"] for r in right]})
            continue
        a, b = left[0], right[0]
        if a == b:
            report["unchanged"] += 1
            continue
        pair = {"before": a["slot"], "after": b["slot"]}
        if a["slot"] != b["slot"]:
            report["moved"].append([a["slot"], b["slot"]])
        if a["date"] != b["date"] or a.get("repeat_count") != b.get("repeat_count"):
            report["rescheduled"].append({**pair, "from_date": a["date"], "to_date": b["date"],
                                          "from_repeat": a.get("repeat_count"), "to_repeat": b.get("repeat_count")})
        if a["flags"] != b["flags"]:
            report["flag_changes"].append({**pair, "from_flags": a["flags"], "to_flags": b["flags"]})
    return report
