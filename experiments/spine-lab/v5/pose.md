# V5 · Verificación de traslaciones entre series

```sh
.venv/bin/python experiments/spine-lab/v5/pose.py BASE AXIAL_FIT OUT
.venv/bin/python -m pytest -o addopts='' -q experiments/spine-lab/v5/test_pose.py
```

Las carpetas de entrada siguen el contrato de [V4](../v4/crossings.md). El programa comprueba los hashes de la referencia y la segmentación compartidas. Lee los dos manifiestos de registro y limita la carga de imágenes a `source`, `t1`, `cross` y `fitN` aceptadas. Conserva intactas las entradas. Las imágenes `axN` y STIR quedan reservadas para auditorías posteriores.

## Protocolo

1. La referencia sagital T2 se compara con la coronal T2. La sagital T1 se compara con cada axial T1. Se presupone que la preparación anterior verificó esas secuencias. Cada pareja utiliza las intersecciones físicas y filtros de V4. La [especificación DICOM](https://dicom.nema.org/medical/dicom/current/output/chtml/part03/sect_C.7.6.2.html) describe la orientación y los centros de píxel. El trabajo de [Kim y colaboradores](https://pubmed.ncbi.nlm.nih.gov/19744911/) sobre RM fetal inspiró la comparación de perfiles. Los umbrales siguientes son experimentales.
2. Solo los planos sagitales pares, contando desde cero, determinan la propuesta. Se ensayan las 27 combinaciones de −1, 0 y 1 mm por eje y se exploran los dos mejores entornos a pasos de 0,5 mm. El radio máximo es 2 mm. Cada ronda conserva la posición original y compara las mismas líneas y abscisas válidas en todos los candidatos. Se maximiza la mediana de las diferencias pareadas de correlación del detalle. En empate se prefiere la traslación menor.
3. Se congela un único vector. Se comprueba en planos sagitales impares. Se exigen al menos ocho líneas y dos planos por serie, ganancia mediana de 0,01 o más, mejora en al menos el 60 % de las líneas y correlación mediana positiva y superior a la inicial. Tanto el ajuste fino como la verificación deben cumplirlo.
4. Como control adicional se comparan la coronal y las axiales de ajuste usando la magnitud del gradiente del perfil suavizado para tolerar inversión de contraste. El volumen absoluto definido por las tres normales unitarias debe alcanzar 0,35. La mayoría estricta de las series evaluables debe apoyar la propuesta con umbral de ganancia 0,005. Una pérdida de 0,005 o más en cualquiera la veta. Sin tercera vista suficiente se conserva la posición previa.

## Lectura de pose.json

Cada fila de `series` registra la elegibilidad previa y las evidencias de las tres fases. `matrix` transforma coordenadas físicas LPS de la referencia en coordenadas LPS de la imagen, en mm. Mover la imagen por `shift_base_mm = q` en la referencia da `candidate_matrix = matrix @ Translation(-q)`. La rotación previa afecta al término de traslación. Solo `recommended = true` permite considerar la alternativa. El archivo y su SHA son privados. El programa jamás aplica cambios ni rehabilita series rechazadas.

Las recomendaciones son individuales. La tercera serie mantiene su pose anterior en cada comparación. La aplicación conjunta de varias propuestas requeriría otra comprobación. Los cortes de la imagen móvil se reutilizan entre fases y el registro previo puede haber visto todos los cortes. Las métricas indican coherencia interna. El grosor de los cortes, el movimiento local y las diferencias de contraste limitan la interpretación anatómica.

## Pruebas sintéticas

El ensayo con ruido gaussiano de desviación 0,2 y semilla 37 usa ocho desplazamientos en cada una de dos orientaciones oblicuas. Con un solo entorno de refinamiento, la coronal confundió el vector (−1,5, 0,5, 0,5) con (−0,5, 0, 1) mm pese a mejorar ambas verificaciones. Explorar dos entornos corrigió ese fallo. Los 12 desplazamientos no nulos sobre la cuadrícula se recuperaron exactamente, los dos casos sin movimiento conservaron su posición y los dos casos entre pasos quedaron con error inferior a 0,45 mm. Es un ensayo de regresión sobre un campo analítico utilizado para desarrollar el método. La precisión en una persona sigue sin determinarse.
