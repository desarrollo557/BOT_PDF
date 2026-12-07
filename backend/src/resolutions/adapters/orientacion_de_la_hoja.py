"""Hacia dónde está girada una hoja escaneada, sin leerla y sin pagar a nadie.

Un libro se escanea casi siempre derecho, pero no siempre: en UPD3859712 («ACTAS
DEL CONSEJO DIRECTIVO N° 11-23-1960-1963», manuscrito) las hojas 11, 12, 34 y 42
entraron acostadas -- el libro de lado en el escáner, los renglones de arriba
abajo -- y el OCR, la IA y el recorte de franjas las recibían así: no se leía
ni el «Acta N°», ni la fecha, ni un nombre (el operador, 2026-12-03: «te darás
cuenta que existirán páginas en horizontal y vertical, allí necesito que el bot
actúe bajo toda esa clase de escenarios»).

Dos preguntas, con la tinta y nada más:

1. **¿Los renglones van de lado?** Un texto de renglones horizontales hace que
   la tinta por filas suba y baje mucho -- renglón, interlínea, renglón -- y que
   por columnas sea pareja. De lado es al revés. En 3712 las cuatro acostadas
   dan 1,1-1,2 por columnas contra 0,3 por filas; las derechas, lo contrario.
2. **¿Hacia qué lado?** El renglón de la escritura latina, también la cursiva,
   se apoya en una base recta: la tinta corta en seco por debajo y se desvanece
   por arriba, en las astas. Mirando el perfil por filas, el borde inferior de
   cada renglón es más brusco que el superior. Derecho, la bajada pesa más que
   la subida; de cabeza, al revés. Acertó 294 de las 296 hojas derechas de 3712
   y el giro de las cuatro acostadas; las dos que no, casi en blanco, dieron
   cero, y con cero no se gira.

Tesseract no sirve para esto en manuscrito: su detector de orientación dijo
«180» en hojas derechas, y su confianza prefirió la letra de cabeza en las
cuatro acostadas (medido el 2026-12-03). La tinta no se equivoca así.

Ante la duda, no se gira: una hoja girada sin razón se lee peor que una que se
dejó como venía.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

import pymupdf
from PIL import Image, ImageDraw

#: A qué resolución se mira la hoja: de sobra para ver renglones, y la hoja
#: entera cuesta unos milisegundos.
DPI_PARA_ORIENTAR = 60
#: El borde que no se mira, por lado: el canto del libro y la sombra del lomo.
BORDE = 0.06
#: Cuánto más oscuro que el papel es tinta.
CONTRASTE = 60
#: Cuántas veces más tiene que variar la tinta por columnas que por filas para
#: que la hoja esté acostada. En 3712, las acostadas dan casi 4 veces; las
#: derechas, menos de 1.
ACOSTADA_DESDE = 2.0
#: Una columna o fila entintada en más de esta proporción no es escritura: es
#: el canto del libro, la sombra del alimentador o el borde negro del escaneo.
#: Se veta con su halo, como en ``ink_of``. Sin vetarlas, en UPD3859700 págs.
#: 50 y 90 -- mecanografiadas, derechas, con una franja negra a un lado -- y en
#: las portadas de UPD3859683 págs. 64 y 66 la franja pasaba por renglones de lado.
FRANJA_DEL_ESCANER = 0.5
HALO = 3
#: Con menos tinta que esto -- en proporción de la hoja -- no se decide nada:
#: una hoja en blanco no tiene renglones que mirar.
TINTA_MINIMA = 0.004
#: Cuántos bordes de renglón cuentan, los más bruscos de cada lado.
BORDES_DE_RENGLON = 40
#: Cuánto tiene que pesar la base de los renglones sobre las astas, en
#: proporción, para fiarse del sentido.
SENTIDO_CLARO = 0.1


@dataclass(frozen=True)
class Orientacion:
    """El giro que endereza la hoja -- 0, 90, 180 o 270, como lo aplica MuPDF -- y por qué."""

    giro: int
    #: Si la hoja tenía los renglones de lado.
    acostada: bool = False
    #: Si el sentido se decidió con claridad; si no, la hoja se deja como vino.
    seguro: bool = True
    #: Lo medido, para el informe y para las pruebas.
    por_filas: float = 0.0
    por_columnas: float = 0.0
    base: float = 0.0


def _tinta(page: pymupdf.Page, giro: int) -> Image.Image:
    """La hoja girada ``giro`` grados, en blanco y negro: 1 donde hay tinta, sin los bordes."""
    zoom = DPI_PARA_ORIENTAR / 72
    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(zoom, zoom).prerotate(giro), colorspace=pymupdf.csGRAY, alpha=False
    )
    imagen = Image.frombytes("L", (pixmap.width, pixmap.height), pixmap.samples)
    ancho, alto = imagen.size
    imagen = imagen.crop((int(ancho * BORDE), int(alto * BORDE), int(ancho * (1 - BORDE)), int(alto * (1 - BORDE))))
    # El papel de esta hoja, no un blanco fijo: la pegada al lomo sale gris.
    papel = statistics.median(imagen.resize((60, 90)).tobytes())
    umbral = papel - CONTRASTE
    tinta = imagen.point(bytes(1 if valor < umbral else 0 for valor in range(256)))
    return _sin_las_franjas_del_escaner(tinta)


def _sin_las_franjas_del_escaner(tinta: Image.Image) -> Image.Image:
    """La tinta sin las columnas ni las filas negras de punta a punta, ni su halo."""
    ancho, alto = tinta.size
    pintor = ImageDraw.Draw(tinta)
    for x, suma in enumerate(_por_filas(tinta.transpose(Image.Transpose.ROTATE_90))[::-1]):
        if suma > FRANJA_DEL_ESCANER * alto:
            pintor.rectangle((max(0, x - HALO), 0, min(ancho - 1, x + HALO), alto - 1), fill=0)
    for y, suma in enumerate(_por_filas(tinta)):
        if suma > FRANJA_DEL_ESCANER * ancho:
            pintor.rectangle((0, max(0, y - HALO), ancho - 1, min(alto - 1, y + HALO)), fill=0)
    return tinta


def _por_filas(tinta: Image.Image) -> list[int]:
    ancho, alto = tinta.size
    datos = tinta.tobytes()
    return [sum(datos[fila * ancho : (fila + 1) * ancho]) for fila in range(alto)]


def _variacion(perfil: list[int]) -> float:
    media = sum(perfil) / len(perfil) if perfil else 0
    return statistics.pstdev(perfil) / media if media else 0.0


def _base_de_los_renglones(tinta: Image.Image) -> float:
    """Cuánto más brusco es el borde de abajo de los renglones que el de arriba, de -1 a 1.

    Positivo, la hoja está derecha; negativo, de cabeza; cerca de cero, no se sabe.
    """
    perfil = _por_filas(tinta)
    saltos = [perfil[i + 1] - perfil[i] for i in range(len(perfil) - 1)]
    sube = sum(sorted(s for s in saltos if s > 0)[-BORDES_DE_RENGLON:])
    baja = -sum(sorted(s for s in saltos if s < 0)[:BORDES_DE_RENGLON])
    return (baja - sube) / (baja + sube) if baja + sube else 0.0


def orientacion_de(page: pymupdf.Page) -> Orientacion:
    """El giro que endereza esta hoja, medido en su tinta (ver el módulo)."""
    derecha = _tinta(page, 0)
    ancho, alto = derecha.size
    if sum(derecha.tobytes()) < TINTA_MINIMA * ancho * alto:
        return Orientacion(giro=0, seguro=False)
    por_filas = _variacion(_por_filas(derecha))
    por_columnas = _variacion(_por_filas(derecha.transpose(Image.Transpose.ROTATE_90)))
    if por_filas and por_columnas > ACOSTADA_DESDE * por_filas:
        # Acostada: de los dos cuartos de vuelta, el que deja la base abajo.
        a_90 = _base_de_los_renglones(_tinta(page, 90))
        a_270 = _base_de_los_renglones(_tinta(page, 270))
        giro, base = (90, a_90) if a_90 > a_270 else (270, a_270)
        seguro = abs(a_90 - a_270) >= 2 * SENTIDO_CLARO
        return Orientacion(
            # Sin un sentido claro no se gira: la portada de UPD3859683 pág. 66,
            # un «1916» y el canto, salía acostada con 0,04 de base.
            giro=giro if seguro else 0,
            acostada=True,
            seguro=seguro,
            por_filas=por_filas,
            por_columnas=por_columnas,
            base=base,
        )
    base = _base_de_los_renglones(derecha)
    if base <= -SENTIDO_CLARO:
        # De cabeza sólo si la media vuelta lo confirma: la base queda abajo.
        volteada = _base_de_los_renglones(_tinta(page, 180))
        if volteada >= SENTIDO_CLARO:
            return Orientacion(giro=180, por_filas=por_filas, por_columnas=por_columnas, base=base)
    return Orientacion(giro=0, por_filas=por_filas, por_columnas=por_columnas, base=base)
