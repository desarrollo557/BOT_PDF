"""De una puntuación a una probabilidad que se cumple, y los frenos para no creérsela de más (2026-12-02).

El operador: «necesito que el bot sea asertivo… llegar a la asertividad por
medio de un porcentaje probabilístico», con un margen de error «muy pero muy
pequeño». Un porcentaje sólo sirve si se cumple: de los datos que el bot da
al 95 %, se equivocan 5 de cada 100. Eso es estar **calibrado**, y aquí están
las piezas para lograrlo y para medirlo, en Python puro:

* ``Platt``: la sigmoide que lleva una puntuación cruda a una probabilidad,
  ajustada sobre casos con su verdad.
* ``isotonica``: la calibración monótona por tramos (PAV), sin suponer forma.
* ``ece`` y ``brier``: cuánto se aparta lo dicho de lo que pasó.
* ``wilson_superior``: con 0 errores en 100 casos no se sabe que el error es
  0 %; se sabe que, con 95 % de confianza, no pasa del ~3,7 %. Es la cota que
  se le exige a lo CONFIRMADO.
* ``beta_inferior``: con pocos casos, la probabilidad que se usa para decidir
  es la de abajo, no la media: el freno a la sobreconfianza.
* ``umbral_para``: el umbral más bajo cuyos confirmados cumplen el objetivo.

Nada de esto sabe de manuscritos: recibe números y verdades.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

#: z de una cota al 95 % de una cola: la de Wilson y la de la Beta.
Z_95 = 1.959964
#: La media y la fuerza de la previa de la Beta: sin casos, una probabilidad
#: dicha vale como 8 aciertos de 10, no como certeza.
MEDIA_PREVIA = 0.8
FUERZA_PREVIA = 10.0


def sigmoide(valor: float) -> float:
    if valor >= 0:
        return 1.0 / (1.0 + math.exp(-valor))
    exp = math.exp(valor)
    return exp / (1.0 + exp)


def logit(p: float, borde: float = 1e-6) -> float:
    p = min(1.0 - borde, max(borde, p))
    return math.log(p / (1.0 - p))


# -- Platt ---------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Platt:
    """P = sigmoide(a · puntuación + b)."""

    a: float = 1.0
    b: float = 0.0
    #: Con cuántos casos se ajustó: el freno de la Beta lo usa.
    casos: int = 0

    def probabilidad(self, puntuacion: float) -> float:
        return sigmoide(self.a * puntuacion + self.b)

    @classmethod
    def ajustar(
        cls,
        puntuaciones: Sequence[float],
        aciertos: Sequence[bool],
        *,
        vueltas: int = 200,
        pesos: Sequence[float] | None = None,
    ) -> Platt:
        """El Platt de esos casos, por Newton, con los objetivos suavizados de Platt (1999).

        Los objetivos no son 0 y 1 sino (N₊+1)/(N₊+2) y 1/(N₋+2): con pocos
        casos, ningún acierto vale como certeza.
        """
        n = len(puntuaciones)
        if n == 0 or n != len(aciertos):
            return cls()
        w = list(pesos) if pesos is not None else [1.0] * n
        positivos = sum(wi for wi, ok in zip(w, aciertos, strict=True) if ok)
        negativos = sum(wi for wi, ok in zip(w, aciertos, strict=True) if not ok)
        alto = (positivos + 1.0) / (positivos + 2.0)
        bajo = 1.0 / (negativos + 2.0)
        objetivo = [alto if ok else bajo for ok in aciertos]
        if max(puntuaciones) - min(puntuaciones) < 1e-9:
            # Todas con la misma puntuación: la pendiente no se puede saber; sólo
            # se ajusta el desplazamiento, para que dé la tasa de acierto suavizada.
            media = sum(t * wi for t, wi in zip(objetivo, w, strict=True)) / (sum(w) or 1.0)
            return cls(a=1.0, b=logit(media) - puntuaciones[0], casos=n)
        a, b = 1.0, logit((positivos + 1.0) / (positivos + negativos + 2.0))
        for _ in range(vueltas):
            ga = gb = haa = hab = hbb = 0.0
            for x, t, wi in zip(puntuaciones, objetivo, w, strict=True):
                p = sigmoide(a * x + b)
                d = (p - t) * wi
                v = max(p * (1.0 - p), 1e-12) * wi
                ga += d * x
                gb += d
                haa += v * x * x
                hab += v * x
                hbb += v
            haa += 1e-9
            hbb += 1e-9
            det = haa * hbb - hab * hab
            if abs(det) < 1e-18:
                break
            da = (hbb * ga - hab * gb) / det
            db = (haa * gb - hab * ga) / det
            a, b = a - da, b - db
            if abs(da) < 1e-10 and abs(db) < 1e-10:
                break
        return cls(a=a, b=b, casos=n)

    def como_dict(self) -> dict:
        return {"a": round(self.a, 6), "b": round(self.b, 6), "casos": self.casos}

    @classmethod
    def de_dict(cls, datos: object) -> Platt:
        if not isinstance(datos, dict):
            return cls()
        return cls(
            a=float(datos.get("a", 1.0)),
            b=float(datos.get("b", 0.0)),
            casos=int(datos.get("casos", 0)),
        )


# -- isotónica (PAV) -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Tramos:
    """Una función escalonada creciente: hasta ``bordes[i]``, vale ``valores[i]``."""

    bordes: tuple[float, ...]
    valores: tuple[float, ...]

    def probabilidad(self, puntuacion: float) -> float:
        if not self.bordes:
            return 0.5
        for borde, valor in zip(self.bordes, self.valores, strict=True):
            if puntuacion <= borde:
                return valor
        return self.valores[-1]


def isotonica(puntuaciones: Sequence[float], aciertos: Sequence[bool]) -> Tramos:
    """La calibración monótona que mejor se ajusta a los casos (pool-adjacent-violators)."""
    casos = sorted(zip(puntuaciones, aciertos, strict=True), key=lambda par: par[0])
    bloques: list[list[float]] = []  # [suma de aciertos, cuántos, borde]
    for x, ok in casos:
        bloques.append([1.0 if ok else 0.0, 1.0, x])
        while (
            len(bloques) >= 2
            and bloques[-2][0] / bloques[-2][1] > bloques[-1][0] / bloques[-1][1]
        ):
            ultimo = bloques.pop()
            bloques[-1][0] += ultimo[0]
            bloques[-1][1] += ultimo[1]
            bloques[-1][2] = ultimo[2]
    return Tramos(
        bordes=tuple(b[2] for b in bloques), valores=tuple(b[0] / b[1] for b in bloques)
    )


# -- medir --------------------------------------------------------------------------------------------


def brier(probabilidades: Sequence[float], aciertos: Sequence[bool]) -> float:
    """El error cuadrático medio de lo dicho: 0 es perfecto; decir siempre 50 % da 0,25."""
    if not probabilidades:
        return 0.0
    return sum(
        (p - (1.0 if ok else 0.0)) ** 2
        for p, ok in zip(probabilidades, aciertos, strict=True)
    ) / len(probabilidades)


def ece(
    probabilidades: Sequence[float], aciertos: Sequence[bool], cubetas: int = 5
) -> float:
    """El error de calibración esperado: por cubetas de probabilidad, lo dicho contra lo que pasó."""
    n = len(probabilidades)
    if n == 0:
        return 0.0
    total = 0.0
    for k in range(cubetas):
        bajo, alto = k / cubetas, (k + 1) / cubetas
        dentro = [
            (p, ok)
            for p, ok in zip(probabilidades, aciertos, strict=True)
            if bajo <= p < alto or (k == cubetas - 1 and p == 1.0)
        ]
        if dentro:
            media = sum(p for p, _ in dentro) / len(dentro)
            tasa = sum(1 for _, ok in dentro if ok) / len(dentro)
            total += len(dentro) / n * abs(media - tasa)
    return total


def wilson_superior(errores: int, casos: int, z: float = Z_95) -> float:
    """La cota superior de Wilson de la tasa de error: lo peor que el error puede ser, con 95 % de confianza."""
    if casos <= 0:
        return 1.0
    p = errores / casos
    centro = p + z * z / (2 * casos)
    margen = z * math.sqrt(p * (1 - p) / casos + z * z / (4 * casos * casos))
    return min(1.0, (centro + margen) / (1 + z * z / casos))


def wilson_inferior(errores: int, casos: int, z: float = Z_95) -> float:
    """La cota inferior de Wilson de la tasa de error: lo menos que puede ser, con 95 % de confianza.

    Sirve para decir «hay pruebas de que se equivoca más de tanto»: con un
    error en diez casos es 0,018; con tres, 0,108 (2026-12-04, la auditoría del
    consenso en ``application/aprendizaje_automatico.py``).
    """
    if casos <= 0:
        return 0.0
    p = errores / casos
    centro = p + z * z / (2 * casos)
    margen = z * math.sqrt(p * (1 - p) / casos + z * z / (4 * casos * casos))
    return max(0.0, (centro - margen) / (1 + z * z / casos))


def _beta_incompleta(x: float, a: float, b: float) -> float:
    """La beta incompleta regularizada I_x(a, b), por fracción continua (Numerical Recipes)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_frente = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    frente = math.exp(ln_frente)
    if x < (a + 1.0) / (a + b + 2.0):
        return frente * _fraccion(x, a, b) / a
    return 1.0 - frente * _fraccion(1.0 - x, b, a) / b


def _fraccion(x: float, a: float, b: float) -> float:
    pequeno = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > pequeno else pequeno)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > pequeno else pequeno)
        c = 1.0 + aa / c if abs(1.0 + aa / c) > pequeno else pequeno
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > pequeno else pequeno)
        c = 1.0 + aa / c if abs(1.0 + aa / c) > pequeno else pequeno
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-12:
            break
    return h


def cuantil_beta(q: float, a: float, b: float) -> float:
    """El cuantil q de una Beta(a, b), por bisección."""
    bajo, alto = 0.0, 1.0
    for _ in range(80):
        medio = (bajo + alto) / 2
        if _beta_incompleta(medio, a, b) < q:
            bajo = medio
        else:
            alto = medio
    return (bajo + alto) / 2


def beta_inferior(
    probabilidad: float,
    casos: float,
    *,
    media_previa: float = MEDIA_PREVIA,
    fuerza_previa: float = FUERZA_PREVIA,
    q: float = 0.05,
) -> float:
    """La probabilidad de abajo: el cuantil ``q`` de la Beta de lo que la calibración vio.

    ``probabilidad`` es la tasa de acierto que la calibración da a ese tramo y
    ``casos`` cuántos casos la respaldan. Con muchos casos queda pegada a la
    probabilidad; con pocos, la previa la frena: con 0 casos, una certeza del
    100 % vale como la previa (8 de 10), no como certeza.
    """
    p = min(1.0, max(0.0, probabilidad))
    a = media_previa * fuerza_previa + p * max(0.0, casos)
    b = (1.0 - media_previa) * fuerza_previa + (1.0 - p) * max(0.0, casos)
    return cuantil_beta(q, a, b)


def umbral_para(
    probabilidades: Sequence[float],
    aciertos: Sequence[bool],
    objetivo: float,
    *,
    minimo_de_casos: int = 1,
) -> float | None:
    """El umbral más bajo cuyos confirmados (P ≥ umbral) cumplen el objetivo de error por su cota de Wilson.

    El más bajo da más confirmados sin pasarse del error; ``None`` si ninguno
    lo cumple con al menos ``minimo_de_casos`` confirmados.
    """
    casos = sorted(zip(probabilidades, aciertos, strict=True), key=lambda par: -par[0])
    mejor: float | None = None
    errores = 0
    for i, (p, ok) in enumerate(casos, start=1):
        errores += 0 if ok else 1
        siguiente = casos[i][0] if i < len(casos) else None
        if siguiente is not None and siguiente == p:
            continue  # todos los del mismo valor entran juntos
        if i >= minimo_de_casos and wilson_superior(errores, i) <= objetivo:
            mejor = p
    return mejor
