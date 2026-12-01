# Changelog

## 1.6.12 – Managed physics model library

- Bundle the three creator-authored Heavy Bust physics variants for assignment to costumes across all characters.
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
