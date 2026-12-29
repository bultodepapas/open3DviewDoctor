# Instalación en un servidor Linux o una VM de Proxmox

[Inicio](../README.md) · [Manual de uso](manual.es.md) · [Arquitectura del despliegue y versiones](guide/self-hosting.md)

La biblioteca pertenece a una instalación de **una sola cuenta**. Mantenga el servicio en un equipo de confianza, con disco y copias cifrados. El servidor escucha en el puerto local 8080. Para entrar desde otro equipo use el [túnel SSH](#entrar-desde-otro-equipo).

## Preparar el equipo

Si ya tiene Linux y Docker, vaya a [Elegir la edición](#elegir-la-edición).

**En Proxmox VE**, cree una máquina virtual con **Create VM**. Seleccione una ISO de Debian 13, un disco local con espacio para la biblioteca y una interfaz conectada al puente de su red privada. Instale el sistema base y el servidor SSH. Active **Start at boot** si quiere que la VM arranque con el nodo. Ejecute los comandos dentro de la VM. El hipervisor y los demás contenedores quedan independientes. Consulte el [manual de Proxmox VE](https://pve.proxmox.com/pve-docs/pve-admin-guide.pdf) para configurar almacenamiento, copias y dispositivos PCI.

Estos son **puntos de partida para dimensionar**, sin garantía de que un volumen concreto quepa en memoria.

| Uso | CPU virtual | RAM | Disco inicial |
| --- | ---: | ---: | ---: |
| Visor y ejemplo sintético | 2 | 4 GiB | 24 GiB |
| TC, RM y Blender | 8 | 24 GiB | 100 GiB más biblioteca y copias |

Para las ediciones completas use x86-64, con las instrucciones de CPU disponibles en el servidor. En una VM dedicada, el tipo de CPU `host` facilita que el invitado las vea. Los trabajos van en cola. Los originales, cada procesamiento, los archivos para Blender y las vistas ocupan espacio adicional. Deje margen para descomprimir los ZIP. La aplicación reserva 5 GiB al aceptar archivos y repetir procesamientos.

### Docker en Debian 13

En un Debian 13 limpio, con un usuario que pueda ejecutar `sudo`, instale desde el [repositorio oficial de Docker](https://docs.docker.com/engine/install/debian/). Si ya usa Docker, revise antes su instalación. Para [Ubuntu](https://docs.docker.com/engine/install/ubuntu/) u otra distribución siga la guía correspondiente.

```sh
sudo apt-get update
sudo apt-get install -y git curl ca-certificates
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian trixie stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker version
sudo docker compose version
```

Use Docker Engine 28 o posterior con una versión actual de Compose que admita `up -d --wait`. [Docker documenta una limitación de los puertos locales en versiones anteriores a la 28](https://docs.docker.com/engine/network/port-publishing/). Los ejemplos usan `sudo docker`. Si ya tiene acceso al motor, omita `sudo`.

## Elegir la edición

Use una de estas dos vías en un directorio nuevo. Conserve el nombre del directorio del proyecto para que Compose encuentre la misma biblioteca.

**Con el paquete de instalación**, copie el archivo al servidor y descomprímalo allí. Incluye el código y las guías. Los programas y los pesos se descargan al construir la imagen.

```sh
tar -xzf open3DviewDoctor-compose.tar.gz
cd open3DviewDoctor
```

**Con Git**, descargue el repositorio.

```sh
git clone https://github.com/bultodepapas/open3DviewDoctor.git
cd open3DviewDoctor
```

| Edición | Qué permite | Preparación antes del arranque |
| --- | --- | --- |
| Visor | Demo GOLD, biblioteca, visor y flujo completo con el objeto sintético. Sin segmentación automática ni Blender. | Pase al [arranque](#arrancar-y-verificar). |
| CPU | Añade segmentación local de TC y RM compatibles y Blender. Puede tardar bastante según el estudio. | `cp -i deploy/cpu.yaml compose.override.yaml` |
| NVIDIA | Mismas herramientas con acceso a una GPU. | [Prepare la GPU](#gpu-nvidia) y ejecute `cp -i deploy/gpu.yaml compose.override.yaml`. |

Compose lee automáticamente `compose.override.yaml`. Si ya personalizó ese archivo, integre las opciones bajo `services.app` y conserve sus ajustes. Al pasar de NVIDIA a CPU quite también la reserva `deploy.resources.reservations.devices`. Para volver al visor guarde el archivo con otro nombre. **Reconstruya con `--build` después de cada cambio de edición.** La biblioteca se conserva si mantiene el mismo proyecto.

### GPU NVIDIA

Este paso solo corresponde a la edición NVIDIA. En Proxmox asigne una GPU dedicada a la VM mediante PCI passthrough antes de instalar el controlador en el invitado. Confirme que la tarjeta se puede dedicar a esa VM. Si ya la comparte con otros servicios, use CPU mientras decide cómo distribuirla.

1. Compruebe que `nvidia-smi` funciona dentro del servidor Linux y que su controlador y tarjeta admiten la compilación CUDA 13.2.
2. Instale y configure [NVIDIA Container Toolkit para Docker](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) en ese mismo sistema. Planifique el reinicio del motor si tiene otros servicios.
3. Aplique [el archivo NVIDIA](../deploy/gpu.yaml) y arranque la aplicación. Verifique el acceso real desde el entorno de segmentación con el comando siguiente.

```sh
sudo docker compose exec app /opt/seg/bin/python -c 'import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))'
```

## Arrancar y verificar

```sh
sudo docker compose config --quiet
sudo docker compose up -d --build --wait
sudo docker compose ps
sudo docker compose logs --tail 20 app
```

La primera construcción requiere Internet. Las ediciones completas descargan varios gigabytes de programas y pesos. Las siguientes reutilizan las capas guardadas si siguen vigentes. Elija una contraseña de al menos 10 caracteres con el último código de la línea `first start`. El código cambia si reinicia antes de terminar el alta. No publique los registros.

- **En el mismo equipo**, abra [http://127.0.0.1:8080](http://127.0.0.1:8080). El aviso de escucha de la app corresponde a la red interna del contenedor. Confirme que `sudo docker compose port app 8080` devuelve `127.0.0.1:8080`.
- **Para probar sin estudios**, siga [Crear un examen de prueba](manual.es.md#crear-un-examen-de-prueba). Abra el modelo y descargue el GLB o el informe. La demo GOLD requiere Internet la primera vez. El objeto de prueba funciona sin red.
- **En CPU o NVIDIA**, confirme en **Ajustes** → **Qué puede hacer esta instalación** que tanto segmentación como Blender estén disponibles. Ejecute `sudo docker compose exec app python deploy/check_models.py` para revisar las tres tareas. El ejemplo sintético usa sus propios contornos y por sí solo no prueba la segmentación.

### Entrar desde otro equipo

En el ordenador donde usará el navegador, sustituya `usuario@servidor` por su usuario y el nombre o IP de la VM. Mantenga la terminal abierta.

```sh
ssh -N -L 127.0.0.1:8088:127.0.0.1:8080 usuario@servidor
```

Abra [http://127.0.0.1:8088](http://127.0.0.1:8088). Para cerrar el túnel pulse Ctrl+C. No hace falta publicar el puerto 8080 en la red. Para usar un nombre privado con TLS, consulte la [configuración del proxy](guide/self-hosting.md#private-https).

## Operación

| Tarea | Comando desde el directorio del proyecto |
| --- | --- |
| Ver estado y puerto | `sudo docker compose ps` |
| Detener después de que terminen los trabajos | `sudo docker compose stop` |
| Volver a iniciar | `sudo docker compose up -d --wait` |
| Recuperar la contraseña | Detenga el servicio, ejecute `sudo docker compose run --rm --no-deps app --set-password` y vuelva a iniciarlo. Se cierran todas las sesiones. |
| Cambiar el puerto local | Añada `TRASLUZ_PORT=8090` a un archivo `.env` local sin borrar otras opciones. Repita `up -d --wait` y ajuste el destino del túnel. |

El servicio se reinicia con Docker salvo que se haya detenido manualmente. Si se interrumpe un trabajo, vuelva a procesarlo desde la biblioteca. Antes de actualizar espere a que terminen los trabajos y haga una copia. Guarde el paquete anterior o la revisión de Git que devuelve `git rev-parse HEAD`. Guarde también `.env` y `compose.override.yaml` en un lugar privado si los usa.

Si instaló desde el paquete, detenga el servicio y conserve el directorio anterior con otro nombre. Extraiga la nueva versión con el nombre original, restaure su configuración local y entre en ese directorio. Omita la línea `git pull` y continúe con `build`. Si usó Git, ejecute el bloque completo.

```sh
git pull --ff-only
sudo docker compose build --pull
sudo docker compose up -d --wait
sudo docker compose ps
```

Vuelva a comprobar que puede abrir un resultado anterior. Si necesita retroceder, use el código de la revisión guardada y restaure la copia en un proyecto nuevo. No conecte dos servicios a la misma biblioteca.

## Copias de seguridad

El volumen `library` incluye originales, resultados, cuentas, notas, ajustes y posibles credenciales. **Evite `docker compose down -v` y las limpiezas de volúmenes.** Una copia comprimida contiene datos sensibles y carece de cifrado propio. Guárdela en una ubicación privada cifrada, fuera del repositorio, y mantenga una copia en otro disco.

Con la cola vacía, ejecute lo siguiente. Reemplace `$HOME/copias-privadas` si el directorio personal no está cifrado. Si falla algún comando, descarte la copia parcial y vuelva a iniciar el servicio con `sudo docker compose up -d --wait`.

```sh
umask 077
mkdir -p "$HOME/copias-privadas"
copia="$HOME/copias-privadas/trasluz-$(date +%Y%m%d-%H%M%S).tar.gz"
sudo docker compose stop &&
sudo docker compose run --rm --no-deps -T --entrypoint tar app -C /var/lib/trasluz -czf - library > "$copia" &&
tar -tzf "$copia" > /dev/null &&
sudo docker compose up -d --wait
```

**Restauración de prueba.** Use un servidor limpio o el código en otro directorio con un nombre de proyecto nuevo y un puerto libre. Recupere la misma versión del código y la configuración. Use solo una copia propia de confianza. En este ejemplo `recuperacion` debe ser un proyecto nuevo. Sustituya la ruta de la copia y ejecute los comandos desde ese directorio.

```sh
copia="$HOME/copias-privadas/ARCHIVO.tar.gz"
sudo docker compose -p recuperacion build &&
sudo docker compose -p recuperacion run --rm --no-deps -T --entrypoint tar app -C /var/lib/trasluz -xzf - < "$copia" &&
sudo docker compose -p recuperacion run --rm --no-deps app --set-password &&
sudo env TRASLUZ_PORT=8089 docker compose -p recuperacion up -d --wait
```

El comando `--set-password` le pide una nueva contraseña para la copia restaurada e invalida sus sesiones antiguas. Entre por el puerto 8089, compruebe un resultado y una descarga, y detenga la prueba con `sudo docker compose -p recuperacion stop`.

## Si algo falla

- **Puerto ocupado**. Identifique qué proceso lo usa con `sudo ss -ltnp 'sport = :8080'` en el servidor. Cambie el puerto local o el del túnel según dónde esté el conflicto.
- **El servicio figura como unhealthy**. Consulte localmente `sudo docker compose logs --tail 50 app` y el espacio disponible con `df -h`. Mantenga el volumen administrado por Docker. Un directorio del host sin permisos para el usuario 10001 bloqueará el arranque.
- **Biblioteca vacía tras mover el proyecto**. Compruebe el nombre del proyecto y `sudo docker volume ls`. Vuelva al directorio original o use `-p` con el nombre anterior. Conserve todos los volúmenes hasta verificar el correcto.
- **Falla la descarga de pesos o Blender**. Revise conectividad y espacio. Repita la construcción con la misma edición. Mantenga la validación de las descargas y las estadísticas desactivadas.
- **La interfaz funciona pero no reconstruye una TC o RM**. Confirme que eligió CPU o NVIDIA, reconstruyó la imagen y pasó las comprobaciones anteriores. Consulte [los límites de entrada](guide/inputs.md) y el [manual](manual.es.md#resolver-problemas).
