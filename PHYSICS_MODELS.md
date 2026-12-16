# Wardrobe VII physics

Wardrobe VII has two physics features:

1. **Body physics** adds chest, hips, thighs and belly bone chains and skin weights to a costume. The chains are simulated by the shared body-physics container that Setup installs.
2. **Physics models** point a costume's physics references at a private copy of a physics-only mod, which changes how the simulated body moves.

Both are on the Costumes page's right-click menu, under **Body physics** and **Physics model**.

Setup also builds a shared cutscene overlay from the installed game files. Some cutscenes use a separate character mesh rather than the selected costume, and those meshes do not have the physics bones added to costume mods. The overlay adds the same bones to those shared rigs and supplies their matching physics assets; it is independent of costume selection and does not modify the game's source files. Cutscenes use the Natural Bounce tuning.

## Bundled physics models

Four models are bundled. All of them work for every character:

| Model | Motion |
| --- | --- |
| Natural Bounce | Realistic: a weighty, natural bounce when walking that settles quickly |
| Springy Bounce | Exaggerated: a tight, firm up-and-down bounce with little side-to-side sway, that keeps returning to its shape |
| Heavy Bounce | The most extreme, for exaggerated bodies: the chest, hips, thighs and belly lag behind each move and roll in slow, heavy waves |
| Lustful Quiver | For Lustful bodies: the chest quivers like pudding with every step and keeps shaking after it stops; belly, hips and thighs shake at their own rates so the motion ripples across the body |

The hips, thighs and belly only move when the costume has those body physics regions (**Body physics** menu).

A bundled model changes **only how the body moves**, never the size or resting shape of the chest, hips, thighs or belly. It starts from the physics asset of the costume's own character and outfit (in the body-physics container, which is the game's asset plus the added chains) and changes motion settings on the chest bodies (and on the added hips, thighs and belly bodies). The swing limits are tuned by their rig axes: Y limits side-to-side sway, while Z controls up-and-down travel.

When a model is assigned, Wardrobe VII:

1. adds the chest chain to bodies that have none (otherwise there is nothing to move) and points the costume at the body-physics asset for its outfit;
2. makes a tuned copy of the body-physics assets in its own namespace and points the costume at the copy for its character and outfit.

The tuning comes from the `tuning` rules in the model's `model.json`:

All three models are weighty: the bounce stays well below an elastic rebound (at most 0.6), and damping, velocity damping and constraint damping keep the motion from slapping against its limits or rippling on without end. The motion responds to running, stopping and jumping without adding a directional lag.

Chest:

| Setting | Natural | Springy | Heavy | Effect |
| --- | --- | --- | --- | --- |
| `m_Bounciness` | × 1.0 | × 2.2 | × 1.7 | more bounce (at most 0.6) |
| `m_Damping` | × 1.1 | × 0.8 | × 0.75 | how quickly a swing dies down |
| `m_ParkRate` | | × 1.5 | | returns to its shape faster |
| `mVelocityDamping` | × 1.5 | × 1.5 | × 1.25 | steadier motion, no jitter |
| `mConstraintDamping` | × 1.4 | × 1.4 | × 1.4 | settles at the end of a swing instead of slapping back |
| `mActorFictitiousForce` | × 1.3 | × 2.4 | × 2.6 | more motion from running, stopping and jumping |
| `mChainRootFictitiousForce` | × 1.1 | × 1.8 | × 2.0 | the whole chest follows those moves more |
| `mActorTransDrag` | × 1.0 | × 1.0 | × 1.0 | keeps the original response instead of adding directional lag |
| `mActorCentrifugal`, `mChainRootCentrifugal` | × 0.3 | × 0 | × 0.25 | much less swing when the character turns |
| `mActorRotDrag`, `mChainRootRotDrag` | × 1.5 | × 3.0 | × 1.5 | turns with the body instead of swinging out |
| Cone `mLimitY` | × 0.7 | × 0.3 | × 0.55 | narrows side-to-side sway |
| Cone `mLimitZ` | × 0.75 | × 1.0 | × 0.8 | narrows vertical travel to avoid gravity-induced sag |

Springy Bounce keeps the chest's original vertical range and takes the side-to-side range down to a third, with no swing on turns, so the movement goes into the bounce instead of a left-right sway.

Hips, thighs and belly (the added `Bdy_Inj_*_b` bodies):

| Setting | Natural | Springy | Heavy | Effect |
| --- | --- | --- | --- | --- |
| `m_Damping` | × 0.75 | × 0.6 | × 0.3 | keeps moving longer |
| `m_Bounciness` | | | × 1.0 (at most 0.6) | |
| `mVelocityDamping` | | | × 0.65 | moves more freely |
| `mConstraintDamping` | × 1.4 | × 1.4 | × 1.4 | settles at the end of a swing |
| `mActorFictitiousForce` | × 1.5 | × 2.0 | × 4.3 | more motion from running, stopping and jumping |
| `mChainRootFictitiousForce` | | × 1.5 | × 3.0 | the whole region follows those moves more |
All profiles preserve the hips', thighs' and belly's original mass, gravity and resting pose. Heavy Bounce's lower damping and stronger movement forces make them lag during motion without sagging when idle.

A `tuning` can list further groups of rules under `"more"`, each with its own `bodies`, `fields` and `cones`.

Model tuning is checked when it is loaded: only motion settings may change. Gravity, mass, positions, rotations, offsets and constraint sizes can't be tuned; settings that pull a body back to its pose (`m_ParkRate`, cone strengths) may only get stronger. Side-to-side `mLimitY` and vertical `mLimitZ` may only narrow, preventing gravity from pulling the chain below its original resting range. A `model.json` that breaks these rules is refused.

Costumes assigned a bundled model before this version used one shared asset built for Tifa's standard outfit, which replaced the costume's own physics (and could change the chest's shape on other bodies). Assign the model again to move such a costume to the new tuning; the new assignment starts from the costume's original files.

Models assigned under their earlier names (including Subtle, Medium and Strong Bounce) keep working: saved assignments and character defaults are mapped to the current names.

## Lustful bodies

Lustful bodies are their own category (Costumes page, **Lustful body**; `WardrobeVII.exe lustful add|remove <costume>`). A Lustful body differs from other costumes in two ways, and both are made again whenever the costume is rebuilt:

1. **Rig.** Its body physics use the `lustful` weight profile (`inject.RIGS`) instead of the standard one. The bones and physics bodies are the same; only the skin weights differ:

| Setting | Standard | Lustful |
| --- | --- | --- |
| Chest weight | 0.9 | 0.97 |
| Chest falloff radius | × chest size (up to 1.6) | × 1.3 × chest size (up to 2.2) |
| Chest total cap | 0.92 | 0.97 |
| Hips, thighs, belly weight | × size gain | × size gain × 1.35 (belly 0.85) |
| Hips, thighs, belly radius | × √size | × √size × 1.25 |
| Hips, thighs, belly total cap | 0.8 (up to 0.92) | 0.95 |

A Lustful body's chains are always made with **Replace every supported chain**, so a costume with its own breast chain (the cow costumes have Tifa's) gets the Lustful chest weights too. Where the chest is not rebuilt, its weights are kept as they are, so the wider hips, thighs and belly never take weight away from the breasts.

2. **Model.** It follows the Lustful bodies default (`lustful_default` in `physics_assignments.json`, **Lustful Quiver** when unset) instead of its character default. Character defaults never touch Lustful bodies; a Lustful body given its own model keeps it.

Lustful Quiver tuning. A stiffer spring (`m_ParkRate`, which may only grow) with much less damping makes a fast shake that rings on after each move: a quiver rather than a slow bounce. Each region gets a different spring rate, so they shake out of step and the motion ripples across the body:

| Setting | Chest | Belly | Hips, thighs |
| --- | --- | --- | --- |
| `m_Bounciness` | × 2.0 (at most 0.6) | × 1.5 (at most 0.6) | × 1.3 (at most 0.6) |
| `m_Damping` | × 0.4 | × 0.25 | × 0.3 |
| `m_ParkRate` | × 1.8 | × 1.5 | × 1.3 |
| `mVelocityDamping` | × 0.75 | × 0.55 | × 0.6 |
| `mConstraintDamping` | × 1.3 | × 1.3 | × 1.4 |
| `mActorFictitiousForce` | × 3.2 | × 5.0 | × 4.5 |
| `mChainRootFictitiousForce` | × 2.4 | × 3.5 | × 3.0 |
| `mActorCentrifugal`, `mChainRootCentrifugal` | × 0.3 | | |
| `mActorRotDrag`, `mChainRootRotDrag` | × 1.5 | | |
| Cone `mLimitY` / `mLimitZ` | × 0.6 / × 0.85 | | |

## Imported and installed models

**Import a physics model…** adds a physics-only mod from its `.utoc`, a folder of containers, or a `.zip`. The container needs its `.ucas`. Signed containers, containers with unrelated packages and containers with a non-empty `.pak` are refused. Imports are stored in the `PhysicsModels` folder next to the app; the download is not changed.

Physics-only mods installed in the game's `~mods` folder also appear in the menu. Turn such a mod off before assigning it per costume, so it does not apply to every costume at once.

For an imported or installed model whose physics data can be read, three intensity profiles are offered:

| Profile | Change |
| --- | --- |
| Natural | The model's own values |
| Enhanced | +0.10 to each moving body's bounciness, up to 1.0 |
| Advanced | +0.20 to each moving body's bounciness, up to 1.0 |

Static bodies and every other setting stay as the model has them.

## How a model is matched to a costume

1. The exact outfit's physics target, when the model has it.
2. Otherwise the same character's standard outfit target.
3. Otherwise the shared `PC0002` target.
4. Otherwise the costume is left unchanged.

Every physics reference in the costume must resolve before anything is written.

## Assignments and defaults

- **A model's name** assigns it to the selected costumes. That costume keeps it even when the character's default changes.
- **Make default for <character>** saves a character default and applies it to that character's costumes, except those with their own assignment.
- **Character default** puts a costume back on its character's default (or its original physics when there is none).
- **Original physics** restores the costume's own physics. The character default stays saved.

Defaults are saved in `physics_assignments.json`; per-costume assignments in `installed.json`. New costumes are not changed automatically; run `WardrobeVII.exe physics-apply-defaults` after adding some.

## Safety

- The source model is copied into Wardrobe VII's own namespace; the original mod is never edited.
- The costume's original files are backed up once, before Wardrobe VII first changes it. Assigning or switching a model rebuilds the costume from those originals (with its 1.005 update and body physics made again), so nothing is stacked on an earlier model and no new backup is made. **Original physics** removes only the model; **Restore original files** undoes every change.
- A generated model copy is removed once no costume uses it.
- The stability checks flag a costume whose model copy is missing, and a weapon or prop that was given body physics.

## Body-physics skin weights

The chains added by **Body physics** are weighted with smooth, region-aware falloffs:

- Chest influence is at most 0.36, hips 0.44, thighs 0.52 and belly 0.32; the total from added chains is capped at 0.76 per vertex.
- When the mesh has a skin section, chains are placed from it; clothing still gets blended weights.
- Head, arm and hair influence fades out, and hair and head sections are excluded.
- Rebuilds remove the old weights from the chains being replaced, renormalize the rest, then apply these weights.
- A hard upper edge on the breast weights (a drop steeper than 0.2 per cm above the nipple, at the front of the chest) is blurred over 4.5 cm so the top of the breast blends into the chest. The weight taken off goes back to the bones that already held the rest of the vertex, and the breast weight never exceeds 0.95. Soft edges are left as they are.

Skin weights decide how much of the mesh follows a chain. How the chain itself moves (springs, damping, limits, collision) comes from the physics asset, which is what the physics models change.

## NPC body physics

Physics models only target playable characters' physics assets (`PC####_##_BNM`). Outfits built on an NPC body use that NPC's physics asset instead, so Wardrobe VII also bundles one container per strength in `physics/npc/<natural|full|heavy>/`. Each holds `NP0019_00_BNM` and `NP0019_01_BNM` (Kyrie) and `NP0013_00_BNM` (Madam M) at the game's own paths, rebuilt from the game's files with only the breast chain changed (bodies parented to `L/R_Breast_b_Phy` and their cones). The strengths use their own tiers (see the table).

Installed into `Paks/~mods/ZZ-WardrobeVII NPC Physics`, the container replaces those assets for the whole game and loads after other mods that ship the same assets (for example `Kyrie_BMN_P` in the Aerith FOMOD). Nayo (`NP0101`), Scarlet (`NP0032`) and the Honey Bee Inn girls (`NP0169`, `NP0170`) use `SQEX_BonamikAsset_v2` and are not covered. See `physics/npc/README.md` for provenance.

## Command line

```
WardrobeVII.exe physics-models
WardrobeVII.exe physics-import "<.utoc, folder or .zip>"
WardrobeVII.exe physics-model "<model or profile>" <costume names>
WardrobeVII.exe physics-model <model> --character Tifa
WardrobeVII.exe physics-model inherit <costume names>
WardrobeVII.exe physics-model default <costume names>
WardrobeVII.exe physics-default Tifa <model>
WardrobeVII.exe physics-apply-defaults
WardrobeVII.exe physics-defaults
WardrobeVII.exe physics-reapply
WardrobeVII.exe npc-physics [status|natural|full|heavy|off] [--affected]
```

`physics-reapply` builds every costume's assigned model again with the current version, from the costume's original files. Each costume keeps its model and whether it follows a character default. Run it after updating Wardrobe VII.

## Testing a model

These are offline checks; test in the game before relying on a model:

- idle, walk, run, stairs, combat, dodge and menu transitions;
- changing weapons and costumes;
- extreme BodySliders values;
- hair and cloth clipping.
