# Recetas de modelado · Modelling recipes

## Español

1. Al añadir un examen, elija **Receta de modelado**. Abra **Pasadas e instrucciones** para ver qué se ejecutará. En **Ajustes → Recetas de modelado** puede crear una variante, descargar un JSON o importar uno. La biblioteca se comparte entre los dos modos de uso de esta instalación. Deje fuera los datos personales.
2. Para cambiar la geometría, abra **Procesar de nuevo** y elija la receta. Se conservan el resultado anterior, las instrucciones y la configuración que tenía al iniciarse. En **Comparar** puede consultar los resultados de ambas ejecuciones.
3. Para cambiar solo la presentación, abra **Blender** en el examen. Elija una receta y descargue la escena. Puede aplicar los ajustes visuales de otra versión sin repetir la segmentación. La exportación usa la reconstrucción original de esa ejecución. Si incluye cortes, active la colección *Image references* en Blender para verlos. Los marcadores de la línea de tiempo cambian la cámara.
4. Una RX DICOM individual compatible (CR o DX monocroma) permite exportar una referencia 2D aunque se haya rechazado la reconstrucción 3D. La receta aporta el encuadre. El plano conserva la proporción de la imagen y carece de escala física y profundidad. Las pasadas de superficie requieren una reconstrucción volumétrica compatible de TAC o RM. Si falta el segmentador y la aplicación identifica el volumen sin ambigüedad, puede exportar su corte central como referencia en su posición original.
5. Para utilizar instrucciones de revisión con un asistente, active el modelado en la ejecución y abra el chat. **Insertar instrucciones como borrador** permite leer y editar el texto antes de enviarlo. Las instrucciones pueden ser específicas de una región o modalidad. Compruebe que correspondan al nuevo examen.

Los perfiles de Spine Lab V4 a V14 son adaptaciones portables de revisión y presentación. Usan el motor actual, las superficies del examen abierto y los ajustes de Blender descritos en la receta. Los experimentos originales requieren sus propios registros, propuestas, decisiones o ensamblajes previos. Ninguna receta importa geometría de otro paciente. Las escenas descargadas son privadas y pueden incluir texto visible en las imágenes.

## English

Select **Modelling recipe** when adding an exam or choosing **Process again**. Inspect the plan under **Passes and instructions**. Use **Settings → Modelling recipes** to create a variation, download a JSON template, import a version or remove a custom recipe. The installation shares this library across both modes. Keep personal information out of recipes.

**Blender** on a completed model applies just the studio settings of any selected recipe to that run’s original reconstruction. Use the timeline markers to switch cameras. Enable the hidden *Image references* collection to see optional packed slices. Keep scenes private. Identifying text can be part of the pixels. On a single compatible CR or DX radiograph, use **Blender** even if the 3D build was refused. Only a flat reference with aspect ratio and camera framing is available. It has no patient-space scale or inferred depth. If segmentation is unavailable for a volume, an unambiguously identified stack can supply its centre slice as a reference at the original position.

A rerun keeps the earlier model intact and starts a fresh reconstruction. The run record distinguishes selected passes from stages actually executed. When modelling is enabled, **Insert instructions as a draft** puts the review steps into the chat for inspection. Sending the draft is a separate action. Review instructions can be specific to the original anatomy or modality.

### Implementation and compatibility

- **Adaptive reconstruction** retains the default engine and checks. **Original outlines** and **Multi-series** select passes from revisions `a927bba` and `33e3598` on the current engine. Changes to the program and dependencies can change the result.
- **Spine Lab V4–V14** use the adaptive reconstruction, a portable Blender setup and short, adapted review instructions. The original [lab workflows](../experiments/spine-lab/README.md) depend on registered acquisitions, indexed prior meshes, independent review decisions or earlier assemblies. The app does not run these study-specific programs or transfer meshes between exams.
- **Studio** uses [the fixed exporter](../studio/scene_export.py) in a separate process. Set `TRASLUZ_BPY_PYTHON` to the absolute path of a trusted Python environment with bpy 5.2, or use `TRASLUZ_BLENDER` or Blender on PATH. An editable checkout can also use its trusted local lab installation at `data/spine-lab/blender/bin/python` when neither is configured. Automatic rendered pictures still require the Blender executable. The app works without a Blender installation.
- Mesh coordinates and triangle order are checked after reopening the scene, along with camera directions, framing, packed image dimensions and plane placement. The model comes from the checked display GLB. Optional slices are display copies along the acquisition stack, mapped through its affine. Contrast is normalized per card and the longest dimension is limited to 2048 samples. Only single-frame 8- or 16-bit monochrome CR/DX inputs up to 32 million pixels and 128 MiB qualify as single projections.
- The CLI accepts `trasluz run SOURCE OUT --recipe recipe.json` for the reconstruction portion. Rendering, interactive export and the optional chat workflow belong to the app.

### JSON format

A complete example that can be imported in either language follows.

```json
{
  "format": "trasluz.recipe/1",
  "name": {"en": "Two views", "es": "Dos vistas"},
  "version": "1.0",
  "reconstruction": {
    "passes": ["refine", "fusion", "surface"],
    "iterations": 100,
    "outline_iterations": 40
  },
  "blender": {
    "layout": "groups",
    "material": "clay",
    "frame_percent": 120,
    "views": ["anterior", "left"],
    "slices": 2,
    "looks": ["atlas", "cutaway"]
  },
  "instructions": [
    {"en": "Review a copy against the available images.", "es": "Revisa una copia con las imágenes disponibles."}
  ]
}
```

- Passes follow the order `refine`, `fusion`, `prediction`, `surface`. The last is mandatory. Fusion and prediction require refinement and only run on eligible inputs. Smoothing limits are 1–150 iterations or 1–60 with image outlines. Recipes cannot remove mandatory checks, override fidelity or supply code.
- The optional `blender` block accepts layouts `parts`, `groups`, `state`, materials `atlas`, `clay`, `glass`, 105–180 percent camera span, 0–3 reference slices and 1–6 distinct axial directions. Up to three distinct automatic looks are allowed from `atlas`, `crystal`, `through`, `cutaway`, `apart`, `levels`, `layers` and `clay`. Empty looks keep the usual render orders.
- The app accepts up to 64 KiB per file and 100 custom recipes. Each name has up to 56 characters per language. A version has one to three numeric components, up to 16 characters in total. Use at most ten instructions of 300 characters each per language. In the quick editor text is shared across languages. Edit the JSON to provide separate translations.
- Each run stores a private snapshot. The catalogue ID covers the full definition. The existing run fingerprint covers reconstruction provenance and is independent of the optional review text. Legacy runs have an unknown recipe. Removing a custom recipe preserves its snapshots and allows a repeat on the same study.
