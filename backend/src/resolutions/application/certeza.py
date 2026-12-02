"""La certeza de los datos de un acta manuscrita: cada dato con su porcentaje, sus familias y su cita (2026-12-02).

Recibe lo que ya se sabe de cada hoja -- su índice probabilístico y lo que
leyó cada familia (``motor_de_lectura.LecturaProbabilistica``) -- y, para cada
dato que el acta dio por bueno, junta sus evidencias y lo decide con
``domain.certeza_de_campos``:

* **el nombre y el examen**: el índice dice dónde está cada palabra en la
  hoja, con qué probabilidad (el modelo de palabra aprendido) y qué familias
  la leyeron (``IndiceDeHoja.ubicar``);
* **la fecha y el número**: cada familia, por separado, pasa por los mismos
  extractores que usa el acta (``fechas_de``, ``fecha_de_grado``…); la que
  encuentra el mismo valor es una evidencia.

En sombra (``RESOLUTIONS_CERTEZA=sombra``) esto sólo se calcula y se escribe:
no cambia ningún nombre, ninguna fecha ni ningún PDF.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import date

from ..domain import acta_consejo as dominio_del_acta
from ..domain.acta_grado import fecha_de_grado
from ..domain.certeza_de_campos import (
    CalibracionDeCampos,
    Campo,
    DecisionDeCampo,
    Estado,
    Evidencia,
    decidir_campo,
    mismo_numero,
)
from ..domain.consenso_de_lectores import Lectura
from ..domain.fechas import fecha_de_expedicion, fechas_de
from ..domain.indice_probabilistico import IndiceDeHoja

#: La versión de la certeza que se escribe en cada fila: cambia cuando cambia cómo se decide.
VERSION_DE_LA_CERTEZA = "certeza-2026-12-02"

#: «ACTA No 12», «Resolución Número 4»: el número del documento tras su rótulo.
_ROTULO = re.compile(r"(?:RESOLUCI\w*|ACTA)\W{0,3}(?:N\W{0,3}[UO0]?\W{0,3}(?:MERO)?\W{0,3})?(\d{1,4})\b")


def _plano(texto: object) -> str:
    return unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode().upper()


def evidencias_del_indice(
    campo: Campo, valor: str | None, indices: Mapping[int, IndiceDeHoja], paginas: Sequence[int]
) -> list[Evidencia]:
    """Una evidencia por familia que leyó todas las palabras del valor, con la probabilidad del índice."""
    if not valor:
        return []
    palabras = re.findall(r"[^\W\d_]+|\d+", str(valor))
    mejor = None
    for pagina in paginas:
        indice = indices.get(pagina)
        if indice is None:
            continue
        ubicado = indice.ubicar(palabras)
        if ubicado is not None and (mejor is None or ubicado.probabilidad > mejor[1].probabilidad):
            mejor = (pagina, ubicado)
    if mejor is None:
        return []
    pagina, ubicado = mejor
    return [
        Evidencia(
            campo=campo,
            valor=valor,
            lector=familia,
            familia=familia,
            pagina=pagina,
            renglon=ubicado.renglon,
            cita=ubicado.cita,
            p_indice=ubicado.probabilidad,
        )
        for familia in ubicado.familias
    ]


def _fechas_en(texto: str) -> set[date]:
    halladas = set(fechas_de(texto)) if texto else set()
    for fecha in (fecha_de_expedicion([texto]), fecha_de_grado(texto), *dominio_del_acta.fechas_del_texto(texto)):
        if fecha:
            halladas.add(fecha)
    return halladas


def evidencias_por_familia(
    campo: Campo,
    valor: object,
    lecturas: Mapping[int, Sequence[Lectura]],
    paginas: Sequence[int],
    *,
    estructura: bool | None = None,
) -> list[Evidencia]:
    """Una evidencia por familia cuya lectura de las páginas del acta da el mismo valor (fecha o número)."""
    if valor in (None, ""):
        return []
    salida: list[Evidencia] = []
    vistas: set[str] = set()
    for pagina in paginas:
        for lectura in lecturas.get(pagina, ()):
            if not lectura.familia or lectura.familia in vistas:
                continue
            texto = lectura.texto or ""
            if campo is Campo.FECHA and isinstance(valor, date):
                dice = valor in _fechas_en(texto)
            elif campo in (Campo.NUMERO, Campo.FOLIO):
                dice = any(mismo_numero(n, valor) for n in _ROTULO.findall(_plano(texto)))
            else:
                dice = False
            if dice:
                vistas.add(lectura.familia)
                salida.append(
                    Evidencia(campo=campo, valor=valor, lector=lectura.lector, familia=lectura.familia, pagina=pagina, estructura=estructura)
                )
    return salida


def _decidir(campo: Campo, valor: object, evidencias: list[Evidencia], calibracion: CalibracionDeCampos | None) -> DecisionDeCampo:
    """La decisión del dato; si el acta lo leyó y ninguna familia lo dice así en la hoja, a la Revisión."""
    if not evidencias:
        return DecisionDeCampo(
            campo, valor, 0.0, 0.0, Estado.REVISION, (), (), "", None, "ninguna familia lo lee así en la hoja"
        )
    return decidir_campo(campo, evidencias, calibracion=calibracion)


def certeza_del_acta(
    *,
    nombre: str | None,
    fecha: date | None,
    numero: str | None,
    examen: str | None,
    paginas: Sequence[int],
    indices: Mapping[int, IndiceDeHoja],
    lecturas: Mapping[int, Sequence[Lectura]],
    fecha_casa_con_el_libro: bool | None = None,
    del_operador: str | None = None,
    calibracion: CalibracionDeCampos | None = None,
) -> dict[str, DecisionDeCampo]:
    """La decisión de cada dato del acta que se leyó, con sus evidencias de todas las familias."""
    decisiones: dict[str, DecisionDeCampo] = {}
    if nombre:
        evidencias = evidencias_del_indice(Campo.NOMBRE, nombre, indices, paginas)
        if del_operador:
            evidencias.append(Evidencia(Campo.NOMBRE, del_operador, lector="padron", familia=None, del_operador=True))
        decisiones[str(Campo.NOMBRE)] = _decidir(Campo.NOMBRE, nombre, evidencias, calibracion)
    if fecha:
        evidencias = evidencias_por_familia(Campo.FECHA, fecha, lecturas, paginas, estructura=fecha_casa_con_el_libro)
        decisiones[str(Campo.FECHA)] = _decidir(Campo.FECHA, fecha, evidencias, calibracion)
    if numero:
        evidencias = evidencias_por_familia(Campo.NUMERO, numero, lecturas, paginas)
        decisiones[str(Campo.NUMERO)] = _decidir(Campo.NUMERO, numero, evidencias, calibracion)
    if examen:
        evidencias = evidencias_del_indice(Campo.EXAMEN, examen, indices, paginas)
        decisiones[str(Campo.EXAMEN)] = _decidir(Campo.EXAMEN, examen, evidencias, calibracion)
    return decisiones


def como_dict(decisiones: Mapping[str, DecisionDeCampo], *, modo: str) -> dict:
    """Lo que se escribe en la fila: el modo, la versión y cada dato decidido."""
    return {"modo": modo, "version": VERSION_DE_LA_CERTEZA, "campos": {c: d.como_dict() for c, d in decisiones.items()}}
