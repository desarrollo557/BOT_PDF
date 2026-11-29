"""Dos lecturas de cada dato que identifica un documento, y qué hacer cuando no coinciden.

Lo pidió el operador el 2026-10-30, para todas las habilidades: «que se lea muy
bien cada área: nombre, cédula, todo». La IA de pago es determinista y, a página
entera, se equivoca igual en todas las apariciones de un nombre manuscrito
(«IANACHO» por CAMACHO en la ficha y en la hoja de notas). Una segunda lectura
de **otra imagen** -- el renglón del campo, recortado y ampliado -- se equivoca
en otros sitios, y así los errores se ven.

Cada habilidad describe dónde está cada campo con una :class:`Franja`; el
adaptador del mosaico la recorta y la lee, diez por página facturada; y aquí se
decide entre las dos lecturas:

* Iguales, o una sola: vale la que hay.
* Distintas: se queda la de la página entera y el dato va a revisión con las
  dos lecturas, para que alguien lo mire en el papel.

Medido sobre UPD3859718 contra 24 fichas leídas a ojo (2026-10-30): el renglón
ampliado lee **peor** que la página entera -- cambió dos cédulas buenas, y en
los nombres dio 33 alarmas en 85 fichas, casi todas suyas («GENITA» por
ACUÑA) --, pero cada discrepancia de cédula señala una cifra en riesgo. Por
eso es un detector y no un corrector, y sólo para los números.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher


@dataclass(frozen=True, slots=True)
class Franja:
    """Dónde está un campo en su formulario, para recortarlo y leerlo otra vez."""

    #: Cómo se dice el campo en la nota de revisión: «el nombre», «la cédula».
    campo: str
    #: Las leyendas impresas del renglón, en mayúsculas y sin tildes, con que
    #: la capa de texto dice a qué altura está.
    leyendas: tuple[str, ...]
    #: El rótulo impreso, como expresión regular, con que se reparte la
    #: respuesta del mosaico entre sus franjas.
    rotulo: str
    #: Alto de la franja y margen por arriba, en fracción de la altura de la hoja.
    alto: float
    margen: float
    #: El rótulo impreso que va justo debajo del campo, si lo hay: el campo es
    #: la leyenda más cercana por encima de él, no la primera de la hoja
    #: («Nombre del estudiante» y no «Nombre de los padres», 2026-11-17).
    encima_de: tuple[str, ...] = ()


def conciliar_numero(principal: str | None, segunda: str | None, campo: str) -> tuple[str | None, str | None]:
    """El número que queda -- cédula, tarjeta -- y, si las lecturas discrepan, por qué revisarlo."""
    if not segunda or segunda == principal:
        return principal, None
    if not principal:
        return segunda, None
    return principal, f"{campo} se leyó {principal} en la página y {segunda} en el renglón ampliado"


def desempatar_numero(
    principal: str | None, segunda: str | None, tercera: str | None, campo: str
) -> tuple[str | None, str | None, str | None]:
    """El número que queda cuando la página y el renglón ampliado discrepan, con una tercera mirada.

    La tercera es ``otra_mirada`` del mismo renglón: otro recorte y más zoom,
    que no repite la segunda. Si dice lo mismo que una de las dos, vale esa: dos
    de tres. En los diplomas, sobre 74 cédulas en disputa, dio la razón a la
    página en trece. Y la página también se equivoca: «49.751.465» por
    49.731.465 (CAMPO TORREGROZA, UPD3859718, pág. 23, 2026-11-17). Si no, se
    queda la de la página y va a revisión con las tres. Devuelve el número, la
    duda para revisión y la nota de cómo se decidió.
    """
    numero, duda = conciliar_numero(principal, segunda, campo)
    if duda is None:
        return numero, None, None
    if tercera and tercera == principal:
        return principal, None, None
    if tercera and tercera == segunda:
        return segunda, None, (
            f"{campo} {segunda}, como se leyó dos veces en el renglón ampliado; la página decía {principal}"
        )
    if tercera:
        duda = f"{duda} y {tercera} al mirarlo otra vez"
    return numero, duda, None


#: Cuánto se parecen dos palabras para tomarlas por la misma, mal leída.
PARECIDO_MINIMO = 0.6

#: Las partículas de un nombre: van con la palabra que las sigue («DE LA HOZ»,
#: «DEL CARMEN») y no lo identifican.
CONECTORES = frozenset({"DE", "DEL", "LA", "LAS", "LOS", "Y", "SAN", "SANTA", "VDA", "VIUDA"})


def bloques_del_nombre(nombre: str | None) -> list[tuple[str, ...]]:
    """Las palabras del nombre en bloques: cada partícula con la palabra que la sigue, y las del final con la anterior.

    «MARIA DEL CARMEN PEREZ DE LA HOZ» son MARIA · DEL CARMEN · PEREZ · DE LA
    HOZ: así se mueven juntas al poner el nombre en el orden del papel.
    """
    bloques: list[list[str]] = []
    pendientes: list[str] = []
    for palabra in (nombre or "").split():
        pendientes.append(palabra)
        if palabra not in CONECTORES:
            bloques.append(pendientes)
            pendientes = []
    if pendientes:
        if bloques:
            bloques[-1].extend(pendientes)
        else:
            bloques.append(pendientes)
    return [tuple(bloque) for bloque in bloques]


def _cabeza(bloque: Sequence[str]) -> str:
    """La palabra que dice quién es el bloque: la última que no es partícula."""
    return next((palabra for palabra in reversed(bloque) if palabra not in CONECTORES), bloque[-1])


def parejas_de_bloques(unos: Sequence[Sequence[str]], otros: Sequence[Sequence[str]]) -> dict[int, int]:
    """Qué bloque de ``otros`` es cada bloque de ``unos``, la misma palabra o mal leída: índice -> índice.

    Por su parecido (``PARECIDO_MINIMO``), de la pareja más parecida a la que
    menos, y cada bloque una sola vez. Sólo por la grafía: nunca por el sitio.
    """
    puntos = sorted(
        (
            (SequenceMatcher(None, _cabeza(uno), _cabeza(otro)).ratio(), i, j)
            for i, uno in enumerate(unos)
            for j, otro in enumerate(otros)
        ),
        key=lambda punto: (-punto[0], punto[1], punto[2]),
    )
    casadas: dict[int, int] = {}
    tomados: set[int] = set()
    for parecido, i, j in puntos:
        if parecido < PARECIDO_MINIMO:
            break
        if i in casadas or j in tomados:
            continue
        casadas[i] = j
        tomados.add(j)
    return casadas


def en_el_orden_de(nombre: str | None, orden: str | None) -> str | None:
    """Las palabras de ``nombre``, con su grafía, en el orden en que las escribe ``orden``.

    El operador (2026-11-28): el nombre «en la misma posición de nombre y
    apellido» que el papel. ``orden`` es otra lectura del mismo renglón: sólo
    dice dónde va cada palabra; la grafía es la de ``nombre``, y no se añade ni
    se quita ninguna. Cada bloque (``bloques_del_nombre``) casa con el suyo por
    su parecido; los que no casan por la grafía casan por su sitio si quedan
    tantos de un lado como del otro, y si no, siguen al bloque que tenían
    delante en ``nombre`` (o, si eran los primeros, van delante del que los
    seguía). Si ni dos bloques casan, no es la misma persona -- o no se sabe --
    y el nombre queda como estaba.
    """
    if not nombre or not orden:
        return nombre
    suyos, del_papel = bloques_del_nombre(nombre), bloques_del_nombre(orden)
    casadas = parejas_de_bloques(suyos, del_papel)
    if len(casadas) < 2:
        return nombre
    sueltos = [i for i in range(len(suyos)) if i not in casadas]
    libres = [j for j in range(len(del_papel)) if j not in casadas.values()]
    if sueltos and len(sueltos) == len(libres):
        casadas.update(zip(sueltos, libres, strict=True))
        sueltos = []

    def sitio(i: int) -> tuple[int, int, int]:
        if i in casadas:
            return casadas[i], 0, i
        if (antes := max((k for k in casadas if k < i), default=None)) is not None:
            return casadas[antes], 1, i
        return casadas[min(k for k in casadas if k > i)], -1, i

    return " ".join(palabra for i in sorted(range(len(suyos)), key=sitio) for palabra in suyos[i])


def votar_nombre(
    principal: str | None, otras: Sequence[str | None], conocidas: Collection[str] = ()
) -> tuple[str | None, str | None]:
    """El nombre que dicen la mayoría de las lecturas, y por qué revisarlo si no hay mayoría.

    Las lecturas son la ``principal`` -- la del renglón que escribe el nombre,
    que da su orden -- y las de las otras zonas donde el papel lo repite. Si
    dos dicen las mismas palabras, vale eso, siempre en el orden de la
    principal (``en_el_orden_de``): hasta el 2026-11-28, si ella no era de la
    mayoría, quedaba el orden de la zona de Observaciones, con los apellidos
    primero, y el operador pidió el nombre «tal cual» el papel. Si no, se vota
    palabra por palabra: para cada palabra de la principal, la grafía que
    repiten las otras; con un empate, la que está en la lista de nombres
    conocidos. Lo que no se pueda votar se queda como lo leyó la principal, y
    a revisión.
    """
    lecturas = [lectura for lectura in (principal, *otras) if lectura]
    if not lecturas:
        return None, None
    if len(lecturas) == 1:
        return lecturas[0], None
    conjuntos = Counter(frozenset(lectura.split()) for lectura in lecturas)
    mayoria, votos = conjuntos.most_common(1)[0]
    if votos >= 2:
        if principal and frozenset(principal.split()) == mayoria:
            return principal, None
        votada = next(lectura for lectura in reversed(lecturas) if frozenset(lectura.split()) == mayoria)
        return en_el_orden_de(votada, principal) if principal else votada, None
    base = (principal or lecturas[0]).split()
    resto = [lectura.split() for lectura in lecturas if lectura != (principal or lecturas[0])]
    votado: list[str] = []
    dudosa = False
    for palabra in base:
        candidatas = [palabra]
        for otra in resto:
            parecida = max(otra, key=lambda p: SequenceMatcher(None, palabra, p).ratio(), default=None)
            if parecida and SequenceMatcher(None, palabra, parecida).ratio() >= PARECIDO_MINIMO:
                candidatas.append(parecida)
        cuenta = Counter(candidatas).most_common()
        if len(cuenta) > 1 and cuenta[0][1] == cuenta[1][1]:
            empatadas = [p for p, n in cuenta if n == cuenta[0][1]]
            conocida = [p for p in empatadas if p in conocidas]
            elegida = conocida[0] if len(conocida) == 1 else palabra
            dudosa = dudosa or len(conocida) != 1
        else:
            elegida = cuenta[0][0]
        votado.append(elegida)
    nombre = " ".join(votado)
    if dudosa:
        leidas = " / ".join(f"«{lectura}»" for lectura in lecturas)
        return nombre, f"el nombre se leyó distinto en cada zona: {leidas}"
    return nombre, None


#: Cuántas lecturas gratuitas que coinciden pesan más que la IA que discrepa.
APOYOS_CONTRA_LA_IA = 2


def decidir_con_la_ia(
    campo: str,
    actual: object | None,
    de_la_ia: object | None,
    apoyos: int,
    *,
    igual=lambda a, b: a == b,
    mostrar=str,
) -> tuple[object | None, str | None]:
    """Lo que se entrega de un campo cuando la IA leyó también la hoja, y por qué revisarlo.

    Con «OCR + IA», la IA lee toda hoja que da una fila, no sólo las que traen
    un hueco: un número mal leído pero completo salía sin aviso (Odontología y
    Secretaría, 2026-10-31: «que el bot se asegure de que lo que entrega sí es
    lo que está en el PDF»).

    * La IA no leyó nada: queda lo del OCR.
    * El OCR no leyó nada: queda lo de la IA.
    * Coinciden: confirmado, sin nota.
    * Discrepan: gana la IA, salvo que ``apoyos`` lecturas gratuitas
      independientes digan lo mismo que el OCR. Y en los dos casos va a
      revisión con las dos lecturas.
    """
    if de_la_ia is None:
        return actual, None
    if actual is None:
        return de_la_ia, None
    if igual(actual, de_la_ia):
        return actual, None
    if apoyos >= APOYOS_CONTRA_LA_IA:
        return actual, (
            f"{campo}: el OCR leyó {mostrar(actual)} en {apoyos} lecturas y la IA "
            f"{mostrar(de_la_ia)}; se dejó {mostrar(actual)}: revíselo en el papel"
        )
    return de_la_ia, (
        f"{campo}: el OCR leyó {mostrar(actual)} y la IA {mostrar(de_la_ia)}; "
        "se dejó lo de la IA: revíselo en el papel"
    )
