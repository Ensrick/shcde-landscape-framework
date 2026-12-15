"""Paired post-checkpoint observations for the private Crusader play checker.

The two workers stop on the same tick budget or their first outcome. Capture
the *first* step on both paths because loading itself returns no PlayState.
An identical sample is evidence only for the fields examined at that step.
"""
from collections import Counter
import hashlib
import json
import struct

import sh1de_checkpoint as saved
import sh1de_scenario_transport as scenario
from shcde_native_replay import need


BUILDINGS, UNITS = 4013, 3015
SITE_BYTES, ACTOR_BYTES = 812, 1168
TAGS = (scenario.EVENT_COUNT, scenario.EVENT_RECORDS, scenario.MAP_MARKERS, BUILDINGS, UNITS)


def digest(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("ascii")).hexdigest()


def describe(sections):
    """Inspect native gameplay saves, not a source editor table or a Unity object."""
    buildings = sections[BUILDINGS]
    units = sections[UNITS]
    markers = sections[scenario.MAP_MARKERS]
    need(len(buildings) == 4000 * SITE_BYTES and len(units) == 10000 * ACTOR_BYTES
         and len(markers) >= scenario.MARKER_BYTES, "Unsupported gameplay save tables.")
    sites = []
    for base in range(0, len(buildings), SITE_BYTES):
        status, kind, owner = struct.unpack_from("<2H2xH", buildings, base + 0xD0)
        if status == 2:
            x, y = struct.unpack_from("<2H", buildings, base + 0xEE)
            sites.append((kind, owner, x, y))

    # Skip reserved slot zero. Slot, global ID and controller distinguish
    # replacements even when two actors have identical graphics and position.
    actors, positions, health = [], [], []
    for slot in range(1, 10000):
        base = slot * ACTOR_BYTES
        status, kind, owner, identity, x, y = struct.unpack_from("<2H6xBxI40x2H", units, base + 140)
        hp, = struct.unpack_from("<i", units, base + 968)
        if status == 2 and kind and hp > 0:
            actors.append((slot, identity, kind, owner))
            positions.append((slot, x, y))
            health.append((slot, hp))

    return {
        "timeline": saved.timeline(sections[scenario.EVENT_COUNT], sections[scenario.EVENT_RECORDS]),
        "markers": hashlib.sha256(markers[:scenario.MARKER_BYTES]).hexdigest(),
        "building_sites": {"count": len(sites), "sha256": digest(sorted(sites))},
        "actor_identities": {"count": len(actors), "sha256": digest(actors),
                             "by_kind": dict(sorted(Counter(row[2] for row in actors).items()))},
        "actor_positions": digest(positions), "actor_health": digest(health),
    }


def observe(game, work, ticks):
    """Follow exactly ticks after saving or loading, with no warm-up or new orders."""
    first = last = previous = None
    transitions = []
    for tick in range(1, ticks + 1):
        state = game.step()
        if previous is None or state["date"] != previous:
            transitions.append([tick, *state["date"]])
            previous = state["date"]
        terminal = state["outcomes"]
        if tick in (1, ticks) or terminal:
            point = {"tick": tick, "date": list(previous), "goods": game.inventory(),
                     "outcome": terminal[0] if terminal else None}
            game.save(work / ("first.sav" if tick == 1 else "last.sav"))
            if tick == 1:
                first = point
            last = point
        if terminal:
            break
    return {"first": first, "last": last, "calendar": transitions}


def read_point(folder, position, point):
    name = "first.sav" if point["tick"] == 1 else "last.sav"
    need(position != "first" or point["tick"] == 1, "Missing first post-checkpoint tick.")
    return {**point, **describe(saved.read_save(folder / name, *TAGS))}


def compare(work, reference, replay, ticks):
    """Require complete observations before comparing. Do not infer the cause of a difference."""
    for path in (reference, replay):
        need(path["first"]["tick"] == 1 and 1 <= path["last"]["tick"] <= ticks
             and (path["last"]["tick"] == ticks or path["last"]["outcome"] in ("victory", "defeat")),
             "Incomplete post-checkpoint observation.")
    original = saved.read_save(work / "saved-game.sav", scenario.EVENT_COUNT, scenario.EVENT_RECORDS)
    baseline = saved.timeline(original[scenario.EVENT_COUNT], original[scenario.EVENT_RECORDS])
    report = {"ticks_requested": ticks, "checkpoint_timeline": baseline,
              "calendar": {"uninterrupted": reference["calendar"], "reloaded": replay["calendar"]}}
    matches = reference["calendar"] == replay["calendar"]
    for label in ("first", "last"):
        left = read_point(work, label, reference[label])
        right = read_point(work / "resumed", label, replay[label])
        differences = sorted(k for k in left if left[k] != right[k])
        report[label] = {"uninterrupted": left, "reloaded": right, "differences": differences,
                         "timeline_difference": saved.compare_timeline(left["timeline"], right["timeline"])}
        matches = matches and not differences
        if label == "last":
            report["since_checkpoint"] = {
                "uninterrupted": saved.compare_timeline(baseline, left["timeline"]),
                "reloaded": saved.compare_timeline(baseline, right["timeline"])}
    report["observations_match"] = matches
    return report
