"""El orden del libro entero como juez de sus fechas: cuáles rompen la secuencia y qué mes parecido encajaría (2026-12-02).

Medido en las 32 hojas con verdad: el fallo de fondo de las fechas manuscritas
son los **meses**. «Marzo» leído «mayo» en tres resoluciones seguidas de
1940, por el OCR y por la visión a la vez. El acuerdo entre lectores no lo
delata -- los dos se equivocan igual -- y la vecina de al lado tampoco -- la
vecina también está mal --. Lo delata el libro entero: tres «mayo» y después
un «abril» son imposibles en un libro que va en orden.

``juzgar_el_orden(fechas)`` busca el orden que deja más fechas del libro en
su sitio -- con ``HOLGURA`` para lo que va «casi en orden»: un acta se firma a
veces días después --, dejando cambiar el mes de una por uno que se escribe
parecido («marzo» y «mayo», «junio» y «julio») con un costo. De cada fecha
dice si cabe como se leyó y, si sólo cabe con otro mes, esa **propuesta**:
una propuesta para la Revisión, **nunca un dato confirmado**, porque nadie la
leyó.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from difflib import SequenceMatcher

#: Lo que se tolera fuera de orden: un acta se firma o se copia días después.
HOLGURA = timedelta(days=7)

_NOMBRES = (
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE",
    "NOVIEMBRE", "DICIEMBRE",
)  # fmt: skip
#: Desde cuánto se parecen dos meses escritos para confundirse: «MARZO»/«MAYO» 0,67; «JUNIO»/«JULIO» 0,8.
PARECIDO_DE_MESES = 0.6


def meses_parecidos(mes: int) -> list[int]:
    """Los meses que se escriben parecido a ``mes``, del más al menos parecido."""
    nombre = _NOMBRES[mes - 1]
    parecidos = [
        (SequenceMatcher(None, nombre, otro).ratio(), k + 1)
        for k, otro in enumerate(_NOMBRES)
        if k + 1 != mes
    ]
    return [k for r, k in sorted(parecidos, reverse=True) if r >= PARECIDO_DE_MESES]


#: Lo que cuesta cambiar el mes de una fecha por uno parecido para ordenar el
#: libro: menos que dejarla fuera (1), para que «mayo → marzo» en dos actas que
#: ordenan el libro entero le gane a dejar fuera las dos que sí estaban bien.
COSTO_DE_CAMBIAR_EL_MES = 0.5


@dataclass(frozen=True, slots=True)
class Juicio:
    """Lo que dice el orden del libro de una fecha."""

    #: Si cabe en el orden del libro tal como se leyó.
    en_orden: bool
    #: La misma fecha con un mes parecido que sí cabe, si así el libro queda en orden: sólo una propuesta.
    propuesta: date | None = None


def juzgar_el_orden(fechas: Sequence[date | None], holgura: timedelta = HOLGURA) -> list[Juicio | None]:
    """El juicio del orden del libro para cada fecha (``None`` donde no hay fecha).

    Busca el orden que deja más fechas en su sitio: cada una entra como se leyó
    o, pagando ``COSTO_DE_CAMBIAR_EL_MES``, con un mes que se escribe parecido.
    La que entra cambiada lleva su propuesta; la que no entra, ninguna: rompe el
    orden y no hay un mes parecido que la arregle (un año mal leído, por ejemplo).
    """
    puestos = [(i, f) for i, f in enumerate(fechas) if f is not None]
    salida: list[Juicio | None] = [None] * len(fechas)
    if len(puestos) < 3:
        for i, _ in puestos:
            salida[i] = Juicio(en_orden=True)
        return salida
    opciones = []
    for _, fecha in puestos:
        propias = [(fecha, 0.0)]
        for mes in meses_parecidos(fecha.month):
            try:
                propias.append((fecha.replace(month=mes), COSTO_DE_CAMBIAR_EL_MES))
            except ValueError:
                continue
        opciones.append(propias)
    mejor: list[list[float]] = []
    previo: list[list[tuple[int, int] | None]] = []
    for j, propias in enumerate(opciones):
        mejor.append([])
        previo.append([])
        for valor, costo in propias:
            puntos, desde = 1.0 - costo, None
            for i in range(j):
                for k, (otro, _) in enumerate(opciones[i]):
                    if otro <= valor + holgura and mejor[i][k] + 1.0 - costo > puntos:
                        puntos, desde = mejor[i][k] + 1.0 - costo, (i, k)
            mejor[j].append(puntos)
            previo[j].append(desde)
    j, k = max(((j, k) for j in range(len(opciones)) for k in range(len(opciones[j]))), key=lambda jk: mejor[jk[0]][jk[1]])
    elegidas: dict[int, int] = {}
    paso: tuple[int, int] | None = (j, k)
    while paso is not None:
        elegidas[paso[0]] = paso[1]
        paso = previo[paso[0]][paso[1]]
    for posicion, (i, _) in enumerate(puestos):
        if posicion not in elegidas:
            salida[i] = Juicio(en_orden=False)
        elif elegidas[posicion] == 0:
            salida[i] = Juicio(en_orden=True)
        else:
            salida[i] = Juicio(en_orden=False, propuesta=opciones[posicion][elegidas[posicion]][0])
    return salida
