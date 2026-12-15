"""Filesystem controls for author manifests. Map bodies are synthetic."""

import contextlib
from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_create_campaign as author
from test_shcde_map_rewrite import fixture as crusader_fixture


def invasion(number, *, multiplayer=0, role=(3, 1), radar=bytes(12), text=bytes(33),
             clock=bytes(8), lock=0, name_size=0, entries=None):
    """Distinct synthetic Crusader maps with the campaign launcher's role fields."""
    data, directory = crusader_fixture(entries)
    blocks = (radar, text, clock, struct.pack("<I24x", multiplayer),
              struct.pack("<4I10x", *role, lock, name_size), bytes(112))
    preamble = b"".join(struct.pack("<I", len(block)) + block for block in blocks)
    # The nonempty sixth block is followed by the empty restart data length.
    return (data[:4] + preamble + bytes(4) + data[directory:]).ljust(author.MIN_MAP_BYTES, bytes([number]))


@lru_cache(maxsize=4)
def trail_map(attack, *, lord=None, troops=True, state=2, health=10000):
    """Small on disk, with full-size DCL-compressed native tables and a raw event table."""
    castle = 2 if attack else 1
    buildings = bytearray(4000 * 812)
    struct.pack_into("<HH2xH", buildings, 208, 2, 41, castle)
    units = bytearray(10_000 * 1168)
    struct.pack_into("<HH6xB", units, 1168 + 140, 2, 55, lord if lord is not None else castle)
    struct.pack_into("<i", units, 1168 + 968, 10000)
    if troops:
        struct.pack_into("<HH6xB", units, 2 * 1168 + 140, state, 24, 1)
        struct.pack_into("<i", units, 2 * 1168 + 968, health)
    events = bytearray(200 * 228)
    for action, condition in enumerate((3, 12) if attack else (8, 2)):
        month = 1 if not attack and action == 0 else 0
        struct.pack_into("<7i", events, action * 228, month, 1066, 3, 0, 0, action, 1)
        events[action * 228 + 31 + 4 * condition] = 1
    if not attack:
        struct.pack_into("<6i", events, 2 * 228, 0, 1066, 1, 0, 7, 7)
    entries = [(4013, 1, bytes(buildings)), (3015, 1, bytes(units)), (1059, 0, bytes(80)), (1067, 0, bytes(28)),
               (1056, 0, struct.pack("<i", 1066)), (1057, 0, bytes(4)),
               (1062, 0, struct.pack("<I", 2 if attack else 3)), (1063, 0, events)]
    # Literal-only compression would exceed the game's map size limit.
    with patch("test_shcde_map_rewrite.literals", author.crusader.payload.encode_dcl_runs):
        return invasion(0, entries=entries)


class CreateCampaignTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.output = self.root / "campaign.json"
        self.maps = self.root / "Maps"
        self.maps.mkdir()
        self.first = self.maps / "z-première.map"
        self.second = self.maps / "a-finale.map"
        self.first.write_bytes(b"A" * 65_539)
        self.second.write_bytes(b"B" * author.MIN_MAP_BYTES)
        self.first_relative = self.first.relative_to(self.root).as_posix()
        self.second_relative = self.second.relative_to(self.root).as_posix()
        self.missions = [("first", self.first_relative), ("second", self.second_relative)]

    def test_command_preserves_managed_schema_order_paths_and_exact_hashes(self):
        stdout = io.StringIO()
        args = ["--output", str(self.output), "--campaign-id", "local-invasions",
                "--mission", "first", self.first_relative, "--mission", "second", self.second_relative]
        with patch.object(author.importer, "detect_installs", return_value={}), contextlib.redirect_stdout(stdout):
            self.assertEqual(author.main(args), 0)
        data = self.output.read_bytes()
        document = json.loads(data.decode("utf-8"))
        receipt = json.loads(stdout.getvalue())
        self.assertFalse(data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(document, {
            "schema": 1, "campaign_id": "local-invasions", "mission_type": "invasion",
            "missions": [
                {"id": "first", "map": self.first_relative, "sha256": hashlib.sha256(self.first.read_bytes()).hexdigest()},
                {"id": "second", "map": self.second_relative, "sha256": hashlib.sha256(self.second.read_bytes()).hexdigest()},
            ],
        })
        self.assertEqual(receipt["manifest_sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(receipt["mission_count"], 2)

    def test_stock_routes_follow_selectors_and_preserve_disk_spelling(self):
        # This is the installed selector order. The other numbered maps and the
        # named siege trails do not belong to these seven linear routes.
        routes = {"combat": (1, 21), "economic": (33, 37), "extra-1": (41, 47),
                  "extra-2": (51, 57), "extra-3": (61, 67), "extra-4": (71, 77),
                  "extra-economic": (81, 87)}
        for number in reversed(range(88)):
            (self.maps / f"Mission{number}.MAP").write_bytes(invasion(number))
        for route, (first, last) in routes.items():
            with self.subTest(route=route):
                output = self.root / f"{route}.json"
                args = ["--output", str(output), "--campaign-id", route, "--stock-route", route, "--maps-dir", "Maps"]
                with patch.object(author.importer, "detect_installs", return_value={}), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(author.main(args), 0)
                document = json.loads(output.read_bytes())
                expected = [{"id": f"mission{n}", "map": f"Maps/Mission{n}.MAP",
                             "sha256": hashlib.sha256(invasion(n)).hexdigest()} for n in range(first, last + 1)]
                self.assertEqual(document["missions"], expected)

    def test_trails_require_selector_side_and_publish_portable_slot_ids(self):
        routes = {
            "historical-trail": (("Dunnottar", "Warkworth", "Pembroke", "Warwick", "Bodiam", "Hastings",
                                  "Chateau Gaillard", "Chateau de Coucy", "Marksburg", "Heuneburg"), {2, 3, 6, 7, 9}),
            "noble-trail": (("Castillo de Coca", "heidelberg_nobletrail", "Fougeres", "Biskupin", "Malbork",
                             "monteriggioni_nobletrail", "Koblenz Stolzanfels", "Diósgyőr", "Fenis", "Niedzica"),
                            {2, 4, 5, 7, 9}),
        }
        for route, (names, attacks) in routes.items():
            output = self.root / f"{route}.json"
            expected = []
            for slot, name in enumerate(names, 1):
                path = self.maps / (name + ".MAP")
                data = trail_map(slot in attacks) + bytes([slot])
                path.write_bytes(data)
                expected.append({"id": f"{route}-{slot:02d}", "map": f"Maps/{path.name}",
                                 "sha256": hashlib.sha256(data).hexdigest()})
            with self.subTest(route=route), patch.object(author.importer, "detect_installs", return_value={}), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(author.main(["--output", str(output), "--campaign-id", route,
                                              "--stock-route", route, "--maps-dir", "Maps"]), 0)
                self.assertEqual(json.loads(output.read_bytes())["missions"], expected)

    def test_trail_refuses_wrong_side_army_or_objectives_despite_correct_names(self):
        for slot, (name, side) in enumerate(author.STOCK_TRAILS["historical-trail"], 1):
            (self.root / name).write_bytes(trail_map(side == "attack") + bytes([slot]))

        def edit(attack, tag, offset, value):
            data = bytearray(trail_map(attack))
            layout = author.crusader.inspect_stream(io.BytesIO(data), len(data))
            row = next(entry for entry in layout["sections"] if entry["id"] == tag)
            data[row["absolute_offset"] + offset] = value
            return data

        for name, bad in (("Dunnottar", trail_map(True)), ("Warkworth", trail_map(False)),
                          ("Warkworth", trail_map(True, lord=1)), ("Warkworth", trail_map(True, troops=False)),
                          ("Warkworth", trail_map(True, state=1)), ("Warkworth", trail_map(True, health=0)),
                          ("Warkworth", edit(True, 1063, 31 + 4 * 3, 0)),       # no win trigger
                          ("Warkworth", edit(True, 1063, 228 + 31 + 4 * 2, 1)),  # mixed loss triggers
                          ("Warkworth", edit(True, 1062, 0, 3)),                 # extra event
                          ("Warkworth", edit(True, 1059, 0, 1)),                 # duplicate starting force
                          ("Warkworth", edit(True, 1063, 228, 1)),              # deferred defeat
                          ("Warkworth", edit(True, 1063, 12, 1)),               # victory already fired
                          ("Warkworth", edit(True, 1063, 228 + 14, 1)),         # second loss flag set
                          ("Dunnottar", edit(False, 1063, 0, 0)),               # win before wave spawns
                          ("Dunnottar", edit(False, 1063, 2 * 228 + 12, 1)),    # wave already fired
                          ("Dunnottar", edit(False, 1063, 2 * 228, 2)),         # invasion after win check
                          ("Dunnottar", edit(False, 1063, 2 * 228 + 20, 0))):    # empty wave
            path = self.root / f"{name}.map"
            original = path.read_bytes()
            path.write_bytes(bad)
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Invalid stock map .*" + name):
                author.create_campaign(self.output, "local", stock_route="historical-trail")
            self.assertFalse(self.output.exists())
            path.write_bytes(original)

    def test_campaign_checks_bytes_again_after_a_same_size_map_swap(self):
        # Preserve path, file ID, length and timestamps as a sync tool could.
        length = max(map(len, (trail_map(True), trail_map(False)))) + 1
        for slot, (name, side) in enumerate(author.STOCK_TRAILS["historical-trail"], 1):
            data = trail_map(side == "attack").ljust(length, bytes([slot]))
            (self.root / name).write_bytes(data)
        for number in range(33, 38):
            (self.root / f"mission{number}.map").write_bytes(invasion(number))
        original_fsync = os.fsync

        def change_map(fd):
            original_fsync(fd)
            info = path.stat()
            self.assertEqual(info.st_size, len(replacement))
            path.write_bytes(replacement)
            os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))

        for path, replacement, options in (
            (self.root / "Warkworth.map", trail_map(False).ljust(length, b"x"), {"stock_route": "historical-trail"}),
            (self.root / "mission33.map", invasion(38), {"stock_route": "economic"}),
            (self.first, b"C" * self.first.stat().st_size, {"missions": self.missions}),
        ):
            with self.subTest(map=path.name), patch.object(author.os, "fsync", side_effect=change_map):
                output = self.root / (path.stem + "-campaign.json")
                with self.assertRaisesRegex(OSError, "Map changed"):
                    author.create_campaign(output, "local", **options)
                self.assertFalse(output.exists())
                self.assertEqual(list(self.root.glob(".campaign-*.tmp")), [])

    def test_stock_slots_must_be_present_unambiguous_and_distinct(self):
        for number in range(33, 37):
            (self.root / f"mission{number}.map").write_bytes(invasion(number))
        with self.assertRaisesRegex(ValueError, "mission37.map"):
            author.create_campaign(self.output, "local", stock_route="economic")
        final = self.root / "mission37.map"
        final.write_bytes(invasion(33))
        with self.assertRaisesRegex(ValueError, "Duplicate stock map content"):
            author.create_campaign(self.output, "local", stock_route="economic")
        final.write_bytes(invasion(37))
        # Simulate two directory entries even on a case-insensitive filesystem.
        names = [*self.root.iterdir(), self.root / "Mission37.map"]
        with patch.object(Path, "iterdir", return_value=names), self.assertRaisesRegex(ValueError, "Ambiguous"):
            author.create_campaign(self.output, "local", stock_route="economic")
        self.assertFalse(self.output.exists())
        author.create_campaign(self.output, "local", stock_route="economic")
        self.assertEqual(json.loads(self.output.read_bytes())["missions"][-1]["map"], "mission37.map")

    def test_stock_rejects_wrong_header_and_role_before_publication(self):
        for number in range(33, 37):
            (self.root / f"mission{number}.map").write_bytes(invasion(number))
        for data in (b"A" * author.MIN_MAP_BYTES, invasion(37, multiplayer=1), invasion(37, radar=b""),
                     invasion(37, text=bytes(7)), invasion(37, clock=bytes(4)), invasion(37, lock=2),
                     invasion(37, radar=bytes(250_000)), invasion(37, name_size=1),
                     invasion(37, role=(1, 1)), invasion(37, role=(3, 2))):
            with self.subTest(header=data[:85]):
                (self.root / "mission37.map").write_bytes(data)
                with self.assertRaisesRegex(ValueError, "Invalid stock map .*mission37.map"):
                    author.create_campaign(self.output, "local", stock_route="economic")
                self.assertFalse(self.output.exists())

    def test_stock_directory_and_manual_selection_cannot_override_each_other(self):
        for other in (["--stock-route", "economic"], ["--mission", "manual", self.first_relative]):
            with self.subTest(other=other), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                author.main(["--output", str(self.output), "--campaign-id", "local", "--stock-route", "combat", *other])
            self.assertEqual(error.exception.code, 2)
        for relative in ("..", "../Maps", "/Maps", "Maps/./sub", str(self.maps)):
            with self.subTest(relative=relative), self.assertRaises(ValueError):
                author.create_campaign(self.output, "local", stock_route="economic", maps_dir=relative)
        with self.assertRaises(ValueError):
            author.create_campaign(self.output, "local", self.missions, maps_dir="Maps")
        with self.assertRaises(ValueError):
            author.create_campaign(self.output, "local", self.missions, stock_route="economic")
        with self.assertRaises(ValueError):
            author.create_campaign(self.output, "local", stock_route="unknown-trail")
        self.assertFalse(self.output.exists())
        # Explicit author order may intentionally revisit the very same map.
        author.create_campaign(self.output, "local", [("one", self.first_relative), ("again", self.first_relative)])
        self.assertEqual([m["id"] for m in json.loads(self.output.read_bytes())["missions"]], ["one", "again"])

    def test_refuses_traversal_absolute_and_managed_reserved_paths(self):
        bad_paths = ("../outer.map", str(self.first), "Maps//file.map", "Maps/./file.map",
                     "Maps/COM¹.map", "Maps/NUL.map", "Maps/ends. /child.map",
                     "Maps/bad\x7f.map", "Maps/file.sav", "x" * 1021 + ".map")
        for relative in bad_paths:
            with self.subTest(relative=relative), self.assertRaises(ValueError):
                author.create_campaign(self.output, "local-invasions", [("first", relative)])
        self.assertFalse(self.output.exists())

    def test_refuses_duplicates_invalid_ids_count_and_wrong_map_size(self):
        too_short = self.maps / "small.map"
        too_short.write_bytes(b"A")
        bad_inputs = [
            ("invalid id", self.missions),
            ("a" * 129, self.missions),
            ("local", []),
            ("local", [("first", self.first_relative), ("first", self.second_relative)]),
            ("local", [("first", too_short.relative_to(self.root).as_posix())]),
            ("local", [(str(number), self.first_relative) for number in range(author.MAX_MISSIONS + 1)]),
        ]
        for campaign_id, missions in bad_inputs:
            with self.subTest(campaign_id=campaign_id, count=len(missions)), self.assertRaises(ValueError):
                author.create_campaign(self.output, campaign_id, missions)
        self.assertFalse(self.output.exists())

    def test_refuses_protected_and_existing_outputs_without_changing_them(self):
        with self.assertRaises(ValueError):
            author.create_campaign(self.output, "local", self.missions, read_only_roots=(self.root,))
        self.assertFalse(self.output.exists())
        self.output.write_bytes(b"prior bytes")
        with self.assertRaises(FileExistsError):
            author.create_campaign(self.output, "local", self.missions)
        self.assertEqual(self.output.read_bytes(), b"prior bytes")

    def test_concurrent_publisher_is_preserved(self):
        original_fsync = os.fsync

        def publish_other(fd):
            original_fsync(fd)
            self.output.write_bytes(b"concurrent winner")

        with patch.object(author.os, "fsync", side_effect=publish_other), self.assertRaises(FileExistsError):
            author.create_campaign(self.output, "local", self.missions)
        self.assertEqual(self.output.read_bytes(), b"concurrent winner")
        self.assertEqual(list(self.root.glob(".campaign-*.tmp")), [])

    def test_refuses_map_changed_after_hash_and_removes_draft(self):
        original_fsync = os.fsync

        def change_input(fd):
            original_fsync(fd)
            with self.first.open("ab") as source:
                source.write(b"changed")

        with patch.object(author.os, "fsync", side_effect=change_input), self.assertRaisesRegex(OSError, "Map changed"):
            author.create_campaign(self.output, "local", self.missions)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".campaign-*.tmp")), [])

    @unittest.skipIf(os.name == "nt", "Windows symlink creation can require privileges.")
    def test_refuses_linked_map_and_output_components(self):
        (self.root / "link.map").symlink_to(self.first)
        with self.assertRaisesRegex(ValueError, "Linked source"):
            author.create_campaign(self.output, "local", [("first", "link.map")])
        alias = self.root / "alias"
        alias.symlink_to(self.maps, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Linked installer output"):
            author.create_campaign(alias / "campaign.json", "local", self.missions)
        self.assertFalse((self.maps / "campaign.json").exists())


if __name__ == "__main__":
    unittest.main()
