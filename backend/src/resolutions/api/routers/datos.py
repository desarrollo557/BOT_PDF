"""La Revisión por campo: el operador confirma o corrige cada dato dudoso, y el agente lo aprende (2026-11-28).

El operador (2026-11-28) eligió qué le enseña al agente que aprende: «nombres,
cédulas, fechas y números de acta, folios y RE». Hasta hoy la Revisión sólo
dejaba corregir el nombre (``nombres.py``) y el RE (``radicados.py``); aquí
caben todos, con un contrato que la pantalla usa igual para cada uno:

* ``GET /api/jobs/{job}/datos-por-revisar``: los datos dudosos del trabajo. Del
  nombre, lo que la Revisión de nombres ya enseñaba (``por_mirar``); de la
  cédula, la fecha, el número del acta y el folio, lo que ya anotan sus filas
  -- la cola de Revisión, sus observaciones, la integridad de los datos y el
  revisor de fechas --; del RE, lo que la Revisión del RE ya enseñaba.
* ``GET /api/jobs/{job}/datos/{n}/{campo}/recorte.jpg``: dónde está escrito.
* ``GET /api/datos-por-revisar``: los de los trabajos que ya no están en
  memoria -- tras un reinicio, o los que la corrida sacó de ella --, también
  los que sólo tienen dudas de cédula, fecha o folio.
* ``PUT /api/jobs/{job}/datos/{n}/{campo}`` con ``{"valor", "confirmar"}``:
  aplica el valor a la fila, al PDF si su nombre lo lleva, al FUID, al destino
  y a la constancia -- como siempre hizo el nombre --, y deja la **verdad** en
  la memoria de lecturas (``domain/aprendizaje.py``). El nombre y la cédula van
  además al padrón.

``n`` es el número de la fila en el trabajo -- el de la Revisión de nombres
(``filas_de_personas``) -- y, en el RE, el del documento en su inventario: el
dato se nombra por la pareja ``(n, campo)``. Los endpoints viejos de nombres y
del RE siguen y, por dentro, pasan por aquí.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import unicodedata
from datetime import UTC, date, datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from ...adapters.renglon_del_nombre import recorte_del_nombre
from ...domain.aprendizaje import (
    CAMPOS,
    CEDULA,
    FECHA,
    FOLIO,
    NOMBRE,
    NUMERO,
    OPERADOR_CONFIRMO,
    OPERADOR_CORRIGIO,
    RE,
    Verdad,
    con_el_dato_cambiado,
    libro_de,
    normalizar,
    validar,
)
from ...domain.historia_academica import HISTORIA_ACADEMICA, Ficha
from ...domain.padron import (
    CONFIRMADO_POR_EL_OPERADOR,
    CORREGIDO_POR_EL_OPERADOR,
    DEL_OPERADOR,
    IndiceDelPadron,
    Persona,
    cedula_de_persona,
    nombre_de_persona,
)
from ...domain.revision_de_nombres import con_el_nombre_cambiado, por_mirar
from ..contexto import Ctx
from ..errores import explicar_fallo
from ..identidad import Quien, exigir_identificado
from . import nombres, radicados

logger = logging.getLogger(__name__)

router = APIRouter()

#: Las claves de la fila que lleva cada campo, además del nombre. Una fila sin
#: ninguna de ellas no tiene ese dato: no se enseña ni se corrige.
CLAVES_DE_LA_FILA = {
    CEDULA: ("cedula",),
    FECHA: ("fecha",),
    NUMERO: ("numero", "acta"),
    FOLIO: ("folio_inicial", "folio_final"),
}
#: Cómo se dice cada campo en una observación de la fila.
EN_LA_FILA = {CEDULA: "cédula", FECHA: "fecha", NUMERO: "número del acta", FOLIO: "folio"}
#: Dónde se mira cada dato en la hoja de un acta, en fracción de su alto: la
#: fecha y el número van en el encabezado, el folio en la esquina de arriba.
#: Lo que no tiene franja se enseña en la hoja entera.
FRANJAS_DEL_ACTA = {FECHA: ((0.0, 0.3),), NUMERO: ((0.0, 0.3),), FOLIO: ((0.0, 0.15),)}
#: A cuántos puntos se recorta una franja, y la hoja entera sin franja conocida.
PPP_DE_LA_FRANJA = 150
PPP_DE_LA_HOJA = 100
#: Lo que dice una cola o una observación de cada campo, sin tildes y en minúsculas.
_DE_CADA_CAMPO = {
    CEDULA: re.compile(r"cedula|identificacion|tarjeta de identidad|libreta militar"),
    FECHA: re.compile(r"\bfecha"),
    NUMERO: re.compile(r"numero (del |de )?acta|el numero del acta|\bacta (no|n)\.? ?\d"),
    FOLIO: re.compile(r"\bfolio"),
}
#: Lo que hace de una observación una duda: pide mirarla, o no se pudo leer.
#: «no casa» es la fecha del manuscrito que no casa con el orden del libro
#: (``acta_consejo.FECHA_FUERA_DEL_ORDEN``, 2026-11-28).
_ES_DUDA = re.compile(
    r"revis|no se ley|no se pud|dudos|\bduda|no cuadra|no casa|mirel|no se entend|no coincide|se leyo distint"
    r"|no se confirm"
)
#: La gravedad de la integridad de los datos que se enseña, y sus campos.
_GRAVEDADES = ("duda", "error")
_DE_LA_INTEGRIDAD = {"identificacion": CEDULA, "fechas": FECHA}
#: El número tras «No.» en el encabezado del acta: «ACTA DE GRADO No. 01/05».
_NUMERO_DEL_ENCABEZADO = re.compile(r"\bNo\.\s*(\S.*)$")
#: La habilidad de un informe de actas, historias, nóminas y certificados.
HABILIDAD_DEL_INFORME = nombres.HABILIDAD_DEL_INFORME


def _plano(texto: object) -> str:
    return unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode().lower()


# -- lo que vale cada campo en una fila -----------------------------------------------------


def tiene_el_campo(fila: dict, campo: str) -> bool:
    """Si la fila lleva ese dato: el nombre, si es de una persona; los demás, si traen su clave."""
    if campo == NOMBRE:
        return bool(fila.get("nombre") or fila.get("revision_del_nombre"))
    return any(clave in fila for clave in CLAVES_DE_LA_FILA.get(campo, ()))


def valor_en_la_fila(fila: dict, campo: str) -> str | None:
    """Lo que la fila dice hoy de ese dato, como lo enseña la pantalla; ``None`` si no lo trae."""
    if campo == NOMBRE:
        return fila.get("nombre") or None
    if campo == CEDULA:
        return normalizar(CEDULA, fila.get("cedula")) or None
    if campo == FECHA:
        return normalizar(FECHA, fila.get("fecha")) or None
    if campo == NUMERO:
        if encabezado := _NUMERO_DEL_ENCABEZADO.search(str(fila.get("acta") or "")):
            return encabezado.group(1).strip()
        numero = fila.get("numero")
        return str(numero).strip() if numero not in (None, "", "N/A") else None
    if campo == FOLIO:
        inicial, final = fila.get("folio_inicial"), fila.get("folio_final")
        if inicial in (None, "", "N/A"):
            return None
        return f"{inicial}-{final}" if final not in (None, "", "N/A", inicial) else str(inicial)
    return None


def _cambios(fila: dict, campo: str, nuevo: str) -> dict:
    """Las claves de la fila que cambian para dejar ese dato, en la forma en que la fila las guarda."""
    if campo == CEDULA:
        return {"cedula": nuevo}
    if campo == FECHA:
        # La fila guarda la fecha con guiones, «03-03-2005», que es lo que lee
        # su FUID; si ya la traía con otra raya, con esa.
        viejo = str(fila.get("fecha") or "")
        raya = hallada.group(1) if (hallada := re.match(r"^\d{2}([-/.])\d{2}\1\d{4}$", viejo)) else "-"
        return {"fecha": nuevo.replace("/", raya)}
    if campo == NUMERO:
        cambios: dict = {}
        if "numero" in fila or not fila.get("acta"):
            cambios["numero"] = int(nuevo) if isinstance(fila.get("numero"), int) and nuevo.isdigit() else nuevo
        if encabezado := _NUMERO_DEL_ENCABEZADO.search(str(fila.get("acta") or "")):
            acta = str(fila["acta"])
            cambios["acta"] = acta[: encabezado.start(1)] + nuevo
        return cambios
    if campo == FOLIO:
        desde, _, hasta = nuevo.partition("-")
        return {"folio_inicial": int(desde), "folio_final": int(hasta or desde)}
    return {}


# -- lo que está por revisar ----------------------------------------------------------------


def _paginas_de(fila: dict) -> range:
    inicial = int(fila.get("pagina_inicial") or 0)
    final = int(fila.get("pagina_final") or inicial + max(1, int(fila.get("folios") or 1)) - 1)
    return range(inicial, max(inicial, final) + 1)


def _menciona_la_fila(texto: str, fila: dict) -> bool:
    """Si un motivo habla de la persona de esa fila: por su cédula o por dos palabras de su nombre."""
    plano = _plano(texto).upper()
    if (cedula := normalizar(CEDULA, fila.get("cedula"))) and cedula in re.sub(r"(?<=\d)[.\s](?=\d)", "", plano):
        return True
    palabras = {palabra for palabra in normalizar(NOMBRE, fila.get("nombre")).split() if len(palabra) >= 3}
    return len(palabras & set(re.findall(r"[A-Z]+", plano))) >= 2


def campos_del_motivo(motivo: str) -> list[str]:
    """Los campos de los que habla un motivo de la cola o una observación."""
    plano = _plano(motivo)
    return [campo for campo, patron in _DE_CADA_CAMPO.items() if patron.search(plano)]


def _es_del_nombre_o_del_re(motivo: str) -> bool:
    from ..correccion_del_re import es_aviso_del_re

    return any(duda in motivo for duda in nombres.DUDAS_DEL_NOMBRE) or es_aviso_del_re(motivo)


def _revisado_por_el_operador(fila: dict, campo: str) -> bool:
    estado = ((fila.get("revision_de_los_datos") or {}).get(campo) or {}).get("estado")
    return estado in DEL_OPERADOR


def _por_pagina(entradas: object) -> dict[object, list[dict]]:
    """Las entradas de la cola o los hallazgos, por su página: un libro trae miles de filas."""
    salida: dict[object, list[dict]] = {}
    for entrada in entradas or []:
        if isinstance(entrada, dict):
            salida.setdefault(entrada.get("page", entrada.get("pagina")), []).append(entrada)
    return salida


def _dudas_de_la_fila(
    fila: dict, compartida: bool, cola: dict[object, list[dict]], hallazgos: dict[object, list[dict]]
) -> dict[str, list[str]]:
    """Los motivos de duda de cada campo de una fila de actas, de lo que ya anotó el trabajo."""
    dudas: dict[str, list[str]] = {}

    def anotar(campo: str, motivo: str) -> None:
        if tiene_el_campo(fila, campo) and not _revisado_por_el_operador(fila, campo):
            suyos = dudas.setdefault(campo, [])
            if motivo and motivo not in suyos:
                suyos.append(motivo)

    for entrada in (entrada for pagina in _paginas_de(fila) for entrada in cola.get(pagina, [])):
        motivo = str(entrada.get("reason") or "")
        if _es_del_nombre_o_del_re(motivo) or (compartida and not _menciona_la_fila(motivo, fila)):
            continue
        for campo in campos_del_motivo(motivo):
            anotar(campo, motivo)
    for parte in str(fila.get("observaciones") or "").split(";"):
        parte = parte.strip()
        if not parte or "por el operador" in parte or not _ES_DUDA.search(_plano(parte)):
            continue
        for campo in campos_del_motivo(parte):
            if campo != NOMBRE:
                anotar(campo, parte)
    archivo = fila.get("archivo_generado")
    for hallazgo in hallazgos.get(fila.get("pagina_inicial"), []):
        campo = _DE_LA_INTEGRIDAD.get(str(hallazgo.get("campo") or ""))
        documento = hallazgo.get("documento")
        # La integridad nombra el documento por su PDF o, sin él, por sus páginas.
        de_otro = archivo and documento not in (archivo, None) and not str(documento).startswith("pág")
        if campo is None or hallazgo.get("gravedad") not in _GRAVEDADES or de_otro:
            continue
        anotar(campo, str(hallazgo.get("texto") or ""))
    return dudas


def _lecturas(textos: object) -> list[dict]:
    """Las lecturas como las enseña la pantalla: {motor, texto}."""
    if isinstance(textos, dict):
        return [{"motor": str(motor), "texto": str(texto)} for motor, texto in textos.items() if texto]
    return [
        {"motor": f"lectura {numero}", "texto": str(texto)}
        for numero, texto in enumerate(dict.fromkeys(t for t in textos or [] if t), start=1)
    ]


def _motivo_del_nombre(fila: dict, cola: dict[object, list[dict]]) -> str:
    revision = fila.get("revision_del_nombre") or {}
    pagina = revision.get("pagina_de_la_ficha") or fila.get("pagina_inicial")
    for entrada in cola.get(pagina, []):
        motivo = str(entrada.get("reason") or "")
        if any(duda in motivo for duda in nombres.DUDAS_DEL_NOMBRE):
            return motivo
    if revision.get("motivo"):
        # El que dejó quien lo puso a mirar (2026-12-01): el acta de un solo
        # alumno con su nombre sin confirmar o sin encontrar
        # (``_el_nombre_obligatorio``, ``_fila_de_grado``), o lo que la IA leyó
        # en el renglón del formato (``_con_lo_leido_en_el_renglon_del_formato``).
        return str(revision["motivo"])
    if revision.get("estado") == "corregido":
        # Lo cambió la máquina -- la IA mirando el renglón, o el padrón --: la
        # pantalla lo distingue de una duda por cómo empieza.
        leido = revision.get("leido")
        return "Corregido por la máquina" + (f"; se leyó «{leido}»" if leido else "")
    return "el nombre no se confirmó entre sus lecturas"


def datos_por_revisar(report: dict, padron: IndiceDelPadron | None = None) -> list[dict]:
    """Los datos dudosos de un informe, en la forma del contrato de ``datos-por-revisar``.

    Los de cada fila por su número, campo a campo; después los RE de cada
    documento por su número en el inventario.
    """
    datos: list[dict] = []
    filas = nombres.filas_de_personas(report)
    de_actas = len(report.get("inventario_actas") or [])
    cola = _por_pagina(report.get("review_queue"))
    hallazgos = _por_pagina((report.get("integridad_de_los_datos") or {}).get("hallazgos"))
    por_pagina: dict[object, int] = {}
    for fila in filas[:de_actas]:
        if isinstance(fila, dict):
            por_pagina[fila.get("pagina_inicial")] = por_pagina.get(fila.get("pagina_inicial"), 0) + 1
    for n, fila in enumerate(filas, start=1):
        if not isinstance(fila, dict):
            continue
        del_fuid = n > de_actas
        archivo = nombres._archivo_de(fila, del_fuid)
        if por_mirar(fila):
            revision = fila.get("revision_del_nombre") or {}
            datos.append({
                "n": n,
                "campo": NOMBRE,
                "pagina": revision.get("pagina_de_la_ficha") or fila.get("pagina_inicial"),
                "leido": fila.get("nombre"),
                # La lectura cruda de antes de corregirla va con las demás.
                "lecturas": _lecturas([revision.get("leido"), *(revision.get("lecturas") or [])]),
                "ia": revision.get("de_la_ia"),
                "candidatos": [str(c) for c in revision.get("padron") or []],
                "motivo": _motivo_del_nombre(fila, cola),
                "archivo": archivo,
                **_seguridad(fila, NOMBRE),
            })
        if del_fuid:
            # Una fila del FUID ya hecho (diplomas, matrículas): sólo su nombre.
            continue
        compartida = por_pagina.get(fila.get("pagina_inicial"), 0) > 1
        dudas = _dudas_de_la_fila(fila, compartida, cola, hallazgos)
        for campo, motivos in _dudas_de_la_certeza(fila, ya=bool(por_mirar(fila))).items():
            if campo == NOMBRE:
                datos.append({
                    "n": n,
                    "campo": NOMBRE,
                    "pagina": fila.get("pagina_inicial"),
                    "leido": fila.get("nombre"),
                    "lecturas": [],
                    "ia": None,
                    "candidatos": [],
                    "motivo": "; ".join(motivos),
                    "archivo": archivo,
                    **_seguridad(fila, NOMBRE),
                })
            else:
                dudas[campo] = [*dudas.get(campo, []), *motivos]
        for campo in _confirmados_por_el_bot(fila):
            dudas.pop(campo, None)
        for campo, motivos in dudas.items():
            revisada = (fila.get("revision_de_los_datos") or {}).get(campo) or {}
            leido = valor_en_la_fila(fila, campo)
            candidatos: list[str] = []
            if campo == CEDULA and padron is not None and fila.get("nombre"):
                candidatos = [
                    persona.cedula
                    for persona in padron.parecidos(fila.get("nombre"))
                    if persona.cedula and persona.cedula != leido
                ]
            datos.append({
                "n": n,
                "campo": campo,
                "pagina": fila.get("pagina_inicial"),
                "leido": leido,
                "lecturas": _lecturas(revisada.get("lecturas")),
                "ia": revisada.get("de_la_ia"),
                "candidatos": list(dict.fromkeys(candidatos)),
                "motivo": "; ".join(motivos),
                "archivo": archivo,
                **_seguridad(fila, campo),
            })
    datos += _res_por_revisar(report)
    return datos


def _campos_de_la_certeza(fila: dict) -> dict:
    campos = (fila.get("certeza") or {}).get("campos") if isinstance(fila.get("certeza"), dict) else None
    return campos if isinstance(campos, dict) else {}


def _dudas_de_la_certeza(fila: dict, *, ya: bool) -> dict[str, list[str]]:
    """Lo que la lectura probabilística manda a la Revisión (2026-12-02).

    * **La muestra de control**: un dato que el bot dio por seguro va igual a
      la Revisión; lo que diga el operador mide su error real.
    * **Lo que decide solo y no confirmó**: el dato cuya autonomía certificó el
      entrenador (o con la certeza «activa») y que quedó en duda.

    ``ya``: el nombre ya está en la Revisión por su propia regla.
    """
    salida: dict[str, list[str]] = {}
    for campo, dato in _campos_de_la_certeza(fila).items():
        if not isinstance(dato, dict) or (campo == NOMBRE and ya):
            continue
        porcentaje = round(100 * float(dato.get("probabilidad") or 0))
        if dato.get("control"):
            salida.setdefault(campo, []).append(
                f"Muestra de control: el bot lo dio por seguro ({porcentaje} %). "
                "Confírmelo o corríjalo: así mide su propio error"
            )
        elif dato.get("modo") == "activa" and dato.get("estado") in ("revision", "segunda mirada") and campo != NOMBRE:
            salida.setdefault(campo, []).append(f"Seguridad {porcentaje} %: {dato.get('motivo') or 'sin confirmar'}")
    return salida


def _confirmados_por_el_bot(fila: dict) -> list[str]:
    """Los datos que el bot decide solo y confirmó: ya no esperan a la Revisión (salvo la muestra de control)."""
    return [
        campo
        for campo, dato in _campos_de_la_certeza(fila).items()
        if isinstance(dato, dict)
        and dato.get("modo") == "activa"
        and dato.get("estado") == "confirmado"
        and not dato.get("control")
        and campo != NOMBRE
    ]


def _seguridad(fila: dict, campo: str) -> dict:
    """El porcentaje del dato y sus alternativas, de la lectura probabilística de la fila (2026-12-02).

    Sólo si la fila lo trae (``FilaDeActa.certeza``): ``seguridad`` de 0 a 1 y
    las otras lecturas posibles con la suya. Los informes de antes no lo traen.
    """
    decision = ((fila.get("certeza") or {}).get("campos") or {}).get(campo)
    if not isinstance(decision, dict):
        return {}
    return {
        "seguridad": decision.get("probabilidad"),
        "alternativas": [
            {"valor": str(a.get("valor")), "probabilidad": a.get("probabilidad")}
            for a in decision.get("alternativas") or []
            if isinstance(a, dict) and a.get("valor")
        ],
    }


def hay_datos_por_revisar(report: dict) -> bool:
    """Si al trabajo le queda algún dato por mirar: con alguno, se guarda para la Revisión."""
    try:
        return bool(datos_por_revisar(report))
    except Exception:  # noqa: BLE001 - un informe raro no impide guardar lo demás
        logger.debug("no se pudieron contar los datos por revisar", exc_info=True)
        return False


def _res_por_revisar(report: dict) -> list[dict]:
    """Los RE por confirmar de cada documento: su aviso en la cola o la decisión del agente por auditar."""
    from ...domain.nombre_oficial import re_del_archivo
    from ..correccion_del_re import es_aviso_del_re

    datos = []
    cola = [entrada for entrada in report.get("review_queue") or [] if isinstance(entrada, dict)]
    evidencia = (report.get("evidencia") or {}).get("re") or {}
    for n, item in enumerate(radicados._items(report), start=1):
        hojas = list(item.get("page_numbers") or [])
        if not hojas:
            continue
        motivos = [
            str(entrada.get("reason"))
            for entrada in cola
            if entrada.get("page") in hojas and es_aviso_del_re(str(entrada.get("reason") or ""))
        ]
        decisiones = [
            decision
            for decision in report.get("decisiones_del_agente") or []
            if isinstance(decision, dict)
            and set(decision.get("paginas") or [decision.get("page")]) & set(hojas)
            and radicados.por_auditar(decision)
        ]
        if not motivos and not decisiones:
            continue
        hallazgo = next((evidencia[str(hoja)] for hoja in hojas if isinstance(evidencia.get(str(hoja)), dict)), {})
        candidatos = [str(c.get("valor")) for c in hallazgo.get("candidatos") or [] if isinstance(c, dict) and c.get("valor")]
        for decision in decisiones:
            candidatos += [str(opcion) for opcion in decision.get("opciones") or [] if opcion]
            regla, confianza = decision.get("regla") or "", decision.get("confianza") or ""
            motivos.append(f"{regla} ({confianza}): {decision.get('por_que') or ''}".strip())
        lecturas = {}
        if hallazgo.get("valor_original"):
            lecturas[", ".join(hallazgo.get("lectores") or []) or "lectura"] = str(hallazgo["valor_original"])
        archivo = str(item.get("file_name") or "") or None
        datos.append({
            "n": n,
            "campo": RE,
            "pagina": next((d.get("page") for d in decisiones if d.get("page")), None) or hallazgo.get("pagina") or min(hojas),
            "leido": re_del_archivo(Path(archivo).name if archivo else None) or next((d.get("valor") for d in decisiones if d.get("valor")), None),
            "lecturas": _lecturas(lecturas),
            "ia": None,
            "candidatos": list(dict.fromkeys(candidatos)),
            "motivo": "; ".join(dict.fromkeys(motivo for motivo in motivos if motivo)),
            "archivo": archivo,
        })
    return datos


# -- el trabajo, la fila y el recorte -------------------------------------------------------------


def _el_trabajo(ctx, job_id: str):
    """El trabajo en memoria o, si ya no está, el que se guardó para la Revisión de nombres o la del RE."""
    job = ctx.registry.get(job_id)
    if job is not None and job.report:
        return job
    guardado = nombres._trabajo_guardado(ctx, job_id) or radicados._trabajo_guardado(ctx, job_id)
    if guardado is None:
        raise HTTPException(status_code=404, detail="Ese trabajo ya no está en la pantalla.")
    return guardado


def _la_fila(job, n: int, campo: str) -> tuple[dict, bool]:
    """La fila ``n`` (de 1 en adelante) y si es del FUID ya hecho; 404 si no lleva ese dato."""
    filas = nombres.filas_de_personas(job.report)
    fila = filas[n - 1] if 0 < n <= len(filas) else None
    if not isinstance(fila, dict) or not tiene_el_campo(fila, campo):
        raise HTTPException(status_code=404, detail=f"La fila {n} de este trabajo no lleva ese dato.")
    return fila, n > len(job.report.get("inventario_actas") or [])


def _el_documento(job, n: int) -> dict:
    """El documento ``n`` del inventario del trabajo (el del RE)."""
    items = radicados._items(job.report)
    if not 0 < n <= len(items) or not items[n - 1].get("page_numbers"):
        raise HTTPException(status_code=404, detail=f"El trabajo no tiene un documento {n}.")
    return items[n - 1]


def _es_acta(fila: dict) -> bool:
    return "ACTA" in str(fila.get("tipo") or "").upper() or bool(fila.get("acta"))


def recorte_del_dato(ctx, job, n: int, campo: str) -> bytes | None:
    """Dónde está escrito el dato ``(n, campo)``, en un JPEG; ``None`` si no se deja recortar.

    El nombre, su renglón (``nombres.imagen_del_nombre``); la cédula, el mismo
    renglón, que en fichas y actas la lleva al lado; el RE, la hoja del sello;
    la fecha, el número y el folio de un acta, su franja; sin franja conocida,
    la hoja entera a ``PPP_DE_LA_HOJA``. 404 si el PDF ya no está.
    """
    if campo == RE:
        item = _el_documento(job, n)
        hojas = list(item.get("page_numbers") or [])
        decision = next(
            (
                d
                for d in job.report.get("decisiones_del_agente") or []
                if isinstance(d, dict) and d.get("page") in hojas
            ),
            None,
        )
        return radicados.imagen_de_la_hoja(ctx, job, (decision or {}).get("page") or min(hojas))
    fila, del_fuid = _la_fila(job, n, campo)
    if campo in (NOMBRE, CEDULA) and (fila.get("nombre") or fila.get("revision_del_nombre")):
        return nombres.imagen_del_nombre(ctx, job, fila, del_fuid)
    donde = int(fila.get("pagina_inicial") or 1)
    hallado = nombres.pdf_de_la_fila(ctx, job, fila, del_fuid, donde)
    if hallado is None:
        raise HTTPException(status_code=404, detail="El PDF de esta fila ya no está en el servicio.")
    pdf, hoja, _siguiente = hallado
    franjas = FRANJAS_DEL_ACTA.get(campo) if _es_acta(fila) else None
    return recorte_del_nombre(
        pdf,
        hoja,
        None,
        zonas=franjas or ((0.0, 1.0),),
        zonas_de_la_siguiente=(),
        ppp=PPP_DE_LA_FRANJA if franjas else PPP_DE_LA_HOJA,
    )


def _el_campo(campo: str) -> str:
    if campo not in CAMPOS:
        raise HTTPException(status_code=404, detail=f"No hay un dato «{campo}»: son {', '.join(CAMPOS)}.")
    return campo


@router.get("/api/jobs/{job_id}/datos-por-revisar")
async def datos_del_trabajo(ctx: Ctx, job_id: str) -> dict[str, list[dict]]:
    """Los datos dudosos del trabajo, de cada campo, con lo leído, las lecturas, la IA y los candidatos."""
    job = _el_trabajo(ctx, job_id)
    return {"datos": datos_por_revisar(job.report, await _el_padron(ctx))}


@router.get("/api/datos-por-revisar")
async def datos_guardados(ctx: Ctx) -> dict[str, list[dict]]:
    """Los datos por revisar de los trabajos que ya no están en memoria, por trabajo (2026-11-28).

    Los de los trabajos en memoria los pide la pantalla trabajo a trabajo
    (``datos-por-revisar`` de cada uno); éstos son los que se guardaron para la
    Revisión -- de nombres o del RE -- y sin esto se perdían tras un reinicio,
    también los que sólo tienen dudas de cédula, fecha o folio. Cada trabajo
    con ``job_id``, ``documento`` y ``datos`` en la forma de siempre.
    """
    padron = await _el_padron(ctx)
    # Un trabajo puede estar guardado en los dos almacenes: sus informes, juntos.
    guardados: dict[str, tuple[str, dict]] = {}
    for almacen in (getattr(ctx, "nombres_por_revisar", None), getattr(ctx, "re_por_revisar", None)):
        if almacen is None:
            continue
        for entrada in await asyncio.to_thread(almacen.todas):
            job_id = str(entrada.get("job_id") or "")
            vivo = ctx.registry.get(job_id)
            informe = entrada.get("informe")
            if not job_id or (vivo is not None and vivo.report) or not isinstance(informe, dict):
                continue
            documento, antes = guardados.get(job_id, (str(entrada.get("documento") or job_id), {}))
            guardados[job_id] = (documento, {**informe, **antes})
    trabajos = []
    for job_id, (documento, informe) in guardados.items():
        if datos := datos_por_revisar(informe, padron):
            trabajos.append({"job_id": job_id, "documento": documento, "datos": datos})
    return {"trabajos": trabajos}


async def _el_padron(ctx) -> IndiceDelPadron | None:
    if getattr(ctx, "padron", None) is None:
        return None
    try:
        return IndiceDelPadron(await asyncio.to_thread(ctx.padron.personas))
    except Exception:  # noqa: BLE001 - sin padrón, sin candidatos de cédula
        logger.warning("no se pudo leer el padrón para la Revisión por campo", exc_info=True)
        return None


@router.get("/api/jobs/{job_id}/datos/{n}/{campo}/recorte.jpg")
async def recorte(ctx: Ctx, job_id: str, n: int, campo: str) -> Response:
    """El recorte de la zona del dato ``(n, campo)``, para mirarlo sin abrir el PDF."""
    _el_campo(campo)
    job = _el_trabajo(ctx, job_id)
    imagen = await asyncio.to_thread(recorte_del_dato, ctx, job, n, campo)
    if imagen is None:
        raise HTTPException(status_code=404, detail="No se pudo recortar ese dato del PDF.")
    return Response(content=imagen, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.put("/api/jobs/{job_id}/datos/{n}/{campo}")
async def corregir_dato(ctx: Ctx, job_id: str, n: int, campo: str, payload: dict, quien: Quien) -> dict[str, object]:
    """Confirma o corrige el dato ``(n, campo)``: todo lo que lo lleva se mueve junto, y queda en la memoria.

    El cuerpo es ``{"valor": "…", "confirmar": bool}``. Con ``confirmar`` y sin
    valor, se confirma lo que ya tiene. Un valor igual al que tenía es una
    confirmación; uno distinto, una corrección.
    """
    _el_campo(campo)
    return await aplicar_el_dato(
        ctx, job_id, n, campo, str(payload.get("valor") or ""), quien, confirmar=bool(payload.get("confirmar"))
    )


# -- aplicar lo que dijo el operador ---------------------------------------------------------------


#: Lo que se le dice al operador cuando lo que escribió no tiene la forma del campo.
NO_VALE = {
    NOMBRE: "Escriba el nombre completo: al menos dos palabras de tres letras.",
    CEDULA: "Una cédula es sólo cifras, de tres a doce: «49731465».",
    FECHA: "Una fecha es día, mes y año que existan: «03/03/2005».",
    NUMERO: "El número del acta lleva alguna cifra: «12», «01/05».",
    FOLIO: "Un folio es un número, o dos con un guion si el acta ocupa dos: «140», «140-141».",
    RE: "Un RE es «RE» y trece cifras: «RE2310202402908».",
}


async def aplicar_el_dato(
    ctx, job_id: str, n: int, campo: str, texto: str, quien, *, confirmar: bool = False
) -> dict[str, object]:
    """Aplica lo que dijo el operador del dato ``(n, campo)`` y deja la verdad en la memoria de lecturas.

    Devuelve ``{"n", "campo", "valor", "estado", "archivo", "avisos"}``; ``avisos``
    es lo que no se pudo hacer.
    """
    usuario = exigir_identificado(quien)
    if campo == RE:
        return await _aplicar_el_re(ctx, job_id, n, texto, usuario, confirmar=confirmar)
    if campo == NOMBRE:
        job, fila, del_fuid = nombres._trabajo_y_fila(ctx, job_id, n)
    else:
        job = _el_trabajo(ctx, job_id)
        fila, del_fuid = _la_fila(job, n, campo)
        if del_fuid:
            raise HTTPException(
                status_code=422,
                detail="En una fila del FUID ya hecho (diplomas, matrículas) sólo se corrige el nombre.",
            )
    viejo = valor_en_la_fila(fila, campo)
    if confirmar and not texto.strip():
        texto = viejo or ""
    nuevo = validar(campo, texto)
    if nuevo is None:
        raise HTTPException(status_code=422, detail=NO_VALE[campo])
    if campo == NOMBRE:
        confirmacion = nuevo == viejo
    else:
        confirmacion = normalizar(campo, viejo) == normalizar(campo, nuevo)
    estado = CONFIRMADO_POR_EL_OPERADOR if confirmacion else CORREGIDO_POR_EL_OPERADOR
    # Lo que se leyó, antes de cambiarlo: es lo que enseña.
    antes = _lo_leido(fila, campo)
    imagen = await asyncio.to_thread(_recorte_o_nada, ctx, job, n, campo)
    # La certeza que el bot dio a este dato, antes de cambiar la fila: lo que
    # el operador diga ahora la mide y enseña (2026-12-02).
    certeza_antes = dict(fila.get("certeza") or {}) if isinstance(fila.get("certeza"), dict) else None

    hecho = await _aplicar_en_la_fila(ctx, job, fila, del_fuid, n, campo, viejo, nuevo, estado, confirmacion)
    await asyncio.to_thread(_aprender_de_la_revision, ctx, job, certeza_antes, n, campo, nuevo)

    await _anotar_la_verdad(
        ctx,
        Verdad(
            campo=campo,
            valor=nuevo,
            fuente=OPERADOR_CONFIRMO if confirmacion else OPERADOR_CORRIGIO,
            leido=viejo if viejo and viejo != nuevo else None,
            lecturas=antes,
            habilidad=_habilidad_de(job.report),
            libro=libro_de(job.filename),
            pagina=_pagina_de_la_verdad(fila, campo),
            fila=str(n),
            fecha=datetime.now(UTC).isoformat(timespec="seconds"),
        ),
        imagen,
    )
    if not getattr(job, "guardado", False):
        ctx.registry.publish(job)
    # Lo que queda por mirar de este trabajo, en disco: sin nada, se quita.
    await asyncio.to_thread(nombres.guardar_los_por_revisar, ctx, job)
    logger.info(
        "%s: %s de la fila %s %s por %s: «%s» → «%s»",
        job.filename, campo, n, "confirmado" if confirmacion else "corregido",
        getattr(usuario, "nombre", None) or "?", viejo, nuevo,
    )
    return {"n": n, "campo": campo, "valor": nuevo, "estado": estado, **hecho}


def _recorte_o_nada(ctx, job, n: int, campo: str) -> bytes | None:
    """El recorte para la memoria: si no se puede, la verdad se guarda sin él."""
    try:
        return recorte_del_dato(ctx, job, n, campo)
    except HTTPException:
        return None
    except Exception:  # noqa: BLE001 - sin recorte, la verdad vale igual
        logger.debug("no se pudo recortar el dato %s de la fila %s", campo, n, exc_info=True)
        return None


def _lo_leido(fila: dict, campo: str) -> dict[str, str]:
    """Lo que leyó cada motor de ese dato, como lo dejó la habilidad en la fila."""
    if campo == NOMBRE:
        revision = fila.get("revision_del_nombre") or {}
        leidas = {
            f"lectura {numero}": str(texto)
            for numero, texto in enumerate(dict.fromkeys(t for t in revision.get("lecturas") or [] if t), start=1)
        }
        if revision.get("de_la_ia"):
            leidas["ia"] = str(revision["de_la_ia"])
        return leidas
    revisada = (fila.get("revision_de_los_datos") or {}).get(campo) or {}
    lecturas = revisada.get("lecturas")
    return {str(k): str(v) for k, v in lecturas.items() if v} if isinstance(lecturas, dict) else {}


def _pagina_de_la_verdad(fila: dict, campo: str) -> int | None:
    pagina = ((fila.get("revision_del_nombre") or {}).get("pagina_de_la_ficha") if campo == NOMBRE else None) or fila.get(
        "pagina_inicial"
    )
    return int(pagina) if isinstance(pagina, int) else None


def _habilidad_de(report: dict) -> str | None:
    from ..retomar import tipo_del_informe

    tipo = str(report.get("tipo") or "")
    return HABILIDAD_DEL_INFORME.get(tipo) or tipo_del_informe(report) or tipo or None


def _aprender_de_la_revision(ctx, job, certeza: dict | None, n: int, campo: str, nuevo: str) -> None:
    """Lo que el operador dijo de un dato, como ejemplo para el bot (2026-12-02). Nunca tumba la corrección.

    * La probabilidad que el bot le había dado y si acertó: así se mide si su
      porcentaje se cumple y se decide en qué datos decide solo.
    * Sus palabras, con el valor bueno: ejemplos de oro para el modelo de palabra.
    """
    almacen = getattr(ctx, "muestras", None)
    decision = ((certeza or {}).get("campos") or {}).get(campo)
    if almacen is None or not isinstance(decision, dict):
        return
    try:
        from ...application.certeza import ejemplo_de_certeza, ejemplos_de_palabra

        fecha = datetime.now(UTC).isoformat(timespec="seconds")
        libro = libro_de(job.filename) or job.filename
        ejemplo = ejemplo_de_certeza(campo, decision, nuevo, libro=libro, fecha=fecha)
        if ejemplo is not None and hasattr(almacen, "anotar_certezas"):
            almacen.anotar_certezas([{**ejemplo, "trabajo": job.id}])
        palabras = ejemplos_de_palabra(
            decision, nuevo, oro=True, peso=1.0, libro=libro, fecha=fecha, sitio=f"{job.id}:{n}:{campo}"
        )
        if palabras and hasattr(almacen, "anotar_palabras"):
            almacen.anotar_palabras([{**palabra, "trabajo": job.id} for palabra in palabras])
    except Exception:  # noqa: BLE001 - la corrección del operador ya se hizo
        logger.warning("no se pudo anotar lo que enseña el dato %s de %s", campo, job.filename, exc_info=True)


async def _anotar_la_verdad(ctx, verdad: Verdad, recorte: bytes | None) -> None:
    """La verdad, a la memoria de lecturas: nunca tumba la corrección, que ya se hizo."""
    memoria = getattr(ctx, "memoria", None)
    if memoria is None:
        return
    await asyncio.to_thread(memoria.anotar, verdad, recorte)


async def _aplicar_en_la_fila(
    ctx, job, fila: dict, del_fuid: bool, n: int, campo: str, viejo: str | None, nuevo: str, estado: str,
    confirmacion: bool,
) -> dict[str, object]:
    """Mueve todo junto: el PDF, la fila, el informe, el FUID del trabajo, el destino y el padrón."""
    report = job.report
    job_id = job.id
    fila_vieja = dict(fila)
    viejo_nombre = fila.get("nombre")
    viejo_archivo = nombres._archivo_de(fila, del_fuid)
    viejo_asunto = fila.get("asunto")
    viejo_salida = nombres._salida_de(report, viejo_archivo)
    avisos: list[str] = []
    nuevo_nombre = nuevo if campo == NOMBRE else viejo_nombre
    cambios = {} if campo == NOMBRE else _cambios(fila, campo, nuevo)

    revision = None
    if campo == NOMBRE:
        revision = {**(fila.get("revision_del_nombre") or {})}
        revision["estado"] = estado
        if not confirmacion:
            revision.setdefault("leido", viejo)
    else:
        revisados = {**(fila.get("revision_de_los_datos") or {})}
        revisados[campo] = {
            **(revisados.get(campo) or {}),
            "estado": estado,
            "valor": nuevo,
            **({"leido": viejo} if not confirmacion and viejo else {}),
        }
        cambios["revision_de_los_datos"] = revisados

    # El PDF, si su nombre lleva el dato.
    nuevo_archivo, nuevo_salida = viejo_archivo, viejo_salida
    if not confirmacion and viejo_archivo:
        nuevo_archivo = _nombre_nuevo_del_pdf(ctx, job_id, fila, campo, viejo, nuevo, viejo_archivo, viejo_salida)
        if viejo_salida and nuevo_archivo != viejo_archivo:
            ruta_vieja = nombres._dentro_del_trabajo(ctx, job_id, viejo_salida)
            nuevo_salida = str(Path(viejo_salida).with_name(nuevo_archivo).as_posix())
            ruta_nueva = nombres._dentro_del_trabajo(ctx, job_id, nuevo_salida)
            if ruta_nueva.exists():
                raise HTTPException(status_code=409, detail=f"Ya hay un PDF que se llama «{nuevo_archivo}».")
            if ruta_vieja.exists():
                try:
                    os.replace(ruta_vieja, ruta_nueva)
                except OSError as error:
                    raise HTTPException(
                        status_code=409, detail=f"No se pudo renombrar el PDF: {explicar_fallo(error)}"
                    ) from None
    nuevo_asunto = None
    if viejo_asunto and not confirmacion and fila.get("tipo") == HISTORIA_ACADEMICA and campo == NOMBRE:
        # El asunto de la historia es el nombre de su PDF (2026-11-28): la misma
        # función, también cuando el de antes decía sus páginas.
        from ..worker.historias import asunto_de_la_historia

        nuevo_asunto = asunto_de_la_historia(
            Ficha(nombre=nuevo),
            fila.get("especialidad"),
            paginas=(int(fila.get("pagina_inicial") or 0), int(fila.get("pagina_final") or 0)),
        )
    elif viejo_asunto and not confirmacion:
        if campo == NOMBRE:
            nuevo_asunto = con_el_nombre_cambiado(viejo_asunto, viejo, nuevo) or viejo_asunto
        else:
            nuevo_asunto = con_el_dato_cambiado(viejo_asunto, campo, viejo, nuevo)
    elif viejo_asunto and campo == NOMBRE:
        nuevo_asunto = viejo_asunto

    # La fila y el informe que ve la pantalla.
    if campo == NOMBRE:
        fila["nombre"] = nuevo
        fila["revision_del_nombre"] = revision
    fila.update(cambios)
    if nuevo_asunto is not None:
        fila["asunto"] = nuevo_asunto
    if del_fuid:
        # Una fila del formato: su archivo va en sus notas, y nada de la
        # revisión se escribe en ellas -- el FUID va al cliente sin notas de
        # revisión --.
        if viejo_archivo and nuevo_archivo != viejo_archivo:
            fila["notas"] = str(fila.get("notas") or "").replace(f"Archivo: {viejo_archivo}", f"Archivo: {nuevo_archivo}")
    else:
        fila["archivo_generado"] = nuevo_archivo
    if not confirmacion and not del_fuid:
        como = "nombre" if campo == NOMBRE else EN_LA_FILA[campo]
        nota = f"{como} corregido por el operador; se leyó «{viejo or 'N/A'}»"
        fila["observaciones"] = "; ".join(parte for parte in (fila.get("observaciones"), nota) if parte)
    if not confirmacion and nuevo_salida != viejo_salida:
        report["outputs"] = [nuevo_salida if salida == viejo_salida else salida for salida in report.get("outputs") or []]
        for grupo in report.get("groups") or []:
            if isinstance(grupo, dict) and grupo.get("code") == viejo_archivo:
                grupo["code"] = nuevo_archivo
        for item in (report.get("inventory") or {}).get("items") or []:
            if isinstance(item, dict) and Path(str(item.get("file_name") or "")).name == viejo_archivo:
                item["file_name"] = str(Path(str(item["file_name"])).with_name(nuevo_archivo).as_posix())
    report["review_queue"] = _sin_la_duda(report.get("review_queue") or [], fila, campo, revision)

    # El FUID del trabajo, junto a sus PDF.
    if not confirmacion and del_fuid and report.get("fuid") and viejo_asunto and nuevo_asunto != viejo_asunto:
        try:
            from ..retomar import corregir_el_asunto

            ruta_del_fuid = nombres._dentro_del_trabajo(ctx, job_id, str(report["fuid"]))
            if not await asyncio.to_thread(
                corregir_el_asunto, ruta_del_fuid, viejo_asunto, nuevo_asunto, orden=fila.get("orden")
            ):
                avisos.append("el FUID del trabajo no trae la fila de esta persona: no se cambió")
        except Exception as error:  # noqa: BLE001 - el dato ya está corregido; se dice qué faltó
            avisos.append(f"no se pudo reescribir el FUID del trabajo: {explicar_fallo(error)}")
    if not confirmacion and not del_fuid and report.get("inventario"):
        try:
            from ...adapters.fuid_de_la_entrega import escribir_fuid

            destino = nombres._dentro_del_trabajo(ctx, job_id, str(report["inventario"]))
            await asyncio.to_thread(escribir_fuid, report.get("inventario_actas") or [], destino, oficina=job.oficina)
        except Exception as error:  # noqa: BLE001 - el dato ya está corregido; se dice qué faltó
            avisos.append(f"no se pudo reescribir el FUID del trabajo: {explicar_fallo(error)}")

    if not confirmacion:
        avisos += await _en_el_destino(
            ctx, job, fila, fila_vieja, del_fuid, campo, cambios,
            viejo={"nombre": viejo_nombre, "archivo": viejo_archivo, "salida": viejo_salida, "asunto": viejo_asunto},
            nuevo={
                "nombre": nuevo_nombre, "archivo": nuevo_archivo, "salida": nuevo_salida, "asunto": nuevo_asunto,
                # Otro dato no toca cómo se revisó el nombre: va el que la fila ya tenía.
                "revision_del_nombre": revision if campo == NOMBRE else fila.get("revision_del_nombre"),
            },
        )

    # Lo que dijo una persona, al padrón: la próxima vez esa cédula ya trae su
    # nombre. En un hilo: es escribir en disco (2026-12-09).
    await asyncio.to_thread(_al_padron, ctx, job, fila, campo, nuevo, viejo, estado, confirmacion)
    return {"archivo": nuevo_archivo, "avisos": avisos}


def _nombre_nuevo_del_pdf(ctx, job_id, fila, campo, viejo, nuevo, viejo_archivo, viejo_salida) -> str:
    """Cómo se llama el PDF con el dato corregido; el de antes si su nombre no lo lleva."""
    if fila.get("tipo") == HISTORIA_ACADEMICA and campo in (NOMBRE, CEDULA) and fila.get("asunto"):
        # La historia con el formato del 2026-11-28, «NN_NOMBRE - PROGRAMA»: el
        # nombre que le pondría el bot, con la misma función que su asunto. La
        # cédula ya no va en el nombre: corregirla no lo cambia.
        if campo == CEDULA:
            return viejo_archivo
        from ..worker.historias import _nombre_del_pdf

        prefijo = viejo_archivo.split("_", 1)[0]
        orden = int(prefijo) if prefijo.isdigit() else 0
        ruta_vieja = nombres._dentro_del_trabajo(ctx, job_id, viejo_salida) if viejo_salida else None
        return _nombre_del_pdf(
            orden,
            Ficha(nombre=nuevo),
            carpeta=ruta_vieja.parent if ruta_vieja else None,
            paginas=(int(fila.get("pagina_inicial") or 0), int(fila.get("pagina_final") or 0)),
            especialidad=fila.get("especialidad"),
        )
    if campo == NOMBRE:
        return con_el_nombre_cambiado(viejo_archivo, viejo, nuevo) or viejo_archivo
    return con_el_dato_cambiado(viejo_archivo, campo, viejo, nuevo) or viejo_archivo


def _sin_la_duda(cola: list, fila: dict, campo: str, revision: dict | None) -> list:
    """La cola sin la duda de ese dato de esa fila; las demás se quedan."""
    if campo == NOMBRE:
        pagina = (revision or {}).get("pagina_de_la_ficha") or fila.get("pagina_inicial")
        return [
            entrada
            for entrada in cola
            if not (
                entrada.get("page") == pagina
                and any(duda in str(entrada.get("reason") or "") for duda in nombres.DUDAS_DEL_NOMBRE)
            )
        ]
    paginas = _paginas_de(fila)
    salida = []
    for entrada in cola:
        motivo = str((entrada or {}).get("reason") or "") if isinstance(entrada, dict) else ""
        if (
            isinstance(entrada, dict)
            and entrada.get("page") in paginas
            and not _es_del_nombre_o_del_re(motivo)
            and campo in campos_del_motivo(motivo)
            and (not fila.get("acta_colectiva") or _menciona_la_fila(motivo, fila))
        ):
            continue
        salida.append(entrada)
    return salida


async def _en_el_destino(ctx, job, fila, fila_vieja, del_fuid, campo, cambios, *, viejo, nuevo) -> list[str]:
    """El destino de la corrida: el PDF, la constancia y los FUID de la carpeta.

    Por la corrida si sigue en memoria; si no -- tras un reinicio --, por el
    disco, con lo que se guardó de dónde se entrega.
    """
    avisos: list[str] = []
    pagina = int(fila.get("pagina_inicial") or 0)
    con_la_corrida = ctx.folders is not None and ctx.folders.tiene_la_corrida(job)
    de_una_corrida = (getattr(job, "origen", None) or {}).get("tipo") == "carpeta"
    if not con_la_corrida and de_una_corrida:
        from ..correccion_en_el_destino import corregir_en_el_destino

        avisos += await asyncio.to_thread(
            corregir_en_el_destino,
            getattr(job, "en_el_destino", None) or nombres._guardado_en_el_destino(ctx, job.id),
            pagina,
            {**viejo, "asunto_del_fuid": nombres._asunto_en_el_fuid(fila_vieja, del_fuid)},
            {
                **nuevo,
                "asunto_del_fuid": nombres._asunto_en_el_fuid(fila, del_fuid),
                **({"datos": cambios} if cambios else {}),
            },
        )
        if campo != NOMBRE and not avisos and nombres._asunto_en_el_fuid(fila_vieja, del_fuid) == nombres._asunto_en_el_fuid(
            fila, del_fuid
        ):
            avisos.append(
                f"la corrida de esta carpeta ya no está en memoria: el dato «{EN_LA_FILA[campo]}» quedó corregido "
                "en el trabajo y en la constancia del destino, pero no en el FUID entregado (sin la corrida sólo "
                "se corrige su asunto)"
            )
    elif con_la_corrida and del_fuid:
        avisos += await asyncio.to_thread(
            ctx.folders.corregir_nombre_del_fuid,
            job,
            pagina,
            {"nombre": viejo["nombre"], "asunto": viejo["asunto"], "archivo": viejo["archivo"]},
            {
                "nombre": nuevo["nombre"],
                "asunto": nuevo["asunto"],
                "archivo": nuevo["archivo"],
                "notas": fila.get("notas"),
                "revision_del_nombre": nuevo["revision_del_nombre"],
            },
        )
    elif con_la_corrida:
        avisos += await asyncio.to_thread(
            ctx.folders.corregir_nombre,
            job,
            pagina,
            {"nombre": viejo["nombre"], "archivo_generado": viejo["archivo"], "salida": viejo["salida"]},
            {
                "nombre": nuevo["nombre"],
                "archivo_generado": nuevo["archivo"],
                "salida": nuevo["salida"],
                **({"revision_del_nombre": nuevo["revision_del_nombre"]} if campo == NOMBRE else {}),
                **({"asunto": nuevo["asunto"]} if nuevo["asunto"] is not None else {}),
                **({"datos": cambios} if cambios else {}),
            },
        )
    return avisos


def _al_padron(ctx, job, fila: dict, campo: str, nuevo: str, viejo: str | None, estado: str, confirmacion: bool) -> None:
    """El nombre o la cédula que dijo el operador, al padrón, con lo que se había leído.

    La cédula sólo con un nombre que no esté por mirar: lo del operador manda
    por la cédula (``IndiceDelPadron.del_operador``), y un nombre sin mirar no
    puede mandar por ella.
    """
    if ctx.padron is None or campo not in (NOMBRE, CEDULA):
        return
    if campo == NOMBRE:
        persona = Persona(
            nuevo,
            cedula_de_persona(fila.get("cedula")),
            estado,
            job.filename,
            date.today().isoformat(),
            leido=None if confirmacion else viejo,
        )
    else:
        nombre = nombre_de_persona(fila.get("nombre"))
        if nombre is None or por_mirar(fila) or cedula_de_persona(nuevo) is None:
            return
        persona = Persona(nombre, cedula_de_persona(nuevo), estado, job.filename, date.today().isoformat())
    try:
        ctx.padron.anotar([persona])
    except Exception:  # noqa: BLE001 - la corrección ya se hizo
        logger.warning("no se pudo anotar en el padrón el %s de %s", campo, job.filename, exc_info=True)


# -- el RE -------------------------------------------------------------------------------------


async def _aplicar_el_re(ctx, job_id: str, n: int, texto: str, usuario, *, confirmar: bool) -> dict[str, object]:
    """El RE del documento ``n``: el mismo camino de la Revisión del RE, que deja también su verdad."""
    from ...domain.nombre_oficial import re_del_archivo

    job = _el_trabajo(ctx, job_id)
    item = _el_documento(job, n)
    if confirmar and not texto.strip():
        texto = re_del_archivo(Path(str(item.get("file_name") or "")).name) or ""
    radicado = validar(RE, texto)
    if radicado is None:
        raise HTTPException(status_code=422, detail=NO_VALE[RE])
    pagina = min(item.get("page_numbers") or [])
    async with radicados._cerrojo_del_trabajo(job_id):
        hecho = await radicados._corregir_re(ctx, job_id, pagina, radicado, usuario, numero=n)
    return {
        "n": n,
        "campo": RE,
        "valor": radicado,
        "estado": hecho.get("estado"),
        "archivo": hecho.get("archivo"),
        "avisos": hecho.get("avisos") or [],
    }
