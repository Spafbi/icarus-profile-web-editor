"""Game-data access layer for the ICARUS profile web-editor mining scripts.

Icarus ships its data-driven tables as plain JSON inside the game's
``Icarus/Content/Data/data.pak`` (the runtime source of the ``IcarusDataTables``
plugin).  This module extracts that pak with `repak`_ (pak v11 + Oodle/...)
and exposes the tables the editor's ``data.json`` catalogues are derived from,
plus the small derivations the mining script needs:

* localization string unwrapping (``NSLOCTEXT(...)`` / ``INVTEXT(...)``)
* item display-name chains
  (``D_ItemTemplate`` -> ``D_ItemsStatic`` -> ``D_Itemable``)
* account-flag description generation from reward fields
* mission <-> talent <-> prospect-flag links
  (``D_FactionMissions`` / ``D_Talents`` / ``D_ProspectList`` /
  ``D_AccountFlags``; Great Hunt missions reward their talent through
  ``GreatHuntReward`` instead of ``TalentsRewarded``, and the hunt
  display names live in ``D_TalentArchetypes``)
* mission display names: the ``DropName`` of the ``D_ProspectList`` row
  referencing a faction mission - the name the in-game prospect UI shows
  (e.g. ``GH_Ape_B`` -> ``ENCLAVE``); a talent rewarded by several
  missions resolves to the mission its own ``ExtraData`` prospect row
  references (``Prospect_OLY_Omni_Exploration`` -> ``SPIRIT WALK``, not
  ``SNOWBLIND``)

.. _repak: https://pypi.org/project/repak/
"""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict

# ---------------------------------------------------------------------------
# Localization string helpers
# ---------------------------------------------------------------------------

_NSLOCTEXT_RE = re.compile(
    r'NSLOCTEXT\(\s*"[^"]*"\s*,\s*"[^"]*"\s*,\s*"((?:[^"\\]|\\.)*)"\s*\)')
_INVTEXT_RE = re.compile(r'INVTEXT\(\s*"((?:[^"\\]|\\.)*)"\s*\)')


def unescape_ue(text: str) -> str:
    """Undo UE's backslash escapes inside a serialized string literal."""
    return text.replace('\\"', '"').replace("\\'", "'").replace("\\\\", "\\")


def parse_loc_string(value):
    """Return the plain text behind an ``NSLOCTEXT(...)``/``INVTEXT(...)`` wrapper."""
    if not isinstance(value, str):
        return value
    match = _NSLOCTEXT_RE.search(value)
    if match:
        return unescape_ue(match.group(1))
    match = _INVTEXT_RE.search(value)
    if match:
        return unescape_ue(match.group(1))
    return value


def clean_display(value) -> str:
    """Plain human-readable display name (unwraps loc strings, strips ``[DNT]``)."""
    text = parse_loc_string(value)
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    text = text.strip()
    if text.startswith("[DNT] "):
        text = text[len("[DNT] "):]
    return text


def humanize(row_name: str) -> str:
    """``Some_Row_Name`` -> ``Some Row Name`` (fallback labels)."""
    return (row_name or "").replace("_", " ")


# ---------------------------------------------------------------------------
# data.pak location + extraction
# ---------------------------------------------------------------------------

#: Candidate locations of data.pak relative to the install root given on the
#: command line (the Steam ``common/Icarus`` folder, or the inner folder).
DATA_PAK_CANDIDATES = (
    os.path.join("Icarus", "Content", "Data", "data.pak"),
    os.path.join("Content", "Data", "data.pak"),
    os.path.join("Data", "data.pak"),
)


def find_data_pak(game_dir: str) -> str:
    tried = []
    for rel in DATA_PAK_CANDIDATES:
        # os.sep so the tried paths in the error message read naturally on
        # Windows too (rel uses forward slashes, the Win32 API accepts both)
        candidate = os.path.join(game_dir, rel.replace("/", os.sep))
        if os.path.isfile(candidate):
            return candidate
        tried.append(candidate)
    raise FileNotFoundError(
        "data.pak not found under {game} (tried: {tried}).\n"
        "Pass the ICARUS install root as game_dir: the folder containing "
        "Icarus.exe.".format(game=game_dir, tried=", ".join(tried)))


def extract_data_pak(pak_path: str, dest_dir: str) -> list:
    """Extract every ``*.json`` entry of data.pak into *dest_dir*.

    Returns the list of in-pak entry paths that were extracted.
    """
    import repak  # lazy: keeps this module importable without repak installed

    reader = repak.PakBuilder().reader(pak_path)
    entries = list(reader.entries())
    json_entries = [p for p in entries if p.lower().endswith(".json")]
    for entry in json_entries:
        out_path = os.path.join(dest_dir, entry)
        parent = os.path.dirname(out_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        reader.read_file(entry, out_path)
    return json_entries


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------

class Table:
    """One loaded ``D_*.json`` data table (``{RowStruct, Defaults, Rows}``)."""

    def __init__(self, name: str, path: str, doc: dict):
        self.name = name
        self.path = path
        self.row_struct = doc.get("RowStruct")
        self.rows = doc.get("Rows") or []
        self.index = {r.get("Name"): r for r in self.rows if isinstance(r, dict)}

    def __len__(self) -> int:
        return len(self.rows)


class GameData:
    """All game tables the mining script needs, loaded from an extraction dir."""

    #: (table name, in-pak relative path, required) — optional tables are
    #: discovered by basename when their path is ``None``.
    TABLE_SPECS = (
        ("D_MetaCurrency", "Currency/D_MetaCurrency.json", True),
        ("D_AccountFlags", "Flags/D_AccountFlags.json", True),
        ("D_ProspectList", "Prospects/D_ProspectList.json", True),
        ("D_Talents", "Talents/D_Talents.json", True),
        ("D_TalentTrees", "Talents/D_TalentTrees.json", True),
        # hunt display names for the Great Hunt talent trees (optional:
        # missing rows fall back to humanized tree names)
        ("D_TalentArchetypes", "Talents/D_TalentArchetypes.json", False),
        ("D_FactionMissions", "Factions/D_FactionMissions.json", True),
        ("D_WorkshopItems", "MetaWorkshop/D_WorkshopItems.json", True),
        ("D_ItemTemplate", "Items/D_ItemTemplate.json", True),
        ("D_ItemsStatic", "Items/D_ItemsStatic.json", True),
        ("D_Itemable", "Traits/D_Itemable.json", True),
        ("D_PlayerTalentModifiers", "Talents/D_PlayerTalentModifiers.json", False),
        ("D_LivingItemShopItems", None, False),
    )

    def __init__(self, extract_dir: str):
        self.extract_dir = extract_dir
        self.tables = {}
        missing = []
        for name, rel_path, required in self.TABLE_SPECS:
            doc = self._load(name, rel_path)
            if doc is None:
                if required:
                    missing.append(name)
                continue
            self.tables[name] = Table(name, rel_path or "(discovered)", doc)
        if missing:
            raise SystemExit(
                "data.pak is missing required table(s): " + ", ".join(missing)
                + "\nIs this really an ICARUS install? (looked in %s)" % extract_dir)
        self._build_indexes()

    # -- loading ------------------------------------------------------------

    def _load(self, name: str, rel_path):
        path = None
        if rel_path:
            candidate = os.path.join(self.extract_dir, rel_path)
            if os.path.isfile(candidate):
                path = candidate
        if path is None:
            wanted = name + ".json"
            for root, _dirs, files in os.walk(self.extract_dir):
                if wanted in files:
                    path = os.path.join(root, wanted)
                    break
        if path is None:
            return None
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)

    def _build_indexes(self):
        # talent RowName (lowercased) -> faction mission RowNames rewarding it
        # (Great Hunt missions carry their talent under ``GreatHuntReward``
        # instead of ``TalentsRewarded`` - the same {RowName} shape)
        self._talent_missions = defaultdict(list)
        for mission in self.rows("D_FactionMissions"):
            mission_name = mission.get("Name")
            for field in ("TalentsRewarded", "GreatHuntReward"):
                for talent in mission.get(field) or []:
                    row_name = talent.get("RowName")
                    if row_name:
                        self._talent_missions[row_name.lower()].append(mission_name)
        # faction mission RowName -> prospect RowNames referencing it, and
        # -> the mission's in-game display name: the DropName of the first
        # referencing prospect row (table order), unwrapped from its loc
        # string and kept as mined (e.g. GH_Ape_B -> "ENCLAVE")
        self._prospects_by_mission = defaultdict(list)
        self._mission_displays = {}
        # prospect RowName (lowercased) -> its faction mission RowName, so a
        # talent can resolve to the mission its own ExtraData prospect row
        # belongs to (see mission_for_talent)
        self._prospect_mission = {}
        for prospect in self.rows("D_ProspectList"):
            faction = prospect.get("FactionMission") or {}
            mission_name = faction.get("RowName")
            if not mission_name:
                continue
            prospect_name = prospect.get("Name")
            self._prospects_by_mission[mission_name].append(prospect_name)
            if prospect_name:
                self._prospect_mission[str(prospect_name).lower()] = mission_name
            if mission_name not in self._mission_displays:
                display = clean_display(prospect.get("DropName"))
                if display:
                    self._mission_displays[mission_name] = display
        # prospect RowName -> account-flag indices rewarded from it
        self._flag_indices_by_prospect = defaultdict(list)
        for index, flag in enumerate(self.rows("D_AccountFlags")):
            for mission in flag.get("RewardedFromMissions") or []:
                row_name = mission.get("RowName")
                if row_name:
                    self._flag_indices_by_prospect[row_name].append(index)
        # case-insensitive talent lookup (data.json uses some upper-case
        # spellings like Prospect_STYX_* / Prospect_PRO_* that the game stores
        # as Prospect_Styx_* / Prospect_Pro_*)
        self._talent_ci = {
            row.get("Name", "").lower(): row for row in self.rows("D_Talents")}

    # -- accessors ----------------------------------------------------------

    def table(self, name: str):
        return self.tables.get(name)

    def rows(self, name: str) -> list:
        table = self.tables.get(name)
        return table.rows if table else []

    def row(self, name: str, row_name):
        table = self.tables.get(name)
        return table.index.get(row_name) if table else None

    def talent_ci(self, talent_name: str):
        return self._talent_ci.get((talent_name or "").lower())

    def workshop_talent_rows(self) -> list:
        return [r for r in self.rows("D_Talents")
                if str(r.get("Name", "")).startswith("Workshop_")]

    # -- display-name chains --------------------------------------------------

    def item_template_display(self, template_row_name):
        """``D_ItemTemplate`` row -> ``D_ItemsStatic`` -> ``D_Itemable`` name."""
        template = self.row("D_ItemTemplate", template_row_name)
        if not template:
            return None
        static = self.row("D_ItemsStatic",
                          (template.get("ItemStaticData") or {}).get("RowName"))
        if not static:
            return None
        itemable = self.row("D_Itemable",
                            (static.get("Itemable") or {}).get("RowName"))
        if not itemable:
            return None
        return clean_display(itemable.get("DisplayName"))

    def workshop_item_display(self, meta_row_name):
        """``D_WorkshopItems`` ``Meta_*`` row -> item display name."""
        item = self.row("D_WorkshopItems", meta_row_name)
        if not item:
            return None
        return self.item_template_display((item.get("Item") or {}).get("RowName"))

    def workshop_talent_display(self, talent_row):
        """Display name for a ``Workshop_*`` talent row (chain or own text)."""
        extra = (talent_row.get("ExtraData") or {}).get("RowName")
        if extra:
            display = self.workshop_item_display(extra)
            if display:
                return display
        return clean_display(talent_row.get("DisplayName")) or None

    def _reward_row_display(self, table_name: str, row_name):
        row = self.row(table_name, row_name)
        if not row:
            return None
        return clean_display(row.get("DisplayName")) or None

    # -- account flags ---------------------------------------------------------

    def flag_description(self, flag_row: dict) -> str:
        """Auto-generate a ``Unlocked_Flags`` rewards description from a row.

        Mirrors the style of the curated editor text: the display names of
        everything the flag grants (blueprints, workshop items, talent-modifier
        sets, legendary rewards), falling back to the humanized row name.
        """
        parts = []
        for unlock in flag_row.get("BlueprintUnlocks") or []:
            name = unlock.get("RowName")
            parts.append(self.item_template_display(name) or humanize(name))
        for unlock in flag_row.get("WorkshopUnlocks") or []:
            name = unlock.get("RowName")
            parts.append(self.workshop_item_display(name) or humanize(name))
        for unlock in flag_row.get("TalentModifierUnlocks") or []:
            name = unlock.get("RowName")
            parts.append(self._reward_row_display("D_PlayerTalentModifiers", name)
                         or humanize(name))
        for unlock in flag_row.get("LegendaryRewards") or []:
            name = unlock.get("RowName")
            parts.append(self._reward_row_display("D_LivingItemShopItems", name)
                         or humanize(name))
        if not parts:
            return humanize(flag_row.get("Name", ""))
        seen = set()
        unique = []
        for part in parts:
            if part and part not in seen:
                seen.add(part)
                unique.append(part)
        return ", ".join(unique) if unique else humanize(flag_row.get("Name", ""))

    # -- mission / talent / flag derivations -----------------------------------

    def mission_for_talent_default(self, talent_name: str):
        """First faction mission RowName rewarding *talent_name* in table
        order, ignoring the ``ExtraData`` preference of
        :meth:`mission_for_talent` - the resolution rule older ``data.json``
        builds used (the mining script compares against it to spot an old
        entry whose label belonged to an overridden mission).
        """
        missions = self._talent_missions.get((talent_name or "").lower())
        return missions[0] if missions else None

    def mission_for_talent(self, talent_name: str):
        """Faction mission RowName rewarding *talent_name* (ci match).

        A talent can be rewarded by several missions (the exploration
        talents are bonus rewards on unrelated ones); when the talent's
        own prospect row (``ExtraData``) references one of the rewarding
        missions, that one wins - it is the mission the in-game prospect
        UI shows the talent under (``Prospect_OLY_Omni_Exploration`` ->
        ``SPIRIT WALK``, not ``OLY_Arctic_Scan`` -> ``SNOWBLIND``).
        Otherwise the first mission in table order wins.

        When *no* mission lists the talent, its ``ExtraData`` prospect row
        still resolves the mission: a game-data copy-paste bug orphans
        ``Prospect_ELY_SQ_Wildlife`` (``ELY_SQ_Wildlife``'s
        ``TalentsRewarded`` lists ``Prospect_PRO_SQ_Wildlife``, the
        Prometheus talent, instead of its own), and without the fallback
        the Elysium WILDLIFE SPECIALIST mission would never be mined.
        """
        key = (talent_name or "").lower()
        row = self._talent_ci.get(key)
        preferred = None
        if row:
            extra = (row.get("ExtraData") or {}).get("RowName")
            if extra and extra != "None":
                preferred = self._prospect_mission.get(str(extra).lower())
        missions = self._talent_missions.get(key)
        if missions:
            if preferred and preferred in missions:
                return preferred
            return missions[0]
        return preferred

    def mission_display_name(self, mission_row_name):
        """In-game display name of a faction mission, or ``None``.

        The ``DropName`` of the first ``D_ProspectList`` row referencing
        the mission (the name the prospect UI shows), unwrapped from its
        loc string and kept as mined - casing included.
        """
        return self._mission_displays.get(mission_row_name)

    def talent_prospect_keys(self, talent_row: dict, mission_row_name):
        """Prospect-row keys a mission entry can be rewarded through.

        Union of: the talent's ``ExtraData`` prospect row, the mission row
        name itself (story missions share the name), and every prospect row
        whose ``FactionMission`` points at the mission.
        """
        keys = set()
        extra = (talent_row.get("ExtraData") or {}).get("RowName")
        if extra and extra != "None":
            keys.add(extra)
        if mission_row_name:
            keys.add(mission_row_name)
            keys.update(self._prospects_by_mission.get(mission_row_name, ()))
        return keys

    def flag_indices_for_keys(self, keys) -> list:
        """Sorted account-flag indices whose ``RewardedFromMissions`` hits *keys*."""
        return sorted({index
                       for key in keys
                       for index in self._flag_indices_by_prospect.get(key, ())})