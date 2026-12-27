// Words of the interface: buttons, headings, messages about loading.
//
// Not here: anything about a structure, its tier, its state, a check or the notice. Those come
// from the report, the explanation files and the approved phrases (phrases.json).
// Names of body systems come from design/tokens.json. Needs review by a native speaker, like the phrases.

const STRINGS = {
  title: ['3D model and images', 'Modelo 3D e imágenes'],
  patient: ['Simple view', 'Vista sencilla'],
  clinician: ['Full view', 'Vista completa'],
  mode: ['View', 'Vista'],
  language: ['Language', 'Idioma'],
  theme: ['Light or dark', 'Claro u oscuro'],
  skip: ['Go to the list of structures', 'Ir a la lista de estructuras'],

  list: ['Structures', 'Estructuras'],
  list_help: [
    'Arrow keys move. Enter selects. Space shows or hides.',
    'Las flechas mueven. Intro selecciona. Espacio muestra u oculta.',
  ],
  test_shapes: ['Test shapes', 'Formas de prueba'],
  search: ['Search by name', 'Buscar por nombre'],
  no_match: ['No structure has that name.', 'Ninguna estructura tiene ese nombre.'],
  show_more: ['List all {n}', 'Ver la lista completa ({n})'],
  show_fewer: ['Shorter list', 'Lista corta'],
  open_list: ['Open the list', 'Abrir la lista'],
  close_list: ['Close the list', 'Cerrar la lista'],
  show_all: ['Show all', 'Mostrar todo'],
  show: ['Show {name}', 'Mostrar {name}'],
  hide: ['Hide {name}', 'Ocultar {name}'],
  show_group: ['Show or hide: {name}', 'Mostrar u ocultar: {name}'],
  partial: ['partial', 'parcial'],
  faint: ['faint', 'tenue'],
  spine_first: ['Showing the spine; other structures are faint.', 'Se muestra la columna; las demás estructuras, tenues.'],
  all_in_full: ['Every structure is drawn in full.', 'Todas las estructuras se dibujan completas.'],
  show_in_full: ['Show all in full', 'Mostrar todo completo'],
  spine_only_full: ['Put the spine first', 'Destacar la columna'],
  not_drawn: ['not shown', 'no se muestra'],
  tier: ['Tier {t}', 'Nivel {t}'],
  selected: ['Selected: {name}', 'Selección: {name}'],

  view3d: ['3D model', 'Modelo 3D'],
  view3d_help: [
    '3D model. Drag to turn it, or use the buttons. The list of structures gives the same choices without the picture.',
    'Modelo 3D. Arrastre para girarlo o use los botones. La lista de estructuras ofrece lo mismo sin la imagen.',
  ],
  from: ['See it from', 'Ver desde'],
  front: ['Front', 'Delante'],
  back: ['Back', 'Atrás'],
  left: ["Patient's left", 'Izquierda del paciente'],
  right: ["Patient's right", 'Derecha del paciente'],
  top: ['Above', 'Arriba'],
  bottom: ['Below', 'Abajo'],
  turn_left: ['Turn left', 'Girar a la izquierda'],
  turn_right: ['Turn right', 'Girar a la derecha'],
  tilt_up: ['Tilt up', 'Inclinar hacia arriba'],
  tilt_down: ['Tilt down', 'Inclinar hacia abajo'],
  zoom_in: ['Closer', 'Acercar'],
  zoom_out: ['Farther', 'Alejar'],
  fade: ['Fade the rest', 'Atenuar el resto'],
  glass: ['Glass', 'Cristal'],
  cut: ['Cut', 'Corte'],
  cut_at: ['Image {n} of {all}', 'Imagen {n} de {all}'],
  cut_slider: ['Image on the cut', 'Imagen en el corte'],
  cut_words: [
    'Cut open. On the cut stands the image of the scan, and what is between you and the cut is left out.',
    'Cortado. En el corte aparece la imagen del estudio, y no se muestra lo que queda entre usted y el corte.',
  ],
  fit: ['Fit', 'Ajustar'],
  move: ['Turn and zoom', 'Girar y acercar'],
  save: ['Save this picture', 'Guardar esta imagen'],
  marks: ['Fidelity marks', 'Marcas de fidelidad'],
  count_state: ['{state}: {n} of {all}', '{state}: {n} de {all}'],
  marks_dashes: ['Dashed edge: {state}', 'Borde discontinuo: {state}'],
  marks_lines: [
    'Thin lines: images of the scan. Between them the shape was filled in.',
    'Líneas finas: imágenes del estudio. Entre ellas la forma se rellenó.',
  ],
  marks_cut: ['Hatched face: the images end here', 'Cara rayada: aquí terminan las imágenes'],
  glass_modelled: [
    'See-through, with slanted lines: modelled by the AI, not measured',
    'Translúcido, con líneas inclinadas: modelado por la IA, no medido',
  ],
  glass_illustration: [
    'Grey, with crossed lines: illustration by the AI, not this body',
    'Gris, con líneas cruzadas: ilustración de la IA, no es este cuerpo',
  ],
  dots_inferred: [
    'Grey dots: inferred by the AI, not seen in the images',
    'Puntos grises: inferido por la IA, no se ve en las imágenes',
  ],
  gizmo: [
    'Directions. R: patient’s right. L: left. A: front. P: back. S: head. I: feet.',
    'Direcciones. R: derecha del paciente. L: izquierda. A: delante. P: atrás. S: cabeza. I: pies.',
  ],

  version: ['Which model', 'Qué modelo'],
  version_measured: ['Measured model', 'Modelo medido'],
  version_agent: ['AI version', 'Versión de la IA'],
  version_with_modelled: ['With modelled', 'Con lo modelado'],
  version_with_inferred: ['With inferred', 'Con lo inferido'],
  version_failed: [
    'The other version of the model could not be loaded. The one on screen stays.',
    'No se pudo cargar la otra versión del modelo. Se mantiene la que está en pantalla.',
  ],
  legend_modelled: [
    'See-through, with slanted lines: modelled by the AI, not measured.',
    'Translúcido, con líneas inclinadas: modelado por la IA, no medido.',
  ],
  legend_inferred: [
    'Grey dots: inferred by the AI. The images do not confirm that it is there or how it looks.',
    'Puntos grises: inferido por la IA. Las imágenes no confirman que esté ahí ni cómo es.',
  ],
  legend_illustration: [
    'There is an illustration by the AI. It is off until you turn it on in the list.',
    'Hay una ilustración de la IA. Está desactivada hasta que la active en la lista.',
  ],
  ai_modelled: ['Modelled by the AI', 'Modelado por la IA'],
  ai_illustration: ['Illustration by the AI', 'Ilustración de la IA'],
  ai_inferred: ['Inferred by the AI', 'Inferido por la IA'],
  ai_reworked: ['Surface reworked by the AI', 'Superficie retocada por la IA'],
  ai_unused: ['A change by the AI that is not used', 'Un cambio de la IA que no se usa'],
  about_measured: ['The text below is about the measured model.', 'El texto siguiente trata del modelo medido.'],
  part_bridge: ['added joining piece', 'pieza de unión añadida'],
  part_ghost: ['added continuation', 'continuación añadida'],
  part_inferred: ['inferred part', 'parte inferida'],
  part_other: ['added piece', 'pieza añadida'],

  slices: ['Images', 'Imágenes'],
  source: ['Where this came from', 'De dónde sale'],
  slices_help: [
    'Images of the scan. Click to choose the structure at that point. The buttons move one image at a time.',
    'Imágenes del estudio. Haga clic para elegir la estructura en ese punto. Los botones avanzan de una en una.',
  ],
  planes: ['Planes', 'Planos'],
  multi: ['All three', 'Los tres'],
  axial: ['Axial', 'Axial'],
  coronal: ['Coronal', 'Coronal'],
  sagittal: ['Sagittal', 'Sagital'],
  previous: ['Previous image', 'Imagen anterior'],
  next: ['Next image', 'Imagen siguiente'],
  legend: [
    'Line: surface of the 3D model. Tint: the outline map it was built from.',
    'Línea: superficie del modelo 3D. Tono: el mapa de contornos del que se creó.',
  ],
  all_outlines: ['Outline everything shown in 3D', 'Contornear todo lo visible en 3D'],
  level: ['Level', 'Nivel de brillo'],
  window: ['Window', 'Ventana'],

  about: ['About this model', 'Sobre este modelo'],
  about_scan: ['About this scan', 'Sobre este estudio'],
  close: ['Close', 'Cerrar'],
  isolate: ['Show only this', 'Mostrar solo esto'],
  opacity: ['Opacity', 'Opacidad'],
  reasons: ['Reasons, as recorded in the report', 'Motivos, tal como figuran en el informe'],
  checks: ['Checks', 'Comprobaciones'],
  study_checks: ['Checks on the scan', 'Comprobaciones del estudio'],
  check: ['Check', 'Comprobación'],
  result: ['Result', 'Resultado'],
  recorded: ['Recorded', 'Registro'],
  english_only: ['', 'El registro técnico está solo en inglés.'],
  volume: ['Volume', 'Volumen'],
  volume_partial: ['Volume within the scan', 'Volumen dentro del estudio'],
  volume_method: [
    'voxel count × voxel volume, from the label map',
    'número de vóxeles × volumen del vóxel, del mapa de etiquetas',
  ],

  loading: ['Loading: {what}', 'Cargando: {what}'],
  loading_mb: ['{got} of {all} MB', '{got} de {all} MB'],
  failed: ['This part could not be loaded.', 'No se pudo cargar esta parte.'],
  failed_all: ['The results could not be read.', 'No se pudieron leer los resultados.'],
  no_webgl: [
    'This browser cannot draw this part. It needs WebGL 2.',
    'Este navegador no puede dibujar esta parte. Necesita WebGL 2.',
  ],
  no_model: ['There is no 3D model for this scan', 'No hay modelo 3D de este estudio'],
  no_model_reason: ['Reason recorded:', 'Motivo registrado:'],
  no_model_unknown: ['No reason was recorded.', 'No se registró ningún motivo.'],
  no_volume: ['The images are not in this folder.', 'Las imágenes no están en esta carpeta.'],
  no_labels: [
    'The label map is not in this folder. Choosing a structure by clicking on an image does not work.',
    'El mapa de etiquetas no está en esta carpeta. No se puede elegir una estructura haciendo clic en una imagen.',
  ],
  withheld: [
    'A file does not match its recorded hash and was not opened: {what}.',
    'Un archivo no coincide con su huella registrada y no se abrió: {what}.',
  ],
  other_report: [
    'The 3D model was made with a different version of this report.',
    'El modelo 3D se creó con otra versión de este informe.',
  ],
  side_unsure: [
    'The letters come from the file. A check on left and right did not pass, so R and L are marked with a question mark.',
    'Las letras vienen del archivo. Una comprobación de izquierda y derecha no se superó, por eso R y L llevan un signo de interrogación.',
  ],
  heavy: [
    '{n} triangles are visible. Above {max} this page can respond slowly. Hide some structures to speed it up.',
    'Hay {n} triángulos visibles. Por encima de {max} la página puede responder con lentitud. Oculte estructuras para agilizarla.',
  ],
  big_file: [
    'The 3D model is a large file ({mb} MB). It may be too much for this device.',
    'El modelo 3D es un archivo grande ({mb} MB). Puede ser demasiado para este dispositivo.',
  ],
  load_anyway: ['Load it', 'Cargarlo'],

  surface: ['Surface detail', 'Detalle de la superficie'],
  level_light: ['Light ({mb} MB)', 'Ligera ({mb} MB)'],
  level_medium: ['Medium ({mb} MB)', 'Media ({mb} MB)'],
  level_full: ['Full ({mb} MB)', 'Completa ({mb} MB)'],
  level_bound: [
    'Simplified surface: at most {mm} mm from the full one.',
    'Superficie simplificada: a {mm} mm como máximo de la completa.',
  ],
  level_failed: [
    'The other version of the surface could not be loaded. The one on screen stays.',
    'No se pudo cargar la otra versión de la superficie. Se mantiene la que está en pantalla.',
  ],
};

const pick = (pair, language) => pair[language === 'es' ? 1 : 0];

/** An interface text. `{name}` in it is replaced by `values.name`. */
export function ui(key, language, values = {}) {
  const text = pick(STRINGS[key], language);
  return text.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? '');
}
