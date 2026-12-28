"""Independent, portable review briefs. Tool availability is controlled by the caller."""

from trasluz.core.recipe import STANDARD, Recipe, Studio, Words


def _trial(code: str, en: str, es: str, studio: Studio, *steps: tuple[str, str]) -> Recipe:
    return Recipe(
        format="trasluz.recipe/1",
        name=Words(en=f"Spine Lab V15{code} · {en}", es=f"Spine Lab V15{code} · {es}"),
        version="1",
        reconstruction=STANDARD,
        blender=studio,
        instructions=tuple(Words(en=a, es=b) for a, b in steps),
    )


TRIALS = (
    _trial(
        "A",
        "Image study",
        "Lectura visual",
        Studio(layout="parts", material="clay", views=("left", "anterior"), looks=("clay",)),
        (
            "Work from the supplied MR images alone. Do not call tools. If those images are missing, stop and ask for them. Describe an editable Blender design for the visible disc stack and vertebral bodies.",
            "Trabaja solo con las imágenes de RM suministradas. No llames a herramientas. Si faltan las imágenes, detente y pídelas. Diseña en Blender los discos visibles y los cuerpos vertebrales como objetos editables.",
        ),
        (
            "Trace each silhouette independently before considering the rhythm of the stack. Locate both end faces, follow the outer rim through neighbouring slices and derive depth from changes in span. Keep the observed asymmetry.",
            "Traza cada silueta por separado antes de estudiar el conjunto. Localiza ambas caras, sigue el borde exterior en cortes vecinos y deduce la profundidad de los cambios de anchura. Conserva las asimetrías observadas.",
        ),
        (
            "Describe uncertain surfaces separately. Keep this proposal illustrative. Make no changes to the measured model.",
            "Distingue las superficies dudosas. Conserva la propuesta como ilustración. Mantén intacto el modelo medido.",
        ),
    ),
    _trial(
        "B",
        "Section probe",
        "Sonda de sección",
        Studio(slices=3, views=("left", "superior"), looks=("cutaway",)),
        (
            "Use just one kind of read-only image sampling tool on the supplied MR images. If unavailable, describe the missing evidence and stop. Predict the boundaries of the disc stack before sampling.",
            "Usa un solo tipo de herramienta de muestreo de imágenes de RM, de solo lectura. Si falta, indica qué evidencia necesitas y detente. Estima los bordes de los discos antes del muestreo.",
        ),
        (
            "Probe multiple columns through each candidate band. Test a neighbouring section. Compare signed transitions and local contrast at both proposed faces. A stronger edge may belong to a different structure.",
            "Muestrea varias columnas por banda. Prueba un corte vecino. Compara el sentido de las transiciones y el contraste local de ambas caras. Un borde más intenso puede pertenecer a otra estructura.",
        ),
        (
            "Propose an illustrative Blender loft of whole discs and vertebral bodies. Flag ambiguous edges and any assumption required between sections. Preserve the original.",
            "Propón una interpolación ilustrativa en Blender de los discos completos y cuerpos vertebrales. Identifica los bordes ambiguos y los supuestos entre cortes. Conserva el original.",
        ),
    ),
    _trial(
        "C",
        "Blender control cage",
        "Jaula de control",
        Studio(
            layout="parts",
            slices=2,
            views=("anterior", "left", "superior"),
            looks=("apart", "clay"),
        ),
        (
            "Act as a Blender surface artist. Build a reversible control cage for each visible disc and body from supplied MR sections. Start with the footprint in depth, then fit paired end surfaces. Keep an untouched reference.",
            "Como artista de superficies en Blender, crea una jaula de control reversible para cada disco y cuerpo visible en la RM. Empieza por su planta en profundidad y ajusta las caras emparejadas. Guarda una referencia intacta.",
        ),
        (
            "Shape the silhouette with local support rings. Vary the waist, lateral roll, skew and posterior outline where supported. Preserve shared boundaries. Check the cage in oblique view for pinching and accidental symmetry.",
            "Define la silueta con anillos de apoyo. Ajusta cintura, curvatura lateral, sesgo y perfil posterior donde haya evidencia. Conserva las fronteras compartidas. Busca pliegues y simetrías artificiales en una vista oblicua.",
        ),
        (
            "Compare the projection back on the central section. Reject decorative changes that move supported edges. Keep every proposed edit illustrative.",
            "Contrasta la proyección sobre el corte central. Descarta cambios estéticos que desplacen bordes respaldados. Mantén las propuestas como ilustraciones.",
        ),
    ),
    _trial(
        "D",
        "Draft and five reviews",
        "Borrador y cinco revisiones",
        Studio(slices=3, views=("left", "right", "posterior"), looks=("levels", "cutaway")),
        (
            "Make a quick illustrative draft of discs and bodies from the MR images. Freeze it. Complete five separate reviews on a copy. Save a checkpoint and inspect the projected contours before deciding each change.",
            "Haz un borrador ilustrativo rápido de los discos y cuerpos a partir de la RM. Guárdalo. Realiza cinco revisiones independientes en una copia. Guarda cada etapa y mira los contornos proyectados antes de decidir cada cambio.",
        ),
        (
            "First check count and alignment. Second correct superior and inferior profiles. Third check posterior margins against nearby dark bands. Fourth compare lateral extent and asymmetry on flanking sections.",
            "Primero comprueba el número y la alineación. Segundo corrige los perfiles superior e inferior. Tercero contrasta el borde posterior con las bandas oscuras próximas. Cuarto compara extensión lateral y asimetría en cortes vecinos.",
        ),
        (
            "Fifth review the whole stack for regressions and revert failed changes. Record a reason for each retained, revised or reverted choice. Stop if feedback is unavailable. Preserve the source.",
            "Quinto revisa el conjunto en busca de retrocesos y revierte los cambios fallidos. Explica cada decisión de mantener, corregir o revertir. Detente si falta la comparación. Conserva el original.",
        ),
    ),
    _trial(
        "E",
        "MR reading room",
        "Lectura multiserie",
        Studio(
            layout="state",
            slices=3,
            views=("left", "superior", "posterior"),
            looks=("atlas", "layers"),
        ),
        (
            "Apply a structured MR anatomy reading protocol to whole discs and vertebral bodies. Review available sequence and plane information first. List which interfaces each acquisition can constrain. Do not diagnose or infer density.",
            "Aplica un protocolo de lectura anatómica de RM a discos completos y cuerpos vertebrales. Revisa primero las secuencias y los planos. Indica qué interfaces aporta cada adquisición. Evita diagnósticos o inferencias de densidad.",
        ),
        (
            "Trace the outer annulus separately from the bright core. Distinguish competing ligament, cortical and endplate boundaries. Low signal alone cannot settle the choice. Record an explicit attachment convention.",
            "Traza el anillo externo por separado del centro brillante. Considera bordes alternativos de ligamento, cortical y platillo. Una señal baja por sí sola no resuelve la elección. Explica el criterio para la unión.",
        ),
        (
            "Compare adjacent sagittal slices and compatible axial or other contrast images. Account for obliquity, partial volume, field limits and registration uncertainty. Leave unresolved contacts uncertain.",
            "Contrasta cortes sagitales vecinos y vistas axiales compatibles u otros contrastes. Considera oblicuidad, volumen parcial, límites del campo e incertidumbre del registro. Mantén dudosos los contactos sin resolver.",
        ),
        (
            "Return a separate illustrative Blender design and a short evidence ledger, distinguishing agreement, conflicts and missing observations. Do not promote an inferred surface or edit the source.",
            "Entrega un diseño ilustrativo separado para Blender y un registro breve de acuerdos, conflictos y observaciones ausentes. Conserva el nivel de incertidumbre de las superficies inferidas y el original.",
        ),
    ),
)
