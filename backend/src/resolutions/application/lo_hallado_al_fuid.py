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
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any

from ..domain.acta_grado import (
    TITULOS_QUE_NO_SON_DE_GRADO,
    dia_y_mes_sin_anio,
    fecha_a_medias,
    fecha_de_grado_y_como,
    jurado_o_posesion,
)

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
            vecinas = (_vecina_con_fecha(lecturas, sesion, -1), _vecina_con_fecha(lecturas, sesion, 1))
            _llevar_la_fecha(lectura, sesion, _hallados(parametros, lectura, "fecha"), anios, resultado, vecinas)
        if not getattr(lectura.acta, "cedula", None):
            _llevar_la_cedula(lectura, sesion, _hallados(parametros, lectura, "cedula"), resultado)
    return resultado


#: Desde cuántas letras un apellido de la vecina se busca en la hoja.
LETRAS_DEL_APELLIDO = 5


def _plano(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z]+", " ", sin_tildes.upper())


def el_nombre_de_la_vecina(lecturas: Sequence[Any], resultado: LoHallado | None = None) -> LoHallado:
    """El acta sin persona que repite a la de al lado: su borrador, o la misma diligencia copiada.

    UPD3859676 hoja 24 (2026-12-10): «el señor W. H. A. Navarrete», una
    diligencia empezada y dejada sin firmar; la 25, del mismo día, es la de
    Wilfrido Navarrete. Dos fuentes iguales: la misma fecha y el apellido de la
    vecina escrito en esta hoja. Nunca sin fecha, ni con dos vecinas que
    casen: eso es duda, no un nombre.
    """
    resultado = resultado if resultado is not None else LoHallado()
    for sesion, lectura in enumerate(lecturas, start=1):
        acta = lectura.acta
        if getattr(lectura.tramo, "ceremonia", False) or acta.nombre or acta.fecha is None:
            continue
        textos = " ".join(_plano(texto) for texto, _peso in getattr(lectura, "textos", ()) or ())
        palabras = set(textos.split())
        casan = []
        for vecina in (lecturas[i] for i in (sesion - 2, sesion) if 0 <= i < len(lecturas)):
            nombre = getattr(vecina.acta, "nombre", None)
            if getattr(vecina.tramo, "ceremonia", False) or not nombre or vecina.acta.fecha != acta.fecha:
                continue
            apellidos = [p for p in _plano(nombre).split()[1:] if len(p) >= LETRAS_DEL_APELLIDO]
            # El apellido entero, también partido por el lector: «Nava rrete».
            if apellidos and any(p in palabras or p in textos.replace(" ", "") for p in apellidos):
                casan.append(nombre)
        if len(set(casan)) != 1:
            continue
        nombre = casan[0]
        lectura.acta = replace(acta, nombre=nombre)
        resultado.llevados.append(Llevado(sesion, "nombre", nombre, lectura.tramo.desde, "el acta vecina del mismo día"))
        lectura.razonado.append(
            f"el nombre {nombre} es el del acta vecina del mismo día, cuyo apellido trae esta hoja: "
            "es su borrador o su copia; revíselo en el papel"
        )
    return resultado


def _vecina_con_fecha(lecturas: Sequence[Any], sesion: int, paso: int) -> date | None:
    """La fecha de la acta más cercana hacia ``paso`` (-1 antes, +1 después) que la tiene; ``None`` si ninguna."""
    i = sesion - 1 + paso
    while 0 <= i < len(lecturas):
        vecina = lecturas[i]
        if not getattr(vecina.tramo, "ceremonia", False) and vecina.acta.fecha is not None:
            return vecina.acta.fecha
        i += paso
    return None


def el_anio_de_las_vecinas(lecturas: Sequence[Any], resultado: LoHallado | None = None) -> LoHallado:
    """El año que la hoja no dice, del de sus vecinas: «a los veinte y ocho días del mes de Noviembre» (2026-12-10).

    UPD3859676 hojas 50 y 52: la diligencia dice el día y el mes y calla el
    año, y la fila salía en N/A. Dos fuentes: el día y el mes del papel -- y
    todas sus lecturas que lo dicen, iguales --, y el año de las actas de
    antes y de después. Si las dos son del mismo año, ése; si el libro cambia
    de año entre ellas, el único en que la fecha cae entre las dos. Si no,
    nada: se dice lo leído, para revisarlo en el papel.
    """
    resultado = resultado if resultado is not None else LoHallado()
    for sesion, lectura in enumerate(lecturas, start=1):
        acta = lectura.acta
        if getattr(lectura.tramo, "ceremonia", False) or acta.fecha is not None:
            continue
        leidos = {
            hallado
            for texto, _peso in getattr(lectura, "textos", ()) or ()
            if texto and (hallado := dia_y_mes_sin_anio(texto)) is not None
        }
        if len(leidos) != 1:
            continue
        dia, mes = next(iter(leidos))
        antes, despues = _vecina_con_fecha(lecturas, sesion, -1), _vecina_con_fecha(lecturas, sesion, 1)
        if antes is None or despues is None:
            continue
        posibles = []
        for anio in sorted({antes.year, despues.year}):
            try:
                fecha = date(anio, mes, dia)
            except ValueError:
                continue
            if antes.year == despues.year or antes <= fecha <= despues:
                posibles.append(fecha)
        texto_leido = f"{dia:02d}-{mes:02d}"
        if len(posibles) != 1:
            resultado.en_duda.append(Llevado(sesion, "fecha", texto_leido, lectura.tramo.desde, "el día y el mes, sin el año"))
            lectura.razonado.append(
                f"la fecha: el papel dice el día y el mes ({texto_leido}) sin el año, y las actas vecinas "
                f"({antes.strftime('%d-%m-%Y')} y {despues.strftime('%d-%m-%Y')}) no dicen cuál: revíselo en el papel"
            )
            continue
        fecha = posibles[0]
        lectura.acta = replace(acta, fecha=fecha)
        resultado.llevados.append(
            Llevado(sesion, "fecha", fecha.strftime("%d-%m-%Y"), lectura.tramo.desde, "el día y el mes del papel, el año de las vecinas")
        )
        lectura.razonado.append(
            f"la fecha {fecha.strftime('%d-%m-%Y')}: el papel dice el día y el mes sin el año, y el año "
            f"{fecha.year} es el de las actas vecinas ({antes.strftime('%d-%m-%Y')} y {despues.strftime('%d-%m-%Y')})"
        )
    return resultado


#: Cuántas actas fechadas del mismo lado tienen que decir el mismo año para
#: corregir el de la primera o la última del libro.
ACTAS_QUE_DAN_EL_ANIO = 3
#: A cuántos años de ellas tiene que estar: a uno, puede ser de verdad de otro año.
SALTO_DEL_ANIO_DE_LA_PUNTA = 2


def _cifras_distintas(uno: int, otro: int) -> int:
    return sum(a != b for a, b in zip(str(uno), str(otro), strict=False)) + abs(len(str(uno)) - len(str(otro)))


def el_anio_de_la_punta(lecturas: Sequence[Any], resultado: LoHallado | None = None) -> LoHallado:
    """El año de la primera o la última acta del libro, mal leído, corregido por las que le siguen (2026-12-10).

    UPD3859678 hoja 1: «a los 2 días del mes de mayo de 1910» en un libro de
    1950-1952; las correcciones del año por las vecinas exigen una a cada
    lado, y la primera del libro no la tiene. Aquí: si las
    ``ACTAS_QUE_DAN_EL_ANIO`` actas fechadas más cercanas dicen todas el mismo
    año, el leído está a ``SALTO_DEL_ANIO_DE_LA_PUNTA`` o más de él y difiere
    en una sola cifra (el 5 leído 1), es ese año. Se anota lo leído.
    """
    resultado = resultado if resultado is not None else LoHallado()
    fechadas = [
        (sesion, lectura)
        for sesion, lectura in enumerate(lecturas, start=1)
        if not getattr(lectura.tramo, "ceremonia", False) and lectura.acta.fecha is not None
    ]
    if len(fechadas) <= ACTAS_QUE_DAN_EL_ANIO:
        return resultado
    puntas = (
        (fechadas[0], fechadas[1 : 1 + ACTAS_QUE_DAN_EL_ANIO]),
        (fechadas[-1], fechadas[-1 - ACTAS_QUE_DAN_EL_ANIO : -1]),
    )
    for (sesion, lectura), cercanas in puntas:
        anios = {otra.acta.fecha.year for _s, otra in cercanas}
        leida = lectura.acta.fecha
        if len(anios) != 1:
            continue
        anio = next(iter(anios))
        if abs(leida.year - anio) < SALTO_DEL_ANIO_DE_LA_PUNTA or _cifras_distintas(leida.year, anio) != 1:
            continue
        try:
            corregida = leida.replace(year=anio)
        except ValueError:
            continue
        lectura.acta = replace(lectura.acta, fecha=corregida)
        resultado.llevados.append(
            Llevado(sesion, "fecha", corregida.strftime("%d-%m-%Y"), lectura.tramo.desde, "el año de las actas que le siguen")
        )
        lectura.razonado.append(
            f"en el papel se leyó {leida.strftime('%d-%m-%Y')}; la fecha se corrigió a "
            f"{corregida.strftime('%d-%m-%Y')}: las {len(cercanas)} actas más cercanas del libro son de {anio}: "
            "revísela en el papel"
        )
    return resultado


def _llevar_la_fecha(
    lectura: Any,
    sesion: int,
    hallados: list,
    anios: tuple[int, int] | None,
    resultado: LoHallado,
    vecinas: tuple[date | None, date | None] = (None, None),
) -> None:
    if not hallados:
        return
    valores = {str(hallado.get("valor")) for _pagina, hallado in hallados}
    confirmadas = {(pagina, fecha_confirmada(hallado), id(hallado)) for pagina, hallado in hallados}
    pagina, hallado = hallados[0]
    fechas = {fecha for _p, fecha, _i in confirmadas if fecha is not None}
    fecha = next(iter(fechas)) if len(valores) == 1 and len(fechas) == 1 else None
    if fecha is not None and anios is not None and not anios[0] <= fecha.year <= anios[1]:
        fecha = None
    if fecha is None and (por_el_orden := _la_unica_en_el_orden(valores, *vecinas)) is not None:
        # La segunda fuente es el orden del libro (el operador, 2026-12-14,
        # ante las actas de consejo «FOLIO N» de UPD3859693): de lo que halló
        # el buscador, sólo una cabe entre las actas de antes y de después.
        antes, despues = vecinas
        assert antes is not None and despues is not None
        texto = por_el_orden.strftime("%d-%m-%Y")
        nota = (
            f"la fecha {texto} la halló el buscador en la hoja {pagina} («{_cita(hallado)}»); otra lectura no la "
            f"confirma, pero es la única de las halladas que cabe entre las actas vecinas "
            f"({antes:%d-%m-%Y} y {despues:%d-%m-%Y}): revísela en el papel"
        )
        lectura.acta = replace(
            lectura.acta, fecha=por_el_orden, **({"dudas": (*lectura.acta.dudas, nota)} if hasattr(lectura.acta, "dudas") else {})
        )
        resultado.llevados.append(Llevado(sesion, "fecha", texto, pagina, _cita(hallado)))
        lectura.razonado.append(nota)
        return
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


def _la_unica_en_el_orden(valores: set[str], antes: date | None, despues: date | None) -> date | None:
    """La única fecha hallada que cae entre las de las actas vecinas; ``None`` si ninguna o varias."""
    if antes is None or despues is None or antes > despues:
        return None
    dentro = {fecha for valor in valores if (fecha := _fecha_del_valor(valor)) is not None and antes <= fecha <= despues}
    return next(iter(dentro)) if len(dentro) == 1 else None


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


#: Desde cuántas lecturas iguales de la hoja se lleva un dato a la fila: dos
#: fuentes iguales, el margen mínimo del bot (2026-12-03).
LECTURAS_QUE_CONFIRMAN = 2


def _lo_que_dice_cada_lectura(texto: str, de_posesion: bool) -> dict[str, str]:
    """Lo que una lectura de la hoja dice de cada dato, buscado en la hoja entera."""
    dice: dict[str, str] = {}
    fecha, _como = fecha_de_grado_y_como(texto)
    if fecha is not None:
        dice["fecha"] = fecha.strftime("%d-%m-%Y")
    if de_posesion and (propia := jurado_o_posesion(texto)) is not None:
        for campo in ("nombre", "numero", "cedula"):
            if valor := getattr(propia, campo):
                dice[campo] = str(valor)
    return dice


def _la_fecha_a_medias(textos: Sequence[str]):
    """La fecha con el día y el año y sin el mes en alguna lectura de la hoja; ``None`` si ninguna."""
    return next((medias for texto in textos if (medias := fecha_a_medias(texto)) is not None), None)


def que_no_falte_nada(lecturas: Sequence[Any], resultado: LoHallado | None = None) -> LoHallado:
    """Ningún dato vacío sin buscarlo antes en toda la hoja, en cada una de sus lecturas (el operador, 2026-12-10).

    «Que no pueda faltar esos parámetros, y que esté 100 % seguro, anclado a
    la hoja y al papel, de que no existen de verdad antes de no llevarlos.»
    Para cada dato vacío -- la fecha; y en la diligencia de posesión y el
    Jurado de Tesis, también la persona, su número y su cédula -- se lee la
    hoja entera en cada una de sus lecturas (la capa, el OCR, la IA):

    * si dos o más dicen lo mismo, eso va a la fila, y se dice de dónde salió;
    * si sólo una lo dice, o dicen cosas distintas, no se inventa: la fila
      dice lo que se leyó, para revisarlo en el papel;
    * si ninguna lo trae, la fila lo dice: «no está en el papel», con cuántas
      lecturas de la hoja entera se miraron.

    Así una celda vacía siempre dice por qué lo está.
    """
    resultado = resultado if resultado is not None else LoHallado()
    for sesion, lectura in enumerate(lecturas, start=1):
        if getattr(lectura.tramo, "ceremonia", False):
            continue
        acta = lectura.acta
        de_posesion = str(getattr(acta, "titulo", None) or "").startswith(TITULOS_QUE_NO_SON_DE_GRADO)
        campos = ["fecha"] if acta.fecha is None and not getattr(lectura, "fecha_parcial", None) else []
        if de_posesion:
            campos += [campo for campo in ("nombre", "numero", "cedula") if not getattr(acta, campo, None)]
        textos = [texto for texto, _peso in getattr(lectura, "textos", ()) or () if texto and texto.strip()]
        if not campos or not textos:
            continue
        dichos = [_lo_que_dice_cada_lectura(texto, de_posesion) for texto in textos]
        for campo in campos:
            valores = [dicho[campo] for dicho in dichos if campo in dicho]
            if campo == "fecha" and not valores and (medias := _la_fecha_a_medias(textos)) is not None:
                # Está en el papel, menos el mes: no es «no está» (UPD3859688
                # hoja 27, 2026-12-10: «a los 23 días del mes de 16 de 1958»).
                resultado.en_duda.append(
                    Llevado(sesion, campo, f"{medias.dia}-?-{medias.anio}", lectura.tramo.desde, "la hoja entera")
                )
                lectura.razonado.append(
                    f"{_COMO_SE_DICE[campo]}: en el papel se lee el día {medias.dia} y el año {medias.anio}, "
                    f"pero no el mes (se leyó «{medias.mes_leido}»): revíselo en el papel"
                )
                continue
            if not valores and len(textos) < LECTURAS_QUE_CONFIRMAN:
                # Una sola lectura no basta para decir que el papel no lo trae.
                resultado.en_duda.append(Llevado(sesion, campo, "", lectura.tramo.desde, "la hoja entera"))
                lectura.razonado.append(
                    f"{_COMO_SE_DICE[campo]}: no se halló en la única lectura de la hoja entera; revíselo en el papel"
                )
                continue
            if not valores:
                lectura.razonado.append(
                    f"{_COMO_SE_DICE[campo]}: no está en el papel; se buscó en la hoja entera, en sus {len(textos)} lecturas"
                )
                continue
            cuenta: dict[str, int] = {}
            for valor in valores:
                cuenta[valor] = cuenta.get(valor, 0) + 1
            valor, veces = max(cuenta.items(), key=lambda par: par[1])
            unico = list(cuenta.values()).count(veces) == 1
            if veces >= LECTURAS_QUE_CONFIRMAN and unico:
                nuevo = datetime.strptime(valor, "%d-%m-%Y").date() if campo == "fecha" else valor
                lectura.acta = replace(lectura.acta, **{campo: nuevo})
                resultado.llevados.append(Llevado(sesion, campo, valor, lectura.tramo.desde, "la hoja entera"))
                lectura.razonado.append(
                    f"{_COMO_SE_DICE[campo]} {valor}: la dicen {veces} de las {len(textos)} lecturas de la hoja entera"
                )
            else:
                leidos = " / ".join(f"«{v}»" for v in cuenta)
                resultado.en_duda.append(Llevado(sesion, campo, ", ".join(cuenta), lectura.tramo.desde, "la hoja entera"))
                lectura.razonado.append(
                    f"{_COMO_SE_DICE[campo]}: en el papel se leyó {leidos} y ninguna lectura lo confirma: revíselo en el papel"
                )
    return resultado


_COMO_SE_DICE = {"fecha": "la fecha", "nombre": "la persona", "numero": "el número", "cedula": "la cédula"}
