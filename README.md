# open3DviewDoctor

Explore una reconstrucción 3D junto a los cortes que se usaron para crearla. Puede girar el modelo, aislar estructuras, comparar procesamientos y llevar una escena editable a Blender. La aplicación funciona en su propio servidor y tiene interfaz en español e inglés.

**[Instalación en Linux y Proxmox](docs/instalacion.es.md)** · **[Manual de uso](docs/manual.es.md)** · [Self-hosting in English](docs/guide/self-hosting.md) · [Guías técnicas](docs/guide/index.md)

<p align="center">
  <img src="docs/images/gold-03-oblicua.png" width="32%" alt="Vista oblicua de la reconstrucción GOLD 03">
  <img src="docs/images/gold-03-detalle.png" width="32%" alt="Detalle ampliado de las superficies y los discos en color turquesa">
  <img src="docs/images/gold-03-dorsal.png" width="32%" alt="La misma reconstrucción tras girar la cámara">
</p>

*Tres vistas de [GOLD 03](docs/guide/library.md#public-gold-demo), capturadas en el visor de la demo pública. GOLD identifica una edición experimental. Los colores distinguen estructuras.*

## Instalar con Docker Compose

Use Docker Engine 28 o posterior y el complemento Compose en Linux o dentro de una **VM de Proxmox**. Si tiene el [paquete de instalación](docs/instalacion.es.md#elegir-la-edición), descomprímalo y entre en `open3DviewDoctor`. Si usa Git, descargue el proyecto con estos comandos.

```sh
git clone https://github.com/bultodepapas/open3DviewDoctor.git
cd open3DviewDoctor
```

Desde el directorio del proyecto, con acceso a Docker, ejecute

```sh
docker compose up -d --build --wait
docker compose logs --tail 20 app
```

Abra [127.0.0.1:8080](http://127.0.0.1:8080) en ese equipo. Si está en otro, ejecute `ssh -N -L 127.0.0.1:8088:127.0.0.1:8080 usuario@servidor` desde su ordenador y abra [127.0.0.1:8088](http://127.0.0.1:8088). Use el último código de un solo uso de la terminal y elija una contraseña. Mantenga los registros en privado.

**La instalación inicial es ligera.** Incluye el visor, la biblioteca y el ejemplo sintético. Para reconstruir sus propias TC o RM, elija una de las otras dos opciones. Puede hacerlo antes del primer arranque o después, conservando el volumen de datos.

| Quiero… | Configuración |
| --- | --- |
| Explorar GOLD y procesar un objeto de prueba | Use los comandos anteriores. No necesita GPU, pesos ni claves. |
| Reconstruir TC y RM con CPU y exportar a Blender | En Linux x86-64, ejecute `cp -i deploy/cpu.yaml compose.override.yaml` y repita `docker compose up -d --build --wait`. |
| Usar una GPU NVIDIA para la reconstrucción | Prepare [el controlador y el runtime](docs/instalacion.es.md#gpu-nvidia), ejecute `cp -i deploy/gpu.yaml compose.override.yaml` y repita `docker compose up -d --build --wait`. |

Las dos opciones completas descargan Blender y modelos de segmentación durante la construcción. Si ya tiene un archivo de configuración local, [integre los cambios sin sobrescribirlo](docs/instalacion.es.md#elegir-la-edición). Consulte la guía antes de [actualizar o restaurar una copia](docs/instalacion.es.md#copias-de-seguridad).

## Primer recorrido

1. Elija **Quiero ver mis propios exámenes** o **Soy profesional de la salud**. Ambos modos comparten una misma biblioteca y una sola contraseña.
2. Pulse **Explorar en 3D** en la tarjeta de la demo. El servidor descarga y verifica la muestra de GitHub al abrirla por primera vez. Pruebe **Cortes de RM** y **Recortar en el plano**.
3. Para probar el procesamiento sin conexión, abra **Añadir un examen** y pulse **Añadir un objeto de prueba**. Cuando esté listo, revise el [informe de fidelidad y los archivos](docs/manual.es.md#leer-el-informe).

[![Visor en español con la reconstrucción y un corte de la demo pública GOLD 03](docs/images/gold-03-visor.png)](docs/manual.es.md#explorar-la-demo-pública-gold)

Para [importar DICOM o NIfTI](docs/manual.es.md#importar-imágenes), compruebe primero las capacidades de la instalación en **Ajustes**. El resultado depende del tipo de imagen y de las comprobaciones de cada estructura. Una [radiografía compatible](docs/guide/inputs.md) solo permite una referencia plana.

## Try it locally

For development on Linux or macOS with Python 3.12, run from a source checkout. The temporary directory is for a disposable demo. For persistent storage see [self-hosting](docs/guide/self-hosting.md).

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/trasluz app --data "$(mktemp -d)"
```

Open [localhost](http://127.0.0.1:8080), use the one-time code and set a password. Choose **Explore in 3D** for the public demo or **Add a test object** for the offline workflow.

[Capabilities](docs/status.md) · [Modelling recipes](docs/guide/model.md) · [Blender](docs/guide/blender.md) · [Agent tools](docs/guide/agents.md) · [Contributing](AGENTS.md) · [References](docs/README.md) · [Licences](NOTICE)

## Privacidad y límites

La aplicación no anonimiza los archivos. Use solo estudios propios, material público autorizado u objetos sintéticos. Mantenga la biblioteca, las copias, las exportaciones y las credenciales fuera de Git. El chat es opcional y puede transmitir datos al proveedor que configure. Lea las [reglas de privacidad](docs/guide/contributing.md).

> **open3DviewDoctor es un software educativo y de investigación. No es un dispositivo médico, no ha sido autorizado, aprobado ni certificado por el INVIMA, la FDA ni ninguna otra autoridad, y no cuenta con marcado CE. No lo use para diagnóstico, tratamiento, planeación quirúrgica ni decisiones clínicas. El modelo 3D es una reconstrucción aproximada generada por computador. Puede estar incompleto o ser incorrecto, no busca enfermedades, y que no se vea un problema no significa que no exista. Las imágenes originales y el informe de su médico siempre tienen prioridad.**
