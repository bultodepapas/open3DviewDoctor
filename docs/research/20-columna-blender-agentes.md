# 20. De imágenes de columna a Blender con agentes de IA

[Índice de investigación](README.md) · [Modelos](../guide/model.md) · [Spine Lab](../guide/lab.md) · [Blender](../guide/blender.md)

**29 de diciembre de 2026 · Revisión documental del código en `7927527` y de fuentes públicas en inglés.** Solo investigación. La revisión se limitó a código, documentación y fuentes públicas. No se ejecutaron modelos ni se modificaron las recetas o las ediciones GOLD. Las pruebas propuestas siguen pendientes.

**Primera prueba que haría.** Comparar una corrección de máscara antes de generar la malla con una edición local de la misma región en una copia de la malla. Usaría un fantoma con un error conocido y reservaría cortes desde el inicio. Daría a dos sesiones independientes del mismo agente la misma evidencia y les permitiría conservar el original. Regeneraría también la máscara intacta por la misma vía que la corregida. Así se puede distinguir el efecto del trazo de lo que cambia al volver a procesar las etiquetas.

| Si el problema es… | Empezaría por… | Qué podría invalidar la mejora |
| --- | --- | --- |
| La pieza aparece desplazada respecto de la imagen | Verificar la transformación de ida y vuelta con un fantoma asimétrico | El error existe antes de aplicar cualquier modificador |
| Dos vértebras comparten una etiqueta o cambian de identidad | Revisar instancias, cobertura y correspondencia antes de mallar | Un contorno correcto con identidad equivocada |
| Un disco se ve bien en el corte central y mal al alejarse | Separar perfil y huella, como en V16 G, y revisar cortes vecinos adquiridos | El resultado cambia con una perturbación admisible del registro |
| La superficie tiene escalones | Comparar el relleno nativo con una edición limitada al espacio entre cortes | Desaparece detalle respaldado o se desplaza la interfaz con el vecino |
| El agente cada vez produce una imagen más convincente | Congelar cámara y materiales, abrir el peor corte y comparar la geometría evaluada | Solo cambia el sombreado, o mejora el promedio ocultando un fallo local |

**Lectura rápida** · [Inventario](#inventario) · [Ruta a Blender](#ruta-a-blender) · [Pasadas](#pasadas) · [Herramientas](#herramientas) · [Experimentos](#experimentos) · [90 fichas con fuentes](#fichas) · [Licencias y límites](#licencias-y-limites)

<a id="inventario"></a>
## 1. Qué modelos tenemos y qué cambia realmente

El [catálogo de la aplicación](../../src/trasluz/app/recipes.py) y [sus variantes](../../src/trasluz/app/spine_trials.py) contienen **22 recetas integradas**. Hay tres selecciones distintas de pasadas del motor. Las 19 entradas de Spine Lab cambian instrucciones de revisión y ajustes de Blender sobre la reconstrucción adaptativa. El inventario cubre definiciones distribuidas con el código. No incluye recetas importadas por usuarios.

| Receta | Qué controla | Cómo usarla como comparación |
| --- | --- | --- |
| Contornos originales · `a927bba` | Solo solicita `surface` | Control del motor actual. Conserva verificaciones y relleno estándar cuando corresponde. No equivale a una malla cruda ni reproduce el ejecutable histórico. |
| Varias series · `33e3598` | `refine → fusion → surface` | Frente a la adaptativa permite aislar la solicitud de `prediction`. Frente a Contornos cambian dos pasadas. |
| Adaptativa | `refine → fusion → prediction → surface` | Base sin intervención del agente. Registrar qué se ejecutó por estructura, incluidas las omisiones. |
| V4–V7 | Secciones, varias adquisiciones, una edición reversible, registro | V7 debe preceder a toda decisión que dependa de una superposición. V6 obliga a decir qué haría descartar la propuesta. |
| V8–V11 | Cobertura, contacto, alternativas por pieza, contraste independiente | Preservar la opción intacta de V10. Reservar la serie independiente de V11 hasta congelar la propuesta. |
| V12–V14 | Capas de contexto, discos completos, conjunto y presentación | Probar cada sustitución con sus vecinos. Conservar separados los conjuntos incompatibles. |
| V15 A y B | Solo imágenes frente a una sonda de perfiles | Aislar si el signo de las transiciones aporta algo. Igualar material de entrada y presupuesto al repetir. |
| V15 C y D | Jaula reversible frente a borrador y cinco revisiones | Miden cosas diferentes. Para estudiar el número de pasadas, repetir **D** y guardar los estados 0, 1, 3 y 5. |
| V15 E | Lectura guiada con planos y contrastes adicionales | Separar el efecto de ofrecer otra serie del efecto de dar instrucciones más detalladas. |
| V16 F | Congela un boceto antes de consultar perfiles | Permite detectar cuándo una sonda empuja un borde hacia otra interfaz. |
| V16 G | Decide perfiles y profundidad por separado | Candidato para estudiar la forma del disco con planos complementarios bien registrados. |
| V16 H | Elige entre candidatos anónimos por nivel y conserva una mediana de control | Evalúa selección entre propuestas. Depende de los candidatos disponibles y puede heredar sus errores comunes. |

**Una receta seleccionada no arranca el experimento.** El [formato portable](../../src/trasluz/core/recipe.py) guarda ajustes e instrucciones. El operador controla permisos y herramientas por separado. Los programas [V15](../../experiments/spine-lab/v15/README.md) y [V16](../../experiments/spine-lab/v16/README.md) aportan imágenes, controles y teselación fuera de la aplicación. Los diseños de esos ensayos son ilustraciones de nivel D. El [banco experimental](../bench.md) permite otras decisiones por pieza y emplea [otro contrato](../../src/trasluz/bench/recipe.py).

### Qué hay antes y después de la receta

- **Segmentación.** La [ruta de TC y RM](../../src/trasluz/segment/totalseg.py) usa `total` y `total_mr`. En RM elegible con etiqueta vertebral, intenta [TotalSpineSeg](../../src/trasluz/segment/spine.py) y, si hace falta, `vertebrae_mr`. Puede conservar solo el resultado general. El código identifica los pesos `r20260730`, también documentados en las [versiones del proyecto](https://github.com/neuropoly/totalspineseg/releases). Registrar cuál se usó. La identidad de un nivel sigue siendo una propuesta del segmentador.
- **Forma entre cortes.** [Refinamiento](../../src/trasluz/prepare/refine.py) ajusta contornos elegibles. [Fusión](../../src/trasluz/fuse/companions.py) exige registro y una mejora al predecir cortes ocultos. La [predicción propia](../../src/trasluz/fuse/own.py) puede guiar vértebras, discos y canal sin aporte de fusión. Procede de la misma entrada. Un volumen remuestreado no aporta otra observación.
- **Geometría.** Ya existe [Surface Nets multietiqueta](../../src/trasluz/mesh/net.py) con pares de etiquetas por cara, [suavizado conjunto acotado](../../src/trasluz/mesh/smooth.py) y [retorno a la rejilla original](../../src/trasluz/verify/roundtrip.py). Sustituir esto por suavizado independiente en cada objeto puede abrir costuras. V9 ya ensayó [Smooth, pares de pasos y Laplacian Smooth](../../experiments/spine-lab/v9/modifiers9.py). Una pregunta nueva es qué aporta **anclar** parte de la superficie durante el ajuste.
- **Referencia.** [GOLD](../../experiments/spine-lab/gold/README.md) es una referencia manual experimental por examen, sin validación clínica. Puede compartir errores con los candidatos. [GOLD 06](../../experiments/spine-lab/gold06/README.md) documenta cobertura por cara, conflictos y sensibilidad al registro. [RM virtual](../../experiments/spine-lab/mrscan/README.md) compara simulación y fuente. Son antecedentes para el diseño de pruebas. La existencia de una carpeta o guía no certifica aceptación. Para comparar recetas se fija una misma edición aceptada y se consultan también los originales.

<a id="ruta-a-blender"></a>
## 2. Ruta de la imagen a Blender

**Flujo actual.** Selección de serie → volumen y transformación física → `labels.nii.gz` y `structures.json` → superficie de referencia y superficie visual → controles por estructura → `model.glb` → escena editable `scene.blend`. Mantener siempre el vínculo entre clave de estructura, máscara fuente, transformación y versión. El número entero local de una etiqueta puede cambiar entre ejecuciones.

| Entrada | Cómo preparar una comparación útil | Límite |
| --- | --- | --- |
| TC volumétrica | Partir de las instancias vertebrales. Comparar cuerpo y región posterior por separado en datos que los distingan. | Una etiqueta de cuerpo vertebral no cubre necesariamente toda la vértebra. |
| RM volumétrica | Conservar cortes nativos. Separar contorno del disco, superficies enfrentadas y extensión fuera del plano. Registrar cada adquisición complementaria antes de combinarla. | Cambiar de cámara, reformatear o generar superresolución deja intacto el número de adquisiciones. |
| NIfTI 3D con o sin etiquetas | Revisar afín, rejilla, tabla y modalidad. Con etiquetas suministradas, verificar qué pasadas se omiten. | En la [ruta actual](../guide/inputs.md) NIfTI alcanza como máximo el nivel B. |
| Radiografía CR/DX | Solo referencia plana cuando cumple [las condiciones de exportación](../guide/blender.md#export-an-editable-scene) y se autoriza incluir la imagen. | Sin escala física ni profundidad. Los métodos de investigación biplanar requieren supuestos adicionales y están fuera de la ruta admitida. |

**Paso delicado al exportar.** En [coordenadas del proyecto](../../src/trasluz/core/coords.py), el punto LPS `(x,y,z)` en milímetros pasa a `(x,z,-y)/1000` en glTF y queda en `(x,y,z)/1000` en [Blender](../../studio/kit/geometry.py). Son dos destinos expresados desde LPS. Aplicar ambas conversiones en cadena a mano duplicaría operaciones. Verificar centros de píxel y puntos asimétricos conocidos, también con cortes oblicuos, y comprobar el archivo después de reabrirlo.

**Ruta manual de contraste en 3D Slicer.** Cargar la serie → verificar la geometría de referencia → guardar una segmentación editable `.seg.nrrd` → revisar máscaras sobre cortes nativos → generar la representación de superficie cerrada con ajustes registrados → exportar objetos identificables en OBJ o STL → importar en una colección separada y comprobar escala, ejes y posición. Conservar fuera de la malla la correspondencia con segmentos y transformaciones. Si dos etiquetas se solapan, documentar la política antes de convertir a una capa exclusiva. Véanse [representaciones de Slicer](https://slicer.readthedocs.io/en/latest/user_guide/image_segmentation.html) y [exportación](https://slicer.readthedocs.io/en/latest/user_guide/modules/segmentations.html).

**Una trampa de comparación.** El [exportador de escena](../../studio/scene_export.py) comprueba el resultado guardado. La [aplicación](../guide/edits.md) sigue exportando el `model.glb` original aunque haya una versión de agente. Identificar expresamente `model-agent.glb` y `model-agent-illustrations.glb` en una comparación. De lo contrario se podría atribuir a un agente una imagen del original.


<a id="pasadas"></a>
## 3. Cómo repartir el trabajo en pasadas

Protocolo propuesto para investigación con fantomas o datos públicos autorizados. Cada pasada puede terminar en **conservar**. Un fallo de geometría de entrada interrumpe el proceso. Ningún voto puede levantar un bloqueo determinista.

| Pasada | Pregunta y responsable | Resultado que debe quedar | Motivo para volver atrás |
| --- | --- | --- | --- |
| 0 · Preparar | El operador fija entrada, correspondencias, versión, edición GOLD si existe, presupuesto y partición de evaluación. | Registro de lo que verá cada rol y lo que queda reservado. Copia intacta con identidad verificable. | Una vista reservada ya influyó en la elección de parámetros o la máscara que se quiere juzgar. |
| 1 · Ubicar | Un proceso determinista verifica afines, cobertura y registro. El lector ve primero imágenes sin contornos. | Planos admisibles, regiones truncadas y mapa de cobertura. | Registro inestable, serie incompatible o posición sin observación. Mantener las series separadas. |
| 2 · Revisar etiquetas | El lector compara instancias con cortes contiguos y distingue cuerpo, región posterior, disco, canal y médula donde estén etiquetados. | Lista de discrepancias por clave, localización en la imagen y una prueba que podría refutar cada una. | Duda de identidad o de cobertura. Resolverla antes de suavizar. |
| 3 · Proponer | El modelador elige una región y una acción. Conserva el original entre las opciones. | Una máscara alternativa **o** una deformación acotada, cada una en su propia rama. | Una misma prueba cambia etiquetas, geometría y material a la vez. Separar los efectos. |
| 4 · Contrastar | El verificador corta ambas superficies en los mismos planos nativos. El modelador solo recibe evidencia de desarrollo. | Antes y después, peor región, cambio fuera del área permitida, efecto sobre vecinos y sensibilidad al registro. | El contorno central mejora pero empeoran cortes contiguos, el resultado se invierte con la perturbación o cambia una región protegida. |
| 5 · Ensamblar | Blender evalúa la escena completa. Verificar intersecciones, componentes, transformaciones y claves de forma. | Conjunto completo inspeccionable, materiales idénticos y cambios reversibles. | Hay penetración nueva, cambia un objeto ajeno o se pierde la correspondencia exigida por una clave de forma. Una malla regenerada puede tener otra topología y debe compararse en el espacio físico. |
| 6 · Auditar | Un revisor nuevo sin historial del modelador recibe opciones anónimas. Un proceso separado abre una sola vez los datos reservados. | Decisión por pieza, desacuerdos con GOLD y originales, retrocesos, casos sin evidencia. | Abrir la reserva para afinar convierte esa reserva en desarrollo. Otra comparación exige datos aún intactos. |
| 7 · Reabrir | Un proceso de confianza guarda y vuelve a leer la salida en el formato que se comparará. | Geometría evaluada en coordenadas globales, identidades, capas, visibilidad y estado de cada control. | Se exportó la versión equivocada, se perdió una transformación o la escena solo funciona con código incrustado. |

**Ejemplo hipotético para un disco.** El perfil central coincide y el contorno cambia bruscamente al pasar al corte contiguo. Primero se comprueba si se está comparando el centro del plano con una proyección de todo el espesor. Después se congela el perfil de referencia y se propone cambiar solo la huella entre planos. Se intersecta la nueva malla con los cortes nativos disponibles y se inspeccionan ambas caras adyacentes. Si la preferencia depende de desplazar ligeramente el plano, queda la copia anterior con la zona marcada como incierta. Una franja oscura, por sí sola, no asigna una frontera. Véanse [revisión del disco](17-disc/README.md) y [reglas de columna](../../skills/model-spine/SKILL.md).

**Cuándo parar.** Detener esa rama si no hay una nueva observación capaz de distinguir los candidatos, si se repite un fallo, si la corrección exigiría tocar una región protegida o si se agota el presupuesto fijado. Si queda una discrepancia local comprobable, repetir 3–5 sobre ella. Cinco revisiones son una condición experimental de V15 D, sin evidencia aquí de que sean el número óptimo.

<a id="herramientas"></a>
## 4. Qué herramientas dar al agente

### Disponibles hoy, según permisos

| Rol | Herramientas y acceso | Uso concreto |
| --- | --- | --- |
| Lector | [`list_series`, `get_skills`](../guide/skills.md), [`get_report`](../../src/trasluz/tools/handlers.py) para el informe de fidelidad. Para una sesión de modelado autorizada, [`model_open` y `model_operations`](../../src/trasluz/tools/modelling.py) | Determinar modalidad, capas, rejilla y límites de la copia. Elegir las instrucciones de columna que correspondan. |
| Inspector | [`model_look`](../../src/trasluz/tools/looking.py) con `montage`, `slice`, `worst`, `changed`, `simulated` y `surface` con `show_support` cuando estén permitidos | Empezar por el peor fallo y su ubicación, contrastar con cortes vecinos y revisar lo que cambió. En `worst`, distinguir la versión descartada de la actual con `version`. |
| Modelador | `model_apply`, `model_undo`, `model_verify` y el [catálogo de 19 operaciones](../../studio/modeler/operations.json) | Probar `rebuild` para relleno, `fair` para escalones entre cortes y `pull_back` para excesos. Reservar `decimate` y `remesh` para ramas que permiten cambiar topología. |
| Auditor | [`audit_get`, `audit_look` si está autorizado, `audit_decide`](../guide/edits.md) | Recibir el candidato entregado, evaluar fallos y pedir corrección o rechazo. Sin herramientas de edición ni conversación del autor. |
| Operador y servicio | `model_submit` con aprobación, `model_status` y [reglas deterministas](../../src/trasluz/modeler/rules.py) | Revisar qué quedó, qué se revirtió y qué se mantiene como estimación o ilustración. Conservar todas las versiones necesarias para reproducir el juicio. |

**Dos matices de acceso.** En `model_apply`, `hold_out: true` prueba un relleno sin editar y exige empezar por `rebuild`, `fit_reference` o `tube`. Ocultar cortes alternos agranda el hueco y puede favorecer una plantilla, como advierte el [análisis del modelador](../modeller.md#a-surface-filled-from-a-reference-shape). Es una prueba interna distinta de la reserva final. Por otra parte, un agente con instrucciones de «solo lectura» necesita que el servidor impida las escrituras. La receta por sí sola no restringe el servidor. La [política](../../src/trasluz/tools/policy.py) habilita `model_apply` como herramienta. Limitar las operaciones por familia sería una restricción adicional del ensayo.

### Capacidades propuestas para comparar en el laboratorio

Los nombres siguientes describen contratos de investigación. **No son llamadas disponibles**. El agente seleccionaría objetos mediante identificadores opacos y solo podría elegir opciones permitidas. El servicio sería responsable de posiciones, distancias, máscaras, límites y comprobaciones.

| Capacidad | Entrada permitida → salida | Defensa contra el error más probable |
| --- | --- | --- |
| Localizar discrepancia | Clave de estructura y fallo de una prueba → región, planos vinculados, cobertura y vecinos | Distinguir superficie vista, interpolada y fuera de campo. Evitar seleccionar el punto más vistoso. |
| Probar un trazo | Instancia, corte de desarrollo, trazo de inclusión o exclusión sobre la copia → diferencia de máscara y componentes afectados | Ver el trazo antes de aplicarlo. Limitar el alcance, registrar el historial y permitir deshacer. Regenerar una rama y volver a verificarla. |
| Comparar sección y espesor | Identificador de plano y dos versiones → corte exacto, banda integrada y desacuerdo por región | Mostrar por separado el efecto del espesor. Una proyección generada por la propia malla no puede juzgarla en solitario. |
| Mover una jaula con anclajes | Conjunto de controles predefinidos, región libre y anclajes bloqueados → propuesta y mapa de desplazamiento | Rechazar todo cambio no permitido fuera de la región. Conservar `Basis` y comprobar identificadores antes de usar claves de forma. |
| Revisar una interfaz | Dos piezas del mismo conjunto → caras compartidas, cruces nuevos y diferencias frente al padre | La distancia mínima sola no distingue separación, contacto compartido y penetración. No cerrar un hueco por apariencia. |
| Comparar a ciegas | Opciones con orden aleatorio y copia intacta → decisión por criterio o abstención | Ocultar autor y puntuaciones previas. Declarar qué información compartían las alternativas. El auditor no modifica la propuesta. |

**Permisos que dejaría fuera del ensayo inicial.** Python libre, rutas arbitrarias, red, publicación, descarga de activos y escritura sobre originales. [`model_script`](../modeller.md#the-sandbox) sigue un circuito separado de aprobación y aislamiento. El [MCP del proyecto](../guide/agents.md) ya expone herramientas tipadas. Para esta comparación basta ese patrón y un exportador de confianza. No enviar imágenes, metadatos, archivos de escena, claves o resultados privados a proveedores. El entorno Blender aislado para pruebas externas admite solo datos públicos según las [reglas del repositorio](../guide/contributing.md).

### Qué mostrar al agente después de cada cambio

Una secuencia concreta para una revisión tipo V15 D en un fantoma sería empezar con `montage`, comparar el contorno sobre `slice`, abrir `worst` en la versión `now` y después consultar `changed`. Reservar `surface` con soporte visible y `clay` para revisar el conjunto. Guardar en cada etapa la cámara, el encuadre y el identificador de la versión. Si la herramienta falta, declarar la prueba pendiente.

| Revisión de V15 D | Pregunta para la copia | Qué se mantiene bloqueado |
| --- | --- | --- |
| 1 · Conjunto | ¿La identidad y el orden de las instancias corresponden al mapa de referencia? | Toda edición geométrica mientras haya una ambigüedad de identificación |
| 2 · Perfiles | ¿Conserva la propuesta las dos caras respaldadas en la sección y sus vecinas? | La extensión fuera del plano |
| 3 · Margen posterior | ¿El cambio persiste al contrastar perfiles y examinar la interfaz vecina? | Las demás caras y los objetos ajenos a la propuesta |
| 4 · Extensión entre planos | ¿El cambio de huella conserva los perfiles aceptados y resiste la perturbación del registro? | Los controles de perfil y las regiones observadas que ya pasaron |
| 5 · Regresión | ¿Qué empeoró con respecto al borrador inicial y al último estado conservado? | Toda edición nueva. Solo se elige entre estados registrados o se revierte. |

La secuencia adapta las [instrucciones del ensayo](../../src/trasluz/app/spine_trials.py) al repertorio de inspección de la aplicación. El ejecutor aislado original no ofrece automáticamente estas llamadas.

### Instrucciones breves para una prueba futura

> **Modelador** — Selecciona una discrepancia comprobable en los cortes autorizados. Antes de editar, indica qué debe permanecer fijo y qué observación te haría revertir. Propón una sola operación sobre la copia. Compara el cambio con el original y los vecinos. Si falta evidencia, conserva la versión anterior y registra el motivo.

> **Auditor independiente** — Inspecciona el peor desacuerdo antes del render general. Verifica que las alternativas corresponden al mismo plano y a las mismas piezas. Señala primero fallos de integridad, después cambios sin respaldo y por último evidencia ausente. Puedes objetar o abstenerte. Solo las comprobaciones deterministas pueden elevar la confianza.

<a id="experimentos"></a>
## 5. Cómo saber si las pasadas ayudan

Orden sugerido de estudios futuros. Comparar dentro de cada fila. No sumar los resultados de tareas de segmentación, dibujo ilustrativo y edición de superficies en una clasificación única.

| Prioridad | Comparación controlada | Qué se mantiene fijo | Qué resolvería |
| --- | --- | --- | --- |
| 1 | Copia intacta, operación determinista, agente con edición de malla y agente con trazo temporal. Añadir máscara reimportada sin trazo | Misma región elegida de antemano, segmentación de partida y límites. Volver a mallar con idéntica configuración cuando se cambie la máscara. | Si corregir antes de Blender evita errores que una deformación posterior no puede solucionar. |
| 2 | D tras 0, 1, 3 y 5 revisiones. Segunda serie de pruebas con parada por falta de evidencia. | Mismo borrador por repetición, cortes de desarrollo y modelo. Guardar cada estado sin escoger a posteriori el que mejor puntúa en la reserva. | Cuándo deja de compensar una pasada adicional y qué regresiones aparecen. |
| 3 | C sin anclajes adicionales, C con anclajes y una variante que separa perfil y huella como G | Misma geometría inicial, controles, cobertura y material. Un cambio de libertad cada vez. | Si una mejora local arrastra caras protegidas o depende de una vista. |
| 4 | Selector H frente a copia intacta, mediana fija y criterio determinista predefinido | Mismo conjunto de candidatos, anonimización por nivel, orden permutado y opción de abstenerse | Si elegir por nivel mejora el conjunto y si el orden de presentación influye. |
| 5 | Etiquetas constantes con distintos rellenos. Después segmentadores distintos con mallado constante. | Separar TC y RM. Respetar las clases comunes, el campo cubierto y las pasadas realmente ejecutadas. | Atribuir una ganancia al componente que la produce. Si un auxiliar nunca se ejecutó, registrar la omisión. |

**Control indispensable para la primera prueba.** Según el [motor](../../src/trasluz/run.py) y la [guía de pasadas](../guide/passes.md), volver a introducir etiquetas suministradas omite `refine`, `fusion` y `prediction`. Comparar primero la máscara reimportada sin trazo con la adaptativa original para aislar el cambio de ruta. Después comparar la máscara con trazo con la reimportada sin trazo para aislar la edición. La comparación final entre estrategias debe presentar ambas diferencias.

**Diseño mínimo.** Empezar por un fantoma asimétrico y mutaciones conocidas. Seguir con datos públicos cuyas condiciones permitan la prueba. Separar sujetos entre desarrollo y evaluación, y agrupar sus series. Para probar predicción de cortes, retirar la información antes de construir cualquier insumo que pueda filtrarla. Si la máscara se calculó con el volumen completo, declarar que solo se está probando la etapa posterior. Un plano usado para fusión, guía visual, selección o ajuste deja de servir como juez independiente.

**Informe por estructura y por ejecución.** Registrar versión de receta, motor, segmentador y pesos, permisos, modelo de agente, semillas disponibles, presupuesto, pasadas solicitadas y efectivas, versiones de Blender y bibliotecas, hardware, tiempo, memoria y acciones rechazadas. Reportar discrepancias pareadas por sujeto, dispersión entre repeticiones, cobertura, abstenciones y fallos. Comparar los mismos elementos contra la misma edición GOLD cuando exista para ese examen y contrastarlos con las imágenes originales. Una discrepancia justificada abre una revisión distinta de GOLD.

**Criterios de decisión.** Primero integridad y procedencia. Después concordancia en datos reservados, por estructura y región, con distancias en ambos sentidos, solapamiento, conectividad cuando proceda y peor error localizado. Por último facilidad de edición y presentación. Fijar tolerancias antes de comparar a partir de fantomas o referencias etiquetadas. Si dos métodos empatan dentro de la incertidumbre del registro, conservar el original. Mantener separados los [niveles A–D y el estado de verificación](../guide/verification.md).


<a id="fichas"></a>
## 6. Noventa fichas de investigación

**Método.** La revisión combinó búsquedas propias con tres líneas de investigación paralelas de subagentes TerraMax sin contexto heredado. Primera ronda de búsquedas en inglés sobre segmentación, imagen a superficie y agentes de Blender. Segunda ronda centrada en problemas concretos del código, como identificación por instancia, grosor de corte, anclajes y conservación de interfaces. Tercera ronda de contraste con trabajos recientes, repositorios, versiones, licencias y límites de evaluación. Se contrastaron también los [informes 10](10-agent-as-modeller.md), [11](11-spine-segmentation.md), [13](13-outlines-surfaces-and-agent-tools.md) y [15](15-spine-lab-review.md).

Cada ficha responde a una pregunta técnica distinta. Los términos en inglés sirven para repetir o ampliar la búsqueda. Las fichas cuentan preguntas, **no 90 ensayos independientes**. Se agrupan fuentes complementarias y se incluyen resultados negativos. Los artículos respaldan un método en su ámbito, los manuales documentan funciones y los repositorios describen lo que sus autores ofrecen. Las decisiones de aplicación al proyecto son propuestas de esta revisión. Los trabajos enlazados en arXiv se tratan como preliminares salvo que se cite también una publicación.

[A · Espacio](#grupo-a) · [B · Segmentadores](#grupo-b) · [C · Corrección](#grupo-c) · [D · Forma 3D](#grupo-d) · [E · Superficies](#grupo-e) · [F · Blender](#grupo-f) · [G · Agentes](#grupo-g) · [H · Integración](#grupo-h) · [I · Validación](#grupo-i)

<a id="grupo-a"></a>
### A. Qué información espacial llega realmente a Blender

| N.º | Búsqueda en inglés y fuente | Aplicación y límite |
| --- | --- | --- |
| 01 | [DICOM Image Plane Module](https://dicom.nema.org/medical/Dicom/2024c/output/chtml/part03/sect_C.7.6.2.html) | Construir cada plano con posición, orientación y espaciado. La posición corresponde al centro del primer píxel. No confundir el borde de la imagen con ese centro. |
| 02 | [SimpleITK scan direction sorting](https://simpleitk.readthedocs.io/en/latest/link_DicomSeriesReader_docs.html) | Ordenar por la dirección de adquisición. Verificar la serie antes de apilar. El orden de nombres puede fabricar una geometría incoherente. |
| 03 | [Slicer nonuniform slice spacing](https://slicer.readthedocs.io/en/latest/user_guide/modules/dicom.html) | Investigar posiciones irregulares y huecos antes de regularizar. Conservar qué planos eran originales. |
| 04 | [dcm2niix gantry tilt](https://github.com/rordenlab/dcm2niix/issues/253) | Usar el caso de inclinación como prueba de regresión. Separar distancia entre posiciones y separación perpendicular a planos. Es una discusión técnica histórica. |
| 05 | [NiBabel sform qform affine selection](https://nipy.org/nibabel/nifti_images.html) | Registrar qué afín seleccionó el lector y comprobar conflictos. Un volumen con dimensiones plausibles aún puede ocupar otro espacio. |
| 06 | [Slicer LPS RAS coordinates](https://slicer.readthedocs.io/en/latest/user_guide/coordinate_systems.html) | Distinguir índices de vóxel y espacio físico. Probar una transformación conocida en cada frontera de archivo. |
| 07 | [SimpleITK transforms and resampling](https://simpleitk.readthedocs.io/en/latest/fundamentalConcepts.html) | Para remuestrear, llevar cada punto de la rejilla de salida a la entrada. Vecino más próximo conserva los identificadores discretos, aunque puede desplazar bordes. |
| 08 | [highdicom SEG spatial correspondence](https://highdicom.readthedocs.io/en/latest/seg.html) | Verificar relación entre marcos de máscara y fuente tras recortar o remuestrear. DICOM SEG es una vía de intercambio a estudiar, sin asumir un importador local. |
| 09 | [glTF coordinate system and units](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html) | Evaluar transformaciones de nodos en metros y eje vertical Y. Revisar el mundo final y evitar compensaciones duplicadas en Blender. |
| 10 | [Biplanar spine model](https://www.sciencedirect.com/science/article/pii/S135045331100066X) · [DiffDRR](https://github.com/eigenvivek/DiffDRR) | Distinguir ajuste de un modelo articulado a proyecciones de la generación de una proyección sintética a partir de TC conocida. Ninguna operación recupera por sí sola profundidad individual de una placa. |

<a id="grupo-b"></a>
### B. Qué segmentador comparar para columna

| N.º | Búsqueda en inglés y fuente | Aplicación y límite |
| --- | --- | --- |
| 11 | [TotalSegmentator vertebrae tasks](https://github.com/wasserth/TotalSegmentator) | Distinguir la tarea general de TC de `vertebrae_pp` y `vertebrae_pp_refined`, orientadas al cuerpo vertebral. El adaptador local limita las tareas. No equiparar coberturas. |
| 12 | [TotalSpineSeg iterative labeling](https://github.com/neuropoly/totalspineseg) | Revisar por separado segmentación y asignación de niveles en RM. Guardar la salida anterior a la mezcla para entender dónde discrepan los modelos. |
| 13 | [SlicerTotalSpineSeg localizer](https://github.com/neuropoly/SlicerTotalSpineSeg) | Estudiar el efecto del contexto adicional en campos parciales. La extensión anuncia TC y RM. El modelo principal se documenta para RM. Mantener evaluaciones separadas y respetar el rechazo de localizadores como volumen principal. |
| 14 | [SPINEPS modality-specific models](https://spineps.readthedocs.io/en/latest/) · [GitHub](https://github.com/Hendrik-code/spineps) | Descomponer región semántica, vértebra individual y nombre de nivel. Útil para revisar por separado cuerpo y arco. La documentación actual añade modelos por modalidad a lo descrito en el informe 11. Comprobar los pesos concretos. |
| 15 | [FennecSeg CT spine](https://github.com/pycadd/FennecSeg) · [Slicer](https://github.com/pycadd/SlicerFennecSeg) | Candidato compacto para TC. Comparar consumo y errores por instancia con otra cohorte. Las pruebas del autor sobre una partición de TotalSegmentator no cubren RM. |
| 16 | [LumbarSeg-6K](https://www.nature.com/articles/s41597-026-07986-7) · [SpineSubNet](https://github.com/Fangzheng214/SpineSubNet) | Las siete subregiones óseas permiten estudiar qué parte se pierde al suavizar. El conjunto contiene vértebras recortadas de TC. Requiere localización previa y tiene condiciones no comerciales. |
| 17 | [SpineCLUE uncertainty estimation](https://arxiv.org/abs/2401.07271) | Separar incertidumbre de identificación y de borde. Una identidad dudosa puede priorizar revisión incluso con superficie continua. La confianza del predictor no eleva el nivel de evidencia. |
| 18 | [VerTE-MT external validation](https://pubmed.ncbi.nlm.nih.gov/42213570/) | Estudiar localización y segmentación conjunta de TC con evaluación por conjunto externo. No se confirmó una entrega de pesos utilizable aquí. |
| 19 | [Cross-domain spine augmentation](https://arxiv.org/abs/2605.03098) | Investigar transferencia entre secuencias sin mezclar sus resultados. Separar mejora de robustez y fidelidad geométrica por región. Es una estrategia de entrenamiento. |
| 20 | [Spinal rootlets MRI segmentation](https://arxiv.org/abs/2402.00724) | El trabajo estudia raicillas cervicales en RM T2. No fundamenta trasladar el trazado a raíces lumbares. Mantener separado el [contexto neural ilustrativo](19-neural/README.md). |

<a id="grupo-c"></a>
### C. Cómo intervenir antes de crear triángulos

| N.º | Búsqueda en inglés y fuente | Aplicación y límite |
| --- | --- | --- |
| 21 | [Slicer Grow from Seeds and Islands](https://slicer.readthedocs.io/en/latest/user_guide/modules/segmenteditor.html) | Comparar semillas para regiones competidoras y revisión de componentes. Una isla pequeña puede representar parte de la etiqueta. Inspeccionarla antes de eliminarla. |
| 22 | [MONAI Label active learning](https://project-monai.github.io/label.html) | Separar inferencia, edición humana y eventual reentrenamiento. Una corrección local puede evaluarse sin incorporarla a un conjunto de entrenamiento. |
| 23 | [nnInteractive 3D prompts](https://github.com/MIC-DKFZ/nnInteractive) · [Pesos](https://huggingface.co/MIC-DKFZ/nnInteractive) | Comparar trazo, punto y caja sobre la misma instancia. Guardar el historial de indicaciones. La licencia de los pesos limita su uso aunque el backend sea Apache-2.0. |
| 24 | [nnInteractive Agent](https://arxiv.org/abs/2610.31080) · [Herramientas](https://github.com/MIC-DKFZ/nninteractive-agent) | Referente directo para que un agente localice, marque, inspeccione y corrija. Medir por separado seleccionar el blanco y corregirlo una vez localizado. El banco publicado es heterogéneo y usó v1.0. |
| 25 | [SlicerNNInteractive edit existing segmentation](https://github.com/coendevente/SlicerNNInteractive) | Interfaz de contraste para corregir una segmentación existente. Distinguir ejecución local y cliente remoto. No habilitar envío de material privado. |
| 26 | [MedSAM2 volumetric prompting](https://github.com/bowang-lab/MedSAM2) · [SAMM](https://github.com/bingogome/samm) | Explorar propagación de una indicación y revisar dónde cambia de instancia al recorrer cortes. Verificar compatibilidad de versiones antes de asumir que ambos componentes funcionan juntos. |
| 27 | [SAM vs MedSAM lumbar MRI](https://pubmed.ncbi.nlm.nih.gov/40573483/) | En este estudio de RM de columnas lumbares de donantes, nnU-Net superó a SAM y MedSAM en la comparación de máscaras según el índice Dice. Mantener un control especializado. El resultado no evalúa MedSAM2. |
| 28 | [ITK morphological contour interpolation](https://github.com/KitwareMedical/ITKContourInterpolation) · [Slicer Fill between slices](https://slicer.readthedocs.io/en/latest/user_guide/modules/segmenteditor.html) | Comparar interpolación morfológica y relleno propio con idénticos cortes de partida. Vigilar divisiones y uniones de componentes. El módulo original se trasladó a ITK. |
| 29 | [Spinal Cord Toolbox straightening](https://spinalcordtoolbox.com/stable/user_section/command-line/sct_straighten_spinalcord.html) | Una vista enderezada puede ayudar a recorrer una línea central. Guardar su transformación inversa y dictaminar siempre en espacio nativo. |
| 30 | [MorphSAM withdrawal](https://arxiv.org/abs/2506.13094) | El registro del trabajo sobre indicaciones morfológicas figura como retirado. Excluir sus afirmaciones de rendimiento aunque el buscador conserve el resumen. |


<a id="grupo-d"></a>
### D. Qué forma se puede proponer entre cortes de RM

| N.º | Búsqueda en inglés y fuente | Aplicación y límite |
| --- | --- | --- |
| 31 | [MRI2MeshDR anisotropic spine MRI](https://www.sciencedirect.com/science/article/pii/S0957417425040187) · [Repositorio](https://github.com/sainatarajan/MRI2MeshDR) | Una red deforma una malla y compara siluetas y profundidad mediante renderizado diferenciable. Es el antecedente más directo para estudiar supervisión 2D de mallas de columna. El repositorio consultado todavía anuncia la entrega del código. Una silueta no equivale a una sección de RM. |
| 32 | [TransDeformer lumbar shape displacement](https://pubmed.ncbi.nlm.nih.gov/40663683/) · [Código](https://github.com/linchenq/TransDeformer-Mesh) | Predecir desplazamientos de puntos correspondientes y estudiar un estimador de error. Transferir la idea de controles estables sin atribuir profundidad a un perfil. |
| 33 | [SSMSpine synthetic landmarks](https://github.com/jiasongchen/SSMSpine) | Imágenes sintéticas del plano sagital medio y puntos de referencia para probar la lectura de perfiles. Son cortes 2D para investigación. No permiten evaluar la huella axial. |
| 34 | [Disc simplex mesh weak shape prior](https://pubmed.ncbi.nlm.nih.gov/24996394/) | Superficie activa con restricción débil de forma y ajuste grueso a fino. Comparar con la jaula del disco y conservar una alternativa sin plantilla para detectar sobreajuste a la forma típica. |
| 35 | [Incomplete lumbar segmentation landmarks](https://pubmed.ncbi.nlm.nih.gov/40039560/) | Completar una forma con puntos de referencia genera una hipótesis. Separar las partes añadidas del contorno respaldado y excluirlas de la evaluación de superficie observada. |
| 36 | [MRI slice profile and slice gap](https://pmc.ncbi.nlm.nih.gov/articles/PMC11613142/) · [SMORE](https://pmc.ncbi.nlm.nih.gov/articles/PMC8053388/) | Al simular un volumen de resolución inferior, distinguir desenfoque por espesor y separación entre centros. Saltarse cortes sin simular el espesor prueba otro problema. |
| 37 | [Axial to sagittal acquisition shift](https://proceedings.mlr.press/v250/graf24a.html) | La superresolución por difusión orientada a segmentación axial estudia diferencias de adquisición. Contrastar resultados con cortes nativos reservados. No tratar el detalle generado como observado. |
| 38 | [Signed distance from planar cross-sections](https://www.sciencedirect.com/science/article/pii/S0097849316301364) | Interpolar un campo de distancia con signo de secciones no organizadas y extraer su nivel cero. Comprobar consistencia en intersecciones de planos antes de ajustar. |
| 39 | [Multi-label partial cross-sections](https://onlinelibrary.wiley.com/doi/10.1111/j.1467-8659.2009.01510.x) | Resolver juntas las particiones de varios contornos para evitar interpenetración. Incluir fondo y regiones desconocidas. No imponer contacto en una zona sin etiqueta. |
| 40 | [ShapeWorks multi-domain reference frames](https://sciinstitute.github.io/ShapeWorks/6.7/studio/multi-domain-analysis-reference-frames.html) | Contrastar alineación global y por objeto. Alinear cada vértebra por separado puede ocultar un error de colocación del conjunto. Una forma estadística solo sirve como candidato. |

<a id="grupo-e"></a>
### E. Cómo extraer y simplificar superficies sin perder las interfaces

| N.º | Búsqueda en inglés y fuente | Aplicación y límite |
| --- | --- | --- |
| 41 | [Slicer segmentation geometry](https://slicer.readthedocs.io/en/latest/user_guide/modules/segmentations.html) | Registrar rejilla de referencia, suavizado y conversión a superficie. Conservar la segmentación editable, pues OBJ y STL no preservan todo su contexto. |
| 42 | [Slicer joint smoothing](https://slicer.readthedocs.io/en/latest/user_guide/modules/segmenteditor.html) | Comparar el suavizado conjunto de segmentos visibles con el del motor. El aplanamiento de solapamientos al combinar capas puede alterar las etiquetas. |
| 43 | [VTK Flying Edges](https://vtk.org/doc/nightly/release/9.4/html/classvtkFlyingEdges3D.html) | Extraer una isosuperficie de un campo escalar continuo. Buscar triángulos degenerados. Los enteros de una máscara multiclase representan categorías. |
| 44 | [VTK Discrete Flying Edges](https://examples.vtk.org/site/PythonicAPI/Modelling/DiscreteFlyingEdges3D/) | Control discreto por etiqueta con fronteras entre muestras. Evaluar coincidencia de interfaces al extraer objetos separados. El punto medio es una convención. |
| 45 | [VTK Surface Nets BoundaryLabels](https://vtk.org/doc/nightly/html/classvtkSurfaceNets3D.html) · [Cambios en 9.7](https://docs.vtk.org/en/v9.7.2/release_details/9.7.html) | Guardar el par de etiquetas que separa cada cara, como hace el motor. Probar uniones de tres regiones y bordes de campo. La corrección de uniones no válidas depende de la versión y configuración. |
| 46 | [Windowed sinc surface filter](https://vtk.org/doc/nightly/release/9.4/html/classvtkWindowedSincPolyDataFilter.html) | Comparador para el suavizado local con control de aristas y bordes. Registrar ventana e iteraciones. Vigilar cambios de escala y detalle incluso si se conserva el volumen global. |
| 47 | [Quadric mesh decimation](https://vtk.org/doc/nightly/html/classvtkQuadricDecimation.html) | Reducir triángulos de una copia para el visor. Comparar otra vez con la referencia y sus vecinos. El coste cuadrático interno no garantiza conservar una pared delgada. |
| 48 | [Voxel2Mesh mesh decoder](https://github.com/cvlab-epfl/voxel2mesh) | Aprender deformación progresiva directamente desde el volumen. Usar como hipótesis separada de la ruta máscara–superficie. Examinar qué topología permite la plantilla. |
| 49 | [PrIntMesh shared intersection surfaces](https://github.com/cvlab-epfl/printmesh) | Investigar una plantilla compartida de varias regiones para controlar interfaces. Los ejemplos publicados en el repositorio corresponden a otras anatomías. No forzar un contacto disco–vértebra. |
| 50 | [Medical image to mesh accuracy review](https://pmc.ncbi.nlm.nih.gov/articles/PMC9229760/) | Guardar estados intermedios antes y después de editar la máscara, extraer, suavizar y simplificar. Una discrepancia de la malla final puede haberse introducido en cualquiera de estas etapas. |

<a id="grupo-f"></a>
### F. Qué controles específicos de Blender estudiar

Para los manuales de Blender se usaron también extractos indexados de páginas oficiales cuando la apertura directa estaba restringida. Los enlaces corresponden a varias versiones. Validar el comportamiento en la versión instalada antes de trasladar parámetros. El [exportador de la aplicación](../guide/blender.md) contempla bpy 5.2.

| N.º | Búsqueda en inglés y fuente | Aplicación y límite |
| --- | --- | --- |
| 51 | [Relative shape keys](https://docs.blender.org/manual/en/5.0/animation/shape_keys/shape_keys_panel.html) | Proteger `Basis` y guardar desplazamientos por alternativa. Comprobar índices y correspondencias. Si cambia la teselación, guardar otra malla en vez de reutilizar la clave. |
| 52 | [Mesh Deform cage](https://docs.blender.org/manual/en/5.4/modeling/modifiers/deform/mesh_deform.html) | Vincular una jaula cerrada con normales coherentes. Controlar forma global con pocos puntos y analizar propagación fuera de la zona solicitada. |
| 53 | [Laplacian Deform anchors](https://docs.blender.org/manual/en/5.3/modeling/modifiers/deform/laplacian_deform.html) | Fijar controles de borde y variar solo los autorizados. El modificador considera pertenencia al grupo por peso positivo. No interpretar cada peso como rigidez gradual. |
| 54 | [Shrinkwrap projection modes](https://docs.blender.org/manual/en/5.3/modeling/modifiers/deform/shrinkwrap.html) | Restringir destino, grupo y dirección al proyectar. En paredes próximas, el punto más cercano puede pertenecer a la cara equivocada. Comparar contra una rama sin proyección. |
| 55 | [Evaluated dependency graph](https://docs.blender.org/api/5.0/bpy.types.Depsgraph.html) | Leer el objeto evaluado y transformar sus vértices al mundo. Liberar mallas temporales. Comprobar solo los datos originales del objeto omite efectos de modificadores. |
| 56 | [BVHTree overlap and nearest](https://docs.blender.org/api/current/mathutils.bvhtree.html?highlight=bvh) | Buscar pares de caras cercanas o solapadas en el mismo marco. Verificar cruces y contención por separado. Dos superficies coincidentes no implican por sí solas penetración. |
| 57 | [Geometry Nodes Sample Nearest Surface](https://docs.blender.org/manual/en/5.0/modeling/geometry_nodes/mesh/sample/sample_nearest_surface.html) | Visualizar un campo continuo de discrepancia sobre otra superficie. Mantener identificadores y permisos como datos discretos fuera de la interpolación. |
| 58 | [Data Transfer mapping](https://docs.blender.org/manual/en/5.4/modeling/modifiers/modify/data_transfer.html) | Comparar transferencia de grupos por topología y por proximidad. Tras remallar, recalcular la cobertura desde la fuente antes de confiar en los colores transferidos. |
| 59 | [3D Print Toolbox mesh checks](https://github.com/blender/blender-addons/blob/main/object_print3d_utils/operators.py) | Tomar como lista de inspección aristas con un número anómalo de caras, orientación, intersecciones y degeneración. El saneamiento automático puede borrar detalle o cerrar un recorte del campo. |
| 60 | [Blender Python custom properties](https://github.com/blender/blender/blob/main/doc/python_api/rst/info_quickstart.rst) | Asociar claves técnicas opacas y versión a cada objeto editable. Confirmar su conservación al exportar. Mantener el registro de procedencia fuera del archivo y sin identificadores privados. |


<a id="grupo-g"></a>
### G. Cómo organizar un agente de Blender por pasadas

Estas investigaciones se hicieron principalmente con escenas y objetos gráficos. Se puede probar la organización del trabajo sin asumir que un agente gráfico sabe reconstruir anatomía.

| N.º | Búsqueda en inglés y fuente | Aplicación y límite |
| --- | --- | --- |
| 61 | [SceneCraft constraint graph](https://proceedings.mlr.press/v235/hu24g.html) | Representar piezas y relaciones explícitas antes de actuar. Tratar adyacencia, pertenencia y protección como restricciones comprobables. La disposición de objetos genéricos no determina cómo deben tocarse dos estructuras. |
| 62 | [BlenderAlchemy visual edit search](https://arxiv.org/abs/2404.17672) | Generar unas pocas ramas desde el mismo padre y evaluar sus efectos. Sustituir las referencias imaginadas de diseño por imágenes autorizadas y pruebas deterministas. |
| 63 | [LL3M BlenderRAG](https://arxiv.org/abs/2508.08228) · [GitHub](https://github.com/threedle/ll3m) | Separar planificación, consulta de API, ejecución y crítica. Recuperar solo documentación de la versión fijada. El servidor alojado fue discontinuado y el acuerdo de uso tiene restricciones. |
| 64 | [VIGA code-render-inspect](https://arxiv.org/abs/2601.11109) | Mantener memoria de la operación, la imagen comparable y la prueba que falló. Conservarla en la sesión del modelador sin contaminar al auditor independiente. |
| 65 | [Thinking in Blender staged inverse graphics](https://arxiv.org/abs/2606.02580) | Separar geometría, composición, iluminación y material. Fijar los tres últimos al juzgar la forma. Una única vista deja muchas soluciones posibles. |
| 66 | [VULCAN tool-augmented multi-agent](https://arxiv.org/abs/2512.22351) | Dividir planificación, ejecución y evaluación con restricciones geométricas explícitas. Su ámbito es organización de escenas. Los agentes que usan el mismo dato pueden equivocarse juntos. |
| 67 | [DuetCrafter anchors and handles](https://arxiv.org/abs/2612.06105) | Retroproyectar controles seleccionados en varias vistas y usar deformación lo más rígida posible (ARAP). Restringir vértices móviles y revisar todo el componente. No adoptar su objetivo de ajustar piezas hasta que encajen. |
| 68 | [ViSculpt view selection](https://arxiv.org/abs/2608.24169) · [GitHub](https://github.com/sig-pku/ViSculpt) | Elegir una vista donde el parche sea visible, delimitarlo y aplicar un gesto local. Verificar también la superficie oculta con cortes. La implementación describe envío de capturas al proveedor. |
| 69 | [BlenderGym visual verification](https://arxiv.org/abs/2504.01786) | Cambiar el orden de dos alternativas para detectar sesgo del evaluador visual. Una preferencia inconsistente activa abstención. El acuerdo de varios jueces visuales no valida la superficie. |
| 70 | [BlenderWorld reference-driven tasks](https://arxiv.org/abs/2610.23986) | Descomponer la revisión visual en criterios concretos por vista y pieza. Separar coherencia espacial fina de calidad general del render. Volver siempre al volumen. |

<a id="grupo-h"></a>
### H. Qué verificar en la entrega y qué integraciones estudiar

| N.º | Búsqueda en inglés y fuente | Aplicación y límite |
| --- | --- | --- |
| 71 | [BlenderWorks bind then probe](https://arxiv.org/abs/2612.43824) | Primero vincular cada objeto a su pieza semántica. Después comprobar posición, geometría y preservación del original. No puntuar si hay dos objetos candidatos al mismo identificador sin resolver. |
| 72 | [BlenderArena production handoff](https://arxiv.org/abs/2612.19785) | Evaluar el archivo entregado por estructura, significado, apariencia y uso posterior. Abrir la copia en una sesión limpia. Las capturas por sí solas no garantizan que el archivo sea editable. |
| 73 | [CADTests mutation testing](https://arxiv.org/abs/2605.07807) · [CADTestBench](https://github.com/dimitrismallis/CADTestBench) | Validar al propio verificador con casos correctos y errores introducidos deliberadamente. Trasladar la idea a mallas triangulares y fantomas. Las pruebas sobre sólidos CAD necesitan adaptación para este caso. |
| 74 | [3DCodeBench procedural modeling](https://arxiv.org/abs/2606.01057) · [Métricas](https://github.com/gaoypeng/3dcodebench/blob/main/metrics/README.md) | Registrar por separado ejecución, geometría no vacía, componentes y fidelidad. Fijar semillas de parámetros y de geometría cuando proceda. Un programa que termina aún puede entregar una malla equivocada. |
| 75 | [Blender Lab MCP server](https://www.blender.org/lab/mcp-server/) · [Proyecto](https://projects.blender.org/lab/blender_mcp) | El propio laboratorio advierte del riesgo de ejecutar código generado sin protecciones. Aprovechar el patrón de consulta de documentación. Evitar dar ejecución general al agente de imágenes. |
| 76 | [Community MCP for Blender](https://github.com/ahujasid/mcp-for-blender) | Estudiar la inspección de escena y las vistas múltiples. El proyecto también ofrece Python arbitrario y documenta telemetría mínima predeterminada. La captura de contenido requiere activación. No usar como canal para estudios privados. |
| 77 | [NIAID AMI visualization scripts](https://github.com/niaid/AMI_2024_Examples) | Ejemplo de flujo completo con TotalSegmentator, VTK, materiales de Blender y GLB. Útil para inspeccionar la separación de etapas. Los ejemplos son ilustrativos. |
| 78 | [MedBlend DICOM volume rendering](https://github.com/drmichaeldouglass/MedBlend) | Comparar visualización volumétrica con mallas en una escena de prueba. Revisar cizallamiento y persistencia de cachés VDB. Volúmenes y archivos de escena pueden retener datos sensibles. |
| 79 | [openPlan Slicer Blender linking](https://github.com/dentsoft-foundation/openPlan) | Referente histórico de sincronización de objetos entre Slicer y Blender. Declara Blender 2.93 y Slicer 4.11. No se comprobó interoperabilidad con la pila actual. |
| 80 | [Blender command line arguments](https://docs.blender.org/manual/en/5.0/advanced/command_line/arguments.html) | Desactivar autoejecución, controlar el entorno de inicio y comprobar el código de salida de scripts de confianza. Estas opciones no sustituyen el aislamiento del proceso ni verifican la malla. |

<a id="grupo-i"></a>
### I. Con qué evidencia decidir si el resultado mejora

| N.º | Búsqueda en inglés y fuente | Aplicación y límite |
| --- | --- | --- |
| 81 | [SPIDER lumbar MRI](https://arxiv.org/abs/2306.12217) · [Tarjeta nnU-Net](https://huggingface.co/MIC-DKFZ/nnUNet_spider) | Evaluar vértebras, discos y canal en RM lumbar. Verificar la tabla de clases remapeadas y el registro entre series. La etiqueta de canal no sirve como referencia separada de médula. |
| 82 | [VerSe CT benchmark](https://github.com/anjany/verse) · [Tarjeta de pesos](https://huggingface.co/MIC-DKFZ/nnUNet_verse2020) | Separar acierto de instancia y ajuste de contorno. Revisar procedencia por subconjunto y posible solapamiento con entrenamiento. El permiso de los pesos puede diferir del de los datos. |
| 83 | [Metrics Reloaded](https://www.nature.com/articles/s41592-023-02151-z) | Definir primero el fallo que interesa. El solapamiento global puede ocultar la pérdida de una región pequeña. Predefinir el tratamiento de estructuras ausentes, vacías y truncadas. |
| 84 | [DeepMind surface distance](https://github.com/google-deepmind/surface-distance/blob/master/surface_distance/metrics.py) · [MONAI surface Dice](https://github.com/Project-MONAI/MONAI/blob/dev/monai/metrics/surface_dice.py) | Usar espaciado físico y documentar ponderación por área, muestreo y tolerancia. Separar distancias dirigidas, percentil robusto y máximo localizado. Estas implementaciones comparan máscaras y sus fronteras discretas. |
| 85 | [SlicerRT Segment Comparison](https://github.com/SlicerRt/SlicerRT/blob/master/Docs/user_guide/modules/SegmentComparison.md) | Segundo cálculo de Dice y distancias de Hausdorff sobre máscaras de prueba alineadas. Si discrepa con el primero, revisar rejilla, definición del borde y agregación antes de juzgar el modelo. |
| 86 | [clDice tubular topology](https://openaccess.thecvf.com/content/CVPR2021/papers/Shit_clDice_-_A_Novel_Topology-Preserving_Loss_Function_for_Tubular_Structure_CVPR_2021_paper.pdf) | Probar continuidad en fantomas tubulares con referencia conocida. Complementar con distancias de superficie. Una línea central continua puede atravesar una envolvente incorrecta. |
| 87 | [Registration surrogate pitfalls](https://pubmed.ncbi.nlm.nih.gov/21827972/) · [Learn2Reg](https://learn2reg.grand-challenge.org/Learn2Reg2021/) | La similitud usada para registrar no basta para evaluar correspondencia. Usar puntos independientes cuando existan y perturbaciones controladas. En deformaciones comprobar también regularidad. |
| 88 | [MRI slice-level data leakage](https://pmc.ncbi.nlm.nih.gov/articles/PMC9468729/) | Separar evaluación por sujeto. El artículo estudia clasificación. La cautela transferible es la dependencia entre cortes próximos, sin extrapolar el tamaño del efecto a mallas. |
| 89 | [Hallucinations in tomographic reconstruction](https://pmc.ncbi.nlm.nih.gov/articles/PMC8673588/) | Diferenciar información que restringe la adquisición y detalle impuesto por un modelo previo. Una predicción estable entre agentes puede proceder de la misma suposición compartida. |
| 90 | [FACET vertebra instance failure analysis](https://github.com/dadrobny/segfacet) | Organizar fallos por tipo y fabricar ejemplos adversos en fantomas. El repositorio basa sus distribuciones de referencia en TC de VerSe. No aplicar sus umbrales directamente a RM. |


<a id="licencias-y-limites"></a>
## 7. Qué reutilizar y qué dejar en investigación

Esta tabla resume condiciones publicadas por los mantenedores a la fecha de revisión. Antes de integrar, comprobar por separado la versión exacta de código, pesos, datos, dependencias y permiso de redistribución. Las [reglas del proyecto](../guide/contributing.md) excluyen GPL y AGPL del núcleo y exigen que las dependencias nuevas permitan uso comercial. Descargar gratuitamente un archivo no resuelve esa comprobación.

| Recurso | Lo comprobado | Decisión propuesta |
| --- | --- | --- |
| [TotalSegmentator](https://github.com/wasserth/TotalSegmentator) y [TotalSpineSeg](https://github.com/neuropoly/totalspineseg) | El primero distingue tareas abiertas y de licencia aparte. El segundo declara LGPL-3.0. | Mantener la ejecución separada existente y registrar tarea y pesos. Revisar de nuevo cada variante externa. |
| [nnInteractive](https://github.com/MIC-DKFZ/nnInteractive) y [su agente](https://github.com/MIC-DKFZ/nninteractive-agent) | El código declara Apache-2.0. Los [pesos v1.0 y v2.0](https://huggingface.co/MIC-DKFZ/nnInteractive) declaran CC BY-NC-SA 4.0. El agente incluye una herramienta Python con modo completo por defecto. | Priorizar el diseño de interacción por instancia, con vista previa y deshacer. Excluir esos pesos de una propuesta comercial sin otro permiso. No incorporar el servidor sin cambios. |
| [LumbarSeg-6K](https://www.nature.com/articles/s41597-026-07986-7) y [SSMSpine](https://github.com/jiasongchen/SSMSpine) | El primero declara CC BY-NC-SA 4.0 para el conjunto derivado. El segundo indica uso exclusivo de investigación. | Referencias para diseñar pruebas por subregión y perfil. Verificar además los permisos de cualquier modelo derivado. |
| [VerSe](https://github.com/anjany/verse) y [modelo nnU-Net](https://huggingface.co/MIC-DKFZ/nnUNet_verse2020) | La licencia general anunciada por el conjunto y las condiciones citadas por la tarjeta del modelo difieren. La tarjeta señala casos restringidos y pesos CC BY-NC-SA 4.0. | Comprobar subconjunto y artefacto. Evitar una decisión global basada en el nombre del reto. |
| [MCP for Blender](https://github.com/ahujasid/mcp-for-blender), [MedBlend](https://github.com/drmichaeldouglass/MedBlend) y [LL3M](https://github.com/threedle/ll3m/blob/main/LICENSE) | El MCP comunitario declara GPL-3.0 o posterior desde 2.4.0. MedBlend declara GPL-3.0 o posterior. LL3M incluye un acuerdo académico y de evaluación. | Referencias de interfaz. Mantener su código fuera del núcleo y revisar cualquier uso por separado. |
| [3DCodeBench](https://github.com/gaoypeng/3dcodebench) y [archivo de licencia](https://github.com/gaoypeng/3dcodebench/blob/main/LICENSE) | El README indica MIT y el archivo de licencia raíz indica Apache-2.0. | Usar la taxonomía de fallos como referencia. Dejar pendiente la reutilización de código. |

### Qué aportó la última ronda

- **Corrección en la imagen.** [nnInteractive Agent](https://github.com/MIC-DKFZ/nninteractive-agent) documenta el ciclo de marcar, previsualizar, corregir y deshacer. La aportación más inmediata es separar esa decisión de la edición de malla.
- **Geometría reversible.** [MRI2MeshDR](https://github.com/sainatarajan/MRI2MeshDR) y [DuetCrafter](https://arxiv.org/abs/2612.06105) sugieren dos contrastes diferentes, reproyección de una forma propuesta y deformación con anclajes. Ninguno resuelve por sí solo el límite de observación entre cortes.
- **Pruebas contra errores conocidos.** [BlenderWorks](https://arxiv.org/abs/2612.43824) y [CADTests](https://github.com/dimitrismallis/CADTestBench) inspiran un control sencillo en un fantoma. Intercambiar dos claves sin mover caras para probar identidad, desplazar una zona protegida para probar conservación, insertar un cruce pequeño para probar inspección local y cambiar solo el material para comprobar que la geometría conserva su puntuación.
- **Pregunta abierta.** En las fuentes revisadas no encontré una comparación que demuestre que más pasadas de un agente de Blender mejoran la fidelidad de una columna frente al motor actual en los mismos originales y con una edición GOLD fija. El protocolo anterior permite investigar esa pregunta sin atribuir resultados a ensayos que aún no se han hecho.

