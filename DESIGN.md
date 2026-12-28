---
name: "open3DviewDoctor"
description: "Web controls for the exam library, upload form and imaging viewer."
colors:
  accent: "#1656c7"
  on-accent: "#ffffff"
  accent-soft: "#e0ecff"
  on-accent-soft: "#103f96"
  bg: "#f3f6fc"
  surface: "#ffffff"
  surface-sunken: "#e8eef7"
  text: "#132442"
  text-muted: "#51627b"
  border: "#d4deec"
  border-strong: "#7989a0"
  focus: "#0049bc"
typography:
  headline:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, \"Noto Sans\", \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "2.125rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.035em"
  title:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, \"Noto Sans\", \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "1.125rem"
    fontWeight: 650
    lineHeight: 1.2
    letterSpacing: "-0.025em"
  body:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, \"Noto Sans\", \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  action:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, \"Noto Sans\", \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "1rem"
    fontWeight: 500
    lineHeight: 1.5
  label:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, \"Noto Sans\", \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 600
    lineHeight: 1.5
  tag:
    fontFamily: "system-ui, -apple-system, \"Segoe UI\", Roboto, \"Noto Sans\", \"Helvetica Neue\", Arial, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 500
    lineHeight: 1.5
rounded:
  radius-sm: "4px"
  radius-md: "8px"
  radius-lg: "16px"
  radius-pill: "999px"
spacing:
  space-1: "0.25rem"
  space-2: "0.5rem"
  space-3: "0.75rem"
  space-4: "1rem"
  space-5: "1.5rem"
  space-6: "2rem"
  space-7: "3rem"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    rounded: "{rounded.radius-pill}"
    typography: "{typography.action}"
    padding: "0.5rem 1rem"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.radius-pill}"
    typography: "{typography.action}"
    padding: "0.5rem 1rem"
  button-tonal:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.on-accent-soft}"
    rounded: "{rounded.radius-pill}"
    padding: "0.5rem 1rem"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.radius-md}"
    typography: "{typography.body}"
    padding: "0.5rem 1rem"
  nav-current:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.on-accent-soft}"
    rounded: "{rounded.radius-pill}"
    padding: "0 0.75rem"
  tag-suggestion:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text-muted}"
    rounded: "{rounded.radius-md}"
    typography: "{typography.tag}"
    padding: "0.16rem 0.55rem"
  tag-selected:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.on-accent-soft}"
    rounded: "{rounded.radius-md}"
    typography: "{typography.tag}"
    padding: "0.16rem 0.55rem"
  card:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.radius-lg}"
    padding: "{spacing.space-6}"
---

# Design System: open3DviewDoctor

## Overview

**Creative North Star: "Translucent image planes"**

The stack of blue image planes on the sign-in and upload screens echoes the layers of a scan. Apple Liquid Glass informs the translucent navigation and viewer overlays. Material tonal fills distinguish selected items and actions on solid panels.

Personal mode gives each exam a full row. Professional mode groups exams under patient names, with aligned dates and counts. Both use the same tag editor and filters.

**Key Characteristics**

- Deep blue text on cool paper in light mode, with pale text on navy in dark mode.
- A shared panel for related rows, with thin dividers between them.
- English and Spanish labels that wrap with the controls.

## Colors

The tokens above show the light theme. Use the matching `--ui-*` variables from [design/tokens.css](design/tokens.css) for both themes. [design/tokens.json](design/tokens.json) defines the shared values.

- **Action blue** fills the main action. Pale blue marks current navigation, patient groups and selected tags. Each fill has a paired text color.
- **Slate** distinguishes secondary text and borders. Fields use the stronger border.
- **Focus** changes from deep blue to gold in dark mode.

**The Anatomy Color Rule.** Body systems determine the default anatomy colors. The [viewer](docs/guide/viewer.md) labels optional level and custom palettes. Fidelity marks carry information about the reconstruction. See the [viewer specification](docs/design.md) for the marks and rendering details.

## Typography

The local sans-serif stack serves both languages. Page headings tighten the tracking and shrink to 1.75rem on phones. Labels sit above fields. Body copy wraps at 62ch by default. Professional tables use tabular numerals and 0.875rem text.

## Layout

Navigation and the research notice frame a scrolling work area. The library spans up to 74rem. The upload panel spans up to 68rem, with files on the left and exam details on the right. At 56rem the language switch shortens to EN and ES. At 45rem and below, files come first in a single column and patient rows stack under their group headings.

From 720px the exam viewer opens the 3D canvas across the available width in simple view. Full view starts with the source images beside it. Panel buttons reveal the structure list, source images and details. Below 1100px the list and right panels take turns. Phones keep the bottom sheet. Side-by-side comparisons retain their own layout.

Completed 3D exams use an opaque, compact header. The exam title opens metadata and history. Review opens warnings and AI controls. Keep the review state, version choice, visible fidelity marks and research notice readable with the panels closed.

## Elevation & Depth

The top bar and study tabs combine a 78% surface tint with 22px blur. Floating viewer controls use 82% tint and 18px blur. Both become opaque with increased contrast or reduced transparency. A soft shadow separates the library and upload panels from the background.

## Shapes

Pill buttons and status indicators contrast with rectangular tags and fields. Larger corners group lists, dialogs and upload panels. Gallery images use the smallest radius.

## Components

- **Navigation** pairs icons with labels. A raised segment marks the active language.
- **Actions** use a solid primary button, a tinted file picker and an outlined secondary button. Disabled buttons use muted text on a recessed surface. Keyboard focus has a 3px outline with a 2px offset.
- **File selection** changes the dashed drop target to a solid blue outline when files hover or are selected.
- **Tags** start as outlined suggestions with a plus. Selected tags gain a blue tint and a remove control in the editor. Search recognizes both “Follow-up” and “Seguimiento” for the same preset.
- **Targets** default to 44px. Tag buttons and compact exam and clinician viewer controls can shrink to 32px and return to 44px on coarse pointers. Reduced motion disables the file and tag animations.

## Do's and Don'ts

- Do keep the short research notice and its link visible on phones.
- Do keep the upload restriction beside the confirmation checkbox.
- Do preserve the shape and label of each fidelity mark.
- Don't use an anatomy color to indicate exam status.
- Don't translate custom tags when the language changes.
