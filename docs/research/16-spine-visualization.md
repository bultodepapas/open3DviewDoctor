# 16. Auditoría y plan de visualización de columna

28 de diciembre de 2026 · open3DviewDoctor · [Guía de Spine Lab](../guide/lab.md) · [Investigación anterior](15-spine-lab-review.md)

> **Actualización del 28 de diciembre de 2026.** Los hallazgos y las capturas siguientes describen el punto de partida. El visor general ya incluye sincronización de cobertura y contraste, leyendas de captura, elección de eje, inversión, bloqueo, capas, colores y recorte oblicuo de la malla. La [plantilla de escritorio de GOLD 02](../../experiments/spine-lab/gold/compare02.html) añade comparación en paralelo, vista 3D ampliada y corte desde la cámara. El [recorrido de prueba](../../tests/web/test_gold_desktop.py) usa bloques sintéticos. Siguen pendientes la reconstrucción oblicua de intensidades, la banda de dos planos y la transferencia de cámara y estilos a Blender. [Guía de uso](../guide/viewer.md).

![Plantilla de GOLD 02 con un corte inclinado sobre bloques de prueba, una imagen sintética independiente y un panel lateral de controles](16-figuras/gold02-escritorio-sintetico.png)

*Prueba de escritorio con datos inventados.* La [prueba automatizada](../../tests/web/test_gold_desktop.py) genera los bloques y la imagen gris. A 1280×720, 1366×768, 1440×900 y 1920×1080 comprueba que las dos vistas queden alineadas y que el panel de herramientas quepa en pantalla. La captura muestra el diseño a 1440×900. El color del modelo es editable y los contornos de la imagen siguen identificando la versión.

**Recomendación.** Conservar Three.js para manipular las superficies, NiiVue para recorrer el volumen y Blender para preparar escenas y láminas reproducibles. Las tres herramientas ya forman parte del proyecto. La primera inversión debe permitir que quien gira una columna sepa **qué parte sigue visible, en qué plano está y qué imagen la respalda**.

Hay dos errores de sincronización que corregir antes de añadir ángulos libres. Después entregaría una sola herramienta de corte con tres ejes, inversión y bloqueo. El siguiente paso sería un corte oblicuo de la malla. Añadiría la imagen oblicua solo después de verificar su muestreo. Estos son cambios propuestos. La auditoría no altera el visor ni los modelos.

[Qué se probó](#pruebas) · [Hallazgos](#hallazgos) · [Interacción](#interaccion) · [Geometría](#geometria) · [Blender](#blender) · [Entregas](#entregas) · [Investigación](#fuentes)

<a id="pruebas"></a>
## Qué se probó

| Superficie | Evidencia y alcance |
|---|---|
| Visor independiente | Código de `c77721c`, sin cambios en `web/` ni `studio/` al revisar `f5963fc`. Chrome 159.0.8154.113 en macOS, Apple M1, ANGLE Metal, WebGL 2, Playwright. [Three.js 0.187.0 y NiiVue 0.69.0 locales](../../web/vendor/VERSIONS.md). |
| Reconstrucción | Ejecuté `trasluz run` con etiquetas sintéticas. Usé [chiral_block](../guide/quickstart.md) y una pila inventada con cinco cajas, cuatro cilindros y una placa de contexto. Ambas ejecuciones terminaron. La pila reproduce superposición y selección por niveles, sin representar una anatomía real. |
| Interacción | Vista sencilla y completa en español, selección, aislamiento, opacidad con teclado, Cristal, destacar columna, los tres planos, avance, vistas opuestas, marcas, contraste, tema y descarga de PNG. Ventanas de 1440×900, 1024×768, 390×844 y 320×844. En otra sesión de 390×844 verifiqué con toques simulados Cristal, Corte y selección desde la lista. |
| Studio | Ejecuté [scenes.build](../../src/trasluz/app/scenes.py) con la pila y las [recetas V12 y V13](../../src/trasluz/app/recipes.py), incluyendo imágenes. Ambas escenas pasaron guardado, reapertura y verificación de mallas, cámaras y tarjetas. V12 produjo tres cámaras y tres tarjetas, V13 dos cámaras y tres tarjetas. |
| Laboratorio | Revisión de las plantillas versionadas V12, V14, V16 y GOLD. La aplicación usa recetas y no ejecuta esos visores. No se abrieron datos privados. |
| Límites | Sin renders finales de EEVEE o Cycles, dispositivo táctil físico, lector de pantalla, Safari, Firefox, vista incrustada ni prueba de rendimiento en una reconstrucción extensa. Las capturas son sintéticas. La revisión no valida exactitud anatómica ni confiere confianza. |

Para reproducir la pila, usar [render, Item](../../src/trasluz/phantoms/generate.py) y [make_grid](../../src/trasluz/phantoms/grids.py) con forma `(81,81,121)`, paso unitario y centro en cero. Cajas de tamaño `(30,24,12)` a `z=40,20,0,-20,-40`, cilindros paralelos a Z de radio 11 y longitud 5 a `z=30,10,-10,-30`, todos centrados en X e Y. Placa `(44,6,94)` en `(0,-22,0)`. Intensidades arbitrarias 110, 60 y 35. Claves `vertebrae_L1…L5`, `intervertebral_disc_1…4` y `context`. Guardar y seguir el [flujo sintético](../guide/quickstart.md). Para reproducir el modo columna, interceptar **solo en el navegador de prueba** la respuesta del manifiesto y añadir `around_the_spine: ["context"]`, siguiendo [el test existente](../../tests/web/test_viewer.py#L645). Esto prueba la interfaz, no la detección automática del tipo de examen.

### Qué conservar y qué traer del laboratorio

| Ya disponible | Decisión |
|---|---|
| [Scene3D](../../web/js/scene.js) carga GLB, controla órbita, foco y varios niveles de detalle. [Surface](../../web/js/surface.js) diferencia materiales, tramas y procedencia. | Mantener la geometría inmóvil y el dibujo bajo demanda. Conservar las alternativas de giro y zoom mediante botones y la opción de movimiento reducido. |
| [Slices](../../web/js/slices.js) vincula imágenes, contornos y cursor. [Slab](../../web/js/slab.js) distingue espesor, separación, huecos y fuera de cobertura. | Reutilizar el punto común en coordenadas físicas. Los tres planos de la rejilla ya funcionan. Una adquisición inclinada no equivale a un control libre de inclinación. |
| [Foco de columna](../../src/trasluz/core/focus.py) define el contexto. [Ficha](../../web/js/detail.js#L59) ofrece aislamiento y opacidad individual entre 0,1 y 1. | Mantener las reglas deterministas y añadir control continuo del contexto a la vista principal. Ocultar sigue siendo una orden aparte. |
| [V12](../../experiments/spine-lab/v12/viewer12.html#L132) separa mostrar plano, recortar e invertir. Incluye capas, acercamiento y opacidad común. [V14](../../experiments/spine-lab/v14/web14.py) distingue conjuntos. | Llevar esas interacciones al visor común, sin importar sus mallas. Evitar el cambio a ámbar de V12 que sustituye el color del sistema seleccionado. Alternar conjuntos completos. |
| [V16](../../experiments/spine-lab/v16/compare16.html#L198) sincroniza dos cámaras. [GOLD](../../experiments/spine-lab/gold/gold.html#L127) separa el material base de la comparación por vértice. | Ofrecer dos vistas bloqueadas solo con correspondencia comprobada. Conservar etiquetas de versión y leyenda. Una diferencia de superficie no indica cuál es mejor. |

<a id="hallazgos"></a>
## Hallazgos y comprobaciones de aceptación

**Integridad de implementación insuficiente para ampliar los cortes.** La lista, los avisos y las vistas están bien diferenciados. El problema transversal es que el corte, la leyenda y la exportación pueden leer estados distintos. Ocho hallazgos, uno P0 que bloquea ampliar la función, cuatro P1 para la próxima entrega y tres P2 de mejora. Ninguno P3.

| Dimensión | /4 | Evidencia |
|---|---:|---|
| Accesibilidad | 3 | Lista con teclado, rangos nativos y botones de cámara. El nombre accesible del rango omite el plano. Falta prueba con ayudas técnicas. |
| Rendimiento | 2 | Niveles de detalle y caché de contornos. Se reconstruyen imágenes y texturas durante el barrido. |
| Tema y color | 3 | Temas coherentes y materiales por sistema. Faltan equivalencias explícitas entre web y escena editable. |
| Adaptación | 2 | Sin desbordamiento horizontal de la página. Leyendas y barra reducen mucho el área útil. |
| Integridad | 2 | Los estados de cobertura, contraste y visibilidad no siempre coinciden. |
| **Total** | **12/20** | **Aceptable con trabajo importante pendiente.** Juicio técnico del visor probado, sin certificación WCAG. |

### P0 · 01. Una imagen anterior permanece en el corte fuera de cobertura

**Reproducción.** En vista completa, elegir sagital, activar Corte y mover el cursor a un punto fuera de la serie principal. Para la pila usé el mismo acceso de prueba que [test_linked](../../tests/web/test_linked.py#L153), con `viewer.goTo([200,0,0])` desde la consola de desarrollo. La vista 2D indicó «Esta serie no cubre el punto». El 3D conservó el plano, ambas láminas y «Imagen 42 de 81». Se puede guardar esa vista contradictoria. Se reprodujo la navegación por código, sin cargar una segunda serie.

![Prueba sintética. El panel de imágenes informa que falta cobertura mientras la superficie aún muestra una imagen y un índice de corte.](16-figuras/cobertura.png)

**Causa y arreglo.** [goTo](../../web/js/slices.js#L159) conserva la última fracción al salir. [renderCut](../../web/js/app.js#L542) vuelve a leerla sin consultar `outside`. Si falta cobertura, suspender el corte vinculado, retirar texturas y plano con `scene.setCut(null)`, ocultar índice, desactivar avance y mostrar «Corte suspendido · fuera de cobertura». La leyenda y el PNG deben leer el mismo estado efectivo. Conservar la intención del usuario y reanudar al volver a un punto válido. Un hueco requiere su propio aviso y nunca se etiqueta como imagen adquirida.

**Aceptación.** Extender el test de series enlazadas con Corte activo. Probar entrada, salida y retorno. En la salida, cero láminas visibles, plano nulo, sin índice anterior y sin afirmación de imagen en pantalla o PNG. En el retorno, verificar esquinas y píxeles del nuevo plano.

### P1 · 02. El cambio de contraste deja la textura 3D atrasada

En la pila, sagital 41 de 81, activar Corte y pulsar Fin en Ventana. El píxel central del lienzo interior permaneció en 255, aunque [la imagen recalculada](../../web/js/slices.js#L508) daba 191. Al avanzar una posición pasó a 191. Son valores de gris del ejemplo, antes de iluminación y composición. [setUpContrast](../../web/js/app.js#L1019) actualiza NiiVue y no solicita regenerar el corte.

Conectar nivel y ventana al mismo mecanismo de actualización de [renderCut](../../web/js/app.js#L542). Reutilizar los contornos. **Aceptación.** Al modificar cualquiera de los dos rangos sin mover el cursor, el gris de la textura fuente coincide con la función de ventana del visor en el centro y en muestras de referencia. Exportar solo tras completar la actualización vigente.

### P1 · 03. La leyenda puede contradecir la visibilidad y añadir acciones al PNG

Pulsé «Mostrar todo completo» y aislé la caja central. Quedó una de diez piezas visibles y [la leyenda](../../web/js/app.js#L591) siguió diciendo «Todas las estructuras se dibujan completas». En el PNG, [savePicture](../../web/js/app.js#L620) toma el texto del botón junto al estado y produce «tenues.Mostrar todo completo».

Separar estado, ayuda y acción. Mostrar «1 de 10 visibles · selección aislada» y una etiqueta independiente de contexto. Contar solo objetos elegibles en la versión, sin equiparar visibilidad a integridad anatómica. **Aceptación.** Comprobar ocultar, aislar, restaurar y alternar versión en ambos idiomas. El PNG conserva advertencias, procedencia, plano y leyenda, sin textos de botones.

### P1 · 04. El plano y la mitad visible pueden cambiar sin una orden de corte

Al pasar de sencilla a completa, el ejemplo pasó de una pieza a diez y de axial a sagital. [setMode](../../web/js/app.js#L190) restablece selección de capas y distribución. En mosaico [cutPlane](../../web/js/slices.js#L435) usa el paso más largo, ambiguo ante empates. Al mirar desde direcciones opuestas, la normal cambió de signo. [Es intencional](../../web/js/scene.js#L266) y [está probado](../../tests/web/test_viewer.py#L609), pero impide rodear una misma mitad.

Separar la orientación de cámara, el plano y el semiespacio. Conservar «Abrir hacia mí» y añadir «Fijar mitad» e «Invertir». Mantener la elección explícita al cambiar la distribución siempre que siga disponible. **Aceptación.** En modo fijo, una vuelta completa mantiene los mismos puntos de prueba visibles. Invertir dos veces restaura el estado. En modo automático se conserva el comportamiento actual.

### P1 · 05. La leyenda cubre la columna en pantalla estrecha

<img src="16-figuras/movil.png" width="300" alt="Prueba a 390 píxeles. Cuatro avisos cubren la parte superior del modelo y la barra deja Corte fuera del ancho inicial.">

Con Corte, contexto y marcas, [la leyenda](../../web/css/viewer.css#L85) ocupó 169 de 353 px de alto del lienzo a 390 px de ancho y 204 de 353 a 320 px. [La barra](../../web/css/viewer.css#L369) midió 1111 px desplazables en ambos casos. El desplazamiento es intencional. La dificultad es descubrir Corte y ver la parte superior mientras se usa.

Reservar una franja fuera del modelo con plano, cobertura y estado crítico. Desplegar la explicación bajo demanda. Mantener aviso educativo y distintivos de origen. Dejar **Corte · Capas · Ajustar** al alcance inicial y llevar acciones secundarias a un panel inferior. **Aceptación.** Repetir a 320, 390, 768, 1024 y 1440 px, texto ampliado, claro y oscuro. Ninguna alerta tapa la pieza enfocada. Cada gesto tiene botón equivalente. Verificar también en móvil real.

### P2 · 06–08. Controles, materiales y coste de dibujo

| Hallazgo | Cambio y aceptación |
|---|---|
| **06 · Accesibilidad.** [Corte](../../web/index.html#L90) está en la barra 3D y su orientación en otra barra restringida a vista completa. [El rango](../../web/js/app.js#L559) anuncia solo la imagen. | Juntar eje y desplazamiento. Anunciar «Sagital, imagen 42 de 81, reconstruida» cuando corresponda. Ofrecer botones de paso y ángulo, restablecer y foco visible. Verificar con teclado y lector en ES/EN. |
| **07 · Tema.** [Cristal web](../../web/js/scene.js#L475) y [glass editable](../../studio/scene_export.py#L53) aplican efectos distintos. La apariencia cambia al trasladar una explicación. | Diferenciar contexto sin refracción y material de presentación. Verificar con una línea de referencia detrás de una envolvente y con leyenda visible. |
| **08 · Rendimiento.** [crossSection](../../web/js/section.js#L15) recorre todos los triángulos al cambiar de nivel. [cut](../../web/js/slices.js#L462) crea lienzos y [setCut](../../web/js/scene.js#L249) sustituye las texturas. | Medir por fase y reutilizar recursos estables. Tras varios barridos repetidos, objetos y texturas vivos deben estabilizarse y no quedar resultados viejos. No se ha demostrado una fuga. |

**Detector de Impeccable.** Cuatro avisos en [viewer.css](../../web/css/viewer.css) al analizar HTML, JS y CSS. La sombra negra de orientación (184) y el borde de muestra (271) son ayudas de contraste justificadas. Revisar el fondo al pasar el puntero (209) y el tamaño de las marcas (273) contra los tokens. El detector no resolvió la hoja servida bajo `design/` desde el HTML en disco. Los avisos son parciales y no prueban por sí solos una infracción.

<a id="interaccion"></a>
## Cómo debería sentirse el visor

**Recorrido principal.** Seleccionar una pieza en la lista o sobre la escena. Con «Ver entorno» conservarla enfocada junto a las piezas asociadas que ya constan en el modelo. Pulsar Corte, elegir un eje y recorrer la pila. Fijar la mitad y girar hasta ver bien el borde. Cambiar el contexto con un único deslizador. Desactivar el corte devuelve la misma cámara y los mismos colores.

```text
[Columna]  [Ver entorno]  [Aislar]                      [Restaurar vista]

        Modelo 3D                         Imagen vinculada
        [Perspectiva / Paralela]          [Adquirida / Reconstruida / Sin cobertura]
        [Centrar en selección]            [Contorno] [Mapa de etiquetas]

[Corte]   Axial    Sagital    Coronal    Oblicuo        [Alinear cámara]
          [−]       ─────────●──────  [+]               [Invertir]
          [Fijar mitad]  [Mostrar imagen]  [Solo plano] [Restablecer corte]

[Capas]   Selección ──────────●   Contexto ──●────────  [Ocultar contexto]
[Color]   Por sistema  /  Por nivel  /  Personalizado   [Restaurar colores]
```

Esquema de funciones, con un solo panel desplegado a la vez. En vista sencilla usar nombres descriptivos junto al término técnico. En completa habilitar distribución de tres imágenes, ventana, controles numéricos de orientación y comparación. Mostrar solamente opciones respaldadas por la entrada.

| Quiero… | Acción y señal de que funciona |
|---|---|
| Recorrer de arriba abajo | **Axial** desplaza el plano en la dirección superior–inferior. Mostrar flechas en la escena y el sentido del paso según la transformación verificada. |
| Recorrer de un lado a otro | **Sagital** desplaza el plano transversalmente. **Coronal** avanza de delante hacia atrás. Si se desconoce la orientación, usar ejes de rejilla y evitar asignar lados. |
| Ver dónde pasa la imagen sin ocultar superficies | **Solo plano** muestra un marco fino y permite graduar la imagen. No modifica visibilidad. **Recortar** permite retirar una mitad incluso con la imagen apagada. |
| Cortar en diagonal | **Oblicuo** parte del plano actual. Elegir pivote, inclinar en dos ejes o usar «Desde la cámara». Esta última acción copia la dirección una vez. Al soltar, la órbita vuelve a mover la cámara. |
| Examinar una franja | Dos planos paralelos limitan una banda de geometría. Distinguirla de una proyección de intensidades y del espesor de adquisición. Mostrar bordes y control de ancho. |
| Revisar una pieza y volver | **Ver entorno** usa relaciones explícitas de la versión. Si faltan, permitir multiselección manual. No deducir niveles faltantes por orden espacial. Restaurar encuadre, capas y opacidades al salir. |

### Color, transparencia y lectura de profundidad

1. **Por sistema como estado inicial.** Mantener la [regla de color](../../DESIGN.md) y las muestras actuales. Para descubrir el foco basta el halo, el borde y la etiqueta. Conservar tramas, puntos y avisos incluso si se altera el color.
2. **Por nivel como modo explícito.** Reutilizar [la paleta de Studio](../../design/tokens.json#L1420) solo donde exista una clave inequívoca. Por ejemplo, la pareja lumbar `#c99a2e` y `#ecca74` alterna luminosidad. Leyenda «El color representa el nivel» y nombre de cada pieza. Piezas sin clave permanecen neutrales. El modo no describe confianza.
3. **Personalizado y reversible.** Ofrecer muestras por grupo y pieza, vista previa y deshacer. Guardar preferencias de sesión por versión y clave, sin escribir en el GLB, las etiquetas o la receta. Un único valor de presentación alimenta fila, material, halo, línea 2D, máscara, corte y leyenda. Nunca teñir el gris de origen ni sustituir el punteado de lo inferido. El restablecimiento permite volver al valor original.
4. **Tres grados de contexto.** Probar sólido, tenue y oculto. Usar el [0,16 actual](../../design/tokens.json#L767) como punto inicial de tenue. Un control aparte regula la pieza seleccionada. Mostrar si una regla de foco limita el valor pedido. Opacidad cero excluye del dibujo, de la selección y de los contornos de escena. La capa de etiquetas fuente conserva su identidad y control independiente.
5. **Solapamientos.** Primero comparar opacos con bordes más una única capa tenue frente al Cristal actual. Probar dos envolventes cruzadas y una pieza interior en giro completo. Comprobar parpadeo, orden, color y selección. Si persisten saltos, prototipar transparencia ponderada solo para contexto. Es aproximada y puede mezclar profundidades. Usar composición por capas como referencia. La selección por identificador debe seguir el mismo recorte que la imagen.
6. **Cámara paralela.** Añadir modo ortográfico para comparar siluetas sin cambio de tamaño por profundidad. Conservar perspectiva al explorar. Igualar centro y escala aparente en el pivote al alternar. [picture.js](../../web/js/picture.js#L9) reconstruye profundidad con una fórmula de perspectiva. Adaptar también sombras, zoom, encuadre, brújula y selección, o desactivar el sombreado incompatible en el prototipo.

<a id="geometria"></a>
## Contrato propuesto para los cortes

Mantener el estado de visualización separado de la [receta reutilizable](../guide/model.md). Un punto compartido vive en LPS, en milímetros. La malla se queda donde la dejó la reconstrucción. El mismo estado debe gobernar vista 3D, máscara de identificación, contorno, imágenes, leyenda y exportación.

```text
VistaDeCorte
  modo         apagado | solo_plano | mitad | banda
  referencia   serie + versión + rejilla + revisión de la vista
  plano        pivote LPS, ejes u y v, normal n, desplazamiento
  orientación  eje de la rejilla | libre
  mitad        hacia_cámara | fija_positiva | fija_negativa
  imagen       oculta | adquirida | reformateada
  cobertura    válida | hueco | fuera | desconocida
  apariencia   ventana, nivel, opacidad de imagen y contornos
```

**Invariantes para la implementación**

- **Una sola transformación.** Usar [bridge.js](../../web/js/bridge.js) y [coords.py](../../src/trasluz/core/coords.py). Un punto LPS `(x,y,z)` llega a glTF como `(x,z,-y)/1000` y a Blender como `(x,y,z)/1000`. Los vectores no reciben traslación. Para una transformación afín general aplicar la inversa transpuesta a la normal y renormalizar. Con inclinación de la rejilla, calcular la normal a partir de los dos vectores contenidos en el plano. No asumir que coincide con el avance de la pila.
- **Base estable.** Definir `u,v` ortonormales en el plano libre y `n = u × v`. Rotar la base alrededor del pivote. Para el punto `p` y el origen desplazado `o`, evaluar `d = n · (p − o)`. Conservar `d ≥ 0` o `d ≤ 0`, según la mitad. Para una banda de ancho `w`, conservar `|d| ≤ w/2`. Invertir cambia el signo de lectura del recorte, sin voltear la imagen. Limitar el desplazamiento con las proyecciones de las ocho esquinas del volumen o de la caja de escena.
- **Recorte geométrico primero.** Separar [setCut](../../web/js/scene.js#L249) de la textura. Aplicar los planos a materiales, escena de identificadores, máscaras y [pointOf](../../web/js/scene.js#L764). El manipulador modifica un objeto auxiliar. Desactivar órbita mientras se captura, restaurarla al soltar, cancelar o perder foco. Ofrecer pasos, entrada numérica de ángulos y Escape. Con solo mallas, rotular «Corte del modelo · sin imagen».
- **Contorno exacto.** Generalizar [section.js](../../web/js/section.js) sustituyendo el índice de eje por distancia firmada en el mismo sistema. En una arista que cruza, `t = dA/(dA−dB)`. Proyectar la intersección sobre `u,v` y encadenar por arista compartida. Fijar una convención para vértices coplanares, tangencias y duplicados. Si un lazo está abierto, dibujar línea sin cerrar ni rellenar. Si se requiere tapa, usar trama neutra «superficie de corte». Una tapa por stencil exigiría revisar el framebuffer actual, que se crea sin stencil.
- **Imagen después.** Muestrear el centro de cada píxel del plano mediante la afín inversa de la serie válida. Conservar la ruta de índice exacto al coincidir con una sección adquirida. En una reconstrucción multiplanar (MPR), interpolación lineal de intensidades y vecino más próximo para etiquetas categóricas. Aplicar ventana después de interpolar. Compartir la misma imagen base en 2D y 3D. Transparencia y aviso donde falte soporte, sin extrapolar extremos ni cubrir huecos conocidos. Identificar «Reconstruida» en pantalla y PNG. Si se desconoce el origen, no llamar «adquirida» a la imagen.
- **Evidencia.** Conservar el filtro de [caras elegibles](../../web/js/app.js#L552) y las [reglas de fidelidad](../guide/verification.md). No pegar imágenes sobre piezas modeladas por IA o ilustrativas. Separar el fin de cobertura de un corte solicitado. No mostrar correspondencias entre series sin registro aceptado. Para una radiografía plana mantener la referencia 2D. Ningún ajuste de presentación cambia nivel de evidencia, estado o geometría.
- **Consistencia temporal.** Cada cambio de plano, fuente, ventana, versión o detalle incrementa una revisión. Descartar respuestas anteriores. Durante el arrastre mostrar geometría inmediata y retirar la imagen anterior si ya no corresponde. Al soltar, colocar solo imagen y contornos de la revisión vigente. Una captura espera esa revisión o informa que sigue actualizándose.

### Rendimiento comprobable

En la pila de diez piezas con 60 792 triángulos visibles en `lod0`, a 1440×900 en el equipo descrito, recorrí doce posiciones sagitales en ciclo. Tras diez iteraciones de calentamiento, medí 60 eventos `input` hasta el segundo `requestAnimationFrame`. Mediana **33,3 ms**, percentil 95 **34,3 ms**. La espera incorpora dos callbacks por diseño. No mide finalización de GPU, tiempo exclusivo del corte ni FPS, y carece de valor predictivo para un modelo complejo.

| Orden | Intervención | Cómo decidir |
|---|---|---|
| 1 | Instrumentar `_image`, intersecciones, subida, dibujo y [lectura de identificación](../../web/js/scene.js#L735). Registrar tamaño de escena, resolución, dispositivo y versión. | Repetir la misma ruta con la pila y una escena sintética densa. Separar carga inicial de interacción, p50/p95 y memoria tras repetir. Meta propuesta de previsualización p95 inferior a 50 ms desde entrada hasta actualización visible, con medición específica de presentación. |
| 2 | Reutilizar lienzos y texturas si las dimensiones coinciden. Invalidar por geometría, plano y contraste según corresponda. Sacar de la búsqueda cajas que no cortan el plano. | Cien recorridos sin crecimiento sostenido de texturas. Al cambiar ventana no se vuelven a intersectar triángulos. Misma salida final que la referencia. |
| 3 | Agrupar cambios de visibilidad en una actualización. Diferir el trabajo de alta resolución durante el arrastre. Usar un trabajador local solo si predominan cálculos de CPU. | Probar pérdida de captura, cambio de versión y retorno rápido al mismo plano. Sin bloqueo del teclado, mensajes atrasados ni transferencia que invalide los buffers dibujados. |
| 4 | Solo si el perfil lo justifica, evaluar un índice espacial BVH en copia o modo indirecto, y menor coste de sombras y multisampling al mover. | Comparar tiempo de construcción, RAM y p95. Conservar índices y posiciones originales. Recuperar calidad al soltar. Retirar si cuesta más que el recorrido directo. |

<a id="blender"></a>
## Blender y elección del motor

| Opción | Uso recomendado | Condición para avanzar |
|---|---|---|
| Three.js WebGL 2 + NiiVue instalados | Camino principal. Ya hay controles, GLB, sombreado, selección, niveles de detalle e imágenes enlazadas. | Implementar en módulos pequeños con las dependencias locales. Antes de incorporar complementos, revisar licencia comercial, versiones, hashes, CSP y funcionamiento sin red. |
| vtk.js o Cornerstone3D | Prototipo separado de MPR si la ruta actual no cubre rotación y sincronización. | Comparar el mismo fantoma oblicuo, uso de memoria, tamaño del paquete y correspondencia de píxeles. Evitar mantener dos volúmenes y dos juegos de controles en producción. |
| WebGPU y TSL | Evaluación posterior. [La guía de migración](https://threejs.org/manual/pages/webgpurenderer) exige portar materiales modificados y shaders propios. | Exigir paridad en tramas, selección, profundidad, corte y exportación antes de proponer sustitución. Disponer de backend WebGL 2 no resuelve esa migración. |
| Blender | Escenas portátiles y láminas de revisión desde trabajos validados. | Mantener Studio GPL en proceso separado. Validar cada trabajo y conservar las comprobaciones al reabrir. |

### Tres cambios en Studio

1. **Distinguir escena editable y lámina.** [scene_export.py](../../studio/scene_export.py#L56) usa transmisión 0,82 e índice de refracción 1,32 para `glass`. [Studio](../../studio/kit/stage.py) compone capas sin desviar el fondo. Proponer «Transparencia de revisión» sin refracción y reservar el efecto óptico para presentación identificada. Comparar una retícula a través de la envolvente. Verificar que se conservan posiciones e índices. La reapertura superada no comprueba el aspecto del render.
2. **Compartir el encuadre.** [cutaway](../../studio/templates/look.py#L78) calcula su profundidad desde las piezas y la dirección. [Las tarjetas](../../src/trasluz/app/scenes.py#L85) se distribuyen por la pila. Ninguno de esos procesos reproduce por contrato el corte interactivo. Proponer una versión de trabajo validada que acepte plano, cámara, selección, ventana y estilo vinculados a esa ejecución. Mantener tarjetas ocultas por defecto y la elección explícita de incluir píxeles. Validar esquinas, sentido, encuadre y origen en el archivo reabierto. Conservar el flujo actual sin parámetros nuevos.
3. **Banco de comparación.** Sobre el mismo fantoma congelar una vista general por niveles, una pieza con contexto y un corte con imagen. Probar `atlas`, `levels`, `layers`, `crystal` y `cutaway` en órdenes válidas separadas. Registrar versión, motor, transformación de color, muestras, resolución y equipo. Exigir salida válida y `render.json` para las láminas. Evaluar en otra rama las novedades 5.3 sobre la base 5.2, sin actualizar Studio durante la auditoría.

<a id="entregas"></a>
## Plan de entregas

| Orden | Trabajo, dependencia y responsable sugerido | Criterio de salida |
|---|---|---|
| **A · Sincronización** | Visor y pruebas. Resolver 01–03 en `app.js`, `slices.js`, `strings.js`. Primero añadir casos que fallen. | Cobertura, contraste y PNG coherentes al navegar, aislar y cambiar de serie. |
| **B · Corte básico y móvil** | Interfaz y escena. Sobre A, abordar 04–06. Reutilizar conceptos de V12, tres ejes, bloqueo, inversión, plano independiente, restablecer. | Completar el recorrido principal por teclado y tacto. Cambio de vista sin perder plano ni aislamiento. |
| **C · Capas y color** | Visor y diseño. Tras A, unificar estilos y controles, resolver 07. Puede avanzar junto con B. | Muestra, malla, contorno y leyenda coinciden en ambos temas. Al restaurar, geometría y tramas idénticas al inicio. |
| **D · Plano libre** | Geometría y web. Sobre B, primero solo malla, después MPR y banda. Perfilar 08 desde A. | Planos de prueba a 0°, 30°, 45° y 90°, rejilla inclinada, anisotrópica e invertida, huecos, aristas tangentes y dos superficies anidadas. Comparar con intersecciones analíticas y una rampa de intensidad conocida. |
| **E · Paridad de presentación** | Studio y visor. Tras C y D, cámara paralela, vista doble y trabajo de exportación versionado. | El mismo pivote y esquinas coinciden tras ida y vuelta. El material de revisión conserva el fondo. No mezclar versiones ni modificar la receta guardada. |
| **F · Experimentos opcionales** | Laboratorio con datos sintéticos o públicos autorizados. | Solo promover si mejoran una tarea observada frente a la base. Sin esta evidencia, dejar en laboratorio. |

**Experimentos de F.** Recorrido animado manual con pausa y pasos, sin reproducción automática. Reconstrucción curva a lo largo de una línea trazada por la persona, siempre junto a la vista de origen, rotulada como deformada y sin derivar medidas. Volumen directo opcional con función de transferencia separada de las superficies. Transparencia ponderada solo si las capas actuales fallan. No usar splats como sustituto de una malla comprobada.

**Pruebas de salida.** Comparar también `chiral_block` y una rejilla oblicua contra sus definiciones. Al terminar cada interacción comparar buffers de posición e índices, mapa de etiquetas e informe con el estado inicial. Para la rampa, verificar píxel a píxel dentro de cobertura y que las etiquetas sean siempre valores del mapa. Para la selección, probar un objeto delante, otro detrás y un punto recortado. Documentar fallos y omisiones por separado.

```sh
# Ejecutado durante esta auditoría, 392 pruebas superadas
.venv/bin/python -m pytest tests/design tests/web/test_vendor.py tests/studio/test_validate_job.py tests/studio/test_kit.py tests/studio/test_looks.py

# Para las entregas, con las dependencias de navegador y Studio de la guía de pruebas
.venv/bin/python -m pytest -rs tests/web tests/design tests/studio tests/app/test_app_scenes.py
```

La primera orden comprueba contratos, diseño y utilidades. Las pruebas interactivas se hicieron por separado con Playwright para Node. La segunda es la batería propuesta, pendiente de ejecución completa. [Requisitos de pruebas](../guide/testing.md).

**Revisión de interfaz recomendada.** En orden, `$impeccable harden` para 01–03, `$impeccable clarify` para 04 y 06, `$impeccable adapt` para 05, `$impeccable colorize` para 07, `$impeccable optimize` para 08 y `$impeccable polish` al cerrar. Pueden aplicarse por separado o en conjunto. Repetir `$impeccable audit` tras las correcciones.

<a id="fuentes"></a>
## Investigación externa · 48 fuentes comentadas

Consulta del 28 de diciembre de 2026. Incluye artículos, especificaciones, documentación, repositorios y demostraciones. La última columna contiene decisiones o experimentos propuestos para el proyecto. Las páginas de documentación viva pueden describir versiones distintas de las instaladas. Antes de integrar una API, contrastarla con la copia local y repetir las pruebas.

### Manipulación de la escena, materiales y rendimiento

| N.º | Fuente consultada | Idea y uso en este proyecto |
|---:|---|---|
| 1 | [Three.js · Plane](https://threejs.org/docs/pages/Plane.html) | Describir un plano mediante normal unitaria y constante permite desplazarlo e invertirlo sin tocar la malla. |
| 2 | [Three.js · Material](https://threejs.org/docs/pages/Material.html) | Usar recorte por material para que marco, identificadores y contexto tengan una política explícita. Verificar el signo con una caja. |
| 3 | [Three.js · WebGLRenderer](https://threejs.org/docs/pages/WebGLRenderer.html) | Activar recorte local y registrar los costes de las distintas pasadas. Evitar un plano global que oculte también las ayudas. |
| 4 | [Three.js · TransformControls](https://threejs.org/docs/pages/TransformControls.html) | Anclar el manipulador al pivote auxiliar. Limitar traslación a la normal y permitir rotación controlada. |
| 5 | [Three.js · clipping con stencil](https://threejs.org/examples/webgl_clipping_stencil.html) | Referencia para tapas sin modificar vértices. Comparar con contorno abierto y probar huecos internos antes de habilitar. |
| 6 | [Three.js · OrthographicCamera](https://threejs.org/docs/pages/OrthographicCamera.html) | Mantener tamaño aparente independiente de profundidad para comparar perfiles desde una dirección fija. |
| 7 | [Three.js · Transparency](https://threejs.org/manual/pages/transparency.html) | La ordenación por objeto no resuelve todas las intersecciones. Incluir láminas cruzadas en la regresión. |
| 8 | [Three.js · Color Management](https://threejs.org/manual/pages/color-management.html) | Definir entrada sRGB, cálculo lineal y una única conversión de salida. Revisar también la pasada final propia. |
| 9 | [three-mesh-bvh · repositorio](https://github.com/gkjohnson/three-mesh-bvh) | Probar consultas espaciales en escenas densas. Evitar reorganizar el índice original al construir el árbol. |
| 10 | [Three.js · Rendering on Demand](https://threejs.org/manual/pages/rendering-on-demand.html) | Agrupar cambios en un cuadro y detener el bucle cuando no hay interacción ni transición pendiente. |
| 11 | [Three.js · Cleanup](https://threejs.org/manual/pages/cleanup.html) | Inventariar materiales, objetivos y texturas al alternar versiones. Liberar únicamente recursos sin consumidores. |
| 12 | [Three.js · migración a WebGPU](https://threejs.org/manual/pages/webgpurenderer) | Inventariar ShaderMaterial y onBeforeCompile. Presupuestar la reescritura en TSL antes de elegir motor. |
| 13 | [MDN · buenas prácticas de WebGL](https://developer.mozilla.org/en-US/docs/Web/API/WebGL_API/WebGL_best_practices) | Perfilar lecturas síncronas de píxeles y memoria por resolución. Priorizar respuesta al clic frente a preselección continua. |
| 14 | [MDN · OffscreenCanvas](https://developer.mozilla.org/en-US/docs/Web/API/OffscreenCanvas) | Probar dibujo de contornos fuera del hilo principal con ruta alternativa si falta soporte. Contabilizar transferencia. |

### Cortes, series enlazadas y visores de referencia

| N.º | Fuente consultada | Idea y uso en este proyecto |
|---:|---|---|
| 15 | [3D Slicer · Markups](https://slicer.readthedocs.io/en/latest/user_guide/modules/markups.html) | Usar un plano manipulable y una región de interés seleccionables sin confundirlos con estructuras. |
| 16 | [3D Slicer · Models](https://slicer.readthedocs.io/en/latest/user_guide/modules/models.html) | Heredar visibilidad, color y opacidad por rama con excepciones por pieza. Mostrar estado mixto. |
| 17 | [3D Slicer · Reformat](https://slicer.readthedocs.io/en/latest/user_guide/modules/reformat.html) | Separar origen, normal, rotación y retorno a la orientación predefinida. Conservar el pivote. |
| 18 | [3D Slicer · Volume Rendering](https://slicer.readthedocs.io/en/latest/user_guide/modules/volumerendering.html) | Explorar ray casting del volumen con función de transferencia propia y leyenda de intensidad independiente. |
| 19 | [3D Slicer · sistemas de coordenadas](https://slicer.readthedocs.io/en/latest/user_guide/coordinate_systems.html) | Dejar explícita la transición entre espacio físico y rejilla. Verificar RAS y LPS con un patrón asimétrico. |
| 20 | [DICOM PS3.3 · Image Plane Module](https://dicom.nema.org/medical/dicom/2026c/output/chtml/part03/sect_C.7.6.2.html) | Basar los planos adquiridos en posición, orientación y espaciado de píxeles. Validar centro del primer píxel y orden de los ejes. |
| 21 | [VTK · vtkImageReslice](https://vtk.org/doc/nightly/html/classvtkImageReslice.html) | Contrastar el muestreo oblicuo contra una referencia de ejes, origen y paso de salida conocidos. |
| 22 | [VTK · vtkPlaneCutter](https://vtk.org/doc/nightly/html/classvtkPlaneCutter.html) | Usar una implementación independiente para contrastar intersecciones geométricas en el banco sintético. |
| 23 | [VTK · vtkResliceCursorWidget](https://vtk.org/doc/nightly/html/classvtkResliceCursorWidget.html) | Ensayar un cursor común con líneas de intersección manipulables en cada imagen. |
| 24 | [ITK · ResampleImageFilter](https://docs.itk.org/projects/doxygen/en/latest/classitk_1_1ResampleImageFilter.html) | Separar interpolación de datos continuos y discretos. Verificar que remuestrear etiquetas nunca inventa clases. |
| 25 | [Cornerstone3D · demostración MPR Reformat](https://www.cornerstonejs.org/live-examples/mprreformat) | Conservar la orientación base de cada vista cuando se inclina el conjunto. |
| 26 | [Cornerstone3D · CrosshairsTool](https://www.cornerstonejs.org/docs/api/tools/classes/crosshairstool/) | Diferenciar el arrastre del centro y los tiradores de rotación o espesor. Proporcionar alternativas por botón. |
| 27 | [Kitware · vtk.js](https://github.com/Kitware/vtk-js) | Evaluar su representación web como prototipo aislado para MPR y volumen antes de añadir un segundo motor. |
| 28 | [NiiVue · repositorio anterior](https://github.com/niivue/niivue) | Anclar las pruebas a la API instalada, pues el repositorio anterior distingue su línea de la moderna. |
| 29 | [NiiVue · monorepositorio](https://github.com/niivue/mono) | Evaluar la API moderna en una rama y repetir pruebas de fracciones, orientación, ventana y tamaño de descarga. |

### Investigación sobre columna, contexto y transparencia

| N.º | Fuente consultada | Idea y uso en este proyecto |
|---:|---|---|
| 30 | [Generation of curved planar reformations from magnetic resonance images of the spine](https://pubmed.ncbi.nlm.nih.gov/17354765/) | Fundamenta ensayar una vista longitudinal curva, con guía visible en la vista original. No asumir que conserva distancias. |
| 31 | [Dagstuhl · Illustrative Focus+Context Approaches](https://drops.dagstuhl.de/storage/02dagstuhl-follow-ups/dfu-vol001/DFU.SciViz.2010.136/DFU.SciViz.2010.136.pdf) | Comparar el foco por contorno, apertura localizada y transparencia global mediante tareas de localización. |
| 32 | [TU Wien · Importance-Driven Volume Rendering](https://www.cg.tuwien.ac.at/research/vis/adapt/2004_idvr/) | Tomar la selección expresa como prioridad gráfica, manteniendo contexto periférico. Evitar asignar importancia clínica automática. |
| 33 | [McGuire y Bavoil · Weighted Blended Order-Independent Transparency](https://www.jcgt.org/published/0002/02/09/paper.pdf) | Comparar acumulación ponderada de fragmentos con la ordenación actual. Documentar sesgo de color y casos de mezcla. |
| 34 | [Cesium · transparencia ponderada en WebGL](https://cesium.com/blog/2014/03/14/weighted-blended-order-independent-transparency/) | Referencia de implementación para presupuestar buffers, composición y compatibilidad del navegador. |
| 35 | [Easy3D · DualDepthPeeling](https://3d.bk.tudelft.nl/liangliang/software/easy3d_doc/html/classeasy3d_1_1_dual_depth_peeling.html) | Usar extracción de capas desde ambos extremos como comparador de calidad y coste en geometrías anidadas. |

### Blender y Studio

| N.º | Fuente consultada | Idea y uso en este proyecto |
|---:|---|---|
| 36 | [Blender 5.1 · Rendering](https://developer.blender.org/docs/release_notes/5.1/rendering/) | El nodo Raycast permite ensayar contornos estilizados en imágenes explicativas. Mantener la intersección geométrica como fuente de la sección. |
| 37 | [Blender 5.1 · EEVEE](https://developer.blender.org/docs/release_notes/5.1/eevee/) | El trazado de ese nodo en espacio de pantalla limita la información de objetos ocultos. No usarlo para decidir qué existe tras una superficie. |
| 38 | [Blender 5.2 LTS · EEVEE](https://developer.blender.org/docs/release_notes/5.2/eevee/) | Los cambios en trazado y energía pueden alterar el aspecto. Repetir referencias de brillo y grosor aparente al actualizar. |
| 39 | [Blender 5.2 LTS · Cycles](https://developer.blender.org/docs/release_notes/5.2/cycles/) | Evaluar caché de texturas solo bajo presión de memoria. Mantener las referencias a resolución controlada en la salida final. |
| 40 | [Blender 5.2 LTS · Rendering](https://developer.blender.org/docs/release_notes/5.2/rendering/) | Probar Thin Wall en láminas ilustrativas y revisar espacios de entrada. No representar con ese ajuste el espesor real del modelo. |
| 41 | [Blender 5.2 LTS · Compositor](https://developer.blender.org/docs/release_notes/5.2/compositor/) | Probar Blank Image para un fondo constante y comparar el contraste de los bordes en ambos temas. |
| 42 | [Blender 5.3 · EEVEE y visor](https://developer.blender.org/docs/release_notes/5.3/eevee/) | Evaluar Material Lighting para separar visualmente sombra y borde sin alterar geometría. Hacer una comparación con iluminación fija. |
| 43 | [Blender 5.3 · Compositor](https://developer.blender.org/docs/release_notes/5.3/compositor/) | Ensayar una pila de efectos controlada y revisar nombres de archivos de salida. Evitar incluir nombres de escenas en exportaciones por defecto. |
| 44 | [Blender 5.3 · Rendering](https://developer.blender.org/docs/release_notes/5.3/rendering/) | La interoperabilidad de color merece un ensayo. Los splats gaussianos no reemplazan la conectividad de triángulos que necesitan los cortes actuales. |

### Accesibilidad de la herramienta

| N.º | Fuente consultada | Idea y uso en este proyecto |
|---:|---|---|
| 45 | [W3C · WCAG 2.2, 2.5.7](https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements.html) | Ofrecer avance, inversión y giro por pulsación única como alternativas al arrastre. |
| 46 | [W3C · WCAG 2.2, 1.4.1](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html) | Duplicar el significado del color mediante texto, tramas y estilo de línea, incluso al personalizar. |
| 47 | [W3C · WCAG 2.2, 2.5.8](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html) | Comprobar objetivos de 24 × 24 píxeles CSS o excepciones aplicables. Proponer 44 × 44 para acciones táctiles principales. |
| 48 | [W3C · patrón de deslizador](https://www.w3.org/WAI/ARIA/apg/patterns/slider/) | Conservar rangos nativos, nombres, valores comprensibles y atajos de teclado. Probar tecnologías de asistencia táctil. |
