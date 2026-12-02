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
from dataclasses import replace
from datetime import date

from ..domain import acta_consejo as dominio_del_acta
from ..domain.acta_grado import fecha_de_grado
from ..domain.calibracion import wilson_superior
from ..domain.certeza_de_campos import (
    CalibracionDeCampos,
    Campo,
    DecisionDeCampo,
    Estado,
    Evidencia,
    decidir_campo,
    mismo_numero,
    mismo_valor,
)
from ..domain.consenso_de_lectores import Lectura
from ..domain.fechas import fecha_de_expedicion, fechas_de
from ..domain.indice_probabilistico import IndiceDeHoja, Ubicacion
from ..domain.modelos_base import cubeta

#: La versión de la certeza que se escribe en cada fila: cambia cuando cambia cómo se decide.
VERSION_DE_LA_CERTEZA = "certeza-2026-12-02"

#: Desde qué probabilidad lo que el bot confirmó vale como ejemplo para
#: aprender (débil, con ``PESO_DE_LO_SEGURO``): sólo lo que decidió con
#: muchísima seguridad, y nunca para medir ni para fijar un umbral.
P_DE_LO_SEGURO = 0.99
PESO_DE_LO_SEGURO = 0.4
#: La muestra de control: qué parte de lo confirmado va igual a la Revisión,
#: para medir el error real del bot sin sesgo, y cuántos datos por documento
#: como mucho. No espera a nadie: el bot entrega como siempre.
PARTE_DE_CONTROL = 0.05
CONTROL_POR_DOCUMENTO = 3
#: El error máximo -- por la cota de Wilson, al 95 % -- con que un dato pasa a
#: decidirse solo (el margen «muy pero muy pequeño» del operador).
OBJETIVO_DE_ERROR = 0.01

#: «ACTA No 12», «Resolución Número 4»: el número del documento tras su rótulo.
_ROTULO = re.compile(r"(?:RESOLUCI\w*|ACTA)\W{0,3}(?:N\W{0,3}[UO0]?\W{0,3}(?:MERO)?\W{0,3})?(\d{1,4})\b")


def _plano(texto: object) -> str:
    return unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode().upper()


def evidencias_del_indice(
    campo: Campo, valor: str | None, indices: Mapping[int, IndiceDeHoja], paginas: Sequence[int]
) -> list[Evidencia]:
    """Una evidencia por familia que leyó todas las palabras del valor, con la probabilidad del índice."""
    return _del_indice(campo, valor, indices, paginas)[0]


def _del_indice(
    campo: Campo, valor: str | None, indices: Mapping[int, IndiceDeHoja], paginas: Sequence[int]
) -> tuple[list[Evidencia], Ubicacion | None]:
    if not valor:
        return [], None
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
        return [], None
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
    ], ubicado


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
        evidencias, ubicado = _del_indice(Campo.NOMBRE, nombre, indices, paginas)
        if del_operador:
            evidencias.append(Evidencia(Campo.NOMBRE, del_operador, lector="padron", familia=None, del_operador=True))
        decisiones[str(Campo.NOMBRE)] = _con_sus_palabras(_decidir(Campo.NOMBRE, nombre, evidencias, calibracion), ubicado)
    if fecha:
        evidencias = evidencias_por_familia(Campo.FECHA, fecha, lecturas, paginas, estructura=fecha_casa_con_el_libro)
        decisiones[str(Campo.FECHA)] = _decidir(Campo.FECHA, fecha, evidencias, calibracion)
    if numero:
        evidencias = evidencias_por_familia(Campo.NUMERO, numero, lecturas, paginas)
        decisiones[str(Campo.NUMERO)] = _decidir(Campo.NUMERO, numero, evidencias, calibracion)
    if examen:
        evidencias, ubicado = _del_indice(Campo.EXAMEN, examen, indices, paginas)
        decisiones[str(Campo.EXAMEN)] = _con_sus_palabras(_decidir(Campo.EXAMEN, examen, evidencias, calibracion), ubicado)
    return decisiones


def _con_sus_palabras(decision: DecisionDeCampo, ubicado: Ubicacion | None) -> DecisionDeCampo:
    """La decisión con los sitios del dato y los rasgos de cada forma: lo que vuelve para aprender."""
    if ubicado is None or not ubicado.sitios:
        return decision
    palabras = tuple(tuple((h.forma, dict(h.rasgos)) for h in sitio.hipotesis if h.rasgos) for sitio in ubicado.sitios)
    return replace(decision, palabras=tuple(sitio for sitio in palabras if sitio))


# -- lo que el bot aprende de lo que decide (2026-12-02) -----------------------------------------------------


def _palabras_del_valor(valor: object) -> set[str]:
    return {w for w in re.findall(r"[A-Z0-9]+", _plano(valor)) if len(w) > 1 or w.isdigit()}


def ejemplos_de_palabra(
    decision: Mapping, valor_bueno: object, *, oro: bool, peso: float, libro: str | None, fecha: str = "", sitio: str = ""
) -> list[dict]:
    """Los ejemplos para el modelo de palabra de un dato decidido, con su valor bueno.

    En cada sitio del dato, la forma que está en el valor bueno es un acierto y
    las demás un error. Un sitio donde ninguna forma está en el valor bueno no
    enseña nada: no se sabe cuál era.
    """
    buenas = _palabras_del_valor(valor_bueno)
    salida: list[dict] = []
    for k, formas in enumerate(decision.get("palabras") or []):
        planas = [(_plano(f.get("forma")), f) for f in formas if isinstance(f, Mapping)]
        if not buenas or not any(forma in buenas for forma, _ in planas):
            continue
        for forma, f in planas:
            salida.append(
                {
                    "sitio": f"{sitio}#{k}",
                    "rasgos": dict(f.get("rasgos") or {}),
                    "etiqueta": int(forma in buenas),
                    "oro": int(oro),
                    "peso": peso,
                    "libro": libro,
                    "fecha": fecha,
                }
            )
    return salida


def muestras_seguras(decisiones: Mapping[str, DecisionDeCampo], *, libro: str | None, fecha: str, sitio: str) -> list[dict]:
    """Lo que el bot confirmó con muchísima seguridad, como ejemplos débiles para su modelo de palabra.

    Nunca se miden ni fijan un umbral: el entrenador los usa sólo para practicar.
    """
    salida: list[dict] = []
    for campo, decision in decisiones.items():
        if decision.estado is not Estado.CONFIRMADO or decision.p < P_DE_LO_SEGURO or not decision.palabras:
            continue
        salida += ejemplos_de_palabra(
            decision.como_dict(), decision.valor, oro=False, peso=PESO_DE_LO_SEGURO, libro=libro, fecha=fecha,
            sitio=f"{sitio}:{campo}",
        )  # fmt: skip
    return salida


def ejemplo_de_certeza(campo: str, decision: Mapping, valor_bueno: object, *, libro: str | None, fecha: str) -> dict | None:
    """Lo que dijo el bot de un dato contra lo que era: su probabilidad y si acertó (lo da el operador)."""
    if not isinstance(decision, Mapping) or decision.get("probabilidad") is None:
        return None
    try:
        acerto = mismo_valor(Campo(campo), decision.get("valor"), valor_bueno)
    except ValueError:
        return None
    return {
        "campo": campo,
        "probabilidad": float(decision["probabilidad"]),
        "estado": str(decision.get("estado") or ""),
        "acierto": int(acerto),
        "control": int(bool(decision.get("control"))),
        "libro": libro,
        "fecha": fecha,
    }


def es_de_control(clave: str) -> bool:
    """Si un dato confirmado va a la muestra de control: fijo para cada dato, una parte pequeña de todos."""
    return cubeta(f"control:{clave}") < PARTE_DE_CONTROL


def modo_del_campo(modo: str, campo: str, calibracion: CalibracionDeCampos | None) -> str:
    """El modo con que se usa la certeza de un dato: el que eligió el operador o, en sombra, el que ganó el bot.

    «apagada» y «activa» los fija el operador para todo. En «sombra», un dato
    pasa a decidirse solo cuando el entrenador lo certificó (``autonomos``):
    su error medido sobre lo que confirmó el operador quedó bajo el objetivo.
    """
    if modo in ("apagada", "activa"):
        return modo
    if calibracion is not None and campo in calibracion.autonomos:
        return "activa"
    return "sombra"


def cumple_el_objetivo(errores: int, casos: int, objetivo: float = OBJETIVO_DE_ERROR) -> bool:
    return casos > 0 and wilson_superior(errores, casos) <= objetivo


def como_dict(decisiones: Mapping[str, DecisionDeCampo], *, modo: str) -> dict:
    """Lo que se escribe en la fila: el modo, la versión y cada dato decidido."""
    return {"modo": modo, "version": VERSION_DE_LA_CERTEZA, "campos": {c: d.como_dict() for c, d in decisiones.items()}}
