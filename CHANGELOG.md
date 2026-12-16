# Changelog

## Unreleased – Interface polish

- **Lustful bodies**: a separate category for very large, soft bodies such as the cow costumes (right-click, **Lustful body**; `WardrobeVII.exe lustful add <costume>`). A Lustful body gets a fuller rig (nearly the whole breast, belly, hips and thighs follow their chains, out to a wider radius) and its own default physics model instead of its character's. The new bundled **Lustful Quiver** model gives them stiff, barely damped springs, so the chest quivers like pudding and the belly, hips and thighs shake out of step for a rippling motion. The **Lustful bodies** filter lists them.
- Springy Bounce is now the tight bounce first made for Red Velvet Tifa: a firm up-and-down bounce that keeps returning to its shape, the chest's full vertical range, a third of its side-to-side range and no swing on turns. Costumes using it get the new tuning when Setup or `physics-reapply` runs; the Scarlet cutscene overlay gets it on its next install.
- Body physics blends a hard upper edge of the breast weights into the chest. Some costume bodies (SPInes Aerith among them) drop the breast weight from full to none within a few centimetres above the breast, so the top of the breast moved as a separate shelf. Where that drop is steeper than 0.2 per cm, the weights above the nipple are smoothed (4.5 cm) and the weight taken off goes back to the chest and spine bones. Softer edges, the back and the shape are untouched. Rebuilds apply it again, so the fix is kept.
- Rebirth-to-Remake ports: costumes that crashed the port (a listed material no part uses, or parts numbered past the material list) now convert. Sections use the mesh's LOD material map, as the game does, so parts no longer swap materials. Eyes are found by the eye shader or the mesh slot, heads by the skin shader (including a make-up layer in the head slot), and hair ties and clips are no longer treated as hair. The costume check reports parts still numbered past the material list.
- Physics models are weightier: lower bounce (at most 0.6), more velocity and constraint damping, and more inertia, so the chest lags behind each move and settles instead of slapping against its limits or moving without end. All three models also move the hips, thighs and belly when a costume has those regions. Costumes using a model get the new tuning when Setup or `physics-reapply` runs.
- Costumes that bundle their own physics asset, and model copies that drop one, get a correct chunk checksum table (rows were shifted after a dropped package).
- NPC body physics (Kyrie, Madam M) use the same tuning as the matching physics model, without wind drift; reinstall the strength from Setup to update it.
- One spacing scale and one control height across the window: buttons, search box and drop-downs line up in each row, and buttons share a minimum width.
- Setup's **Set up** and **Check again** sit in the title row of "What each feature needs", and the list scrolls, so the buttons are always visible.
- The Storage table lines up its sizes and buttons in columns.
- Dialogs are centred on the window, with the main button on the right next to Cancel.
- The Help page shows tables, sub-headings and bold text from the guide properly.
- Rebirth-to-Remake ports pick the right textures more often: maps a costume ships under different names are used together ("Dress_BaseColor" with "Body_N"), split AO/roughness/metallic channels ("_ARM_R/G/B") are recognised, a grey roughness or wetness map is no longer taken as the colour map, a coloured "_A" texture is used as the colour map when there is no other, and maps a material inherits from its parent material are used.
- See-through eye and glasses films in Rebirth costumes are made invisible in Remake instead of painting over the eyes.
- Installing a Remake port turns off the other mods that replace the same outfit. With two on, Remake mixed their files and the textures came out scrambled. An older, turned-off copy of the same port is moved to the backups, so switching between ports never brings back a stale one.

## 1.7.0 – One costume page

- Everything you do to a costume is on the Costumes page's right-click menu: turn on or off, check stability, update to 1.005, body physics, physics model, body preset, convert to the other game, restore original files and uninstall. The Installed, conversion, physics-model and cache pages are gone.
- New stability checks flag costumes likely to crash or fail to load: 1.004 meshes, missing or truncated container files, data past the end of the .ucas, bundled copies of the mod loader's files, templates still in the 1.004 format, missing physics containers or models, weapons given body physics, and mods that replace the same outfit or supply the same character files. **Check stability** reads the selected costumes in full; `WardrobeVII.exe stability` does the same from the command line.
- Downloads with several versions of a costume can install all of them at once.
- Setup works per feature: it lists what each feature needs and downloads only what is missing. Plain .zip downloads no longer need 7-Zip, and the release reader needs no separate .NET runtime.
- Backups, caches and work files can be cleared from Setup. Clearing backups can keep the originals of costumes that are still patched.
- Six bundled BodySliders presets, three for women and three for men, replace the earlier list. Setup can make them the only presets BodySliders lists.
- The bundled physics models are renamed **All Characters - Natural**, **Full** and **Heavy**, and retuned for less side-to-side sway and more vertical bounce. Existing assignments and defaults follow the new names.
- Rebirth-to-Remake ports can add bust physics in Outfit Manager's layout (Nexus FF7 Remake mod 2289), so its bounce levels apply to them.
- CrashGuard also fixes a crash when changing weapons or loading an area (a null export while a package finishes loading). Run Setup again to update it.
- **NPC body physics** under Setup, Optional extras: tuned breast physics (Natural, Full, Heavy) for Kyrie's and Madam M's bodies, which the Aerith FOMOD, Enhanced NPCs and some DressCode outfits use and physics models can't reach. The dialog says what it affects, changes and overrides, names other mods it takes priority over (such as Kyrie_BMN_P), and can list the costumes that use these bodies. Changes are backed up. `WardrobeVII.exe npc-physics` does the same.
- Nexus Mods API key support is removed; the Setup page links each mod for manual download.

## 1.6.12 – Managed physics model library

- Bundle three creator-authored physics models for assignment to costumes across all characters.
- Add the Physics models manager for bundled/imported sources, global source toggling and unused-copy cleanup.
- Import isolated physics-only IoStore models from a `.utoc`, folder or `.zip` archive; prevent source removal while assignments use it.
- Include model-library payload checks in the Windows release workflow.

## 1.6.11 – Shared Tifa physics compatibility

- Allow Tifa's shared breast-physics target to be assigned to costumes for other characters.
- Prefer exact and same-character targets before using the shared Tifa target; retain rejection of unrelated cross-character fallback.

## 1.6.10 – Physics model discovery

- Discover external IoStore physics models regardless of a generic `ZZ-` load-order prefix while excluding Wardrobe VII's own output folders.
- Derive character names from target IDs when source package paths omit character names, enabling character-default assignment for those models.

## 1.6.9 – Physics model assignment

- Added Natural, Enhanced and Advanced labels for the existing derived bounciness profiles; legacy profile labels remain accepted.
- Added persistent per-character physics defaults and explicit per-costume override tracking.
- Added an inherit-character-default action and commands for setting, applying and listing defaults.
- Added GUI controls to set a character default and select original/inherit/model assignment.
- Displayed active physics model assignment scope in costume details.
- Refused cross-character physics target fallback and tightened detected-rig compatibility checks.
- Added physics-model documentation and included it in the Windows portable release.
- Expanded regression coverage for compatibility, defaults, inheritance and profile labels.

### Validation and limitations

- The derived profiles change only positive `m_Bounciness`; they are not three independently authored cooked Bonamik simulations.
- In-game validation and a packaged Windows binary are not performed by the source-level unit tests.
