"""Private, offline reading guide to all paired outcomes, including regressions."""

from html import escape
from statistics import fmean


def average(values):
    usable = [v for v in values if v is not None]
    return fmean(usable) if usable else None


def score(x):
    return "—" if x is None else f"{100 * x:+.3f}".replace(".", ",")


def direction(whole, local):
    if whole is None or local is None:
        return "Faltan pares para contrastar las dos métricas."
    if whole * local < 0:
        return "Los dos criterios cambian en sentidos opuestos."
    if min(whole, local) > 0:
        return "Ambos criterios favorecen el ajuste nuevo en promedio."
    if max(whole, local) < 0:
        return "Ambos criterios favorecen la versión anterior en promedio."
    return "Al menos uno de los promedios queda sin cambio."


def row(cells):
    return "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in cells) + "</tr>"


def table(title, columns, rows):
    return (
        f"<h2>{escape(title)}</h2><div><table><thead><tr>"
        + "".join(f"<th>{escape(c)}</th>" for c in columns)
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def report(audit, frozen, names, titles):
    keys = list(frozen["decisions"])
    series = audit["series"]
    pieces = []
    conditional = frozen.get("method") in ("rank", "rank-short")
    long_profiles = frozen.get("method") in ("extend", "revisit", "mixed")
    weak = frozen.get("method") in ("stable", "short")
    joint = frozen.get("method") == "unanimous"
    patch = frozen.get("method") == "patch"
    margin = frozen.get("method") == "margin"
    consensus = frozen.get("method") == "consensus"
    hybrid = frozen.get("method") == "hybrid"
    fusion = frozen.get("method") == "fusion" or hybrid or consensus
    cross = frozen.get("method") == "cross"
    twin = frozen.get("method") == "twin"
    companion = frozen.get("method") == "companion"
    if (
        conditional
        or long_profiles
        or weak
        or joint
        or patch
        or margin
        or companion
        or twin
        or cross
        or fusion
    ):
        held = [v["parts"] for v in series.values() if v["role"] == "audit"]
        whole, local = (
            average([average([x[key]["delta"] for x in parts.values()]) for parts in held])
            for key in ("contour", "crossings")
        )
        pieces.append(
            "<h2>Balance frente a la versión anterior</h2><p><b>"
            + direction(whole, local)
            + "</b> En las series fuera del ajuste, el cambio medio del contorno completo "
            f"fue {score(whole)} y el de los cruces desplazados fue {score(local)}. "
            "Estos indicadores describen coincidencia con el contraste de la imagen. "
            "Las diferencias pequeñas pueden ser sensibles al muestreo.</p>"
        )
    if "method" in frozen:
        method = "con controles desplazados" if conditional else escape(frozen["method"])
        if long_profiles:
            method = "de perfiles largos y bordes dobles"
        if weak:
            method = "de contraste débil en dos escalas"
        if joint:
            method = "de intervalos comunes y contraste débil"
        if patch:
            method = "de ajuste local en dos escalas"
        if margin:
            method = "de lectura de márgenes en la señal original"
        if fusion:
            method = "de fusión de perfiles y superficies curvas"
        if cross:
            method = "de interpolación local entre cortes y series"
        if twin:
            method = "de contraste entre una transición y dos transiciones opuestas"
        if companion:
            method = "de anchura variable y detección de bordes en competencia"
        pieces.append(
            "<p><b>Comparación con la versión anterior</b> · Método "
            + method
            + ". La selección se hizo con formas sintéticas. Se conservan los puntos "
            "sin acuerdo y se limita el movimiento total desde la malla de origen. "
            "La versión anterior ya había pasado por estas series de revisión. "
            "La comparación es retrospectiva y no es una prueba independiente.</p>"
        )
    if fusion:
        pieces.append(
            "<h2>Cómo revisar las versiones 15 y 16</h2>"
            "<p>Usa <b>Comparar 15 y 16</b> y <b>Leer margen</b> para contrastar las dos "
            "superficies con los cortes adquiridos. <b>Cruzar series</b> busca el mismo punto "
            "en los otros planos. <b>Revisar veto</b> recorre lecturas que compiten.</p>"
            "<p>En cada punto con apoyo directo estimamos una superficie curva con las "
            "lecturas vecinas, excluyendo el propio punto. Cuando hay cortes que lo permiten, "
            "dos modelos estiman la transición entre planos. Sus discrepancias pueden limitar "
            "el ajuste. En pliegues bruscos las pruebas sintéticas muestran más errores "
            "de los previstos por el modelo.</p>"
            "<p><b>Apoyo del ajuste</b> muestra las propuestas previas al control geométrico. "
            "El mapa de cambios muestra el movimiento final. La reconstrucción en grises "
            "se consulta aparte. Solo las imágenes originales aportan evidencia al ajuste.</p>"
        )
        if consensus:
            pieces[-1] = pieces[-1].replace("15 y 16", "15 y 18")
            pieces.append(
                "<p>En la versión 18, cada punto sin una propuesta geométrica sólida "
                "puede conservar hasta un dieciseisavo de la propuesta de la versión 15 si "
                "los perfiles originales la respaldan. El desacuerdo entre predicciones "
                "reduce esta fracción o la anula. Se conservan las restricciones por "
                "contacto, bordes en competencia y continuidad de la superficie.</p>"
                "<p>La vista de grises compara los métodos 15 y 16. La "
                "<a href='../probe-16/ocultos.html'>prueba local de cortes ocultos</a> "
                "evalúa esa predicción de grises por separado.</p>"
            )
        if hybrid:
            pieces[-1] = pieces[-1].replace("15 y 16", "15 y 17")
            pieces.append(
                "<p>En la versión 17, si ningún punto de una zona conectada admite "
                "el ajuste de superficie, se vuelve a la lectura de perfiles de la versión 15. "
                "Solo se permite hasta la mitad de su propuesta, con los mismos vetos por "
                "bordes en competencia. Una superficie estimable que contradiga la lectura "
                "local impide usar esa alternativa en toda la zona. La vista de grises "
                "compara los métodos de las versiones 15 y 16.</p>"
            )
    if cross:
        pieces.append(
            "<h2>Cómo revisar las versiones 14 y 15</h2>"
            "<p>Alterna las versiones con <b>Comparar 14 y 15</b>. "
            "<b>Leer margen</b> recorre los cambios sobre los cortes adquiridos. "
            "La línea violeta es perpendicular al trazo. <b>Cruzar series</b> proyecta el "
            "mismo punto en los demás cortes que lo cubren. <b>Revisar veto</b> muestra "
            "ejemplos de puntos conservados ante transiciones que compiten.</p>"
            "<p><b>Apoyo entre cortes</b> muestra qué información estuvo disponible. "
            "La predicción local omite la lectura central de una serie y usa las "
            "posiciones de los bordes vecinos e intersectantes con sus incertidumbres. "
            "El registro y el espesor pueden ocultar un cambio rápido entre planos. "
            "Las simulaciones muestran que el modelo subestima la incertidumbre en "
            "pliegues abruptos. El color no indica probabilidad de acierto.</p>"
            "<p>La estimación solo puede limitar un desplazamiento que ya cuente con "
            "evidencia directa. La imagen de gris interpolada es una visualización "
            "independiente. El ajuste y la auditoría de la malla usan las imágenes originales. "
            "El mapa de cambios presenta el resultado de los controles geométricos.</p>"
        )
    if twin:
        pieces.append(
            "<h2>Cómo revisar las versiones 13 y 14</h2>"
            "<p>Pulsa <b>Leer margen</b> para ampliar un cambio y <b>Comparar 13 y 14</b> "
            "para alternar las superficies y los contornos. La línea violeta cruza el nuevo "
            "trazo en perpendicular. La curva muestra la mediana de cinco perfiles de gris "
            "paralelos con una escala local. El ajuste numérico usa los píxeles originales.</p>"
            "<p>En las series de ajuste, <b>Revisar veto</b> da prioridad a los puntos donde "
            "dos series respaldan el mismo orden de transiciones opuestas. Sus miniaturas "
            "llevan la marca <b>Par</b>. La cruz señala la proyección del vértice conservado. "
            "La selección muestra ejemplos y no estima la frecuencia de estos casos. "
            "<b>Cruzar series</b> conserva el punto registrado en los cortes disponibles que "
            "lo cubren. El espesor de corte y el registro afectan a la comparación.</p>"
            "<p>En <b>Bordes en competencia</b>, el naranja incluye los vetos por el entorno. "
            "El verde indica permiso previo a las comprobaciones geométricas. "
            "El color interpolado no indica una probabilidad.</p>"
            "<h2>Qué cambia en el cálculo</h2>"
            "<p>Una transición difusa puede parecerse a dos cambios de signo opuesto. "
            "La 14 compara ambos modelos sobre los mismos píxeles, ajusta el fondo, "
            "la amplitud y el desenfoque y considera el espesor de corte. Conserva la posición "
            "anterior si dos series favorecen suficientemente la alternativa doble. "
            "La dispersión de posiciones reduce el desplazamiento permitido. "
            "Los puntos vecinos influyen menos si difieren en orientación o desplazamiento.</p>"
            "<p>Las oscilaciones del contraste pueden bloquear bordes válidos. Dos transiciones "
            "cercanas también pueden quedar sin detectar. La prueba no distingue tejidos ni "
            "recupera capas que la adquisición no resolvió.</p>"
        )
    if companion:
        pieces.append(
            "<h2>Cómo revisar las versiones 12 y 13</h2>"
            "<p>Usa <b>Leer margen</b> para ampliar un cambio y <b>Comparar 12 y 13</b> "
            "para alternar las dos mallas y sus contornos. La curva muestra la mediana de "
            "cinco perfiles paralelos de señal dentro del corte, con escala local. "
            "La línea violeta es perpendicular al contorno de la 13. La navegación "
            "ordena los puntos por separación de los trazos, sin valorar su exactitud.</p>"
            "<p>Pulsa <b>Cruzar series</b> y elige un punto en la RM. Las miniaturas "
            "sitúan la cruz en la proyección de la misma posición registrada. Solo se incluyen "
            "cortes disponibles que contienen el punto dentro de su espesor. El registro y el "
            "volumen parcial pueden desplazar el contraste. Cada trazo se calcula sobre "
            "el plano propio de cada corte. Las series de revisión quedan fuera del ajuste.</p>"
            "<p>En las series de ajuste, <b>Revisar veto</b> recorre ejemplos de vértices "
            "conservados ante una segunda transición. En el mapa <b>Bordes en competencia</b>, "
            "el naranja incluye también los puntos rodeados por bordes ambiguos. "
            "El verde indica permiso previo a los controles geométricos. "
            "Los colores se interpolan y no expresan probabilidades.</p>"
            "<h2>Qué cambia en el cálculo</h2>"
            "<p>La 13 vuelve a leer la señal a partir de la posición de la 12. "
            "Separa el fondo y el primer borde, y comprueba si una transición opuesta "
            "explica la señal residual. Estima conjuntamente posición y desenfoque, "
            "reduce el peso de los píxeles con residuos grandes y atenúa la corrección "
            "cuando las estimaciones discrepan. Dos cambios muy cercanos pueden parecer "
            "una sola transición, incluso en varias series. En las simulaciones más "
            "difíciles persistieron errores. La coincidencia de contraste por sí sola "
            "no permite identificar una capa anatómica.</p>"
        )
    if margin:
        pieces.append(
            "<h2>Cómo revisar las versiones 11 y 12</h2>"
            "<p>Pulsa <b>Leer margen</b> en una serie con cambios. La guía corta el trazo "
            "de la 12 en perpendicular. La curva combina cinco líneas de señal de ese plano. "
            "Las marcas señalan los cruces de la línea central con los contornos. "
            "Alterna las versiones o mantén pulsado el espaciador para ocultar las guías. "
            "Se recorren primero los cambios de mayor separación, sin valorar su calidad.</p>"
            "<p>La 12 vuelve a los píxeles originales. Ajusta una transición de gris sobre "
            "un fondo inclinado. Comprueba el contraste fuera de la ventana de ajuste y "
            "prueba dos perfiles de sensibilidad del corte, rectangular y gaussiano. Son "
            "aproximaciones del proceso de adquisición. Se exigen al menos dos series, "
            "apoyo de puntos vecinos y una dispersión limitada. Una transición doble "
            "cercana puede bloquear el cambio. El promedio puede discrepar de una serie "
            "individual. La corrección disminuye cuando aumenta la dispersión.</p>"
            "<p>En <b>Lectura del margen</b> el verde indica permiso previo a los controles "
            "geométricos. El naranja señala un posible borde doble, incluso en el entorno. "
            "El violeta muestra señal parcial y el gris incluye las zonas protegidas. "
            "Consulta <b>Mapa de cambios 3D</b> para ver el movimiento final. "
            "Estos colores describen las decisiones del algoritmo.</p>"
        )
    if patch:
        pieces.append(
            "<h2>Cómo comparar las versiones 10 y 11</h2>"
            "<p>En el visor selecciona una serie, pulsa <b>Ver cambio</b> y después "
            "<b>Comparar 10 y 11</b>. Se alternan la superficie y el trazo sin mover "
            "el corte. El orden de navegación depende de la separación de los trazos. "
            "Una diferencia grande no garantiza que el ajuste sea mejor.</p>"
            "<p>La 11 toma los votos del ajuste anterior. Para predecir una posición "
            "a partir de los vecinos, el algoritmo excluye la contribución directa "
            "del punto evaluado. Calcula dos promedios sobre la superficie y atenúa "
            "la corrección cuando discrepan o la señal es dispersa. Los vecinos "
            "pueden compartir píxeles y errores.</p>"
            "<p>En <b>Decisión local</b>, el verde permite avanzar hacia las posiciones "
            "que respaldan los votos de ese punto. El violeta permite retirar parte "
            "de un cambio débil de la 10 en dirección a la 08. Ese retorno puede "
            "empeorar la coincidencia con un voto individual. El naranja conserva "
            "la posición de la 10. <b>Mapa de cambios 3D</b> muestra cuánto cambió "
            "la malla tras verificar los límites de movimiento y la geometría.</p>"
        )
    if joint:
        pieces.append(
            "<h2>Cómo revisar la versión 10 frente a la 08</h2>"
            "<p>Selecciona una serie y pulsa <b>Ver cambio</b> para ampliar el lugar "
            "donde más se separan los trazos comparables. Pulsa <b>Otro cambio</b> "
            "para recorrer los demás cortes. El orden sirve para navegar. Una separación "
            "mayor no indica una mejora. Usa <b>Solo RM</b> para ocultar las líneas.</p>"
            "<p>La versión 10 parte de la 08. En los puntos que la 08 admitió, cada "
            "serie con voto permite avanzar solo hasta su propia estimación del borde. "
            "El cálculo busca la parte común de estos intervalos. Si los votos apuntan "
            "en sentidos opuestos, el punto queda fijo. La regularización reparte el "
            "movimiento sobre la malla sin sobrepasar esos límites, salvo redondeo de exportación.</p>"
            "<p>Para los demás puntos se recupera la propuesta de contraste débil de "
            "la 09. Se exige una misma pareja de series, signo coherente en cada una, "
            "estabilidad al variar el suavizado y apoyo en al menos el 8 % del área "
            "de la pieza. Este filtro puede descartar bordes verdaderos pequeños.</p>"
            "<p><b>Acuerdo entre series</b> indica el permiso de ajuste. "
            "<b>Mapa de cambios 3D</b> muestra el movimiento final. Todas las series "
            "pueden coincidir en un borde equivocado. Se verificaron las áreas "
            "orientadas a lo largo de la interpolación y los contactos en sus extremos.</p>"
        )
    if weak:
        pieces.append(
            "<h2>Cómo revisar la versión 09 frente a la 08</h2>"
            "<p>En el visor, selecciona una serie y pulsa <b>Ver cambio</b>. "
            "El visor recorre los cortes con trazos comparables según la separación "
            "de los contornos, empezando por la mayor. Es un atajo para inspección. "
            "Puedes ocultar ambos trazos con <b>Solo RM</b> o revisar los valores "
            "de la imagen de pantalla con <b>Perfil de gris</b>.</p>"
            "<p>El cálculo utiliza los píxeles originales. Descuenta la tendencia "
            "local de brillo y ajusta un cambio de intensidad siguiendo la curvatura. "
            "Compara dos escalas de suavizado y exige que las mismas dos adquisiciones "
            "apoyen una zona continua. Cada una puede tener un contraste de signo "
            "distinto. Se mantienen fijos los contactos protegidos, las zonas admitidas "
            "por la 08 y los puntos donde esa versión detectó un borde doble.</p>"
            "<p><b>Dispersión del ajuste</b> combina la amplitud de las posiciones "
            "posibles, el desacuerdo entre series y la sensibilidad al suavizado. "
            "No equivale a una probabilidad de acierto. <b>Mapa de cambios 3D</b> "
            "muestra el movimiento efectivo. Se comprobaron las áreas orientadas "
            "a lo largo del recorrido lineal y los contactos en los extremos.</p>"
        )
    if long_profiles:
        pieces.append(
            "<p>La referencia anterior es la malla de la versión 06. El cálculo vuelve "
            "a muestrear la señal original. En cada perfil de 31 posiciones se elimina "
            "la tendencia lineal y se prueban uno y dos bordes. Si dos cambios de gris "
            "cercanos se repiten a través de una zona continua, se sigue la misma "
            "transición a lo largo de esa zona. Una pareja de cambios de gris no "
            "identifica por sí sola dos estructuras.</p>"
            "<p>Los contactos y los límites protegidos siguen fijos. Se reconsideraron "
            "puntos donde la versión anterior se había abstenido. Cada ajuste exige "
            "acuerdo entre dos adquisiciones, apoyo local y contraste frente a perfiles "
            "de control desplazados. Se comprobó el área orientada de cada cara durante "
            "todo el recorrido lineal y los contactos en los extremos.</p>"
            "<p>En el visor, <b>Bordes dobles</b> muestra dónde se detectaron dos "
            "transiciones. <b>Mapa de cambios 3D</b> representa el desplazamiento efectivo "
            "de los vértices. Los colores no indican certeza anatómica.</p>"
        )
        if frozen["method"] == "mixed":
            pieces.append(
                "<p>Esta variante contrasta la estimación de ruido con las diferencias "
                "entre cuatro píxeles. Esto permite descontar parte de la variación "
                "gradual de brillo. La estimación todavía puede confundir textura y "
                "señal. Se conservan los errores previos en zonas sin evidencia nueva.</p>"
            )
    if conditional:
        pieces.append(
            "<p>Solo se consideraron vértices que la versión anterior permitía mover. "
            "Se comparó el acuerdo entre series con el obtenido al repetir la búsqueda "
            "a ambos lados de la superficie. El rosa identifica perfiles que no destacaron "
            "frente a los controles o quedaron en grupos de menos de seis vértices. "
            "Los controles pueden contener otros bordes reales. El color verde indica "
            "permiso para ajustar. Activa el mapa de cambios 3D para ver el movimiento "
            "efectivo sin ampliar la deformación.</p>"
            "<p>El cálculo usa las posiciones anteriores de los vecinos fijos y limita "
            "la influencia de cada serie. Se comprobó el área orientada de las caras "
            "durante todo el recorrido lineal y los contactos en los extremos. "
            "No se garantiza la ausencia de contactos en cada instante intermedio.</p>"
        )
    if frozen.get("method") in ("A", "A3") or conditional:
        pieces.append(
            "<p>Se evaluaron explicaciones alternativas para cada perfil de gris. El "
            "algoritmo pondera la señal constante, la deriva y una o dos transiciones. "
            "Si dos transiciones compiten y la posición es demasiado incierta, se abstiene. "
            "Para autorizar el ajuste hacen falta al menos dos adquisiciones concordantes. "
            "El color de las restricciones en el visor explica por qué se permite o se "
            "bloquea el movimiento. No indica probabilidad clínica.</p>"
        )
    if frozen.get("method") == "A3" or conditional:
        pieces.append(
            "<p>Se comparó la variación de gris a dos distancias. Cuando la estimación "
            "corta resultó mucho menor se aumentó el margen de ruido y se desactivó la "
            "búsqueda de bordes débiles con perfiles anchos. El ajuste también requiere "
            "que dos vértices vecinos respalden un desplazamiento similar. La máscara "
            "violeta indica cuándo falta ese apoyo. Las restricciones conservan la forma "
            "anterior en esas zonas, incluidos sus posibles errores.</p>"
        )
    for role, name in [("audit", "Revisión fuera del ajuste"), ("fit", "Ajuste")]:
        subset = {k: v["parts"] for k, v in series.items() if v["role"] == role}
        rows, contours, local = [], [], []
        for k, parts in subset.items():
            whole = [v["contour"]["delta"] for v in parts.values()]
            contrast = [v["crossings"]["delta"] for v in parts.values()]
            ok = [x for x in whole if x is not None]
            contours.append(average(whole))
            local.append(average(contrast))
            rows.append(
                row(
                    [
                        titles[k],
                        score(average(whole)),
                        sum(x > 0 for x in ok),
                        sum(x < 0 for x in ok),
                        sum(x == 0 for x in ok),
                        whole.count(None),
                        score(average(contrast)),
                        contrast.count(None),
                    ]
                )
            )
        pieces.append(
            table(
                name,
                [
                    "Serie",
                    "Contorno",
                    "Mejora",
                    "Retroceso",
                    "Empate",
                    "Sin evaluar",
                    "Cambio local",
                    "Sin evaluar local",
                ],
                rows,
            )
        )
        pieces.append(
            f"<p>Promedio por serie · Contorno completo <b>{score(average(contours))}</b>"
            f" · Cruces desplazados <b>{score(average(local))}</b><br>"
            f"{direction(average(contours), average(local))}</p>"
        )
    pieces.append(
        table(
            "Cambio del contorno completo por pieza",
            ["Pieza"] + [titles[key] for key in series],
            [
                row(
                    [names[k]] + [score(v["parts"][k]["contour"]["delta"]) for v in series.values()]
                )
                for k in keys
            ],
        )
    )
    pieces.append(
        table(
            "Cambio de los cruces desplazados por pieza",
            ["Pieza"] + [titles[key] for key in series],
            [
                row(
                    [names[k]]
                    + [score(v["parts"][k]["crossings"]["delta"]) for v in series.values()]
                )
                for k in keys
            ],
        )
    )
    pieces.append(
        table(
            "Comparación geométrica con GOLD 03",
            [
                "Pieza estimada",
                "Cobertura anterior" if "method" in frozen else "Cobertura inicial",
                "Cobertura ajustada",
                "Aviso de recorte",
                "Vértices permitidos",
                "Vértices modificados",
            ],
            [
                row(
                    [
                        names[k],
                        *[
                            f"{100 * audit[model]['parts'][k]['within_fraction']:.2f} %".replace(
                                ".", ","
                            )
                            for model in ("before", "model")
                        ],
                        "Sí" if audit["model"]["parts"][k]["partial_warning"] else "—",
                        frozen["decisions"][k]["edit"]["permitted_vertices"],
                        frozen["decisions"][k]["edit"]["changed_vertices"],
                    ]
                )
                for k in keys
            ],
        )
    )
    return (
        """<!doctype html>
<html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Revisión del ajuste · Spine Lab</title>
<style>
body{background:#0d141e;color:#edf3fa;font:16px/1.55 system-ui,sans-serif;
max-width:1150px;margin:40px auto;padding:0 5% 45px;font-variant-numeric:tabular-nums}
h1,h2{line-height:1.25;font-weight:550}h2{margin:2em 0 .7em;font-size:21px}
p{color:#c6d2df;max-width:82ch}b,a{color:#61dcc4}div{overflow-x:auto}
table{width:100%;font-size:14px;border-collapse:collapse;background:#15202d}
th,td{padding:10px 12px;text-align:right;border-bottom:1px solid #344456;white-space:nowrap}
th{font-weight:550;color:#b8d9ff}td:first-child,th:first-child{text-align:left}
</style><a href="review.html">← Explorar los cortes y las mallas</a>
<h1>¿Dónde cambió el ajuste a la imagen?</h1>
<p>Se compararon los mismos cortes antes y después. Los números con signo expresan el cambio
en puntos de contraste, multiplicando cada diferencia por 100. Un valor positivo indica que el
contorno coincide mejor con una transición de intensidad. Puede tratarse de otro borde.</p>
<p>El <b>contorno completo</b> compara la señal sobre la línea con la de líneas desplazadas.
Se exigen tres cortes comunes. Las columnas de mejora, retroceso y empate cuentan piezas.
El <b>cambio local</b> considera solo los cruces desplazados que se pueden emparejar y
contrasta el cambio central con los dos adyacentes. Requiere al menos dos cortes y cobertura
suficiente. Cada serie promedia sus piezas evaluables. El guion indica que faltan datos.</p>
<p>La comparación con las series de revisión se hizo después de fijar la malla. La segmentación
y el registro previos pueden compartir información. Este ensayo no establece exactitud anatómica
ni tiene uso diagnóstico.</p>"""
        + "".join(pieces)
        + """
<p>La cobertura es la proporción de superficie de ambas mallas que queda a menos de 1 mm de
la otra, ponderada por área. El umbral sirve solo para comparar dibujos. GOLD 03 es una
referencia experimental fija que puede contener errores. Las etiquetas y los niveles son
estimaciones previas. Los límites de recorte pueden generar cierres artificiales.</p>
<p>Los desplazamientos están limitados. Las interfaces protegidas y los perfiles sin acuerdo
se conservan tal como estaban. El informe detallado incluye los cortes excluidos y los
resultados por plano.</p>
<a href="audit.json">Datos de la comparación</a> · <a href="frozen.json">Controles geométricos</a>
</html>"""
    )
