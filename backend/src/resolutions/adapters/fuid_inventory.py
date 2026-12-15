"""Escribe el Formato Único de Inventario Documental (FUID) de la Universidad.

No genera una planilla propia: abre la plantilla oficial -- FO-GD-008, versión
00 -- y la rellena. El logotipo, la banda de la cabecera, los encabezados a dos
niveles y el bloque de firmas son los del formato aprobado, y lo único que este
módulo aporta son las filas y el sitio al que se corre la firma cuando las filas
no caben en el hueco que la plantilla deja.

Las reglas de contenido no son de este autor: salen del instructivo del propio
formato, que dice qué va en cada columna y, lo más importante, que **lo que no
aplica se escribe N/A**. Una celda vacía en un inventario documental no dice
"no aplica", dice "se olvidó".
"""

from __future__ import annotations

import logging
import re
from copy import copy
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Alignment
from openpyxl.worksheet.worksheet import Worksheet

from ..application.fuid import NO_APLICA as SIN_DATO
from ..application.fuid import Cabecera, FuidRow
from ..application.progress import (
    NullProgressReporter,
    ProgressEvent,
    ProgressReporter,
    Stage,
)
from .guardar_libro import guardar_libro

logger = logging.getLogger(__name__)

#: La columna NOTAS en la fila de ``FuidRow.as_cells``, la última.
COLUMNA_DE_NOTAS = 15
#: Las fechas extremas, inicial y final: columnas F y G.
COLUMNAS_DE_FECHA = (5, 6)
_FECHA_CON_BARRAS = re.compile(r"^\d{2}/\d{2}/\d{4}$")
_FECHA_CON_GUIONES = re.compile(r"^\d{2}-\d{2}-\d{4}$")


def fecha_del_formato(valor: object) -> object:
    """La fecha como la pide la cabecera del FUID, «DD-MM-AAAA»: «22/04/1947» es «22-04-1947».

    El operador, 2026-12-15: «sí, fechas con guiones», con la cabecera
    «FECHAS EXTREMAS (DD-MM-AAAA)» delante. Por dentro las filas siguen con
    barras -- el revisor de fechas y las fechas del libro las leen así --; el
    formato se pone aquí, en la única puerta por la que sale una fila al
    Excel. Lo que no es una fecha entera («N/A», un año) no cambia.
    """
    return valor.replace("/", "-") if isinstance(valor, str) and _FECHA_CON_BARRAS.match(valor.strip()) else valor


def fecha_interna(valor: object) -> object:
    """La fecha leída de un FUID ya escrito, con barras como la llevan las filas por dentro: «22-04-1947» es «22/04/1947»."""
    return valor.replace("-", "/") if isinstance(valor, str) and _FECHA_CON_GUIONES.match(valor.strip()) else valor


HOJA = "INVENTARIO"

#: La plantilla congela los paneles en A14, que es como declara dónde empiezan
#: los datos. La fila 14 que trae escrita es la guía de qué va en cada columna,
#: y el primer registro la sustituye.
PRIMERA_FILA = 14

#: De dónde se copia el formato de cada fila de datos. Es la misma fila 14: el
#: estilo se lee antes de escribir nada encima.
FILA_ESTILO = 14

#: Filas de la cabecera que identifican la entrega.
FILA_OFICINA = 8
FILA_OBJETO = 9
COLUMNA_CABECERA = 2

#: Dónde está el bloque de firmas en la plantilla en blanco. Es sólo el punto
#: de partida: se busca por su texto, porque una plantilla que ya se usó lo
#: tiene mucho más abajo -- la de diplomas, con 1.084 filas dentro, lo lleva en
#: la 1100 -- y buscarlo en una fila fija encontraría datos y los tomaría por
#: firmas.
BLOQUE_FIRMAS = (109, 112)

#: Con qué empieza la primera línea del bloque. Es lo que lo identifica.
MARCA_DE_FIRMAS = "elaborado por"

#: Cuántas líneas ocupa: elaborado / cargo / firma / lugar.
ALTO_DE_FIRMAS = 4

FILAS_ANTES_DE_FIRMAR = 2

#: Columnas A a P. Las dos siguientes que trae la hoja están fuera del formato.
COLUMNAS = 16

#: Las columnas que un FUID de antes del 2026-11-09 llevaba a la derecha de
#: NOTAS (Q a T: ACTA #, OBJETIVO / RESUMEN y las páginas del PDF). Ya no se
#: escriben -- el operador: «un FUID limpio, manejando el original» --, pero si
#: la plantilla es uno de esos FUID se limpian, títulos y filas.
_COLUMNAS_FUERA_DEL_FORMATO = 4
FILA_DE_TITULOS = 12
FILA_DE_SUBTITULOS = 13
#: La columna del asunto (C) y cuántos caracteres caben en un renglón suyo con
#: la letra de la plantilla, y el alto de cada renglón: un asunto largo -- el
#: acta con su resumen -- ajusta el texto y la fila crece hasta leerse entero.
_COLUMNA_DEL_ASUNTO = 2
_LETRAS_POR_RENGLON = 85
_ALTO_DEL_RENGLON = 13
#: El alto máximo de una fila en Excel, en puntos.
_ALTO_MAXIMO = 409

#: Cada cuántas filas se dice por dónde va. Escribir un FUID de 1.084 filas
#: tarda cinco segundos y medio, y son los últimos del trabajo: la barra de
#: páginas ya está al 100 % y sin este aviso la pantalla parece haberse quedado
#: colgada justo al final. Cincuenta filas es un aviso cada cuarto de segundo,
#: que se nota sin inundar nada.
FILAS_POR_AVISO = 50


@dataclass
class _Firma:
    """Una celda del bloque de firmas, guardada para volver a colocarla."""

    fila_relativa: int
    columna: int
    valor: object
    estilo: object
    ancho_combinado: int = 1


class FuidInventory:
    """Rellena la plantilla oficial con las filas que se le den."""

    def __init__(
        self, plantilla: Path, progress: ProgressReporter | None = None
    ) -> None:
        self._plantilla = Path(plantilla)
        if not self._plantilla.is_file():
            raise FileNotFoundError(f"no se encuentra la plantilla del FUID: {plantilla}")
        self._progress = progress or NullProgressReporter()

    def write(
        self,
        filas: list[FuidRow],
        destino: Path,
        *,
        cabecera: Cabecera | None = None,
    ) -> Path:
        total = len(filas)
        # Abrir la plantilla es lo que más tarda de todo esto -- openpyxl lee el
        # libro entero, con sus estilos -- y ocurre antes de la primera fila, así
        # que hay que decirlo antes de empezar o parecerá que no pasa nada.
        self._anunciar(0, total, "abriendo la plantilla del formato")
        libro = load_workbook(self._plantilla)
        hoja = libro[HOJA]

        self._cabecera(hoja, cabecera or Cabecera())
        estilos = self._estilos_de_fila(hoja)
        desde_firmas, firmas = self._recoger_firmas(hoja)
        self._sin_titulos_fuera_del_formato(hoja)

        ultima = PRIMERA_FILA + len(filas) - 1
        for indice, fila in enumerate(filas):
            self._escribir_fila(hoja, PRIMERA_FILA + indice, fila, estilos)
            if (indice + 1) % FILAS_POR_AVISO == 0:
                self._anunciar(indice + 1, total, "escribiendo las filas")

        # Todo lo que quede por debajo del último registro se limpia. No es sólo
        # cosmética: cuando la plantilla es un inventario anterior -- que es
        # cómo se usa la de diplomas -- ahí abajo hay cientos de filas de otra
        # entrega, y dejarlas convertiría el documento en dos inventarios
        # pegados sin que nadie lo note.
        for numero in range(ultima + 1, max(desde_firmas, ultima) + 1):
            self._vaciar(hoja, numero)

        self._colocar_firmas(hoja, firmas, ultima + FILAS_ANTES_DE_FIRMAR + 1)

        # Guardar vuelve a recorrer el libro entero. Es el otro tramo largo, y
        # el último: si no se anuncia, el trabajo parece colgado en la fila final.
        self._anunciar(total, total, "guardando la planilla")
        destino.parent.mkdir(parents=True, exist_ok=True)
        guardar_libro(libro, destino)
        return destino

    def _anunciar(self, hechas: int, total: int, detalle: str) -> None:
        """Decir por dónde va. Un fallo del aviso nunca pierde la planilla."""
        try:
            self._progress.emit(
                ProgressEvent(
                    stage=Stage.INVENTORYING, done=hechas, total=total, detail=detalle
                )
            )
        except Exception:  # noqa: BLE001 - la telemetría nunca rompe el trabajo
            # Se traga, pero deja rastro: un aviso que falla en silencio hace
            # que la barra se quede quieta sin que nadie sepa por qué.
            logger.debug("no se pudo anunciar el avance del FUID", exc_info=True)

    # -- cabecera -------------------------------------------------------------

    @staticmethod
    def _cabecera(hoja: Worksheet, cabecera: Cabecera) -> None:
        if cabecera.oficina_productora:
            hoja.cell(row=FILA_OFICINA, column=COLUMNA_CABECERA).value = (
                f"OFICINA PRODUCTORA: {cabecera.oficina_productora}"
            )
        if cabecera.objeto:
            hoja.cell(row=FILA_OBJETO, column=COLUMNA_CABECERA).value = (
                f"OBJETO: {cabecera.objeto}"
            )

    @staticmethod
    def _sin_titulos_fuera_del_formato(hoja: Worksheet) -> None:
        """Quita los títulos que un FUID viejo puso a la derecha de NOTAS: el formato acaba en la P."""
        from openpyxl.styles import Border, PatternFill

        primera, ultima = COLUMNAS + 1, COLUMNAS + _COLUMNAS_FUERA_DEL_FORMATO
        for rango in list(hoja.merged_cells.ranges):
            if rango.min_col >= primera and rango.min_row <= FILA_DE_SUBTITULOS and rango.max_row >= FILA_DE_TITULOS:
                hoja.unmerge_cells(str(rango))
        for fila in (FILA_DE_TITULOS, FILA_DE_SUBTITULOS):
            for columna in range(primera, ultima + 1):
                celda = hoja.cell(row=fila, column=columna)
                if celda.value is not None or celda.has_style:
                    celda.value = None
                    celda.border = Border()
                    celda.fill = PatternFill()

    # -- filas ----------------------------------------------------------------

    @staticmethod
    def _estilos_de_fila(hoja: Worksheet) -> list[dict]:
        """El formato de la fila 14, que es el que llevan todos los registros.

        Se copia celda a celda en lugar de aplicar uno inventado, para que la
        planilla generada sea indistinguible de una rellenada a mano sobre la
        misma plantilla.

        Guarda el StyleArray completo (celda._style) para aplicarlo de una vez
        en _escribir_fila, en vez de copiar font/border/fill/alignment por
        separado. También guarda number_format por compatibilidad.
        """
        estilos = []
        for columna in range(1, COLUMNAS + 1):
            celda = hoja.cell(row=FILA_ESTILO, column=columna)
            estilos.append(
                {
                    "style_array": copy(celda._style),
                    "number_format": celda.number_format,
                }
            )
        return estilos

    @staticmethod
    def _escribir_fila(hoja: Worksheet, numero: int, fila: FuidRow, estilos: list[dict]) -> None:
        for indice, valor in enumerate(fila.as_cells()):
            if indice == COLUMNA_DE_NOTAS:
                # NOTAS no lleva las notas de revisión del bot (el operador,
                # 2026-10-30): lo que no se pudo leer sigue en su cola de revisión.
                valor = None
            if indice in COLUMNAS_DE_FECHA:
                valor = fecha_del_formato(valor)
            if valor is None or (isinstance(valor, str) and not valor.strip()):
                # Ninguna celda en blanco: lo que no se sabe o el papel no trae,
                # «N/A» (el operador, 2026-12-11: «no quiero campos blancos en
                # el Excel; si un documento no tiene fecha o cédula, va N/A»).
                valor = SIN_DATO
            celda = hoja.cell(row=numero, column=indice + 1, value=valor)
            estilo = estilos[indice]
            # Aplicar el StyleArray de una vez: font, border, fill, alignment
            celda._style = copy(estilo["style_array"])
            # El número de orden y los consecutivos son texto en la plantilla:
            # un folio "336BIS" y una cédula con ceros a la izquierda dejan de
            # ser lo que son en cuanto Excel los convierte en número.
            celda.number_format = estilo["number_format"]
        # Lo que un FUID viejo usado de plantilla tenga a la derecha de NOTAS, fuera.
        for columna in range(COLUMNAS + 1, COLUMNAS + _COLUMNAS_FUERA_DEL_FORMATO + 1):
            hoja.cell(row=numero, column=columna).value = None
        hoja.row_dimensions[numero].height = 20
        renglones = -(-len(str(fila.asunto or "")) // _LETRAS_POR_RENGLON)
        if renglones > 1:
            # El asunto que no cabe en un renglón -- el acta con su resumen,
            # 2026-11-09 -- ajusta el texto y la fila crece: se lee entero, sin
            # cortarse en el borde de la celda.
            asunto = hoja.cell(row=numero, column=_COLUMNA_DEL_ASUNTO + 1)
            asunto.alignment = Alignment(
                horizontal=asunto.alignment.horizontal, vertical=asunto.alignment.vertical, wrap_text=True
            )
            hoja.row_dimensions[numero].height = min(_ALTO_MAXIMO, max(20, renglones * _ALTO_DEL_RENGLON))

    @staticmethod
    def _vaciar(hoja: Worksheet, numero: int) -> None:
        """Deja la fila en blanco y sin cuadrícula.

        La fila de la que se copia el estilo es la excepción: pierde el valor
        pero conserva el formato. Es lo que permite que una planilla ya escrita
        vuelva a servir de plantilla -- sin esto, guardar un inventario vacío se
        llevaría por delante el formato de todas las filas siguientes.
        """
        from openpyxl.styles import Border

        conserva_el_formato = numero == FILA_ESTILO
        for columna in range(1, COLUMNAS + _COLUMNAS_FUERA_DEL_FORMATO + 1):
            celda = hoja.cell(row=numero, column=columna)
            celda.value = None
            if not conserva_el_formato:
                celda.border = Border()

    # -- firmas ---------------------------------------------------------------

    @staticmethod
    def _localizar_firmas(hoja: Worksheet) -> tuple[int, int]:
        """Encuentra el bloque de firmas por lo que dice, no por dónde está.

        Una plantilla en blanco lo tiene justo debajo del área de datos; una que
        ya se rellenó, cientos de filas más abajo. Buscarlo por su texto es lo
        único que funciona en las dos.
        """
        for numero in range(PRIMERA_FILA, hoja.max_row + 1):
            valor = hoja.cell(row=numero, column=1).value
            if isinstance(valor, str) and valor.strip().lower().startswith(MARCA_DE_FIRMAS):
                return numero, numero + ALTO_DE_FIRMAS - 1
        return BLOQUE_FIRMAS

    @staticmethod
    def _recoger_firmas(hoja: Worksheet) -> tuple[int, list[_Firma]]:
        """Guarda el bloque de firmas y lo borra de donde estaba."""
        inicio, fin = FuidInventory._localizar_firmas(hoja)
        anchos: dict[tuple[int, int], int] = {}
        for rango in list(hoja.merged_cells.ranges):
            if inicio <= rango.min_row <= fin:
                anchos[(rango.min_row, rango.min_col)] = rango.max_col - rango.min_col + 1
                hoja.unmerge_cells(str(rango))

        recogidas: list[_Firma] = []
        for numero in range(inicio, fin + 1):
            for columna in range(1, COLUMNAS + 1):
                celda = hoja.cell(row=numero, column=columna)
                if celda.value in (None, ""):
                    continue
                recogidas.append(
                    _Firma(
                        fila_relativa=numero - inicio,
                        columna=columna,
                        valor=celda.value,
                        estilo=copy(celda._style),
                        ancho_combinado=anchos.get((numero, columna), 1),
                    )
                )
                celda.value = None

        return fin, recogidas

    @staticmethod
    def _colocar_firmas(hoja: Worksheet, firmas: list[_Firma], desde: int) -> None:
        for firma in firmas:
            numero = desde + firma.fila_relativa
            celda = hoja.cell(row=numero, column=firma.columna, value=firma.valor)
            celda._style = copy(firma.estilo)
            if firma.ancho_combinado > 1:
                hoja.merge_cells(
                    start_row=numero,
                    start_column=firma.columna,
                    end_row=numero,
                    end_column=firma.columna + firma.ancho_combinado - 1,
                )


#: La columna del asunto en la fila de ``FuidRow.as_cells``, contada desde 1.
COLUMNA_DEL_ASUNTO = 3


def cambiar_el_asunto(ruta: Path, viejo: str, nuevo: str, *, orden: object = None) -> bool:
    """El asunto de una fila de un FUID ya escrito, cambiado en su celda y nada más.

    Para la Revisión de nombres (2026-11-17): el nombre corregido de una persona
    llega al FUID que ya está en el destino -- el de su carpeta, el de su libro,
    el general --. Se cambia la celda en el mismo archivo, con openpyxl como lo
    escribió el escritor, en lugar de volver a escribirlo desde una plantilla:
    tras un reinicio no se sabe con cuál se escribió el general, y el resto del
    archivo -- la cabecera, las firmas, las demás filas -- queda como estaba.

    La fila se busca por su asunto, desde la primera de registros; si dos lo
    comparten, por su número de orden. Dice si la encontró: una planilla sin
    esa fila no se toca.
    """
    libro = load_workbook(ruta)
    try:
        hoja = libro[HOJA] if HOJA in libro.sheetnames else libro.worksheets[0]
        buscado = str(viejo or "").strip()
        candidatas = [
            numero
            for numero in range(PRIMERA_FILA, (hoja.max_row or 0) + 1)
            if str(hoja.cell(row=numero, column=COLUMNA_DEL_ASUNTO).value or "").strip() == buscado
        ]
        if len(candidatas) > 1 and orden is not None:
            suyas = [n for n in candidatas if str(hoja.cell(row=n, column=1).value or "").strip() == str(orden)]
            candidatas = suyas or candidatas[:1]
        if not buscado or not candidatas:
            return False
        hoja.cell(row=candidatas[0], column=COLUMNA_DEL_ASUNTO).value = nuevo
        guardar_libro(libro, ruta)
        return True
    finally:
        libro.close()
