# Wardrobe VII 1.6.7 – body-physics tuning notes

This tuning profile controls the **mesh skin-weight distribution** used for newly added or explicitly replaced chest, hips, thigh and belly chains.

## Tuning in this build

- Chest influence is reduced to 0.36 maximum, with a smooth 5–17 unit falloff. This substantially reduces how much breast mesh follows a newly added chain; it does not change the underlying Bonamik spring/damping constants.
- Buttock influence is reduced to 0.44 maximum and given a wider 4–24 unit falloff. It fades out over the lower glute fold while thigh influence overlaps upward across a broad transition band.
- Thigh influence is limited to 0.52 maximum with a wider 4–20 unit falloff and smooth lateral/radial boundaries, blending the upper thigh into the buttock region.
- Belly influence is reduced to 0.32 maximum and its front/vertical boundaries are blended.
- The total influence assigned to Wardrobe VII chains is capped at 0.76 per vertex. In add-only mode, existing skin weights are proportionally retained; replacement removes old weights from selected chains, renormalizes the remaining rig influences, then applies this profile.
- Chest placement fallback is constrained to an 8-unit offset instead of 10.
- When a mesh has a named skin/body section, region landmarks come from that section rather than costume geometry; clothes remain eligible for blended weights.
- Head, arm and hair-bone influence fades out continuously, and hair/head material sections are excluded case-insensitively.
- Small positive falloff weights are retained through blending and left to the mesh's byte-weight quantization, avoiding the previous 0.02 hard cutoff.

By default, meshes that already contain physics chains are left unchanged. The Costumes page also offers explicit overwrite scopes; they update the installed mesh in place while preserving the original backup. Lower skin influence reduces visible motion but does not make the underlying simulation heavier or more damped.

## Important limitations

1. Overwrite modes recalculate selected mesh-chain transforms and skin weights. They do not rewrite cooked Bonamik body settings; native collision bodies, damping, stiffness and joint limits remain unchanged.
2. The bundled `.pak/.ucas/.utoc` physics payload contains cooked game assets. The source repository does not include the editable original Bonamik source trees or verified collision-body definitions. This release therefore does not invent or inject collision bodies, and does not claim to eliminate all clipping.
3. Breast/belly motion energy and true collision response are controlled by the cooked Bonamik asset, not just skin weights. Without the matching editable source asset and in-game validation, changing damping, stiffness, collision radii or joint limits would be guesswork and could destabilize all supported characters.
4. No guarantee of zero clipping is possible across all costumes, body-slider presets, animation poses and characters. Costumes with unusual geometry still require per-costume testing and potentially custom collision support.

## Safe testing procedure

1. Keep the original mod and Wardrobe VII backups.
2. Test one costume and one character first; do not bulk-retrofit the entire library immediately.
3. Test idle, walk, run, crouch, stairs, combat, dodge and extreme body-slider values.
4. Check for weight spill into neighbouring sections and for intersections with the base body.
5. If a costume deforms badly, restore its original backup and report the conversion/retrofit log plus the affected mesh.

This is a source-level tuning release. GitHub Actions must build the Windows executable, and live FFVII Rebirth testing is still required.
