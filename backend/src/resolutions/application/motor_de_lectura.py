"""El motor de lectura probabilística de una hoja manuscrita (2026-12-02).

El operador: «vamos a centralizar un sistema que vaya conectado a varios
métodos para llegar a la asertividad por medio de un porcentaje
probabilístico». Este es ese centro, para una hoja:

1. **Las lecturas de pago que ya se hacen** -- el OCR de Mistral con su
   confianza por palabra y la visión -- llegan en ``OcrResult.lecturas``, cada
   una con su familia; la conciliada no vota.
2. **El HTR local** (``LectorHtr``, gratis, en el equipo) lee la hoja renglón por
   renglón y es la tercera familia.
3. **El índice probabilístico** (``domain.indice_probabilistico``) junta las
   tres: cada sitio de la hoja con sus lecturas posibles y su probabilidad.
4. **La segunda pasada contra los píxeles**: en cada sitio donde las familias
   discrepan, cada lectura posible se pone en el renglón del HTR y su matriz
   CTC dice cuál apoya la imagen (``HojaDelHtr.posteriores``); el índice se
   rehace con eso. No cuesta nada: es cuenta en el equipo.

Sin HTR (no está instalado, o «Solo OCR» sin IA), el índice se arma con lo que
haya: nunca se inventa una familia que no leyó.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..domain.buscador_de_parametros import ParametroHallado, buscar_parametros
from ..domain.consenso_de_lectores import (
    FAMILIA_HTR,
    Lectura,
    alinear,
    palabras_con_posicion,
    plano,
)
from ..domain.indice_probabilistico import IndiceDeHoja, PesosDelIndice, indexar
from ..domain.marcas_de_duda import leer_marcas
from ..domain.modelos_base import RegresionLogistica
from .ports import OcrResult

logger = logging.getLogger(__name__)

#: El nombre con que el HTR entra en el índice.
LECTOR_HTR = "kraken-ppocr"

#: Lo que viene con el bot (2026-12-02): el modelo de palabra de partida y la
#: semilla de oro con que se entrenó -- los rasgos y la etiqueta de cada forma
#: de las 32 hojas con verdad de la carpeta 13, sin texto ni nombres --.
ASSETS = Path(__file__).resolve().parents[1] / "assets"
MODELO_DE_PARTIDA = ASSETS / "modelo_de_palabra.json"
SEMILLA_DE_PALABRA = ASSETS / "ejemplos_de_palabra.jsonl"


def modelo_de_partida() -> RegresionLogistica | None:
    """El modelo de palabra que viene con el bot, o ``None`` si no está."""
    try:
        datos = json.loads(MODELO_DE_PARTIDA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    modelo = datos.get("modelo") if isinstance(datos, dict) else None
    return RegresionLogistica.de_dict(modelo) if isinstance(modelo, dict) else None


def semilla_de_palabra() -> list[dict]:
    """Los ejemplos de oro con que se entrenó el modelo de partida."""
    salida: list[dict] = []
    try:
        renglones = SEMILLA_DE_PALABRA.read_text(encoding="utf-8").splitlines()
    except OSError:
        return salida
    for renglon in renglones:
        try:
            dato = json.loads(renglon)
        except ValueError:
            continue
        if isinstance(dato, dict) and isinstance(dato.get("rasgos"), dict):
            salida.append({**dato, "oro": True, "peso": 1.0})
    return salida


class HojaDelHtr(Protocol):
    @property
    def texto(self) -> str: ...

    renglones: tuple[str, ...]

    def posteriores(self, renglon: int, variantes: Sequence[str]) -> list[float] | None: ...


class LectorHtr(Protocol):
    @property
    def disponible(self) -> bool: ...

    def leer_hoja(self, imagen: bytes) -> HojaDelHtr | None: ...


@dataclass(frozen=True)
class LecturaProbabilistica:
    """Lo que el motor sabe de una hoja: su índice, el texto más probable y con qué se armó."""

    indice: IndiceDeHoja
    texto: str
    lecturas: tuple[Lectura, ...]
    hoja: object | None = None
    #: Por sitio, lo que la imagen apoya cada forma (CTC), si se verificó.
    ctc: Mapping[int, Mapping[str, float]] = field(default_factory=dict)
    htr: HojaDelHtr | None = None
    #: Los parámetros que la hoja anuncia con sus rótulos -- nombre, cédula,
    #: fecha, número, folio, radicado… --, sin importar el tipo de documento
    #: (``domain.buscador_de_parametros``, 2026-12-02).
    parametros: tuple[ParametroHallado, ...] = ()


def verificar_contra_la_imagen(
    lecturas: Sequence[Lectura], htr: HojaDelHtr, indice: IndiceDeHoja
) -> dict[int, dict[str, float]]:
    """Por sitio con rivales: la posterior CTC de cada forma, cambiándola en su renglón del HTR."""
    base = leer_marcas(lecturas[0].texto).limpio
    de_la_base = palabras_con_posicion(base)
    del_htr = palabras_con_posicion(htr.texto)
    pares = alinear([plano(p) for p, _, _ in de_la_base], [plano(p) for p, _, _ in del_htr])
    inicios = [0]
    for renglon in htr.renglones:
        inicios.append(inicios[-1] + len(renglon) + 1)
    salida: dict[int, dict[str, float]] = {}
    for posicion in indice.posiciones:
        if len(posicion.hipotesis) < 2:
            continue
        j = pares.get(posicion.orden)
        if j is None:
            continue
        _, a, b = del_htr[j]
        k = max(i for i, inicio in enumerate(inicios[:-1]) if inicio <= a)
        texto = htr.renglones[k]
        a, b = a - inicios[k], b - inicios[k]
        formas = [h.forma for h in posicion.hipotesis]
        repartidas = htr.posteriores(k, [texto[:a] + forma + texto[b:] for forma in formas])
        if repartidas:
            salida[posicion.orden] = {plano(forma): p for forma, p in zip(formas, repartidas, strict=True)}
    return salida


class MotorDeLectura:
    """Junta las familias de lectores de una hoja en su índice probabilístico y lo verifica contra la imagen."""

    def __init__(
        self,
        *,
        htr: LectorHtr | None = None,
        pesos: PesosDelIndice | None = None,
        lexico: Mapping[str, float] | frozenset[str] = frozenset(),
    ) -> None:
        self._htr = htr
        self._pesos = pesos
        self._lexico = lexico

    def leer(self, imagen: bytes, resultado: OcrResult) -> LecturaProbabilistica:
        lecturas = [lectura for lectura in resultado.lecturas if lectura.familia and (lectura.texto or "").strip()]
        if not lecturas and (resultado.text or "").strip():
            lecturas = [Lectura(lector="lector", familia="lector", texto=resultado.text)]
        htr = None
        if self._htr is not None and self._htr.disponible:
            htr = self._htr.leer_hoja(imagen)
            if htr is not None and htr.texto.strip():
                lecturas.append(Lectura(lector=LECTOR_HTR, familia=FAMILIA_HTR, texto=htr.texto))
        alternativas = []
        if resultado.hoja is not None and hasattr(resultado.hoja, "alternativas"):
            alternativas = resultado.hoja.alternativas("lector-de-la-hoja")
        indice = indexar(lecturas, pesos=self._pesos, lexico=self._lexico, alternativas=alternativas)
        ctc: dict[int, dict[str, float]] = {}
        if htr is not None and lecturas:
            try:
                ctc = verificar_contra_la_imagen(lecturas, htr, indice)
            except Exception:  # noqa: BLE001 - la verificación es un extra: sin ella queda el índice
                logger.warning("no se pudo verificar la hoja contra la imagen", exc_info=True)
            if ctc:
                indice = indexar(lecturas, pesos=self._pesos, lexico=self._lexico, alternativas=alternativas, ctc=ctc)
        try:
            parametros = tuple(buscar_parametros(indice))
        except Exception:  # noqa: BLE001 - buscar parámetros es un extra: sin ellos queda el índice
            logger.warning("no se pudieron buscar los parámetros de la hoja", exc_info=True)
            parametros = ()
        return LecturaProbabilistica(
            indice=indice,
            texto=indice.texto_mas_probable(),
            lecturas=tuple(lecturas),
            hoja=resultado.hoja,
            ctc=ctc,
            htr=htr,
            parametros=parametros,
        )
