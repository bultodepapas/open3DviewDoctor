# Design

How the product looks and behaves: who it serves, what each screen holds, how trust is shown, and what must never appear.

This is a specification, not a description of what is built. Values live in [`design/tokens.json`](../design/tokens.json) and are named here, not repeated. How to use the files: [design/README.md](../design/README.md). What tiers and states mean: [accuracy-and-verification.md](accuracy-and-verification.md). Why some features stay out: [risks-and-compliance.md](risks-and-compliance.md).

## Principles

1. **The images are the authority.** Every surface leads to its outline on the source images in one action.
2. **Trust is one look away, and what was not measured never looks measured.** The state of every structure is in the list, in a count over the 3D view, and on the model itself when "Fidelity marks" is on. A part modelled by the AI and an illustration are visibly different on the model at all times.
3. **Colour means body system and nothing else.** Never the side, the tier, the state or a value.
4. **Say what is not there.** Structures that are not shown, and things not assessed, have a place on the screen.
5. **A good picture, not a photograph.** Light, soft shade and a finish per tissue show the form. No texture, pores, blood or other detail that no image showed. Realism is opt-in and only for rendered images.
6. **Nothing depends on the network, a language model or Blender.**

## Two audiences

| | Patient | Clinician |
| --- | --- | --- |
| Situation | Has images they cannot read. Often on a phone, possibly worried | Has a few minutes with a patient. Often on a laptop, possibly projected |
| First question | "What am I looking at, and is this me?" | "Which scan is this, what was built, and can I rely on it?" |
| In the first 10 seconds sees | One body region with few structures; the words "Measured from your scan" or the tier that applies; that this is not a diagnosis; one button to begin | 3D and slices side by side; modality and voxel size; how many structures are in each state; the notice |
| Must not have to | Learn a tool, read a number, know a plane's name | Hunt for the reason behind a mark |
| Main risk | Reading a clean model as "I am fine", or a rough or cut part as disease | Using the model where the images are needed |

A mode is a way of presenting, not a permission. Both show the same model, states and notice. Switching keeps the selection, the hidden structures and the language.

## Information architecture

```
Studies (list)
└─ Study
   ├─ Building            progress, stage by stage
   ├─ Refusal             the reason, and the 2D images
   └─ Model
      ├─ Patient view     guided tour → free look → structure detail → where this came from
      ├─ Clinician view   structure tree · 3D · slices · structure detail
      └─ About this model source, limits, not assessed, not shown, tools, full notice
```

The study list and the building screen need the server. The first viewer opens one finished run folder ([decision 22](decisions.md)).

## The two views

### Patient view

**Opens with** the model of one region, at most six structures at full strength, and step 1 of the tour. The rest is drawn at `scene.context_opacity`.

**The tour** has four to six steps. Every step has Back, Next and Leave; nothing advances or turns by itself.

| Step | Shows | Text comes from |
| --- | --- | --- |
| 1. This is your scan | The whole model from the front, with side letters | `summary` in the explanation |
| 2–4. One structure each | That structure selected, the rest faded | `structure` in the explanation |
| 5. Where this came from | The image with the outline of the last structure | Fixed text, in [New wording](#new-wording-that-needs-clinical-and-legal-review) |
| 6. What this does not tell you | The model, and the list of what was not assessed | `not_assessed` in the explanation |

Structures for steps 2–4 are chosen by a fixed rule, never by a language model: leave out what is not shown; prefer "consistent" over "check with care", then whole over partial, then larger volume; take at most one per body system, and fill up from the next largest if there are too few. With one or two structures the tour has four or five steps. The choice says nothing about importance, and the text must not suggest that it does.

**Names** are the everyday ones (`name_en`, `name_es`). **Numbers** are hidden. "Show measurements" in the detail panel reveals them for that structure, with method and uncertainty.

**"Where this came from"** is one tap from any selected structure: the image through its middle, with its outline.

### Clinician view

| Area | Content |
| --- | --- |
| Structure tree | Body system → structure. Show/hide per system and per structure, search in both languages and by clinical name, marks for tier, state and partial. A last group, "Not shown", lists every structure that failed, with the reason |
| 3D | The model, side letters, a direction marker, preset directions, fit |
| Slices | Axial, coronal, sagittal, or one enlarged. Window and level by drag and by slider, with presets for CT. Side letters on every plane |
| Detail | For the selection: names and code, tier, state, reasons, measurements, gate results, model and version |

**Measurements** always carry three things: the value, the method, and the uncertainty or limit. A value without all three is not shown.

| Case | Shown |
| --- | --- |
| Tier A | Volume, "voxel count × voxel volume, from the label map". Rounded to what the voxel size supports |
| Tier B | The same, with ± one slice interval along the slice axis for distances |
| Partial | "Volume within the scan". No total volume and no length |
| Scale not confirmed | None. "Not to scale" |
| Tiers C and D | None |

There is no reference range beside a value, no "expected" value, and no mark on a value that is large or small.

**Gate results** are a table: gate, result, what was recorded. "Not run" is listed like any other result. It is never blank and never counted as passed.

## Linked views

One selection is shared by the tree, the 3D view, the slices and the detail panel. Zero or one structure is selected.

| Action | In 3D | On the slices | In the tree and the panel |
| --- | --- | --- | --- |
| **Hover** (mouse only) | The structure lighter, its name and, unless consistent, its state | Thin outline of the same structure if it is on the visible slice | Row highlighted. The panel does not change |
| **Select in 3D** | Outline (`scene.selection`); others fade | Slices move to the point that was hit. `slice.outline_selected` and a light fill | Row scrolls into view; panel opens |
| **Select on a slice** | Same outline. The camera turns only if the structure is hidden behind others | Crosshair at that point | Same |
| **Select in the tree** | Same; the camera frames the structure if it is off screen | Slices move to a voxel inside the structure, the one nearest its middle | Same |
| **Select again, press Escape, or tap empty space** | Selection cleared, others return | Outlines return to normal width | Panel shows "About this model" |
| **Hide** | Not drawn, not selectable | Outline hidden too | Row stays, marked hidden. A selected structure is deselected |
| **Isolate** | Only this one is drawn | Only its outline | Rows of the others marked hidden. The same button undoes it |
| **Reset** | Everything as when the study was opened: visibility, opacity, camera | Slices and window as at the start | Selection cleared |

Rules:

- A structure behind a faded one can be picked: faded structures are ignored by the pointer while something is selected, unless nothing else is hit.
- A click where slices show no structure moves the crosshair and clears the selection. It does not pick the nearest structure.
- When several structures are hidden, the button "Show all" says how many.
- The outline on the slices is the outline of the **final mesh**, not only of the mask. That is what gate 7 asks a person to check.
- Camera moves last `ui.motion.camera`, or nothing with reduced motion. The model never rotates by itself.
- The link works in patient millimetres. If the slices cannot be placed, the views are shown unlinked and the screen says so.

## How trust is shown

*Changed on 2026-12-27.* The marks used to be on the model at all times. With most structures of a thick-slice study "to be checked", dashes and stripes covered everything, the model looked broken, and the mark told nobody anything. Now:

| | Always | With "Fidelity marks" on |
| --- | --- | --- |
| State | Icon and phrase in the list and the panel; a count over the 3D view, such as "Check with care: 5 of 8"; the phrase beside the pointer | Dashed line around each structure to be checked, in 3D and on the images |
| Tier A, B | Icon and phrase | A thin line at each source slice (B) |
| Partial | Icon and phrase; the cut face a little paler and flatter | The cut face hatched |
| **Tier C, or modelled by the AI** | **See-through with slanted lines, and a line of words over the 3D view** | The same |
| **Inferred** (a part inside the scan that no image confirms) | **No surface, only grey dots, and a line of words** | The same |
| **Tier D** | **Grey, see-through, crossed lines, and a line of words** | The same |

Every mark that is on has its words over the 3D view. A saved picture carries those words and the notice. The switch is off when a study is opened and is not remembered.

Three independent channels, so that any combination stays readable. The table below says what the marks are:

| Channel | Carries | In 3D | In the interface |
| --- | --- | --- | --- |
| Surface | Tier | Shading and pattern | Icon and the approved phrase |
| Silhouette | State | Dashed or no extra line | Icon, phrase, and the border of the chip |
| Cut face | Partial | Flat, unlit, hatched, with a firm edge | Icon and phrase |

| | 3D | Icon | Label |
| --- | --- | --- | --- |
| **Tier A** | Lit, solid, no pattern | Full disc | Measured from your scan |
| **Tier B** | Lit, with a thin line at each source slice: on a line is measured, between lines is filled in | Disc with level lines | Measured, with gaps filled in |
| **Tier C** | Paler, see-through where it faces the viewer and firm at its edge, diagonal hatch. Always on | Disc with slanted lines | Estimated from flat images |
| **Tier D** | Flat grey, unlit, 35 % opaque, cross hatch. Always on | Broken circle with a cross | Illustration, not your anatomy |
| **Inferred** | Grey dots without light, almost nothing between them, firmer at the edge. Always on. Tokens `inferred` and `pattern.dots` | Circle of dots | Inferred by the AI |
| **Consistent** | Nothing added | Dot inside a ring | Consistent with the images |
| **Check with care** | Dashed outline, 8 on, 5 off | Magnifier: look at the images | Check with care |
| **Not reliable** | Not drawn | Eye with a stroke through it | Not reliable, not shown |
| **Partial** | Hatched flat face where the images end | Disc cut by a line | Continues beyond the scan |

Tier and state labels come from `phrases.json`. The label for partial is new wording.

- **No traffic lights.** Green, amber and red would read as a verdict on the body. The marks take the text colour. A test keeps red out of the interface colours.
- **No tick for "consistent".** A tick reads as "healthy".
- **The reason is next to the mark.** "Check with care" never appears in the detail panel without its reason.
- **Tier B without slice positions** falls back to dots, because lines in the wrong place would claim measured slices.
- **Partial is not an error.** The flat face says that the images end there, not the body.
- **Not shown is listed.** No ghost, no empty outline in 3D, because a drawn hint would be a shape nobody verified.

**Tier D** has more rules, because it is not the person's anatomy:

1. It is off until someone turns it on, lives in its own layer, and is never in the same file as patient structures.
2. It uses one grey, never an anatomical colour.
3. The words of `tier.D`, in the current language, are part of every picture that shows it, and stand once: as a line of the caption with the sign of the pattern and a count ("XXX Illustration, not your anatomy: 1"). In a rendered picture each part also has the word "illustration" beside the model, at the end of a thin line, in the grey of its pattern. In the viewer the word stands beside the pointer, and a saved picture has the caption. Nothing is written across the model or the background. If a picture shows illustrations alone, a line at the top says so.
   *Changed on 2026-12-27:* the words used to be tiled across the whole picture. They covered the measured anatomy and the level names, and one illustrated part made the picture look as if nothing in it were the person's own. What tells the kinds apart is the surface and the counted caption.
4. It cannot be measured, and cannot be selected as if it were the person's structure. The panel then shows only the tier phrase and the source of the illustration.

**Inferred** parts carry tier D and `decision: "inferred"`. They stand inside the scan, where this person has something that the images do not show well enough. So they differ from an illustration: they are on when the AI version is opened, have the word "inferred" beside them in a rendered picture, and the switch above the model takes them away ("Measured model", "With modelled", "With inferred"). The detail panel says what the part rests on. Single points of a surface that nothing in the images speaks for (`_EVIDENCE` 2) have the same dots. A viewer or a template that does not know the word shows the part as an illustration, or refuses it; never as measured.

## Anatomical colours

The colours are defined in `anatomy` of `design/tokens.json`, and the viewer reads them there, not from the GLB. Twelve body systems, one hue family each: bone ivory, cartilage and discs bluish white, muscle red-brown, arteries red, veins blue, heart plum, lungs and airways dusty rose, digestive ochre to brown, kidneys and bladder green, glands and spleen lavender, brain and spinal cord yellow, other grey. See [`design/palette.svg`](../design/palette.svg).

- Neighbours in a series alternate between two lightness steps: C1 light, C2 darker, C3 light. Ribs use two warmer steps, so that a rib differs from the vertebra it meets.
- Left and right share a colour. The side is told by letters, names and position.
- The pulmonary veins are in the vein family, by name. Many atlases colour them red because of the blood they carry. **A clinician should confirm this choice.**
- A vessel that a future model reports, and whose name says neither artery nor vein, is grey.

Computed on 2026-12-27, after discs became whiter and muscles redder, for the values in `design/tokens.json` with `trasluz.design.colour`: CIEDE2000, and the simulation of Machado and others (2009) at full severity. This is a calculation, not a test with people.

| Vision | Smallest distance between two system colours | Smallest between any two structures of different systems |
| --- | --- | --- |
| Normal | 11.5 (muscle, artery) | 10.5 |
| Protanopia | 12.2 (muscle, artery) | 9.5 |
| Deuteranopia | 10.5 (muscle, artery) | 9.3 |
| Tritanopia | 11.0 (respiratory, digestive) | 9.3 |

The smallest distance between neighbours inside a system, over all four, is 4.5 (gluteus medius and minimus, tritanopia). About 1 is just noticeable side by side. Shading in 3D reduces these differences, so names and outlines, not colour, identify a structure.

Ivory on the light background cannot reach 3:1 by itself. The viewer shades towards the silhouette and darkens the background away from the middle; it draws no edge line. A renderer without that light uses `scene.edge`.

Kidneys and bladder are green, which no atlas does. The hue keeps them apart from muscle, liver and arteries for people with a colour vision deficiency. **Open: whether that is worth how it looks.**

## The 3D picture

| Part | What it does | Where |
| --- | --- | --- |
| Finish | Roughness per body system: bone dull, vessels and organs a little moist. It carries no information | `scene.finish` |
| Light | Key, fill and rim lamp and a studio of soft panels, all fixed to the camera | `scene.light` |
| Soft shade | Darkening within `radius_mm` of where surfaces come close | `scene.occlusion` |
| Softened light | Light follows the shape over about `soften_mm`, so that the steps between voxels do not cover it with ripples. **Only the light: points, silhouette, cut lines and outlines on the images are those of the mesh.** Off with "Fidelity marks" | `scene.shading` |
| Faded structures | Clear in the middle, visible at the edge. The selected one is drawn over them | `scene.context_opacity` |
| Selection | The structure gives light in its own colour, at its edge and a little around it. The light swells once, in `pulse_ms`, and then stays; with reduced motion it is there at once. One line around the silhouette, in the accent colour of the theme | `scene.focus`, `scene.selection` |
| Around the selection | What touches it stays readable, with less colour and light. What stands in front of it opens, with a soft edge | `scene.focus.near`, `scene.focus.open` |
| Under the pointer | The structure is lighter, most at its edge | `web/js/surface.js` |
| Glass | A switch, off at opening. Every structure is clear where it faces the viewer and firm at its edge; the brain and the cord stay solid. What is not measured keeps its lines and dots | `look.finish.glass`, `look.finish.membrane` |
| Cut | A switch, off at opening. The model is cut where an image of the scan stands, the half towards the viewer is left out, and the image stands on the cut: whole on the cut faces, `around` as strong beside them. It is always one image as it is, never a mixture of two, and a slider goes from image to image together with the image panel. **Only what was measured has the image on its cut face**: on a shape by the AI it would look like a confirmation | `scene.cut`, `web/js/slices.js` |
| Background | Neutral, light or dark with the page, darker at the corners. No floor and no cast shadow | `scene.background`, `scene.background_edge` |
| First view | From the front, 38° towards the patient's left and 12° from above, the model as large as fits | `web/js/scene.js` |
| The spine first | In an exam of the spine: vertebrae, discs, sacrum, canal and cord in full, everything else faint. See below | `scene.context_opacity`, `src/trasluz/serve/focus.py` |

On a slow device the picture has fewer pixels while the model turns, and all of them when it rests.

**The spine first.** In an exam of the spine the muscles and the pieces of vessels, bowel and hip at the edge of the scan hide what the exam is about. The viewer therefore opens with the spine in full and the rest faint, and the pictures do the same. Rules decide, from the run's own records: the exam is one of the spine if the coded body part of the primary series says so, or, where none is stated, if the model for single vertebrae was used. Everything that is not the spine is faint, and so is a vertebra or disc that the edge of the scan cuts and that has less than half the middle volume of its kind in the exam.

This is a choice of display. Nothing leaves the model, the list, the report or the counts. It is never silent: the line "Showing the spine; other structures are faint" stands in the picture with the switch beside it, a faint structure says so in the list, and its box turns it on alone. A structure that is chosen is never faint. In a still picture the words under it say "What is around the spine is faint" or, where parts are cut or moved apart, "What is around the spine is left out"; the order takes `spine_first: false` to draw the look as in any other exam.

On the images each outline has the colour of its structure, raised to `slice.outline_lightness`, because a dark red line is lost on black.

## Looks

A look is a named way to draw a still picture: light, material, and what is seen through. The looks are presets under `look` in `design/tokens.json`. The template `look` in [`studio/`](../studio/README.md) draws them. The three older templates look as before.

| Look | `look` | What it is | For |
| --- | --- | --- | --- |
| Atlas | `atlas` | Warm solid bone, discs like gel, the canal as a clear wall with the cord giving light inside, muscles and vessels as a trace | The first picture |
| Cutaway | `cutaway` | The near half is taken away. On the cut is the scan's own image, and around the model the image goes on, dimmed | Showing where the model comes from |
| Lantern | `lantern` | The chosen structures give light, what touches them is quiet, the rest is a veil. Needs `focus` | One structure |
| Crystal | `crystal` | Bone as glass around a solid cord | What lies inside |
| See-through | `through` | Brighter where more of a structure lies behind each other | The whole at once |
| Moved apart | `apart` | Vertebrae and discs lifted away from each other | Surfaces that hide each other |
| Levels | `levels` | One hue for each region of the spine, two steps of lightness in turn | Counting and naming |
| Layers | `layers` | The model side by side, each time with less in front | Explaining how it is built up |
| Clay | `clay` | Almost one colour, hollows and ridges brought out | Shape, and two versions beside each other |

Rules that hold in every look:

1. **No look says how sure one is.** Measured surfaces (tiers A and B) take the material of the look. Modelled, inferred and illustrated ones never do: they have the see-through lines, the dots and the crossed lines of [How trust is shown](#how-trust-is-shown), the same in every look. A preset cannot name a tier; a test holds that.
2. **The picture says it in words**: how many structures have which tier, how many are to be checked, which are cut by the edge of the scan.
3. **No look changes a surface.** Every template compares the points after import and again after the last render. `apart` moves whole structures; the record holds by how much, and the picture says "Moved apart". Softened light changes only the light and is off with `marks: drawn`.
4. **Nothing is bent.** Glass here has no refraction: a refracting canal would show the cord where it is not.
5. **An image on a cut is one image**, the nearest, never a mixture of two. On what is not measured there is no image.
6. **No alarm.** Glow is in the structure's own colour. No red among the colours of looks and levels, no blinking.
7. **Colour means the body system**, as in [Anatomical colours](#anatomical-colours). The one exception is `levels`, and its picture says so.

Letters, scale bar and notice are as in the other templates. The names beside the column are levels ("L3"), and the full name for what was chosen.

**No dots at the rim of a disc.** The surface of a disc and that of its vertebra are made each on its own, so a slit narrower than a voxel stays between them in places, and from the side it is a row of black and bright dots. A slit of up to `look.slit.wide_mm` between a disc and a vertebra is drawn as what is beside it. No point moves, wider gaps stay open, and the record of the picture says how many pixels were filled. The template `still` is kept as it was and still shows the dots.

**A close view** (`close`) frames the chosen structures, and what lies around them fades towards the words. The colour key then stands beside the scale bar, not on the model.

### Two models beside each other

The template `compare` draws the first model, the second, and the second once more by its distance from the first, all in `clay` and from the same side. It is how a person walks through the [history](app.md#the-history-of-a-study-and-remarks) of a study.

- **One hue, from pale to deep** (`compare` in `design/tokens.json`). More is farther. No red, no green, no second hue: nothing here is a fault, and the picture says "Neither one is the truth: this says by how much they differ."
- **The numbers come from the two files**, worked out by the program that draws: the end of the scale, and how far 95 % and all of the surface lie.
- **What has no counterpart** has a colour of its own and is counted. Where the two models name their parts differently, the words say how many were compared with the nearest of their kind.
- **Each model carries its own marks and counts** of measured, modelled, inferred and illustrated, under its own column.

## The notice

Always visible, in both modes, on every screen that shows a model or an image. It cannot be closed. It is part of the layout and covers nothing.

> For information only. Not for diagnostic use.
>
> Solo informativo. No apto para uso diagnóstico.

It opens the full notice in [risks-and-compliance.md](risks-and-compliance.md). The full notice is also shown once, before the first model a person opens on a device, and is included with every export.

## Empty, loading, error and refusal

| Situation | The screen says | And offers |
| --- | --- | --- |
| No study yet | What can be opened: a folder, a ZIP, NIfTI files | Open a study |
| Building | The current stage by name, and the stages done. No percentage and no time, unless measured on this machine | Leave; it goes on |
| Loading the model | What is loading, with bytes received and total. The list and the texts are usable first | — |
| Part failed to load | Which part, and that the rest works | Try again |
| No WebGL 2 | That this browser cannot draw the 3D model | The list and the texts, and the images if they can be drawn without it |
| Nothing selected | "About this model": summary, limits, not assessed | — |
| Search finds nothing | That no structure *in this model* has that name. Never that the body lacks it | Clear the search |
| File does not match its hash | That the file changed after it was made and is not shown | The parts that do match |
| Left and right could not be confirmed | A lasting message above the views. The letters carry a question mark | The reason |
| **Refusal** | That this study cannot support a 3D model, and why | The 2D images |

A refusal is a correct result, so it is not styled as an error: no warning icon, no apology. The reason is that of triage or of the gate that stopped, in the person's language. If only a technical reason in English exists, it is shown under "Technical record", marked as English.

If the *images themselves* failed the geometry gate, they are shown without a scale or measurements, and the screen says so.

## Layout

| Width | Patient | Clinician |
| --- | --- | --- |
| ≥ 1024 px | 3D and text side by side | Tree, 3D, slices, detail |
| 640–1023 px | 3D above text | 3D and slices; tree and detail as side panels |
| < 640 px | 3D with a bottom sheet | One view at a time (3D, images, list), with a bottom sheet |

### Phone

Phones are a first-class target, held upright in one hand.

- At most 400,000 visible triangles and 8 MB for the first download.
- **Bottom sheet**, three heights (`ui.sheet`): peek shows the selected name and its state; half shows the text; full shows the list or the detail. The model stays visible at peek and half. Buttons do the same as dragging.
- Main actions sit in the lower half of the screen. Nothing needed sits only at the top.
- Targets are at least 44 × 44 px with 8 px between them.
- One finger turns, two fingers move and zoom, a tap selects. The page scrolls when the drag starts on the sheet. No action needs a long press or a double tap.
- No hover: the name appears on tap.
- Turning the phone sideways puts the sheet at the side and keeps the selection.

## Wireframes

Every name, mark and value in these drawings is invented to show the layout. None comes from a study.

### Desktop, clinician

```
+--------------------------------------------------------------------------------------+
| 3D model and images   <modality, voxel size>         [Simple|Full]  [EN|ES]  [theme] |
+------------------+-----------------------------+----------------------+--------------+
| Structures       | R                         L | Axial          R   L | Structure A  |
| [Search by name] |                             |   ( outline )        | * Measured   |
| v System 1       |       .-"""-.               |                      |   from your  |
|  [x] Struct. A *o|      ( model )              +----------------------+   scan       |
|  [x] Struct. B *o|       '-...-'               | Coronal        R   L | o Consistent |
|  [x] Struct. C *q|                             |   ( outline )        |   with the   |
|  [ ] Struct. D =q|                             |                      |   images     |
| > System 2       |                             +----------------------+ Volume       |
| > System 3       |                             | Sagittal       A   P |  <value>     |
| v Not shown (1)  |                             |   ( outline )        |  <method>    |
|  / Struct. E     | [Front][Back]..[Fit][Reset] | Window [--o--]       |  <limit>     |
|    <reason>      |                             | Level  [-o---]       | Checks       |
| [Show all (1)]   |                             |                      | 1 .. passed  |
|                  |                             |                      | 4 .. not run |
+------------------+-----------------------------+----------------------+--------------+
| For information only. Not for diagnostic use.                        [Full notice]   |
+--------------------------------------------------------------------------------------+
  Icons:  * tier A   = tier B   o consistent   q check with care   / not shown
```

### Desktop, patient

```
+--------------------------------------------------------------------------------------+
| 3D model and images                              [Simple|Full]  [EN|ES]  [theme]     |
+-----------------------------------------------------+--------------------------------+
| R                                                 L | Step 2 of 6                    |
|                                                     |                                |
|                    .-"""""-.                        | <Everyday name>                |
|                   ( selected )                      | * Measured from your scan      |
|                    '-.....-'                        | o Consistent with the images   |
|                  ( others faded )                   |                                |
|                                                     | <One plain sentence about it>  |
|                                                     |                                |
|                                                     | [ Where this came from ]       |
|                                                     |   Show measurements            |
| [<] [>] [^] [v]   [+] [-]   [Fit]                   |                                |
|                                                     | [Back]   [Leave]   [ Next ]    |
+-----------------------------------------------------+--------------------------------+
| For information only. Not for diagnostic use.                        [Full notice]   |
+--------------------------------------------------------------------------------------+
```

### Phone, patient

```
  Sheet at peek                  Sheet at half
+-------------------------+    +-------------------------+
| [Simple|Full]   [EN|ES] |    | [Simple|Full]   [EN|ES] |
|                         |    | R        .--.         L |
| R                     L |    |         (    )          |
|         .-""-.          |    |          '--'           |
|        (      )         |    +-----------====----------+
|        ( model)         |    | <Everyday name>         |
|        (      )         |    | * Measured from your    |
|         '-..-'          |    |   scan                  |
|                         |    | o Consistent with the   |
|               [+] [-]   |    |   images                |
+-----------====----------+    | <One plain sentence>    |
| <Everyday name>         |    | [ Where this came from ]|
| o Consistent ..    [^]  |    | [Back] [Leave] [ Next ] |
+-------------------------+    +-------------------------+
| For information only.   |    | For information only.   |
| Not for diagnostic use. |    | Not for diagnostic use. |
+-------------------------+    +-------------------------+
```

### Structure detail

```
+--------------------------------------+
| <Name>                       [Close] |
| <clinical name> · <SNOMED CT code>   |   clinician
|                                      |
| *  Measured from your scan           |   tier
| q  Check with care                   |   state
|     it reaches the edge of the scan, |   reason, always here
|     so part of it may be missing     |
| D| Continues beyond the scan         |   partial
|                                      |
| [ Where this came from ]             |
| [Show only this] [Hide] Opacity [-o] |
|                                      |
| Volume within the scan               |   patient: behind
|   <value>                            |   "Show measurements"
|   <method>                           |
|   <uncertainty or limit>             |
|                                      |
| Checks                               |   clinician
|   1 geometry                 passed  |
|   3 anatomical rules         warning |
|   4 independent second model not run |
| <model, version>                     |
+--------------------------------------+
```

### Refusal

```
+--------------------------------------------------------------------------+
| 3D model and images                                   [EN|ES]  [theme]   |
+--------------------------------------------------------------------------+
|  This study cannot support a 3D model.                                   |
|                                                                          |
|  Why: <the reason from triage or from the gate that stopped>             |
|                                                                          |
|  Here are your images.                                                   |
|  +--------------------------------------------------------------------+  |
|  |  R                                                              L  |  |
|  |                         ( 2D image )                               |  |
|  |                                                                    |  |
|  +--------------------------------------------------------------------+  |
|  [Previous image]   <n> of <total>   [Next image]                        |
|                                                                          |
|  > Technical record                                                      |
+--------------------------------------------------------------------------+
| For information only. Not for diagnostic use.            [Full notice]   |
+--------------------------------------------------------------------------+
```

## Keyboard and screen reader

**The structure list is the accessible equivalent of the 3D scene.** Everything the scene says about a structure is in its row or its detail panel, and everything the pointer can do there has a control elsewhere.

| Key | Does | Where |
| --- | --- | --- |
| Tab, Shift+Tab | Next, previous control. Order: skip link, header, list, 3D, slices, detail, notice | Everywhere |
| ↑ ↓ | Move between rows | List |
| → ← | Open, close a system | List |
| Home, End | First, last row | List |
| Enter | Select | List |
| Space | Show or hide | List |
| Letters | Jump to a name | List |
| ← → ↑ ↓ | Turn by 15° | 3D |
| + − | Zoom | 3D |
| 0 | Fit | 3D |
| ↑ ↓, Page Up, Page Down | One slice, ten slices | Slices |
| Escape | Close the sheet or a dialog; then clear the selection | Everywhere |

- There are no single-letter shortcuts outside the focused view, so they cannot clash with speech input or a screen reader.
- The list is a tree or a grid with one tab stop. A row reads: name, side, tier phrase, state phrase, "continues beyond the scan" if partial, shown or hidden. The side is part of the name.
- The 3D canvas is one image with a label that points to the list. Its content is not announced while it turns.
- A polite live region announces the selection, the slice position after the last key, and what is hidden. One message at a time.
- Focus stays where it was when the panel opens. Closing a dialog returns it to the control that opened it.
- Focus is always visible (`ui.focus_ring`), also over images, and never lies under the sheet or the notice.
- Text can be enlarged to 200 %, and the page works at a width of 320 px, without loss and without scrolling sideways. Tables may scroll inside their own box.
- With reduced motion all transitions take no time. With forced colours, icons and borders use system colours.

## Language

- English and Spanish, one switch, always visible, labelled "English" and "Español" in their own language.
- The first language is that of the browser if it is one of the two, otherwise English. The choice is kept on the device.
- Switching changes the text in place. Selection, camera, slices and tour step stay. `lang` changes with it.
- Structure names come from the report. Explanations exist in both languages, written from the same facts. Tier, state, gate and reason wording comes from `phrases.json`. The viewer does not translate anything itself.
- The side letters stay R, L, A, P, S, I in both languages. The legend explains them in words.
- Numbers use the language's decimal sign. Units do not change.
- Layouts allow for Spanish text 30 % longer than English. Labels wrap; they are not cut off.

## What must never appear

| Never | Including |
| --- | --- |
| Anything that names or hints at disease | Finding, lesion, mass, degeneration; a class of the segmentation model that names one; an arrow at a "spot" |
| "Normal" or "abnormal" | "Healthy", "looks good", a tick or a smiling face, a reference range, a percentile, colour by value |
| Advice | "You should", "see a doctor soon", urgency, treatment, planning. The one allowed sentence is `priority` in `phrases.json` |
| One accuracy figure for the model | "97 % accurate", a score, stars, a gauge, a progress ring of checks passed |
| A comparison with a generic body as if it were normal | A generic example is called generic, and is Tier D |
| Unexplained absence | An empty place where a structure failed, with no entry under "Not shown" |
| A claim beyond the checks | "Verified anatomy", "exact", "your real organ". The checks compare the model with the images |
| Red as a signal | Red belongs to arteries |
| A face, by default | Skin is hidden in head studies |
| Identifying details | Patient name, dates, institution, file paths |
| Requests to other servers | Web fonts, content networks, analytics |

## Acceptance criteria

A tester can answer each with yes or no.

**Every screen**

- [ ] The notice is visible without scrolling, at 320 px and at 1440 px, in both languages, and cannot be closed.
- [ ] In greyscale, each tier, state and partial mark on the screen can still be told apart.
- [ ] Every action works with the keyboard alone, and focus is visible at every step.
- [ ] With the network off, the screen looks and works the same. The browser records no request to another host.
- [ ] No text contains an item from "What must never appear".
- [ ] After switching language no text of the other language remains, apart from entries marked as technical record.

**Clinician view**

- [ ] Selecting a structure in 3D, on a slice or in the tree gives the same selection in all three.
- [ ] After a selection in 3D, the crosshair lies on the point that was hit, within one voxel.
- [ ] R and L agree between the 3D view and all three planes, on the asymmetric phantom.
- [ ] Every measurement shows its method and its uncertainty or limit.
- [ ] A partial structure shows "Volume within the scan" and no total volume.
- [ ] Every structure of the report is in the tree. Those not shown are under "Not shown", with a reason.
- [ ] A gate that did not run says "not run".
- [ ] After hide, isolate, turn and window changes, Reset gives the view the study opened with.

**Patient view**

- [ ] The first screen shows no number except the step and the counts in the summary sentence.
- [ ] The tour has four to six steps, can be left at each, and does not advance by itself.
- [ ] The last step says what was not assessed.
- [ ] From any selected structure, one tap shows a source image with its outline.
- [ ] The same study always gives the same tour.

**Phone, patient**

- [ ] Each tour step can be completed with one thumb, held upright.
- [ ] Every target is at least 44 × 44 px.
- [ ] With the sheet at half height the selected structure is not covered.
- [ ] The model has at most 400,000 visible triangles, and the first download is at most 8 MB.
- [ ] Turning the phone keeps the selection and the step.

**Structure detail**

- [ ] Tier and state each show an icon and the phrase from `phrases.json`.
- [ ] "Check with care" is followed by its reason, without another tap.
- [ ] In patient view measurements appear only after "Show measurements".
- [ ] Tiers C and D offer no measurement.

**Refusal**

- [ ] The reason is on the screen in the chosen language, or is marked as a technical record in English.
- [ ] The images can be browsed from the same screen, if any could be read.
- [ ] No 3D view, no empty 3D frame and no illustration is shown.
- [ ] Nothing on the screen suggests that the study, or the person, has a problem.

**With people, not yet done**

- [ ] People without medical training tell a Tier A structure from a Tier D one without reading the label ([concept.md](concept.md)).
- [ ] After the tour they can say in their own words that the model does not look for disease.

## New wording that needs clinical and legal review

Not in `phrases.json`. Written during development by a language model. Not reviewed by a clinician, a lawyer or a medical translator. The labels of the first viewer (`web/js/strings.js`) need the same review.

| Use | English | Spanish |
| --- | --- | --- |
| Partial, label | Continues beyond the scan | Continúa más allá del estudio |
| Partial, explanation | The flat face is where the images end. The body part itself goes on. | La cara plana indica dónde terminan las imágenes. Esa parte del cuerpo continúa. |
| Tour, step 1 | This is your scan | Este es su estudio |
| Tour, step 5 | Where this came from. The line shows the outline of this structure on one of your images. | De dónde sale. La línea muestra el contorno de esta estructura en una de sus imágenes. |
| Tour, step 6 | What this does not tell you | Lo que esto no le dice |
| Tour, position | Step {n} of {total} | Paso {n} de {total} |
| Tour, controls | Back · Next · Leave | Atrás · Siguiente · Salir |
| Reveal numbers | Show measurements | Mostrar medidas |
| Measurements, lead | Approximate. Measured on the model, not on the body. | Valores aproximados. Se midieron en el modelo, no en el cuerpo. |
| Partial volume | Volume within the scan | Volumen dentro del estudio |
| Tier B lines | Each line is one image of your scan. The shape between the lines was filled in. | Cada línea es una imagen de su estudio. La forma entre las líneas se rellenó. |
| No scale | Not to scale. Measuring is off. | Sin escala. No se puede medir. |
| Group of failed structures | Not shown | No se muestran |
| Refusal, title | This study cannot support a 3D model. | Con este estudio no se puede crear un modelo 3D. |
| Refusal, reason | Why | Motivo |
| Refusal, images | Here are your images. | Aquí están sus imágenes. |
| Refusal, record | Technical record | Registro técnico |
| Views not linked | The images and the 3D model could not be aligned, so they are shown separately. | No se pudieron alinear las imágenes y el modelo 3D, así que se muestran por separado. |
| Inferred, in a picture | Inferred, not seen in the images | Inferido, no se ve en las imágenes |
| Look: apart | Moved apart. Sizes are true, distances between the parts are not. | Partes separadas. Los tamaños son reales; las distancias entre ellas, no. |
| Look: see-through | Drawn from the 3D model. Not an X-ray image. | Dibujado a partir del modelo 3D. No es una radiografía. |
| Look: levels | Here colour shows the level of the spine, nothing else. | Aquí el color indica el nivel de la columna, nada más. |
| Look: cutaway | Cut open. On the cut: the image of the scan nearest to it. | Modelo cortado. En el corte: la imagen del estudio más cercana. |
| Look: cutaway without an image | Cut open. The flat faces are the cut, not a surface of the body. | Modelo cortado. Las caras planas son el corte, no una superficie del cuerpo. |
| Look: layers | The same model side by side, each time with less in front. | El mismo modelo repetido, cada vez con menos por delante. |
| Regions, look levels | Neck (cervical) · Upper back (thoracic) · Lower back (lumbar) · Sacrum | Cuello (cervical) · Espalda alta (dorsal) · Espalda baja (lumbar) · Sacro |
| Body systems | Bones · Cartilage and discs · Muscles · Arteries · Veins · Heart · Lungs and airways · Digestive system · Kidneys and bladder · Glands and spleen · Brain and spinal cord · Other | Huesos · Cartílagos y discos · Músculos · Arterias · Venas · Corazón · Pulmones y vías respiratorias · Sistema digestivo · Riñones y vejiga · Glándulas y bazo · Cerebro y médula espinal · Otros |

Points for the reviewers:

- "Each line is one image" is true only when no lines are left out. When they crowd, the viewer draws every 2nd, 4th or 8th, and the sentence must change or be hidden.
- `phrases.json` says "it reaches the edge of the scan, so part of it may be missing". A patient could read "missing" as missing from the body. "Part of it may be outside the images" avoids that.
- Is "Consistent with the images" understood as a statement about the model, and not about health?
- "Glands and spleen" puts the pancreas, thyroid, adrenals, prostate and spleen under one colour. This is a choice for reading the picture, not a medical grouping.

## Open points

- The patterns, the dashed outline, the see-through look of what the AI modelled and the cut face have not been judged with people, on a phone, or on a projector.
- The looks and the glow have been judged by a language model on a few public studies, not by a person.
- Whether a count over the 3D view is noticed as well as the marks on the model were has not been tried with people.
- Colour separation is computed for flat colours. It has not been measured on shaded renders.
- The tour, the three heights of the bottom sheet and the refusal screen depend on work in the viewer and the server.
