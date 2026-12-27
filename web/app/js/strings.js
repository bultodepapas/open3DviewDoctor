// Every word the application adds, in one place: [English, Spanish].
//
// AWAITING REVIEW by a native speaker and by whoever approves wording.
// Not here: anything about a structure, a check, a limit or a result. Those texts come from the
// server, which takes them from the tool layer and the report.
// NOTICE_FULL is the approved text of docs/risks-and-compliance.md; it is changed there first.

export const NOTICE_FULL = [
  'open3DviewDoctor is research and educational software. It is not a medical device and has not been cleared, approved or certified by the FDA, INVIMA or any other authority, and it is not CE marked. Do not use it for diagnosis, treatment, surgical planning or any clinical decision. The 3D model is an approximate, computer-generated reconstruction. It may be incomplete or wrong, it does not look for disease, and the absence of a visible problem does not mean there is none. The original images and your clinician’s report always take priority.',
  'open3DviewDoctor es un software educativo y de investigación. No es un dispositivo médico, no ha sido autorizado, aprobado ni certificado por el INVIMA, la FDA ni ninguna otra autoridad, y no cuenta con marcado CE. No lo use para diagnóstico, tratamiento, planeación quirúrgica ni decisiones clínicas. El modelo 3D es una reconstrucción aproximada generada por computador. Puede estar incompleto o ser incorrecto, no busca enfermedades, y que no se vea un problema no significa que no exista. Las imágenes originales y el informe de su médico siempre tienen prioridad.',
];

const STRINGS = {
  product: ['open3DviewDoctor', 'open3DviewDoctor'],
  notice_short: ['For information only. Not for diagnostic use.', 'Solo informativo. No apto para uso diagnóstico.'],
  notice_title: ['Before you look at a model', 'Antes de ver un modelo'],
  notice_open: ['Read the full notice', 'Leer el aviso completo'],
  notice_close: ['I have read this', 'He leído esto'],
  skip: ['Go to the content', 'Ir al contenido'],
  language: ['Language', 'Idioma'],
  theme: ['Light or dark', 'Claro u oscuro'],
  nav: ['Pages', 'Páginas'],
  settings: ['Settings', 'Ajustes'],
  log_out: ['Log out', 'Cerrar sesión'],
  loading: ['Loading…', 'Cargando…'],
  cancel: ['Cancel', 'Cancelar'],
  yes_delete: ['Yes, delete it', 'Sí, eliminarlo'],
  no_connection: [
    'The application does not answer. Check that it is still running.',
    'La aplicación no responde. Compruebe que siga en marcha.',
  ],

  // -- the way in
  setup_title: ['Choose a password', 'Elija una contraseña'],
  setup_help: [
    'This is the first start. The terminal in which the application was started shows a one-time code.',
    'Este es el primer inicio. La terminal en la que se inició la aplicación muestra un código de un solo uso.',
  ],
  setup_code: ['Code from the terminal', 'Código de la terminal'],
  password: ['Password', 'Contraseña'],
  password_new: ['New password (10 characters or more)', 'Contraseña nueva (10 caracteres o más)'],
  password_old: ['Current password', 'Contraseña actual'],
  password_again: ['The new password once more', 'La contraseña nueva otra vez'],
  password_differs: ['The two new passwords are not the same.', 'Las dos contraseñas nuevas no son iguales.'],
  login_title: ['Log in', 'Iniciar sesión'],
  log_in: ['Log in', 'Entrar'],
  save_password: ['Save the password', 'Guardar la contraseña'],
  password_saved: ['The new password is in use.', 'La contraseña nueva ya está en uso.'],

  // -- upload
  upload_title: ['Add an exam', 'Añadir un examen'],
  upload_whose: [
    'Only your own studies, public data sets and test objects. Do not upload the study of another person: removing what identifies a person is not built yet.',
    'Solo estudios propios, conjuntos de datos públicos y objetos de prueba. No suba el estudio de otra persona: todavía no existe la función que elimina los datos que identifican.',
  ],
  upload_what: [
    'A ZIP, a folder with DICOM files, or one NIfTI file. The files stay on this server.',
    'Un ZIP, una carpeta con archivos DICOM o un archivo NIfTI. Los archivos se quedan en este servidor.',
  ],
  upload_limits: ['At most {files} files and {size}.', 'Como máximo {files} archivos y {size}.'],
  drop_here: ['Drop a file or a folder here', 'Suelte aquí un archivo o una carpeta'],
  choose_files: ['Choose files', 'Elegir archivos'],
  choose_folder: ['Choose a folder', 'Elegir una carpeta'],
  chosen: ['Chosen: {files} files, {size}', 'Elegidos: {files} archivos, {size}'],
  chosen_one: ['Chosen: one file, {size}', 'Elegido: un archivo, {size}'],
  one_at_a_time: [
    'Several ZIP or NIfTI files at once are not one study. Choose one of them, or a folder with DICOM files.',
    'Varios archivos ZIP o NIfTI a la vez no son un estudio. Elija uno, o una carpeta con archivos DICOM.',
  ],
  whose: ['Whose images are these?', '¿De quién son estas imágenes?'],
  kind_personal: ['Mine', 'Mías'],
  kind_public: ['From a public data set', 'De un conjunto de datos público'],
  kind_synthetic: ['Made by software', 'Creadas por software'],
  which_scan: ['What kind of scan is it? A NIfTI file does not say.', '¿Qué tipo de estudio es? Un archivo NIfTI no lo dice.'],
  scan_CT: ['CT', 'TC (tomografía)'],
  scan_MR: ['MRI', 'RM (resonancia)'],
  statement: [
    'I may use these images, and they are not another person’s private study.',
    'Puedo usar estas imágenes y no son el estudio privado de otra persona.',
  ],
  upload_start: ['Upload and build the 3D model', 'Subir y crear el modelo 3D'],
  uploading: ['Uploading: {done} of {all}', 'Subiendo: {done} de {all}'],
  upload_keep_open: ['Keep this page open until the upload ends.', 'Mantenga abierta esta página hasta que termine la subida.'],
  upload_failed: ['The upload did not finish. Nothing was kept.', 'La subida no terminó. No se guardó nada.'],
  example_title: ['No images at hand?', '¿No tiene imágenes a mano?'],
  example_help: [
    'A test object made by software goes through the same steps, except that no segmentation model runs.',
    'Un objeto de prueba creado por software pasa por los mismos pasos, salvo que no se ejecuta ningún modelo de segmentación.',
  ],
  example_add: ['Add a test object', 'Añadir un objeto de prueba'],

  // -- who is using this
  mode_title: ['Who is using this?', '¿Quién usa esto?'],
  mode_patient: ['I am looking at my own exams', 'Quiero ver mis propios exámenes'],
  mode_patient_help: [
    'Your exams in one list, each with its 3D model and an explanation in plain words. The technical details are one step away.',
    'Sus exámenes en una lista, cada uno con su modelo 3D y una explicación en palabras sencillas. Los detalles técnicos están a un paso.',
  ],
  mode_professional: ['I am a medical professional', 'Soy profesional de la salud'],
  mode_professional_help: [
    'Exams sorted by patient, in tables that can be searched. The report and the measured numbers come first.',
    'Exámenes ordenados por paciente, en tablas en las que se puede buscar. Primero están el informe y las medidas.',
  ],
  mode_later: ['You can change this at any time in the settings.', 'Puede cambiarlo en cualquier momento en los ajustes.'],
  mode_nothing_lost: [
    'This only changes what the pages show first. Exams, names, notes and patients stay as they are.',
    'Esto solo cambia lo que las páginas muestran primero. Los exámenes, los nombres, las notas y los pacientes no cambian.',
  ],

  // -- lists of exams
  my_exams: ['My exams', 'Mis exámenes'],
  back_mine: ['Back to my exams', 'Volver a mis exámenes'],
  studies_none: ['There are no exams here yet. Add the first one.', 'Todavía no hay exámenes. Añada el primero.'],
  study: ['Exam {n}', 'Examen {n}'],
  sort: ['Sort by', 'Ordenar por'],
  sort_exam: ['Date of the exam', 'Fecha del examen'],
  sort_added: ['Last added', 'Últimos añadidos'],
  sort_state: ['State', 'Estado'],
  series_n: ['{n} series', '{n} series'],
  series_1: ['1 series', '1 serie'],
  short_personal: ['Own', 'Propio'],
  short_public: ['Public example', 'Ejemplo público'],
  short_synthetic: ['Test object', 'Objeto de prueba'],
  edit: ['Edit', 'Editar'],
  edit_title: ['Name and note', 'Nombre y nota'],
  name: ['Name', 'Nombre'],
  name_optional: ['Name for this exam (optional)', 'Nombre para este examen (opcional)'],
  name_help: [
    'Your own words, to find it again. Without a name the list says what kind of scan it is and when it was made.',
    'Con sus propias palabras, para encontrarlo después. Sin nombre, la lista dice qué tipo de estudio es y cuándo se hizo.',
  ],
  name_help_professional: [
    'Your own words, to find it again. Better without the name of a person.',
    'Con sus propias palabras, para encontrarlo después. Mejor sin el nombre de una persona.',
  ],
  note: ['Note', 'Nota'],
  own_words_stay: [
    'The name and the note stay on this server. They are not sent to a language model.',
    'El nombre y la nota se quedan en este servidor. No se envían a ningún modelo de lenguaje.',
  ],
  whose_other: ['These are not images of me', 'Estas imágenes no son mías'],

  // -- patients of a professional
  patients: ['Patients', 'Pacientes'],
  patient: ['Patient', 'Paciente'],
  back_patients: ['Back to the patients', 'Volver a los pacientes'],
  patients_none: ['There are no patients and no exams yet.', 'Todavía no hay pacientes ni exámenes.'],
  patients_none_help: [
    'Make a patient first and add exams there, or add an exam and sort it later.',
    'Cree primero un paciente y añada ahí los exámenes, o añada un examen y ordénelo después.',
  ],
  patient_new: ['New patient', 'Paciente nuevo'],
  patient_label: ['Label', 'Etiqueta'],
  patient_example: ['For example A-014 or J. R.', 'Por ejemplo A-014 o J. R.'],
  patient_label_help: [
    'A code or initials are better than a full name: whoever opens this page can read it.',
    'Es mejor un código o unas iniciales que un nombre completo: quien abra esta página podrá leerlo.',
  ],
  patient_rename: ['Rename', 'Cambiar la etiqueta'],
  patient_delete: ['Delete this patient', 'Eliminar este paciente'],
  patient_delete_ask: ['Delete the patient “{label}”?', '¿Eliminar el paciente «{label}»?'],
  patient_delete_empty: ['No exam belongs to this patient. Only the label goes.', 'Este paciente no tiene exámenes. Solo se elimina la etiqueta.'],
  patient_delete_has: ['These exams belong to this patient:', 'Estos exámenes son de este paciente:'],
  patient_delete_fate: ['What happens to them?', '¿Qué pasa con ellos?'],
  patient_delete_keep: ['Keep them, without a patient', 'Conservarlos, sin paciente'],
  patient_delete_delete: [
    'Delete them too, with their images, models, reports and pictures. This cannot be undone.',
    'Eliminarlos también, con sus imágenes, modelos, informes y vistas. No se puede deshacer.',
  ],
  patient_delete_yes: ['Delete the patient', 'Eliminar el paciente'],
  patient_none: ['No patient yet', 'Sin paciente todavía'],
  patient_none_help: ['Use “Edit” to say whose exam it is.', 'Use «Editar» para indicar de quién es el examen.'],
  patient_empty: ['This patient has no exams yet.', 'Este paciente todavía no tiene exámenes.'],
  exams_n: ['{n} exams', '{n} exámenes'],
  exams_1: ['1 exam', '1 examen'],
  search: ['Search patients, names and notes', 'Buscar pacientes, nombres y notas'],
  search_none: ['Nothing here fits this search.', 'Nada coincide con esta búsqueda.'],
  every_kind: ['All', 'Todos'],
  keys_help: [
    'The arrow keys go from line to line, Enter opens.',
    'Las flechas pasan de una línea a otra; Intro abre.',
  ],
  col_exam: ['Exam', 'Examen'],
  col_kind: ['Kind of scan', 'Tipo de estudio'],
  col_part: ['Body part', 'Parte del cuerpo'],
  col_date: ['Date', 'Fecha'],
  col_series: ['Series', 'Series'],
  col_whose: ['Images', 'Imágenes'],
  col_result: ['Model', 'Modelo'],

  // -- what the codes in the files mean (src/trasluz/ingest/about.py)
  image_CT: ['CT', 'TC'],
  image_MR: ['MRI', 'Resonancia'],
  image_XR: ['X-ray', 'Radiografía'],
  image_MG: ['Mammogram', 'Mamografía'],
  image_US: ['Ultrasound', 'Ecografía'],
  image_PT: ['PET', 'PET'],
  image_NM: ['Nuclear medicine', 'Medicina nuclear'],
  part_head: ['Head', 'Cabeza'],
  part_face: ['Face', 'Cara'],
  part_neck: ['Neck', 'Cuello'],
  part_head_neck: ['Head and neck', 'Cabeza y cuello'],
  part_chest: ['Chest', 'Tórax'],
  part_heart: ['Heart', 'Corazón'],
  part_breast: ['Breast', 'Mama'],
  part_abdomen: ['Abdomen', 'Abdomen'],
  part_pelvis: ['Pelvis', 'Pelvis'],
  part_abdomen_pelvis: ['Abdomen and pelvis', 'Abdomen y pelvis'],
  part_chest_abdomen: ['Chest and abdomen', 'Tórax y abdomen'],
  part_trunk: ['Chest, abdomen and pelvis', 'Tórax, abdomen y pelvis'],
  part_whole_body: ['Whole body', 'Cuerpo entero'],
  part_spine: ['Spine', 'Columna'],
  part_spine_neck: ['Spine, neck', 'Columna, cuello'],
  part_spine_chest: ['Spine, upper back', 'Columna, parte alta de la espalda'],
  part_spine_low: ['Spine, lower back', 'Columna, parte baja de la espalda'],
  part_sacrum: ['Spine, base', 'Columna, base'],
  clinical_spine_neck: ['Cervical spine', 'Columna cervical'],
  clinical_spine_chest: ['Thoracic spine', 'Columna dorsal'],
  clinical_spine_low: ['Lumbar spine', 'Columna lumbar'],
  clinical_sacrum: ['Sacrum', 'Sacro'],
  part_shoulder: ['Shoulder', 'Hombro'],
  part_arm: ['Arm', 'Brazo'],
  part_elbow: ['Elbow', 'Codo'],
  part_wrist: ['Wrist', 'Muñeca'],
  part_hand: ['Hand', 'Mano'],
  part_hip: ['Hip', 'Cadera'],
  part_leg: ['Leg', 'Pierna'],
  part_knee: ['Knee', 'Rodilla'],
  part_ankle: ['Ankle', 'Tobillo'],
  part_foot: ['Foot', 'Pie'],

  state_uploading: ['Uploading', 'Subiendo'],
  state_queued: ['Waiting', 'En espera'],
  state_running: ['Being built', 'En proceso'],
  state_complete: ['Ready', 'Listo'],
  state_stopped: ['Stopped by a check', 'Detenido por una comprobación'],
  state_refused: ['Not built', 'No se creó'],
  state_failed: ['Failed', 'Falló'],
  state_cancelled: ['Cancelled', 'Cancelado'],
  queue_ahead: ['Jobs before this one: {n}.', 'Trabajos antes que este: {n}.'],
  queue_next: ['It is next.', 'Es el siguiente.'],
  progress_title: ['Building the 3D model', 'Creando el modelo 3D'],
  progress_leave: ['You can close this page. The work goes on.', 'Puede cerrar esta página. El trabajo continúa.'],
  progress_since: ['Running for {time}', 'En marcha desde hace {time}'],
  stage_read: ['Read the images and check their geometry', 'Leer las imágenes y comprobar su geometría'],
  stage_segment: ['Find the outlines of the structures', 'Hallar los contornos de las estructuras'],
  stage_surface: ['Make the surfaces', 'Crear las superficies'],
  stage_check: ['Check the model against the images', 'Comprobar el modelo con las imágenes'],
  stage_levels: ['Make lighter versions and compare them with the model', 'Crear versiones más ligeras y compararlas con el modelo'],
  stage_export: ['Write the files', 'Escribir los archivos'],
  stage_pictures: ['Make the pictures', 'Crear las imágenes del modelo'],
  stage_done: ['done', 'hecho'],
  stage_now: ['now', 'ahora'],
  stage_later: ['not yet', 'pendiente'],
  stage_not: ['not reached', 'no se alcanzó'],
  job_cancel: ['Stop this job', 'Detener este trabajo'],
  job_again: ['Try again', 'Intentar de nuevo'],
  study_delete: ['Delete this exam', 'Eliminar este examen'],
  study_delete_ask: [
    'Delete the images, the model, the report and the pictures of this exam? This cannot be undone.',
    '¿Eliminar las imágenes, el modelo, el informe y las vistas de este examen? No se puede deshacer.',
  ],
  added: ['added {when}', 'añadido: {when}'],
  why: ['Why', 'Por qué'],
  next_step: ['What to do now', 'Qué hacer ahora'],
  know_first: ['Know this about the model ({n})', 'Tenga esto en cuenta sobre el modelo ({n})'],

  // -- result page
  tab_model: ['Model and images', 'Modelo e imágenes'],
  tab_images: ['Images', 'Imágenes'],
  tab_report: ['Report', 'Informe'],
  tab_pictures: ['Pictures', 'Vistas'],
  tab_files: ['Files', 'Archivos'],
  tab_details: ['Details and files', 'Detalles y archivos'],
  ask: ['Ask', 'Preguntar'],
  viewer_frame: ['Viewer: 3D model and images', 'Visor: modelo 3D e imágenes'],
  summary: ['Summary', 'Resumen'],
  limits: ['Limits', 'Límites'],
  not_assessed: ['Not assessed', 'No se evaluó'],
  study_checks: ['Checks of the scan as a whole', 'Comprobaciones del estudio en conjunto'],
  structures: ['Structures', 'Estructuras'],
  col_structure: ['Structure', 'Estructura'],
  col_state: ['State', 'Estado'],
  col_tier: ['How it was made', 'Cómo se creó'],
  col_reasons: ['Reasons', 'Motivos'],
  col_checks: ['Checks', 'Comprobaciones'],
  best_tier: ['Best this scan allows', 'Lo mejor que permite este estudio'],
  measurements: ['Measurements', 'Mediciones'],
  measurements_show: ['Show measurements', 'Mostrar mediciones'],
  measurements_where: ['The numbers of each structure are in the table.', 'Las medidas de cada estructura están en la tabla.'],
  col_numbers: ['Measurements', 'Mediciones'],
  measurements_none: ['The report has no measurements to state.', 'El informe no tiene mediciones que mostrar.'],

  pictures_none: ['There are no pictures.', 'No hay vistas.'],
  pictures_running: ['The pictures are being made.', 'Se están creando las vistas.'],
  pictures_no_blender: [
    'No pictures were made: Blender is not installed where the application runs. The model, the images and the report do not need it.',
    'No se crearon vistas: Blender no está instalado donde se ejecuta la aplicación. El modelo, las imágenes y el informe no lo necesitan.',
  ],
  pictures_renderer_error: [
    'Some pictures could not be made. The model, the images and the report are not affected.',
    'Algunas vistas no se pudieron crear. El modelo, las imágenes y el informe no se ven afectados.',
  ],
  pictures_interrupted: [
    'The application was stopped before the pictures were ready. The model is complete.',
    'La aplicación se detuvo antes de que las vistas estuvieran listas. El modelo está completo.',
  ],
  pictures_cancelled: [
    'The pictures were cancelled. The model is complete.',
    'Se canceló la creación de las vistas. El modelo está completo.',
  ],
  picture_waiting: ['Ordered. It appears here when it is ready.', 'Solicitada. Aparecerá aquí cuando esté lista.'],
  picture_save: ['Save', 'Guardar'],
  picture_hidden: ['Left out of these pictures: {n}', 'No aparecen en estas vistas: {n}'],
  picture_no_marks: [
    'Drawn without the mark for their state or for the edge of the scan: {n}',
    'Dibujadas sin la marca de su estado o del borde del estudio: {n}',
  ],
  drawing_still: ['Pictures from fixed sides', 'Vistas desde lados fijos'],
  drawing_context: ['Chosen structures in context', 'Estructuras elegidas en contexto'],
  drawing_turntable: ['The model turning', 'El modelo girando'],

  // -- the agent's work on the model (decision 30)
  modelling_is_off: ['AI work on the model: off', 'Trabajo de la IA en el modelo: desactivado'],
  modelling_is_on: ['AI work on the model: on', 'Trabajo de la IA en el modelo: activado'],
  modelling_switch: ['Let the AI agent work on copies of this model', 'Permitir que el agente de IA trabaje en copias de este modelo'],
  modelling_not_better: [
    'This is not a way to a more accurate model. In our tests on public scans, the AI version was practically as close to the truth as the measured model.',
    'Esto no es un camino hacia un modelo más exacto. En nuestras pruebas con estudios públicos, la versión de la IA quedó prácticamente igual de cerca de la realidad que el modelo medido.',
  ],
  modelling_for: [
    'It is for joining the pieces of one structure, drawing a tube or a continuation when you ask for it, and cleaner surfaces.',
    'Sirve para unir las piezas de una misma estructura, dibujar un tubo o una continuación cuando usted lo pida y obtener superficies más limpias.',
  ],
  modelling_marked: [
    'Scripts compare every change with the scan. A shape that they do not confirm as measured is marked as modelled by the AI, or is not used. The measured model stays as it is and is shown first.',
    'Unos programas comparan cada cambio con el estudio. Una forma que no confirman como medida se marca como modelada por la IA, o no se usa. El modelo medido no cambia y se muestra primero.',
  ],
  modelling_sent: [
    'The provider of the chat then also receives numbers about the shapes, such as distances between slices and the results of the checks. A second agent at the same provider looks at the result. It can only take changes away.',
    'El proveedor del chat recibe entonces también números sobre las formas, como distancias entre cortes y resultados de las comprobaciones. Un segundo agente del mismo proveedor revisa el resultado. Solo puede quitar cambios.',
  ],
  modelling_no_scripts: [
    'Scripts that the AI writes itself cannot run on this machine, because the closed space for them cannot be made here. They are refused. The ready-made operations work.',
    'Los programas que escribe la propia IA no se pueden ejecutar en esta máquina, porque aquí no se puede crear el espacio cerrado que necesitan. Se rechazan. Las operaciones ya preparadas sí funcionan.',
  ],
  modelling_new_chat: ['Changing this ends the present conversation.', 'Al cambiar esto termina la conversación actual.'],
  version: ['AI version', 'Versión de la IA'],
  version_pictures: [
    'The pictures and the video show the measured model, not the AI version.',
    'Las vistas y el video muestran el modelo medido, no la versión de la IA.',
  ],
  version_correct: ['Ask the AI for the corrections', 'Pedir las correcciones a la IA'],
  version_correct_ask: [
    'The second agent asked for corrections. Please look at what it asked for, make the corrections and hand in again.',
    'El segundo agente pidió correcciones. Mire qué pidió, haga las correcciones y entregue de nuevo.',
  ],
  audit_running: ['A second agent is checking the AI version…', 'Un segundo agente está revisando la versión de la IA…'],
  audit_not_finished: [
    'The check by the second agent did not finish.',
    'La revisión del segundo agente no terminó.',
  ],
  audit_stopped: ['The check by the second agent was stopped.', 'Se detuvo la revisión del segundo agente.'],
  audit_interrupted: [
    'The application was stopped during the check by the second agent.',
    'La aplicación se detuvo durante la revisión del segundo agente.',
  ],
  audit_again: ['Check it again', 'Revisarla de nuevo'],

  files_help: [
    'These files hold facts about the study. Whoever has them can see it.',
    'Estos archivos contienen datos del estudio. Quien los tenga podrá verlo.',
  ],
  'file_model.glb': ['Measured 3D model (GLB)', 'Modelo 3D medido (GLB)'],
  'file_model-agent.glb': [
    'AI version of the 3D model, with parts that may be modelled and not measured (GLB)',
    'Versión de la IA del modelo 3D, con partes que pueden ser modeladas y no medidas (GLB)',
  ],
  'file_model-agent-illustrations.glb': [
    'Illustrations by the AI beyond the edge of the scan. Not the anatomy of the scanned person (GLB)',
    'Ilustraciones de la IA más allá del borde del estudio. No es la anatomía de la persona del estudio (GLB)',
  ],
  'file_agent-model.json': [
    'What the AI changed in its version, and what the checks said (JSON)',
    'Qué cambió la IA en su versión y qué dijeron las comprobaciones (JSON)',
  ],
  'file_fidelity-report.json': ['Fidelity report (JSON)', 'Informe de fidelidad (JSON)'],
  'file_pictures.zip': ['Pictures (ZIP)', 'Vistas (ZIP)'],
  save_file: ['Download', 'Descargar'],
  record: ['Time used, in seconds, on this machine', 'Tiempo usado, en segundos, en esta máquina'],

  // -- chat
  chat_title: ['Ask about this model', 'Preguntar sobre este modelo'],
  chat_close: ['Close', 'Cerrar'],
  chat_is_ai: [
    'A language model answers. It sees the report, not the images. It can be wrong.',
    'Responde un modelo de lenguaje. Ve el informe, no las imágenes. Puede equivocarse.',
  ],
  chat_no_provider: [
    'No provider is set up, so there is nobody to ask. Everything else on this page works without one.',
    'No hay un proveedor configurado, así que no hay a quién preguntar. Todo lo demás en esta página funciona sin él.',
  ],
  chat_no_agent: [
    'The chat is not installed here. Everything else on this page works without it.',
    'El chat no está instalado aquí. Todo lo demás en esta página funciona sin él.',
  ],
  chat_to_settings: ['Open the settings', 'Abrir los ajustes'],
  chat_no_result: ['There is no report to ask about.', 'No hay un informe sobre el que preguntar.'],
  chat_provider_not_for_personal: [
    'This provider may only receive public data and test objects. Choose another one in the settings to ask about your own study.',
    'Este proveedor solo puede recibir datos públicos y objetos de prueba. Elija otro en los ajustes para preguntar sobre su propio estudio.',
  ],
  consent_title: ['What leaves this server', 'Qué sale de este servidor'],
  consent_receiver: ['Receiver: {who}', 'Destinatario: {who}'],
  consent_sent: [
    'Sent: what you write, and facts from the report: names of structures, their states, the checks, and measurements if the question needs them. These are health data.',
    'Se envía: lo que usted escribe y datos del informe: nombres de estructuras, sus estados, las comprobaciones y las mediciones si la pregunta las necesita. Son datos de salud.',
  ],
  consent_kept: [
    'Never sent: the images, the 3D model, the pictures, names, dates and numbers from the files.',
    'Nunca se envía: las imágenes, el modelo 3D, las vistas, ni los nombres, fechas y números de los archivos.',
  ],
  consent_minors: ['Do not allow this for the study of a minor.', 'No lo permita para el estudio de un menor de edad.'],
  consent_preview: ['See the facts that are sent first', 'Ver los datos que se envían primero'],
  consent_tick: ['I allow this for this study and this receiver.', 'Lo permito para este estudio y este destinatario.'],
  consent_go: ['Start', 'Empezar'],
  chat_message: ['Your question', 'Su pregunta'],
  chat_send: ['Send', 'Enviar'],
  chat_new: ['New conversation', 'Conversación nueva'],
  chat_not_kept: [
    'The conversation is not saved. It ends when the application stops.',
    'La conversación no se guarda. Termina cuando se detiene la aplicación.',
  ],
  chat_level: ['Answers for', 'Respuestas para'],
  chat_patient: ['Everybody', 'Todo público'],
  chat_clinician: ['Clinicians', 'Personal clínico'],
  chat_you: ['You', 'Usted'],
  chat_ai: ['Language model', 'Modelo de lenguaje'],
  chat_busy: ['Working on it…', 'Trabajando en ello…'],
  chat_mark: [
    'The automatic check could not confirm part of this answer. Compare it with the report.',
    'La comprobación automática no pudo confirmar parte de esta respuesta. Compárela con el informe.',
  ],
  chat_withheld: [
    'An answer was withheld: it did not pass the automatic check. The report has the approved text.',
    'Se retuvo una respuesta: no pasó la comprobación automática. El informe tiene el texto aprobado.',
  ],
  chat_held: [
    'An answer quotes a text that nobody has approved yet. It appears once you have read that text and approved it.',
    'Una respuesta cita un texto que nadie ha aprobado todavía. Aparecerá cuando usted lea ese texto y lo apruebe.',
  ],
  chat_goes_to: [
    'What you write here is sent to {who}. Do not write names, dates or the words of a medical report.',
    'Lo que escriba aquí se envía a {who}. No escriba nombres, fechas ni frases de un informe médico.',
  ],
  chat_retry: ['Try again', 'Intentar de nuevo'],
  chat_example_1: ['What does this model show?', '¿Qué muestra este modelo?'],
  chat_example_2: ['What should I be careful about?', '¿Con qué debo tener cuidado?'],
  chat_example_3: ['Make a picture from the front.', 'Haga una vista desde delante.'],
  tool_looked: ['Looked up: {what}', 'Consultó: {what}'],
  tool_list_studies: ['which study this is', 'qué estudio es este'],
  tool_list_series: ['the image series', 'las series de imágenes'],
  tool_get_report: ['the report', 'el informe'],
  tool_get_report_text: ['the approved text', 'el texto aprobado'],
  tool_describe_structure: ['one structure', 'una estructura'],
  tool_render_view: ['pictures from fixed sides', 'vistas desde lados fijos'],
  tool_render_context: ['pictures of chosen structures', 'vistas de estructuras elegidas'],
  tool_render_turntable: ['a video of the model turning', 'un video del modelo girando'],
  tool_render_status: ['the state of a picture', 'el estado de una vista'],
  tool_explain_request: ['the rules for a text', 'las reglas para un texto'],
  tool_explain_submit: ['the check of a text', 'la comprobación de un texto'],
  tool_get_skills: ['its instructions', 'sus instrucciones'],
  tool_worked: ['On copies of the model: {what}', 'En copias del modelo: {what}'],
  tool_model_open: ['opened its workspace', 'abrió su espacio de trabajo'],
  tool_model_operations: ['read the list of operations', 'leyó la lista de operaciones'],
  tool_model_apply: ['tried an operation, and the scripts checked it', 'probó una operación y los programas la comprobaron'],
  tool_model_script: ['a script of its own', 'un programa propio'],
  tool_model_verify: ['had every change measured again', 'pidió medir de nuevo cada cambio'],
  tool_model_undo: ['took a change back', 'deshizo un cambio'],
  tool_model_submit: ['handed in its version', 'entregó su versión'],
  tool_model_status: ['looked at the state of its work', 'miró el estado de su trabajo'],
  tool_other: ['another tool', 'otra herramienta'],
  approval_title: ['May this be made?', '¿Se puede crear esto?'],
  approval_script: ['May this script of the AI run?', '¿Puede ejecutarse este programa de la IA?'],
  approval_script_help: [
    'It runs in a closed space without a network. It gets the outlines and surfaces of these structures, not the images. Its result is checked like any other change.',
    'Se ejecuta en un espacio cerrado y sin red. Recibe los contornos y las superficies de estas estructuras, no las imágenes. Su resultado se comprueba como cualquier otro cambio.',
  ],
  approval_script_code: ['The script', 'El programa'],
  approval_on: ['Works on: {what}', 'Trabaja en: {what}'],
  approval_only_test: ['Only a test: it changes nothing.', 'Solo una prueba: no cambia nada.'],
  approval_submit: ['May this version be handed in?', '¿Se puede entregar esta versión?'],
  approval_submit_help: [
    'An AI version of the model is written beside the measured one, and a second agent checks it. The measured model does not change.',
    'Se guarda una versión de la IA junto al modelo medido, y un segundo agente la revisa. El modelo medido no cambia.',
  ],
  approval_views: ['From: {what}', 'Desde: {what}'],
  approval_focus: ['Drawn solid: {what}', 'En primer plano: {what}'],
  approval_hide: ['Left out: {what}', 'Sin mostrar: {what}'],
  approval_yes: ['Approve', 'Aprobar'],
  approval_no: ['Decline', 'Rechazar'],
  approval_approved: ['You approved this.', 'Usted aprobó esto.'],
  approval_declined: ['You declined this.', 'Usted rechazó esto.'],
  approval_over: ['No longer open.', 'Ya no está pendiente.'],
  view_anterior: ['front', 'delante'],
  view_posterior: ['back', 'atrás'],
  view_left: ['the patient’s left', 'la izquierda del paciente'],
  view_right: ['the patient’s right', 'la derecha del paciente'],
  view_superior: ['above', 'arriba'],
  view_inferior: ['below', 'abajo'],
  view_standard: ['front, back, left and right', 'delante, atrás, izquierda y derecha'],
  view_all: ['all six sides', 'los seis lados'],
  view_short: ['a short turn', 'un giro corto'],
  view_full: ['a smooth turn, which takes longer', 'un giro más suave, que tarda más'],
  text_title: ['A text waits for you', 'Un texto espera su revisión'],

  // -- settings
  here_title: ['What this installation can do', 'Qué puede hacer esta instalación'],
  here_segmentation_yes: ['Segmentation model: set up.', 'Modelo de segmentación: configurado.'],
  here_segmentation_no: [
    'Segmentation model: not set up. Only test objects can be built.',
    'Modelo de segmentación: sin configurar. Solo se pueden crear objetos de prueba.',
  ],
  here_blender_yes: ['Blender: found. Every model gets pictures.', 'Blender: encontrado. Cada modelo recibe vistas.'],
  here_blender_no: ['Blender: not found. Models are built without pictures.', 'Blender: no encontrado. Los modelos se crean sin vistas.'],
  here_disk: ['Free space: {size}', 'Espacio libre: {size}'],
  provider_title: ['Provider for the chat', 'Proveedor para el chat'],
  provider_help: [
    'Optional. It answers questions about a finished model. It never builds a model, measures or decides anything about the images.',
    'Opcional. Responde preguntas sobre un modelo terminado. Nunca crea un modelo, ni mide, ni decide nada sobre las imágenes.',
  ],
  provider: ['Provider', 'Proveedor'],
  provider_none: ['None', 'Ninguno'],
  provider_anthropic: ['Anthropic', 'Anthropic'],
  provider_openai: ['OpenAI', 'OpenAI'],
  provider_deepseek: ['DeepSeek (public data and test objects only)', 'DeepSeek (solo datos públicos y objetos de prueba)'],
  provider_openai_compatible: ['Another server with the same interface as OpenAI', 'Otro servidor con la misma interfaz que OpenAI'],
  provider_standin: ['Stand-in, for tests: a program on this machine answers', 'Sustituto, para pruebas: responde un programa en esta máquina'],
  about_anthropic: [
    'claude-opus-5-6 and claude-fable-5-2 need an account with 30-day data retention. Under zero retention, use claude-sonnet-5-6 or claude-haiku-5-5.',
    'claude-opus-5-6 y claude-fable-5-2 necesitan una cuenta con retención de datos de 30 días. Con retención cero, use claude-sonnet-5-6 o claude-haiku-5-5.',
  ],
  about_deepseek: [
    'With this provider the chat is refused for a study marked as your own. Nothing of it is sent.',
    'Con este proveedor se rechaza el chat sobre un estudio marcado como propio. No se envía nada de él.',
  ],
  model: ['Model name', 'Nombre del modelo'],
  base_url: ['Address of the server', 'Dirección del servidor'],
  api_key: ['API key', 'Clave de API'],
  key_is_set: ['A key is stored. It ends in {end}.', 'Hay una clave guardada. Termina en {end}.'],
  key_is_set_short: ['A key is stored.', 'Hay una clave guardada.'],
  key_keep: ['Leave this empty to keep it.', 'Deje esto vacío para conservarla.'],
  key_where: [
    'The key stays in a file on this server that only the application’s user can read. No page shows it again.',
    'La clave queda en un archivo de este servidor que solo puede leer el usuario de la aplicación. Ninguna página la vuelve a mostrar.',
  ],
  save: ['Save', 'Guardar'],
  saved: ['Saved.', 'Guardado.'],
  test: ['Test the connection', 'Probar la conexión'],
  testing: ['Testing…', 'Probando…'],
  test_ok: ['The provider answers.', 'El proveedor responde.'],
  test_failed: ['The provider does not answer as it should.', 'El proveedor no responde como debería.'],
  forget: ['Remove the provider and its key', 'Quitar el proveedor y su clave'],
  password_title: ['Password', 'Contraseña'],

  // -- why something was not done. The codes are the server's.
  error_other: ['That did not work ({code}).', 'Eso no funcionó ({code}).'],
  error_wrong_password: ['That is not right.', 'No es correcto.'],
  error_too_many_tries: ['Too many wrong tries. Wait {seconds} seconds.', 'Demasiados intentos fallidos. Espere {seconds} segundos.'],
  error_password_length: ['The password needs 10 characters or more.', 'La contraseña necesita 10 caracteres o más.'],
  error_text_too_long: ['That is too long. At most {most} characters.', 'Es demasiado largo. Como máximo {most} caracteres.'],
  error_label_missing: ['Write a label.', 'Escriba una etiqueta.'],
  error_patient_has_studies: ['This patient has exams. Say what happens to them.', 'Este paciente tiene exámenes. Indique qué pasa con ellos.'],
  error_wrong_state: ['The study has changed in the meantime. Look at it again.', 'El estudio cambió mientras tanto. Vuelva a mirarlo.'],
  error_not_found: ['It does not exist, or not any more.', 'No existe, o ya no existe.'],
  error_too_many_files: ['There are more files than one study may have.', 'Hay más archivos de los que puede tener un estudio.'],
  error_too_large: ['The files are larger than one study may be.', 'Los archivos superan el tamaño permitido para un estudio.'],
  error_disk_full: ['There is not enough free space on the server.', 'No hay suficiente espacio libre en el servidor.'],
  error_incomplete: ['Not every file arrived. Upload the study again.', 'No llegaron todos los archivos. Suba el estudio de nuevo.'],
  error_cut_short: ['The connection broke during the upload.', 'La conexión se cortó durante la subida.'],
  error_not_uploading: ['This upload is over. Start a new one.', 'Esta subida ya terminó. Empiece otra.'],
  error_key_missing: ['This provider needs an API key.', 'Este proveedor necesita una clave de API.'],
  error_key_malformed: ['This does not look like an API key.', 'Esto no parece una clave de API.'],
  error_model_missing: ['Give the name of a model.', 'Escriba el nombre de un modelo.'],
  error_address_malformed: ['This is not a complete web address.', 'Esta no es una dirección web completa.'],
  error_address_not_encrypted: [
    'Outside your own network the address must start with https.',
    'Fuera de su propia red, la dirección debe empezar por https.',
  ],
  error_settings_do_not_work: ['The provider cannot be used with these settings.', 'El proveedor no se puede usar con estos ajustes.'],
  error_no_provider: ['No provider is available.', 'No hay un proveedor disponible.'],
  error_provider_changed: ['The provider has changed. Look at what it says now.', 'El proveedor cambió. Mire lo que dice ahora.'],
  error_busy: ['The last question is still being answered.', 'Todavía se está respondiendo la pregunta anterior.'],
  error_unknown_approval: ['This question is no longer open.', 'Esta pregunta ya no está pendiente.'],
  error_audit_running: [
    'The second agent is still checking the last version. Approve this once it has finished.',
    'El segundo agente todavía revisa la última versión. Apruebe esto cuando termine.',
  ],
  error_no_chat: ['The conversation has ended. Start a new one.', 'La conversación terminó. Empiece otra.'],

  // -- why a job ended without a model
  job_interrupted: [
    'The application was stopped while this job ran. It was not started again by itself.',
    'La aplicación se detuvo mientras se hacía este trabajo. No se reinició por sí solo.',
  ],
  job_crashed: ['The program that did this job ended unexpectedly.', 'El programa que hacía este trabajo terminó de forma inesperada.'],
  job_segmentation_unavailable: [
    'No segmentation model is set up where the application runs, so the outlines could not be found.',
    'No hay un modelo de segmentación configurado donde se ejecuta la aplicación, así que no se pudieron hallar los contornos.',
  ],
  job_study_unreadable: [
    'The files could not be read as medical images. Check that the upload is a complete export with DICOM files, or one NIfTI file.',
    'Los archivos no se pudieron leer como imágenes médicas. Compruebe que sea una exportación completa con archivos DICOM, o un archivo NIfTI.',
  ],
  job_task_does_not_fit: [
    'The images are of another kind than was stated. Upload them again and choose the other kind.',
    'Las imágenes son de otro tipo que el indicado. Súbalas de nuevo y elija el otro tipo.',
  ],
  job_other: [
    'The job ended with an error, which is recorded on the server.',
    'El trabajo terminó con un error, que quedó registrado en el servidor.',
  ],
  after_stop: ['Run it again anyway', 'Ejecutarlo de nuevo de todos modos'],
  after_stop_ask: [
    'A check stopped this study. The same files give the same answer unless the software has changed since. The new run makes every check again, and the present report is deleted. Run it?',
    'Una comprobación detuvo este estudio. Los mismos archivos dan la misma respuesta, salvo que el software haya cambiado desde entonces. La nueva ejecución repite todas las comprobaciones y el informe actual se elimina. ¿Ejecutarlo?',
  ],
  after_stop_yes: ['Yes, run it', 'Sí, ejecutarlo'],
  job_detail: ['For whoever runs the server: {detail}', 'Para quien administra el servidor: {detail}'],
};

let language = 0;

/** 'en' or 'es'. */
export const setLanguage = (name) => { language = name === 'es' ? 1 : 0; };
export const languageName = () => ['en', 'es'][language];

export const has = (key) => Object.hasOwn(STRINGS, key);

export function t(key, values = {}) {
  if (!has(key)) throw new Error(`no words for ${key}`);
  return STRINGS[key][language].replace(/\{(\w+)\}/g, (_, name) => String(values[name] ?? ''));
}

/** A text from the server, {en, es}, in the language of the page. */
export const said = (text) => (text ? text[languageName()] : '');
export const noticeFull = () => NOTICE_FULL[language];

/** Words for an error code, with a fallback that names the code. */
export const problem = (code, values = {}) =>
  (has(`error_${code}`) ? t(`error_${code}`, values) : t('error_other', { code }));

export function size(bytes) {
  const units = ['B', 'KB', 'MB', 'GB'];
  let n = bytes, unit = 0;
  while (n >= 1000 && unit < 3) { n /= 1000; unit += 1; }
  const digits = unit > 1 && n < 10 ? 1 : 0;
  return `${n.toLocaleString(languageName(), { maximumFractionDigits: digits })} ${units[unit]}`;
}
export const number = (n) => n.toLocaleString(languageName());
/** A day without a time, 'YYYY-MM-DD', which belongs to no time zone. */
export const day = (iso) =>
  new Date(`${iso}T00:00`).toLocaleDateString(languageName(), { dateStyle: 'medium' });
export const when = (iso) =>
  new Date(iso).toLocaleString(languageName(), { dateStyle: 'medium', timeStyle: 'short' });
