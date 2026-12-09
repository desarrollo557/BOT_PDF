"""El motor de la garantía: el estado de cada PDF de la corrida y su cuadre, en vivo.

La corrida le cuenta lo que va pasando -- este PDF apareció, éste se tomó, éste
salió del proceso con estos hallazgos -- y el motor decide con
``domain.garantia`` si el PDF puede seguir, mueve sus contadores en O(1) y lo
anota en el ``LibroDeGarantias``. Nunca relee la red: todo lo que sabe se lo
dijeron.

Lo comparten los hilos de la corrida, así que tiene un solo ``threading.Lock``,
corto: bajo él sólo se tocan contadores y se añade al libro. Ninguna E/S de red
pasa por aquí; la del libro es local y casi siempre a un búfer.

Un auditor que revienta no tumba la corrida (``auditar``): se registra como
hallazgo y el PDF sigue como si el auditor no hubiera estado.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from ..domain.garantia import (
    ESTADO_TRAS,
    ORIGINAL_SIN_HUELLA,
    Cuadre,
    Estado,
    Etapa,
    Hallazgo,
    Severidad,
    frena,
    retiene,
    transicion,
)
from .ports import LibroDeGarantias

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Veredicto:
    """Lo que el motor dice de una etapa: si el PDF sigue, y por qué no."""

    puede_seguir: bool
    hallazgos: tuple[Hallazgo, ...] = ()


class LibroEnMemoria:
    """Un ``LibroDeGarantias`` sin disco: para las pruebas y para la corrida sin directorio de datos."""

    def __init__(self) -> None:
        self._eventos: list[dict] = []
        self._cerrojo = threading.Lock()

    def anotar(self, evento: dict) -> None:
        with self._cerrojo:
            self._eventos.append(dict(evento))

    def vaciar(self) -> None:
        return None

    def eventos(self) -> list[dict]:
        with self._cerrojo:
            return [dict(e) for e in self._eventos]


def _a_dict(hallazgo: Hallazgo) -> dict[str, str]:
    return {
        "etapa": hallazgo.etapa.value,
        "severidad": hallazgo.severidad.value,
        "motivo": hallazgo.motivo,
        "prueba": hallazgo.prueba,
    }


def _de_dict(datos: dict) -> Hallazgo:
    return Hallazgo(
        etapa=Etapa(datos["etapa"]),
        severidad=Severidad(datos["severidad"]),
        motivo=str(datos.get("motivo") or ""),
        prueba=str(datos.get("prueba") or ""),
    )


class MotorDeGarantia:
    """El estado de cada PDF de una corrida y el cuadre de todos ellos."""

    def __init__(self, libro: LibroDeGarantias) -> None:
        self.libro = libro
        self._cerrojo = threading.Lock()
        self._cuadre = Cuadre()
        #: Por PDF: su estado y cuántas hojas tiene (0 si todavía no se sabe).
        self._pdfs: dict[str, tuple[Estado, int]] = {}
        #: Los PDF cuyo original no se puede mover ni borrar (huella vacía).
        self._intocables: set[str] = set()
        #: Las carpetas sin leer ya contadas: el recorrido de la auditoría de
        #: cierre vuelve a pasar por ellas y no son dos.
        self._sin_leer: set[str] = set()

    # --- lo que cuenta la corrida ---------------------------------------------

    def descubierto(self, pdf: str, paginas: int | None = None) -> None:
        """El recorrido encontró ``pdf``. Uno ya conocido no se cuenta dos veces;
        uno que había fallado vuelve a estar pendiente (se reintenta)."""
        self._registrar({"t": "descubierto", "pdf": pdf, "paginas": int(paginas or 0)})

    def ya_entregado(self, pdf: str, paginas: int | None = None) -> None:
        """``pdf`` ya tiene su constancia de una corrida anterior: cuenta como cerrado."""
        self._registrar({"t": "ya_entregado", "pdf": pdf, "paginas": int(paginas or 0)})

    def en_la_etapa(
        self,
        pdf: str,
        etapa: Etapa,
        hallazgos: Iterable[Hallazgo] = (),
        paginas: int | None = None,
    ) -> Veredicto:
        """``pdf`` terminó ``etapa`` con estos hallazgos: ¿puede seguir?

        FRENA lo deja fallido y RETIENE, retenido; si no, pasa al estado que
        sigue a la etapa. Una transición que no está permitida -- disponer el
        original de un PDF que no se cerró -- tampoco sigue.
        """
        return self._registrar(
            {
                "t": "etapa",
                "pdf": pdf,
                "etapa": Etapa(etapa).value,
                "paginas": int(paginas or 0),
                "hallazgos": [_a_dict(h) for h in hallazgos],
            }
        )

    def auditar(
        self,
        pdf: str,
        etapa: Etapa,
        auditor: Callable[[], Iterable[Hallazgo]],
        paginas: int | None = None,
    ) -> Veredicto:
        """Corre ``auditor`` y pasa lo que diga a ``en_la_etapa``. Si revienta,
        lo que se registra es eso, como hallazgo que anota, y el PDF sigue."""
        try:
            hallazgos = list(auditor())
        except Exception as error:  # noqa: BLE001 - un auditor no tumba la corrida
            logger.warning("el auditor de %s falló con %s", etapa, pdf, exc_info=True)
            hallazgos = [
                Hallazgo(Etapa(etapa), Severidad.ANOTA, f"el auditor falló: {type(error).__name__}", prueba=str(error))
            ]
        return self.en_la_etapa(pdf, etapa, hallazgos, paginas)

    def anotar(self, pdf: str, hallazgo: Hallazgo) -> None:
        """Un hallazgo de ``pdf`` que no lo mueve de estado: el original que se
        deja en su sitio, un aviso de una etapa que ya pasó."""
        self._registrar({"t": "anota", "pdf": pdf, "hallazgo": _a_dict(hallazgo)})

    def carpeta_sin_leer(self, ruta: str, motivo: str = "") -> None:
        """Una carpeta del origen que no se dejó recorrer: sus PDF no se cuentan (F3)."""
        self._registrar({"t": "carpeta_sin_leer", "ruta": str(ruta), "motivo": str(motivo)})

    # --- lo que se pregunta -----------------------------------------------------

    def estado(self, pdf: str) -> Estado | None:
        with self._cerrojo:
            conocido = self._pdfs.get(pdf)
            return conocido[0] if conocido else None

    def puede_disponer_el_original(self, pdf: str) -> bool:
        """Sólo un PDF cerrado y con huella deja mover o borrar su original."""
        with self._cerrojo:
            conocido = self._pdfs.get(pdf)
            return bool(conocido and conocido[0] is Estado.CERRADO and pdf not in self._intocables)

    def as_dict(self, terminada: bool = False) -> dict[str, object]:
        with self._cerrojo:
            return self._cuadre.as_dict(terminada)

    def vaciar(self) -> None:
        """Lleva el libro al disco: antes de una constancia o de tocar un original."""
        self.libro.vaciar()

    @classmethod
    def desde_el_libro(cls, libro: LibroDeGarantias) -> MotorDeGarantia:
        """El motor tal como estaba, rehecho con lo que dice el libro en un pase lineal."""
        motor = cls(libro)
        for evento in libro.eventos():
            try:
                motor._aplicar(evento)
            except (KeyError, ValueError, TypeError):
                logger.warning("evento de garantía ilegible: %r", evento)
        return motor

    # --- por dentro -------------------------------------------------------------

    def _registrar(self, evento: dict) -> Veredicto:
        with self._cerrojo:
            veredicto = self._aplicar(evento)
            self.libro.anotar(evento)
        return veredicto

    def _aplicar(self, evento: dict) -> Veredicto:
        """Lo que el evento hace con los contadores. Sin cerrojo: quien llama lo tiene."""
        tipo = evento["t"]
        if tipo == "carpeta_sin_leer":
            ruta = str(evento.get("ruta") or "")
            if ruta not in self._sin_leer:
                self._sin_leer.add(ruta)
                self._cuadre.carpeta_sin_leer()
            return Veredicto(True)
        pdf = str(evento["pdf"])
        paginas = int(evento.get("paginas") or 0)
        if tipo == "descubierto":
            conocido = self._pdfs.get(pdf)
            if conocido is None:
                self._descubrir(pdf, paginas)
            elif conocido[0] is Estado.FALLIDO:
                self._mover(pdf, Estado.DESCUBIERTO, paginas)
            return Veredicto(True)
        if tipo == "ya_entregado":
            if pdf not in self._pdfs:
                self._descubrir(pdf, paginas)
            estado = self._pdfs[pdf][0]
            if estado in (Estado.CERRADO, Estado.ORIGINAL_DISPUESTO):
                return Veredicto(True)
            # Lo entregó otro equipo, también si aquí había fallado o se retuvo.
            if estado in (Estado.FALLIDO, Estado.RETENIDO) or transicion(estado, Estado.CERRADO) is None:
                self._mover(pdf, Estado.CERRADO, paginas)
                self._cuadre.ya_entregados += 1
            return Veredicto(True)
        if tipo == "anota":
            if pdf not in self._pdfs:
                self._descubrir(pdf, paginas)
            hallazgo = _de_dict(evento["hallazgo"])
            self._cuadre.sumar_hallazgo(pdf, hallazgo)
            return Veredicto(True, (hallazgo,))
        if tipo == "etapa":
            return self._etapa(pdf, Etapa(evento["etapa"]), [_de_dict(h) for h in evento.get("hallazgos") or ()], paginas)
        raise ValueError(f"evento desconocido: {tipo}")

    def _descubrir(self, pdf: str, paginas: int) -> None:
        self._pdfs[pdf] = (Estado.DESCUBIERTO, paginas)
        self._cuadre.mover(None, Estado.DESCUBIERTO, paginas)

    def _mover(self, pdf: str, hacia: Estado, paginas: int) -> None:
        estado, sabidas = self._pdfs[pdf]
        if paginas and not sabidas and estado not in (Estado.CERRADO, Estado.RETENIDO, Estado.ORIGINAL_DISPUESTO):
            # Se supo cuántas hojas tenía después de descubrirlo.
            self._cuadre.sumar_paginas_del_origen(paginas)
            sabidas = paginas
        self._cuadre.mover(estado, hacia, sabidas)
        self._pdfs[pdf] = (hacia, sabidas)

    def _etapa(self, pdf: str, etapa: Etapa, hallazgos: list[Hallazgo], paginas: int) -> Veredicto:
        if pdf not in self._pdfs:
            # Una ruta que no pasó por el recorrido -- un PDF suelto -- también cuenta.
            self._descubrir(pdf, paginas)
        estado = self._pdfs[pdf][0]
        if frena(hallazgos):
            hacia = Estado.FALLIDO
        elif estado is Estado.RETENIDO:
            # Un retenido sigue su camino -- su entrega, su constancia
            # «retenida» -- sin dejar de serlo: la corrida siguiente lo rehace.
            hacia = Estado.RETENIDO
        elif retiene(hallazgos):
            hacia = Estado.RETENIDO
        else:
            hacia = ESTADO_TRAS.get(etapa, estado)
        invalida = transicion(estado, hacia)
        if invalida is not None:
            hallazgos = [*hallazgos, invalida]
        for hallazgo in hallazgos:
            self._cuadre.sumar_hallazgo(pdf, hallazgo)
            if hallazgo.etapa is Etapa.ORIGINAL and hallazgo.motivo == ORIGINAL_SIN_HUELLA:
                self._intocables.add(pdf)
        if invalida is not None:
            return Veredicto(False, tuple(hallazgos))
        self._mover(pdf, hacia, paginas)
        # La etapa que lo retiene lo para; las de un PDF ya retenido, sólo si frenan.
        sigue = hacia is not Estado.FALLIDO and not (hacia is Estado.RETENIDO and estado is not Estado.RETENIDO)
        return Veredicto(sigue, tuple(hallazgos))
