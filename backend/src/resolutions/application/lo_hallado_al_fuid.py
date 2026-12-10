"""El agente que lleva al FUID lo que el bot ya halló en las hojas (2026-12-10).

El operador, con el libro de posesiones UPD3859676 (1946-1947): «necesito que
exista también un agente que se asegure de que la información sí llegue al FUID
mientras el parámetro esté seguro». Medido en ese libro: 60 de sus 86 actas
salieron con la fecha en N/A, y en 34 de ellas el buscador de parámetros de la
lectura probabilística (``domain/buscador_de_parametros``) sí había hallado la
fecha en la hoja, con su cita: «En Cartagena, a 25 de Abril de 1946». Lo
sabía el bot y no llegaba a la fila.

Pero la probabilidad del buscador no basta para creerle: dio 0,9985 a todas sus
fechas, y 3 de las 11 que se pudieron cotejar con la fila estaban mal -- el 20
por el «veinte y tres», 1966 por 1946, 1940 por 1947 --. Así que, como en todo
el bot, **dos fuentes iguales** (el margen mínimo, 2026-12-03):

* **La fecha**: la que halló el buscador, si la lectura de la frase de su cita
  (``acta_grado.fecha_de_grado_y_como``, la misma que lee las actas) dice la
  misma fecha, y si cae en los años del libro (los de sus actas ya fechadas,
  uno arriba o abajo). Una sola fecha en las hojas del acta: dos distintas son
  duda.
* **La cédula**: la que halló el buscador con probabilidad desde
  ``UMBRAL_DE_LA_CEDULA``, si su cita la trae detrás de «C.C.» o «cédula».

Lo que no se confirma no se inventa: queda vacío, con lo que halló el buscador
en observaciones para revisarlo en el papel. Lo que se lleva, también lo dice,
con la hoja y el renglón de donde salió. El nombre no pasa por aquí: tiene su
propio agente (el revisor de nombres, el padrón y el voto de las lecturas).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any

from ..domain.acta_grado import fecha_de_grado_y_como

#: Desde qué probabilidad del buscador se mira una cédula (las de UPD3859676
#: iban de 0,07 a 0,99; las buenas, por encima de 0,9).
UMBRAL_DE_LA_CEDULA = 0.9
#: Cuántos años fuera de los del libro se acepta una fecha hallada.
HOLGURA_DE_ANIOS = 1
#: Lo que se copia de la cita en la observación.
LARGO_DE_LA_CITA = 90

_CEDULA_EN_LA_CITA = re.compile(r"(?:C\W{0,2}C|C[EÉ]DULA)\W{0,12}([\d][\d.\s]{3,14}\d)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Llevado:
    """Un dato que el agente llevó a la fila, o que dejó en duda."""

    sesion: int
    campo: str
    valor: str
    pagina: int
    cita: str

    def como_dict(self) -> dict:
        return {"sesion": self.sesion, "campo": self.campo, "valor": self.valor, "pagina": self.pagina, "cita": self.cita}


@dataclass
class LoHallado:
    """Lo que hizo el agente en un documento: lo que llevó y lo que dejó en duda."""

    llevados: list[Llevado] = field(default_factory=list)
    en_duda: list[Llevado] = field(default_factory=list)

    def como_dict(self) -> dict:
        return {
            "llevados": len(self.llevados),
            "en_duda": len(self.en_duda),
            "detalle": [{**llevado.como_dict(), "estado": "llevado"} for llevado in self.llevados]
            + [{**duda.como_dict(), "estado": "en duda"} for duda in self.en_duda],
        }


def _fecha_del_valor(valor: str) -> date | None:
    try:
        return datetime.strptime(valor.strip(), "%d-%m-%Y").date()
    except (ValueError, AttributeError):
        return None


def fecha_confirmada(hallado: Mapping[str, Any]) -> date | None:
    """La fecha que halló el buscador, si la lectura de su cita dice la misma; ``None`` si no."""
    valor = _fecha_del_valor(str(hallado.get("valor") or ""))
    if valor is None:
        return None
    segunda, _como = fecha_de_grado_y_como(str(hallado.get("cita") or ""))
    return valor if segunda == valor else None


def cedula_confirmada(hallado: Mapping[str, Any]) -> str | None:
    """La cédula que halló el buscador, si es segura y su cita la trae tras «C.C.»; ``None`` si no."""
    cifras = re.sub(r"\D", "", str(hallado.get("valor") or ""))
    if not 5 <= len(cifras) <= 11 or float(hallado.get("probabilidad") or 0) < UMBRAL_DE_LA_CEDULA:
        return None
    en_la_cita = {re.sub(r"\D", "", m.group(1)) for m in _CEDULA_EN_LA_CITA.finditer(str(hallado.get("cita") or ""))}
    return cifras if cifras in en_la_cita else None


def _cita(hallado: Mapping[str, Any]) -> str:
    texto = " ".join(str(hallado.get("cita") or "").split())
    return texto if len(texto) <= LARGO_DE_LA_CITA else f"{texto[:LARGO_DE_LA_CITA]}…"


def _anios_del_libro(lecturas: Sequence[Any]) -> tuple[int, int] | None:
    anios = [lectura.acta.fecha.year for lectura in lecturas if getattr(lectura.acta, "fecha", None)]
    if not anios:
        return None
    return min(anios) - HOLGURA_DE_ANIOS, max(anios) + HOLGURA_DE_ANIOS


def _hallados(parametros: Mapping[int, Sequence[Mapping[str, Any]]], lectura: Any, campo: str) -> list[tuple[int, Mapping]]:
    tramo = lectura.tramo
    return [
        (pagina, hallado)
        for pagina in range(tramo.desde, tramo.hasta + 1)
        for hallado in parametros.get(pagina, ()) or ()
        if hallado.get("parametro") == campo
    ]


def llevar_lo_hallado(lecturas: Sequence[Any], parametros: Mapping[int, Sequence[Mapping[str, Any]]]) -> LoHallado:
    """Lleva a cada acta la fecha y la cédula que el buscador halló en sus hojas y otra lectura confirma.

    Sólo llena lo vacío: lo que la fila ya trae no se toca. ``lecturas`` son
    las del documento (``tramo`` con ``desde``/``hasta``, ``acta`` con
    ``fecha`` y ``cedula``, ``razonado``); ``parametros``, los de cada hoja.
    """
    resultado = LoHallado()
    if not parametros:
        return resultado
    anios = _anios_del_libro(lecturas)
    for sesion, lectura in enumerate(lecturas, start=1):
        if getattr(lectura.tramo, "ceremonia", False):
            continue
        acta = lectura.acta
        if acta.fecha is None and not getattr(lectura, "fecha_parcial", None) and not getattr(
            lectura, "fecha_descartada", None
        ):
            _llevar_la_fecha(lectura, sesion, _hallados(parametros, lectura, "fecha"), anios, resultado)
        if not getattr(lectura.acta, "cedula", None):
            _llevar_la_cedula(lectura, sesion, _hallados(parametros, lectura, "cedula"), resultado)
    return resultado


def _llevar_la_fecha(lectura: Any, sesion: int, hallados: list, anios: tuple[int, int] | None, resultado: LoHallado) -> None:
    if not hallados:
        return
    valores = {str(hallado.get("valor")) for _pagina, hallado in hallados}
    confirmadas = {(pagina, fecha_confirmada(hallado), id(hallado)) for pagina, hallado in hallados}
    pagina, hallado = hallados[0]
    fechas = {fecha for _p, fecha, _i in confirmadas if fecha is not None}
    fecha = next(iter(fechas)) if len(valores) == 1 and len(fechas) == 1 else None
    if fecha is not None and anios is not None and not anios[0] <= fecha.year <= anios[1]:
        fecha = None
    if fecha is None:
        resultado.en_duda.append(Llevado(sesion, "fecha", ", ".join(sorted(valores)), pagina, _cita(hallado)))
        lectura.razonado.append(
            f"el buscador halló la fecha {' o '.join(sorted(valores))} en la hoja {pagina} («{_cita(hallado)}») "
            "pero otra lectura no la confirma: revísela en el papel"
        )
        return
    lectura.acta = replace(lectura.acta, fecha=fecha)
    texto = fecha.strftime("%d-%m-%Y")
    resultado.llevados.append(Llevado(sesion, "fecha", texto, pagina, _cita(hallado)))
    lectura.razonado.append(
        f"la fecha {texto} la halló el buscador en la hoja {pagina} («{_cita(hallado)}») "
        "y la confirmó la lectura de la frase"
    )


def _llevar_la_cedula(lectura: Any, sesion: int, hallados: list, resultado: LoHallado) -> None:
    seguras = [(pagina, hallado) for pagina, hallado in hallados if cedula_confirmada(hallado)]
    if not seguras:
        return
    cedulas = {cedula_confirmada(hallado) for _pagina, hallado in seguras}
    pagina, hallado = seguras[0]
    if len(cedulas) != 1:
        resultado.en_duda.append(Llevado(sesion, "cedula", ", ".join(sorted(cedulas)), pagina, _cita(hallado)))
        lectura.razonado.append(
            f"el buscador halló las cédulas {' y '.join(sorted(cedulas))} en las hojas del acta: revísela en el papel"
        )
        return
    cedula = next(iter(cedulas))
    lectura.acta = replace(lectura.acta, cedula=cedula)
    resultado.llevados.append(Llevado(sesion, "cedula", cedula, pagina, _cita(hallado)))
    lectura.razonado.append(
        f"la cédula {cedula} la halló el buscador en la hoja {pagina} («{_cita(hallado)}») tras «C.C.»"
    )
