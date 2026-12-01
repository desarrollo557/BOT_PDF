"""Los nombres del inventario del cliente: la lista oficial del libro que asegura el nombre leído.

El operador, 2026-12-01, sobre la carpeta 13 de Medicina: «entrena al bot para
que sepa extraer los nombres de los estudiantes a la perfección… hay PDF que
tienen nombre y no se los colocas, sino un nombre genérico». El bot leía el
nombre -- «EUSEBIO LAMAS TORRO», «HORACIO BAENZ CANO» -- pero, como no lo
leyó «a la primera» (``nombre_a_la_perfeccion``), su PDF salía «ACTA NO. N». Y
algunos que daba por seguros estaban mal escritos: «TEODORO VILLAR HOYA» por
MOYA, «ANSELMO RIVAS BANIOS» por BARRIOS.

El cliente entrega cada carpeta con su inventario (el FO-GD-008), una fila por
documento con el asunto -- «ACTA DE GRADO EUSEBIO LAMAS TORO TESIS TITULADA
… » -- y el UPD del libro. Esa lista es la de los alumnos **de ese libro**, en
su orden. Este módulo:

* saca de cada asunto el nombre que sigue a «acta de grado», «alumno»,
  «señor»… (``nombres_del_asunto``);
* empareja lo leído con la lista, palabra por palabra y sin cruzar el orden
  (``pareja_oficial``): vale sólo si casan dos palabras plenas como mínimo, una
  de ellas del apellido casi letra por letra, la mayoría de lo leído, y ningún
  otro alumno del libro casa igual;
* comprueba el orden del libro (``en_el_orden_del_libro``): la fila del
  inventario crece con la página. Lo que se sale de ese orden es otra persona
  con un nombre parecido -- «FABIO OLIVER ROSALES» leído en la página 51 no
  es el «FABIO MILAN ROSALES» de la fila 112 -- y no se toma;
* y arbitra, palabra por palabra, entre lo leído y lo que dice el inventario
  (``nombre_arbitrado``).

**El inventario también se equivoca**: lo hizo una persona. Comparado con el
papel (UPD3859684, 2026-12-01), acertó en 15 de 16 renglones donde la lectura
no, pero también trae erratas: una «RR» que no va en español, un nombre de
pila y un apellido cambiados por otros parecidos, un apellido por otro. Por eso no gana siempre: lo que la IA vio en el papel con el nombre del
inventario al lado manda; sin ella, gana el inventario salvo la errata de una
letra contra un nombre conocido, y cada palabra entera que cambia se anota.

Nunca inventa: sin la lista, o sin una pareja única, el nombre queda como se
leyó y se decide como siempre.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from .nombres import CONECTORES, clave

#: Lo que, en el asunto del inventario, precede al nombre del alumno.
_ROTULO_DEL_NOMBRE = re.compile(
    r"\b(?:ACTA DE GRADO|FINAL DE GRADO|ALUMN[OA]|ESTUDIANTE|GRADUAND[OA]|EGRESAD[OA]|"
    r"SENOR(?:ITA|A)?|SRTA|SRITA|SRA|SR)\b"
)
#: Lo que, en el asunto, sigue al nombre: la tesis, el jurado, la frase.
_TRAS_EL_NOMBRE = frozenset(
    {
        "TESIS", "TITULADA", "TITULADO", "CALIFICACION", "CALIFICADO", "JURADO", "EXAMINADORES", "OBJETO",
        "EN", "PARA", "QUIEN", "QUE", "CON", "POR", "EXAMEN", "EXAMENES", "A", "AL", "EL", "CURSO", "ANO",
        "MATERIA", "MATERIAS", "ASIGNATURA", "ASIGNATURAS", "DOCTOR", "DOCTORA", "MEDICO", "FUE", "SE", "HA",
        "SU", "SUS", "COMO", "SOBRE", "SEGUN", "OBTUVO", "NOTA", "NOTAS", "PREPARATORIO", "PREPARATORIOS",
        "SUPLETORIO", "GRADO", "RESOLVIO", "DIGNATARIOS", "ASISTENTES", "TRAS", "MENCIONADO", "ALUMNOS",
        "ESTUDIANTES", "PROMOCION", "ACTA", "RESOLUCION", "NO", "NUMERO", "FOLIO", "FOLIOS", "FECHA",
        "PRIMER", "PRIMERO", "SEGUNDO", "TERCER", "TERCERO", "CUARTO", "QUINTO", "SEXTO", "ULTIMO",
        "SENORES", "DECANO", "PRESIDENTE", "SECRETARIO", "RECTOR", "PROFESOR",
    }
)
#: Cuántas palabras, como mucho, tiene el nombre de un asunto.
PALABRAS_DEL_NOMBRE = 7
#: Desde cuánto parecido una palabra leída es la del inventario mal leída: el
#: mismo umbral con que se votan las lecturas (``nombres.PARECIDO_DE_LA_MISMA``).
#: «BELTRAM» y BELTRAN, «QUIRQGA» y QUIROGA, «GUTIERES» y GUTIERREZ.
PARECIDO_DE_LA_MISMA = 0.72
#: Desde cuánto parecido una palabra del apellido ancla la pareja: «JOSE MARIA
#: PEREZ» no es «JOSE QUINTANA MACIAS» por el JOSE y un MACIAS que se parece a
#: MARIA; «OSCAR SIMENEZ» sí es OSCAR JIMENEZ.
PARECIDO_DEL_ANCLA = 0.85
#: Qué parte de lo leído, como mínimo, tiene que casar con el nombre oficial.
PARTE_QUE_CASA = 0.6
#: Cuántas palabras plenas -- no iniciales ni conectores -- tienen que casar.
PLENAS_QUE_CASAN = 2
#: Cuántas letras de diferencia tiene la errata del inventario que pierde ante
#: un nombre conocido: «ISRRAEL» por ISRAEL.
LETRAS_DE_UNA_ERRATA = 1


@dataclass(frozen=True, slots=True)
class NombreOficial:
    """Un nombre del inventario del cliente y su fila: el orden del libro."""

    nombre: str
    orden: int


@dataclass(frozen=True, slots=True)
class Pareja:
    """El nombre oficial que corresponde a lo leído."""

    #: El nombre del inventario, entero.
    nombre: str
    leido: str
    #: Las filas del inventario donde está esta persona: un alumno con varios
    #: exámenes en el libro tiene varias.
    ordenes: tuple[int, ...]
    #: Cuántas palabras plenas casaron y cuántas de ellas son idénticas.
    plenas: int
    iguales: int


@dataclass(frozen=True, slots=True)
class Arbitraje:
    """El nombre que queda entre lo leído y el inventario, y las palabras en que no coinciden."""

    nombre: str
    #: (lo que dice el inventario, lo que se leyó) de cada palabra entera que no coincide.
    choques: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    #: (lo que dice el inventario, lo que se leyó) de **toda** diferencia, también
    #: de una letra, la palabra que sólo trae uno de los dos ("" en el otro). Sin
    #: ninguna, lo leído y el inventario dicen lo mismo: dos fuentes que se
    #: confirman. Con alguna, una persona lo mira (el operador, 2026-12-01: «el
    #: margen de error muy pero muy pequeño»).
    diferencias: tuple[tuple[str, str], ...] = field(default_factory=tuple)

    @property
    def confirmado(self) -> bool:
        """Si lo leído y el inventario dicen lo mismo, salvo las iniciales que la lectura se saltó."""
        return not self.diferencias


def _palabras(texto: str) -> list[str]:
    return re.sub(r"[^A-ZÑ0-9 ]", " ", clave(texto or "")).split()


def nombres_del_asunto(asunto: str) -> list[str]:
    """Los nombres de alumno que escribe el asunto de una fila del inventario, en mayúsculas y sin tildes.

    «ACTA DE GRADO LUIS B ORTEGA PRADA TESIS TITULADA …» da «LUIS B ORTEGA
    PRADA»; «… EXAMEN SUPLETORIO DEL ALUMNO FABIO LARA EN LAS MATERIAS …»,
    «FABIO LARA». Lo que no es un nombre -- «DE LOS ALUMNOS DE LA PROMOCION»,
    el jurado sin rótulo -- no da ninguno.
    """
    texto = " ".join(_palabras(asunto))
    nombres: list[str] = []
    for rotulo in _ROTULO_DEL_NOMBRE.finditer(texto):
        palabras: list[str] = []
        for palabra in texto[rotulo.end() :].split()[:PALABRAS_DEL_NOMBRE]:
            if palabra.isdigit() or palabra in _TRAS_EL_NOMBRE:
                break
            palabras.append(palabra)
        while palabras and palabras[0] in CONECTORES:
            palabras.pop(0)
        while palabras and palabras[-1] in CONECTORES:
            palabras.pop()
        plenas = [p for p in palabras if p not in CONECTORES and len(p) >= 3 and re.search(r"[AEIOU]", p)]
        if len(plenas) >= 2 and (nombre := " ".join(palabras)) not in nombres:
            nombres.append(nombre)
    return nombres


def asunto_de(fila: object) -> str:
    """El asunto de una fila del inventario: el texto, o el de la fila que trae también su fecha."""
    if isinstance(fila, Mapping):
        return str(fila.get("asunto") or "")
    return str(fila or "")


def fecha_de(fila: object) -> str:
    """La fecha extrema inicial de una fila del inventario, «dd-mm-aaaa»; vacía si no la trae."""
    return str(fila.get("fecha") or "") if isinstance(fila, Mapping) else ""


def oficiales_del_inventario(asuntos: Sequence[object]) -> list[NombreOficial]:
    """Los nombres de alumno de las filas del inventario de un libro, con el orden de su fila."""
    return [
        NombreOficial(nombre, orden) for orden, fila in enumerate(asuntos) for nombre in nombres_del_asunto(asunto_de(fila))
    ]


# -- el emparejamiento ---------------------------------------------------------------


def _sin_enie(palabra: str) -> str:
    """La palabra con la Ñ como N: el OCR la lee N y el inventario la escribe Ñ («MUNOZ», MUÑOZ)."""
    return palabra.replace("Ñ", "N")


def _parecido(una: str, otra: str) -> float:
    return difflib.SequenceMatcher(None, _sin_enie(una), _sin_enie(otra)).ratio()


def _puntos(leida: str, oficial: str) -> int:
    """Cuánto vale emparejar dos palabras: 3 idénticas, 2 parecidas, 1 la inicial; 0 no casan."""
    if leida in CONECTORES or oficial in CONECTORES:
        return 0
    if _sin_enie(leida) == _sin_enie(oficial):
        return 3
    if len(leida) == 1 or len(oficial) == 1:
        return 1 if leida[0] == oficial[0] else 0
    return 2 if _parecido(leida, oficial) >= PARECIDO_DE_LA_MISMA else 0


def _alineadas(leidas: Sequence[str], oficiales: Sequence[str]) -> list[tuple[int, int, int]]:
    """Las parejas (leída, oficial, puntos) que más suman sin cruzar el orden.

    Una inicial casa con cualquier palabra de su letra, así que el orden manda:
    «ARIEL NULE SALAS» con «ARIEL S NULE SALAS» empareja SALAS con SALAS, no
    con la «S».
    """
    filas, columnas = len(leidas), len(oficiales)
    suma = [[0] * (columnas + 1) for _ in range(filas + 1)]
    for a in range(1, filas + 1):
        for b in range(1, columnas + 1):
            puntos = _puntos(leidas[a - 1], oficiales[b - 1])
            suma[a][b] = max(suma[a - 1][b], suma[a][b - 1], suma[a - 1][b - 1] + puntos if puntos else 0)
    parejas: list[tuple[int, int, int]] = []
    a, b = filas, columnas
    while a and b:
        puntos = _puntos(leidas[a - 1], oficiales[b - 1])
        if puntos and suma[a][b] == suma[a - 1][b - 1] + puntos:
            parejas.append((a - 1, b - 1, puntos))
            a, b = a - 1, b - 1
        elif suma[a][b] == suma[a - 1][b]:
            a -= 1
        else:
            b -= 1
    return parejas[::-1]


def _emparejar(leido: str, oficial: str) -> tuple[str, int, int] | None:
    """El nombre oficial que sostiene lo leído, con sus plenas e iguales; ``None`` si no casan lo bastante."""
    leidas = [p for p in _palabras(leido) if p not in CONECTORES]
    oficiales = oficial.split()
    if not leidas:
        return None
    parejas = _alineadas(leidas, oficiales)
    plenas = [(a, b, puntos) for a, b, puntos in parejas if puntos >= 2 and len(leidas[a]) >= 3]
    iguales = sum(1 for _a, b, puntos in plenas if puntos == 3 and len(oficiales[b]) >= 4)
    if len(plenas) < PLENAS_QUE_CASAN or len(parejas) < PARTE_QUE_CASA * len(leidas):
        return None
    primera = next(indice for indice, palabra in enumerate(oficiales) if palabra not in CONECTORES)
    if not any(b != primera and _parecido(leidas[a], oficiales[b]) >= PARECIDO_DEL_ANCLA for a, b, _ in plenas):
        # Sin un apellido casi letra por letra, el nombre de pila no basta.
        return None
    # El nombre oficial entero: lo que la lectura no trae -- «TOMAS ELIAS» sin
    # sus apellidos -- no se recorta, se arbitra (``nombre_arbitrado``), y como
    # nadie lo leyó en el papel, su fila va a la Revisión.
    return oficial, len(plenas), iguales


def _la_misma_persona(una: str, otra: str) -> bool:
    """Si dos nombres del inventario son el mismo alumno escrito de dos maneras: «LUIS B ORTEGA P» y «… PRADA».

    Cada palabra del más corto, idéntica o su inicial en el otro: «MARIA
    PEREZ» y «MARIO PEREZ» son dos personas.
    """
    corta, larga = sorted((una.split(), otra.split()), key=len)
    parejas = [pareja for pareja in _alineadas(corta, larga) if pareja[2] != 2]
    return len(parejas) == len([p for p in corta if p not in CONECTORES])


def pareja_oficial(lecturas: Sequence[str | None], oficiales: Sequence[NombreOficial]) -> Pareja | None:
    """El nombre oficial que corresponde a las lecturas de un nombre, si es uno solo; ``None`` si no.

    Se prueba cada lectura, de la primera -- la votada -- a la última. Si dos
    alumnos distintos casan igual de bien con una lectura, o dos lecturas casan
    con alumnos distintos, no se sabe cuál es: ninguno.
    """
    if not oficiales:
        return None
    halladas: list[Pareja] = []
    for leido in dict.fromkeys(lectura for lectura in lecturas if lectura):
        candidatas = [
            (emparejado, oficial)
            for oficial in oficiales
            if (emparejado := _emparejar(leido, oficial.nombre)) is not None
        ]
        if not candidatas:
            continue
        candidatas.sort(key=lambda par: (-par[0][1], -par[0][2], -len(par[1].nombre), par[1].orden))
        (nombre, plenas, iguales), mejor = candidatas[0]
        if any(
            (otra[1], otra[2]) == (plenas, iguales) and not _la_misma_persona(oficial.nombre, mejor.nombre)
            for otra, oficial in candidatas[1:]
        ):
            return None
        ordenes = tuple(
            sorted({oficial.orden for oficial in oficiales if _la_misma_persona(oficial.nombre, mejor.nombre)})
        )
        halladas.append(Pareja(nombre, leido, ordenes, plenas, iguales))
    if not halladas:
        return None
    primera = halladas[0]
    if any(not _la_misma_persona(otra.nombre, primera.nombre) for otra in halladas[1:]):
        return None
    return primera


def en_el_orden_del_libro(parejas: Sequence[tuple[int, Sequence[int]]]) -> dict[int, int]:
    """De las parejas (página, filas del inventario), las que siguen el orden del libro y la fila de cada una.

    La fila del inventario crece con la página. Se queda la subsecuencia más
    larga que no baja -- el acta y su copia pueden ir en la misma fila --, con
    una fila por pareja: el alumno con varios exámenes en el libro tiene varias
    filas, y vale la que encaja con su página. Lo demás se sale del orden: es
    otra persona con un nombre parecido. Devuelve {posición de la pareja: fila}.
    """
    # Cada fila posible es un punto; las de una misma pareja, de mayor a menor,
    # para que la cadena no tome dos de la misma.
    puntos = sorted(
        ((pagina, -fila, indice) for indice, (pagina, filas) in enumerate(parejas) for fila in set(filas)),
    )
    anterior: list[int | None] = []
    colas: list[int] = []
    for posicion, (_pagina, menos_fila, _indice) in enumerate(puntos):
        fila = -menos_fila
        bajo, alto = 0, len(colas)
        while bajo < alto:
            medio = (bajo + alto) // 2
            if -puntos[colas[medio]][1] <= fila:
                bajo = medio + 1
            else:
                alto = medio
        anterior.append(colas[bajo - 1] if bajo else None)
        if bajo == len(colas):
            colas.append(posicion)
        else:
            colas[bajo] = posicion
    quedan: dict[int, int] = {}
    posicion = colas[-1] if colas else None
    while posicion is not None:
        _pagina, menos_fila, indice = puntos[posicion]
        quedan[indice] = -menos_fila
        posicion = anterior[posicion]
    return quedan


#: Cuántas filas del inventario, como mucho, se le muestran a la IA como los
#: alumnos posibles de un acta que nadie leyó: más, y el hueco del libro es
#: demasiado grande para saber cuál es.
CANDIDATOS_POR_EL_ORDEN = 3


def candidatos_por_el_orden(
    pagina: int, anclas: Sequence[tuple[int, int]], oficiales: Sequence[NombreOficial]
) -> list[NombreOficial]:
    """Los alumnos que el inventario pone entre las actas vecinas ya emparejadas: los posibles de esta página.

    El acta de un solo alumno cuyo nombre nadie leyó (2026-12-01): sus vecinas
    de delante y de detrás ya casaron con su fila (``anclas``, (página, fila)),
    y el inventario va en el orden del libro, así que su alumno es uno de los de
    entre esas dos filas. Si son más de ``CANDIDATOS_POR_EL_ORDEN``, ninguno.
    """
    antes = max((fila for de_la_pagina, fila in anclas if de_la_pagina < pagina), default=None)
    despues = min((fila for de_la_pagina, fila in anclas if de_la_pagina > pagina), default=None)
    if antes is None and despues is None:
        return []
    desde = antes + 1 if antes is not None else despues - CANDIDATOS_POR_EL_ORDEN
    hasta = despues - 1 if despues is not None else antes + CANDIDATOS_POR_EL_ORDEN
    vistos: dict[str, NombreOficial] = {}
    for oficial in oficiales:
        if desde <= oficial.orden <= hasta and not any(_la_misma_persona(oficial.nombre, otro) for otro in vistos):
            vistos[oficial.nombre] = oficial
    candidatos = list(vistos.values())
    return candidatos if len(candidatos) <= CANDIDATOS_POR_EL_ORDEN else []


# -- la fecha --------------------------------------------------------------------------


def _como_fecha(texto: str):
    from datetime import date

    hallada = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", texto or "")
    if not hallada:
        return None
    try:
        return date(int(hallada.group(3)), int(hallada.group(2)), int(hallada.group(1)))
    except ValueError:
        return None


@dataclass(frozen=True, slots=True)
class FechaArbitrada:
    """La fecha que queda entre la leída y la del inventario, y por qué; ``motivo`` vacío si coinciden."""

    fecha: str
    motivo: str = ""


def fecha_arbitrada(leida: str, del_cliente: str, *, anterior: str = "", siguiente: str = "") -> FechaArbitrada:
    """La fecha de un acta entre la que se leyó y la que escribe el inventario del cliente.

    El operador, 2026-12-01: «ojo con las fechas, que no se te escapen».
    Medido contra el inventario, 3689 tenía 57 de 91 fechas iguales y 14 sin
    leer. En el papel, el inventario acertó cinco de seis: «veintisiete (27)…
    Enero», «ocho (8)… Marzo», «cuatro (4)… febrero… 1942». El bot, una:
    «marzo de 1.933», donde el inventario escribe 1939.

    * Si coinciden, queda, sin motivo.
    * Si no se leyó, la del inventario, y se mira.
    * Si difieren, la que cae en el orden del libro, entre la fecha del acta
      de antes y la de después; si caen las dos o ninguna, la del inventario.
      Y se mira.
    """
    if not del_cliente or not _como_fecha(del_cliente) or leida == del_cliente:
        return FechaArbitrada(leida)
    if not _como_fecha(leida):
        return FechaArbitrada(
            del_cliente,
            f"la fecha no se leyó en el papel: se tomó la del inventario del cliente, {del_cliente}; revísela",
        )
    desde, hasta = _como_fecha(anterior), _como_fecha(siguiente)

    def cabe(texto: str) -> bool:
        fecha = _como_fecha(texto)
        return fecha is not None and (desde is None or desde <= fecha) and (hasta is None or fecha <= hasta)

    queda = leida if cabe(leida) and not cabe(del_cliente) else del_cliente
    return FechaArbitrada(
        queda,
        f"la fecha leída {leida} y la del inventario del cliente {del_cliente} no coinciden: "
        f"queda {queda}{' por el orden del libro' if queda == leida else ''}; revísela en el papel",
    )


# -- el arbitraje --------------------------------------------------------------------


def _letras_de_diferencia(una: str, otra: str) -> int:
    previa = list(range(len(otra) + 1))
    for i, letra in enumerate(una, start=1):
        actual = [i]
        for j, suya in enumerate(otra, start=1):
            actual.append(min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + (letra != suya)))
        previa = actual
    return previa[-1]


#: La «RR» sólo va entre vocales: «ISRRAEL» es una errata de ISRAEL.
_RR_FUERA_DE_SITIO = re.compile(r"(?<![AEIOU])RR|RR(?![AEIOU])")


def _es_errata(suya: str, leida: str, conocidas: Collection[str]) -> bool:
    """Si la palabra del inventario es una errata de la leída: a una letra, imposible o desconocida frente a una conocida."""
    if _letras_de_diferencia(suya, leida) > LETRAS_DE_UNA_ERRATA:
        return False
    if _RR_FUERA_DE_SITIO.search(suya) and not _RR_FUERA_DE_SITIO.search(leida):
        return True
    return suya not in conocidas and leida in conocidas


def nombre_arbitrado(
    leido: str, oficial: str, *, manda_lo_leido: bool = False, conocidas: Collection[str] = ()
) -> Arbitraje:
    """El nombre que queda entre lo leído y el nombre del inventario que le corresponde, palabra por palabra.

    El esqueleto es el del inventario: sus palabras, en su orden, con las
    iniciales y los segundos nombres que la lectura se saltó («SAUL C.
    VARELA MEJIA»). En cada palabra donde no coinciden:

    * la inicial contra la palabra entera: la entera;
    * si la IA miró el papel con el nombre del inventario al lado
      (``manda_lo_leido``), lo que ella leyó;
    * si no, el inventario -- acertó 15 de 16 en el papel --, salvo su errata
      de una letra: la que no puede escribirse en español («ISRRAEL» por
      ISRAEL) o la desconocida frente a un nombre conocido («GREGRORIO»).

    Las palabras enteras que se cambian, en un sentido o en el otro, van en
    ``choques``; y toda diferencia, también de una letra o la palabra que sólo
    trae uno de los dos, en ``diferencias``: entonces el nombre no está
    confirmado por las dos fuentes y una persona lo mira.
    """
    leidas = [p for p in _palabras(leido) if p not in CONECTORES]
    oficiales = oficial.split()
    emparejadas = {b: a for a, b, _ in _alineadas(leidas, oficiales)}
    # Entre dos parejas, el mismo número de palabras a cada lado: la misma
    # posición del nombre, aunque no se parezcan («ROMEN» y RAMON).
    anclas = sorted(emparejadas.items())
    tramos = [(-1, -1), *((b, a) for b, a in anclas), (len(oficiales), len(leidas))]
    for (desde_b, desde_a), (hasta_b, hasta_a) in zip(tramos, tramos[1:], strict=False):
        huecos_b = [b for b in range(desde_b + 1, hasta_b) if oficiales[b] not in CONECTORES]
        huecos_a = list(range(desde_a + 1, hasta_a))
        if len(huecos_b) != len(huecos_a):
            # La inicial que la lectura se saltó no ocupa sitio: «SAUL VARELA
            # MEJIA» contra «SAUL C DAVILA MEJIA» pone DAVILA frente a VARELA.
            huecos_b = [b for b in huecos_b if len(oficiales[b]) > 1]
        if huecos_b and len(huecos_b) == len(huecos_a):
            emparejadas.update(zip(huecos_b, huecos_a, strict=True))
    palabras: list[str] = []
    choques: list[tuple[str, str]] = []
    diferencias: list[tuple[str, str]] = []
    for b, suya in enumerate(oficiales):
        a = emparejadas.get(b)
        if a is None:
            palabras.append(suya)
            if len(suya) > 1 and suya not in CONECTORES:
                # La palabra que sólo trae el inventario: nadie la leyó en el papel.
                diferencias.append((suya, ""))
            continue
        leida = leidas[a]
        if _sin_enie(leida) == _sin_enie(suya):
            palabras.append(suya)
            continue
        if len(suya) == 1 or len(leida) == 1:
            de_la_misma_letra = leida[0] == suya[0]
            palabras.append(leida if len(suya) == 1 and de_la_misma_letra else suya)
            if not de_la_misma_letra:
                diferencias.append((suya, leida))
            continue
        queda = leida if manda_lo_leido or _es_errata(suya, leida, conocidas) else suya
        palabras.append(queda)
        diferencias.append((suya, leida))
        if _parecido(leida, suya) < PARECIDO_DE_LA_MISMA:
            choques.append((suya, leida))
    usadas = set(emparejadas.values())
    # Lo leído que no está en el inventario: se queda fuera y se dice.
    diferencias.extend(("", leida) for a, leida in enumerate(leidas) if a not in usadas)
    return Arbitraje(" ".join(palabras), tuple(choques), tuple(diferencias))
