"""Verificar una lectura contra los píxeles: el CTC del HTR, en Python puro (2026-12-02).

El operador quiere que el bot «capte cualquier carácter en cualquier
manuscrito». Los modelos de visión alucinan: «normalizan» un apellido raro a
uno común y lo escriben con toda seguridad. El HTR local (kraken) no tiene
modelo de lenguaje: por cada columna del renglón da la probabilidad de cada
carácter -- la matriz CTC --. Con ella se puede **puntuar** cualquier
candidata, la lea quien la lea: P(candidata | la imagen del renglón). No
genera: verifica.

* ``puntuar``: log P(texto | matriz), el algoritmo hacia adelante de CTC.
* ``puntuar_dentro``: lo mismo para una palabra en cualquier sitio del
  renglón, con comodines antes y después (la búsqueda de palabras).
* ``n_mejores``: las N lecturas más probables del renglón, por búsqueda en
  haz de prefijos, guiada si se quiere por un modelo de lenguaje propio que
  nunca decide solo.
* ``posteriores``: varias candidatas del mismo sitio, repartidas en
  probabilidades.

La matriz llega en log-probabilidades, T columnas × C clases, con el blanco
en ``blanco``. Quién la calcula (kraken, torch) es cosa del adaptador.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Callable, Mapping, Sequence

NEG = float("-inf")

Matriz = Sequence[Sequence[float]]


def _lse(a: float, b: float) -> float:
    if a == NEG:
        return b
    if b == NEG:
        return a
    mayor = a if a > b else b
    return mayor + math.log1p(math.exp(-abs(a - b)))


def _lse_lista(valores: Sequence[float]) -> float:
    mayor = max(valores, default=NEG)
    if mayor == NEG:
        return NEG
    return mayor + math.log(sum(math.exp(v - mayor) for v in valores))


def _extendidas(etiquetas: Sequence[int], blanco: int) -> list[int]:
    extendidas = [blanco]
    for etiqueta in etiquetas:
        extendidas += [etiqueta, blanco]
    return extendidas


def puntuar(matriz: Matriz, etiquetas: Sequence[int], *, blanco: int = 0) -> float:
    """log P(etiquetas | matriz): todas las alineaciones CTC del texto con el renglón entero."""
    columnas = len(matriz)
    if columnas == 0:
        return 0.0 if not etiquetas else NEG
    if not etiquetas:
        return sum(fila[blanco] for fila in matriz)
    ext = _extendidas(etiquetas, blanco)
    estados = len(ext)
    alfa = [NEG] * estados
    alfa[0] = matriz[0][blanco]
    alfa[1] = matriz[0][ext[1]]
    for t in range(1, columnas):
        fila = matriz[t]
        nuevo = [NEG] * estados
        # Sólo los estados alcanzables: no se puede ir más rápido de un estado por columna.
        desde = max(0, estados - 2 * (columnas - t))
        for s in range(desde, min(estados, 2 * t + 2)):
            suma = alfa[s]
            if s >= 1:
                suma = _lse(suma, alfa[s - 1])
            if s >= 2 and ext[s] != blanco and ext[s] != ext[s - 2]:
                suma = _lse(suma, alfa[s - 2])
            if suma != NEG:
                nuevo[s] = suma + fila[ext[s]]
        alfa = nuevo
    return _lse(alfa[-1], alfa[-2])


def puntuar_dentro(matriz: Matriz, etiquetas: Sequence[int], *, blanco: int = 0) -> float:
    """log P de que el texto esté en algún sitio del renglón: comodines antes y después.

    El comodín vale cualquier cosa (probabilidad 1 por columna), así que se
    suman todas las posiciones de la palabra. Para que «VILLA» no gane dentro
    de «VILLANUEVA», el que pregunta la rodea de espacios.
    """
    columnas = len(matriz)
    if columnas == 0 or not etiquetas:
        return NEG if etiquetas else 0.0
    ext = _extendidas(etiquetas, blanco)
    estados = len(ext)
    alfa = [NEG] * estados
    alfa[0] = matriz[0][blanco]
    alfa[1] = matriz[0][ext[1]]
    total = _lse(alfa[-1], alfa[-2])
    for t in range(1, columnas):
        fila = matriz[t]
        nuevo = [NEG] * estados
        for s in range(estados):
            suma = alfa[s]
            if s >= 1:
                suma = _lse(suma, alfa[s - 1])
            if s >= 2 and ext[s] != blanco and ext[s] != ext[s - 2]:
                suma = _lse(suma, alfa[s - 2])
            if s <= 1:
                suma = _lse(
                    suma, 0.0
                )  # el comodín de antes entra aquí en cualquier columna
            if suma != NEG:
                nuevo[s] = suma + fila[ext[s]]
        alfa = nuevo
        total = _lse(
            total, _lse(alfa[-1], alfa[-2])
        )  # y el de después la deja salir en cualquiera
    return total


def posteriores(puntuaciones: Sequence[float]) -> list[float]:
    """Las log-puntuaciones de candidatas del mismo sitio, repartidas en probabilidades que suman uno."""
    total = _lse_lista(list(puntuaciones))
    if total == NEG:
        return [0.0 for _ in puntuaciones]
    return [math.exp(p - total) if p != NEG else 0.0 for p in puntuaciones]


def _sin_tilde(letra: str) -> str:
    return unicodedata.normalize("NFD", letra).encode("ascii", "ignore").decode() or letra


def codificar(texto: str, alfabeto: Mapping[str, int]) -> list[int] | None:
    """El texto en las clases del modelo; una letra que el modelo no tiene se prueba descompuesta, sin tilde y en la otra caja.

    PP-OCRv6 escribe los acentos descompuestos (NFD): la letra y la tilde
    aparte (U+0301, U+0303). «José» se codifica J-o-s-e-´, como lo ve el
    modelo; antes se puntuaba «Jose» y la imagen, que sí tiene la tilde, la
    castigaba (medido el 2026-12-02).

    ``None`` si alguna no se puede escribir: esa candidata no se puede verificar.
    """
    etiquetas: list[int] = []
    for letra in texto:
        descompuesta = unicodedata.normalize("NFD", letra)
        if letra not in alfabeto and len(descompuesta) > 1 and all(c in alfabeto for c in descompuesta):
            etiquetas += [alfabeto[c] for c in descompuesta]
            continue
        for variante in (
            letra,
            _sin_tilde(letra),
            letra.lower(),
            letra.upper(),
            _sin_tilde(letra).lower(),
            _sin_tilde(letra).upper(),
        ):
            if variante in alfabeto:
                etiquetas.append(alfabeto[variante])
                break
        else:
            return None
    return etiquetas


def n_mejores(
    matriz: Matriz,
    alfabeto: Sequence[str],
    *,
    blanco: int = 0,
    haz: int = 12,
    n: int = 5,
    lenguaje: Callable[[str, str], float] | None = None,
    peso_del_lenguaje: float = 0.3,
    poda: float = math.log(1e-3),
) -> list[tuple[str, float]]:
    """Las ``n`` lecturas más probables del renglón, por búsqueda en haz de prefijos (CTC).

    ``alfabeto[c]`` es el carácter de la clase ``c``. ``lenguaje(prefijo, letra)``
    da el log P de la letra tras el prefijo; pesa ``peso_del_lenguaje`` y sólo
    ordena el haz: la puntuación devuelta es la del CTC, la de los píxeles.
    """
    # prefijo -> (log P acabando en blanco, log P acabando en letra, log P del lenguaje)
    haces: dict[str, tuple[float, float, float]] = {"": (0.0, NEG, 0.0)}
    for fila in matriz:
        candidatas = [c for c, valor in enumerate(fila) if valor >= poda] or [
            max(range(len(fila)), key=fila.__getitem__)
        ]
        nuevos: dict[str, list[float]] = {}

        def sumar(
            prefijo: str,
            en_blanco: float,
            en_letra: float,
            del_lenguaje: float,
            nuevos: dict[str, list[float]] = nuevos,
        ) -> None:
            actual = nuevos.setdefault(prefijo, [NEG, NEG, del_lenguaje])
            actual[0] = _lse(actual[0], en_blanco)
            actual[1] = _lse(actual[1], en_letra)

        for prefijo, (pb, pnb, plm) in haces.items():
            total = _lse(pb, pnb)
            for c in candidatas:
                valor = fila[c]
                if c == blanco:
                    sumar(prefijo, total + valor, NEG, plm)
                    continue
                letra = alfabeto[c]
                ultima = prefijo[-1:] if prefijo else ""
                extra = peso_del_lenguaje * lenguaje(prefijo, letra) if lenguaje else 0.0
                if letra == ultima:
                    # La misma letra repetida sin blanco en medio es la misma letra.
                    sumar(prefijo, NEG, pnb + valor, plm)
                    sumar(prefijo + letra, NEG, pb + valor, plm + extra)
                else:
                    sumar(prefijo + letra, NEG, total + valor, plm + extra)
        haces = dict(
            sorted(
                ((p, (v[0], v[1], v[2])) for p, v in nuevos.items()),
                key=lambda par: _lse(par[1][0], par[1][1]) + par[1][2],
                reverse=True,
            )[:haz]
        )
    finales = sorted(
        ((p, _lse(v[0], v[1]), v[2]) for p, v in haces.items()),
        key=lambda tripleta: tripleta[1] + tripleta[2],
        reverse=True,
    )
    return [(p, puntos) for p, puntos, _ in finales[:n]]
