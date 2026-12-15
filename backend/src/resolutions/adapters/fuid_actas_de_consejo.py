"""El FUID de las actas de consejo: una fila por acta, en el FO-GD-008.

Hasta el 2026-10-29 las actas de consejo iban en un Excel propio, con su
resumen. Ese día el operador pidió el mismo FUID para todas las habilidades
(«estandarízame todas esas habilidades»), y para las actas de consejo, una fila
por acta:

* **Nombre o asunto**: «ACTA DE CONSEJO DE FACULTAD - ORDINARIA», con el
  consejo que diga el papel: académico, superior o, si no dice, de facultad.
  Desde el 2026-11-09, seguido del resumen del acta, que nombra a las personas
  que menciona: «… - ORDINARIA - El Consejo de Facultad… sesionó…». Sin el
  número del acta desde el 2026-11-11: va sólo en el consecutivo.
* **Consecutivo inicial y final**: el número del acta, «022».
* **Fechas extremas**: la de la sesión en las dos, «17/12/2012».
* **Caja** y **carpeta**: «00C003284» y «UPD3859771», de dónde está el PDF.
* **No. de folios** y **No. de folios SIAR**: cuántos folios tiene el acta.
* **Notas**: el folio inicial y el final escritos a mano, si se leyeron, y lo
  que no se pudo leer.

Del 2026-10-31 al 2026-11-09 llevó además, a la derecha del formato, **ACTA #**,
**OBJETIVO / RESUMEN** y las **páginas del PDF**. El operador las quitó al
poner el resumen en el asunto: «un FUID limpio, manejando el original».
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from ..application.fuid import VACIO, FuidRow
from ..domain.acta_consejo import organo_de_la_fila, serie_del_acta, sin_cortes
from .fuid_actas_de_grado import NO_LEIDO, ubicacion


def _fecha(fecha: object) -> str:
    """«17-12-2012» de la fila a «17/12/2012», como las demás fechas del FUID."""
    texto = str(fecha or "")
    if re.fullmatch(r"\d{2}-\d{2}-\d{4}", texto):
        return texto.replace("-", "/")
    return NO_LEIDO


def _entero(valor: object) -> int | None:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) else None


def asunto_del_acta(fila: Mapping[str, object]) -> str:
    """«ACTA DE CONSEJO DE FACULTAD - ORDINARIA», sin el número del acta.

    El número va en el consecutivo inicial y final, que es su columna; en el
    asunto lo quitó el operador el 2026-11-11: «que quede sin el número de
    acta», «ACTA DE CONSEJO DE FACULTAD - EXTRAORDINARIA - El Consejo…».
    Es también el comienzo del nombre de su PDF (``serie_del_acta``, 2026-11-13).

    El acta de otro órgano, el que dice el nombre del libro: «ACTA DE CONSEJO
    DIRECTIVO», «ACTA DE COMITE DE EDUCACION MEDICA» (el operador, 2026-11-30).
    """
    serie = serie_del_acta(str(fila.get("acta") or ""))
    if organo := organo_de_la_fila(str(fila.get("organo") or "") or None, str(fila.get("archivo") or "")):
        return f"ACTA DE {organo}" + (" - EXTRAORDINARIA" if "EXTRAORDINARI" in serie else "")
    return serie


def asunto_con_resumen(fila: Mapping[str, object], resumen: str | None = None) -> str:
    """«ACTA DE CONSEJO DE FACULTAD - ORDINARIA - El Consejo de Facultad… sesionó…».

    El operador, 2026-11-09: el asunto es el acta, su sesión y su resumen, con
    el nombre de las personas que menciona. Sin resumen -- «Solo OCR» -- el
    asunto queda sin él, no con un «- N/A» al final.

    Sin resumen, «ACTA DE CONSEJO DE FACULTAD - ORDINARIA» es un nombre simple
    -- el mismo en todas las filas de la caja --: el asunto es entonces el
    nombre de su PDF, con su número, su fecha y, si no hay número, sus páginas
    (``nombre_del_acta_de_consejo``, el operador, 2026-11-28: «nunca un nombre
    genérico»). Con resumen sigue sin el número, como pidió el 2026-11-11.
    """
    from ..application.acta_consejo import nombre_del_acta_de_consejo

    asunto = asunto_del_acta(fila)
    resumen = _resumen(fila.get("resumen")) if resumen is None else resumen
    if resumen != NO_LEIDO:
        # El resumen dice de qué trató esa sesión: con él no es un nombre simple.
        return f"{asunto} - {resumen}"
    return nombre_del_acta_de_consejo(
        fila.get("acta"),
        fila.get("numero"),
        fila.get("fecha"),
        (fila.get("pagina_inicial"), fila.get("pagina_final")),
        libro=fila.get("archivo"),
        organo=fila.get("organo"),
    )


def folios_del_acta(fila: Mapping[str, object]) -> tuple[int | None, int | None]:
    """«No. de Folios» y «No. de Folios SIAR» del acta: sus hojas, y las páginas de su PDF.

    «Folios SIAR» son las páginas escaneadas (la opción B del operador,
    2026-10-30), las mismas que dice el acta de grado. El acta de consejo
    copiaba en las dos los folios de la esquina, y una esquina mal leída
    -- «folio 6 a 15» en un PDF de 7 páginas -- daba 10 folios donde caben
    7 (UPD3859712, auditoría de la carpeta 13, 2026-12-15). Más folios que
    páginas es imposible: entonces, las páginas. Menos sí se deja: el PDF
    puede traer hojas sin folio. Sin páginas en la fila, lo leído en las dos.
    """
    folios = _entero(fila.get("folios"))
    desde, hasta = _entero(fila.get("pagina_inicial")), _entero(fila.get("pagina_final"))
    if desde is None or hasta is None or hasta < desde:
        return folios, folios
    paginas = hasta - desde + 1
    if folios is None or folios > paginas:
        folios = paginas
    return folios, paginas


def fila_del_fuid(fila: Mapping[str, object]) -> FuidRow:
    """La fila del FUID de un acta. El número de orden lo pone quien junta las filas."""
    caja, upd = ubicacion(str(fila.get("carpeta") or ""), str(fila.get("archivo") or ""))
    numero = str(fila.get("numero") or "").strip()
    fecha = _fecha(fila.get("fecha"))
    folios, folios_siar = folios_del_acta(fila)
    resumen = _resumen(fila.get("resumen"))
    notas = []
    inicial, final = _entero(fila.get("folio_inicial")), _entero(fila.get("folio_final"))
    if inicial is not None and final is not None:
        notas.append(f"folios {inicial} a {final}" if final != inicial else f"folio {inicial}")
    if fila.get("observaciones"):
        notas.append(str(fila["observaciones"]))
    # D/E vacíos si no hay número (lo pide el operador para FUID limpio)
    consecutivo = numero if numero else VACIO
    return FuidRow(
        orden=0,
        asunto=asunto_con_resumen(fila, resumen),
        codigo_trd="",
        consecutivo_inicial=consecutivo,
        consecutivo_final=consecutivo,
        fecha_inicial=fecha,
        fecha_final=fecha,
        caja=caja,
        carpeta=upd,
        tomo="",
        otro="",
        folios=folios if folios else NO_LEIDO,  # type: ignore[arg-type]
        folios_siar=folios_siar if folios_siar else NO_LEIDO,  # type: ignore[arg-type]
        soporte="",
        frecuencia="",
        notas="; ".join(notas),
        pagina_inicial=fila.get("pagina_inicial"),  # type: ignore[arg-type]
    )


def _resumen(valor: object) -> str:
    """El resumen del acta, sin «…» al final (``sin_cortes``); N/A si no lo hay: con «Solo OCR» no se escribe.

    También los resúmenes ya guardados en una entrega de antes del 2026-11-09.
    """
    texto = sin_cortes(" ".join(str(valor or "").split()))
    return texto or NO_LEIDO
