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
EVENT_TAGS = (scenario.EVENT_COUNT, scenario.EVENT_RECORDS, saved.CONDITION_RESULTS)
TAGS = (*EVENT_TAGS, scenario.MAP_MARKERS, BUILDINGS, UNITS)


def event_state(sections):
    timeline = saved.timeline(sections[scenario.EVENT_COUNT], sections[scenario.EVENT_RECORDS])
    results = saved.condition_results(sections[saved.CONDITION_RESULTS], timeline["count"])
    return {"timeline": timeline, "condition_results": results}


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
        **event_state(sections),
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
                     "submode": state["submode"], "outcomes": list(terminal)}
            game.save(work / ("first.sav" if tick == 1 else "last.sav"))
            if tick == 1:
                first = point
            last = point
        if terminal:
            break
    return {"first": first, "last": last, "calendar": transitions}


def validate(path, ticks):
    """Reject two equally incomplete receipts before examining either save."""
    def integers(values, size):
        return isinstance(values, list) and len(values) == size and all(type(v) is int for v in values)

    need(isinstance(path, dict), "Missing post-checkpoint observation.")
    first, last, dates = (path.get(key) for key in ("first", "last", "calendar"))
    for point in (first, last):
        need(isinstance(point, dict) and set(point) == {"tick", "date", "goods", "submode", "outcomes"}
             and type(point["tick"]) is int and type(point["submode"]) is int
             and integers(point["date"], 2) and integers(point["goods"], 24)
             and isinstance(point["outcomes"], list)
             and all(value in ("victory", "defeat") for value in point["outcomes"])
             and len(set(point["outcomes"])) <= 1, "Invalid post-checkpoint point or contradictory outcomes.")
    end = last["tick"]
    need(first["tick"] == 1 and 1 <= end <= ticks and (end == ticks or last["outcomes"])
         and (first == last if end == 1 else not first["outcomes"]), "Incomplete post-checkpoint observation.")
    need(isinstance(dates, list) and 0 < len(dates) <= end and all(integers(row, 3) for row in dates)
         and dates[0] == [1, *first["date"]] and dates[-1][1:] == last["date"] and dates[-1][0] <= end
         and all(a[0] < b[0] and a[1:] != b[1:] for a, b in zip(dates, dates[1:])),
         "Invalid post-checkpoint calendar.")


def read_points(folder, path):
    def read(label):
        return {**path[label], **describe(saved.read_save(folder / (label + ".sav"), *TAGS))}

    first = read("first")
    return {"first": first, "last": first if path["last"]["tick"] == 1 else read("last")}


def compare(work, reference, replay, ticks):
    """Require complete observations before comparing. Do not infer the cause of a difference."""
    for path in (reference, replay):
        validate(path, ticks)
    original = event_state(saved.read_save(work / "saved-game.sav", *EVENT_TAGS))
    baseline = original["timeline"]
    report = {"ticks_requested": ticks, "checkpoint_timeline": baseline,
              "checkpoint_condition_results": original["condition_results"],
              "calendar": {"uninterrupted": reference["calendar"], "reloaded": replay["calendar"]}}
    matches = reference["calendar"] == replay["calendar"]
    before = read_points(work, reference)
    after = read_points(work / "resumed", replay)
    for label in ("first", "last"):
        left, right = before[label], after[label]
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
