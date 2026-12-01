# Wardrobe VII help

Wardrobe VII is a costume manager for FF7 Rebirth and FF7 Remake Intergrade. It:

- installs costume mods straight from the .zip, .rar or .7z you downloaded, into Rebirth or Remake;
- lists every costume in your Rebirth or Remake install, warns when two mods replace the same outfit, and turns mods off and on without deleting them;
- finds the Rebirth costumes made before patch 1.005, which crash or look broken in the current game, and updates them in place;
- adds body physics (chest, hips, thighs, belly) and BodySliders presets to costumes you already have;
- turns an FF7 Remake costume mod, or a whole folder of them, into Rebirth costumes you pick in DressCode;
- ports a Rebirth costume mod back to FF7 Remake;
- checks that DressCode, the Reunion Mod Loader, Mesh Patcher and BodySliders are installed and up to date.

It never changes the games' own files. Anything it patches is backed up first, and Installed → Uninstall puts it back.

In this page, WardrobeVII means the folder you extracted the tool into. Every command line example is run from that folder.

## Quick start

1. Double-click WardrobeVII.exe. Nothing else needs installing: Python and numpy are built in. The first time, open Setup and press "Download missing tools" (or run `WardrobeVII.exe setup`). The status at the bottom of the sidebar says **Ready** when everything is ready.
2. The window opens on Costumes, which scans your installed costumes. Use the **Game** box at the top to switch between Rebirth and Remake. If any Rebirth costume says "1.004 (update)", see "Costumes made before Rebirth 1.005" below.

The sidebar groups **Costumes** and **Installed** under **Wardrobe**. Search and filters update as you type; use **Clear filters** to reset them. On Installed, filter by game, On/Off state, or activity (**Standard install**, **Converted**, **Updated to 1.005**, or **Physics applied**). The Activity column shows which Wardrobe VII actions apply. Right-click a row or table heading for activity filters; a row's menu also has **Open folder**, **Turn off / on**, and **Uninstall**. **Add downloaded mod…** sits beside **Uninstall**, and Backup storage shows the total size of the configured backups folder. Use **Refresh size** after changing files outside Wardrobe VII, or **Open folder** to inspect the backups. **Physics models** manages the bundled/imported library and global physics source mods.

To convert a Remake costume for Rebirth:

1. On the "Remake → Rebirth" page, press File... or Folder... and choose the Remake mod. That can be the .pak file, the folder it is in, or the .zip, .rar or .7z you downloaded.
2. The tool detects the character and suggests a name. Change "DressCode name" if you want a different name in the menu.
3. Leave "Install into Rebirth when done" ticked and press Convert.
4. Start the game, open DressCode, and pick the new costume for that character.

The same thing from a command prompt:

```
WardrobeVII.exe convert "%USERPROFILE%\Downloads\My Costume.zip" --install
```

## Install a downloaded costume

On the Costumes page, press **Add downloaded mod…** and pick the .zip, .rar or .7z (a folder or a .utoc/.pak works too).

With the Game box on **Rebirth**:

- DressCode costumes go to End\Mods\<name>, outfit replacers to End\Content\Paks\~mods\<name>. Remake costumes are converted first, as on the "Remake → Rebirth" page.
- A costume made before Rebirth 1.005 is updated to 1.005 automatically.
- With **with physics** ticked, body physics is added when the costume can take it.

With the Game box on **Remake**:

- Remake mods (.pak) are copied into Remake's End\Content\Paks\~mods\<name>.
- Rebirth costumes are ported to Remake first, as on the "Rebirth → Remake" page.

For both games:

- If the download holds several versions (FOMOD folders such as "1) Option A", "2) Option B"), a list asks which one.
- Anything the install would overwrite is backed up first. If the same download was installed before, the tool says so instead of installing it twice.
- Uninstall it from the Installed page like everything else the tool installs.

Command line: `WardrobeVII.exe add "<download>" [--game remake] [--physics] [--preset X] [--pick <version>]`.

## Turn mods off and on

Select costumes on the Costumes page and press **Turn off**. Their folders move to End\WardrobeVII_Disabled inside that game's folder, so the game and DressCode no longer see them, and nothing is deleted. Pick the **Turned off** filter, select them and press **Turn on** to put them back. This works the same way for Rebirth and Remake.

If the mod was installed with Vortex, Vortex puts it back on its next deploy. Turn it off in Vortex instead, or turn it off here again afterwards.

Command line: `WardrobeVII.exe off <names>` and `WardrobeVII.exe on <names>`, with `--game remake` for Remake.

## Two mods replacing the same outfit

When two turned-on mods replace the same game outfit, only one of them shows in game. The State column says **Clash**, the log names both mods and the outfit, and the **Conflicts** filter lists them all. Turn off the one you don't want. DressCode costumes that add a new look never clash. Command line: `WardrobeVII.exe conflicts [--game remake]`.

## Pictures

DressCode costumes show their own menu picture in the list and a larger one in the panel on the right, with the character, type, Vortex name and version, and folder. Outfit replacers carry no picture. Pictures are made once and kept in WardrobeVII\thumbs; delete that folder to remake them. Command line: `WardrobeVII.exe thumbs`.

## Mod loader versions

Setup → **Mod loaders** shows the installed version of DressCode, the Reunion Mod Loader (FF7RML), Mesh Patcher and BodySliders, read from Vortex when it installed them, and links to each Nexus page. A missing loader is marked in yellow.

To also see when an update is out, paste your Nexus Mods API key (nexusmods.com → your profile → Site preferences → API keys) and press **Save and check**. The key is kept in WardrobeVII\settings.json and only sent to Nexus Mods. Command line: `WardrobeVII.exe versions [--offline]`.

## Convert a whole folder of Remake mods

On the "Remake → Rebirth" page, press **Convert a folder…** and pick the folder holding your Remake downloads (archives, folders or .pak files). Each one is converted and, with "Install into Rebirth when done" ticked, installed. Mods converted before are skipped, and one that fails doesn't stop the rest. The log ends with what was done, skipped and failed.

Command line: `WardrobeVII.exe convert-folder "<folder>" [--no-install] [--again] [--physics | --no-physics]`.

## Folders

Finished mods go to WardrobeVII\out and backups to WardrobeVII\backups. The tool finds Rebirth and Remake in any of your Steam libraries. To use other folders, add "out", "backups" or "rebirth" (the game folder) to WardrobeVII\settings.json, for example `{"out": "D:\\Mods\\out"}`.

## Requirements

The Setup page (or `WardrobeVII.exe check`) tests each one and says how to fix anything missing.

**Downloaded for you.** `WardrobeVII.exe setup`, or "Download missing tools" on the Setup page, fetches these into WardrobeVII\tools. Each file comes from its official release page and is checked against a fixed SHA-256 before it is used. Nothing is installed system-wide.

- texconv 2025.10.28 (Microsoft DirectXTex, GitHub)
- 7-Zip 25.01 (ip7z GitHub release, unpacked without running its installer), for .zip, .rar and .7z input
- the .NET 10.0.15 runtime (Microsoft), private to this tool, for WardrobeReader
- AESDumpster 1.2.5 (GitHub), only used for the Remake cache

Running from source instead of the exe needs Python 3.10 or newer with tkinter, and numpy. `WardrobeVII.bat` in the source folder offers to install Python 3.12 with winget.

WardrobeReader comes prebuilt in reader\bin\Release\net10.0. It is part of the package.

**Game mods from Nexus Mods.** Nexus downloads need your own login, so the tool can't fetch these. Install them with Vortex or by hand:

- Reunion Mod Loader: https://www.nexusmods.com/finalfantasy7rebirth/mods/1061
- Dresscode, in End\Mods\Dresscode: https://www.nexusmods.com/finalfantasy7rebirth/mods/1062
- FFVII Rebirth Mesh Patcher, in End\Binaries\Win64\FFVII-Rebirth-Mesh-Patcher: https://www.nexusmods.com/finalfantasy7rebirth/mods/2217
- The Intergrade Dresscode template for each character you convert. These carry a Remake-style skeleton, materials and physics for Rebirth. Setup checks the installed templates and can update older meshes to 1.005; each update is backed up first.
  - Cloud: https://www.nexusmods.com/finalfantasy7rebirth/mods/1246
  - Barret: https://www.nexusmods.com/finalfantasy7rebirth/mods/1260
  - Tifa: https://www.nexusmods.com/finalfantasy7rebirth/mods/1195
  - Aerith: https://www.nexusmods.com/finalfantasy7rebirth/mods/1239
  - Yuffie: https://www.nexusmods.com/finalfantasy7rebirth/mods/1304
  - Sephiroth: https://www.nexusmods.com/finalfantasy7rebirth/mods/1467
- BodySliders (optional): https://www.nexusmods.com/finalfantasy7rebirth/mods/2407

## Conversion options

- **Mesh**: some mods replace several costume slots at once. The standard slot (PC####_00) is used unless you choose another one. Press Inspect to see them all.
- **Character**: normally detected from the PC#### id in the mod (PC0000 Cloud, PC0001 Barret, PC0002 Tifa, PC0003 Aerith, PC0005 Yuffie). Set it by hand when detection fails. Sephiroth has no Remake player id, so always choose him by hand.
- **Build on look**: which of the template's DressCode looks supplies the materials and physics. 0, the default, is right for almost everything. The Setup page lists them under "DressCode templates".
- **Mod name**: the folder name in End\Mods. Use letters, digits and underscores. It must not be the name of a template or of DressCode.
- **DressCode name**: what the menu shows.
- **Output folder**: where the finished mod is written (default WardrobeVII\out).
- **Install**: copies the mod into End\Mods. If a mod with that name is already installed, it is first copied to WardrobeVII\backups.
- **Body physics + BodySliders body group**: on by default for Tifa, Aerith and Yuffie, off by default for everyone else. Tick it for any character whose costume should have it. **Regions** picks which regions to add: all four, or any of chest, hips, thighs and belly. See "Body physics".

Command line equivalents: `--mesh`, `--character`, `--look`, `--name`, `--display`, `--out`, `--install`, `--physics` / `--no-physics`, `--regions chest,hips` (or `all`), and `--cap 2048` to make textures smaller.

## All commands

```
WardrobeVII.exe add <download> [--game remake]   install a downloaded costume
WardrobeVII.exe off <names> / on <names>         turn mods off or back on (--game remake for Remake)
WardrobeVII.exe conflicts [--game remake]        mods that replace the same outfit
WardrobeVII.exe costumes [--all] [--game remake] installed costumes: game format and physics status
WardrobeVII.exe versions [--offline]             DressCode, FF7RML, Mesh Patcher, BodySliders versions
WardrobeVII.exe thumbs [names]                   make the costume pictures
WardrobeVII.exe convert <mod> [options]          convert one Remake costume for Rebirth
WardrobeVII.exe convert-folder <folder>          convert every Remake costume in a folder
WardrobeVII.exe to-remake <mod> [--install]      port a Rebirth costume to Remake
WardrobeVII.exe update <names> | --all           update costumes made before Rebirth 1.005
WardrobeVII.exe retrofit-list [--all]            which installed costumes can take body physics
WardrobeVII.exe retrofit <names> | --all-ready   add body physics to installed costumes
WardrobeVII.exe physics-update                   bring body physics on patched costumes up to date
WardrobeVII.exe physics-models                   list bundled, imported and installed physics models
WardrobeVII.exe physics-import <source>           import isolated models from .utoc, folder, or .zip
WardrobeVII.exe physics-model <model> <names>     set override; use 'inherit' for character default or 'default' for original
WardrobeVII.exe physics-model <model> --character Tifa
WardrobeVII.exe physics-default Tifa <model>       set Tifa's default; preserves explicit costume overrides
WardrobeVII.exe physics-apply-defaults             apply saved defaults to current costumes
WardrobeVII.exe physics-defaults                   show saved character defaults
WardrobeVII.exe presets                          BodySliders presets and body types
WardrobeVII.exe preset <preset> <names>          set a BodySliders preset for costumes
WardrobeVII.exe inspect <mod>                    what is inside, which character, which mesh, Remake cache needs
WardrobeVII.exe scan <folder or files>           which costumes need the Remake cache
WardrobeVII.exe installed                        everything this tool installed or patched
WardrobeVII.exe uninstall <name> [--restore]     remove one
WardrobeVII.exe cache-remake [--key <key>]       cache vanilla Remake files from your own install
WardrobeVII.exe cache-rebirth [--list|--clear]   Rebirth outfit textures for porting to Remake
WardrobeVII.exe rebirth-needs <mod>              which game textures a Rebirth mod borrows
WardrobeVII.exe setup                            download the tools listed under Requirements
WardrobeVII.exe templates                        installed templates and their looks
WardrobeVII.exe check                            requirements
WardrobeVII.exe help                             this page
```

## Body physics

Body physics adds soft-body motion to four regions of a costume:

- **Chest**, on both sides, under the upper spine.
- **Hips**, on both sides, under the pelvis.
- **Thighs**, on both sides, under each upper leg.
- **Belly**, in the middle, under the lower spine.

For each region the tool adds a short chain of three bones, places it at the costume's own shape, weights the nearby skin to it, and points the mesh at a physics asset that has matching bodies. That physics asset lives in one small shared file, End\Content\Paks\~mods\ZZ-WardrobeVII Body Physics, which is installed with the first such costume and removed with the last. Each region also drives its BodySliders group, so presets that change those regions take effect.

**Choosing regions.** The **Regions** menu next to "Add physics" (and `--regions` on the command line) adds all four regions, or only the ones you tick, for example just the chest. A costume patched with some regions can get more later.

**Existing physics.** The **Existing physics** dropdown defaults to **Add missing only**. The other choices re-place and re-weight existing chains: **Replace Wardrobe VII-injected chains only** conservatively recognizes injected chains through Wardrobe VII's shared physics asset; **Replace all supported chains** also recalculates native rig chains; **Replace body chains only** updates hips, thighs and belly while leaving chest untouched. Replacements retain the original backup and edit the installed mesh in place. The command-line equivalent is `--overwrite missing|wardrobe|all|body`.

These choices update mesh bone transforms and skin weights, not the cooked Bonamik bodies. They do not rewrite native collision bodies, damping, stiffness or joint limits. **Replace all supported chains** therefore standardizes rig placement and weights, but does not replace native simulation settings.

**Physics models.** Open **Physics models** to manage the three bundled Heavy Bust variants, imported models and global IoStore physics sources. The bundled variants use Tifa's (`PC0002`) shared Rebirth breast-physics asset, so they can be assigned to any character's costume. Import an isolated model from its `.utoc`, a folder of containers, or a `.zip` archive; mixed-content or signed containers are refused. Global sources can be turned off here without deleting them. To assign one per costume, select the costume(s) and use **Physics model**; Wardrobe VII creates a namespaced copy only while an assignment uses it and deletes unused generated copies when assignments are restored. An imported source cannot be removed while costumes still use it.

Exact outfit targets are preferred, followed by a standard (`00`) target for the same character. Because Rebirth uses Tifa's (`PC0002`) breast-physics asset for other characters' costumes, a Tifa target is also accepted as a shared fallback when a model has no matching character target. Other cross-character fallback is refused. Unknown or incompatible targets leave the costume unchanged (without modifying its package).

The inventory includes IoStore physics sources even when their folder uses a `ZZ-` load-order prefix; Wardrobe VII's own body-physics and generated-model output folders are excluded. Turn a source mod off globally first, then select one or more costumes in the Costumes page and use **Physics model**, or run `WardrobeVII.exe physics-model "<model name or ID>" <costume names>`. This creates an explicit per-costume override. `--character Tifa` applies an explicit override to the current Tifa costumes; `--all` applies to all current candidates. `WardrobeVII.exe physics-model inherit <costume names>` resets the override to the saved character default (or original physics if no default is saved). `WardrobeVII.exe physics-model default <costume names>` restores the original physics references. Each selected costume is backed up and points to a separately namespaced copy of the model. Replacing a model retains the original backup. Only isolated IoStore physics-only containers are eligible; mixed-content or signed containers are refused. Legacy `.pak`-only physics mods remain installable and toggleable globally, but their targets cannot currently be inventoried or assigned per costume.

**Character defaults and costume overrides.** The Costumes page has **Set character default**. It saves the selected model as that character's default and applies it to current costumes except those carrying explicit per-costume overrides. The setting is stored in `physics_assignments.json`. Newly installed costumes are not patched automatically; run `WardrobeVII.exe physics-apply-defaults` after adding costumes to apply saved defaults. `WardrobeVII.exe physics-default <character> <model>` sets a character default from the command line. `physics-defaults` lists saved defaults. A normal `physics-model <model> <costume>` selection is an explicit costume override. `physics-model inherit <costume>` resets the override to the saved character default (or restores original physics if no default exists); `physics-model default <costume>` always restores the original physics and does not delete the saved default. Character defaults are preferences and are not a guarantee that every costume can accept that model.

**Physics intensity profiles.** For any disabled, isolated IoStore physics model whose targets contain tagged `mBodies` data, `physics-models` also lists three derived profiles: **Natural** (legacy name Realistic (low)), **Enhanced** (legacy name Medium), and **Advanced** (legacy name High). Natural preserves the model's original body values; Enhanced and Advanced add 0.10 and 0.20 to each positive `m_Bounciness` value, capped at 1.0. Zero/static bodies stay unchanged, as do damping and other simulation settings. These are three intensity variants derived from each source model, not three independently authored simulations. They are generated only when all model targets can be parsed. Unversioned or unsupported physics data is left unmodified and does not receive profiles. Enhanced and Advanced remain experimental and require in-game validation. The previous profile names remain accepted as aliases for existing workflows.

**Which characters.** Any character can have body physics: what decides it is the costume's own rig, not who the character is. A region is only added when the costume's skeleton has the parent bone for it. The log lists the regions added or replaced for each costume.

**Bulk runs.** "Select all ready" and `retrofit --all-ready` only pick Tifa, Aerith and Yuffie costumes. Costumes of other characters get body physics only when you select or name them yourself.

Converted costumes use the template's Rebirth skeleton, so the rest of the physics follows the template:

- **All other BodySliders groups** (height, head, arms, legs and so on) work, because the costume is skinned to the same body bones the sliders drive.
- **Hair and cloth physics**: bones that exist in the template keep their physics. Physics bones that only the Remake mod has (extra capes, belts, tails) are folded into their parent bone, so those parts move rigidly with the body instead of swinging. The log says how many and what share of the mesh this affects.

**Updating older patches.** Costumes patched by an earlier version may only have the chest region. `WardrobeVII.exe physics-update` (or "Add physics" again on the Costumes page) adds the missing regions, rebuilding from the original backup. The tool never touches the BodySliders preset files.

## Costumes made before Rebirth 1.005

Rebirth patch 1.005 changed how character meshes are stored. A costume built for the older game makes the current one crash, or shows it with broken textures, until it is converted. The FFVII Rebirth Mesh Patcher does that conversion; Wardrobe VII finds the costumes that need it and runs it for you, one costume or all of them at once.

Integrade templates are excluded from the regular Costumes scan because they are conversion inputs, not player costumes. On Setup, choose **Update installed templates to 1.005** to check and update old template meshes. The originals are backed up. If you already converted Remake costumes using an outdated template, convert those original downloads again after updating; the Convert a folder flow can re-convert previously converted downloads and back up installed copies.

The Costumes page scans End\Mods (DressCode costumes) and End\Content\Paks\~mods (mesh replacers). The first scan reads every mod and takes a minute or two. After that only new or changed mods are read again (the results are kept in WardrobeVII\scan_cache.json; delete it to force a full scan).

The "Game format" column says:

- **1.005**: current format, nothing to do.
- **⚠ 1.004 (update)**: made before 1.005. Needs updating. These are listed first, and other mods with a character mesh (not only costumes) are included.
- **✓ 1.005 (updated)**: updated by Wardrobe VII.
- **no mesh**: texture or material mods, which 1.005 did not affect.

To update:

1. Open Costumes. Pick "Needs 1.005 update" in the filter, or press "Select outdated".
2. Press "Update to 1.005". Close the game first.
3. Restart the game.

Before anything changes, the costume's .utoc, .ucas and .pak are copied to WardrobeVII\backups. The converted copy is written to a temporary folder and checked first, and only then replaces the installed files. To undo it, select "<name> (updated to 1.005)" on the Installed page and press Uninstall. If you also added body physics on top, remove that first.

"Add physics" on a 1.004 costume updates it to 1.005 first, automatically.

From a command prompt:

```
WardrobeVII.exe costumes
WardrobeVII.exe update --all
WardrobeVII.exe update SomeCostume
```

## Validate and repair selected costumes

On the Rebirth Costumes page, select one or more costumes and press **Validate selected**. The report flags detected 1.004 meshes as a likely crash risk and unreadable packages as unverified. It checks the detected game format; it cannot guarantee runtime stability or diagnose every possible crash.

Press **Repair & validate selected** to update selected, enabled 1.004 meshes to 1.005. Originals are backed up and the staged conversion is checked before it replaces the installed files. Disabled costumes must be turned on first; unreadable packages cannot be repaired automatically. Close the game and let Vortex finish deploying before repair. Body physics is a separate action.

## Add body physics to costumes you already have

The Costumes page also says which costumes can take body physics.

1. Open Costumes. Leave the filter on "Can patch", or pick "Everything" to see why the rest can't.
2. Select Ready costumes (Ctrl or Shift to pick several), or press "Select all ready" for every one at once.
3. Optional: pick a BodySliders preset (see below).
4. Press "Add physics", then restart the game.

The costume is patched **in place**. Before anything changes, its whole folder is copied to WardrobeVII\backups. Then only its .utoc and .ucas are replaced with versions that have the physics bones. DressCode still lists the costume once, under its own name, and a mesh replacer still replaces the same outfit.

To undo it, select the costume on the Installed page and press Uninstall. Its original files are put back from the backup.

**Skip costumes that already have physics** (on by default for Add missing only): costumes you already patched (status **Added**) are left alone, so a bulk run never does the same costume twice. Untick it to rebuild costumes marked Added. They are rebuilt from the original backup, never from the patched copy. Selecting an overwrite mode enables existing-physics candidates and makes the replacement scope explicit.

**Vortex**: if the costume was installed with Vortex, Vortex may say on its next deploy that files changed outside it. Choose to keep the changes. If you let Vortex redeploy instead, the costume goes back to its original files and you can add physics again.

**Sorting and filtering.** Click a column heading to sort by it (click again to reverse, a third time to turn sorting off). Right-click a heading to show only rows with one value in that column, for example one character. The Character box at the top does the same for characters. "Clear every column filter" in the right-click menu shows everything again.

Status column:

- **Ready**: body physics can be added (or more regions can be added to an earlier patch).
- **Added**: body physics was added by this tool.
- **Has physics**: the costume already has these bones. Costumes whose game rig has them show **Built in**.
- **Unsupported**: the Notes column says why. Not possible yet: outfits whose physics use a newer format, outfits whose physics are split into separate body and head files that the mesh doesn't name, and outfits of characters the shared physics file has no asset for.
- **Not yet**: a vanilla outfit with streamed LODs. Not supported yet.
- **No physics**: not a character mesh (weapons, accessories, texture mods).

### BodySliders presets

The preset box lists the presets in End\Binaries\Win64\BodySliders Presets. The first entries are body types that exist for several characters: each costume gets its own character's version of that body type. After them come the presets by their full names.

- With a preset picked, "Add physics" also sets that preset for each costume.
- "Apply preset to selected" sets the preset for the selected costumes without adding physics. It works on any costume whose character is known.
- To set a preset on many costumes at once, narrow the list with the filters (for example one character), then press "Select all shown" or Ctrl+A, and "Apply preset to selected". You confirm the number of costumes first. Costumes whose character has no version of the preset are skipped.

The preset is saved as BodySliders' own setting for that outfit (a file under BodySliders Presets\_characters). If the outfit already had one, it is copied to WardrobeVII\backups first. The preset files themselves are only read. A replacer of a default outfit shares that outfit's setting, so the preset also applies to the default look.

From a command prompt:

```
WardrobeVII.exe retrofit-list
WardrobeVII.exe retrofit SomeCostume
WardrobeVII.exe retrofit --all-ready --preset "<body type>"
WardrobeVII.exe retrofit SomeCostume --redo
WardrobeVII.exe retrofit SomeCostume --regions chest
WardrobeVII.exe retrofit SomeCostume --overwrite all
WardrobeVII.exe presets
WardrobeVII.exe preset "<preset>" SomeCostume AnotherCostume
```

`retrofit-list --all` shows every costume and its status. `retrofit` takes several names, skips costumes already done unless `--redo` or a non-default `--overwrite` mode is given, and keeps going if one fails.

## Textures and materials

The mod's own textures replace the template's for the same body parts (BodyA, BodyB, Head, Skin, Hair, Fabric and so on). Each one is converted to the format and channel layout Rebirth's shaders expect. The textures each part uses come from the material the mod ships when it ships one, otherwise from the mod's textures named after the part. Remake's skin atlas ({character}_Body_*) goes to the Skin material.

- A part with no counterpart in the template (a cape, a belt, fur ...) borrows a template material that nothing else uses, so it keeps its own textures. When two parts land on the same template material but need different textures, the converter makes a renamed copy of the textures for one of them.
- A part the mod hid by shrinking it to a handful of triangles does not hold a template material.
- When the mod has no map of some kind (no metal or occlusion map, say), the part gets a flat fill instead of the template's picture, which is laid out for different UVs.
- A part the mod left untouched (vanilla Remake) has no textures in the mod at all. Without a Remake cache it keeps the template's, and may look off; the log says which. With a Remake cache (next section) it gets Remake's own vanilla textures and material.
- A part drawn with Remake's skin shader is put on one of the template's skin materials even when its slot name says cloth, so it shades as skin.

**Which costumes need the cache.** Inspect, and the "Scan downloads..." button on the Game caches page (`WardrobeVII.exe scan <folder>`), flag each costume:

- `[CACHE]`: a real part (hair, body, a garment) uses vanilla Remake textures. Without the cache it looks scrambled. Cache Remake first.
- `[face ]`: only eyes, mouth, lashes or brows are vanilla. Fine without the cache, a little better with it.
- `[ok   ]`: the mod ships every texture.

## Remake cache (if you own both games)

If FF7 Remake Intergrade is installed too, the tool can copy the vanilla Remake character files from your own install into WardrobeVII\remake_cache. After that, every conversion fills the parts a mod leaves vanilla (often the skin, head or eyelashes) with Remake's real textures. The mod's own files always win. Porting to Remake needs the cache too.

1. Open the "Game caches" page.
2. Check the Remake folder (found in your Steam libraries, under steamapps\common\FINAL FANTASY VII REMAKE).
3. Remake's paks are encrypted. Leave the key box empty to have the tool read the key from your own install (see "Getting your Remake key"), or paste it yourself (64 hex digits). The tool checks it against your install before using it. It is saved only in WardrobeVII\settings.json on this PC. The tool never ships or downloads a key.
4. Press "Cache Remake". It takes a few minutes. Tick "Textures and materials only" for a smaller cache that skips the vanilla models.

### Getting your Remake key

The key is built into your own copy of the game, in End\Binaries\Win64\ff7remake_.exe inside the Remake folder (the real game program, not the ff7remake.exe launcher one folder up). Wardrobe VII never ships a key.

**Automatic (the default):** leave the key box empty and press "Cache Remake" (or run `WardrobeVII.exe cache-remake` without `--key`). On first use the tool downloads AESDumpster 1.2.5 (48 KB) from its own GitHub release (github.com/GHFear/AESDumpster) into WardrobeVII\tools. It checks the file's SHA-256 before running it, then reads your exe and keeps the candidate key that opens your paks. AESDumpster isn't bundled because it has no license that allows redistribution.

If the automatic way fails, get the key by hand:

1. **Read it from your exe with AESDumpster.**
   1. Download AESDumpster from its GitHub releases page (github.com/GHFear/AESDumpster).
   2. Unzip it into a folder of its own.
   3. Close the game.
   4. Drag End\Binaries\Win64\ff7remake_.exe from the Remake folder onto AESDumpster.exe. You can also run it from a command prompt with that path as the argument.
   5. It prints one or more 64-hex-digit keys starting with 0x. If it finds several, try each one: the Game caches page rejects a key that doesn't open your paks, so a wrong guess does no harm.
2. **Copy it from a modding guide.** The FF7 Remake modding community (FModel's game setup, Nexus modding guides and the modding Discords) lists the key for the Steam/Epic Intergrade release. It's the same key for every copy of that release.

Paste the key into the Game caches page with or without the 0x. Only use it with your own installed copy.

Command line: `WardrobeVII.exe cache-remake --key <your key>` (add `--character Yuffie` for one character, `--textures-only`, or `--remake <folder>`). Delete the remake_cache folder to go back to template textures.

## Rebirth to Remake

The "Rebirth → Remake" page ports a Rebirth costume mod back to FF7 Remake Intergrade. Costumes made before Rebirth 1.005 port fine too: they are read as the current format. Remake has no DressCode, so the costume replaces that character's standard outfit (PC####_00). Turn it off on the Costumes page (Game: Remake) to get the normal outfit back.

1. Cache Remake first (see "Remake cache"), with "Textures and materials only" unticked: the port builds on your own vanilla Remake model and materials.
2. Pick the Rebirth mod. The list shows the mods in Rebirth's End\Mods folder, or use File... / Folder... for a .utoc, a mod folder or a download.
3. The character is detected; set it by hand if not. If the mod has several meshes, type part of the one you want under Mesh.
   When you pick a mod, the log says which of the game's own outfit textures it borrows (many Rebirth mods reuse the game's eyes, hair or skin) and whether they are in the Rebirth cache.
4. Leave "Install into Remake when done" ticked and press "Port to Remake". It goes to Remake's End\Content\Paks\~mods\<name>, and any copy already there is backed up to WardrobeVII\backups first.

**Rebirth cache.** The textures a mod borrows from the game are read from your own Rebirth install into WardrobeVII\rebirth_cache the first time a port needs them. To do that ahead of time, press "Cache Rebirth outfits" on the Game caches page (or `WardrobeVII.exe cache-rebirth`); it copies the textures and materials of the five standard outfits. "Clear" deletes the cache. It only holds copies of your own game files and is refilled when needed.

How it works: the costume's mesh is rebound to Remake's skeleton, and each part goes onto the Remake material that matches its shading (hair, face, eyes, skin, opaque cloth, see-through cloth). Its textures are converted to the channel layout Remake's shaders expect and packed into atlases at those materials' sizes. **Physics in ports.** Hair and cloth that swing in Rebirth keep swinging in Remake. Each Rebirth-only physics bone (`_Phy` and the bones below it) is moved onto the nearest bone that Remake's own physics simulates for that outfit, on the same side of the body. For example, the lower panels of a long coat follow Remake's simulated pants bones, so they swing and stay out of the legs. The log says how many bones found a simulated partner. A bone with no simulated bone nearby follows its parent and moves with the body. Body physics regions added by this tool follow the same rule: they move in Remake only where the Remake outfit has a simulated bone close by.

**Materials in ports.** Cloth that is not metal in Rebirth is made non-metallic and rough in Remake too, so it keeps the same matte look instead of turning silver.

From a command prompt:

```
WardrobeVII.exe to-remake "<Rebirth folder>\End\Mods\SomeCostume" --install
```

Options: `--character`, `--mesh`, `--name`, `--out`, `--install`. Uninstall from the Installed page; Remake ports show "Remake" in the Game column.

## Troubleshooting

- **The costume is not in DressCode.** Restart the game after installing. Check that End\Mods\<name> exists and that DressCode itself is installed.
- **"could not tell which character this is"**: set Character by hand.
- **"no DressCode template installed"**: install that character's Intergrade template.
- **"no skeletal mesh found"**: the mod only changes textures or colours. Texture-only mods are not supported yet.
- **The game crashes, or a costume shows broken or stretched textures, after Rebirth 1.005**: the costume was made for the old game. Update it on the Costumes page.
- **"file in use" while updating or adding physics**: close the game (and let Vortex finish deploying), then try again.
- **A part looks wrong or stretched**: check the warnings in the log, and try another "Build on look".
- **Remove a costume**: the Installed page, or `WardrobeVII.exe uninstall <name>`. The folder is copied to WardrobeVII\backups first. Tick "Put back what it replaced" (or `--restore`) to bring back what was installed under that name before the tool replaced it. Only costumes the tool installed are listed; it never removes other mods, the templates or Dresscode.

Unpacked mods are cached in WardrobeVII\cache, so converting the same mod again is quick. You can delete that folder at any time.

## Planned

- Body physics for outfits whose physics use a newer format, and for outfits with split body and head physics.
- Body physics for plain vanilla outfits (not costume mods). These meshes stream six levels of detail from the game's own files, and every level would have to be rebuilt with the new bones.
- Converting to and from the third game once it is out.
- Exporting Rebirth costumes either to DressCode or straight into a chosen default slot.
