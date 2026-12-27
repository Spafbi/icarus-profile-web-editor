# Spafbi's ICARUS Profile Editor

A lightweight, **100% client-side** web app for editing [ICARUS](https://store.steampowered.com/app/1149460/ICARUS/) (by RocketWerkz) profile save files. It lets you adjust the in-game **meta-resources** — Ren, Exotics, Respec Points, and more — **toggle account unlock flags**, **mark missions as completed** to grant their talents, and **unlock workshop blueprints**, all right in your browser.

The editor is organised into **tabs** — *Meta-Resources*, *General Account Unlocks*, *Completed Missions* (sub-tabbed by map), and *Workshop Unlocks* (sub-tabbed by category) — so the long lists stay easy to navigate.

Built with plain HTML, CSS, and vanilla JavaScript. No build step, no framework, no backend.

> 🌐 **Try it live** — a hosted copy of the editor is available on GitHub Pages: [spafbi.github.io/icarus-profile-web-editor](https://spafbi.github.io/icarus-profile-web-editor/). Open it in your browser, drop your `Profile.json` on the page, and you're ready to go — no need to clone this repository. Because the app is 100% client-side, the hosted version behaves exactly like running the files locally.

# IMPORTANT 
> This is an **unofficial fan project**. It is **not** associated with, sponsored by, or endorsed by RocketWerkz. All game assets and trademarks belong to RocketWerkz.

## A quick word of caution
To preserve the intended experience, **consider saving this tool for bug recovery or post-game convenience**. If you've already conquered the content and just want to bypass tedious grinding, it’s a great time-saver—**otherwise, it can easily take the fun out of early progression**.

---

## Features

- **Local-only / private.** Everything runs in your browser using the `FileReader` API. Your save file is **never uploaded** anywhere.
- **Drag & drop** or a traditional **file picker** to load a `Profile.json`.
- **Tabbed editor.** The four sections — *Meta-Resources*, *General Account Unlocks*, *Completed Missions*, and *Workshop Unlocks* — live in tabs, so the UI stays short. *Completed Missions* is further split into **sub-tabs per map** and *Workshop Unlocks* into **sub-tabs per category**; each sub-tab shows an `N / total` count badge (completed missions / unlocked blueprints). Tabs support mouse, keyboard (Left/Right, Home/End), and ARIA screen-reader semantics. Tabs that hold a list of toggles (*General Account Unlocks*, and every map / category sub-tab) carry a **select-all** checkbox inside their expanded panel (below the section title, where the panel has one): it turns every toggle in that panel on, or all off if they are already on. Its tri-state (checked / mixed / unchecked) and the sub-tab's `N / total` badge track the rows as you toggle them individually.
- **Safe validation.** The file is checked to be valid JSON and to contain the required `MetaResources` array, with clear, friendly error messages otherwise.
- **Full state preservation.** The whole file is parsed into memory and only the values you edit are ever modified: `Count` values inside `MetaResources`, entries in the `UnlockedFlags` list, and `Talents` (via Completed Missions and Workshop Unlocks). `UserID`, `NextChrSlot`, `DataVersion`, stats, slots, and everything else pass through **unmodified**.
- **Missing currencies are handled.** Any supported currency absent from your file is displayed as `0` and is injected (with the value you set) the moment you edit it.
- **Quick tools.** Each currency has `+N`, `Set N`, and `Reset` helpers, where `N` is per-currency in the `MetaResources` key of `data.json` (defaults: +100 / Set 999,999).
- **Unlock flag toggles.** A list of general account unlock flags (from `data.json`'s `General_Account_Unlocked_Flags`), each labeled with a human-readable description (looked up from its `Unlocked_Flags` catalogue). Toggling a flag on adds its value to `UnlockedFlags` (inserted at its sorted position); toggling it off removes it. Flags present in your file but absent from the catalogue are preserved untouched.
- **Completed Missions.** Missions are grouped per map (shown as sub-tabs); marking one completed adds its talent RowName — all of them, for a mission that rewards several talents — to `Talents` and any unlock flags it grants to `UnlockedFlags`, and unmarking removes both.
- **Workshop Unlocks.** Workshop blueprints are grouped by category (shown as sub-tabs); toggling one on adds its talent RowName to `Talents` at rank 1, exactly the way mission talents are recorded, and toggling it off removes it.
- **Data-driven catalogues.** Currency names, the unlock-flag list, its descriptions, the mission lists, and the workshop blueprint lists all live in the single `data.json` file in the project root, so entries can be added or removed per game update without touching the app code. Catalogue entries may carry a non-empty `Curated_Name`, which is shown in place of the data-mined `name` / `mission` / `rewards` values.
- **Exact export.** Downloads a `Profile.json` (case-sensitive) serialized with 2-space indentation.

### Supported currencies

| Internal `MetaRow`   | In-game display name  | Increment | Set value |
| -------------------- | --------------------- | --------- | --------- |
| `Credits`            | Ren                   | +100      | 999,999   |
| `Exotic1`            | Exotics               | +100      | 999,999   |
| `Exotic_Red`         | Stabilized Exotic     | +100      | 999,999   |
| `Biomass`            | Legendary Biomass     | +100      | 999,999   |
| `Licence`            | Legendary Licences    | +10       | 500       |
| `Exotic_Uranium`     | Uranium Rod           | +100      | 999,999   |
| `Refund`             | Respec Points         | +10       | 500       |

### Known unlock flags

The **list of flags** shown under *General Account Unlocks* comes from the `General_Account_Unlocked_Flags` key in `data.json` — a plain JSON array of flag values:

```json
"General_Account_Unlocked_Flags": [ 3, 4, 95 ]
```

Each flag's **description** is looked up from `data.json`'s `Unlocked_Flags` catalogue by matching the flag value to its `talent`; the matching `rewards` text is what the UI displays — unless the entry carries a non-empty `Curated_Name`, which takes precedence. Add or remove flag values in `General_Account_Unlocked_Flags` as the game evolves, and curate a flag's description via its `Curated_Name` field.

| Flag value | Description (from `Unlocked_Flags`) |
| ---------- | ---------------------------------------- |
| `3`        | Level 10 Boost Consumed (Styx)           |
| `4`        | Level 20 Boost Consumed (Promethius)     |
| `95`       | Level 30 Boost Consumed (Elysium)        |

### Workshop unlocks

Workshop blueprints live in the `Workshop_Talents` key of `data.json`, grouped by category (following the game's talent trees). Each category maps a display name to a talent RowName, e.g.:

```json
"Workshop_Talents": {
    "Envirosuits": {
        "First Cohort": "Workshop_Deluxe_Envirosuit",
        "Xigo S5-II": "Workshop_Envirosuit"
    },
    "Armor": {
        "Naneo Head": "Workshop_Carbon_Head"
    }
}
```

Categories are shown in the natural order they appear in `data.json`. Toggling a blueprint on adds its talent to the profile's `Talents` list at rank 1.

---

## Keeping the catalogues up to date

All user-facing value lists live in the single `data.json` file in the project root — **edit it, commit, and push; no code changes needed.**

- **`MetaResources`** — one entry per currency: `{ "name": <mined display name>, "Curated_Name": <optional override, see below>, "addStep": <amount added by the "+N" button>, "setMax": <value written by the "Set N" button> }`. `addStep` / `setMax` are optional and fall back to `100` / `999999`. The manual count field is not limited by these — existing counts above `setMax` are preserved.
- **`General_Account_Unlocked_Flags`** — the list of toggleable general account flags shown under *General Account Unlocks*. It is a plain JSON array of integer flag values: `[ 3, 4, 95 ]`. Source of truth: `scripts/defaults.json` — the mining script syncs it into `data.json` on every create/update run.
- **`Unlocked_Flags`** — the human-readable text behind unlock flags: an array of `{ "talent": <flag value>, "rewards": <mined text>, "Curated_Name": <optional override> }`. The *General Account Unlocks* labels and mission reward chips are resolved by matching a flag value to `talent`; a flag with no matching entry falls back to `Flag <value>`.
- **`Mission_Talents`** — the *Completed Missions* list, keyed by map (each map becomes a sub-tab): `{ "<Map>": [ { "mission": <mined display name>, "talent": <RowName>, "Talents": [<RowNames>], "Curated_Name": <optional override>, "UnlockedFlags": [<flag values>] } ] }`. `mission` is the in-game display name mined from the `DropName` of the `D_ProspectList` row referencing the mission, kept as mined (e.g. `ENCLAVE`); the mission RowName itself is not stored — `talent` carries the RowName the toggles act on. `Talents` is optional and only present when the mission rewards several talents (e.g. Styx `OMPHALOS`: Expedition + Exploration) — the mission is then a single entry, and toggling it grants/revokes every listed talent (the row counts as completed only when all are present). `UnlockedFlags` is optional — those flags are granted/revoked together with the mission's talent(s). A `Curated_Name` that matches the mined `mission` except for case adds nothing, so the scripts empty it on every run.
- **`Map_Display_Weights`** — maps a map name to its sort position (ascending) among the *Completed Missions* sub-tabs; maps without a weight sort last. Source of truth: `scripts/defaults.json`.
- **`Workshop_Talents`** — the *Workshop Unlocks* list, keyed by category (each category becomes a sub-tab): `{ "<Category>": { "<Display name>": "<RowName>" } }`. Categories follow the game's talent trees and are shown in the order they appear in `data.json`; the display name is the data-mined item name — to curate it, edit the key.

### `Curated_Name` — preserving human curation

The mining scripts rebuild `MetaResources`, `Mission_Talents`, and `Unlocked_Flags` from the game data on every run, and sync `General_Account_Unlocked_Flags` / `Map_Display_Weights` from `scripts/defaults.json`. The only per-entry curation that survives a rebuild is the `Curated_Name` field: the scripts never overwrite it, and the web UI displays it in place of the mined `name` / `mission` / `rewards` values whenever it is non-empty. To curate a name, set (or edit) the entry's `Curated_Name`; leave it `""` to show the mined value. (Mission names are mined from `D_ProspectList`'s `DropName` and kept as mined — e.g. `ENCLAVE` — so curate a mission only when its DropName is missing or you want the name restyled; a `Curated_Name` matching the mined name except for case is emptied automatically, since the UI would show the same name either way.) (`Workshop_Talents` entries are plain display-name → RowName maps, so curating there means editing the display-name key.)

### Automatic refresh from a game install

Most of the catalogue can be re-derived from a local ICARUS install: the game
ships its data-driven tables as plain JSON in `Icarus/Content/Data/data.pak`
(the runtime source of the game's `IcarusDataTables` plugin). The scripts in
`scripts/` extract that pak and merge the results back into `data.json`:

```bash
pip install -r scripts/requirements.txt        # needs `repak` (pak v11 + Oodle)
# PEP 668 distros (Bazzite/Fedora/…): add --user --break-system-packages

# review what would change (recommended after every game update):
python3 scripts/mine_icarus_data.py "<Icarus install dir>" --dry-run -v

# merge for real:
python3 scripts/mine_icarus_data.py "<Icarus install dir>"
```

For a concrete Steam install directory, either path style works:

```bash
# Linux:
python3 scripts/mine_icarus_data.py ~/.local/share/Steam/steamapps/common/Icarus --dry-run -v

# Windows (cmd or PowerShell):
py -3 scripts\mine_icarus_data.py "C:\Program Files (x86)\Steam\steamapps\common\Icarus" --dry-run -v
```

The argument is the install root — the folder containing `Icarus.exe`,
`Engine/` and `Icarus/`. Use `--sections meta,missions,flags,workshop` to
refresh only some sections, `--data-json` to target another file, and
`--extract-dir` to keep the extracted JSON tables for inspection.

`--defaults` writes **`data.defaults.json`** instead of touching `data.json`:
the four catalogue sections built from the game data alone (data.json is
neither read nor updated). Useful as a pristine baseline to diff against
after a game update.

`scripts/defaults.json` holds the editor-choice maps
(`General_Account_Unlocked_Flags`, `Map_Display_Weights`). Whenever
`data.json` is created or updated — including when it doesn't exist yet and
is created from scratch — keys that are missing or differ are synced in from
it (override the path with `--defaults-json`).

`repak` ships prebuilt wheels for Windows x64, Linux and macOS (CPython
3.10+); its proprietary Oodle runtime library is downloaded on first use,
so the very first extraction needs network access once (or point
`REPAK_OODLE_PATH` at a local copy).

**Rebuild rules** (the four game-derived sections are always replaced with
the mined data; the only curation that survives is each entry's
`Curated_Name`, which the scripts never overwrite — and which is seeded
automatically from the old `name` / `mission` / `rewards` values on the
first run after this change):

| section | game source | rule |
|---|---|---|
| `MetaResources` | `D_MetaCurrency` | rebuilt per row; existing `addStep`/`setMax` are kept per currency, new ones get the `100`/`999999` defaults |
| `Mission_Talents` | `D_Talents`, `D_FactionMissions`, `D_ProspectList`, `D_AccountFlags`, `D_TalentArchetypes` | rebuilt from the game per map (talents match case-insensitively — the game stores `Prospect_Styx_*`/`Prospect_Pro_*`); the four prospect trees become the `Olympus`/`Styx`/`Prometheus`/`Elysium` maps, and every `GreatHunt_*` talent tree with missions becomes a `Great Hunts: <hunt>` map — the hunt name (Quarrite / Rimetusk / Garganutan) is mined from `D_TalentArchetypes`, and Great Hunt missions reward through `GreatHuntReward`, sharing their RowName with the talent; each entry's `mission` is the in-game display name mined from the referencing `D_ProspectList` row's `DropName` (kept as mined, e.g. `GH_Ape_B` → `ENCLAVE`, falling back to the mission RowName when no DropName exists); `UnlockedFlags` are derived from each flag's `RewardedFromMissions`; brand-new talents reuse the `Curated_Name` of a sibling entry for the same faction mission; a `Curated_Name` matching the mined display name except for case is emptied; a mission whose `TalentsRewarded` lists several talents becomes one entry carrying them all in a `Talents` array; a talent rewarded by several missions resolves to the mission its own `ExtraData` prospect row references (e.g. `Prospect_OLY_Omni_Exploration` → `SPIRIT WALK`, not `SNOWBLIND`); when no mission lists the talent at all (a game-data copy-paste bug: `ELY_SQ_Wildlife` rewards `Prospect_PRO_SQ_Wildlife` instead of its own), the talent's `ExtraData` still names its mission (`Prospect_ELY_SQ_Wildlife` → `WILDLIFE SPECIALIST`) |
| `Unlocked_Flags` | `D_AccountFlags` | flag value = 0-based row index in the table; `rewards` texts are auto-generated from the row's reward fields (blueprints, workshop items, …) unless a `Curated_Name` overrides them in the UI |
| `Workshop_Talents` | `D_Talents` (`Workshop_*` rows), `D_WorkshopItems`, item display chains | rebuilt from the game's talent trees (see `TREE_CATEGORY` in `scripts/mine_icarus_data.py`); `*Reroute*` respec talents are ignored; the display name is the mined item name — curate it by editing the key |
| `General_Account_Unlocked_Flags`, `Map_Display_Weights` | — | editor choices from `scripts/defaults.json`; keys missing or differing in `data.json` are synced in on every run |

The merge is **idempotent** (running it twice produces a byte-identical file)
and preserves the hand-formatted style (4-space indent, inline scalar
arrays), so `git diff data.json` after a run shows exactly what changed.

**After a game update**, re-run with `--dry-run -v` and curate what the report
flags:

- mission entries falling back to their RowName because no `D_ProspectList`
  `DropName` backs the mission (each reported as *"no D_ProspectList
  DropName"* — curate a `Curated_Name` for those);
- new `Workshop_*` talents whose display name fell back to a humanized
  RowName (`*Reroute*` respec talents are ignored automatically);
- generated `Unlocked_Flags` texts (listed with their RowNames);
- dropped entries and display-name changes (reported with `--dry-run -v`);
- missions re-assigned to a different rewarding mission (reported as
  *"mission for … re-assigned"* — the stale `Curated_Name` is cleared
  automatically, but give the new name a sanity check);
- if the game ever *inserts* account-flag rows, every later flag value
  shifts — spot-check a few known entries (flag `3` = Styx level boost,
  `95` = Elysium level boost) before trusting the catalogue.

---

## How to find your save file

### Windows

Your profile is typically located at:

```
%LocalAppData%\Icarus\Saved\PlayerData\<YourSteamID>\Profile.json
```

You can jump straight to the folder:

1. Press <kbd>Win</kbd> + <kbd>R</kbd> to open **Run**.
2. Paste the path below and press **Enter**:
   ```
   %LocalAppData%\Icarus\Saved\PlayerData
   ```
3. Open the folder named with your **Steam ID 64**, then find `Profile.json`.

> Replace `<YourSteamID>` with the numeric ID folder you see in that directory (e.g. `76561234567890123`).

---

## ⚠️ Safety warning

**Always back up your original `Profile.json` before you overwrite it.**

- Copy the file somewhere safe (or rename it to `Profile.json.bak`) **before** you replace it with the edited version.
- ICARUS does **not** lock `Profile.json`. Keep the game **running and on the title screen** when you overwrite the file — there's no need to close or restart it.
- While this editor only touches `MetaResources`, `UnlockedFlags`, and `Talents` and preserves everything else, a manual backup is still strongly recommended in case anything goes wrong.

### Workflow

1. **Back up** your original `Profile.json`.
2. Load it into the editor.
3. Use the tabs to adjust currency values, account unlock flags, completed missions, and workshop unlocks.
4. Click **Download Profile.json**.
5. Keep ICARUS **running and on the title screen** (the game doesn't lock the file — no need to close it).
6. Overwrite your original `Profile.json` with the downloaded one.

---

## Copyright

Copyright © 2026 Christopher Snow — aka Spafbi.
