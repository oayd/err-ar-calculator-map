# Elden Ring Weapon Calculator, Map & Moveset Analyzer — v2.3.3 (ERR v2.3.10.1)

A standalone Windows companion app for **ELDEN RING Reforged (ERR v2.3.10.1)** styled in native **Elden Ring UI**, combining a full Equipment screen, exact Armory weapon & AR calculator, 3D Hitboxes & Dead-Angle Moveset Analyzer, interactive live World Map, and an always-on-top in-game HUD overlay.

## What's New in v2.3.3
- **Map & PiP Follow Auto-Recenter**: When **Follow** mode is active, the map now automatically recenters on your character whenever you switch tabs, exit PiP mode, resize the window, or move between monitors.

## What's New in v2.3.2
- **Armory UI Layering Fix**: Fixed the **Extra Columns** dropdown menu appearing behind the Armory weapon table header/rows due to stacked backdrop-filter contexts.

## What's New in v2.3.1: All-In-One Bundled Assets Out of the Box
- **Everything Shipped Directly Inside the EXE**: Bundles all **258 Ashes of War & Unique Skills**, all **60 VFX meshes + 66 VFX sprite textures** (`err_vfx_pack.json.gz`), **964 pre-decoded combat SFX events / 340 OGG clips** (`err_sfx_pack.bin`), full **UI item icons** (`er_ui_icons.json.gz`), **map marker icons** (`err_map_icons.json.gz`), and all **3 World Map realms** (`The Lands Between`, `Underground`, `Shadow Realm`) directly inside `ERR_AR_Calculator.exe` — ready immediately even without extracting local game files.
- **Fixes Stale-File Shadowing Bug**: Older `err_moveset_sweeps.json.gz` or asset files sitting in the same folder (such as Downloads) no longer override the newer data bundled inside the frozen executable.

## What's New in v2.3.0: 3D Hitboxes, Dead-Angles, Ashes of War & Real VFX/SFX
- **3D Hitboxes & Dead-Angle Moveset Analyzer (`Hitboxes` Tab)**: Inspect `203` ERR weapon movesets (`479` melee weapons) and `258` Ashes of War / unique weapon skills with an interactive WebGL2 3D Havok skeleton (`c0000`), authentic player armor + weapon FLVER models (custom ERR models supported), and live red target dummy hit-stun reactions (`Micro Flinch` through `Launch / Knockback`).
- **Turned-Hitbox Modes (`Faster Hits Only` vs `Faster + Miss-Recovery`)**: Simulate `Turn` and `Pre-Turn` angles with guaranteed-hit validation across attack capsules, plus sidebar/selector indicators (`✦`) showing which skills and swings gain **Faster + Miss-Recovery** vs **Faster Hits Only** (`+frames saved`, `turn deg`, Left/Right turn direction).
- **Persistent 1H / 2H Grip Selector Across All Ashes of War**: Toggle `1H` or `2H` across all Ashes of War without resetting when switching between paired and single weapons.
- **Bullet Hitboxes & Authentic `.fxr` 3D VFX**: Simulates skill and projectile bullets (homing, spreading, child bursts, pillars, ground waves) alongside multi-layer `.fxr` flipbook particles, real `.fxr` colors, swept blade ribbons, vertical light pillars, expanding ground rings, and translucent Fresnel shockwave shells — plus proper Roar AoW (`L2`) & Buffed R2 animations (`30640`–`30655`).
- **Normalized & Balanced Combat Audio (`50%` Default)**: Extracts real Elden Ring `.wem` weapon/skill SFX (`Play_c` / `Play_s`) routed through a WebAudio `DynamicsCompressorNode`, per-buffer RMS normalization, multi-layer attenuation, and duplicate-event suppression with a persistent mute toggle and volume slider (default `50%`).
- **Settings-Preserving Auto-Updates**: `save_settings` merges updates cleanly onto your existing `err_ar_settings.json` on disk so upgrading never overwrites your saved themes, keybinds, favorites, hidden buffs, PiP bounds, or custom `regulation.bin` path.

## What's New in v2.2.0: Affinity Color Themes, 17 Global Hotkeys & Buff QoL
- **25 Affinity Color Themes (`System → Color Themes`)**: Choose **Default Gold** or any of the **24 infusable ERR affinities**, dynamically recoloring the authentic Elden Ring UI chrome frames, borders, dividers, cursors, checkboxes, medallions, and subtle background tints from each affinity icon while keeping weapon, item, buff, map, and boss HP bar colors intact.
- **Expanded Global Hotkeys (17 Actions, All Blank by Default)**: Added 10 new global hotkeys (`Toggle Stacked HUD PiP`, `Cycle PiP Mode`, `Minimap Zoom In/Out`, `Toggle PiP Enemy Bar`, `Cycle Boss HUD Layout`, `Toggle PiP Buff Timers`, `Toggle 2H Mode`, `Cycle PiP Opacity`, and `Cycle PiP Corner`); all hotkeys now start unassigned (`""`) on fresh installs and upgrade reset.
- **Manual Buff Hide (`System → Buffs, Enemy HUD & Map` & PiP Right-Click)**: Right-click any live buff icon in the PiP overlay to hide it permanently, or manage manually hidden buffs and Active / Recently Seen effects by SpEffect ID in Settings.
- **Configurable Buff Expiry Flash Threshold (`1–60s`)**: Customize when finite buff borders pulse crimson before expiring (default `10s`, no audio chime).

## What's New in v2.1.5: Fix 1-Click Auto-Updater Swap & Relaunch
- Fixed a Windows process-spawning bug in the 1-click updater (`DETACHED_PROCESS | CREATE_NO_WINDOW` without `DEVNULL` stdio handles caused `cmd.exe` to exit silently before moving the new EXE and restarting), flattened batch retry flow for paths with spaces/parentheses, and added an end-to-end updater subprocess test. *(Once you replace an older build with `v2.1.5`, future updates will swap and relaunch automatically.)*

## What's New in v2.1.4: Auto-Patch Missing Map & Stone Icons
- **Automatic Incremental Icon Cache Patching**: When upgrading from older versions (`v2.1.1` or earlier) with an existing `err_map_icons.json.gz`, the app now detects newly added map icons (including all 19 Smithing Stone / Somber Smithing Stone sprites and sidebar category icons) and patches them directly from your local Elden Ring install in ~2 seconds — no manual map re-extraction needed.

## What's New in v2.1.3: 1-Click Auto-Updater
- **Built-In Self-Updater (`System → App Update`)**: Silently checks GitHub Releases on launch (showing an indicator dot on the `System` tab and toast alert when a newer release is out) and adds a single-click **App Update** button that downloads the latest `ERR_AR_Calculator.exe`, verifies its `SHA256SUMS.txt` checksum, safely replaces the running executable, and relaunches automatically while preserving your settings, map cache, and extracted icons.

## What's New in v2.1.2: Smithing Stones & Somber Stones on World Map
- **Two Separate Upgrade Material Categories (Unchecked by Default)**:
  - **Smithing Stones** (`802` markers) and **Somber Stones** (`183` markers) across The Lands Between, Underground, and Shadow of the Erdtree.
  - Covers ground/chest/corpse pickups (with quantities and save/RAM completion tracking), merchant shops (Gostoc, Iji, Kalé, regional merchants, and Twin Maiden Husks Bell-Bearing stock at Roundtable Hold), guaranteed drops, and clustered repeatable enemy farm drops with drop `%`.
- **Authentic Elden Ring Icons**: Uses `+25` Ancient Dragon Smithing Stone and Somber Ancient Dragon Smithing Stone icons for the sidebar toggles, while each map pin and search result renders its individual tier icon.
- **Smart `+value` Map & PiP Search**: Search any upgrade level directly (such as `+7`, `+18`, `+24`, `+25`, `somber +7`, `regular +7`, `shop +25`, or `farm +6`), even while the stone categories are unchecked.

## What's New in v2.1.1: Authentic Elden Ring Player Map Icon
- Redesigned the live player marker on the World Map and PiP Minimap using the official in-game Elden Ring map sprites (`MENU_MAP_Player_01` rotating directional ring & spear underneath, `MENU_MAP_Player_02` upright Tarnished bust centered cleanly inside the hollow ring) with exact sub-pixel centering across every heading.

## What's New in v2.1.0: Boss Resistances, Live AR, Overlay & QoL Update
- **Enemy Damage Resistances (Boss HUD & Armory)**:
  - Displays all 8 damage negations (`Std`, `Sla`, `Str`, `Pie`, `Mag`, `Fir`, `Ltn`, `Hol`) on the Boss HUD across `Classic`, `Compact`, and `Dual` layouts in both **Show Over Map** and **Show Below** placements, with `Compact` (weaknesses `< 0%`, resistances `>= 40%`, or lowest negation fallback), `Full`, and `Off` modes plus a bindable global hotkey.
  - Added **Current Live Target (Auto)** and a searchable **Boss Picker** (1,152 NPC/boss presets) in Armory — plus one-click jump from any Boss HUD name to inspect that boss directly.
- **Direct Live Per-Slot AR Reader & Accurate Buff/Debuff Classification**:
  - Reads Elden Ring's exact computed Attack Power per hand slot directly from offline `PlayerGameData` when attached, and classifies active `SpEffect` damage buffs accurately instead of flagging shared buff icons or tradeoff buffs as debuffs.
- **PiP Overlay QoL**:
  - **Lock PiP Position & Size**, **Smart Auto-Hide Outside Elden Ring** (stays visible over Elden Ring, the overlay/app itself, and Alt-Tab / Taskbar shell windows), and **Customizable Combat / Idle Smart Fade & Opacity** (`10–100%` idle/combat opacity, fade timing, and hover-to-brighten).
- **Equipment & Armory QoL**:
  - **Owned-Only Filtering**, **Equip Load & Roll Tier Bar** (including live RAM Tears, Fortunes, Great Runes, Talismans, and next-breakpoint preview), **Favorites & Quick Filter Presets** (`All`, `Equipped`, `Owned + Effective`, `Favorites`, `Bleed`, `Buffable`), and **Real Upgrade-Level Sync** (`Inv +Lv`) from your save/RAM inventory.
- **Map & General QoL**:
  - **Locate Closest Item on Map**, **Auto-Clear Blue Beacon on Arrival** (`15m` radius), an **Elden Ring-Style Player Map Icon**, **Minimize-to-Tray**, and **ER-Styled Toast Notifications**.

## Highlights from v2.0.0: UI Update
- **Authentic Elden Ring UI Overhaul**: Rebuilt navigation (`Equipment`, `Armory`, `Map`, `PiP Viewer`, `System`), status effect icons, 24 ERR affinity icons, 44 weapon-class icons, prompt-glyph theme switcher (`Auto`, `Keyboard & Mouse`, `Xbox`, `PS5`), and contextual footer prompts.
- **Equipment Tab**: Native 3-column Elden Ring equipment screen showing `R1–R3`, `L1–L3`, Arrows, Bolts, Armor, Talismans, and Memorized Spells with an Armament Detail card (Attack Power, Guarded Damage Negation, Scaling & Passive Effects), Status Summary panel (`F` to cycle), Slot Picker, and one-click `Open in Armory`.
- **Stacked HUD Overlay & Dynamic Boss Bar**:
  - **Stacked `HUD` Mode** combines the live corner minimap (with distance-based marker labels in `px` & off-screen search arrow), floating buff timers, equipped weapons, and attribute summary in one unified borderless window.
  - **Adaptive Multi-Row PiP Bar**: Automatically wraps cleanly into dense rows without wasted whitespace when resized narrow.
  - **Two Clean Boss Bar Placements**: Choose **Show Over Map** (floating overlay with zero map resize) or **Show Below** (pops out cleanly below the window with zero clipping and zero minimap snap).
  - **Live Applied AR & Automatic 1H/2H Detection**: Reads active offline `SpecialEffect`s and weapon enchants/greases in real time, automatically detects `1H` / `2 (RH)` / `2 (LH)` stance from RAM, and offers **3 selectable 1H/2H Grip Icon placements** in **PiP Overlay Controls** (`Active Weapon Emblem`, `Character Header Medallion`, `Minimap Corner Emblem`).

## Core Features
- **Exact ERR Weapon & Build Calculator (Armory)**: Calculates raw AR, effective AR vs. boss defenses, spell scaling, and status buildup across all 6,478 unmodded ERR weapons & 25 affinities — plus Respec Optimizer, Scaling Curves, and side-by-side Compare Tray.
- **Interactive Live Map (Base Game, Underground & DLC)**: Over 4,700 searchable markers across The Lands Between, Underground, and Shadow of the Erdtree with 30 Hz live player tracking, automatic progress dimming/hiding from your save or live RAM, and in-game Blue Beacon & Green Stamp pins.
- **Live Boss & Enemy HUD (30 Hz)**: Elden Ring–style enemy bar displaying live HP, Stance/Poise (including Stance Broken state), and status buildup (Poison, Scarlet Rot, Bleed, Frost, Sleep, Madness) across 3 switchable layouts. Read-only offline RAM only; automatically disabled when EAC is running.
- **Live Player Buff & Debuff Timers**: Strictly finite buffs/debuffs with clockwise sweep timers, crimson `▼` debuff indicators, ≤10s expiring pulse alerts, hover tooltips, and automatic suppression of rapidly looping passive effects (`>3×/10s`).
- **Built-In `regulation.bin` Picker & Live-Game Mod Refresh**: Ships with **unmodded ERR v2.3.10.1** weapon & map data by default, while allowing you to browse any custom/modded `regulation.bin` or pull active params directly from a running Elden Ring session under **System → Mod / Regulation Source**.

## Download
Download `ERR_AR_Calculator.exe` from the [GitHub Releases](../../releases) page. No Python installation or external files are required (requires Windows 10/11 with Microsoft Edge WebView2, which is built into modern Windows).

> **All-In-One Portable Executable**: Ashes of War (`258`), 3D VFX meshes/textures, combat audio, UI item icons, map marker icons, and all 3 world maps are bundled directly inside `ERR_AR_Calculator.exe` so everything works out of the box. You can still optionally run **Map → Extract Game Maps & Icons** (for ultra-high-zoom zoomed map tiles) or **System → Mod / Regulation Source** when playing custom mods; live equipped 3D character/weapon models also load automatically when Elden Ring is installed locally.

## User Guides
- **[Quick-Start Guide (PDF, 7 pages)](docs/ERR_AR_Calculator_Quick_Start_Guide.pdf)** — fast setup, all 6 tabs (including 3D Hitboxes & Ashes of War), Stacked HUD, live 1H/2H AR, hotkeys, and quick fixes.
- **[Complete User Guide (PDF, 15 pages)](docs/ERR_AR_Calculator_Complete_User_Guide.pdf)** — full reference covering Equipment, Armory (24 affinity icons, 44 weapon-class icons, Respec Optimizer, defense math), 3D Hitboxes & Dead-Angle Moveset Analyzer (Ashes of War, VFX/SFX, 1H/2H grip), World Map (17 categories), PiP Viewer & Overlay, Boss HUD, Buff Timers, Auto-Updater, custom `regulation.bin` extraction, and offline RAM FAQ.

## Building from Source
Requires Python 3.13+ on Windows:

```powershell
pip install -r requirements.txt
python -m PyInstaller --noconfirm ERR_AR_Calculator.spec
```

The standalone executable will be written to `dist\ERR_AR_Calculator.exe`.

## Privacy Policy
This application runs **100% offline**. When `Live` is enabled, it may inspect a locally running offline `eldenring.exe` process strictly read-only (`PROCESS_VM_READ`) and/or read local Elden Ring save files read-only to display character stats, equipped gear, and map position. It performs **zero memory writes**, **zero DLL injection**, stores only local UI preferences in `err_ar_settings.json` next to the executable, makes **zero network requests**, and does not collect or transmit any telemetry or personal data.

## Code Signing Policy
Free code signing provided by [SignPath.io](https://signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

- **Committers, Reviewers, and Approvers**: Repository maintainers review all changes before release tags are created.
- **Build & Signing Provenance**: Official release binaries (`ERR_AR_Calculator.exe`) are built strictly from tagged commits on GitHub-hosted `windows-latest` runners and submitted to SignPath.io using GitHub artifact provenance verification.
- This program is not affiliated with or endorsed by FromSoftware, Inc. or Bandai Namco Entertainment Inc.

## License
Released under the [MIT License](LICENSE).
