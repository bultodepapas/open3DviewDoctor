# Manual de open3DviewDoctor

[Inicio del proyecto](../README.md) · [Instalación y configuración del servidor](instalacion.es.md)

Abra la [demo pública GOLD](#explorar-la-demo-pública-gold) para explorar una reconstrucción o [cree un examen de prueba](#crear-un-examen-de-prueba) para practicar desde el procesamiento hasta la descarga. Ambas opciones funcionan sin subir archivos ni configurar segmentación, chat o Blender.

## Primer acceso

1. Abra [http://127.0.0.1:8080](http://127.0.0.1:8080) en el mismo equipo o use el [túnel SSH](instalacion.es.md#entrar-desde-otro-equipo) para entrar desde otro. Elija **Español** en la barra superior.
2. Introduzca el **Código de la terminal** de un solo uso. Escriba dos veces una contraseña de al menos 10 caracteres y pulse **Guardar la contraseña**. Para volver a entrar, basta con la contraseña.
3. Elija **Quiero ver mis propios exámenes** o **Soy profesional de la salud**. Ambos modos comparten datos y contraseña. Puede cambiar de modo en **Ajustes**.

| Acción | En **Mis exámenes** | En **Pacientes** |
| --- | --- | --- |
| Pulsar el nombre del examen | Se abre el visor si hay un modelo. | Se abre el informe si está disponible. |
| Leer el informe | **Detalles y archivos** | **Informe** |
| Revisar versiones | **Detalles y archivos** | **Procesamientos** |
| Descargar resultados | **Detalles y archivos** → **Archivos** | **Archivos** |

Antes de abrir el primer modelo en el navegador, lea el aviso y pulse **He leído esto**.

> **open3DviewDoctor es un software educativo y de investigación. No es un dispositivo médico, no ha sido autorizado, aprobado ni certificado por el INVIMA, la FDA ni ninguna otra autoridad, y no cuenta con marcado CE. No lo use para diagnóstico, tratamiento, planeación quirúrgica ni decisiones clínicas. El modelo 3D es una reconstrucción aproximada generada por computador. Puede estar incompleto o ser incorrecto, no busca enfermedades, y que no se vea un problema no significa que no exista. Las imágenes originales y el informe de su médico siempre tienen prioridad.**

## Explorar la demo pública GOLD

![Visor GOLD 03 con el plano de corte y los controles de resonancia en español](images/gold-03-visor.png)

1. En la tarjeta **Resonancia de columna lumbar**, pulse **Explorar en 3D**. La primera vez, el servidor descarga la demo desde GitHub y verifica la copia. Después puede volver a abrirla sin conexión.
2. Arrastre para girar y use la rueda para acercar o alejar. En **Capas**, elija una estructura y cambie su color u opacidad.
3. Abra **Cortes de RM**, elija una serie y mueva el deslizador. El contador incluye solo los cortes de la muestra. Puede haber saltos entre ellos.
4. Active **Plano en 3D** para situar la imagen en el modelo. Marque **Recortar en el plano** para ver una mitad y pulse **Invertir** para ver la otra. **Restablecer vista** reinicia la cámara, los cortes y las capas.

GOLD identifica una edición experimental sin validación clínica. La demo está separada de sus exámenes y carece de informe y chat. **Eliminar demo** retira la muestra de esta instalación de forma permanente. Sus exámenes se conservan.

## Crear un examen de prueba

Abra **Añadir un examen**. Si **Mis exámenes** está vacío, ya verá el formulario. Sin seleccionar archivos, pulse **Añadir un objeto de prueba**. Si el botón está oculto, pulse **Quitar selección**.

![Formulario sin archivos. El botón Añadir un objeto de prueba está debajo de la receta.](images/ejemplo-inicio.png)

La aplicación guarda en la biblioteca un objeto sintético con contornos conocidos. Funciona sin conexión. Cuando aparezca **Listo**, abra **Modelo e imágenes**, seleccione una pieza, vea su contorno y [guarde una captura](#guardar-y-exportar).

## Importar imágenes

**Suba únicamente estudios propios, datos públicos autorizados u objetos de prueba.** La aplicación no anonimiza los archivos, tampoco en modo profesional.

Para reconstruir una tomografía (TC) o una resonancia (RM), el servidor necesita [TotalSegmentator en un entorno separado](instalacion.es.md#elegir-la-edición) para obtener los contornos. Compruebe en **Ajustes** → **Qué puede hacer esta instalación** que el modelo de segmentación esté configurado.

1. En **Añadir un examen**, arrastre o seleccione un solo estudio.
   - Para **DICOM**, use los archivos originales, la carpeta que los contiene o un único ZIP con esos archivos.
   - Para **NIfTI**, elija un volumen 3D en `.nii` o `.nii.gz`. Indique **TC (tomografía)** o **RM (resonancia)** solo si conoce el tipo de estudio.
2. Indique el origen de las imágenes. En el modo personal, despliegue **Estas imágenes no son mías** para identificar datos públicos o sintéticos.
3. En **Receta de modelado**, empiece con **Reconstrucción adaptativa**. Consulte **Pasadas e instrucciones** para ver los pasos. El nombre y las etiquetas son opcionales.
4. Lea la declaración de uso y márquela si corresponde. Pulse **Subir y crear el modelo 3D**. Mantenga la página abierta durante la subida.
5. Cuando vea **En espera** o **En proceso**, puede cerrar la página. Deje el servidor en marcha y consulte el resultado en la biblioteca.

Las capturas de pantalla, las fotos y las radiografías no producen superficies 3D. Una radiografía DICOM compatible puede usarse como [referencia plana en Blender](#guardar-y-exportar).

## Usar el visor

En **Modelo e imágenes**, elija **Vista sencilla** para empezar con el modelo o **Vista completa** para ver también las imágenes. En una pantalla de escritorio, **Esc** cierra el último panel abierto.

- Busque, seleccione u oculte una pieza en **Estructuras**. Haga clic en el modelo para localizar ese punto en **Imágenes originales**. **Información** muestra detalles de la selección.
- En **Corte**, elija **Axial**, **Sagital** o **Coronal**. Seleccione **Corte con imagen** y avance con las flechas o el deslizador. **Fijar mitad** conserva la parte visible al girar. **Oblicuo · solo modelo** corta la geometría sin generar una imagen nueva.
- En **Capas**, cambie los colores y la opacidad del contexto. Use **Ajustar** para volver a encuadrar el modelo. Estos controles solo cambian la visualización.

![Objeto sintético con la lista de estructuras, el corte con imagen y el panel de imágenes originales](images/ejemplo-corte.png)

*Para reproducir esta vista con el objeto de prueba, abra **Estructuras** e **Imágenes originales** y active **Corte** en la barra inferior.*

## Leer el informe

Empiece por **Resumen**, **Límites** y **No se evaluó**. En la tabla **Estructuras** del informe de fidelidad, **Cómo se creó** explica el origen de cada forma y **Estado** resume sus comprobaciones.

Si aparece **Revisar con cuidado**, lea **Motivos** y despliegue **Comprobaciones**. Una comprobación sin ejecutar no aporta evidencia. Omitir una estructura no indica que falte en la persona. Las cifras de **Mostrar mediciones** describen el modelo aproximado.

## Organizar la biblioteca

- Use **Editar** o **Ponerle un nombre** para añadir notas y etiquetas. Busque por texto o use **Filtrar por etiqueta**.
- En **Pacientes**, cree un **Paciente nuevo** con una etiqueta ficticia y asígnele un examen de prueba desde **Editar**.
- En el visor, abra **Modelo** → **Procesar de nuevo** para probar otra receta conservando el resultado anterior. Use **Modelo** para cambiar de versión.
- Pulse el título del examen y elija **Historial** para revisar los cambios. Use **Comparar** en la lista de procesamientos si hay resultados compatibles.
- **Eliminar este examen** borra sus archivos y procesamientos del servidor. Es irreversible. Las descargas permanecen en su equipo.

## Guardar y exportar

| Qué desea guardar | Cómo hacerlo |
| --- | --- |
| La vista actual | Pulse el icono **Guardar esta imagen** para descargar un PNG con los avisos. |
| El modelo o el informe | En **Archivos**, pulse **Descargar** junto a **Modelo 3D medido (GLB)** o **Informe de fidelidad (JSON)**. Las versiones de IA se descargan por separado. |
| Una imagen de Blender | Abra **Vistas** y pulse **Guardar** bajo la imagen. Generarla requiere el ejecutable de Blender en el servidor. |
| Una escena editable | Pulse **Blender**, revise la receta y elija **Descargar .blend**. La escena usa las superficies originales, sin los cambios de IA. Los cortes opcionales pueden contener texto identificable. |

La [exportación a Blender](guide/blender.md) también admite una sola radiografía DICOM monocroma CR o DX como referencia 2D sin profundidad ni escala física. Si faltó el segmentador y se identificó un único volumen, puede ofrecer el corte central como referencia.

## Privacidad y chat

Los archivos se guardan en el servidor de la aplicación. Mantenga en privado los originales, las descargas y las capturas. Use **Cerrar sesión** cuando termine.

El chat es opcional. El proveedor elegido en **Ajustes** puede recibir sus mensajes y datos del informe. En **Preguntar**, revise el destinatario y abra **Ver los datos que se envían primero** antes de autorizar el envío. No incluya datos privados ni claves. Reserve DeepSeek para pruebas autorizadas con datos públicos o sintéticos.

## Resolver problemas

| Qué ocurre | Qué puede hacer |
| --- | --- |
| La demo no carga | Compruebe que el servidor tenga acceso a GitHub y pulse **Reintentar**. Si falla la vista 3D, compruebe la compatibilidad del navegador con WebGL 2. |
| El botón de subida está desactivado | Revise los límites que muestra el formulario, la declaración de uso y, para NIfTI, el tipo de estudio. |
| El procesamiento **Falló** | Lea el mensaje. Si falta el segmentador, [configure el servidor](instalacion.es.md#elegir-la-edición) y pulse **Intentar de nuevo**. |
| Aparece **No se creó** o **Detenido por una comprobación** | Consulte **Por qué** y **Qué hacer ahora** cuando aparezcan. Revise si la exportación original está completa. |
| Aparece **Nada que modelar** | Consulte el informe y, si está disponible, la pestaña **Imágenes**. El estado describe un límite de la reconstrucción. |
| El visor indica **Corte en pausa** | Mueva el deslizador hasta una imagen cubierta por la serie. El visor suspende el corte en los huecos o fuera de la serie. |
