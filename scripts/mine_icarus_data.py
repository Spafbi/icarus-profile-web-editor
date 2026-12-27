#!/usr/bin/env python3
r"""Data-mine a local ICARUS install to refresh the web editor's ``data.json``.

Icarus (UE 4.27) ships its data-driven tables as plain JSON inside
``<game>/Icarus/Content/Data/data.pak``.  This script extracts that pak
(repak: pak v11 + Oodle) and **rebuilds** the four game-derived catalogue
sections of ``data.json`` from the mined game data:

* ``MetaResources``      <- ``D_MetaCurrency``
* ``Mission_Talents``    <- ``D_Talents`` + ``D_FactionMissions`` +
                           ``D_ProspectList`` + ``D_AccountFlags``
                           (the four prospect trees become one map each;
                           every ``GreatHunt_*`` talent tree with missions
                           becomes a ``Great Hunts: <hunt>`` map - the hunt
                           name is mined from ``D_TalentArchetypes``; each
                           entry's ``mission`` value is the in-game display
                           name mined from the referencing ``D_ProspectList``
                           row's ``DropName`` - kept as mined, e.g.
                           ``GH_Ape_B`` -> ``ENCLAVE`` - falling back to the
                           mission RowName when no DropName exists; a
                           mission rewarding several talents becomes one
                           entry carrying them all in a ``Talents`` array;
                           a talent rewarded by several missions resolves to
                           the mission its own ``ExtraData`` prospect row
                           references - ``Prospect_OLY_Omni_Exploration`` is
                           ``SPIRIT WALK``, not ``SNOWBLIND`` - else the
                           first in table order)
* ``Unlocked_Flags``     <- ``D_AccountFlags``      (flag value = 0-based row index)
* ``Workshop_Talents``   <- ``D_Talents`` (``Workshop_*``; ``*Reroute*``
                           respec talents are ignored) + ``D_WorkshopItems``
                           + item display-name chains

Curation survives the rebuild in a dedicated ``Curated_Name`` field on every
``MetaResources`` / ``Mission_Talents`` / ``Unlocked_Flags`` entry: the
scripts never overwrite it, and the web UI shows it in place of the mined
``name`` / ``mission`` / ``rewards`` values whenever it is non-empty.  The
first run against a pre-``Curated_Name`` file migrates the old curated
values into it automatically (whenever they differ from the mined ones).
A ``Mission_Talents`` ``Curated_Name`` matching the mined display name
except for case adds nothing and is emptied on every run.

``General_Account_Unlocked_Flags`` and ``Map_Display_Weights`` are editor
choices kept in ``scripts/defaults.json``: whenever data.json is created or
updated, keys that are missing or differ there are synced in from it.

``--defaults`` writes the four sections into a separate
``data.defaults.json`` instead: built from game data alone, with data.json
neither read nor updated - a pristine baseline to diff against after a game
update.

Requires:  pip install repak   (see scripts/requirements.txt)

Examples (POSIX and Windows path styles both work):
  Linux    python3 scripts/mine_icarus_data.py ~/.local/share/Steam/steamapps/common/Icarus --dry-run -v
  Windows  py -3 scripts\mine_icarus_data.py "C:\Program Files (x86)\Steam\steamapps\common\Icarus" --dry-run -v
  python3 scripts/mine_icarus_data.py "<install dir>" --sections missions,flags
  python3 scripts/mine_icarus_data.py "<install dir>" --defaults
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from icarus_gamedata import (  # noqa: E402
    GameData,
    clean_display,
    extract_data_pak,
    find_data_pak,
    humanize,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Prospect talent tree -> Mission_Talents map key.
TREE_TO_MAP = {
    "Prospect_Olympus": "Olympus",
    "Prospect_Styx": "Styx",
    "Prospect_Prometheus": "Prometheus",
    "Prospect_Elysium": "Elysium",
}

#: Great Hunt talent trees -> Mission_Talents map keys (see
#: ``great_hunt_maps``). The trees are discovered, not listed: every
#: ``D_Talents`` row whose ``TalentTree`` starts with this prefix belongs
#: to a Great Hunt, and the hunt's display name behind the map key is
#: mined from the matching ``D_TalentArchetypes`` row (``GreatHunt_Ape``
#: -> "Garganutan" -> ``"Great Hunts: Garganutan"``). The ``*Reroute*``
#: respec and ``*_Choice`` talents of a hunt carry no ``GreatHuntReward``
#: mission, so the mission lookup filters them out automatically.
GH_TREE_PREFIX = "GreatHunt_"
GH_MAP_PREFIX = "Great Hunts: "

#: ``Workshop_*`` talent tree -> editor Workshop_Talents category name.
#: (The editor merges the game's three creature trees into one "Creatures"
#: category; unknown trees fall back to a humanized tree name.)
TREE_CATEGORY = {
    "Workshop_Envirosuits": "Envirosuits",
    "Workshop_Armors": "Armor",
    "Workshop_Backpacks": "Backpacks",
    "Workshop_Modules": "Modules",
    "Workshop_Gadgets": "Gadgets",
    "Workshop_Axes": "Axes",
    "Workshop_Pickaxes": "Pickaxes",
    "Workshop_Knives": "Knives",
    "Workshop_Spears": "Spears",
    "Workshop_Sickles": "Sickles",
    "Workshop_Hammers": "Hammers",
    "Workshop_Bows": "Bows",
    "Workshop_Crossbows": "Crossbows",
    "Workshop_Firearms": "Firearms",
    "Workshop_Deployables": "Deployables",
    "Workshop_Farming": "Farming",
    "Workshop_Consumables": "Consumables",
    "Workshop_Extraction": "Extraction",
    "Workshop_Resources": "Raw Resources",
    "Workshop_Resources_Refined": "Refined Resources",
    "Workshop_Creatures": "Creatures",
    "Workshop_Tames": "Creatures",
    "Workshop_Pets": "Creatures",
    "Workshop_Creature_Equipment": "Creature Equipment",
    "Workshop_Biolab": "Norex",
}

DEFAULT_NEW_META = {"addStep": 100, "setMax": 999999}

#: Editor-choice maps (``General_Account_Unlocked_Flags``,
#: ``Map_Display_Weights``) live in this file next to the scripts; whenever
#: data.json is created or updated, keys that are missing or differ from it
#: are synced in.
DEFAULTS_JSON_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "defaults.json")


def seed_curated_name(prev_entry, old_value, mined_value) -> str:
    """``Curated_Name`` for an entry being rebuilt from game data.

    1. the entry's existing ``Curated_Name`` (never overwritten by the
       scripts), else
    2. the old value of the entry's mined-name field (``name`` / ``mission``
       / ``rewards``) when it differs from the new mined value - a one-time
       migration of the pre-``Curated_Name`` curation, else
    3. ``""`` - nothing curated, so the UI shows the mined value.
    """
    curated = (prev_entry or {}).get("Curated_Name")
    if isinstance(curated, str) and curated:
        return curated
    if isinstance(old_value, str) and old_value and old_value != mined_value:
        return old_value
    return ""


def great_hunt_maps(gd: GameData, details: list) -> dict:
    """Great Hunt talent tree RowName -> Mission_Talents map key.

    Ordered by ``D_TalentArchetypes`` row order (the game's hunt order:
    Quarrite, Rimetusk, Garganutan - matching ``Map_Display_Weights``).
    Trees whose archetype row is missing or un-named fall back to the
    humanized tree suffix (reported); trees only used by ``D_Talents``
    are appended the same way, so a future hunt still gets a map key.
    """
    out = {}
    for row in gd.rows("D_TalentArchetypes"):
        tree = row.get("Name", "")
        if not str(tree).startswith(GH_TREE_PREFIX):
            continue
        name = clean_display(row.get("DisplayName"))
        if not name:
            name = humanize(str(tree).removeprefix(GH_TREE_PREFIX))
            details.append("note: Great Hunt tree %r has no usable "
                           "D_TalentArchetypes DisplayName (map name derived "
                           "from the tree name)" % tree)
        out[tree] = GH_MAP_PREFIX + name
    known = set(out)
    for row in gd.rows("D_Talents"):
        tree = (row.get("TalentTree") or {}).get("RowName") or ""
        if tree.startswith(GH_TREE_PREFIX) and tree not in known:
            known.add(tree)
            out[tree] = GH_MAP_PREFIX + humanize(tree.removeprefix(GH_TREE_PREFIX))
            details.append("note: Great Hunt tree %r not in D_TalentArchetypes "
                           "(map name derived from the tree name)" % tree)
    return out


# ---------------------------------------------------------------------------
# Formatting-preserving JSON serializer
# ---------------------------------------------------------------------------

def _is_scalar(value) -> bool:
    return isinstance(value, (str, int, float, bool, type(None)))


def icarus_dumps(value, indent: int = 0) -> str:
    """Serialize like the hand-formatted ``data.json``.

    4-space indentation; lists whose items are all scalars are emitted inline
    (``[ 3, 4, 95 ]``), matching the existing file's style.
    """
    pad = " " * indent
    if isinstance(value, dict):
        if not value:
            return "{}"
        lines = ["{"]
        items = list(value.items())
        for position, (key, item) in enumerate(items):
            comma = "," if position < len(items) - 1 else ""
            lines.append('%s    %s: %s%s' % (
                pad, json.dumps(key, ensure_ascii=False),
                icarus_dumps(item, indent + 4), comma))
        lines.append(pad + "}")
        return "\n".join(lines)
    if isinstance(value, list):
        if not value:
            return "[]"
        if all(_is_scalar(item) for item in value):
            return "[ " + ", ".join(json.dumps(item, ensure_ascii=False)
                                    for item in value) + " ]"
        lines = ["["]
        for position, item in enumerate(value):
            comma = "," if position < len(value) - 1 else ""
            lines.append("%s    %s%s" % (
                pad, icarus_dumps(item, indent + 4), comma))
        lines.append(pad + "]")
        return "\n".join(lines)
    return json.dumps(value, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Section builders — each returns (new_value, summary_lines, detail_lines)
# ---------------------------------------------------------------------------

def build_meta_resources(gd: GameData, existing: dict):
    old = existing.get("MetaResources") or {}
    rows = gd.rows("D_MetaCurrency")
    out = {}
    details = []
    added = []
    curated_count = 0
    for row in rows:
        name = row.get("Name")
        display = clean_display(row.get("DisplayName"))
        prev = old.get(name)
        if not isinstance(prev, dict):
            prev = {}
        curated = seed_curated_name(prev, prev.get("name"), display)
        if curated:
            curated_count += 1
        add_step = prev.get("addStep")
        set_max = prev.get("setMax")
        if not isinstance(add_step, int) or isinstance(add_step, bool):
            add_step = DEFAULT_NEW_META["addStep"]
        if not isinstance(set_max, int) or isinstance(set_max, bool):
            set_max = DEFAULT_NEW_META["setMax"]
        out[name] = {"name": display,
                     "addStep": add_step,
                     "setMax": set_max,
                     "Curated_Name": curated}
        if name not in old:
            added.append(name)
            details.append("NEW meta resource %r (name=%r, addStep=%d, setMax=%d)"
                           % (name, display, add_step, set_max))
    game_names = set(out)
    stale = [key for key in old if key not in game_names]
    for key in stale:
        details.append("dropped %r: in data.json but not in D_MetaCurrency "
                       "(Curated_Name=%r)"
                       % (key, (old[key] or {}).get("Curated_Name", "")))
    summary = ["%d game rows | %d new | %d stale dropped | %d Curated_Names"
               % (len(rows), len(added), len(stale), curated_count)]
    return out, summary, details


def build_mission_talents(gd: GameData, existing: dict):
    old = existing.get("Mission_Talents") or {}
    # map list: the existing file's maps, else the known prospect trees
    maps = list(old.keys()) or list(TREE_TO_MAP.values())

    # Great Hunt talent trees -> "Great Hunts: <hunt>" map keys (hunt names
    # mined from D_TalentArchetypes); those maps join `maps` below once the
    # game actually rewards them
    gh_details = []
    gh_maps = great_hunt_maps(gd, gh_details)

    # previous entries by lower-cased talent RowName (first occurrence wins;
    # pre-Curated_Name files may contain exact duplicate entries), plus the
    # map each was filed under
    prev_by_talent = {}
    prev_map_of = {}
    for map_name, entries in old.items():
        for entry in entries:
            key = str(entry.get("talent", "")).lower()
            if key and key not in prev_by_talent:
                prev_by_talent[key] = entry
                prev_map_of[key] = map_name

    # game pairs: (map, mission RowName, talent row) in D_Talents order,
    # deduplicated per talent (first faction mission wins). Prospect-tree
    # maps must already be in the file's map list (a map pruned from
    # data.json stays pruned); Great Hunt maps are always collected and
    # join the list below when they have entries.
    game_by_map = {}
    seen = set()
    for row in gd.rows("D_Talents"):
        talent_name = row.get("Name", "")
        tree = (row.get("TalentTree") or {}).get("RowName")
        map_name = TREE_TO_MAP.get(tree)
        is_great_hunt = tree in gh_maps
        if is_great_hunt:
            map_name = gh_maps[tree]
        if not map_name or (not is_great_hunt and map_name not in maps):
            continue
        mission = gd.mission_for_talent(talent_name)
        if not mission:
            continue
        key = talent_name.lower()
        if key in seen:
            continue
        seen.add(key)
        game_by_map.setdefault(map_name, []).append((mission, row))

    # Great Hunt maps with mission entries join the map list (in
    # D_TalentArchetypes order); a hunt tree without missions (unreleased
    # content) stays out instead of emitting an empty map
    for map_name in gh_maps.values():
        if game_by_map.get(map_name) and map_name not in maps:
            maps.append(map_name)

    out = {}
    details = []
    details.extend(gh_details)
    added = []
    renamed = []
    moved = []
    merged = []
    mission_changes = []
    rowname_fallback = set()
    flag_notes = []
    emitted = set()
    # (map, mission RowName) -> first non-empty Curated_Name seen
    mission_curated = {}

    for map_name in maps:
        entries = []
        # a mission rewards every talent of its TalentsRewarded - group the
        # map's (mission, talent) pairs by mission RowName so a mission
        # rewarding several talents (e.g. Styx OMPHALOS: Expedition +
        # Exploration) becomes ONE entry carrying all of them
        rows_by_mission = {}
        mission_order = []
        for mission, row in game_by_map.get(map_name, []):
            if mission not in rows_by_mission:
                rows_by_mission[mission] = []
                mission_order.append(mission)
            rows_by_mission[mission].append(row)

        for mission in mission_order:
            rows = rows_by_mission[mission]
            talents = [row.get("Name", "") for row in rows]
            for talent in talents:
                emitted.add(talent.lower())
            # the entry's `mission` value is the in-game display name from
            # the referencing prospect row's DropName (kept as mined); the
            # mission RowName stays the internal identity (prospect/flag
            # lookups, report lines)
            display = gd.mission_display_name(mission)
            if not display:
                display = mission
                rowname_fallback.add(talents[0].lower())
                details.append("%s/%s: no D_ProspectList DropName - the "
                               "mission shows as its RowName" % (map_name,
                                                                 mission))
            if len(rows) > 1:
                merged.append((map_name, mission, display, talents))
            # per-talent reports + the previous entries they map to (kept
            # as (row, prev) pairs: the seed below matches them back to
            # their talent row)
            prevs = []
            for row in rows:
                talent = row.get("Name", "")
                key = talent.lower()
                prev = prev_by_talent.get(key)
                if prev is None:
                    if talent == talents[0]:
                        added.append((map_name, mission, display, talent))
                elif prev.get("talent") != talent:
                    renamed.append((prev.get("talent"), talent))
                else:
                    prevs.append((row, prev))
                    # same talent, same map, different mission: the entry's
                    # identity is unchanged but the mission it shows moved
                    # (ExtraData preference) - a display-shaped old value
                    # (RowName-shaped ones are the old scheme, not names)
                    prev_display = prev.get("mission")
                    if (isinstance(prev_display, str)
                            and "_" not in prev_display
                            and prev_display != display):
                        mission_changes.append((map_name, talent,
                                                prev_display, display))
                if prev and prev_map_of.get(key) not in (None, map_name):
                    moved.append((prev_map_of[key], map_name, talent))

            # Curated_Name seeding across the mission's talents: the first
            # non-empty seed wins.  One-time scheme change: old files stored
            # the mission RowName in `mission` - a RowName is never a
            # curated display name (DropNames contain no underscores, every
            # mission RowName does), so a RowName-shaped old value seeds no
            # Curated_Name.  A display-shaped old value seeds only while it
            # still describes this entry's mission: when the ExtraData
            # preference moved the talent off the first rewarding mission,
            # the old label belonged to the overridden mission - seeding it
            # would pin the stale name (Prospect_OLY_Omni_Exploration:
            # 'SNOWBLIND' must not survive the move to 'SPIRIT WALK').
            curated = ""
            for row, prev in prevs:
                prev_mission = prev.get("mission")
                if isinstance(prev_mission, str) and "_" in prev_mission:
                    prev_mission = None
                if (prev_mission is not None and mission !=
                        gd.mission_for_talent_default(row.get("Name", ""))):
                    prev_mission = None
                seeded = seed_curated_name(prev, prev_mission, display)
                if seeded:
                    curated = seeded
                    break
            if not curated:
                # brand-new talent: reuse the Curated_Name another entry of
                # the same faction mission already established
                curated = mission_curated.get((map_name, mission), "")
                if curated:
                    details.append("%s/%s: Curated_Name=%r reused from a "
                                   "sibling mission entry"
                                   % (map_name, mission, curated))
            # a Curated_Name matching the mined display name except for
            # case adds nothing (the UI would show the same name either
            # way) - empty it so the mined value stands on its own; stable
            # across rebuilds (an emptied entry is never re-seeded)
            if curated and curated.lower() == display.lower():
                details.append("%s/%s: Curated_Name=%r cleared - matches the "
                               "mined mission name %r except for case"
                               % (map_name, mission, curated, display))
                curated = ""
            if curated:
                mission_curated.setdefault((map_name, mission), curated)
            entries.append(make_mission_entry(
                gd, mission, display, rows, curated, prevs, flag_notes,
                map_name))
        out[map_name] = entries

    # previous entries the rebuilt catalogue no longer rewards
    dropped = [key for key in prev_by_talent if key not in emitted]
    for key in dropped:
        entry = prev_by_talent[key]
        details.append("dropped %s/%s: not rewarded by any prospect talent "
                       "anymore (Curated_Name=%r)"
                       % (prev_map_of.get(key), entry.get("talent"),
                          entry.get("Curated_Name", "")))

    for map_name, mission, display, talent in added:
        suffix = ("  (no D_ProspectList DropName - the mission shows as its "
                  "RowName; curate it)"
                  if talent.lower() in rowname_fallback else "")
        details.append("NEW mission entry [%s] %s (%s) -> %s%s"
                       % (map_name, display, mission, talent, suffix))
    for old_talent, new_talent in renamed:
        details.append("talent spelling normalized: %s -> %s"
                       % (old_talent, new_talent))
    for old_map, map_name, talent in moved:
        details.append("talent %s moved: %r -> %r" % (talent, old_map, map_name))
    for map_name, talent, old, new in mission_changes:
        details.append("[%s] mission for %s re-assigned: %r -> %r"
                       % (map_name, talent, old, new))
    for map_name, mission, display, talents in merged:
        details.append("[%s] %s: mission merges %d talents into one entry "
                       "(%s)" % (map_name, display, len(talents),
                                 ", ".join(talents)))
    for line in flag_notes:
        details.append(line)

    summary = ["%d maps | %d game pairs | %d new | %d dropped | %d renamed | %d moved | %d flag notes"
               % (len(maps), sum(len(v) for v in game_by_map.values()),
                  len(added), len(dropped), len(renamed), len(moved),
                  len(flag_notes))]
    if merged:
        summary[0] += (" | %d multi-talent missions merged" % len(merged))
    if mission_changes:
        summary[0] += (" | %d mission%s re-assigned"
                       % (len(mission_changes),
                          "" if len(mission_changes) == 1 else "s"))
    if rowname_fallback:
        summary[0] += (" | %d fall back to RowName (no DropName)"
                       % len(rowname_fallback))
    return out, summary, details


def make_mission_entry(gd: GameData, mission: str, display: str,
                       talent_rows: list, curated: str, prev_entries: list,
                       flag_notes: list, map_name: str) -> dict:
    """Build one Mission_Talents entry: mined data + preserved curation.

    ``mission`` is the mission RowName - the entry's internal identity
    (prospect/flag lookups, report lines); ``display`` is the mined
    in-game display name emitted as the entry's ``mission`` value.
    ``talent_rows`` are the talent rows the mission rewards - a mission can
    reward several (Expedition + Exploration pairs); the first is emitted
    as ``talent`` (the entry's identity) and, when there is more than one,
    all of them as ``Talents``.  ``prev_entries`` are the previous data.json
    entries the mission's talents matched, as ``(row, entry)`` pairs (the
    rows pair them back for curation seeding; only the flag comparison
    happens here).  ``UnlockedFlags`` is the union across the mission's
    talents.
    """
    keys = set()
    for row in talent_rows:
        keys |= gd.talent_prospect_keys(row, mission)
    flags = gd.flag_indices_for_keys(keys)
    talents = [row.get("Name") for row in talent_rows]
    entry = {"mission": display,
             "talent": talents[0]}
    if len(talents) > 1:
        entry["Talents"] = talents
    entry["Curated_Name"] = curated
    if flags:
        entry["UnlockedFlags"] = flags
    if prev_entries:
        prev_flags = sorted({f for _row, prev in prev_entries
                             for f in (prev.get("UnlockedFlags") or [])})
        if prev_flags != sorted(flags):
            flag_notes.append("%s/%s: UnlockedFlags %s -> %s"
                              % (map_name, mission, prev_flags, flags))
    return entry


def build_unlocked_flags(gd: GameData, existing: dict):
    old = existing.get("Unlocked_Flags") or []
    rows = gd.rows("D_AccountFlags")

    # previous entries by flag value (first occurrence wins)
    prev = {}
    for entry in old:
        if isinstance(entry, dict) and "talent" in entry:
            prev.setdefault(int(entry["talent"]), entry)

    out = []
    details = []
    curated_count = 0
    # Flag value == 0-based row index in D_AccountFlags (the game generates a
    # UEnum from the table in row order).  Curated descriptions are therefore
    # position-aligned; a game patch that inserts rows would shift them, so
    # the report lists every flag's RowName - the purely generated texts for
    # spot-checking.
    for index, row in enumerate(rows):
        p = prev.get(index)
        text = gd.flag_description(row)
        curated = seed_curated_name(p, p.get("rewards") if p else None, text)
        if curated:
            curated_count += 1
            details.append("flag %d (%s): Curated_Name=%r"
                           % (index, row.get("Name"), curated))
        else:
            details.append("flag %d (%s): %r  [generated]"
                           % (index, row.get("Name"), text))
        out.append({"talent": index, "rewards": text, "Curated_Name": curated})

    stale = {flag: entry for flag, entry in prev.items() if flag >= len(rows)}
    for flag in sorted(stale):
        entry = stale[flag]
        details.append("dropped flag %d: beyond %d game rows (rewards=%r, "
                       "Curated_Name=%r)"
                       % (flag, len(rows), entry.get("rewards", ""),
                          entry.get("Curated_Name", "")))

    summary = ["%d game flags | %d generated | %d Curated_Names | %d stale dropped"
               % (len(rows), len(rows) - curated_count, curated_count,
                  len(stale))]
    return out, summary, details


def build_workshop_talents(gd: GameData, existing: dict):
    old = existing.get("Workshop_Talents") or {}

    # previous entries keyed by lower-cased RowName: (category, display)
    prev_by_row = {}
    for category, entries in old.items():
        for display, row_name in entries.items():
            prev_by_row.setdefault(str(row_name).lower(), (category, display))

    game_rows = gd.workshop_talent_rows()
    game_rn = {str(row.get("Name", "")).lower() for row in game_rows}

    out = {}
    details = []
    added = []
    renamed = []
    moved = []
    dropped = []
    skipped_reroute = []
    unmapped_trees = set()

    for row in game_rows:
        row_name = row.get("Name", "")
        key = row_name.lower()
        if "reroute" in key:
            # *Reroute* respec talents are ignored on purpose: they just
            # clutter the Workshop tabs (see README, "Refreshing data.json")
            skipped_reroute.append(row_name)
            continue
        tree = (row.get("TalentTree") or {}).get("RowName")
        category = TREE_CATEGORY.get(tree)
        if category is None:
            category = humanize((tree or "Workshop").removeprefix("Workshop_"))
            unmapped_trees.add(tree)
        display = gd.workshop_talent_display(row)
        fallback = display is None
        if fallback:
            display = humanize(row_name)
        bucket = out.setdefault(category, {})
        if display in bucket:
            details.append("WARNING: [%s] display %r already used - talent %s "
                           "not listed" % (category, display, row_name))
            continue
        bucket[display] = row_name
        prev = prev_by_row.get(key)
        if prev is None:
            added.append((category, display, row_name, fallback))
            details.append("NEW workshop talent [%s] %r -> %s%s"
                           % (category, display, row_name,
                              "  (display fallback: humanized RowName)" if fallback
                              else ""))
        else:
            if prev[1] != display:
                renamed.append((row_name, prev[1], display))
                details.append("display name changed: %s: %r -> %r"
                               % (row_name, prev[1], display))
            if prev[0] != category:
                moved.append((row_name, prev[0], category))
                details.append("moved %s: %r -> %r" % (row_name, prev[0], category))

    # previous entries no longer among the game's Workshop_* talents
    for category, entries in old.items():
        for display, row_name in entries.items():
            if str(row_name).lower() not in game_rn:
                dropped.append((category, display, row_name))
                details.append("dropped [%s] %r: not among game Workshop_* "
                               "talents" % (category, row_name))

    for tree in sorted(unmapped_trees):
        details.append("note: tree %r not in TREE_CATEGORY (derived name used)" % tree)

    total = sum(len(entries) for entries in out.values())
    summary = ["%d game talents | %d categories | %d new | %d renamed | %d moved | %d dropped | %d total | %d reroute ignored"
               % (len(game_rows), len(out), len(added), len(renamed), len(moved),
                  len(dropped), total, len(skipped_reroute))]
    return out, summary, details


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

BUILDERS = {
    "meta": ("MetaResources", build_meta_resources),
    "missions": ("Mission_Talents", build_mission_talents),
    "flags": ("Unlocked_Flags", build_unlocked_flags),
    "workshop": ("Workshop_Talents", build_workshop_talents),
}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Data-mine a local ICARUS install and rebuild the web "
                    "editor's data.json catalogues (game data always wins; "
                    "curated names survive in each entry's Curated_Name "
                    "field). General_Account_Unlocked_Flags and "
                    "Map_Display_Weights are synced from defaults.json.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="examples (either path style works):\n"
               "  Linux    python3 scripts/mine_icarus_data.py "
               "~/.local/share/Steam/steamapps/common/Icarus --dry-run -v\n"
               "  Windows  py -3 scripts\\mine_icarus_data.py "
               "\"C:\\Program Files (x86)\\Steam\\steamapps\\common\\Icarus\" "
               "--dry-run -v\n"
               "  python3 scripts/mine_icarus_data.py \"<install dir>\" "
               "--sections missions,flags\n")
    parser.add_argument(
        "game_dir",
        help="ICARUS install root - the folder containing Icarus.exe, "
             "Engine/ and Icarus/ (e.g. .../steamapps/common/Icarus; "
             "POSIX or Windows path style)")
    parser.add_argument(
        "--data-json", default=os.path.join(REPO_ROOT, "data.json"),
        help="path to data.json to rebuild / create (default: repo root)")
    parser.add_argument(
        "--defaults-json", default=DEFAULTS_JSON_PATH,
        help="defaults.json holding the editor-choice maps "
             "(General_Account_Unlocked_Flags, Map_Display_Weights); keys "
             "missing or differing in data.json are synced from it "
             "(default: scripts/defaults.json)")
    parser.add_argument(
        "--data-pak", default=None,
        help="explicit path to the game's Content/Data/data.pak "
             "(default: auto-detected under --game-dir)")
    parser.add_argument(
        "--sections", default="meta,missions,flags,workshop",
        help="comma-separated subset of: meta,missions,flags,workshop "
             "(default: all)")
    parser.add_argument(
        "--extract-dir", default=None,
        help="persist the extracted data.pak JSON here (default: temp dir)")
    parser.add_argument(
        "--defaults", action="store_true",
        help="write data.defaults.json (repo root) containing the sections "
             "built from game data alone - no merge; data.json is neither "
             "read nor updated")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="print the report without writing the output file")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="print per-section detail lines")
    return parser.parse_args(argv)


def print_report(title: str, summary, details, verbose: bool):
    print("\n== %s" % title)
    for line in summary:
        print("   %s" % line)
    if verbose:
        for line in details:
            print("   - %s" % line)
    elif details:
        print("   (%d detail lines - use -v)" % len(details))


def apply_defaults(doc: dict, defaults_path: str):
    """Sync the editor-choice maps from *defaults_path* into *doc* in place.

    Keys that are missing or differ from defaults.json are replaced with the
    defaults file's values; every other key is left untouched.  Returns
    (summary, details) report lines.
    """
    if not os.path.isfile(defaults_path):
        return (["defaults file not found: %s (skipped)" % defaults_path], [])
    with open(defaults_path, "r", encoding="utf-8") as handle:
        defaults = json.load(handle)
    added = updated = synced = 0
    details = []
    for key, value in defaults.items():
        if key not in doc:
            doc[key] = value
            added += 1
            details.append("defaults: added %r" % key)
        elif doc[key] != value:
            doc[key] = value
            updated += 1
            details.append("defaults: updated %r (was different)" % key)
        else:
            synced += 1
    summary = ["%d default keys | %d added | %d updated | %d already in sync"
               % (len(defaults), added, updated, synced)]
    return summary, details


def main(argv=None) -> int:
    args = parse_args(argv)

    try:
        import repak  # noqa: F401
    except ImportError:
        print("error: the 'repak' package is required (pak v11 + Oodle reader).\n"
              "Install it with:\n"
              "    pip install repak   # or: pip install -r scripts/requirements.txt\n"
              "    # PEP 668 distros: pip install --user --break-system-packages repak",
              file=sys.stderr)
        return 1

    sections = [s.strip() for s in args.sections.split(",") if s.strip()]
    unknown = [s for s in sections if s not in BUILDERS]
    if unknown:
        print("error: unknown section(s): %s (choose from %s)"
              % (", ".join(unknown), ", ".join(BUILDERS)), file=sys.stderr)
        return 2

    # --defaults mode: every section is built from game data alone and the
    # result goes to data.defaults.json; data.json is never read or updated
    defaults_mode = args.defaults
    existing = {}
    original_text = None
    if not defaults_mode:
        data_json_path = os.path.abspath(args.data_json)
        if os.path.isfile(data_json_path):
            with open(data_json_path, "r", encoding="utf-8") as handle:
                original_text = handle.read()
            existing = json.loads(original_text)
        else:
            # no data.json yet: create one from the mined game data and the
            # defaults.json editor-choice maps
            print("note: %s not found - creating it from the game data"
                  % data_json_path)

    # -- locate + extract data.pak ------------------------------------------
    data_pak = args.data_pak or find_data_pak(args.game_dir)
    print("data.pak : %s" % data_pak)

    temp_dir = None
    if args.extract_dir:
        extract_dir = os.path.abspath(args.extract_dir)
        os.makedirs(extract_dir, exist_ok=True)
    else:
        temp_dir = tempfile.mkdtemp(prefix="icarus_mining_")
        extract_dir = temp_dir
    try:
        extracted = extract_data_pak(data_pak, extract_dir)
        print("extracted: %d JSON tables into %s" % (len(extracted), extract_dir))
        gd = GameData(extract_dir)

        # -- build (+ merge) ---------------------------------------------------
        if defaults_mode:
            ordered = {}
            for section in sections:
                title, builder = BUILDERS[section]
                value, summary, details = builder(gd, existing)
                ordered[title] = value
                print_report(section, summary, details, args.verbose)
            out_path = os.path.join(REPO_ROOT, "data.defaults.json")
        else:
            new_doc = dict(existing)
            for section in sections:
                title, builder = BUILDERS[section]
                value, summary, details = builder(gd, existing)
                new_doc[title] = value
                print_report(section, summary, details, args.verbose)
            # keep the original top-level key order
            ordered = {}
            for key in existing:
                ordered[key] = new_doc[key]
            for key in new_doc:
                if key not in ordered:
                    ordered[key] = new_doc[key]
            # sync the editor-choice maps from defaults.json
            d_summary, d_details = apply_defaults(ordered, args.defaults_json)
            print_report("defaults", d_summary, d_details, args.verbose)
            out_path = os.path.abspath(args.data_json)

        serialized = icarus_dumps(ordered) + "\n"
        # sanity: the custom serializer must round-trip through json
        if json.loads(serialized) != ordered:
            print("error: serializer round-trip check failed (bug - please report)",
                  file=sys.stderr)
            return 3

        # formatting note: how far is our serializer from the current file?
        if not defaults_mode and original_text is not None:
            reserialized_old = icarus_dumps(existing) + "\n"
            if reserialized_old != original_text:
                old_lines = original_text.splitlines()
                new_lines = reserialized_old.splitlines()
                first = next((i for i, (a, b) in enumerate(zip(old_lines, new_lines))
                              if a != b), min(len(old_lines), len(new_lines)))
                print("\nformat note: re-serializing the untouched file differs from "
                      "the current one (cosmetic only; first difference at line %d)"
                      % (first + 1))

        if args.dry_run:
            size_note = (" (%d bytes -> %d bytes)" % (len(original_text), len(serialized))
                         if original_text is not None else "")
            print("\nDRY RUN - %s not written%s" % (out_path, size_note))
        else:
            with open(out_path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(serialized)
            print("\nwrote %s (%d bytes)" % (out_path, len(serialized)))

        return 0
    finally:
        if temp_dir:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())