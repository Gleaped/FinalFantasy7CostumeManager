# Wardrobe VII Physics Models

## Scope and terminology

Wardrobe VII has two separate physics features:

1. **Body-physics retrofit** adds chest, hips, thighs and belly bone chains/skin weights to a costume and uses the bundled shared body-physics container.
2. **Physics-model assignment** retargets the costume's existing physics-asset references to an isolated copy of a discovered physics-only IoStore model.

This guide describes physics-model assignment. It does not claim that changing mesh weights changes cooked Bonamik damping, stiffness, collision radii or joint limits.

## Managed model library

The **Physics models** page lists the app's bundled models, user-imported models and global IoStore physics sources. Wardrobe VII bundles three creator-authored Heavy Bust variants: **Heavy Bust - Tifa**, **Heavy Bust - Big** and **Heavy Bust - Huge**. Their source containers target Tifa's shared `PC0002` breast-physics asset, which Rebirth uses across character costumes.

Bundled and imported sources remain in the model library. Assigning one creates a verified, namespaced game copy for the costume assignments that use it; restoring the last assignment removes that generated copy. The manager's **Clean unused copies** action also removes orphaned generated copies without touching the model library. Imported source models cannot be removed while an assignment still references them.

The manager can import an isolated model from a `.utoc`, a folder of `.utoc` containers, or a `.zip` mod archive. It requires the matching `.ucas`; signed containers and containers with unrelated packages or non-empty `.pak` sidecars are rejected. Imports are stored under `PhysicsModels` beside the app and do not alter the original download. Installed global sources can be turned off and on from this page; Vortex-managed mods may be redeployed by Vortex, so disable those there to keep them off.

## The three selectable profiles

When a disabled, isolated imported or installed IoStore physics model has tagged `mBodies` data that the current parser understands for every target, Wardrobe VII derives three choices from that source model. The bundled Heavy Bust variants are independent source assets and do not receive derived profiles:

| Current label | Legacy label | Change |
|---|---|---|
| Natural | Realistic (low) | Preserve source `m_Bounciness` values |
| Enhanced | Medium | Add 0.10 to each positive `m_Bounciness`, capped at 1.0 |
| Advanced | High | Add 0.20 to each positive `m_Bounciness`, capped at 1.0 |

Zero/static bodies remain unchanged. Damping and other simulation settings are not changed. The profile parser verifies that the output retains the expected number of body fields and values.

**Important:** these are derived intensity profiles, not three separately authored Bonamik simulations. The source physics model determines the underlying simulation, body layout, collision definitions and all parameters other than the bounciness increment. If the requirement is three genuinely different authored simulations, separate validated source assets are required. Do not label the current derived profiles as independent authored models.

Legacy profile labels remain accepted by the CLI so existing commands and notes continue to work. Use the profile ID or the full label shown by `physics-models` where several source models produce the same profile label.

## Character compatibility

The assignment resolver:
1. Uses an exact physics-target leaf when the model contains it.
2. Otherwise searches for a target belonging to the same `PC####` character ID, preferring the standard (`00`) outfit target.
3. If the source has no target for that character, uses its Tifa (`PC0002`) physics target, reflecting Rebirth's shared breast-physics asset.
4. Refuses the assignment if no compatible target exists.

Tifa's breast-physics target is the intentional cross-character exception: Rebirth costumes use that shared physics asset when they have no character-specific breast-physics target. Other cross-character substitutions remain prohibited; package-name similarity alone does not prove compatibility.

The candidate filter accepts models containing Tifa's shared target for any detected character rig; other models must contain targets for all detected character IDs. The final package retargeter remains authoritative: it examines every physics reference in the costume container and aborts before committing if any reference cannot be resolved.

Some costumes contain multiple detected character rigs. A candidate model must cover all detected rigs; the retarget step must successfully resolve all actual physics references. Unknown character metadata is not treated as positive compatibility proof.

This compatibility check is based on target character IDs and the game's shared Tifa breast-physics target. It is not a full skeleton-bone equivalence proof. In-game testing is still required for every character/profile family claimed as supported.

The inventory discovers bundled models, imported models, and IoStore physics models in both the active `~mods` folder and Wardrobe VII's disabled-mod folder. A `ZZ-` prefix is not reserved; only Wardrobe VII's own body-physics and generated-model output folders are excluded. This allows source models installed with common load-order prefixes to appear in the model chooser. An enabled source still has to be turned off before it can be assigned per costume.

## Assignment precedence and persistence

There are two persistence locations:

- `installed.json`: per-costume model assignment records, original backup location, namespaced model ID, targets and assignment scope.
- `physics_assignments.json`: character default preferences, schema version 1.

### Character default

Use the GUI's **Set character default…** action or:

```text
WardrobeVII.exe physics-default Tifa <model name or ID>
```

The command:
- Resolves the character to its `PC####` ID.
- Requires exactly one matching available model.
- Refuses a model that is globally enabled.
- Applies the model to current costumes for that character.
- Preserves explicit costume overrides, including assignments recorded by versions before assignment scopes were added.
- Records the selected model as the character's default even if individual costumes fail compatibility; failures are reported.
- Writes the default preference atomically using a same-directory temporary file and `os.replace`.

A saved default is a preference, not an automatic background patch. New costumes are not modified merely because they are installed. Run:

```text
WardrobeVII.exe physics-apply-defaults
```

to apply saved defaults to the current costume inventory. Explicit per-costume overrides are preserved.

Inspect saved preferences with:

```text
WardrobeVII.exe physics-defaults
```

### Per-costume override

Use:

```text
WardrobeVII.exe physics-model "<model name or ID>" <costume names>
```

or select one or more costumes and use **Physics model…** in the GUI. This records `assignment_scope=costume_override`. Character-default application will not overwrite it.

### Inherit character default

Reset one or more explicit costume overrides to the saved character default:

```text
WardrobeVII.exe physics-model inherit <costume names>
```

The GUI's **Physics model…** dialog also offers **Inherit — use the saved character default**. Each costume resolves its own character ID and saved default. If no character default exists, inheritance restores the original physics. If a saved default's source model is no longer available, the operation fails without changing the costume.

### Restore original

The command is:

```text
WardrobeVII.exe physics-model default <costume names>
```

This always restores the original physics references from the pre-assignment backup and removes the active assignment record. It does not delete the character's saved default preference. To reapply that preference later, run `physics-apply-defaults`.

Do not conflate “restore original” with “inherit character default”: restore-original deliberately returns to the original package, while a later application of the saved character default is an explicit operation.

## Namespaced assets, backups and safety

- Source model mods must be globally disabled before assignment.
- Only isolated IoStore physics-only containers are accepted by the existing cloning pipeline.
- Mixed-content or signed containers remain refused.
- The model is copied to a Wardrobe VII-owned namespace; the original mod is not edited.
- Costume `.utoc` and `.ucas` files are backed up before replacement.
- When switching profiles/models, the existing original backup is retained rather than backing up the already-patched package.
- Costume writes use the existing transactional `_replace_all` implementation in `retrofit.py`.
- Generated model containers are removed only when no manifest record still references that model ID.
- `physics-model default` uses the existing restore mechanism and preserves the backup directory.

## CLI reference

```text
WardrobeVII.exe physics-models
WardrobeVII.exe physics-import "<.utoc, folder, or .zip>"
WardrobeVII.exe physics-model "<profile label or ID>" <costume names>
WardrobeVII.exe physics-model inherit <costume names>
WardrobeVII.exe physics-model default <costume names>
WardrobeVII.exe physics-model <model> --character Tifa
WardrobeVII.exe physics-model <model> --all
WardrobeVII.exe physics-default Tifa <model>
WardrobeVII.exe physics-apply-defaults
WardrobeVII.exe physics-defaults
```

Natural, Enhanced and Advanced identify derived profile variants discovered from supported source models. They are distinct from the three bundled Heavy Bust source assets. Use the exact ID printed by `physics-models` if labels are ambiguous.

## Known limitations

- The release does not ship three independently authored cooked physics simulations for every character.
- Derived profile changes affect only positive `m_Bounciness`; they do not adjust damping, stiffness, collision radii, joint limits or skin weights.
- Profile derivation is unavailable when any target in a model cannot be parsed by the supported tagged-property parser.
- Legacy `.pak`-only models cannot be inventoried or assigned per costume.
- Profile variants are generated only from disabled source models whose BNM body data can be parsed. Other authored variants remain individually assignable by their source model names, but are not relabeled as generic intensity profiles.
- Tifa's shared breast-physics target is allowed as a fallback for other characters; other cross-character fallbacks remain prohibited. This is not a substitute for in-game validation.
- Saved character defaults are applied to existing costumes when set and can be reapplied after adding costumes. New costumes are not auto-patched on scan.
- Non-human rigs and unusual costume physics may require dedicated source assets and separate validation.

## Validation checklist

Before marking a profile stable:
- Run unit tests for profile value transformation, compatibility resolution, backup retention and package verification.
- Test exact outfit target and same-character standard target fallback.
- Verify Tifa shared-physics references resolve for other characters and unrelated cross-character references are rejected before any files are committed.
- Test a costume with more than one detected rig.
- Switch Natural → Enhanced → Advanced → original and verify the original backup is unchanged.
- Verify character-default changes leave explicit costume overrides untouched.
- Verify `physics-apply-defaults` applies to new eligible costumes and preserves overrides.
- Test idle, walk, run, crouch, stairs, combat, dodge, menu transitions, weapon assignment and summon/resource spawning.
- Check hair/cloth separation and Tifa hair interactions.
- Test body-slider extremes and unusual costume geometry.
- Record game version, costume ID, source physics mod/version, profile ID, logs and observed issues.

A successful parser/unit test is not proof of in-game stability.
