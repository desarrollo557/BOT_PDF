"""El canal ruidoso: qué letra confunde cada lector, aprendido, para dar con lo escrito (2026-12-02).

Un lector de manuscritos no se equivoca al azar: el HTR lee «Villannera» por
«Villanueva» (u/n, u/v), el OCR un 9 por un 7, la visión una «ñ» por una
«n». Esas confusiones se aprenden solas de cada corrección del operador y de
la verdad sobre el papel (``aprendizaje.alinear`` y ``aprendizaje.confusiones``
ya las cuentan), y con ellas el bot razona como un paleógrafo:

    P(escrito | leído) ∝ P(leído | escrito) · P(escrito)

``P(leído | escrito)`` es este modelo, letra a letra; ``P(escrito)`` lo da el
léxico del propio bot (nombres confirmados, padrón, ``nombres_hispanos``) o
el modelo de lenguaje propio. El canal propone candidatas; **no decide**: una
candidata que la imagen no apoya (el CTC) nunca se confirma.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from .aprendizaje import alinear, confusiones
from .text_distance import damerau_levenshtein

#: Sin nada aprendido, la parte de letras que un lector de manuscritos lee
#: mal: el CER medido del voto en las 32 hojas de la carpeta 13 rondaba el 10 %.
ERROR_POR_OMISION = 0.10
#: El suavizado de cada confusión: lo que nunca se vio no es imposible.
SUAVIZADO = 0.5
#: Cuántas letras distintas se suponen al repartir lo no visto.
LETRAS = 40
#: Hasta cuántos cambios se mira una candidata del léxico.
DISTANCIA_MAXIMA = 3
#: La previa de una forma que no está en el léxico, por debajo de la más baja
#: del léxico: un paleógrafo que lee «Villannera» piensa en «Villanueva». El
#: canal sólo propone; la imagen (el CTC) decide, y lo leído no se borra.
LOG_PREVIA_DESCONOCIDA = math.log(1e-5)


def _plano(texto: str) -> str:
    return "".join(letra for letra in str(texto or "").upper() if not letra.isspace())


@dataclass(frozen=True, slots=True)
class ModeloDeConfusiones:
    """P(leído | escrito) letra a letra: ``cuentas[escrito][leído]`` veces se leyó así."""

    cuentas: Mapping[str, Mapping[str, int]] = field(default_factory=dict)
    error: float = ERROR_POR_OMISION

    def p_letra(self, leida: str, escrita: str) -> float:
        """P de leer ``leida`` donde está escrito ``escrita`` («» es la letra que falta o sobra)."""
        if leida == escrita:
            return 1.0 - self.error
        fila = self.cuentas.get(escrita) or {}
        total = sum(fila.values())
        return (
            self.error * (fila.get(leida, 0) + SUAVIZADO) / (total + SUAVIZADO * LETRAS)
        )

    def log_p(self, leido: str, escrito: str) -> float:
        """log P(leído | escrito), por la alineación letra a letra."""
        return sum(
            math.log(self.p_letra(a, b))
            for a, b in alinear(_plano(leido), _plano(escrito))
        )

    def como_dict(self) -> dict:
        return {
            "error": round(self.error, 6),
            "cuentas": {k: dict(v) for k, v in sorted(self.cuentas.items())},
        }

    @classmethod
    def de_dict(cls, datos: object) -> ModeloDeConfusiones:
        if not isinstance(datos, Mapping):
            return cls()
        cuentas = {
            str(escrita): {str(leida): int(n) for leida, n in (fila or {}).items()}
            for escrita, fila in (datos.get("cuentas") or {}).items()
        }
        return cls(cuentas=cuentas, error=float(datos.get("error", ERROR_POR_OMISION)))


def aprender(
    pares: Iterable[tuple[str, str]], *, campo: str | None = None
) -> ModeloDeConfusiones:
    """El modelo de los pares (leído, correcto): sus confusiones y su tasa de error por letra."""
    pares = [
        (_plano(leido), _plano(correcto))
        for leido, correcto in pares
        if leido and correcto
    ]
    matriz = confusiones(pares, campo)  # matriz[leído][correcto]
    cuentas: dict[str, dict[str, int]] = {}
    for leida, fila in matriz.items():
        for escrita, veces in fila.items():
            cuentas.setdefault(escrita, {})[leida] = (
                cuentas.get(escrita, {}).get(leida, 0) + veces
            )
    letras = cambios = 0
    for leido, correcto in pares:
        alineado = alinear(leido, correcto)
        letras += len(alineado)
        cambios += sum(1 for a, b in alineado if a != b)
    error = (cambios + 1) / (letras + 10) if letras else ERROR_POR_OMISION
    return ModeloDeConfusiones(cuentas=cuentas, error=min(0.5, max(0.01, error)))


def candidatas(
    leido: str,
    lexico: Mapping[str, float] | Iterable[str],
    modelo: ModeloDeConfusiones | None = None,
    *,
    maximo: int = 5,
    distancia_maxima: int = DISTANCIA_MAXIMA,
) -> list[tuple[str, float]]:
    """Las formas del léxico que mejor explican lo leído, con su probabilidad (canal ruidoso).

    ``lexico`` es {forma: log P(forma)} o una lista (todas igual de probables).
    Lo leído mismo entra siempre como candidata, con la previa de una forma
    desconocida: el canal no puede borrar lo que se leyó, sólo ponerle rivales.
    """
    modelo = modelo or ModeloDeConfusiones()
    previas = (
        dict(lexico) if isinstance(lexico, Mapping) else {forma: 0.0 for forma in lexico}
    )
    plano = _plano(leido)
    if not plano:
        return []
    puntos: dict[str, float] = {}
    for forma, previa in previas.items():
        candidata = _plano(forma)
        if not candidata or abs(len(candidata) - len(plano)) > distancia_maxima:
            continue
        if damerau_levenshtein(plano, candidata) > distancia_maxima:
            continue
        valor = modelo.log_p(plano, candidata) + previa
        puntos[forma] = max(puntos.get(forma, -math.inf), valor)
    if not any(_plano(forma) == plano for forma in puntos):
        puntos[leido] = (
            modelo.log_p(plano, plano)
            + min(previas.values(), default=0.0)
            + LOG_PREVIA_DESCONOCIDA
        )
    mayor = max(puntos.values())
    suma = sum(math.exp(v - mayor) for v in puntos.values())
    ordenadas = sorted(
        ((forma, math.exp(v - mayor) / suma) for forma, v in puntos.items()),
        key=lambda par: -par[1],
    )
    return ordenadas[:maximo]
