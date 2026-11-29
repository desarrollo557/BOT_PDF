"""Fechas y números: lo que se espera de la serie de un libro, aprendido de lo entregado.

El cuarto de los cuatro modelos del aprendizaje automático local (2026-11-28).
Un libro de actas va en serie: los números crecen de uno en uno (la 151, la
152, la 153), los folios y los RE también, y las fechas van casi en orden. Ya
había dos piezas fijas (``domain/acta_grado.py``):

* ``numeros_de_la_serie``, que lleva al de su serie el número mal leído;
* ``fecha_fuera_del_orden``, con una holgura fija de siete días
  (``HOLGURA_DEL_ORDEN_DEL_LIBRO``) que «no está medida sobre el papel».

Aquí se **aprenden sus parámetros** de las series entregadas:

* **la holgura del orden** de cada libro con datos, y una global: la que mejor
  descubre, en las series de práctica, una fecha cambiada como la cambia un
  lector sin marcar la buena;
* **los saltos típicos** de la serie: cuántas veces el número siguiente es el
  anterior más uno, cuántas se repite y cuántas salta;
* **la confusión de cifras** de lo confirmado (el 7 leído 4 de la mano de 1958).

**Uso:** marca y propone; **sólo cambia con una segunda lectura que lo
confirme** (la relectura ampliada de ``_fechas_fuera_del_orden``). Con el
modelo, la fecha que se relee es la que sale de la holgura de su libro, no de
los siete días de todos.

**Cómo se mide** sin etiquetas de oro: sobre las series entregadas de los
libros de prueba, a una entrada se le cambia una cifra como la cambiaría un
lector (con semilla fija), y se cuenta si se descubre la cambiada y si se deja
en paz la buena; contra las dos reglas de hoy, con los mismos cambios.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from .modelo_de_nombres import CIFRAS, Canal
from .modelos_base import DECIMALES, SEMILLA, Comprobar, _nada

NOMBRE_DEL_MODELO = "series"

#: La holgura de hoy, sin modelo: la de ``acta_grado.HOLGURA_DEL_ORDEN_DEL_LIBRO``.
HOLGURA_DE_HOY = 7
#: Entre cuántos días se mueve la holgura aprendida.
HOLGURA_MINIMA, HOLGURA_MAXIMA = 1, 120
#: Cuántos trios -- anterior, fecha, siguiente -- necesita un libro para tener su holgura.
TRIOS_DEL_LIBRO = 10
#: Desde qué probabilidad se propone el número de la serie.
UMBRAL_DEL_NUMERO = 0.5


@dataclass(frozen=True, slots=True)
class Entrada:
    """Un documento de la serie de un libro: su orden, su número y su fecha."""

    orden: int
    numero: int | None = None
    fecha: date | None = None


def _vecinas(fechas: Sequence[date | None], i: int) -> tuple[date | None, date | None]:
    anterior = next((fechas[j] for j in range(i - 1, -1, -1) if fechas[j] is not None), None)
    siguiente = next((fechas[j] for j in range(i + 1, len(fechas)) if fechas[j] is not None), None)
    return anterior, siguiente


def desviaciones(serie: Sequence[Entrada]) -> list[int]:
    """Cuántos días se aparta cada fecha de sus vecinas, donde las vecinas van en orden."""
    fechas = [entrada.fecha for entrada in serie]
    salida = []
    for i, fecha in enumerate(fechas):
        anterior, siguiente = _vecinas(fechas, i)
        if fecha is None or anterior is None or siguiente is None or anterior > siguiente:
            continue
        salida.append(max(0, (anterior - fecha).days, (fecha - siguiente).days))
    return salida


def saltos(serie: Sequence[Entrada]) -> list[int]:
    """La diferencia entre cada número y el anterior de la serie."""
    numeros = [entrada.numero for entrada in serie if entrada.numero is not None]
    return [b - a for a, b in zip(numeros, numeros[1:], strict=False)]


#: Las holguras entre las que se elige la que mejor descubre una fecha cambiada sin marcar la buena.
HOLGURAS = (1, 2, 3, 5, 7, 10, 14, 21, 30, 45, 60, 90, 120)
#: Entre cuántos valores podría caer un salto de verdad de la serie: la
#: probabilidad de que el libro salte justo a lo que se leyó.
VALORES_DE_UN_SALTO = 100
#: Los umbrales entre los que se elige el que más acierta con los números.
UMBRALES_DEL_NUMERO = (0.0, 0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9, 0.97)


def _trios(serie: Sequence[Entrada]) -> list[tuple[date, date, date]]:
    """Cada fecha con su anterior y su siguiente, donde las vecinas van en orden."""
    fechas = [entrada.fecha for entrada in serie]
    salida = []
    for i, fecha in enumerate(fechas):
        anterior, siguiente = _vecinas(fechas, i)
        if fecha is not None and anterior is not None and siguiente is not None and anterior <= siguiente:
            salida.append((anterior, fecha, siguiente))
    return salida


def _desviacion(fecha: date, anterior: date, siguiente: date) -> int:
    return max(0, (anterior - fecha).days, (fecha - siguiente).days)


def _mejor_holgura(casos: Sequence[tuple[int, int]], preferida: int) -> int:
    """La holgura que más acierta: la desviación de la buena no la pasa y la de la cambiada sí.

    ``casos`` son pares (desviación de la buena, de la cambiada). Entre iguales,
    la más cercana a ``preferida`` y, si no, la más ancha: marcar de más cuesta
    una relectura pagada.
    """
    def aciertos(h: int) -> int:
        return sum((buena <= h) + (mala > h) for buena, mala in casos)

    return max(HOLGURAS, key=lambda h: (aciertos(h), -abs(h - preferida), h))


@dataclass
class ModeloDeSeries:
    holgura_global: int = HOLGURA_DE_HOY
    holguras: dict[str, int] = field(default_factory=dict)
    #: P(el número siguiente es el anterior más uno), en todos los libros y en cada uno con datos.
    paso_de_uno: float = 0.9
    pasos: dict[str, float] = field(default_factory=dict)
    umbral_del_numero: float = UMBRAL_DEL_NUMERO
    cifras: Canal = field(default_factory=lambda: Canal(alfabeto=CIFRAS))

    @classmethod
    def entrenar(
        cls,
        series: Mapping[str, Sequence[Entrada]],
        pares_de_cifras: Sequence[tuple[str, str, float]] = (),
        *,
        comprobar: Comprobar = _nada,
    ) -> ModeloDeSeries:
        """Los parámetros que mejor descubren, en las series de práctica, una cifra cambiada como la cambia un lector.

        La holgura del orden y el umbral de los números se eligen así, con los
        cambios hechos con una semilla fija por libro; los saltos típicos se
        cuentan, y la confusión de cifras sale de lo confirmado.
        """
        from .modelos_base import cubeta

        modelo = cls()
        for leido, real, peso in pares_de_cifras:
            modelo.cifras.aprender(leido, real, peso)
        casos_por_libro: dict[str, list[tuple[int, int]]] = {}
        pasos: list[int] = []
        for libro, serie in sorted(series.items()):
            comprobar()
            azar = azar_de(int(cubeta(libro) * 1_000_000))
            casos_por_libro[libro] = [
                (_desviacion(f, a, s), _desviacion(fecha_mal_leida(f, azar), a, s)) for a, f, s in _trios(serie)
            ]
            suyos = saltos(serie)
            pasos.extend(suyos)
            if len(suyos) >= TRIOS_DEL_LIBRO:
                modelo.pasos[libro] = (sum(1 for paso in suyos if paso == 1) + 1) / (len(suyos) + 2)
        todos = [caso for casos in casos_por_libro.values() for caso in casos]
        if todos:
            modelo.holgura_global = _mejor_holgura(todos, HOLGURA_DE_HOY)
        for libro, casos in casos_por_libro.items():
            if len(casos) >= TRIOS_DEL_LIBRO:
                modelo.holguras[libro] = _mejor_holgura(casos, modelo.holgura_global)
        if pasos:
            # Con un caso de más en cada lado: ni cero ni uno.
            modelo.paso_de_uno = (sum(1 for paso in pasos if paso == 1) + 1) / (len(pasos) + 2)
        modelo.umbral_del_numero = modelo._mejor_umbral(series, comprobar)
        return modelo

    def _mejor_umbral(self, series: Mapping[str, Sequence[Entrada]], comprobar: Comprobar) -> float:
        from .modelos_base import cubeta

        # (cambiada, propone algo, su probabilidad, lo propuesto es lo bueno)
        casos: list[tuple[bool, bool, float, bool]] = []
        for libro, serie in sorted(series.items()):
            comprobar()
            azar = azar_de(int(cubeta(libro) * 1_000_000) + 1)
            numeros = [entrada.numero for entrada in serie][:200]
            for i, buena in enumerate(numeros):
                if buena is None:
                    continue
                # Con las diez de cada lado: la serie de alrededor es la que decide.
                desde = max(0, i - 10)
                ventana = numeros[desde : i + 11]
                propuesto, p = self.propuesta(ventana, i - desde, libro)
                casos.append((False, propuesto is not None, p, False))
                cambiados = list(ventana)
                cambiados[i - desde] = numero_mal_leido(buena, azar)
                propuesto, p = self.propuesta(cambiados, i - desde, libro)
                casos.append((True, propuesto is not None, p, propuesto == buena))
        if not casos:
            return UMBRAL_DEL_NUMERO

        def aciertos(umbral: float) -> int:
            return sum(
                (propone and bien and p >= umbral) if cambiada else not (propone and p >= umbral)
                for cambiada, propone, p, bien in casos
            )

        return max(UMBRALES_DEL_NUMERO, key=lambda u: (aciertos(u), u))

    def holgura(self, libro: str | None) -> int:
        return self.holguras.get(libro or "", self.holgura_global)

    def fecha_fuera(self, leida: date | None, anterior: date | None, siguiente: date | None, libro: str | None = None) -> bool:
        """Lo mismo que ``acta_grado.fecha_fuera_del_orden``, con la holgura aprendida del libro."""
        if leida is None or anterior is None or siguiente is None or anterior > siguiente:
            return False
        holgura = timedelta(days=self.holgura(libro))
        return not (anterior - holgura <= leida <= siguiente + holgura)

    def _posterior(self, leido: int, esperado: int, libro: str | None) -> float:
        """P(la serie siguió y se leyó mal | lo leído): el canal de cifras contra un salto de verdad justo a eso."""
        paso = self.pasos.get(libro or "", self.paso_de_uno)
        l1 = math.exp(self.cifras.log_p(str(leido), str(esperado)))
        l0 = math.exp(self.cifras.log_p(str(leido), str(leido)))
        p1 = paso * l1
        p0 = (1.0 - paso) / VALORES_DE_UN_SALTO * l0
        return p1 / (p1 + p0) if p1 + p0 else 0.0

    def numero_esperado(self, numeros: Sequence[int | None], i: int) -> int | None:
        """El número que la serie espera en ``i``, si sus dos vecinas cuadran de uno en uno con lo de en medio."""
        anterior = next(((j, numeros[j]) for j in range(i - 1, -1, -1) if numeros[j] is not None), None)
        siguiente = next(((j, numeros[j]) for j in range(i + 1, len(numeros)) if numeros[j] is not None), None)
        if anterior is None or siguiente is None:
            return None
        (ja, a), (js, s) = anterior, siguiente
        if s - a != js - ja:  # type: ignore[operator]
            return None
        return a + (i - ja)  # type: ignore[operator]

    def propuesta(
        self, numeros: Sequence[int | None], i: int, libro: str | None = None, regla: Sequence[str | None] | None = None
    ) -> tuple[int | None, float]:
        """El número que se propone en ``i`` y su probabilidad: el de la regla de hoy o, si calla, el de las vecinas.

        La regla de hoy es ``acta_grado.numeros_de_la_serie``; el modelo la
        filtra con lo aprendido -- los saltos del libro y la confusión de cifras --.
        """
        from .acta_grado import numeros_de_la_serie

        leido = numeros[i]
        if leido is None:
            return None, 0.0
        if regla is None:
            regla = numeros_de_la_serie([str(n) if n is not None else None for n in numeros])
        suya = regla[i]
        candidato = int(suya) if suya and suya.isdigit() else self.numero_esperado(numeros, i)
        if candidato is None or candidato == leido:
            return None, 0.0
        return candidato, self._posterior(leido, candidato, libro)

    def numeros_corregidos(self, numeros: Sequence[int | None], libro: str | None = None) -> list[int | None]:
        """El número que propone para cada entrada leída fuera de la serie; ``None`` donde no propone nada."""
        from .acta_grado import numeros_de_la_serie

        regla = numeros_de_la_serie([str(n) if n is not None else None for n in numeros])
        salida: list[int | None] = []
        for i in range(len(numeros)):
            candidato, p = self.propuesta(numeros, i, libro, regla)
            salida.append(candidato if candidato is not None and p >= self.umbral_del_numero else None)
        return salida

    def como_dict(self) -> dict:
        return {
            "holgura_global": self.holgura_global,
            "holguras": dict(sorted(self.holguras.items())),
            "paso_de_uno": round(self.paso_de_uno, DECIMALES),
            "pasos": {k: round(v, DECIMALES) for k, v in sorted(self.pasos.items())},
            "umbral_del_numero": self.umbral_del_numero,
            "cifras": self.cifras.como_dict(),
        }

    @classmethod
    def de_dict(cls, datos: Mapping) -> ModeloDeSeries:
        return cls(
            holgura_global=int(datos.get("holgura_global", HOLGURA_DE_HOY)),
            holguras={str(k): int(v) for k, v in (datos.get("holguras") or {}).items()},
            paso_de_uno=float(datos.get("paso_de_uno", 0.9)),
            pasos={str(k): float(v) for k, v in (datos.get("pasos") or {}).items()},
            umbral_del_numero=float(datos.get("umbral_del_numero", UMBRAL_DEL_NUMERO)),
            cifras=Canal.de_dict(datos.get("cifras") or {"alfabeto": CIFRAS}),
        )


# -- cambiar una cifra como la cambiaría un lector, para medir --------------------------------------


def numero_mal_leido(numero: int, azar: random.Random) -> int:
    """El número con una cifra cambiada por otra: el 152 leído 132."""
    texto = str(numero)
    posicion = azar.randrange(len(texto))
    otra = azar.choice([c for c in CIFRAS if c != texto[posicion] and not (posicion == 0 and c == "0" and len(texto) > 1)] or ["1"])
    return int(texto[:posicion] + otra + texto[posicion + 1 :])


def fecha_mal_leida(fecha: date, azar: random.Random) -> date:
    """La fecha con el mes o el día cambiados como los cambia un lector: «Marzo» leído «Mayo», «22» leído «2»."""
    for _ in range(20):
        if azar.random() < 0.5:
            mes = azar.choice([m for m in range(1, 13) if m != fecha.month])
            dia = fecha.day
        else:
            mes = fecha.month
            dia = azar.choice([d for d in range(1, 29) if d != fecha.day])
        try:
            otra = fecha.replace(month=mes, day=dia)
        except ValueError:
            continue
        if abs((otra - fecha).days) > 1:
            return otra
    return fecha + timedelta(days=60)


def azar_de(semilla: int = SEMILLA) -> random.Random:
    return random.Random(semilla)
