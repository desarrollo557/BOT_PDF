"""La garantía de la entrega: en qué estado está cada PDF y si la etapa cumplió.

Hasta ahora nada impedía que un PDF dañado o incompleto llegara al destino:
«Revisión» sólo anota, la comprobación hoja por hoja era sobre la copia local y
la auditoría de cierre sólo corre al terminar. Aquí está lo que falta, sin una
sola línea de E/S:

- **Un estado por PDF** (``Estado``) con las transiciones permitidas escritas a
  la vista. Una transición que no está en la tabla no lanza: devuelve un
  ``Hallazgo``, porque un auditor que tumba la corrida es peor que el fallo que
  quería atrapar.
- **Un contrato por etapa**: funciones puras que reciben lo que la etapa ya
  produjo -- los bytes de la copia, el informe del proceso, lo que se leyó de
  vuelta en el destino -- y dicen qué no cuadra, con su ``Severidad``. ``FRENA``
  detiene el paso siguiente (sin constancia y sin tocar el original),
  ``RETIENE`` deja el PDF para la corrida siguiente y ``ANOTA`` sólo avisa.
- **El cuadre de la corrida** (``Cuadre``): contadores que se mueven en O(1)
  por PDF, sin releer la red, y que tienen que cuadrar siempre:
  ``descubiertos == pendientes + en_curso + cerrados + fallidos + retenidos``.

Los auditores frenan lo que no es íntegro; no corrigen datos. Las reglas de
corte, los nombres y el FUID del cliente no pasan por aquí.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class Etapa(StrEnum):
    """Por dónde pasa un PDF, en orden, de la toma al FUID."""

    TOMA = "toma"
    PROCESO = "proceso"
    ESCRITURA = "escritura"
    ENTREGA = "entrega"
    CONSTANCIA = "constancia"
    ORIGINAL = "original"
    FUID = "fuid"


class Severidad(StrEnum):
    """Qué hace el hallazgo con el PDF."""

    #: No sigue: ni constancia ni original. Se reintenta y se anota.
    FRENA = "frena"
    #: Se queda para la corrida siguiente, con el original en su sitio.
    RETIENE = "retiene"
    #: Sigue; el operador lo ve.
    ANOTA = "anota"


class Estado(StrEnum):
    """Dónde está un PDF dentro de la corrida."""

    DESCUBIERTO = "descubierto"
    TOMADO = "tomado"
    PROCESADO = "procesado"
    ENTREGADO = "entregado"
    CERRADO = "cerrado"
    ORIGINAL_DISPUESTO = "original_dispuesto"
    FALLIDO = "fallido"
    RETENIDO = "retenido"


#: Las transiciones permitidas. El camino feliz admite saltar hacia adelante
#: (una ruta que escribe directamente en el destino no tiene «entregado» aparte
#: de «procesado»), nunca hacia atrás: lo cerrado no vuelve a fallar ni a
#: estar en curso. De fallido o retenido sólo se sale para volver a empezar.
TRANSICIONES: Mapping[Estado, frozenset[Estado]] = {
    Estado.DESCUBIERTO: frozenset(
        {Estado.TOMADO, Estado.PROCESADO, Estado.ENTREGADO, Estado.CERRADO, Estado.FALLIDO, Estado.RETENIDO}
    ),
    Estado.TOMADO: frozenset({Estado.PROCESADO, Estado.ENTREGADO, Estado.CERRADO, Estado.FALLIDO, Estado.RETENIDO}),
    Estado.PROCESADO: frozenset({Estado.ENTREGADO, Estado.CERRADO, Estado.FALLIDO, Estado.RETENIDO}),
    Estado.ENTREGADO: frozenset({Estado.CERRADO, Estado.FALLIDO, Estado.RETENIDO}),
    Estado.CERRADO: frozenset({Estado.ORIGINAL_DISPUESTO}),
    Estado.ORIGINAL_DISPUESTO: frozenset(),
    Estado.FALLIDO: frozenset({Estado.DESCUBIERTO, Estado.TOMADO}),
    # Un retenido cuya entrega después falla, falló.
    Estado.RETENIDO: frozenset({Estado.DESCUBIERTO, Estado.FALLIDO}),
}

#: En qué estado queda un PDF cuando la etapa cumple. Las que no aparecen
#: (escritura, FUID) no mueven el PDF: comprueban algo dentro de otra etapa.
ESTADO_TRAS: Mapping[Etapa, Estado] = {
    Etapa.TOMA: Estado.TOMADO,
    Etapa.PROCESO: Estado.PROCESADO,
    Etapa.ENTREGA: Estado.ENTREGADO,
    Etapa.CONSTANCIA: Estado.CERRADO,
    Etapa.ORIGINAL: Estado.ORIGINAL_DISPUESTO,
}


@dataclass(frozen=True, slots=True)
class Hallazgo:
    """Algo que no cuadra en una etapa, con lo que hace y por qué."""

    etapa: Etapa
    severidad: Severidad
    motivo: str
    #: Lo que se midió, para quien quiera comprobarlo: tamaños, hojas, rutas.
    prueba: str = ""


def transicion(desde: Estado, hacia: Estado) -> Hallazgo | None:
    """``None`` si se puede pasar de ``desde`` a ``hacia``; si no, el hallazgo.

    Quedarse en el mismo estado no es una transición y siempre vale: un PDF
    que se reintenta en la misma etapa no es un error del motor.
    """
    if desde is hacia or hacia in TRANSICIONES[desde]:
        return None
    return Hallazgo(
        etapa=_etapa_de(hacia),
        severidad=Severidad.ANOTA,
        motivo=f"transición inválida: de {desde} a {hacia}",
    )


def _etapa_de(estado: Estado) -> Etapa:
    for etapa, destino in ESTADO_TRAS.items():
        if destino is estado:
            return etapa
    return Etapa.TOMA


def frena(hallazgos: Iterable[Hallazgo]) -> bool:
    return any(h.severidad is Severidad.FRENA for h in hallazgos)


def retiene(hallazgos: Iterable[Hallazgo]) -> bool:
    return any(h.severidad is Severidad.RETIENE for h in hallazgos)


# --- los contratos de cada etapa ---------------------------------------------

#: El motivo del hallazgo que deja el original donde está (huella vacía).
ORIGINAL_SIN_HUELLA = "huella vacía: el original no se puede disponer"


def auditar_la_toma(
    bytes_origen: int | None,
    bytes_copia: int | None,
    huella: tuple[int, int] | None,
) -> list[Hallazgo]:
    """La copia local tiene que ser el original: el mismo tamaño y una huella.

    Otros bytes FRENAN: lo que se procese no sería lo que hay en la red; sin
    copia, también. ``bytes_origen`` es ``None`` cuando no se sabe -- el
    recorrido no trajo la huella --, y entonces no hay con qué comparar. Una
    huella vacía o ausente no frena la copia, pero sin ella no se puede probar
    después que el original que se mueve o se borra es el que se copió: se
    anota con la etapa ``original`` y ``puede_disponer_el_original`` dirá que no.
    """
    hallazgos: list[Hallazgo] = []
    if bytes_copia is None or (bytes_origen is not None and bytes_origen != bytes_copia):
        hallazgos.append(
            Hallazgo(
                Etapa.TOMA,
                Severidad.FRENA,
                "la copia local no es el original",
                prueba=f"origen={bytes_origen} copia={bytes_copia}",
            )
        )
    if huella is None or tuple(huella) == (0, 0):
        hallazgos.append(Hallazgo(Etapa.ORIGINAL, Severidad.ANOTA, ORIGINAL_SIN_HUELLA, prueba=f"huella={huella}"))
    return hallazgos


def puede_disponer_el_original(hallazgos: Iterable[Hallazgo]) -> bool:
    """Si con estos hallazgos el original se puede mover o borrar."""
    return not any(h.etapa is Etapa.ORIGINAL and h.motivo == ORIGINAL_SIN_HUELLA for h in hallazgos)


#: Qué hace cada tipo de problema de ``comprobacion_de_la_entrega``.
_SEVERIDAD_DEL_PROBLEMA: Mapping[str, Severidad] = {
    "no_abre": Severidad.FRENA,
    "hojas": Severidad.FRENA,
    "fuera": Severidad.FRENA,
    "doble": Severidad.FRENA,
    # La huella de una hoja puede fallar (un escaneo con ruido, una hoja
    # casi en blanco): que no case no prueba que falte nada.
    "ajena": Severidad.ANOTA,
}


def _tipo_por_el_texto(texto: str) -> str:
    """El tipo de un problema escrito antes de que lo llevara: por su texto."""
    if "no se dejó abrir" in texto:
        return "no_abre"
    if "en ningún PDF" in texto:
        return "fuera"
    if "en más de un PDF" in texto:
        return "doble"
    if " hojas y debía tener " in texto:
        return "hojas"
    return "ajena"


def salidas_declaradas(informe: Mapping[str, object] | None) -> int:
    """Cuántos PDF dice el informe que escribió (``outputs``): los que la entrega tiene que llevar.

    Sin ``outputs`` no se sabe, y se dice 0: nada que exigir.
    """
    salidas = (informe or {}).get("outputs")
    if isinstance(salidas, int) and not isinstance(salidas, bool):
        return max(0, salidas)
    if not isinstance(salidas, (list, tuple)):
        return 0
    cuantas = 0
    for salida in salidas:
        nombre = salida.get("file_name") or salida.get("name") if isinstance(salida, Mapping) else salida
        if str(nombre or "").lower().endswith(".pdf"):
            cuantas += 1
    return cuantas


def auditar_el_proceso(informe: Mapping[str, object] | None) -> list[Hallazgo]:
    """Lo que el proceso dice de sí mismo, leído como contrato.

    Un libro que no se pudo dividir (``division_error``) se RETIENE: se
    entregaría entero y la corrida siguiente lo vuelve a intentar. De la
    comprobación hoja por hoja, un PDF que no abre o con otro número de hojas,
    y una hoja del original que no está en ningún PDF o está en dos, FRENAN.
    """
    if not informe:
        return []
    hallazgos: list[Hallazgo] = []
    division = informe.get("division_error")
    if division:
        hallazgos.append(Hallazgo(Etapa.PROCESO, Severidad.RETIENE, "el libro no se pudo dividir", prueba=str(division)))
    comprobacion = informe.get("comprobacion_de_la_entrega")
    if isinstance(comprobacion, Mapping):
        for problema in comprobacion.get("problemas") or ():
            if not isinstance(problema, Mapping):
                continue
            texto = str(problema.get("texto") or "")
            tipo = str(problema.get("tipo") or _tipo_por_el_texto(texto))
            hallazgos.append(
                Hallazgo(
                    Etapa.ESCRITURA,
                    _SEVERIDAD_DEL_PROBLEMA.get(tipo, Severidad.ANOTA),
                    texto or tipo,
                    prueba=f"tipo={tipo} archivo={problema.get('archivo')} hoja={problema.get('pagina')}",
                )
            )
    return hallazgos


def auditar_la_entrega(
    salidas_declaradas: int,
    esperadas: Mapping[str, int],
    entregadas: Mapping[str, tuple[int, bool | None]],
) -> list[Hallazgo]:
    """Lo que llegó al destino contra lo que se escribió en local.

    ``esperadas``: tamaño de cada salida local, por su ruta relativa.
    ``entregadas``: por la misma ruta, el tamaño en el destino y si la lectura
    de vuelta la dio por copia exacta (``None`` si no se comprobó).

    Nada entregado cuando el proceso declaró salidas FRENA: es la fuga de la
    constancia completa sin archivos (F1), cuando la búsqueda de las salidas
    falló y la lista vino vacía. Un archivo que falta, con otros bytes o que no
    se lee de vuelta igual, también FRENA.
    """
    hallazgos: list[Hallazgo] = []
    if salidas_declaradas > 0 and not entregadas:
        hallazgos.append(
            Hallazgo(
                Etapa.ENTREGA,
                Severidad.FRENA,
                "nada que entregar y el proceso declaró salidas",
                prueba=f"declaradas={salidas_declaradas} esperadas={len(esperadas)}",
            )
        )
        return hallazgos
    for ruta, tamano in esperadas.items():
        llegado = entregadas.get(ruta)
        if llegado is None:
            hallazgos.append(Hallazgo(Etapa.ENTREGA, Severidad.FRENA, f"no llegó al destino: {ruta}"))
            continue
        bytes_destino, exacta = llegado
        if bytes_destino != tamano:
            hallazgos.append(
                Hallazgo(
                    Etapa.ENTREGA,
                    Severidad.FRENA,
                    f"otros bytes en el destino: {ruta}",
                    prueba=f"local={tamano} destino={bytes_destino}",
                )
            )
        elif exacta is False:
            hallazgos.append(Hallazgo(Etapa.ENTREGA, Severidad.FRENA, f"la copia en el destino no es exacta: {ruta}"))
    return hallazgos


# --- el cuadre de la corrida ---------------------------------------------------

#: En qué casilla del cuadre cuenta cada estado.
_CASILLA: Mapping[Estado, str] = {
    Estado.DESCUBIERTO: "pendientes",
    Estado.TOMADO: "en_curso",
    Estado.PROCESADO: "en_curso",
    Estado.ENTREGADO: "en_curso",
    Estado.CERRADO: "cerrados",
    Estado.ORIGINAL_DISPUESTO: "cerrados",
    Estado.FALLIDO: "fallidos",
    Estado.RETENIDO: "retenidos",
}

#: Cuántos hallazgos recientes se guardan para la pantalla.
ULTIMOS = 50


@dataclass(slots=True)
class Cuadre:
    """Los contadores de la corrida. Cada movimiento es O(1)."""

    descubiertos: int = 0
    pendientes: int = 0
    en_curso: int = 0
    cerrados: int = 0
    fallidos: int = 0
    retenidos: int = 0
    ya_entregados: int = 0
    paginas_del_origen: int = 0
    paginas_entregadas: int = 0
    paginas_retenidas: int = 0
    carpetas_sin_leer: int = 0
    hallazgos: dict[str, int] = field(default_factory=lambda: {etapa.value: 0 for etapa in Etapa})
    ultimos_hallazgos: deque[dict[str, str]] = field(default_factory=lambda: deque(maxlen=ULTIMOS))

    def mover(self, pdf_desde: Estado | None, hacia: Estado, paginas: int = 0) -> None:
        """Un PDF pasa de ``pdf_desde`` (``None``: recién descubierto) a ``hacia``.

        No valida la transición -- eso es de ``transicion`` --: sólo cuenta,
        para que el cuadre cuadre aunque el motor decida dejar pasar algo.
        """
        if pdf_desde is None:
            self.descubiertos += 1
            self.paginas_del_origen += paginas
        else:
            casilla = _CASILLA[pdf_desde]
            setattr(self, casilla, getattr(self, casilla) - 1)
            if casilla == "retenidos":
                self.paginas_retenidas -= paginas
            elif casilla == "cerrados":
                self.paginas_entregadas -= paginas
        casilla = _CASILLA[hacia]
        setattr(self, casilla, getattr(self, casilla) + 1)
        if casilla == "retenidos":
            self.paginas_retenidas += paginas
        elif casilla == "cerrados":
            self.paginas_entregadas += paginas

    def sumar_paginas_del_origen(self, paginas: int) -> None:
        """Las hojas de un PDF que se descubrió sin saber cuántas tenía."""
        self.paginas_del_origen += paginas

    def sumar_hallazgo(self, pdf: str, hallazgo: Hallazgo) -> None:
        self.hallazgos[hallazgo.etapa.value] = self.hallazgos.get(hallazgo.etapa.value, 0) + 1
        self.ultimos_hallazgos.append(
            {
                "pdf": pdf,
                "etapa": hallazgo.etapa.value,
                "severidad": hallazgo.severidad.value,
                "motivo": hallazgo.motivo,
            }
        )

    def carpeta_sin_leer(self) -> None:
        """Una carpeta del origen que no se dejó recorrer (F3): lo que tenga no se cuenta."""
        self.carpetas_sin_leer += 1

    @property
    def cuadra(self) -> bool:
        return self.descubiertos == self.pendientes + self.en_curso + self.cerrados + self.fallidos + self.retenidos

    def dictamen(self, terminada: bool = False) -> str:
        """Lo que se puede decir de la entrega con lo que se sabe ahora.

        Mientras la corrida sigue, «en curso»: el recorrido puede estar
        descubriendo todavía. Al terminar, cualquier PDF sin cerrar, una
        carpeta sin leer o un cuadre que no cuadra es «con faltantes»; si sólo
        quedan retenidos, «con retenidos»; si no, «completa».
        """
        if not terminada:
            return "en curso"
        if self.pendientes or self.en_curso or self.fallidos or self.carpetas_sin_leer or not self.cuadra:
            return "con faltantes"
        if self.retenidos:
            return "con retenidos"
        return "completa"

    def as_dict(self, terminada: bool = False) -> dict[str, object]:
        return {
            "descubiertos": self.descubiertos,
            "pendientes": self.pendientes,
            "en_curso": self.en_curso,
            "cerrados": self.cerrados,
            "fallidos": self.fallidos,
            "retenidos": self.retenidos,
            "ya_entregados": self.ya_entregados,
            "paginas_del_origen": self.paginas_del_origen,
            "paginas_entregadas": self.paginas_entregadas,
            "paginas_retenidas": self.paginas_retenidas,
            "carpetas_sin_leer": self.carpetas_sin_leer,
            "hallazgos": {etapa.value: self.hallazgos.get(etapa.value, 0) for etapa in Etapa},
            "ultimos_hallazgos": [dict(h) for h in self.ultimos_hallazgos],
            "dictamen": self.dictamen(terminada),
            "cuadra": self.cuadra,
        }
