# Product

<!-- impeccable:product-schema 1 -->

## Platform

Windows desktop application (Tkinter GUI; also distributed as a packaged executable).

## Users

PC players and mod users managing costume mods for FINAL FANTASY VII REBIRTH and FINAL FANTASY VII REMAKE INTERGRADE.

## Product Purpose

Wardrobe VII installs and manages costume mods, converts compatible costumes between the two games, and updates or augments installed Rebirth costumes. Success means users can manage those changes while preserving their ability to undo tool-made changes.

## Positioning

The tool combines installation and enable/disable management with cross-game costume conversion, Rebirth format updates, body-physics tools, and restoration from backups. This description reflects documented capabilities; no comparative market claim is established.

## Operating Context

Users work on Windows with their own PC game installs and downloaded costume mods, often directly from archives or mod folders. They may manage Rebirth and Remake Intergrade, set up mod-loader dependencies, and use cached copies of their own game files during conversion.

## Capabilities and Constraints

- Installs supported costume mods from archives, folders, and game package files; lists costumes, identifies conflicts, and turns eligible mods off or on.
- Updates Rebirth costumes made before patch 1.005; adds supported body-physics regions and BodySliders presets.
- Converts compatible Remake costumes to Rebirth DressCode costumes and ports Rebirth costumes to Remake.
- Checks dependencies and manages game caches used by conversion workflows.
- The tool does not change the games' own files. It backs up files it patches; uninstall can restore prior files where available.
- Supported desktop platform: Windows 10 or 11. Existing documented terms and capability limits remain authoritative.

## Brand Commitments

- Product name: Wardrobe VII.
- The user requires a professional interface inspired by FINAL FANTASY VII REBIRTH aesthetics. Do not copy official game assets or imply affiliation or endorsement.
- Wardrobe VII is a fan-made tool and is not affiliated with or endorsed by Square Enix.

## Evidence on Hand

- `README.md` and `HELP.md` document supported workflows, requirements, folder behavior, and safety constraints.
- `py/wardrobe_gui.py` and `py/wardrobe.py` implement the desktop GUI and product operations.
- No official game artwork or endorsement evidence is present or to be invented.

## Product Principles

- Preserve the user's game files and make tool-made changes recoverable.
- Present mod state, compatibility, and operation scope clearly.
- Keep conversion and patching grounded in the user's own game files and installed dependencies.
