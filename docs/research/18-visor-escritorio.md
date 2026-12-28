# Auditoría del visor de escritorio

28 de diciembre de 2026 · [Guía de uso](../guide/viewer.md) · [Plan de visualización de columna](16-spine-visualization.md)

**El lienzo pasó del 18,4 % al 76,0 % de la ventana** en la prueba de 1440 × 830. La vista sencilla abre el modelo centrado. Quien necesite comparar con el estudio puede abrir **Imágenes originales** sin cambiar de vista.

| Antes | Después |
| --- | --- |
| [![Vista anterior con ambas columnas y los avisos desplegados](18-figuras/antes.png)](18-figuras/antes.png) | [![Modelo centrado y paneles cerrados](18-figuras/despues.png)](18-figuras/despues.png) |

Las capturas usan bloques sintéticos y estados simulados. Miden la interfaz integrada de la aplicación. El visor independiente de GOLD 02 y las páginas de comparación conservan su distribución.

## Qué interrumpía la exploración

| Hallazgo | Cambio aplicado | Cómo comprobarlo |
| --- | --- | --- |
| El estado de preparación, el historial y los datos del procesamiento empujaban el modelo hacia abajo. | El título abre los datos, la edición, el selector de procesamiento y el historial. | Abrir el título y pulsar Esc. El menú se cierra y devuelve el foco. |
| La revisión de IA y las instrucciones ocupaban varias líneas incluso al ver el modelo medido. | **Revisión** reúne el texto, los avisos y las acciones. El botón indica si la revisión está en curso, falló o requiere cambios. | Abrir el menú y comprobar el detalle. La versión activa y sus advertencias siguen en el visor. |
| La lista y el informe reducían el espacio del modelo incluso sin selección. | **Estructuras**, **Imágenes originales** e **Información** se abren a demanda. Seleccionar una pieza abre su ficha. | Abrir y cerrar los paneles con un corte activo. Se conservan el plano y el color elegido. |
| Cambiar de tarea exigía recorrer varias zonas de la pantalla. | La barra inferior reúne contexto, avisos de fiabilidad, corte, capas, encuadre, captura y cámara. | Probar **Corte** y **Capas**. Comprobar que los controles dejan visible el modelo. |

[![Prueba con los tres paneles y un corte activo](18-figuras/corte.png)](18-figuras/corte.png)

## Referencias de diseño y decisiones

- **Shapr3D** recibió un [Apple Design Award en 2020](https://developer.apple.com/design/awards/2020/). De su [espacio de modelado](https://support.shapr3d.com/hc/en-us/articles/7873880676508-Shapr3D-modeling-space) y su [gestor de objetos](https://support.shapr3d.com/hc/en-us/articles/7873936188956-Items-Manager) tomamos la lista lateral opcional. Sus [herramientas contextuales](https://support.shapr3d.com/hc/en-us/articles/7378907587484-Accessing-tools) inspiraron la ficha al seleccionar.
- **Crouton**, premiada en [Interacción en 2024](https://developer.apple.com/design/awards/2024/), organiza la información alrededor de la tarea actual. Aplicamos ese criterio al separar los datos del examen de los controles de exploración.
- **Final Cut Pro** permite [mostrar u ocultar el inspector](https://support.apple.com/en-jo/guide/final-cut-pro/ver2a27194eb/mac). Adaptamos el acceso directo desde la barra y la recuperación del espacio al cerrarlo.
- **OHIF** organiza [el visor](https://docs.ohif.org/user-guide/viewer/) con paneles y una [barra de herramientas](https://docs.ohif.org/user-guide/viewer/toolbar/). Conservamos un acceso permanente a las imágenes y reservamos el centro para la representación.

## Prueba y límites

En Chrome de escritorio se abrió el mismo objeto de prueba en español y tema oscuro, con dos procesamientos, avisos y revisión incompleta simulados. Se midió el rectángulo CSS de `#model` al terminar la carga, sin paneles abiertos manualmente. El porcentaje se obtiene al dividir el área del lienzo por el área de la ventana útil del navegador.

| Ventana en píxeles CSS | Lienzo anterior | Lienzo nuevo | Área anterior → nueva |
| --- | --- | --- | --- |
| 1024 × 768 | 595 × 206 | 1024 × 529 | 15,6 % → 68,9 % |
| 1280 × 720 | 567 × 268 | 1280 × 521 | 16,5 % → 72,4 % |
| 1440 × 830 | 675 × 326 | 1440 × 631 | 18,4 % → 76,0 % |
| 1920 × 1080 | — | 1920 × 881 | 81,6 % con el cambio |

La medida describe el espacio disponible para dibujar. La superficie visible de cada objeto depende del encuadre y de la geometría. Abrir las tres herramientas laterales y un corte dejó 706 × 445 en la prueba de 1440 × 830. Las etiquetas largas, una segunda versión o un chat abierto pueden reducir esa cifra.

También se comprobó el cambio de tamaño a 390 × 844 y el regreso a escritorio, el cambio de idioma y el tema claro. En ventanas de 720 a 1099 píxeles la lista alterna con el lado derecho. Por debajo de 720 se mantiene la bandeja móvil. Queda por medir con usuarios cuánto tardan en localizar un aviso o comparar una pieza con su imagen.
