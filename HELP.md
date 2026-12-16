# Wardrobe VII help

Wardrobe VII manages costume mods for FINAL FANTASY VII REBIRTH and FINAL FANTASY VII REMAKE INTERGRADE on PC. It installs costumes from the file you downloaded, lists every installed costume, flags costumes that are likely to crash, converts costumes between the two games, and adds body physics and body presets.

The games' own files are never changed. Anything Wardrobe VII patches or replaces is backed up first and can be put back.

The window has three pages:

- **Costumes**: every installed costume, and everything you can do to one.
- **Setup**: game folders, what each feature needs, storage and body presets.
- **Help**: this guide.

## Quick start

1. Extract the download anywhere and run `WardrobeVII.exe`. Python is built in.
2. Open **Setup**. Check that both game folders are right, then press **Set up**. It downloads only the tools the features you can use need, each checked against a fixed SHA-256, and installs nothing system-wide.
3. Open **Costumes**. Pick the game at the top. The first scan reads every mod and takes a minute or two; later scans only read mods that changed.
4. Right-click any costume to see what you can do with it.

## The Costumes page

The list shows one row per costume. The **Health** column shows the result of the stability checks: **Unstable** (likely to crash or not load), **Check** (works but has a known problem) or **OK**. Select a row to see the details, including every finding, in the panel on the right.

The top bar has:

- The game box: Rebirth or Remake.
- The filter box: All costumes, Needs attention, Unstable, Turned off, or Conflicts.
- **Characters**: show only some characters.
- **Search**: matches names, characters and notes as you type. **Clear** resets the filters.
- **Add mod**: install a download or a folder, or convert every Remake mod in a folder.
- **Scan**: read the installed mods again.

Click a column heading to sort by it.

### Right-click actions

Select one or more costumes (Ctrl or Shift for several) and right-click, double-click, or press the menu key. Only the actions that fit the selection are enabled.

| Action | What it does |
| --- | --- |
| Turn on / Turn off | Moves the mod out of or back into the game's mod folders. Nothing is deleted. |
| Check stability | Reads the selected costumes in full and reports every problem found (see "Unstable costumes"). |
| Update to 1.005 | Converts a costume made for Rebirth 1.004 to the current format. Shown only for those costumes. |
| Body physics | Adds chest, hips, thighs and belly physics, or rebuilds physics that are already there. |
| Physics model | Chooses the physics the costume uses: its original physics, the character default, or one of the installed physics models. Also sets a character default and imports a model. |
| Lustful body | Moves the costume into the Lustful bodies category: a fuller rig and its own physics model (see "Lustful bodies"). |
| Body preset | Sets a BodySliders body preset for the costume's outfit. |
| Convert to Remake | Ports a Rebirth costume to Remake (one costume at a time). |
| Convert to Rebirth | On the Remake list: converts a Remake costume into a Rebirth DressCode costume. |
| Open folder | Opens the mod's folder. |
| Restore original files | Puts the costume back exactly as it was before Wardrobe VII first changed it, undoing body physics, physics models and the 1.005 update at once. |
| Uninstall | Removes the mod. A copy goes to the backups folder first. |

Close the game before any action that changes files.

## Install a downloaded costume

Press **Add mod** and choose the .zip, .rar, .7z, .pak or .utoc you downloaded, or the folder it was extracted to. Wardrobe VII detects the game, the character and the mod type.

When the download contains several versions of a costume, you are asked which one to install. **All versions** installs every one of them:

- Rebirth DressCode costumes are each installed under their own name, so DressCode lists each one.
- Outfit replacers can only show one at a time, so the first is turned on and the rest are installed turned off. Turn on the one you want from the right-click menu.
- Remake costumes added to Rebirth are each converted into a DressCode costume of their own.

If a mod with the same name is already installed, it is backed up before it is replaced.

**Convert every Remake mod in a folder** (in the Add mod menu) converts each Remake costume in a folder into a Rebirth DressCode costume.

## Unstable costumes

Every scan runs quick checks on every costume. **Check stability** runs the full checks, which read each container. A costume with no findings is not proven safe; these are offline checks, and in-game testing is the final word.

Unstable (likely to crash or fail to load):

- **Made for Rebirth 1.004**. The current game crashes on its mesh. Use **Update to 1.005**.
- **Missing, empty or truncated container files**: a .utoc without its .ucas, an empty .ucas, a .utoc too small to be valid.
- **Container data past the end of the .ucas**: the .utoc and .ucas come from different versions of the mod. Reinstall it from the download.
- **Unreadable container or package list**.
- **Copies of the mod loader's own files** inside a costume. They replace the real ones. Remove them or reinstall the mod without them.
- **Converted on an outdated template**: the DressCode template the costume was built on is still in the 1.004 format. Update the templates on Setup, then convert the costume again.
- **Body physics container missing or out of date**: run Setup.
- **Physics model out of date**: the costume's physics model was installed by an earlier version and no longer matches the costume. Close the game and run Setup, which builds the model again.
- **Physics model no longer installed**: choose another physics model, or Original physics.
- **Weapon or prop with body physics**: a weapon has none of the body bones, and the game crashes when the costume changes. Use **Restore original files**.

Check (works, with a known problem):

- **Two turned-on mods replace the same outfit**. Only one shows, and the pair can leave mismatched mesh and physics data loaded. Turn the others off.
- **Several mods supply the same character files**. The game uses one copy, which can mix files from both mods.
- **No .pak next to the .utoc**, so the game never mounts it.
- **DressCode costume without its .uplugin**, so the mod loader skips it.
- **Unreadable**: the container could not be read, so it could not be checked.

## Body physics

Body physics adds soft-body motion to four regions: **chest**, **hips**, **thighs** and **belly**. For each region Wardrobe VII adds a short chain of bones, places it to fit the costume, weights the nearby mesh to it and points the mesh at a shared physics asset. That asset lives in one small container installed by Setup.

In the **Body physics** menu:

- **All regions**, **Chest only**, or **Hips, thighs and belly** adds those regions. A costume can get more regions later.
- **Rebuild Wardrobe VII physics** re-places chains this tool added.
- **Replace every supported chain** also re-places the chains the outfit came with.
- **Replace body chains, keep chest** re-places hips, thighs and belly only.

Rebuilds always start from the original backup. On a body with a much larger chest than Tifa's, the hips, thighs and belly weights are fuller too, so more of the body follows those chains. A costume that comes with its own physics can still take the regions it lacks: **All regions** adds the missing ones and keeps the costume's own chains (use **Replace every supported chain** to use Wardrobe VII's chains instead). A region is added only when the costume's skeleton has the bone it hangs from, so any character can have body physics.

### Physics models

A physics model sets how the chest moves: how far, how fast, and how much it bounces. It never changes the chest's size or resting shape, and it keeps the costume's own character and outfit physics. Bodies without a chest chain get one when a model is assigned. Four models are bundled, and all of them work for every character:

- **Natural Bounce**: realistic; a weighty, natural bounce when walking that settles quickly.
- **Springy Bounce**: exaggerated; a tight, firm up-and-down bounce with little side-to-side sway, that keeps returning to its shape.
- **Heavy Bounce**: the most extreme, for exaggerated bodies; the chest, hips, thighs and belly lag behind each move and roll in slow, heavy waves, while preserving their original resting shape.
- **Lustful Quiver**: made for Lustful bodies. Stiff, barely damped springs, so the chest quivers like pudding with every step and keeps shaking after it stops; the belly, hips and thighs each shake at their own rate, so the motion ripples across the body.

All of them keep side-to-side motion low and preserve the original resting shape. The hips, thighs and belly only move when the costume has those body physics regions. Body physics can be added or changed while a model is assigned: the model is put back afterwards.

In the **Physics model** menu:

- **Original physics** puts back the costume's own physics.
- **Character default** uses the model saved as that character's default.
- A model's name assigns that model to the selected costumes.
- **Make default for <character>** saves a model as that character's default.
- **Import a physics model…** adds a physics-only mod from its .utoc, folder or .zip.

Wardrobe VII makes a private copy of the model for each assignment and removes copies nothing uses any more.

### Lustful bodies

Lustful bodies are a separate category for very large, soft bodies, such as the cow costumes. Right-click a costume, **Lustful body**, **Make Lustful body**. Wardrobe VII then builds the costume again from its original files:

- **Lustful rig**: nearly the whole breast (up to 0.97), belly, hips and thighs follow their physics chains, out to a wider radius, so each region moves as one heavy mass of fat instead of a firm shape with a moving tip.
- **Lustful physics**: the costume follows the Lustful bodies default model (**Lustful Quiver** unless you choose another) instead of its character's default. **Make default for Lustful bodies** changes it for every Lustful body.

**Back to a standard body** puts back the standard rig and the character default. The **Lustful bodies** filter above the list shows only these costumes. From the command line: `WardrobeVII.exe lustful add <costume>`, `lustful remove <costume>`, `lustful` (list) and `lustful-default <model>`.

### NPC body physics

Some outfits are built on an NPC's body instead of a playable character's: the Aerith FOMOD outfits and Enhanced NPCs (Elena, NSFW AIO) use Kyrie's body, and some DressCode costumes and the Madam M nude mod use Madam M's. Those bodies use the NPC's own physics, so physics models can't reach them.

**Setup, Optional extras, NPC body physics, Choose…** sets one strength for the whole game:

| Strength | Feel |
|---|---|
| Off | The game's own physics, or another mod's copy |
| Natural | Moves like the Natural Bounce physics model |
| Full | Moves like the Springy Bounce physics model |
| Heavy | Moves like the Heavy Bounce physics model |

- **Affects**: Kyrie and Madam M in the game, and every outfit built on their bodies. **Find…** in the dialog lists the installed costumes that use them.
- **Changes**: only the breast physics of those bodies. Hair, skirts and every other body keep the game's values. No costume file is changed.
- **Overrides**: the game's own Kyrie and Madam M physics, and any other mod that replaces them, such as Kyrie_BMN_P in the Aerith FOMOD. The dialog names each one it finds on your PC.
- **Not covered**: Nayo, Scarlet and the Honey Bee Inn girls use a newer physics format that can't be tuned yet.

It installs to `End\Content\Paks\~mods\ZZ-WardrobeVII NPC Physics`. Switching strength or turning it off backs up the folder first. Restart the game to see a change.

### Body presets

Wardrobe VII ships six BodySliders presets, three for women and three for men:

- **Female - Natural**: the character's own shape.
- **Female - Curvy**: a little fuller chest and hips and a slightly narrower waist.
- **Female - Full**: fuller chest and hips, a narrower waist and stronger legs.
- **Male - Toned**: lightly more muscular.
- **Male - Athletic**: broader shoulders and stronger arms and legs.
- **Male - Muscular**: much broader and more muscular.

**Body preset** in the right-click menu sets one for the selected costumes' outfit. The outfit's existing setting is backed up first.

**Use only these six in BodySliders…** on the Setup page installs the six presets into BodySliders' preset folder and moves every other preset file to the backups folder, so BodySliders' own menu lists only these six.

## Converting between the games

**Remake to Rebirth.** Right-click a Remake costume and choose **Convert to Rebirth**, or add a Remake download while Rebirth is selected. The costume is rebuilt on the character's Intergrade DressCode template and installed as a DressCode costume. Hair and cloth bones the template has keep their physics; bones only the Remake mod has follow their parent bone.

**Rebirth to Remake.** Right-click a Rebirth costume and choose **Convert to Remake**. Remake has no DressCode, so the port replaces the character's standard outfit. Turn it off on the Remake list to get the normal outfit back. The port builds on your own Remake files, so it needs the Remake cache (Setup creates it when Remake is installed).

**Outfit Manager bust physics.** In the Convert to Remake window, the output **Standard, with Outfit Manager bust physics** also adds bust physics in the layout Outfit Manager (Nexus FF7 Remake mod 2289) uses: a `L/R_Breast_Spo` → `_a_Phy` → `_b_Phy` bone chain under `C_Spine_d`, a soft skin-weight layer on the chest, and a "Bust" solver in the outfit's physics asset. Outfit Manager's bounce levels then work on the ported costume. The port's .pak can also be renamed to .ompak for Outfit Manager to load. On the command line: `to-remake <costume> --mode outfit_manager`.

Hair and cloth physics keep working in the port: each Rebirth physics bone is moved onto the nearest bone Remake simulates for that outfit, on the same side of the body. Body physics follows the same rule.

## Setup

**Games.** The Rebirth and Remake folders are found in your Steam libraries. Use **Browse…** to change one.

**What each feature needs.** The list is grouped by feature, so you can see what you need for the parts you use:

- **Manage Rebirth costumes** (list, install, turn on and off, uninstall): only the game.
- **Update, physics and stability fixes**: FFVII Rebirth Mesh Patcher, and the crash fix for costume changes and weapon swaps (needs UE4SS).
- **Convert Remake costumes to Rebirth**: the Reunion Mod Loader, DressCode, the Intergrade template for each character you convert, and texconv.
- **Convert Rebirth costumes to Remake**: Remake itself, and the Remake character files copied from your own install.
- **Optional extras**: BodySliders for body presets, NPC body physics for outfits on Kyrie's or Madam M's body, and 7-Zip for .rar and .7z downloads (.zip needs nothing).

Tools that can be downloaded are fetched by **Set up**. Game mods from Nexus Mods need your own login, so the list links to each one for you to install with your mod manager.

**Storage.** Shows the size of the backups folder, the Remake and Rebirth caches, and work files, each with **Clear…**. Clearing backups asks whether to keep the originals of costumes that are still changed, so **Restore original files** keeps working. Backups made by earlier versions (one per change) are folded into each costume's one original backup when you clear, and the rest are deleted. The caches only hold copies of your own game files and are refilled when needed.

**Backups.** Each costume gets one backup of its original files, in `backups\Originals`, taken the first time Wardrobe VII changes it. Later changes (body physics, a physics model, the 1.005 update, switching models) don't back it up again: every change is rebuilt from that original, and **Restore original files** puts it back. BodySliders keeps the outfit's own settings file once, in `backups\BodySliders originals`. NPC physics and the body-physics container are Wardrobe VII's own files and are not backed up.

### The Remake key

Remake's files are encrypted. Setup reads the key from your own Remake install with AESDumpster, which it downloads from its GitHub release and checks before use. Wardrobe VII never ships or stores a key anywhere except its own settings file.

## Folders and settings

Finished mods go to the `out` folder and backups to the `backups` folder, both next to the app. To use other folders, add `out`, `backups`, `rebirth` or `remake` to `settings.json`, for example `{"out": "D:\\Mods\\out"}`.

## Command line

Every action also has a command. Run `WardrobeVII.exe --help` for the list, and `WardrobeVII.exe <command> --help` for one command's options. The most used:

```
WardrobeVII.exe setup
WardrobeVII.exe check
WardrobeVII.exe costumes
WardrobeVII.exe update --all
WardrobeVII.exe convert "My Costume.zip" --install
WardrobeVII.exe to-remake SomeCostume --install
WardrobeVII.exe retrofit SomeCostume --regions chest
WardrobeVII.exe physics-model "Natural Bounce" SomeCostume
WardrobeVII.exe preset "Female - Natural" SomeCostume
WardrobeVII.exe npc-physics full
```

## Troubleshooting

- **A new costume is not in DressCode.** Restart the game. Check the costume shows on the Costumes page with no Unstable finding, and that DressCode is ready on Setup.
- **The game crashes.** Set the filter to Unstable and fix what the findings say. Then look at Conflicts. If a crash only happens with one costume turned on, its findings are the first place to look.
- **"file in use"** while changing a costume: close the game and let your mod manager finish deploying.
- **Vortex says files changed outside it.** Keep the changes. If Vortex redeploys instead, the costume goes back to its original files.
- **"could not tell which character this is"**: choose the character when asked.
- **"no DressCode template installed"**: install that character's Intergrade template.
- **"no skeletal mesh found"**: the mod only changes textures or colours, which cannot be converted.
