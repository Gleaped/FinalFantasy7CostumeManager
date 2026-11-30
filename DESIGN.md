---
name: Wardrobe VII
description: A Windows costume-mod manager with a Rebirth-inspired field-console interface.
colors:
  background: "#0b111b"
  sidebar: "#0a1421"
  surface: "#111d2b"
  surface-raised: "#172638"
  border: "#2a3d52"
  text: "#edf4fa"
  text-muted: "#b3c3d2"
  text-subtle: "#8298ad"
  primary: "#55c8ed"
  primary-highlight: "#8be0f7"
  primary-deep: "#1c536b"
  primary-text: "#071b26"
  warning: "#f1bd62"
  error: "#f27c78"
  success: "#61d5b8"
  info: "#91c5f5"
  danger-surface: "#3b2228"
  danger-text: "#ffd0ca"
typography:
  display:
    fontFamily: "Segoe UI Semibold, Segoe UI, sans-serif"
    fontSize: "22pt"
    fontWeight: 600
  body:
    fontFamily: "Segoe UI, sans-serif"
    fontSize: "10pt"
    fontWeight: 400
  label:
    fontFamily: "Segoe UI Semibold, Segoe UI, sans-serif"
    fontSize: "10pt"
    fontWeight: 600
  small:
    fontFamily: "Segoe UI, sans-serif"
    fontSize: "9pt"
    fontWeight: 400
  mono:
    fontFamily: "Cascadia Mono, Consolas, monospace"
    fontSize: "9pt"
    fontWeight: 400
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.primary-text}"
    typography: "{typography.label}"
    padding: "8px 16px"
  button-secondary:
    backgroundColor: "{colors.surface-raised}"
    textColor: "{colors.text}"
    typography: "{typography.label}"
    padding: "8px 16px"
  button-danger:
    backgroundColor: "{colors.danger-surface}"
    textColor: "{colors.danger-text}"
    typography: "{typography.label}"
    padding: "8px 16px"
  input:
    backgroundColor: "{colors.surface-raised}"
    textColor: "{colors.text}"
    typography: "{typography.body}"
    padding: "6px 8px"
---

# Design System: Wardrobe VII

## Overview

**Creative North Star: "The Field Console"**

Wardrobe VII is an operations tool first: its interface should make costume state, available actions, and recovery options easy to scan. The visual direction draws on FINAL FANTASY VII REBIRTH's cool steel-and-cyan atmosphere through deep blue-black surfaces, crisp dividers, and precise cyan focus, while keeping the result restrained and professional rather than decorative.

The interface favors compact, clearly grouped controls over promotional imagery. Persistent navigation, status feedback, and activity logs support longer mod-management sessions; clear hierarchy keeps search, filters, add/remove actions, and backup information close to the work they affect.

**Key Characteristics:**
- Cool, layered blue-black surfaces with a measured cyan accent.
- Compact desktop-first layouts, precise alignment, and readable status.
- Square-edged controls and functional density without ornamental game art.

## Colors

The palette pairs a cyan operational accent with cool neutral surfaces and distinct semantic status colors.

### Primary
- **Signal Cyan** (`#55c8ed`): Primary actions, active navigation indicators, progress, and focus states.
- **Ice Highlight** (`#8be0f7`): High-emphasis status text and active accent detail.
- **Deep Cyan** (`#1c536b`): Selected table rows and subdued selected states.

### Secondary
- **Amber Alert** (`#f1bd62`): Warnings and attention states.
- **Recovery Teal** (`#61d5b8`): Successful or ready status.
- **Cool Information Blue** (`#91c5f5`): Informational links and guidance.
- **Soft Coral** (`#f27c78`): Errors requiring attention.

### Neutral
- **Night Canvas** (`#0b111b`): Main application background.
- **Blue-Black Sidebar** (`#0a1421`): Persistent navigation and app identity.
- **Deep Steel Surface** (`#111d2b`): Cards, tables, and grouped content.
- **Raised Steel** (`#172638`): Inputs, headers, secondary buttons, and inset controls.
- **Steel Divider** (`#2a3d52`): Borders and separation between work areas.
- **Near-White Text** (`#edf4fa`): Primary labels and content.
- **Mist Text** (`#b3c3d2`): Supporting copy and secondary labels.
- **Slate Text** (`#8298ad`): De-emphasized and disabled content.
- **Dark Cyan Ink** (`#071b26`): Text on primary cyan controls.
- **Danger Surface** (`#3b2228`): Destructive actions, paired with **Pale Coral** (`#ffd0ca`).

**The Signal Rule.** Reserve bright cyan for primary actions, focus, selection, and important status. Keep large surfaces neutral and dark.

## Typography

**Display Font:** Segoe UI Semibold (with Segoe UI fallback); **Body Font:** Segoe UI; **Label/Mono Font:** Segoe UI Semibold for labels and Cascadia Mono (with Consolas fallback) for logs and technical text.

**Character:** A familiar Windows-native sans keeps dense operational screens approachable. Semibold labels establish hierarchy; monospaced activity output separates diagnostic detail from interface copy.

### Hierarchy
- **Display** (semibold, 22pt): Page titles.
- **Headline** (semibold, 15pt): Product identity in the sidebar.
- **Title** (semibold, 11pt): Card and section titles.
- **Body** (regular, 10pt): Default controls and readable interface copy.
- **Label** (semibold, 10pt): Buttons, navigation, and emphasized field labels.
- **Small / Mono** (regular, 9pt): Supporting text, status details, and activity logs.

**The Plain-Language Rule.** Keep interface labels short and familiar; use monospaced type for diagnostic output, not ordinary controls.

## Layout

The application is a desktop workbench with a fixed 220px sidebar and a flexible main workspace. The initial window is 1320×900, with a supported minimum of 1080×820. Main page content uses 32px horizontal inset; cards and controls use tighter internal padding to preserve useful table area.

Group navigation into Wardrobe, Conversion, and Tools. Put page titles and a short explanation first, then the filters and primary work area. Keep related add/remove actions adjacent, with secondary actions on their own row where needed. Search and filters sit together with clear/reset and result-count feedback; installed search is debounced and filters preloaded metadata instead of rescanning disk for each keystroke.

Let the workspace expand with the window. Wrap explanatory copy and backup paths to the available width, keep horizontal scrolling available for wide tables, and reflow action controls at the minimum supported size rather than clipping them. The Installed page places total backup-folder size and its refresh/open controls above the installed-items table.

## Elevation & Depth

The interface is flat by default and uses no shadows. Depth comes from tonal steps between the canvas, sidebar, content surfaces, and raised controls; thin steel dividers define card edges and table boundaries. Use the darker selected-row tone and cyan accents for state rather than elevation.

**The Tonal-Only Rule.** Do not add drop shadows to cards or controls; use the existing surface and border contrast to establish hierarchy.

## Shapes

Use square-edged, compact geometry throughout. Cards have crisp one-pixel divider edges; inputs, buttons, tables, and navigation remain rectangular. Keep borders quiet against the dark surfaces, with cyan reserved for active or focused states.

## Components

### Buttons
- **Shape:** Rectangular, with no rounded corners.
- **Primary:** Signal Cyan with Dark Cyan Ink text; 16px horizontal and 8px vertical padding.
- **Secondary:** Raised Steel with Near-White Text; use for supporting actions.
- **Destructive:** Dark Danger Surface with Pale Coral text; reserve for actions such as uninstall.
- **Hover / Focus:** Brighten the existing surface or accent; use cyan for keyboard focus and avoid heavy effects.
- Keep actions that add or remove items next to one another; place less frequent actions in a separate row when space is constrained.

### Cards / Containers
- **Corner Style:** Square.
- **Background:** Deep Steel Surface, or the main canvas for unfilled page regions.
- **Shadow Strategy:** None; see Elevation & Depth.
- **Border:** One-pixel Steel Divider.
- **Internal Padding:** 18px × 12px for standard cards; use tighter padding for compact utility panels.

### Inputs / Fields
- **Style:** Raised Steel background, Near-White Text, and a quiet Steel Divider border; rectangular.
- **Focus:** Signal Cyan border and focus indicator.
- **Disabled:** Slate Text and subdued controls; do not make available values ambiguous.

### Tables
- Use Deep Steel Surface rows with Raised Steel headings and 34px standard row height.
- Show selection with Deep Cyan and Near-White Text; retain horizontal and vertical scrolling for wide or long lists.
- Keep column headings and row values aligned for quick scanning.

### Navigation
- Keep the Blue-Black Sidebar persistent and group its links under compact uppercase section labels.
- Use readable sentence-case page names. Mark the active destination with a cyan left rule and a slightly raised row surface.
- Preserve the fixed desktop navigation and let the content area, not the sidebar, absorb available width.

### Installed Filters and Backup Summary
- Keep game, enabled state, and Wardrobe activity filters distinct; activity categories include Standard install, Converted, Updated to 1.005, and Physics applied.
- Show the activity categories in the Installed table and make them available from the table's right-click filter submenu.
- Keep search fields beside their related filters and expose a clear-filters action and visible result count.
- Refresh installed-item metadata separately from typing so filtering stays responsive.
- The Installed row context menu repeats common row actions: Open folder, Turn off / on, and Uninstall.
- Show the backup folder's total size, its configured path, and explicit refresh/open-folder actions together.

## Do's and Don'ts

### Do:
- **Do** use the palette values in the frontmatter as the source of truth.
- **Do** keep high-value controls, selection state, and focus clear against dark surfaces.
- **Do** keep the recovery path visible wherever installed content and backups are managed.
- **Do** preserve concise labels, result counts, and clear filter states.
- **Do** keep conversion, cache, setup, and help pages within the same surface, typography, and control system.

### Don't:
- **Don't** use official FINAL FANTASY VII artwork, logos, or imply Square Enix affiliation or endorsement.
- **Don't** introduce bright decorative colors, ornamental motifs, or gradients that compete with operational status.
- **Don't** use rounded-card or floating-shadow styles inconsistent with the existing rectangular Tkinter controls.
- **Don't** hide recovery-related actions or separate adding and removing installed mods into distant areas.
