"""Independent, portable review briefs. Tool availability is controlled by the caller."""

from importlib.resources import files

from trasluz.core.recipe import STANDARD, Recipe, Studio, Words

# Share the portable definitions with the lab without loading any experiment code.
V17 = tuple(
    Recipe.model_validate_json(
        files(__package__).joinpath("resources", f"v17{letter}.json").read_bytes()
    )
    for letter in "ijk"
)
V18 = Recipe.model_validate_json(files(__package__).joinpath("resources", "v18l.json").read_bytes())
V19 = Recipe.model_validate_json(files(__package__).joinpath("resources", "v19o.json").read_bytes())
V20 = tuple(
    Recipe.model_validate_json(
        files(__package__).joinpath("resources", f"v20{letter}.json").read_bytes()
    )
    for letter in "pqrs"
)
# V21 and V22 keep agent prompts in English for both interface languages.
V21 = tuple(
    Recipe.model_validate_json(
        files(__package__).joinpath("resources", f"v21{letter}.json").read_bytes()
    )
    for letter in "tuv"
)
V22 = tuple(
    Recipe.model_validate_json(
        files(__package__).joinpath("resources", f"v22{letter}.json").read_bytes()
    )
    for letter in "wxy"
)


def _trial(
    code: str, en: str, es: str, studio: Studio, *steps: tuple[str, str], edition: str = "15"
) -> Recipe:
    return Recipe(
        format="trasluz.recipe/1",
        name=Words(
            en=f"Spine Lab V{edition}{code} · {en}", es=f"Spine Lab V{edition}{code} · {es}"
        ),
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

# Append new definitions. A saved V15 identifier must keep its original meaning.
HYBRIDS = (
    _trial(
        "F",
        "Visual draft and probes",
        "Dibujo y sonda",
        Studio(
            layout="parts",
            material="clay",
            slices=3,
            views=("left", "superior"),
            looks=("clay", "cutaway"),
        ),
        (
            "Start from the visible MR sections and draw the disc stack and intervening bodies freehand. Freeze your first design before using any image probe. Keep the source model untouched.",
            "Dibuja los discos y cuerpos intermedios a partir de los cortes visibles de RM. Guarda el primer diseño antes de usar una sonda de imagen. Conserva intacto el modelo de origen.",
        ),
        (
            "Challenge uncertain bands with signed intensity profiles at several columns and on a neighbour. Cross-check axial extent. A strong rim can belong to an adjacent surface. Keep the full outer outline where supported.",
            "Examina las bandas dudosas mediante perfiles de intensidad en varias columnas y en un corte vecino. Verifica la extensión axial. Un borde fuerte puede ser de otra superficie. Incluye el contorno externo cuando tenga respaldo.",
        ),
        (
            "Project the corrected copy and compare it to the draft. Revert individual edits that lose support in another view. Describe both changes and reversions. Keep the result illustrative.",
            "Proyecta la copia corregida y compárala con el borrador. Revierte los cambios que pierdan respaldo en otra vista. Describe correcciones y reversiones. Mantén el resultado como ilustración.",
        ),
        edition="16",
    ),
    _trial(
        "G",
        "Profile and footprint",
        "Perfil y profundidad",
        Studio(
            layout="parts",
            material="atlas",
            slices=3,
            views=("left", "anterior", "superior"),
            looks=("apart", "levels"),
        ),
        (
            "On compatible, registered copies, separate the sagittal end faces of each disc from the axial footprint and the intervening body walls. Establish a common order and coordinate frame before combining any controls.",
            "En copias compatibles y registradas, separa las caras sagitales de cada disco de la huella axial y las paredes del cuerpo intermedio. Establece el orden y el marco común antes de combinar controles.",
        ),
        (
            "Work as a Blender surface artist. First freeze the profiles. Then vary width, depth offset, skew and lateral curvature against the axial sections. Inspect the oblique cage and both flanks for pinching.",
            "Como artista de Blender, fija primero los perfiles. Varía anchura, desplazamiento, sesgo y curvatura lateral con los cortes axiales. Revisa la jaula oblicua y ambos flancos para detectar pliegues.",
        ),
        (
            "Use the MR reading guide to challenge a continuous dark edge. Inspect both adjacent walls after each change. Keep shared caps as a drawing convention and never claim anatomical contact.",
            "Usa la guía de RM para contrastar los bordes oscuros continuos. Revisa ambas paredes vecinas tras cada cambio. Las caras compartidas son una convención de dibujo. Evita afirmar contacto anatómico.",
        ),
        edition="16",
    ),
    _trial(
        "H",
        "Blind consensus",
        "Consenso a ciegas",
        Studio(
            layout="state",
            slices=3,
            views=("left", "posterior", "superior"),
            looks=("atlas", "cutaway"),
        ),
        (
            "Compare anonymous candidate contours on matching MR sections. Begin with the median control shape. Evaluate the rim, posterior border and attachment zones separately. Do not use previous rankings or labels.",
            "Compara contornos anónimos sobre cortes equivalentes de RM. Parte de la forma mediana de los controles. Revisa el anillo, borde posterior y uniones por separado. Evita clasificaciones y etiquetas anteriores.",
        ),
        (
            "Choose a candidate independently per level. Check whether its support survives a slice-depth perturbation. When views conflict or coverage is thin, pull the selection toward the median or retain the median unchanged.",
            "Elige por nivel y comprueba si la evidencia resiste un cambio en la profundidad de corte. Ante contradicciones o poca cobertura, acerca la propuesta a la mediana o conserva la mediana intacta.",
        ),
        (
            "Review the assembled stack against both planes and report local reversions. Preserve all source versions. This is a separate illustration without measurement authority.",
            "Contrasta el conjunto con ambos planos y registra las reversiones locales. Conserva todas las versiones anteriores. La ilustración resultante carece de validez para mediciones.",
        ),
        edition="16",
    ),
)
