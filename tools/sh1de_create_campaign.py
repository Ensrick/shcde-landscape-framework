"""Create a Landscape Framework invasion manifest in author or stock campaign order."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import struct
import tempfile

import sh1de_campaign as campaign
import sh1de_importer_core as importer
import sh1de_map_inventory as maps
import sh1de_scenario_transport as scenario
import shcde_map_rewrite as crusader
from sh1de_output_paths import bridge, checked_output, protected_roots


# CampaignProfileFiles, CampaignValidation and CampaignInvasionLauncher limits.
MAX_MISSIONS = 512
MAX_MANIFEST_BYTES = 256 * 1024
MAX_ID_LENGTH = 128
MAX_MAP_PATH_LENGTH = 1024
MIN_MAP_BYTES = 35_000
MAX_MAP_BYTES = 9_000_000
# Numbered routes observed in the SH1:DE campaign and extra campaign selectors.
# Progress starts at slot 1. Mission 0, 22 and 30 are outside those selectors.
STOCK_ROUTES = {
    "combat": range(1, 22),
    "economic": range(33, 38),
    "extra-1": range(41, 48),
    "extra-2": range(51, 58),
    "extra-3": range(61, 68),
    "extra-4": range(71, 78),
    "extra-economic": range(81, 88),
}
# SH1:DE StartTrailMission selects sides explicitly. Two maps even share the
# same economic header while asking the player to fight on opposite sides.
STOCK_TRAILS = {
    "historical-trail": (
        ("Dunnottar.map", "defence"), ("Warkworth.map", "attack"), ("Pembroke.map", "attack"),
        ("Warwick.map", "defence"), ("Bodiam.map", "defence"), ("Hastings.map", "attack"),
        ("Chateau Gaillard.map", "attack"), ("Chateau de Coucy.map", "defence"),
        ("Marksburg.map", "attack"), ("Heuneburg.map", "defence"),
    ),
    "noble-trail": (
        ("Castillo de Coca.map", "defence"), ("heidelberg_nobletrail.map", "attack"),
        ("Fougeres.map", "defence"), ("Biskupin.map", "attack"), ("Malbork.map", "attack"),
        ("monteriggioni_nobletrail.map", "defence"), ("Koblenz Stolzanfels.map", "attack"),
        ("Diósgyőr.map", "defence"), ("Fenis.map", "attack"), ("Niedzica.map", "defence"),
    ),
}
_DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                 *(prefix + number for prefix in ("COM", "LPT") for number in "123456789¹²³")}


def _portable_path(value):
    path = bridge.relative_path(value)
    if len(value.encode("utf-16-le")) // 2 > MAX_MAP_PATH_LENGTH:
        raise ValueError("Expected a relative path of at most 1024 UTF-16 code units.")
    for part in path.parts:
        if (part.endswith((".", " ")) or any(char in '<>:"\\|?*' or 127 <= ord(char) <= 159 for char in part)
                or part.split(".", 1)[0].upper() in _DEVICE_NAMES):
            raise ValueError(f"Map path contains an ambiguous, reserved or nonportable component: {part!r}")
    return path


def _stock_missions(parent, route, maps_dir):
    """Resolve exact slot names case-insensitively and retain the spelling on disk."""
    if route in STOCK_ROUTES:
        expected = {f"mission{number}.map": f"mission{number}" for number in STOCK_ROUTES[route]}
    elif route in STOCK_TRAILS:
        expected = {name.lower(): f"{route}-{slot:02d}" for slot, (name, _) in enumerate(STOCK_TRAILS[route], 1)}
    else:
        raise ValueError(f"Unknown stock route: {route}")
    directory = parent if maps_dir == "." else maps.plain(parent / _portable_path(maps_dir))
    found = {}
    for path in directory.iterdir():
        name = path.name.lower()
        if name in expected:
            if name in found:
                raise ValueError(f"Ambiguous stock slot {name}: {found[name]} and {path}")
            found[name] = path
    missing = [name for name in expected if name not in found]
    if missing:
        raise ValueError(f"Missing converted maps for {route}: {', '.join(missing)}")
    return [(mission_id, found[name].relative_to(parent).as_posix()) for name, mission_id in expected.items()]


def _check_trail_side(source, layout, side):
    """Validate the saved castle, army and timeline. Both sides use the same invasion header."""
    def section(tag, expected):
        row = crusader._row(layout, tag)
        if row["uncompressed_bytes"] != expected:
            raise ValueError(f"Unexpected length for trail section {tag}.")
        return crusader._read(source, row, expected)[0]

    # An assault ends on enemy lord death or loss of the player's army. A
    # defence has different objectives and must send one real incoming army.
    attacking = side == "attack"
    expected = ({0: scenario.ENEMY_LORD_KILLED, 1: scenario.NO_PEOPLE_LEFT} if attacking else
                {0: scenario.NO_ENEMY_ON_MAP, 1: scenario.LORD_KILLED})
    count, = struct.unpack("<I", section(scenario.EVENT_COUNT, 4))
    if count != (2 if attacking else 3):
        raise ValueError(f"Unexpected event count for {side}.")
    events = section(scenario.EVENT_RECORDS, scenario.EVENT_CAPACITY * scenario.TARGET_STRIDE)
    month, = struct.unpack("<i", section(1057, 4))
    year, = struct.unpack("<i", section(1056, 4))
    if not 0 <= month < 12:
        raise ValueError("Invalid trail start month.")
    opening = month, year
    # Stock sieges begin with an incoming wave. Waiting for a later wave
    # changes how long the player can prepare before the attack.
    following = (month + 1) % 12, year + (month + 1) // 12
    invasion = False
    for slot in range(count):
        row = struct.unpack_from("<57i", events, slot * scenario.TARGET_STRIDE)
        # The two 16-bit progress fields at offsets 12 and 14 can change
        # independently during play. A stock trail must start with both clear.
        if row[3] != 0:
            raise ValueError(f"Expected an unstarted {side} event in slot {slot + 1}.")
        if row[2] == scenario.INVASION and not attacking and not invasion:
            if row[:2] != opening:
                raise ValueError("Expected the defence invasion at the map start date.")
            if row[4] <= 0 or min(row[5:38]) < 0 or sum(row[5:38]) != row[4]:
                raise ValueError("Expected a nonempty defence invasion with matching troop counts.")
            invasion = True
            continue
        condition = expected.pop(row[5], None)
        active = {i: word for i, word in enumerate(row[7:]) if word >> 24}
        if row[2] != scenario.EVENT or row[6] != 1 or condition is None or active != {condition: 1 << 24}:
            raise ValueError(f"Unexpected {side} objective in event {slot + 1}.")
        due = following if condition == scenario.NO_ENEMY_ON_MAP else opening
        if row[:2] != due:
            raise ValueError(f"Unexpected date for {side} objective in event {slot + 1}.")
    if any(section(scenario.START_TROOPS, 80)) or any(section(scenario.SIEGE_EQUIPMENT, 28)):
        raise ValueError("Unexpected duplicate starting force in a converted siege.")

    # Each stock member has one castle. The editor writes its living keep
    # and lord for P2 on an assault. Unit record zero is reserved.
    castle = 2 if attacking else 1
    buildings = section(4013, 4000 * 812)
    keeps = []
    for start in range(0, len(buildings), 812):
        alive, kind, owner = struct.unpack_from("<HH2xH", buildings, start + 0xD0)
        if alive == 2 and 40 <= kind <= 44:
            keeps.append(owner)
    if keeps != [castle]:
        raise ValueError(f"Expected {side} with one player {castle} keep.")
    units = section(3015, 10_000 * 1168)
    lords, player_troops = [], False
    for start in range(1168, len(units), 1168):
        active, kind = struct.unpack_from("<2H", units, start + 140)
        owner = units[start + scenario.TARGET_UNIT_PLAYER]
        if kind == 55 or kind in scenario.ASSAULT_KINDS:
            hp, = struct.unpack_from("<i", units, start + 968)
            if active != 2 or hp <= 0:
                raise ValueError(f"Expected active, living troops in the {side} map.")
        if kind == 55:
            lords.append(owner)
        if owner == 1 and 22 <= kind <= 28:
            player_troops = True
    if lords != [castle] or (attacking and not player_troops):
        raise ValueError(f"Expected {side} with a player {castle} lord and a playable army.")


def _check_stock_map(source, length, path, side):
    """Require the standalone role on the same bytes we hash."""
    try:
        layout = crusader.inspect_stream(source, length)
        blocks = layout["preamble_block_bytes"]
        header = maps.HeaderReader(source, length)
        # The managed .map reader uses a 250,000 byte prefix. These are the
        # field widths it consumes before it can decide the standalone role.
        mode = 4 + sum(4 + size for size in blocks[:3]) + 4
        role = mode + blocks[3] + 4
        if (4 + sum(4 + size for size in blocks) > 250_000 or blocks[0] < 8 or blocks[1] < 8
                or blocks[2] != 8 or blocks[3] != 28 or blocks[4] < 26
                or header.word(role + 12) != blocks[4] - 26):
            raise ValueError("Unexpected converted map header layout.")
        # Lock type 2 identifies a native campaign mission, which the
        # standalone invasion launcher cannot admit.
        if (header.word(mode) != 0 or header.word(role + 8) == 2
                or (header.word(role), header.word(role + 4)) != (3, 1)):
            raise ValueError("Expected a converted single-player invasion.")
        if side:
            _check_trail_side(source, layout, side)
    except ValueError as error:
        raise ValueError(f"Invalid stock map {path}: {error}") from error
    source.seek(0)


def _map_digest(path, *, stock=False, side=None):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not MIN_MAP_BYTES <= info.st_size <= MAX_MAP_BYTES:
        raise ValueError(f"Expected a regular converted .map between {MIN_MAP_BYTES} and {MAX_MAP_BYTES} bytes: {path}")
    signature = maps.signature(info)
    digest = hashlib.sha256()
    with path.open("rb") as source:
        if maps.signature(os.fstat(source.fileno())) != signature:
            raise OSError(f"Map changed before hashing: {path}")
        # Trail checks seek between sections. Hash the same bounded snapshot so
        # a concurrent edit cannot substitute another side after validation.
        reader = io.BytesIO(source.read(info.st_size)) if side else source
        if stock:
            _check_stock_map(reader, info.st_size, path, side)
        remaining = info.st_size
        while remaining:
            block = reader.read(min(remaining, 64 * 1024))
            if not block:
                raise OSError(f"Map ended during hashing: {path}")
            digest.update(block)
            remaining -= len(block)
        if source.read(1) or maps.signature(os.fstat(source.fileno())) != signature:
            raise OSError(f"Map changed during hashing: {path}")
    if maps.signature(maps.plain(path).lstat()) != signature:
        raise OSError(f"Map changed during hashing: {path}")
    return digest.hexdigest(), signature


def create_campaign(output, campaign_id, missions=None, *, stock_route=None, maps_dir=None, read_only_roots=()):
    """Write one new UTF-8 manifest from explicit pairs or a complete stock route.

    The caller selects preconverted local invasions. Hashing identifies their
    bytes. A stock route also checks the role and structure of each converted
    file. Trails also check the side and objectives. Source provenance and
    playability need separate checks.
    """
    read_only_roots = tuple(read_only_roots)
    output = checked_output(output, read_only_roots)
    if str(output).startswith(("\\\\", "//")) or output.suffix.casefold() != ".json":
        raise ValueError("Choose a fresh local .json manifest.")
    parent = maps.plain(output.parent)
    if not parent.is_dir():
        raise ValueError("The campaign folder must already exist.")
    parent_info = parent.stat()
    parent_id = (parent_info.st_dev, parent_info.st_ino)
    if output.exists():
        raise FileExistsError(f"Campaign manifest already exists: {output}")
    if (stock_route is None) == (missions is None):
        raise ValueError("Choose an explicit mission list or one stock route.")
    if stock_route is not None:
        maps_dir = "." if maps_dir is None else maps_dir
        missions = _stock_missions(parent, stock_route, maps_dir)
    elif maps_dir is not None:
        raise ValueError("--maps-dir requires --stock-route.")
    if not 1 <= len(missions) <= MAX_MISSIONS:
        raise ValueError(f"Supply 1 to {MAX_MISSIONS} ordered missions.")
    if len(campaign_id) > MAX_ID_LENGTH or any(len(mission_id) > MAX_ID_LENGTH for mission_id, _ in missions):
        raise ValueError(f"Campaign and mission IDs may contain at most {MAX_ID_LENGTH} characters.")

    inputs, rows = {}, []
    stock_hashes = {}
    trail = STOCK_TRAILS.get(stock_route)
    for slot, (mission_id, relative) in enumerate(missions):
        relative_path = _portable_path(relative)
        if relative_path.suffix.casefold() != ".map":
            raise ValueError("Expected a relative .map file.")
        path = maps.plain(parent / relative_path)
        if path not in inputs:
            side = trail[slot][1] if trail else None
            inputs[path] = _map_digest(path, stock=stock_route is not None, side=side)
        digest = inputs[path][0]
        if stock_route is not None:
            if digest in stock_hashes:
                raise ValueError(f"Duplicate stock map content in {stock_hashes[digest]} and {relative}.")
            stock_hashes[digest] = relative
        rows.append({"id": mission_id, "map": relative, "sha256": digest})
    definition = campaign.load_manifest({"schema": 1, "campaign_id": campaign_id,
                                         "mission_type": "invasion", "missions": rows})
    data = (json.dumps(definition.as_dict(), indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    if len(data) > MAX_MANIFEST_BYTES:
        raise ValueError("Campaign manifest exceeds the 256 KiB managed reader limit.")

    draft = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", prefix=".campaign-", suffix=".tmp",
                                         dir=parent, delete=False) as stream:
            draft = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if stock_route is not None and _stock_missions(parent, stock_route, maps_dir) != missions:
            raise OSError("Stock map names changed before manifest publication.")
        # A sync can replace bytes while retaining both size and timestamp.
        # Recheck each distinct file once, then check metadata together so
        # changes during a later map's read can still invalidate an earlier one.
        for path, fingerprint in inputs.items():
            if _map_digest(maps.plain(path)) != fingerprint:
                raise OSError(f"Map changed before manifest publication: {path}")
        for path, (_, signature) in inputs.items():
            if maps.signature(maps.plain(path).lstat()) != signature:
                raise OSError(f"Map changed before manifest publication: {path}")
        checked_output(output, read_only_roots)
        current = maps.plain(parent).stat()
        if (current.st_dev, current.st_ino) != parent_id:
            raise OSError("Campaign folder changed before manifest publication.")
        # Publish complete bytes without overwriting a concurrent winner.
        # Windows rename refuses an existing destination. POSIX rename doesn't.
        if os.name == "nt":
            os.rename(draft, output)
            draft = None
        else:
            os.link(draft, output)
    finally:
        if draft is not None:
            draft.unlink(missing_ok=True)
    return {"manifest": str(output), "manifest_sha256": hashlib.sha256(data).hexdigest(),
            "campaign_id": definition.campaign_id, "mission_count": len(rows)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False, epilog=(
        "Supply 1 to 512 missions in play order. IDs use up to 128 ASCII letters, digits or ._-, "
        "beginning with a letter or digit. Use local .map paths relative to the manifest folder "
        "with '/' separators and at most 1024 UTF-16 code units. Maps must be 35,000 to 9,000,000 "
        "bytes. The manifest may be up to 256 KiB. This command hashes already converted maps "
        "without launching them and prints the SHA-256 of the exact written JSON. "
        "Keep the manifest bytes unchanged to retain progress."))
    parser.add_argument("--output", required=True, type=Path, help="Fresh local .json path in an existing author folder.")
    parser.add_argument("--campaign-id", required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--mission", action="append", nargs=2, metavar=("ID", "MAP"),
                           help="Repeat this pair in play order.")
    selection.add_argument("--stock-route", action="append", choices=(*STOCK_ROUTES, *STOCK_TRAILS),
                           help="Select every converted mission in one SH1:DE campaign or siege trail.")
    parser.add_argument("--maps-dir", help="Stock map folder relative to the manifest folder (default: .).")
    parser.add_argument("--protect", action="append", default=[], type=Path, metavar="ROOT",
                        help="Keep additional game or content roots read-only.")
    args = parser.parse_args(argv)
    if args.stock_route and len(args.stock_route) != 1:
        parser.error("Select one --stock-route per manifest.")
    stock_route = args.stock_route[0] if args.stock_route else None
    try:
        installed = importer.detect_installs()
        roots = [*args.protect, importer.default_store(), *installed.get("sh1de", ())]
        for target in installed.get("shcde", ()):
            roots.extend(protected_roots(shc_root=target))
        result = create_campaign(args.output, args.campaign_id, args.mission,
                                 stock_route=stock_route, maps_dir=args.maps_dir, read_only_roots=roots)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Campaign manifest refused: {error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
