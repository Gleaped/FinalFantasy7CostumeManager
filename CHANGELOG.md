# Changelog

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
