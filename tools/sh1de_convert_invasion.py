"""Convert an audited v202 SH1:DE invasion to a native v236 Crusader map.

Use a clean invasion template of the explicitly selected size and Windows x64
Python. Run under a caller-owned memory and CPU guard that contains child processes.
The converted output is a verified native editor save for the supported subset,
with gameplay, rendering and broader map compatibility still unverified.
"""

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import sysconfig
import tempfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sh1de_gold_objectives as objectives
import sh1de_height_transfer as geometry
import sh1de_map_inventory as maps
from sh1de_output_paths import checked_output, protected_roots as installation_roots
from sh1de_stage_invasion import stage_invasion
import shcde_map_rewrite as crusader
import shcde_native_replay as native
import sh1de_archer_plan as archers


REPLAY_TIMEOUT_SECONDS = 60
_MAX_RECEIPT_BYTES = 64 * 1024
_PRESERVED_SECTIONS = (1056, 1057, 1058, 1062, 1063, 3037)
require = maps.require


@dataclass(frozen=True)
class _MapPin:
    path: Path
    signature: tuple[int, int, int, int]
    sha256: str

    @classmethod
    def read(cls, value):
        path = maps.plain(Path(value))
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= native.MAX_MAP_BYTES,
                "Expected a bounded regular invasion map.")
        signature = maps.signature(info)
        with path.open("rb") as source:
            require(maps.signature(os.fstat(source.fileno())) == signature, "Map changed before hashing.")
            contents = source.read(info.st_size + 1)
            require(len(contents) == info.st_size and maps.signature(os.fstat(source.fileno())) == signature
                    and maps.signature(maps.plain(path).lstat()) == signature, "Map changed while hashing.")
        return cls(path, signature, hashlib.sha256(contents).hexdigest())

    @property
    def size(self):
        return self.signature[2]

    def require_unchanged(self):
        require(self == self.read(self.path), "A conversion map changed before publication.")


def _require_windows():
    require(not getattr(sys, "frozen", False) and bool(sys.executable),
            "Run the source converter with a regular Windows x64 Python interpreter.")
    require(os.name == "nt" and sysconfig.get_platform() == "win-amd64",
            "Native invasion conversion requires Windows x64 Python.")


def _run_worker(game_root, source, staged, working_dir, *, active_size=400, archer_step=None, defer_standing_archer=False):
    worker = Path(__file__).resolve().with_name("shcde_native_replay.py")
    command = [sys.executable, "-I", "-B", str(worker),
               "--game-root", str(game_root), "--source", str(source.path), "--source-sha256", source.sha256,
               "--staged", str(staged.path), "--staged-sha256", staged.sha256, "--working-dir", str(working_dir)]
    native._require_active_size(active_size)
    if active_size != 400:
        command.extend(("--active-size", str(active_size)))
    if archer_step is not None:
        require(archer_step in ("place","reopen") and active_size==400,"Unsupported Archer worker role.")
        command.extend(("--archer-step",archer_step))
    if defer_standing_archer:
        require(archer_step is None and active_size==400,"Archer deferral cannot mix native roles.")
        command.append("--defer-standing-archer")
    windows = os.environ.get("SystemRoot", r"C:\Windows")
    environment = {"SystemRoot": windows, "PATH": str(Path(windows) / "System32"),
                   "TEMP": str(working_dir.parent), "TMP": str(working_dir.parent)}
    diagnostics = working_dir.parent / ("worker-error.txt" if archer_step is None else "worker-error-archer-"+archer_step+".txt")
    try:
        with diagnostics.open("xb") as error_log:
            result = subprocess.run(command, cwd=working_dir.parent, env=environment,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=error_log,
                                    creationflags=subprocess.CREATE_NO_WINDOW, timeout=REPLAY_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"Native replay exceeded its {REPLAY_TIMEOUT_SECONDS}-second limit.") from error
    if result.returncode:
        with diagnostics.open("rb") as error_log:
            message = error_log.read(4096).decode("utf-8", errors="replace").strip()
        raise ValueError(f"Native replay exited with code {result.returncode}." + (f" {message}" if message else ""))


def _verified_output(row, expected_path):
    require(isinstance(row, dict) and isinstance(row.get("path"), str)
            and Path(row["path"]) == expected_path, "Worker did not name the exact owned map.")
    pin = _MapPin.read(expected_path)
    require(type(row.get("bytes")) is int and row["bytes"] == pin.size
            and row.get("sha256") == pin.sha256, "Worker map length or SHA-256 differs from its receipt.")
    return pin


def _verify_sea_receipt(receipt, sea_replay, placement_plan):
    connected = isinstance(sea_replay, dict) and sea_replay.get("kind") == "connected_sea4"
    expected_count = 0 if sea_replay is None else 1
    if connected:
        expected_count = {"straight3": 3, "L5": 5}.get(sea_replay.get("shape"))
        require(expected_count is not None and type(sea_replay.get("mapper")) is int and sea_replay["mapper"] == 4,
                "Unsupported connected sea witness.")
        for field in ("source", "target"):
            cells = sea_replay.get(field)
            require(isinstance(cells, list) and len(cells) == expected_count
                    and all(isinstance(cell, dict) and set(cell) == {"x", "y", "ordinal"}
                            and all(type(cell[key]) is int for key in cell) for cell in cells),
                    "Connected sea witness has invalid cell geometry.")
    for field in ("recognized_sea_cells", "verified_sea_neighborhoods"):
        count = receipt.get(field, 0)
        require(type(count) is int and count == expected_count,
                "Worker sea counts differ from the admitted sea plan.")

    observed = receipt.get("sea_replay")
    actions = receipt.get("actions", [])
    require(isinstance(actions, list), "Worker actions are not an ordered list.")
    if sea_replay is None:
        require(observed is None and not any(isinstance(action, dict) and action.get("mapper") == 4
                                            for action in actions),
                "Worker reported sea replay for a land-only plan.")
        return

    # JSON comparison retains numeric types and all dynamic observation hashes.
    # A staged witness is still checked against original files below for connected
    # plans; a matching invented receipt is not publication authority.
    require(isinstance(sea_replay, dict) and isinstance(observed, dict)
            and json.dumps(observed, sort_keys=True) == json.dumps(sea_replay, sort_keys=True),
            "Worker sea witness differs from the staged sea plan.")
    require([op["mapper"] for op in placement_plan["native_operations"]] == [60],
            "Sea replay requires the qualified keep-only placement.")
    states = (1, 2, 2, 3)
    expected = [(4, state) for _ in range(expected_count) for state in states] + [(60, state) for state in states]
    require(all(isinstance(action, dict) and all(type(action.get(key)) is int for key in ("mapper", "state", "result"))
                for action in actions)
            and [(action["mapper"], action["state"]) for action in actions] == expected,
            "Worker did not replay the sea actions before the four keep actions.")
    if connected:
        for number, cell in enumerate(sea_replay["target"]):
            require(all(type(action.get("native_x")) is int and type(action.get("native_y")) is int
                        and (action["native_x"], action["native_y"]) == (cell["x"], cell["y"])
                        for action in actions[4 * number:4 * number + 4]),
                    "Worker connected sea action coordinates differ from the admitted order.")


def _verify_river_receipt(receipt, river_replay, placement_plan):
    actions = receipt.get("actions", [])
    require(isinstance(actions, list), "Worker actions are not an ordered list.")
    if river_replay is None:
        for field in ("recognized_river_cells", "verified_river_neighborhoods"):
            value = receipt.get(field, 0)
            require(type(value) is int and value == 0, "Worker reported unsolicited river counts.")
        require(receipt.get("river_replay") is None
                and not any(isinstance(action, dict) and action.get("mapper") == 14 for action in actions),
                "Worker reported river replay for a non-river plan.")
        return
    require(isinstance(river_replay, dict) and river_replay.get("kind") == "river14"
            and type(river_replay.get("mapper")) is int and river_replay["mapper"] == 14,
            "Unsupported river witness.")
    count = {"single": 1, "straight3": 3, "bent3": 3}.get(river_replay.get("shape"))
    require(count is not None, "Unsupported river shape.")
    for field in ("source", "target"):
        cells = river_replay.get(field)
        require(isinstance(cells, list) and len(cells) == count
                and all(isinstance(cell, dict) and set(cell) == {"x", "y", "ordinal"}
                        and all(type(cell[key]) is int for key in cell) for cell in cells),
                "River witness has invalid cell geometry.")
    for field in ("recognized_river_cells", "verified_river_neighborhoods"):
        value = receipt.get(field)
        require(type(value) is int and value == count, "Worker river counts differ from the admitted river plan.")
    observed = receipt.get("river_replay")
    require(isinstance(observed, dict)
            and json.dumps(observed, sort_keys=True) == json.dumps(river_replay, sort_keys=True),
            "Worker river witness differs from the staged river plan.")
    require([op["mapper"] for op in placement_plan["native_operations"]] == [60],
            "River replay requires the qualified keep-only placement.")
    states = (1, 2, 2, 3)
    expected = [(14, state) for _ in range(count) for state in states] + [(60, state) for state in states]
    require(all(isinstance(action, dict) and all(type(action.get(key)) is int for key in ("mapper", "state", "result"))
                for action in actions)
            and [(action["mapper"], action["state"]) for action in actions] == expected,
            "Worker did not replay complete river actions before the four keep actions.")
    ticks = receipt.get("ticks")
    require(isinstance(ticks, list) and len(ticks) == 6 + 4 * count
            and all(isinstance(row, dict) and row.get("canaries") is True for row in ticks),
            "Worker river tick cadence differs from the bounded witnessed sequence.")
    for number, cell in enumerate(river_replay["target"]):
        focus = [cell["x"], cell["y"]]
        require(all(type(action.get("native_x")) is int and type(action.get("native_y")) is int
                    and [action["native_x"], action["native_y"]] == focus
                    for action in actions[4 * number:4 * number + 4]),
                "Worker river action coordinates differ from the admitted order.")
        require(all(row.get("focus") == focus and isinstance(row.get("focus"), list)
                    and all(type(value) is int for value in row["focus"])
                    for row in ticks[1 + 4 * number:1 + 4 * number + 4]),
                "Worker river actions lack their per-action focused ticks.")
    require(ticks[-1].get("focus") == [river_replay["target"][-1]["x"], river_replay["target"][-1]["y"]]
            and all(type(value) is int for value in ticks[-1]["focus"]),
            "Worker river fresh reopen lacks its qualified focus.")


def _verify_rocky_receipt(receipt, rocky_replay, placement_plan):
    actions=receipt.get("actions",[])
    require(isinstance(actions,list), "Worker actions are not an ordered list.")
    if rocky_replay is None:
        for field in ("recognized_rocky_cells","verified_rocky_neighborhoods"):
            value=receipt.get(field,0)
            require(type(value) is int and value==0, "Worker reported unsolicited rocky counts.")
        require(receipt.get("rocky_replay") is None
                and not any(isinstance(action,dict) and action.get("mapper")==10 for action in actions),
                "Worker reported rocky replay for a non-rocky plan.")
        return
    require(isinstance(rocky_replay,dict) and rocky_replay.get("kind")=="flat_rocky10"
            and type(rocky_replay.get("mapper")) is int and rocky_replay["mapper"]==10,
            "Unsupported rocky witness.")
    for field in ("recognized_rocky_cells","verified_rocky_neighborhoods"):
        value=receipt.get(field)
        require(type(value) is int and value==1, "Worker rocky counts differ from the admitted plan.")
    require(json.dumps(receipt.get("rocky_replay"),sort_keys=True)==json.dumps(rocky_replay,sort_keys=True),
            "Worker rocky witness differs from the staged plan.")
    require([op["mapper"] for op in placement_plan["native_operations"]]==[60],
            "Rocky replay requires the qualified keep-only placement.")
    cells=rocky_replay.get("target")
    require(isinstance(cells,list) and len(cells)==1 and isinstance(cells[0],dict)
            and set(cells[0])=={"x","y","ordinal"} and all(type(value) is int for value in cells[0].values()),
            "Rocky witness has invalid target geometry.")
    focus=[cells[0]["x"],cells[0]["y"]]
    expected=[(mapper,state) for mapper in (10,60) for state in (1,2,2,3)]
    require(all(isinstance(row,dict) and all(type(row.get(key)) is int for key in ("mapper","state","result")) for row in actions)
            and [(row["mapper"],row["state"]) for row in actions]==expected,
            "Worker did not replay rocky actions before the four keep actions.")
    require(all(type(row.get("native_x")) is int and type(row.get("native_y")) is int
                and [row["native_x"],row["native_y"]]==focus for row in actions[:4]),
            "Worker rocky action coordinates differ from the admitted plan.")
    ticks=receipt.get("ticks")
    labels=["settle-staged-invasion"]+["rocky10-"+str(i) for i in range(4)]+["place-60-"+str(i) for i in range(4)]+["reopen-rocky10"]
    require(isinstance(ticks,list) and len(ticks)==10 and all(isinstance(row,dict) and row.get("canaries") is True for row in ticks)
            and [row.get("label") for row in ticks]==labels, "Worker rocky tick cadence differs.")
    require(all(row.get("focus")==focus and isinstance(row.get("focus"),list)
                and all(type(value) is int for value in row["focus"]) for row in ticks[1:5]+ticks[-1:]),
            "Worker rocky replay lacks its qualified focused ticks.")


def _verify_replay(working_dir, source, staged, placement_plan, *, sea_replay=None, river_replay=None, rocky_replay=None, active_size=400,
                   deferred_archer=False):
    native._require_active_size(active_size)
    size_options = {"active_size": active_size} if active_size != 400 else {}
    require(active_size != 300 or (sea_replay is None and river_replay is None and rocky_replay is None), "Active-300 publication requires dry terrain.")
    require(sea_replay is None or river_replay is None, "Mixed sea/river publication is not qualified.")
    require(rocky_replay is None or (sea_replay is None and river_replay is None), "Mixed rocky/water publication is not qualified.")
    receipt_path = maps.plain(working_dir / "replay-result.json")
    require(stat.S_ISREG(receipt_path.lstat().st_mode), "Worker receipt is not a regular file.")
    with receipt_path.open("rb") as stream:
        encoded = stream.read(_MAX_RECEIPT_BYTES + 1)
    require(0 < len(encoded) <= _MAX_RECEIPT_BYTES, "Missing or oversized worker receipt.")
    receipt = json.loads(encoded)
    if deferred_archer:
        require(receipt.get("standing_archer_deferred") is True and receipt.get("units_replayed") is False,
                "Keep replay did not explicitly defer Archer reconstruction.")
    else:
        require(receipt.get("standing_archer_deferred",False) is False,"Unsolicited deferred Archer role.")
    require(isinstance(receipt, dict) and receipt.get("native_replay_verified") is True
            and receipt.get("inputs_unchanged") is True
            and receipt.get("requires_process_retirement") is True
            and receipt.get("source_sha256") == source.sha256
            and receipt.get("staged_sha256") == staged.sha256
            and receipt.get("native_sha256") == native.NATIVE_SHA256, "Worker receipt does not bind the admitted inputs.")
    converted = _verified_output(receipt.get("converted"), working_dir / "converted.map")
    reopened = _verified_output(receipt.get("reopened"), working_dir / "reopened.map")

    # Recheck the portion that this pipeline promises to publish using the
    # bounded managed readers. Worker verification additionally covers a fresh
    # native reopen, wall and woodcutter layers, and height normalization.
    objectives._require_invasion(reopened.path, reopened.signature)
    geometry._target_size(reopened.path, reopened.signature, **size_options)
    expected_buildings = native.validate_plan(placement_plan, **size_options)
    if active_size == 300:
        require(type(receipt.get("active_size")) is int and receipt["active_size"] == 300
                and type(receipt.get("verified_keep_platform_cells")) is int
                and receipt["verified_keep_platform_cells"] == 25
                and json.dumps(receipt.get("keep_platform_observations"), sort_keys=True)
                == json.dumps(placement_plan.get("keep_platform_observations"), sort_keys=True),
                "Worker active-300 platform witness differs from the admitted plan.")
        # Re-derive the observations from the bound original after worker exit;
        # agreement between two supplied receipts is not sufficient evidence.
        original_plan = native.plan_placements(source.path, active_size=300)
        require(original_plan["plan_available"] is True
                and original_plan["source_sha256"] == source.sha256
                and tuple(original_plan["source_signature"]) == source.signature
                and json.dumps(original_plan["keep_platform_observations"], sort_keys=True)
                == json.dumps(placement_plan["keep_platform_observations"], sort_keys=True),
                "Active-300 platform observations differ from the pinned source.")
        native.geometry._target_size(converted.path, converted.signature, active_size=300)
        for output in (converted, reopened):
            native.check_keep_platform300(output.path, original_plan)
            require(native.active_buildings(crusader.read_section(output.path, 4013)) == expected_buildings,
                    "Active-300 saved buildings differ from the admitted keep.")
        require(type(receipt.get("normalized_perimeter_cells")) is int
                and receipt["normalized_perimeter_cells"] == 1196,
                "Worker active-300 perimeter count differs.")
        native.check_saved_ground(staged.path, converted.path, reopened.path, active_size=300)
        operation = placement_plan["native_operations"][0]
        focus = [operation["native_x"], operation["native_y"]]
        ticks = receipt.get("ticks")
        require(isinstance(ticks, list) and len(ticks) == 6
                and all(isinstance(tick, dict) and tick.get("canaries") is True and tick.get("focus") == focus
                        and all(type(value) is int for value in tick["focus"]) for tick in ticks),
                "Worker active-300 ticks differ from the qualified focused cadence.")
        actions = receipt.get("actions")
        require(isinstance(actions, list) and len(actions) == 4
                and all(isinstance(row, dict) for row in actions)
                and [(row.get("mapper"), row.get("state")) for row in actions] == [(60, state) for state in (1, 2, 2, 3)]
                and all(type(row.get("mapper")) is int and type(row.get("state")) is int for row in actions),
                "Worker active-300 actions differ from the admitted keep.")
    else:
        require(receipt.get("active_size", 400) == 400, "Worker changed the requested active size.")
    _verify_sea_receipt(receipt, sea_replay, placement_plan)
    _verify_river_receipt(receipt, river_replay, placement_plan)
    _verify_rocky_receipt(receipt, rocky_replay, placement_plan)
    if isinstance(sea_replay, dict) and sea_replay.get("kind") == "connected_sea4":
        # Independently re-read full CRC/extent source and staged arrays after
        # worker retirement, then compare actual fields in both output files.
        observed_plan = native.prepare_sea(source.path, staged.path)
        require(isinstance(observed_plan, native.ConnectedSeaPlan)
                and observed_plan.source_signature == source.signature
                and observed_plan.target_signature == staged.signature
                and json.dumps(observed_plan.as_dict(), sort_keys=True) == json.dumps(sea_replay, sort_keys=True),
                "Connected sea witness differs from the pinned source/staged observations.")
        native.check_sea_profile(converted.path, observed_plan)
        native.check_sea_profile(reopened.path, observed_plan)
    if river_replay is not None:
        # Rebind actual full CRC/extent arrays after worker retirement. Hashes in
        # a matching pair of receipts alone cannot authorize river publication.
        river = native.prepare_river(source.path, staged.path)
        require(isinstance(river, native.RiverPlan)
                and river.source_signature == source.signature and river.target_signature == staged.signature
                and json.dumps(river.as_dict(), sort_keys=True) == json.dumps(river_replay, sort_keys=True),
                "River witness differs from the pinned source/staged observations.")
        native.check_river_profile(converted.path, river)
        native.check_river_profile(reopened.path, river)
    if rocky_replay is not None:
        rocky=native.prepare_rocky(source.path,staged.path)
        require(isinstance(rocky,native.RockyPlan) and rocky.source_signature==source.signature
                and rocky.target_signature==staged.signature
                and json.dumps(rocky.as_dict(),sort_keys=True)==json.dumps(rocky_replay,sort_keys=True),
                "Rocky witness differs from the pinned source/staged observations.")
        for output in (converted,reopened):
            native.check_rocky_profile(output.path,rocky)
            native.check_rocky_placement(source.path,staged.path,output.path,placement_plan)
        native.check_saved_ground(staged.path,converted.path,reopened.path)
    require(type(receipt.get("verified_buildings")) is int and receipt["verified_buildings"] == sum(expected_buildings.values()),
            "Worker building count differs from the admitted placement plan.")
    require(native.active_buildings(crusader.read_section(reopened.path, 4013)) == expected_buildings,
            "Reopened map buildings differ from the admitted placement plan.")
    for section in _PRESERVED_SECTIONS:
        limit = geometry.TARGET_CELLS
        require(crusader.read_section(reopened.path, section, max_section_bytes=limit)
                == crusader.read_section(staged.path, section, max_section_bytes=limit),
                f"Reopened map changed staged section {section}.")
    for field in ("gameplay_verified", "rendering_verified", "full_conversion_verified"):
        require(receipt.get(field) is False, "Worker receipt claims an unsupported verification scope.")
    return reopened, receipt


def _verify_archer_replay(working_dir, source, base, placement_plan, step):
    """Rebind source, exact actions and native view after each child has exited."""
    require(step in ("place","reopen"),"Unsupported Archer result role.")
    path=maps.plain(working_dir/"archer-result.json")
    require(stat.S_ISREG(path.lstat().st_mode) and 0<path.stat().st_size<=_MAX_RECEIPT_BYTES,
            "Missing or oversized Archer receipt.")
    receipt=json.loads(path.read_bytes())
    unit=archers.qualify_source_role(source.path,placement_plan)
    require(isinstance(receipt,dict) and receipt.get("schema")=="standing-archer-native-replay/1"
            and receipt.get("step")==step and receipt.get("native_replay_verified") is True
            and receipt.get("archer_editor_view_verified") is True and receipt.get("inputs_unchanged") is True
            and receipt.get("requires_process_retirement") is True
            and receipt.get("source_sha256")==source.sha256 and receipt.get("input_sha256")==base.sha256
            and receipt.get("native_sha256")==native.NATIVE_SHA256
            and json.dumps(receipt.get("archer_plan"),sort_keys=True)==json.dumps(unit.as_dict(),sort_keys=True),
            "Archer receipt does not bind the exact source and retired child role.")
    for field in ("gameplay_verified","rendering_verified","full_conversion_verified"):
        require(receipt.get(field) is False,"Archer worker claims unsupported verification scope.")
    actions=receipt.get("actions")
    if step=="place":
        require(isinstance(actions,list) and len(actions)==1 and isinstance(actions[0],dict),
                "Archer replay requires exactly one primitive action.")
        action=actions[0]
        require(action.get("arguments")==[270,unit.target_x,unit.target_y,0,1,0,0,3]
                and all(type(v) is int for v in action["arguments"])
                and type(action.get("start_result")) is int and action["start_result"]>=0
                and type(action.get("raw_result")) is int and action.get("raw_result_is_success_proof") is False,
                "Archer action differs from the source-derived stock release.")
    else:
        require(actions==[],"Fresh Archer verification must not create another unit.")
    observation=receipt.get("observation")
    require(isinstance(observation,dict) and isinstance(observation.get("records"),list)
            and 0<len(observation["records"])<=64,"Archer receipt lacks bounded native records.")
    rows=observation["records"]
    require(all(isinstance(row,list) and len(row)==21
                and all(type(v) is int and -32768<=v<=32767 for v in row) for row in rows),
            "Archer native record framing differs.")
    words=[v for row in rows for v in row]
    require(archers.copy_native_archer(words,len(rows),len(words),unit)==observation,
            "Archer native update/delete proof differs from its saved observation.")
    ticks=receipt.get("ticks")
    labels=(["archer-baseline-0","archer-baseline-1","archer-first-post-create"] if step=="place"
            else ["archer-first-fresh-view"])
    require(isinstance(ticks,list) and len(ticks)==len(labels)
            and all(isinstance(row,dict) and row.get("canaries") is True
                    and row.get("focus")==[unit.target_x,unit.target_y] for row in ticks)
            and [row.get("label") for row in ticks]==labels,"Archer native tick cadence differs.")
    leaf="converted.map" if step=="place" else "reopened.map"
    saved=_verified_output(receipt.get("saved"),working_dir/leaf)
    archers.check_target_index(saved.path,unit)
    expected=native.validate_plan(placement_plan)
    require(native.active_buildings(crusader.read_section(saved.path,4013))==expected
            and type(receipt.get("verified_buildings")) is int
            and receipt["verified_buildings"]==sum(expected.values()),"Archer output changed the source-derived keep.")
    for identity in (*_PRESERVED_SECTIONS,3005,3045,3012):
        require(crusader.read_section(saved.path,identity,max_section_bytes=geometry.TARGET_CELLS*2)
                ==crusader.read_section(base.path,identity,max_section_bytes=geometry.TARGET_CELLS*2),
                "Archer output changed prepared source metadata, terrain or building references.")
    source.require_unchanged();base.require_unchanged()
    return saved,receipt


def _require_output_parent(output, roots, parent_identity):
    checked_output(output, roots)
    parent = maps.plain(output.parent).lstat()
    require(stat.S_ISDIR(parent.st_mode) and maps.signature(parent)[:2] == parent_identity,
            "Output directory changed during conversion.")


def _publish(reopened, output, roots, parent_identity, inputs):
    _require_output_parent(output, roots, parent_identity)
    temporary = None
    try:
        with reopened.path.open("rb") as source:
            contents = source.read(reopened.size + 1)
        require(len(contents) == reopened.size and hashlib.sha256(contents).hexdigest() == reopened.sha256,
                "Reopened map changed before publication.")
        with tempfile.NamedTemporaryFile(mode="w+b", prefix=".sh1de-replay-", suffix=".tmp",
                                         dir=output.parent, delete=False) as draft:
            temporary = Path(draft.name)
            draft.write(contents)
            draft.flush()
            os.fsync(draft.fileno())
            draft.seek(0)
            require(hashlib.file_digest(draft, "sha256").hexdigest() == reopened.sha256,
                    "Publication copy differs from the verified native save.")
        for pin in (*inputs, reopened):
            pin.require_unchanged()
        _require_output_parent(output, roots, parent_identity)
        # The exact source bytes have been verified under an owned temporary
        # name on the destination volume. A concurrent winner is never replaced.
        os.link(temporary, output)
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def convert_invasion(source, template, output, *, game_root, scratch_dir, protected_roots=(), active_size=400):
    """Stage, replay and publish one fresh map from separate source and template files.

    The caller owns the existing scratch parent and must run this process under
    the same external CPU/memory guard inherited by the replay child. This call
    uses a finite worker timeout and waits for worker exit before publication.
    Paths inside the game, its connected library and supplied protected roots
    are read-only. The verified native reopen bytes are published atomically.
    """
    native._require_active_size(active_size)
    size_options = {"active_size": active_size} if active_size != 400 else {}
    _require_windows()
    game_root = maps.plain(Path(game_root))
    require(game_root.is_dir(), "Select the Crusader game directory.")
    protected = (*protected_roots, *installation_roots(shc_root=game_root))
    input_pin = _MapPin.read(source)
    template_pin = _MapPin.read(template)
    # The typed internal stage policy classifies complete source tables once.
    # Only its positive witness requests additional native unit lifetimes.
    stage_options = {**size_options,"_allow_standing_archer":True}
    roots = (*protected, input_pin.path, template_pin.path)
    output = checked_output(output, roots)
    require(all(path.suffix.casefold() == ".map" for path in (input_pin.path, template_pin.path, output)),
            "Select source, clean target template and output .map files.")
    require(input_pin.signature[:2] != template_pin.signature[:2], "Use separate source and target template files.")
    require(output.parent.is_dir() and not output.exists(), "Choose a fresh output in an existing independent directory.")
    parent_identity = maps.signature(maps.plain(output.parent).lstat())[:2]
    scratch_dir = checked_output(scratch_dir, protected)
    require(scratch_dir.is_dir(), "Choose an existing owned scratch directory outside protected roots.")

    with tempfile.TemporaryDirectory(prefix=".sh1de-invasion-", dir=scratch_dir, ignore_cleanup_errors=True) as owned:
        owned = checked_output(Path(owned), (*roots, output))
        staged_path = owned / "staged.map"
        stage = stage_invasion(input_pin.path, template_pin.path, staged_path, protected_roots=protected, **stage_options)
        standing_archer = "archer_replay" in stage
        staged = _MapPin.read(staged_path)
        require(stage["native_replay_required"] is True
                and stage["placement_plan"]["source_sha256"] == input_pin.sha256
                and stage["map"]["source_sha256"] == template_pin.sha256
                and stage["map"]["output"] == str(staged.path)
                and stage["map"]["output_bytes"] == staged.size
                and stage["map"]["output_sha256"] == staged.sha256,
                "Staging receipt does not bind the original source, template and stage.")
        if active_size == 300:
            require(type(stage.get("active_size")) is int and stage["active_size"] == 300, "Staging did not bind active size 300.")
        if standing_archer:
            unit=archers.prepare_archer(input_pin.path,template_pin.path,stage["placement_plan"],active_size=active_size)
            require(json.dumps(stage.get("archer_replay"),sort_keys=True)==json.dumps(unit.as_dict(),sort_keys=True),
                    "Staged Archer witness differs from the original source and template.")
        else:
            require("archer_replay" not in stage,"Staging introduced an unsolicited Archer role.")
        input_pin.require_unchanged()
        template_pin.require_unchanged()

        working_dir = owned / "replay"
        _run_worker(game_root, input_pin, staged, working_dir, **size_options,
                    **({"defer_standing_archer":True} if standing_archer else {}))
        witnesses = {"sea_replay": stage.get("sea_replay")}
        if "river_replay" in stage:
            witnesses["river_replay"] = stage["river_replay"]
        if "rocky_replay" in stage:
            witnesses["rocky_replay"] = stage["rocky_replay"]
        reopened, replay = _verify_replay(working_dir, input_pin, staged, stage["placement_plan"], **witnesses, **size_options,
                                         **({"deferred_archer":True} if standing_archer else {}))
        if standing_archer:
            # Each invocation exits before the next lifetime begins. A fresh
            # process is required for the original first-view unit evidence;
            # same-context camera deltas cannot establish that snapshot.
            place_dir=owned/"archer-place"
            _run_worker(game_root,input_pin,reopened,place_dir,archer_step="place")
            placed,placed_receipt=_verify_archer_replay(place_dir,input_pin,reopened,stage["placement_plan"],"place")
            fresh_dir=owned/"archer-reopen"
            _run_worker(game_root,input_pin,placed,fresh_dir,archer_step="reopen")
            reopened,fresh_receipt=_verify_archer_replay(fresh_dir,input_pin,placed,stage["placement_plan"],"reopen")
            replay["archer_replay"]={"plan":archers.read_source(input_pin.path).as_dict(),
                                     "placement":placed_receipt,"fresh_reopen":fresh_receipt,
                                     "editor_verified":True,"gameplay_verified":False}
            replay.update(standing_archer_deferred=False,units_replayed=True,
                          recognized_archers=1,verified_archers=1)
        result = {key: value for key, value in replay.items() if key not in ("converted", "reopened", "result_file")}
        result.update({"output_written": True, "template_sha256": template_pin.sha256,
                       "map": {"output": str(output), "output_sha256": reopened.sha256, "output_bytes": reopened.size}})
        _publish(reopened, output, (*roots, owned), parent_identity, (input_pin, template_pin, staged))
        return result


def main(argv=None):
    from local_installer import discover_installs

    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("source", "template", "output", "game-root", "scratch-dir"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--active-size", type=int, choices=(300, 400), default=400)
    args = parser.parse_args(argv)
    try:
        _require_windows()
        games = discover_installs()
        protected = [Path(path) for path in games.get("sh1de", ())]
        for game in games.get("shcde", ()):
            protected.extend(installation_roots(shc_root=Path(game)))
        result = convert_invasion(args.source, args.template, args.output, game_root=args.game_root,
                                  scratch_dir=args.scratch_dir, protected_roots=protected, active_size=args.active_size)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "output_written": False}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
