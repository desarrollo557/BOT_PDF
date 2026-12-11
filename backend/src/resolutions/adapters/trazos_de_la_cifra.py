"""Los trazos de una cifra escrita a mano, cada uno por separado, enderezado y ampliado (2026-12-11).

El operador, ante las cédulas que ningún lector leía entera: «haz zoom
definitivamente en cada área, cada carácter, para poder obtenerlo». En el
renglón de la cédula, recortado justo donde va la cifra (``banda_del_dato``) y
sólo bajo el renglón impreso de encima (``zona_de_la_tinta``), se borran las
palabras impresas y la raya. La letra de 1947 va inclinada y sus cifras se
solapan en columnas: se prueba cada inclinación y se toma la que deja más
huecos limpios entre trazos. La tinta enderezada se parte por esos huecos:
cada trozo es una cifra, o unas pocas que la mano juntó, y sale ampliado
para que la IA lo lea sin el resto del número delante.

Sólo PIL: el núcleo no sabe de imágenes (``scripts/check_layers.py``).
"""

from __future__ import annotations

from collections.abc import Sequence
from io import BytesIO

from PIL import Image, ImageDraw

#: Dónde cae el umbral de la tinta entre lo más oscuro del recorte y su papel:
#: la tinta de 1947 va de negra a casi gris, y un umbral fijo perdía la tenue.
PARTE_DEL_UMBRAL = 0.65
#: El umbral nunca más claro que esto (gris de 0 a 255): el papel sucio no es tinta.
UMBRAL_MAS_CLARO = 205
#: Una carrera de tinta más larga que esta parte del ancho es la raya impresa, no una cifra.
PARTE_DE_LA_RAYA = 0.15
#: Las inclinaciones que se prueban para enderezar la letra (desplazamiento por píxel de alto).
INCLINACIONES = tuple(i / 10 for i in range(-8, 4))
#: Una columna con menos tinta que esta parte de la más llena es hueco entre trazos.
PARTE_DEL_HUECO = 0.04
#: Un trozo con menos tinta que esta parte del más lleno es un punto o una mancha.
PARTE_DE_UNA_MANCHA = 0.12
#: Más trozos que esto no es una cifra: es ruido, y no se parte.
TROZOS_DE_UNA_CIFRA = 14
#: Un trozo más ancho que esto veces su alto es un resto de la raya, no una cifra.
ANCHO_DE_UN_RESTO_DE_RAYA = 4
#: Alto mínimo, en píxeles, de cada trozo ampliado.
ALTO_DEL_TROZO = 220
MARGEN = 14


def _umbral(gris: Image.Image) -> int:
    """El gris bajo el cual es tinta: entre lo más oscuro (1 %) y el papel (el 90 %), en ``PARTE_DEL_UMBRAL``."""
    histograma = gris.histogram()
    total = sum(histograma)
    acumulado, oscuro, papel = 0, 0, 255
    for valor, cuantos in enumerate(histograma):
        acumulado += cuantos
        if acumulado < 0.01 * total:
            oscuro = valor
        if acumulado >= 0.9 * total:
            papel = valor
            break
    return min(UMBRAL_MAS_CLARO, int(oscuro + PARTE_DEL_UMBRAL * (papel - oscuro)))


def _sin_rayas(tinta: Image.Image) -> Image.Image:
    """La tinta (255) sin las carreras horizontales largas: la raya impresa del renglón."""
    ancho, alto = tinta.size
    datos = bytearray(tinta.tobytes())
    raya = max(40, int(PARTE_DE_LA_RAYA * ancho))
    for y in range(alto):
        inicio = y * ancho
        x = 0
        while x < ancho:
            if datos[inicio + x]:
                desde = x
                while x < ancho and datos[inicio + x]:
                    x += 1
                if x - desde >= raya:
                    datos[inicio + desde : inicio + x] = bytes(x - desde)
            else:
                x += 1
    return Image.frombytes("L", (ancho, alto), bytes(datos))


def _inclinada(imagen: Image.Image, inclinacion: float, fondo: int) -> Image.Image:
    """``imagen`` cizallada: cada fila se corre ``inclinacion`` píxeles por píxel de alto, sin perder los bordes."""
    ancho, alto = imagen.size
    extra = int(abs(inclinacion) * alto) + 1
    # La fila ``y`` de la salida toma la de entrada corrida ``inclinacion·y``;
    # el corrimiento inicial deja toda la tinta dentro del lienzo.
    return imagen.transform(
        (ancho + extra, alto),
        Image.Transform.AFFINE,
        (1, inclinacion, -inclinacion * alto if inclinacion > 0 else 0, 0, 1, 0),
        resample=Image.Resampling.BILINEAR,
        fillcolor=fondo,
    )


def _columnas(tinta: Image.Image) -> list[float]:
    """Cuánta tinta hay en cada columna, de 0 a 255 (la media de la columna)."""
    return list(tinta.resize((tinta.width, 1), Image.Resampling.BOX).tobytes())


def _trozos(columnas: Sequence[float]) -> list[tuple[int, int, float]]:
    """Los tramos de columnas con tinta separados por hueco: (desde, hasta, tinta)."""
    tope = max(columnas, default=0)
    if tope <= 0:
        return []
    hueco = PARTE_DEL_HUECO * tope
    trozos: list[tuple[int, int, float]] = []
    desde = None
    for x, cuenta in enumerate([*columnas, 0.0]):
        if cuenta > hueco and desde is None:
            desde = x
        elif cuenta <= hueco and desde is not None:
            trozos.append((desde, x - 1, sum(columnas[desde:x])))
            desde = None
    if not trozos:
        return []
    mas_lleno = max(t[2] for t in trozos)
    return [t for t in trozos if t[2] >= PARTE_DE_UNA_MANCHA * mas_lleno and t[1] - t[0] >= 3]


def separar_los_trazos(
    imagen: Image.Image,
    borrar: Sequence[tuple[float, float, float, float]] = (),
    zonas: Sequence[tuple[float, float, float, float]] = ((0.0, 0.0, 1.0, 1.0),),
) -> list[Image.Image]:
    """Cada trazo de la cifra de ``imagen``, de izquierda a derecha, enderezado y ampliado; vacío si no se deja partir.

    ``borrar``: las palabras impresas que caen en el recorte, en fracciones de
    la imagen (x0, y0, x1, y1), que se blanquean antes de buscar la tinta.
    ``zonas``: dónde puede ir sólo la tinta del dato (``zonas_de_la_tinta``);
    se parte la que tiene más tinta.
    """
    gris = imagen.convert("L")
    ancho, alto = gris.size
    if borrar:
        lapiz = ImageDraw.Draw(gris)
        for x0, y0, x1, y1 in borrar:
            lapiz.rectangle((x0 * ancho - 2, y0 * alto - 2, x1 * ancho + 2, y1 * alto + 2), fill=255)
    cajas = [
        (int(z[0] * ancho), int(z[1] * alto), int(z[2] * ancho), int(z[3] * alto))
        for z in zonas or ((0.0, 0.0, 1.0, 1.0),)
    ]
    cajas = [c for c in cajas if c[2] - c[0] >= 20 and c[3] - c[1] >= 10]
    if not cajas:
        return []
    if len(cajas) > 1:
        umbral = _umbral(gris)
        toda = _sin_rayas(gris.point(lambda v: 255 if v < umbral else 0))
        cajas.sort(key=lambda c: -sum(toda.crop(c).histogram()[255:]))
    gris = gris.crop(cajas[0])
    if gris.width < 20 or gris.height < 10:
        return []
    umbral = _umbral(gris)
    tinta = _sin_rayas(gris.point(lambda v: 255 if v < umbral else 0))
    # La gris limpia: blanca donde se borró la raya.
    limpia = Image.composite(gris, Image.new("L", gris.size, 255), tinta.point(lambda v: 255 if v else 0).convert("1"))
    # La inclinación que deja más huecos limpios entre trazos.
    mejor = max(
        INCLINACIONES,
        key=lambda k: (len(_trozos(_columnas(_inclinada(tinta, k, 0)))), -abs(k)),
    )
    derecha = _inclinada(tinta, mejor, 0)
    gris_derecha = _inclinada(limpia, mejor, 255)
    trozos = _trozos(_columnas(derecha))
    if not trozos or len(trozos) > TROZOS_DE_UNA_CIFRA:
        return []
    filas = list(derecha.resize((1, derecha.height), Image.Resampling.BOX).tobytes())
    salida: list[Image.Image] = []
    for a, b, _ in trozos:
        columna = derecha.crop((a, 0, b + 1, derecha.height))
        en_filas = [y for y, v in enumerate(columna.resize((1, columna.height), Image.Resampling.BOX).tobytes()) if v > 0]
        if not en_filas or not filas:
            continue
        # Un trozo mucho más ancho que alto es un resto de raya, no una cifra.
        if b + 1 - a > ANCHO_DE_UN_RESTO_DE_RAYA * (en_filas[-1] + 1 - en_filas[0]):
            continue
        caja = (
            max(0, a - MARGEN),
            max(0, en_filas[0] - MARGEN),
            min(derecha.width, b + 1 + MARGEN),
            min(derecha.height, en_filas[-1] + 1 + MARGEN),
        )
        trozo = gris_derecha.crop(caja)
        # Sin las astillas de las cifras vecinas que asoman en el margen.
        lapiz = ImageDraw.Draw(trozo)
        if a - caja[0] > 0:
            lapiz.rectangle((0, 0, a - caja[0] - 1, trozo.height), fill=255)
        if caja[2] - (b + 1) > 0:
            lapiz.rectangle((b + 1 - caja[0], 0, trozo.width, trozo.height), fill=255)
        escala = max(1.0, ALTO_DEL_TROZO / max(1, trozo.height))
        if escala > 1.0:
            trozo = trozo.resize((round(trozo.width * escala), round(trozo.height * escala)), Image.Resampling.LANCZOS)
        lienzo = Image.new("L", (trozo.width + 2 * MARGEN, trozo.height + 2 * MARGEN), 255)
        lienzo.paste(trozo, (MARGEN, MARGEN))
        salida.append(lienzo)
    return salida


#: El blanco entre dos trazos de la tira y arriba y abajo, en píxeles.
HUECO_DE_LA_TIRA = 60
BORDE_DE_LA_TIRA = 20
#: Lo más grande que viaja la tira: la IA la reduce a esto de todos modos.
MEDIDA_DE_LA_TIRA = (1500, 400)


def tira_de_los_trazos(trazos: Sequence[Image.Image]) -> Image.Image | None:
    """Los trazos de la cifra en un solo renglón, en su orden, separados por blanco; ``None`` sin trazos.

    Medido el 2026-12-11 en 15 cédulas difíciles: la IA lee bien 6 en la tira
    y 1 si se le da cada trazo por separado -- sin sus vecinos no sabe qué
    cifra es un trazo partido ni cuántas lleva uno que junta dos --.
    """
    if not trazos:
        return None
    alto = max(t.height for t in trazos)
    tira = Image.new(
        "L",
        (sum(t.width for t in trazos) + HUECO_DE_LA_TIRA * (len(trazos) + 1), alto + 2 * BORDE_DE_LA_TIRA),
        255,
    )
    x = HUECO_DE_LA_TIRA
    for trazo in trazos:
        tira.paste(trazo.convert("L"), (x, BORDE_DE_LA_TIRA))
        x += trazo.width + HUECO_DE_LA_TIRA
    tira.thumbnail(MEDIDA_DE_LA_TIRA)
    return tira


def tira_en_jpeg(
    png: bytes,
    borrar: Sequence[tuple[float, float, float, float]] = (),
    zonas: Sequence[tuple[float, float, float, float]] = ((0.0, 0.0, 1.0, 1.0),),
    calidad: int = 90,
) -> bytes | None:
    """La tira de los trazos de la cifra de ``png`` (``separar_los_trazos``), en JPEG para viajar a la IA."""
    tira = tira_de_los_trazos(separar_los_trazos(Image.open(BytesIO(png)), borrar, zonas))
    if tira is None:
        return None
    memoria = BytesIO()
    tira.save(memoria, "JPEG", quality=calidad)
    return memoria.getvalue()
