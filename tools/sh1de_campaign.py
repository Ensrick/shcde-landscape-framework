"""Pure ordering and progress for explicitly listed original custom invasions.

This module neither launches maps nor observes the game. A runtime adapter must
validate each file and establish its current, managed-ready native world before
binding an attempt. Only an actual native case-12/event-minus-one result for that
same world may be submitted: state 1 is victory, values above 1 are defeat. A UI
presentation event is not that evidence. No native campaign IDs are remapped.

All methods require caller serialization. Do not persist attempt/world objects;
they are process-local identity guards, not authority to access native memory.
The exported record is an in-memory snapshot, not a durable write receipt.
"""
from dataclasses import dataclass
from enum import Enum
import hashlib
import json
from pathlib import PurePosixPath
import re

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _identity(value, label):
    _require(isinstance(value, str) and _ID.fullmatch(value) is not None,
             f"{label} must be a nonempty stable ID using letters, numbers, '.', '_' or '-'.")
    return value


def _map_file(value):
    _require(isinstance(value, str) and value and "\\" not in value and ":" not in value,
             "Map file must be a manifest-relative '/' path.")
    path = PurePosixPath(value)
    _require(not path.is_absolute() and all(part not in ("", ".", "..") for part in value.split("/"))
             and path.suffix.casefold() == ".map", "Map file must be a relative .map without traversal.")
    _require(not any(ord(char) < 32 for char in value), "Map file contains a control character.")
    return value


@dataclass(frozen=True)
class CampaignMission:
    """One explicit local map identity. The adapter resolves its relative file."""
    mission_id: str
    map_file: str
    map_sha256: str


@dataclass(frozen=True)
class Campaign:
    """Immutable manifest, obtained through load_manifest; tuple order is play order."""
    campaign_id: str
    missions: tuple

    def as_dict(self):
        return {"schema": 1, "campaign_id": self.campaign_id, "mission_type": "invasion",
                "missions": [{"id": item.mission_id, "map": item.map_file, "sha256": item.map_sha256}
                             for item in self.missions]}

    @property
    def fingerprint(self):
        """Binds progress to every mission ID, map, digest and explicit order."""
        encoded = json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True).encode("ascii")
        return hashlib.sha256(encoded).hexdigest()


def load_manifest(data):
    """Validate a decoded manifest without reading maps, creating files or sorting.

    Only original, user-ordered custom invasion corpora are supported by this
    initial contract. 'invasion' declares the intended role; this pure parser does
    not establish authorship, format, objectives, conversion or playability. The
    caller must bound JSON input and validate those facts before native admission.
    """
    _require(isinstance(data, dict) and set(data) == {"schema", "campaign_id", "mission_type", "missions"},
             "Campaign manifest fields are schema, campaign_id, mission_type and missions.")
    _require(type(data["schema"]) is int and data["schema"] == 1, "Unsupported campaign manifest schema.")
    _require(data["mission_type"] == "invasion", "Only original custom invasion manifests are supported.")
    campaign_id = _identity(data["campaign_id"], "Campaign ID")
    rows = data["missions"]
    _require(isinstance(rows, list) and rows, "Campaign needs an explicit nonempty mission list.")
    missions, ids = [], set()
    for row in rows:
        _require(isinstance(row, dict) and set(row) == {"id", "map", "sha256"},
                 "Each mission needs exactly id, map and sha256.")
        mission_id = _identity(row["id"], "Mission ID")
        _require(mission_id not in ids, "Campaign mission IDs must be unique.")
        digest = row["sha256"]
        _require(isinstance(digest, str) and _SHA256.fullmatch(digest) is not None,
                 "Map SHA-256 must contain exactly 64 lowercase hexadecimal digits.")
        missions.append(CampaignMission(mission_id, _map_file(row["map"]), digest))
        ids.add(mission_id)
    return Campaign(campaign_id, tuple(missions))


class CampaignResult(Enum):
    """IGNORED grants no rights; WON/LOST consume exactly one bound attempt."""
    IGNORED = "ignored"
    ONGOING = "ongoing"
    WON = "won"
    LOST = "lost"


@dataclass(frozen=True)
class _Attempt:
    world: object


class CampaignController:
    """Serialized pure state; the external adapter owns native and file evidence.

    Bind only after the normal standalone load and managed readiness have both
    succeeded for the expected file. Use one opaque object per native world,
    retain it only for that world's lifetime, and invalidate the attempt on end,
    reset or replacement. Re-read real world identity before forwarding results.
    This identity comparison cannot manufacture or verify a native receipt.
    """
    def __init__(self, campaign, restored_record=None):
        _require(isinstance(campaign, Campaign), "A validated campaign is required.")
        # Revalidate even a manually constructed value before publishing state.
        self._campaign = load_manifest(campaign.as_dict())
        self._fingerprint = self.campaign.fingerprint
        self._completed = ()
        self._active = None
        if restored_record is not None:
            self._completed = self._restore(restored_record)

    @property
    def campaign(self):
        """The validated immutable manifest; replacement requires a new controller."""
        return self._campaign

    def _restore(self, record):
        _require(isinstance(record, dict) and set(record) == {"schema", "campaign_sha256", "completed"},
                 "Progress record fields are schema, campaign_sha256 and completed.")
        _require(type(record["schema"]) is int and record["schema"] == 1, "Unsupported campaign progress schema.")
        _require(record["campaign_sha256"] == self._fingerprint,
                 "Progress belongs to a different campaign manifest or map version.")
        completed = record["completed"]
        _require(isinstance(completed, list) and len(completed) <= len(self.campaign.missions),
                 "Completed missions must be an ordered campaign prefix.")
        expected = [item.mission_id for item in self.campaign.missions[:len(completed)]]
        _require(completed == expected, "Completed missions must be an ordered campaign prefix.")
        return tuple(completed)

    @property
    def current(self):
        """Next mission, or None once every listed mission was won."""
        if len(self._completed) == len(self.campaign.missions):
            return None
        return self.campaign.missions[len(self._completed)]

    def export_record(self):
        """Copy stable progress only. Caller owns actual save/profile publication.

        A new map does not inherit another map's versioned save record. The adapter
        must explicitly carry progress forward and persist it through its chosen
        owner; this function does not claim a joint or durable saved success.
        """
        return {"schema": 1, "campaign_sha256": self._fingerprint, "completed": list(self._completed)}

    def bind_started_mission(self, mission_id, *, map_file, map_sha256, world):
        """Bind a ready admission supplied by the real adapter; never launch here.

        Exact current ID/path/digest must match. World must be a non-null opaque
        identity owned by the adapter. An existing live attempt must first end;
        failed binding leaves progress and that attempt unchanged.
        """
        selected = self.current
        _require(selected is not None, "Campaign is complete.")
        _require(self._active is None, "A campaign mission is already bound.")
        _require(world is not None, "A current native-world identity is required.")
        _require((mission_id, map_file, map_sha256) ==
                 (selected.mission_id, selected.map_file, selected.map_sha256),
                 "Started mission does not match the selected campaign map identity.")
        self._active = _Attempt(world)
        return self._active

    def observe_result(self, attempt, *, current_world, state):
        """Consume only a matching live native result. No UI or native calls occur.

        A real case-12/event-minus-one state of 1 wins; greater values lose. Zero
        is nonterminal. Invalid/stale/unrelated evidence changes nothing. The
        adapter must copy the result from the actual admitted native invocation,
        not relabel another mission or derive it from a presentation callback.
        """
        if (attempt is None or attempt is not self._active or current_world is not attempt.world
                or type(state) is not int or state < 0):
            return CampaignResult.IGNORED
        if state == 0:
            return CampaignResult.ONGOING
        self._active = None
        if state == 1:
            self._completed += (self.current.mission_id,)
            return CampaignResult.WON
        return CampaignResult.LOST

    def end_attempt(self, attempt):
        """Retire this exact attempt without advancing. An old End cannot cancel a retry."""
        if attempt is None or attempt is not self._active:
            return False
        self._active = None
        return True
