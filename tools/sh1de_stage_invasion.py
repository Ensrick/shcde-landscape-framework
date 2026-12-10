"""Prepare a verified invasion map and placement plan for native replay.

Use a clean native Crusader invasion with the explicitly selected active size. The generated map
contains the qualified height, visual terrain, starting gold and objective
layers. Apply the emitted terrain and placement replay in Crusader before gameplay testing.
"""
import argparse
import json
from pathlib import Path
import struct
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sh1de_gold_objectives as objectives
import sh1de_height_transfer as height
from sh1de_keep_plan import plan_placements
import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader, encode_dcl_runs
from sh1de_sea_plan import SeaPlan, prepare_sea_replay
from sh1de_river_plan import prepare_river
from sh1de_rocky_plan import prepare_rocky
import sh1de_terrain_transfer as terrain
import shcde_map_rewrite as crusader
from sh1de_archer_plan import prepare_archer


def _require_empty_source_unit_tables(source, source_signature):
    # The native v202 300/400 controls have these same packed extents.
    # Check the index and both record views so an empty index cannot hide units.
    unit_sections = ((1010, 160_800), (1015, 1_566_000), (2015, 3_132_000))
    if maps.signature(source.lstat()) != source_signature:
        raise ValueError("The Stronghold map changed before checking source units.")
    with SectionReader(source, max_output_bytes=3_132_000) as reader:
        if reader.directory_version != 202:
            raise ValueError("Source unit validation requires Stronghold map version 202.")
        declared = {row.section_id: row.uncompressed_bytes for row in reader.sections}
        for section_id, extent in unit_sections:
            if declared.get(section_id) != extent:
                raise ValueError(f"Expected the verified source unit section {section_id}.")
            section = reader.read(section_id)
            if not section.crc_verified or len(section.data) != extent:
                raise ValueError(f"Source unit section {section_id} lacks its verified payload.")
            if section.data.count(b"\0") != extent:
                raise ValueError(f"Source contains units or unqualified unit records in section {section_id}.")
    if maps.signature(source.lstat()) != source_signature:
        raise ValueError("The Stronghold map changed while checking source units.")


def _stage_stonewall_surface(template, heights, visual_types, placement_plan):
    walls = placement_plan["recognized_stonewalls"]
    if not walls:
        return []

    def read_cell_layer(section, width):
        size = height.TARGET_CELLS * width
        data, info = crusader.read_section(template, section, max_section_bytes=size, with_info=True)
        if len(data) != size or not info["crc_verified"]:
            raise ValueError("The template is missing a verified native wall placement layer.")
        return data

    flags = read_cell_layer(3003, 4)
    wall_tiles = read_cell_layer(3006, 1)
    buildings = read_cell_layer(3012, 2)
    wall_owners = read_cell_layer(3043, 1)
    staged = bytearray(heights[3005])

    def tile_state(index):
        return (struct.unpack_from("<I", flags, index * 4)[0], staged[index], wall_tiles[index],
                struct.unpack_from("<H", buildings, index * 2)[0], visual_types[index],
                wall_owners[index], heights[3045][index])

    resets = []
    for wall in walls:
        x, y = wall["x"] + 200, wall["y"] + 200
        index = height.crusader_cell_ordinal(x, y)
        if tile_state(index) != (0x8000, 98, 0, 0, 0, 0, 8):
            raise ValueError("The wall needs a flat, unoccupied native template surface.")
        # Section 3005 includes the source wall height. The target editor
        # adds that height while placing the wall on its native base surface.
        staged[index] = 8
        adjacent = (height.crusader_cell_ordinal(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
        if any(tile_state(cell) != (0x8000, 8, 0, 0, 0, 0, 8) for cell in adjacent):
            raise ValueError("The wall's neighboring tiles differ from the qualified native surface.")
        resets.append({"x": x, "y": y, "prepared_height": 8, "expected_wall_height": 98})
    heights[3005] = bytes(staged)
    return resets


def stage_invasion(source, template, output, *, protected_roots=(), active_size=400, _allow_standing_archer=False):
    """Publish one new intermediate map for a separately validated native replay.

    Inputs must stay fixed through preparation and writing. No live-game
    paths are written. The caller provides a clean native invasion template
    and owns the execution and verification of the returned placement steps.
    """
    if type(active_size) is not int or active_size not in (300, 400):
        raise ValueError("Invasion conversion supports only active sizes 300 and 400.")
    if type(_allow_standing_archer) is not bool:
        raise ValueError("Select the explicit standing-Archer role with a boolean.")
    size_options = {"active_size": active_size} if active_size != 400 else {}
    source = maps.plain(Path(source))
    template = maps.plain(Path(template))
    if any(Path(path).suffix.casefold() != ".map" for path in (source, template, output)):
        raise ValueError("Select separate source, target template and output .map files.")
    physical = terrain.inspect_physical_terrain(source, **size_options)
    sea = None
    river = None
    rocky = None
    if active_size == 300 and not physical["admitted"]:
        raise terrain.PhysicalTerrainAdmissionError(physical)
    if not physical["admitted"]:
        # Choose one typed family; mixed water and other exclusions never fall
        # through to a different planner or a visual-only conversion.
        counts = physical["unsupported_feature_counts"]
        if physical["refusal_names"] == ["sea"] and counts["sea"] in (1, 3, 5):
            sea = prepare_sea_replay(source, template)
            if sea is None:
                raise ValueError("The source changed during sea placement preparation.")
        elif physical["refusal_names"] == ["river"] and counts["river"] in (1, 3):
            river = prepare_river(source, template)
            if river is None:
                raise ValueError("The source changed during river placement preparation.")
        elif physical["refusal_names"] == ["impassable_bit_0x80"] and counts["impassable_bit_0x80"] == 1:
            rocky = prepare_rocky(source, template)
            if rocky is None:
                raise ValueError("The source changed during rocky placement preparation.")
        else:
            raise terrain.PhysicalTerrainAdmissionError(physical)
    entities = plan_placements(source, **size_options)
    if not entities["plan_available"]:
        raise ValueError(entities["reason"])

    if active_size == 300 and [op["mapper"] for op in entities["native_operations"]] != [60]:
        raise ValueError("Active-300 replay supports only the player-one keep.")

    if sea is not None and (entities["recognized_woodcutters"] or entities["recognized_stonewalls"]):
        raise ValueError("Sea replay is qualified only with the player-one keep placement.")
    if river is not None and (entities["recognized_woodcutters"] or entities["recognized_stonewalls"]):
        raise ValueError("River replay is qualified only with the player-one keep placement.")

    if rocky is not None and [op["mapper"] for op in entities["native_operations"]] != [60]:
        raise ValueError("Rocky replay is qualified only with the player-one keep placement.")

    archer = None
    if _allow_standing_archer:
        # Full conversion owns both later unit workers. Empty ordinary maps get
        # only one complete table scan; a positive result is not unit admission.
        from sh1de_archer_plan import source_has_units
        if source_has_units(source):
            archer = prepare_archer(source, template, entities, active_size=active_size)
    else:
        _require_empty_source_unit_tables(source, tuple(entities["source_signature"]))
    heights, height_info, source_signature, target_signature = height.prepare_heights(source, template, **size_options)
    land, land_info = terrain.prepare_terrain(source, template, **size_options)
    events, event_info, event_source, event_target = objectives.prepare_objectives(
        source, template, include_starting_gold=True, preserve_start_date=True,
        require_matching_starting_goods=True)
    if archer is not None and "dated_timeline" in event_info:
        raise ValueError("Standing-Archer replay does not admit the dated-timeline composition.")
    if "dated_timeline" in event_info and (
            active_size != 400 or not physical["admitted"]
            or [op["mapper"] for op in entities["native_operations"]] != [60]):
        raise ValueError("The qualified dated timeline requires a dry 400-tile map with only the player-one keep.")
    if (physical["source_signature"] != source_signature
            or tuple(entities["source_signature"]) != source_signature
            or land_info["source_signature"] != source_signature or event_source != source_signature
            or land_info["target_signature"] != target_signature or event_target != target_signature
            or (sea is not None and (sea.source_signature != source_signature or sea.target_signature != target_signature))
            or (river is not None and (river.source_signature != source_signature or river.target_signature != target_signature))
            or (rocky is not None and (rocky.source_signature != source_signature or rocky.target_signature != target_signature))):
        raise ValueError("The source or template changed between conversion components.")
    visual_types = land[terrain.TARGET_SECTION]
    surface_resets = _stage_stonewall_surface(template, heights, visual_types, entities)
    water = sea if sea is not None else river
    if water is not None:
        cells = ((water.target_x, water.target_y, water.target_ordinal),) if isinstance(water, SeaPlan) else water.target_cells
        expected_center = (0, 0, 0) if sea is not None else (0, 8, 0)
        for _, _, index in cells:
            if (heights[3005][index], heights[3045][index], visual_types[index]) != expected_center:
                family = "sea" if sea is not None else "river"
                raise ValueError("The transferred " + family + " cell differs from the verified native stroke.")
        # Sea restores both center layers; river restores current height only.
        # Native replay computes coupled fields, never copied source logic.
        for layer in ((3005, 3045) if sea is not None else (3005,)):
            restored = bytearray(heights[layer])
            for _, _, index in cells:
                restored[index] = 8
            heights[layer] = bytes(restored)

    replacements = {}
    for component in (heights, land, events):
        if replacements.keys() & component.keys():
            raise ValueError("Multiple conversion components prepared the same map section.")
        replacements.update(component)

    def check_source():
        if maps.signature(source.lstat()) != source_signature:
            raise ValueError("The Stronghold map changed during conversion.")

    def compress(data):
        check_source()
        encoded = encode_dcl_runs(data, max_input_bytes=height.TARGET_CELLS,
                                  max_output_bytes=height.TARGET_CELLS * 9 // 8 + 16)
        check_source()
        return encoded

    check_source()
    receipt = crusader.rewrite_map(template, output, replacements, compressor=compress,
                                  protected_roots=(*protected_roots, source),
                                  max_section_bytes=height.TARGET_CELLS, expected_signature=target_signature)
    result = {"map": receipt, "height": height_info, "visual_terrain": land_info, "physical_admission": physical,
              "objectives": event_info, "placement_plan": entities,
              "native_surface_resets": surface_resets,
              "native_replay_required": True, "gameplay_verified": False}
    if active_size == 300:
        result["active_size"] = 300
    if sea is not None:
        result["sea_replay"] = sea.as_dict()
    if river is not None:
        result["river_replay"] = river.as_dict()
    if rocky is not None:
        result["rocky_replay"] = rocky.as_dict()
    if archer is not None:
        result["archer_replay"] = archer.as_dict()
    return result


def main(argv=None):
    from local_installer import discover_installs
    from sh1de_output_paths import protected_roots

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--active-size", type=int, choices=(300, 400), default=400)
    args = parser.parse_args(argv)
    try:
        games = discover_installs()
        roots = [Path(path) for path in games.get("sh1de", ())]
        for path in games.get("shcde", ()):
            roots.extend(protected_roots(shc_root=Path(path)))
        receipt = stage_invasion(args.source, args.template, args.output, protected_roots=roots,
                                 active_size=args.active_size)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "output_written": False}))
        return 1
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
