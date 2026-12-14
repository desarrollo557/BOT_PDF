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


# -- la cifra mal leída, por el orden del libro (2026-12-14) ---------------------------

#: Cuántas actas de cada lado se miran para saber entre qué fechas va una: la
#: de al lado, o la de dos más allá si la de al lado no tiene fecha.
VECINAS_DEL_ORDEN = 2


def _una_cifra_cambiada(cifras: str) -> list[str]:
    """Cada texto que sale de cambiar una sola cifra de ``cifras``."""
    return [cifras[:i] + otra + cifras[i + 1 :] for i, propia in enumerate(cifras) for otra in "0123456789" if otra != propia]


def _vecinas(fechas: Sequence[date | None], indice: int) -> tuple[date | None, date | None]:
    antes = next(
        (fechas[j] for j in range(indice - 1, max(-1, indice - 1 - VECINAS_DEL_ORDEN), -1) if fechas[j] is not None), None
    )
    despues = next(
        (fechas[j] for j in range(indice + 1, min(len(fechas), indice + 1 + VECINAS_DEL_ORDEN)) if fechas[j] is not None),
        None,
    )
    return antes, despues


def fechas_que_rompen_el_orden(
    fechas: Sequence[date | None],
    parciales: Sequence[tuple[int, int] | None] = (),
    holgura: timedelta = HOLGURA,
) -> list[tuple[int, date | tuple[int, int] | None, str]]:
    """Las fechas del libro que caen fuera de sus vecinas, con la única que cabe cambiando una cifra.

    El operador, 2026-12-14, ante las actas de consejo de UPD3859693: el
    16-02-1936 entre el 28-09-1933 y el 13-04-1934, el 25-03-1944 entre dos de
    1942, el 05-06-1933 entre el 03-01 y el 06-01 de 1933. El año o el mes
    escritos a mano se leen con una cifra cambiada, y el libro va en orden.

    ``fechas``: la de cada acta en el orden del libro (``None`` si no tiene);
    ``parciales``: el (mes, año) de la que sólo dice eso («09-1936»). Para
    cada una, sus vecinas -- la más cercana con fecha entera a cada lado, a no
    más de ``VECINAS_DEL_ORDEN`` -- tienen que ir en orden entre sí; si la
    fecha cae fuera de ellas, más allá de ``holgura``, se buscan las que salen
    de cambiarle una sola cifra y caen dentro. Si es una sola, se cambia y se
    dice; si no hay ninguna o hay varias, no se cambia: la nota la manda a
    Revisión. Con las fechas como se leyeron: un cambio no arrastra al
    siguiente.

    Devuelve (índice, la nueva -- fecha o (mes, año) -- o ``None``, nota).
    """
    parciales = list(parciales) or [None] * len(fechas)
    cambios: list[tuple[int, date | tuple[int, int] | None, str]] = []
    for indice in range(len(fechas)):
        fecha, parcial = fechas[indice], parciales[indice]
        if fecha is None and parcial is None:
            continue
        antes, despues = _vecinas(fechas, indice)
        if antes is None or despues is None or antes > despues:
            continue
        entre = f"entre el {antes:%d-%m-%Y} y el {despues:%d-%m-%Y} de sus vecinas"
        if fecha is not None:
            if antes - holgura <= fecha <= despues + holgura:
                continue
            leida = f"{fecha:%d-%m-%Y}"
            posibles: list[date | tuple[int, int]] = []
            for cifras in _una_cifra_cambiada(fecha.strftime("%d%m%Y")):
                try:
                    otra = date(int(cifras[4:]), int(cifras[2:4]), int(cifras[:2]))
                except ValueError:
                    continue
                if antes <= otra <= despues:
                    posibles.append(otra)
        else:
            assert parcial is not None
            mes, anio = parcial
            if (antes.year, antes.month) <= (anio, mes) <= (despues.year, despues.month):
                continue
            leida = f"{mes:02d}-{anio}"
            posibles = []
            for cifras in _una_cifra_cambiada(f"{mes:02d}{anio}"):
                otro_mes, otro_anio = int(cifras[:2]), int(cifras[2:])
                if 1 <= otro_mes <= 12 and (antes.year, antes.month) <= (otro_anio, otro_mes) <= (despues.year, despues.month):
                    posibles.append((otro_mes, otro_anio))
        if len(posibles) == 1:
            nueva = posibles[0]
            dicha = f"{nueva:%d-%m-%Y}" if isinstance(nueva, date) else f"{nueva[0]:02d}-{nueva[1]}"
            cambios.append(
                (
                    indice,
                    nueva,
                    f"la fecha se leyó {leida}, fuera del orden del libro ({entre}); cambiando una sola cifra "
                    f"sólo cabe el {dicha}: revísela en el papel",
                )
            )
        else:
            cambios.append(
                (
                    indice,
                    None,
                    f"la fecha {leida} cae fuera del orden del libro ({entre}) y "
                    f"{'ninguna fecha con una cifra cambiada cabe' if not posibles else 'caben varias con una cifra cambiada'}: "
                    "revísela en el papel",
                )
            )
    return cambios
