"""Pure campaign regression controls; synthetic hashes/worlds are not game proof."""
from copy import deepcopy
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_campaign as campaign


def manifest():
    return {"schema": 1, "campaign_id": "authored-proof", "mission_type": "invasion", "missions": [
        {"id": "first", "map": "z-first.map", "sha256": "a" * 64},
        {"id": "second", "map": "a-second.map", "sha256": "b" * 64}]}


def bind(controller, world=None):
    world = world if world is not None else object()
    mission = controller.current
    attempt = controller.bind_started_mission(mission.mission_id, map_file=mission.map_file,
                                             map_sha256=mission.map_sha256, world=world)
    return attempt, world


class CampaignTests(unittest.TestCase):
    def test_explicit_order_is_preserved_instead_of_alphabetic_file_order(self):
        selected = campaign.load_manifest(manifest())
        self.assertEqual([item.mission_id for item in selected.missions], ["first", "second"])
        self.assertEqual([item.map_file for item in selected.missions], ["z-first.map", "a-second.map"])
        self.assertEqual(selected.as_dict(), manifest())

    def test_manifest_rejects_wrong_role_version_identity_digest_and_unsafe_paths(self):
        cases = []
        for field, value in (("schema", 2), ("schema", True), ("mission_type", "skirmish"),
                             ("campaign_id", ""), ("missions", [])):
            item = manifest()
            item[field] = value
            cases.append(item)
        for path in ("../other.map", "/root.map", "C:/game.map", "a\\b.map", "./a.map", "a//b.map", "a.sav", "a\x00.map"):
            item = manifest()
            item["missions"][0]["map"] = path
            cases.append(item)
        for digest in ("A" * 64, "a" * 63, "g" * 64, None):
            item = manifest()
            item["missions"][0]["sha256"] = digest
            cases.append(item)
        item = manifest()
        item["missions"][1]["id"] = "first"
        cases.append(item)
        item = manifest()
        item["inferred_native_campaign_id"] = 1
        cases.append(item)
        for item in cases:
            with self.subTest(item=item), self.assertRaises(ValueError):
                campaign.load_manifest(item)

    def test_manifest_and_progress_do_not_alias_caller_mutations(self):
        data = manifest()
        selected = campaign.load_manifest(data)
        data["missions"][0]["id"] = "changed"
        self.assertEqual(selected.missions[0].mission_id, "first")
        with self.assertRaises(FrozenInstanceError):
            selected.missions[0].mission_id = "changed"
        controller = campaign.CampaignController(selected)
        with self.assertRaises(AttributeError):
            controller.campaign = campaign.load_manifest(manifest())
        exported = controller.export_record()
        exported["completed"].append("first")
        self.assertEqual(controller.current.mission_id, "first")
        self.assertEqual(controller.export_record()["completed"], [])

    def test_wrong_binding_cannot_partially_publish_an_attempt(self):
        controller = campaign.CampaignController(campaign.load_manifest(manifest()))
        before = controller.export_record()
        for identity in (("second", "z-first.map", "a" * 64), ("first", "a-second.map", "a" * 64),
                         ("first", "z-first.map", "b" * 64)):
            with self.subTest(identity=identity), self.assertRaises(ValueError):
                controller.bind_started_mission(identity[0], map_file=identity[1],
                                                map_sha256=identity[2], world=object())
            self.assertEqual(controller.export_record(), before)
        with self.assertRaises(ValueError):
            controller.bind_started_mission("first", map_file="z-first.map", map_sha256="a" * 64, world=None)
        attempt, world = bind(controller)
        with self.assertRaises(ValueError):
            bind(controller)
        self.assertEqual(controller.observe_result(attempt, current_world=world, state=1), campaign.CampaignResult.WON)

    def test_two_mission_victory_is_exactly_once_and_does_not_accept_old_result(self):
        controller = campaign.CampaignController(campaign.load_manifest(manifest()))
        first, world = bind(controller)
        self.assertEqual(controller.observe_result(first, current_world=world, state=1), campaign.CampaignResult.WON)
        self.assertEqual(controller.current.mission_id, "second")
        second, next_world = bind(controller)
        self.assertEqual(controller.observe_result(first, current_world=world, state=1), campaign.CampaignResult.IGNORED)
        self.assertFalse(controller.end_attempt(first))
        self.assertEqual(controller.current.mission_id, "second")
        self.assertEqual(controller.observe_result(second, current_world=next_world, state=1), campaign.CampaignResult.WON)
        self.assertIsNone(controller.current)
        self.assertEqual(controller.export_record()["completed"], ["first", "second"])
        with self.assertRaises(ValueError):
            controller.bind_started_mission("second", map_file="a-second.map", map_sha256="b" * 64, world=object())

    def test_defeat_retains_selected_mission_and_retry_has_a_new_attempt(self):
        controller = campaign.CampaignController(campaign.load_manifest(manifest()))
        first, world = bind(controller)
        self.assertEqual(controller.observe_result(first, current_world=world, state=2), campaign.CampaignResult.LOST)
        self.assertEqual(controller.current.mission_id, "first")
        retry, retry_world = bind(controller)
        self.assertIsNot(retry, first)
        self.assertEqual(controller.observe_result(first, current_world=world, state=1), campaign.CampaignResult.IGNORED)
        self.assertEqual(controller.observe_result(retry, current_world=retry_world, state=3), campaign.CampaignResult.LOST)
        self.assertEqual(controller.export_record()["completed"], [])

    def test_wrong_world_and_foreign_controller_result_do_not_consume_the_live_attempt(self):
        selected = campaign.load_manifest(manifest())
        controller, foreign = campaign.CampaignController(selected), campaign.CampaignController(selected)
        attempt, world = bind(controller)
        with self.assertRaises(FrozenInstanceError):
            attempt.world = object()
        other, _ = bind(foreign, world)
        self.assertEqual(controller.observe_result(attempt, current_world=object(), state=1), campaign.CampaignResult.IGNORED)
        self.assertEqual(controller.observe_result(other, current_world=world, state=1), campaign.CampaignResult.IGNORED)
        self.assertEqual(controller.observe_result(attempt, current_world=world, state=1), campaign.CampaignResult.WON)

    def test_end_cancels_only_current_attempt_without_unlocking(self):
        controller = campaign.CampaignController(campaign.load_manifest(manifest()))
        first, world = bind(controller)
        self.assertTrue(controller.end_attempt(first))
        self.assertFalse(controller.end_attempt(first))
        retry, retry_world = bind(controller)
        self.assertFalse(controller.end_attempt(first))
        self.assertEqual(controller.observe_result(first, current_world=world, state=1), campaign.CampaignResult.IGNORED)
        self.assertEqual(controller.observe_result(retry, current_world=retry_world, state=1), campaign.CampaignResult.WON)

    def test_zero_and_invalid_results_do_not_unlock_or_lose_current_attempt(self):
        controller = campaign.CampaignController(campaign.load_manifest(manifest()))
        attempt, world = bind(controller)
        self.assertEqual(controller.observe_result(attempt, current_world=world, state=0), campaign.CampaignResult.ONGOING)
        for state in (-1, True, "1", None):
            self.assertEqual(controller.observe_result(attempt, current_world=world, state=state), campaign.CampaignResult.IGNORED)
        self.assertEqual(controller.export_record()["completed"], [])
        self.assertEqual(controller.observe_result(attempt, current_world=world, state=1), campaign.CampaignResult.WON)

    def test_stable_record_resumes_next_mission_without_restoring_runtime_authority(self):
        selected = campaign.load_manifest(manifest())
        controller = campaign.CampaignController(selected)
        attempt, world = bind(controller)
        controller.observe_result(attempt, current_world=world, state=1)
        record = json.loads(json.dumps(controller.export_record()))
        self.assertEqual(set(record), {"schema", "campaign_sha256", "completed"})
        resumed = campaign.CampaignController(selected, record)
        self.assertEqual(resumed.current.mission_id, "second")
        self.assertEqual(resumed.observe_result(attempt, current_world=world, state=1), campaign.CampaignResult.IGNORED)
        resumed_attempt, resumed_world = bind(resumed)
        self.assertEqual(resumed.observe_result(resumed_attempt, current_world=resumed_world, state=1), campaign.CampaignResult.WON)

    def test_progress_rejects_skips_changed_content_order_and_future_schema(self):
        selected = campaign.load_manifest(manifest())
        original = campaign.CampaignController(selected)
        record = original.export_record()
        for completed in (["second"], ["first", "first"], ["first", "second", "extra"], "first"):
            bad = deepcopy(record)
            bad["completed"] = completed
            with self.subTest(completed=completed), self.assertRaises(ValueError):
                campaign.CampaignController(selected, bad)
        for key, value in (("schema", 2), ("schema", True), ("campaign_sha256", "0" * 64), ("world", 1)):
            bad = deepcopy(record)
            bad[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                campaign.CampaignController(selected, bad)
        for mutate in (lambda data: data["missions"].reverse(),
                       lambda data: data["missions"][0].update(sha256="c" * 64)):
            data = manifest()
            mutate(data)
            with self.assertRaises(ValueError):
                campaign.CampaignController(campaign.load_manifest(data), record)
        self.assertEqual(original.export_record(), record)
        self.assertEqual(original.current.mission_id, "first")


if __name__ == "__main__":
    unittest.main()
