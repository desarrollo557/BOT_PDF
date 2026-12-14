"""La serie de un legajo de resoluciones, y las copias que vienen fuera de ella.

Un legajo de rectoría es una racha de números seguidos -- «RESOLUCION
02991-02998» --, y detrás de cada resolución viene encuadernado lo que la
soporta: también **copias de otras resoluciones de rectoría**, de otros años o
anteriores, con su propio encabezado impreso. Una copia no es una unidad del
legajo: va dentro de la resolución que la trae.

Lo confirmó el inventario documental de la carpeta «RESOLUCIONES DE RECTORIA
3220 - 3259» (2026-10-29), una fila por resolución con sus folios: la 02991
tiene 8 folios y el bot entregaba 3 suyos y 5 de la copia 00121 en un archivo
aparte; la 00075 perdía la copia 02852. En toda la muestra las copias iban
hacia atrás (la 00121, la 00958 detrás de la 02991 o la 03522) o saltaban
miles de números (la 02852 detrás de la 00075).

La serie es la cadena más larga de números que crecen sin saltar más de
``SALTO_DE_LA_SERIE``: el inventario salta 2 a 4 números entre resoluciones
seguidas y, como mucho, 120. Se busca en todo el legajo y no a partir del
primer número, para que un legajo que empiece por una copia no la tome por
la serie. Sólo cuentan los números de rectoría -- cinco o seis cifras --: los
de facultad («002-2023») tienen su propia regla de soporte.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from datetime import date

from .fechas import fecha_de_expedicion
from .text_distance import damerau_levenshtein

#: Cuánto puede saltar la serie entre una resolución y la siguiente.
SALTO_DE_LA_SERIE = 150

_DE_RECTORIA = re.compile(r"^\d{5,6}$")

#: Con qué empieza el código de las hojas que un legajo de facultad trae antes
#: de su primera resolución -- la SOLICITUD DE EXAMEN de la pág. 1 de «1992-2002-
#: tomo 2» --: no son de ninguna resolución, y van en su propio PDF con su fila
#: (2026-11-27). El código es «PREVIAS-<su primera página>».
PREVIAS = "PREVIAS"


def es_de_las_previas(codigo: str) -> bool:
    """Si el código es el de las hojas previas a la primera resolución, no el de una resolución."""
    return codigo.startswith(f"{PREVIAS}-")


# -- el año de cada resolución de facultad -----------------------------------------

#: Los años que puede llevar una resolución de estos legajos.
_PRIMER_ANIO, _ULTIMO_ANIO = 1900, 2099
#: La fórmula de cierre con el «en Cartagena» destrozado por el OCR -- «Dada^jBR
#: Dartagena a los 26 días de marzo de 1998.», «Dada enjigrtagena…» --, que
#: ``fecha_de_expedicion`` no reconoce: de ella sólo se toma el año.
_DADA_DANADA = re.compile(r"\bDAD[AO]\b.{0,90}?\b((?:19|20)\d{2})\b")
#: La fecha impresa bajo el número en la cabecera: «Resolución 03 / 2 de febrero
#: de 1995» (tomo 001-061, 1995).
_FECHA_DE_LA_CABECERA = re.compile(r"\b\d{1,2}\s+DE\s+[A-Z]{3,}\s+DEL?\s+((?:19|20)\d{2})\b")
_RENGLONES_DE_LA_CABECERA = 15


def _plano(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn").upper()


def anio_de_su_papel(textos: Sequence[str], numero: str | None = None) -> int | None:
    """El año en que se expidió una resolución, de lo que dicen sus propias hojas; ``None`` si no lo dicen.

    Es lo que distingue la 001 de 2003 de la 001 de 2004 en un tomo de varios
    años, donde la numeración vuelve a empezar cada año (2026-11-27, «TOMO 1
    2003-2010»). En orden de confianza: la fecha de su fórmula de cierre
    (``fecha_de_expedicion``), el año de esa fórmula aunque el OCR haya
    destrozado el resto, y la fecha impresa bajo el número en la cabecera.
    """
    paginas = list(textos)
    if fecha := fecha_de_expedicion(paginas, numero=numero):
        return fecha.year
    for texto in paginas:
        plano = " ".join(_plano(texto).split())
        if (hallado := _DADA_DANADA.search(plano)) and _PRIMER_ANIO <= int(hallado.group(1)) <= _ULTIMO_ANIO:
            return int(hallado.group(1))
    if paginas:
        cabecera = " ".join(_plano("\n".join(paginas[0].splitlines()[:_RENGLONES_DE_LA_CABECERA])).split())
        if hallado := _FECHA_DE_LA_CABECERA.search(cabecera):
            return int(hallado.group(1))
    return None


def anios_de_la_serie(
    numeros: Sequence[int | None], anios: Sequence[int | None]
) -> list[tuple[int | None, bool]]:
    """El año de cada resolución del legajo, y si se sacó de la serie en vez de su papel.

    ``numeros`` es el consecutivo de cada resolución en el orden del legajo
    (``None`` si no es de la serie: una de rectoría), y ``anios`` el que dijo
    su papel (``anio_de_su_papel``). A la que no lo dice se le pone el de sus
    vecinas que lo dicen, si la numeración lo sostiene: el de la anterior si
    su número sigue al de ella, el de la siguiente si su número la precede, y
    si las dos valen, el de la más cercana en número. Si las dos vecinas son
    del mismo año, ése. Si nada lo sostiene, ``None``: no se inventa.

    Medido en los tomos de decanatura de Odontología (2026-11-27): la
    numeración vuelve a empezar cada año («034» de 2008 y luego «001» de
    2009), así que una resolución sin fecha legible entre la 033 y la 035 es
    del año de las dos.

    Y la que dice un año que la serie desmiente toma el de la serie: entre la
    184 y la 190 de 2006, la 187 que fija el calendario «del segundo periodo
    del 2006» cierra con «Dada en Cartagena de Indias, a los 17 días de Julio
    de 2003» (TOMO 1 2003-2010, pág. 126: la fórmula copiada de otra), y con
    ese año se juntaba con la 187 de 2003. Sólo cuando las dos vecinas dicen
    el mismo año y su número queda entre los de ellas.
    """
    con_anio = [i for i, (n, a) in enumerate(zip(numeros, anios, strict=True)) if n is not None and a is not None]

    def vecinas(i: int, de: list[int]) -> tuple[int | None, int | None]:
        return next((j for j in reversed(de) if j < i), None), next((j for j in de if j > i), None)

    # Primero, los años que dice el papel y la serie desmiente: los dos
    # vecinos del mismo año y el número entre los de ellos. Con los años ya
    # corregidos se rellenan después los que faltan (la 048 entre la 047 de
    # 1997 y la 049, cuya fecha el OCR leyó «1937»).
    corregidos: list[int | None] = list(anios)
    por_la_serie = [False] * len(anios)
    for i in con_anio:
        antes, despues = vecinas(i, con_anio)
        if antes is None or despues is None or anios[antes] != anios[despues] or anios[i] == anios[antes]:
            continue
        if (numeros[antes] or 0) < (numeros[i] or 0) < (numeros[despues] or 0):
            corregidos[i], por_la_serie[i] = anios[antes], True

    resultado: list[tuple[int | None, bool]] = []
    for i, numero in enumerate(numeros):
        if numero is None or corregidos[i] is not None:
            resultado.append((corregidos[i], por_la_serie[i]))
            continue
        antes, despues = vecinas(i, con_anio)
        if antes is not None and despues is not None and corregidos[antes] == corregidos[despues]:
            resultado.append((corregidos[antes], True))
            continue
        # A igual distancia gana la anterior: el libro va en el orden en que se expidieron.
        opciones: list[tuple[int, int, int]] = []
        if antes is not None and numero >= (previo := numeros[antes] or 0):
            opciones.append((numero - previo, 0, corregidos[antes] or 0))
        if despues is not None and numero <= (siguiente := numeros[despues] or 0):
            opciones.append((siguiente - numero, 1, corregidos[despues] or 0))
        resultado.append((min(opciones)[2], True) if opciones else (None, False))
    return resultado


def numeros_por_la_serie(
    numeros: Sequence[int | None], anios: Sequence[int | None], dudosos: Sequence[bool]
) -> list[tuple[int | None, bool]]:
    """El número de cada resolución, con el de la serie para el dudoso que choca con otra.

    El número escrito a máquina sobre la raya de «Resolución No. ____» no está
    en la capa de texto y se lee con OCR en la banda (``dudosos``), pero su
    letra estilizada engaña a Tesseract: la 088 entre la 087 y la 089 se leyó
    «049» y la 173 detrás de la 172 se leyó «075», y cada una se juntaba con la
    049 o la 075 de verdad, cien páginas antes (07-115 TOMO 1, pág. 156; 088-173
    TOMO 2, pág. 196; 2026-11-27). Sólo cuando el número leído ya es el de otra
    resolución del mismo año: entonces es el siguiente al de la anterior, si la
    siguiente no lo tiene ya y nadie más lo usa. Un número que no choca se
    respeta, aunque salte (los tomos de 1999 son resoluciones sueltas).
    """
    cuenta: dict[tuple[int, int], int] = {}
    for numero, anio in zip(numeros, anios, strict=True):
        if numero is not None and anio is not None:
            cuenta[(numero, anio)] = cuenta.get((numero, anio), 0) + 1
    resultado: list[tuple[int | None, bool]] = [(numero, False) for numero in numeros]
    for i, (numero, anio) in enumerate(zip(numeros, anios, strict=True)):
        if not dudosos[i] or numero is None or anio is None or cuenta.get((numero, anio), 0) < 2:
            continue
        previo = next(((resultado[j][0], anios[j]) for j in range(i - 1, -1, -1) if resultado[j][0] is not None), None)
        if previo is None or previo[1] != anio or previo[0] is None:
            continue
        candidato = previo[0] + 1
        siguiente = next((numeros[j] for j in range(i + 1, len(numeros)) if numeros[j] is not None), None)
        if siguiente == candidato or cuenta.get((candidato, anio), 0):
            continue
        cuenta[(numero, anio)] -= 1
        cuenta[(candidato, anio)] = 1
        resultado[i] = (candidato, True)
    return resultado


def leidas_hacia_atras(
    numeros: Sequence[int | None], anios: Sequence[int | None], fechas: Sequence[date | None]
) -> list[bool]:
    """Las que repiten el número de otra de su año con otra fecha, leídas hacia atrás en la serie.

    Dos resoluciones de un mismo año no comparten número: si las dos dicen la
    14 de 1952 con fechas distintas -- el 10 de octubre y el 30 de diciembre --
    son dos, y la que va detrás de la 16 es la que se leyó mal. La mano escribe
    «#17» y el OCR lee «14» (UPD3859691, hojas 29 y 32; 2026-12-07). Para
    ``numeros_por_la_serie`` es tan dudosa como la que se lee en la banda.

    Sólo con las dos fechas leídas y distintas: la copia de una resolución
    trae la fecha de ella y sigue siendo copia. Y sólo la que va hacia atrás:
    la que sigue a la anterior en la serie se respeta.
    """
    resultado = [False] * len(numeros)
    for i, (numero, anio, fecha) in enumerate(zip(numeros, anios, fechas, strict=True)):
        if numero is None or anio is None or fecha is None:
            continue
        previo = next((numeros[j] for j in range(i - 1, -1, -1) if numeros[j] is not None and anios[j] == anio), None)
        if previo is None or numero >= previo:
            continue
        resultado[i] = any(
            numeros[j] == numero and anios[j] == anio and fechas[j] is not None and fechas[j] != fecha
            for j in range(i)
        )
    return resultado


_MESES_CORTOS = {
    "ENE": 1, "FEB": 2, "MAR": 3, "ABR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AGO": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DIC": 12,
}  # fmt: skip
#: «Dic- 30/52», «Oct. 3/51», «Febrero 13/51»: la fecha que la mano escribe
#: bajo el número, con el año en dos cifras.
_FECHA_CORTA = re.compile(r"\b(ENE|FEB|MAR|ABR|MAY|JUN|JUL|AGO|SEP|OCT|NOV|DIC)[A-Z]*[.\-\s]*(\d{1,2})\s*/\s*(\d{2})\b")


def fecha_corta_de_la_cabecera(texto: str, anio: int | None) -> date | None:
    """La fecha «Dic- 30/52» bajo el número, si sus dos cifras son las de ``anio``; si no, ``None``.

    El libro de 1951-1963 (UPD3859691) fecha cada resolución así y no siempre
    trae fórmula de cierre. Las dos cifras del año sólo valen si coinciden con
    el año que ya se sabe: no se adivina el siglo.
    """
    if anio is None:
        return None
    cabecera = _plano("\n".join((texto or "").splitlines()[:_RENGLONES_DE_LA_CABECERA]))
    hallado = _FECHA_CORTA.search(cabecera)
    if hallado is None or int(hallado.group(3)) != anio % 100:
        return None
    try:
        return date(anio, _MESES_CORTOS[hallado.group(1)], int(hallado.group(2)))
    except ValueError:
        return None


def anios_del_legajo(
    numeros: Sequence[int | None], anios: Sequence[int | None], fechas: Sequence[date | None]
) -> list[tuple[int | None, bool]]:
    """``anios_de_la_serie``, sin juntar dos resoluciones distintas con el mismo número y año.

    La Decanatura expide en noviembre la resolución del calendario del año
    siguiente con el número de ese año: la 001 «Dada… a los 21 días del mes
    de noviembre de 2007» fija el primer periodo de 2008 y va entre la 135 de
    2007 y la 003 de 2008, mientras la 001 de enero de 2007 fija el de 2007
    (TOMO 1 2003-2010, págs. 153 y 199; 2026-11-27). Las dos decían «001-2007»
    y el agrupador las juntaba. Cuando dos resoluciones no seguidas dan el
    mismo número y año y sus fechas (``fechas``, la de su fórmula de cierre)
    son distintas, la segunda toma el año de su serie, si es otro. Con la
    misma fecha, o sin fecha, son copias de la misma y siguen juntas.
    """
    completos = anios_de_la_serie(numeros, anios)
    vistos: dict[tuple[int, int], int] = {}
    for i, (anio, _) in enumerate(completos):
        numero = numeros[i]
        if numero is None or anio is None:
            continue
        primero = vistos.setdefault((numero, anio), i)
        if primero == i or fechas[i] is None or fechas[primero] is None or fechas[i] == fechas[primero]:
            continue
        sin_el_suyo = list(anios)
        sin_el_suyo[i] = None
        otro = anios_de_la_serie(numeros, sin_el_suyo)[i][0]
        if otro is not None and otro != anio and (numero, otro) not in vistos:
            completos[i] = (otro, True)
            vistos[(numero, otro)] = i
    return completos


def serie_del_legajo(codigos: Sequence[str | None]) -> set[str]:
    """Los números que forman la serie del legajo, de los que traen sus páginas.

    ``codigos`` es el número de cada página en orden (``None`` si no trae).
    Entre dos cadenas igual de largas gana la que cubre más páginas.
    """
    paginas: dict[str, int] = {}
    orden: list[str] = []
    for codigo in codigos:
        if codigo is None or not _DE_RECTORIA.match(codigo):
            continue
        if codigo not in paginas:
            orden.append(codigo)
        paginas[codigo] = paginas.get(codigo, 0) + 1
    if not orden:
        return set()
    numeros = [int(codigo) for codigo in orden]
    # La cadena más larga que termina en cada número: (largo, páginas), y de dónde viene.
    mejor: list[tuple[int, int]] = []
    antes: list[int | None] = []
    for i, numero in enumerate(numeros):
        puntaje, previo = (1, paginas[orden[i]]), None
        for j in range(i):
            if numeros[j] < numero <= numeros[j] + SALTO_DE_LA_SERIE:
                candidato = (mejor[j][0] + 1, mejor[j][1] + paginas[orden[i]])
                if candidato > puntaje:
                    puntaje, previo = candidato, j
        mejor.append(puntaje)
        antes.append(previo)
    final: int | None = max(range(len(orden)), key=lambda i: mejor[i])
    serie: set[str] = set()
    while final is not None:
        serie.add(orden[final])
        final = antes[final]
    return serie


#: Cuántas resoluciones a cada lado se miran para juzgar el año de una.
VENTANA_DEL_ANIO = 3
#: Desde cuántos años de diferencia con la mediana de sus vecinas el año leído
#: es una mala lectura de la mano, y no un cambio de año del legajo.
DESVIO_DEL_ANIO = 2


def anios_corregidos_por_la_serie(
    anios: Sequence[int | None], rango: tuple[int, int] | None = None
) -> list[tuple[int | None, bool]]:
    """Cada año leído, o el de su serie si es una mala lectura: ``(año, corregido)``.

    En un legajo las resoluciones van seguidas y sus años no saltan. El año
    escrito a mano se lee mal -- «1935» y «1959» entre resoluciones de 1939,
    «1974» entre las de 1924 (carpeta 13 de Medicina, 2026-11-30) --: el que
    se aparta ``DESVIO_DEL_ANIO`` años o más de la mediana de sus vecinas, si
    al menos dos de ellas coinciden con esa mediana, es el de la serie.

    Y sólo si tiene la forma de una mala lectura: el año aparece **una sola
    vez** en el legajo y se diferencia de la mediana en **una sola cifra**. Un
    tomo que alterna años de verdad -- resoluciones del consejo de 2003 entre
    las del decano de 2006, cada año varias veces -- no se toca, ni un año que
    difiere en dos cifras (1945 entre las de 1939), que es otro papel y no
    otra lectura. Un cambio de año de verdad -- diciembre de 1939, enero de
    1940 -- se queda.

    ``rango`` son los años que el nombre del libro declara
    (``rango_de_anios_del_nombre``): «RESOLUCIONES … 1924-1928». Un año fuera
    de él es una mala lectura aunque cambie dos cifras o se repita -- «1947»
    por 1924 --, y toma el de sus vecinas si cae dentro.
    """
    cuantas = Counter(anio for anio in anios if anio is not None)
    resultado: list[tuple[int | None, bool]] = []
    for indice, anio in enumerate(anios):
        if anio is None:
            resultado.append((None, False))
            continue
        desde = max(0, indice - VENTANA_DEL_ANIO)
        vecinos = [a for j, a in enumerate(anios[desde : indice + VENTANA_DEL_ANIO + 1], start=desde) if j != indice and a is not None]
        fuera_del_rango = rango is not None and not rango[0] <= anio <= rango[1]
        if len(vecinos) < 2 or (cuantas[anio] > 1 and not fuera_del_rango):
            resultado.append((anio, False))
            continue
        mediana = sorted(vecinos)[len(vecinos) // 2]
        apoyan = sum(1 for a in vecinos if abs(a - mediana) <= 1)
        # Fuera del libro, vuelve si sus vecinas caen dentro; dentro, sólo si
        # tiene la forma de una mala lectura.
        por_el_rango = fuera_del_rango and rango[0] <= mediana <= rango[1]
        por_la_forma = abs(anio - mediana) >= DESVIO_DEL_ANIO and _una_cifra_distinta(anio, mediana)
        corregido = apoyan >= 2 and (por_el_rango or por_la_forma)
        resultado.append((mediana, True) if corregido else (anio, False))
    return resultado


#: Los años que declara el nombre de un libro: «… 1924-1928», «N°38-341
#: 1939-1946», «1946-1953-1». Sólo años de 1800 a 2099 y un tramo de menos de
#: un siglo: «3270-3276» es un rango de cajas, no de años.
_RANGO_DEL_NOMBRE = re.compile(r"(?<!\d)((?:18|19|20)\d{2})\s*-\s*((?:18|19|20)\d{2})(?!\d)")
TRAMO_MAXIMO_DE_UN_LIBRO = 99


def rango_de_anios_del_nombre(nombre: str) -> tuple[int, int] | None:
    """Los años que el nombre del libro dice cubrir, ``(desde, hasta)``; ``None`` si no dice ninguno."""
    for hallado in _RANGO_DEL_NOMBRE.finditer(nombre or ""):
        desde, hasta = int(hallado.group(1)), int(hallado.group(2))
        if desde <= hasta and hasta - desde <= TRAMO_MAXIMO_DE_UN_LIBRO:
            return desde, hasta
    return None


def _una_cifra_distinta(uno: int, otro: int) -> bool:
    """Si dos años se escriben igual salvo en una cifra: lo que cambia una mala lectura."""
    a, b = str(uno), str(otro)
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b, strict=True)) == 1


#: Cuánto puede alejarse de sus vecinas la fecha con el año corregido: el libro
#: de posesiones va en orden, con semanas entre una diligencia y la siguiente.
HOLGURA_DEL_ANIO_DEL_LIBRO_DIAS = 31


def anio_dentro_del_libro(
    leida: date,
    anterior: date | None,
    siguiente: date | None,
    rango: tuple[int, int],
    *,
    del_lugar: Sequence[int] = (),
) -> date | None:
    """La fecha leída fuera de los años del libro con el único año del libro que casa con sus vecinas; ``None`` si no hay uno solo.

    El libro de posesiones 1947-1951 dio 48 fechas fuera de sus años
    (2026-12-11): «03-06-1944» entre diligencias del 03-06-1947, «15-06-1957»
    entre las de junio de 1951. Es el año mal leído, una cifra. El día y el
    mes se quedan, que son lo que se leyó; el año se busca **dentro del
    libro**: el que deja la fecha entre la vecina anterior y la siguiente --
    las más cercanas con su fecha dentro del libro --, con un mes de holgura.

    Si caben varios, el que se diferencia del leído en una sola cifra; y si
    aún son varios, el que llevan la mayoría de las fechas cercanas del libro
    (``del_lugar``, los años de las más cercanas dentro del libro): al final
    del libro de posesiones no hay vecina siguiente, y entre 1947 y 1951 sólo
    la mayoría de junio de 1951 decide. Las vecinas fuera de orden entre sí
    -- un «20-06-1947» mal leído entre las de junio de 1951 -- no acotan nada.
    Sin un año solo, ``None``: la fecha no se inventa, va «N/A» y a la
    Revisión. Sin ninguna vecina, tampoco se decide.
    """
    if rango[0] <= leida.year <= rango[1] or (anterior is None and siguiente is None):
        return None
    holgura = HOLGURA_DEL_ANIO_DEL_LIBRO_DIAS
    if anterior is not None and siguiente is not None and (siguiente - anterior).days < -holgura:
        anterior = siguiente = None
    candidatas: list[date] = []
    for anio in range(rango[0], rango[1] + 1):
        try:
            candidata = leida.replace(year=anio)
        except ValueError:  # el 29 de febrero de un año que no lo tiene
            continue
        if anterior is not None and (candidata - anterior).days < -holgura:
            continue
        if siguiente is not None and (siguiente - candidata).days < -holgura:
            continue
        candidatas.append(candidata)
    if len(candidatas) > 1:
        candidatas = [c for c in candidatas if _una_cifra_distinta(c.year, leida.year)]
    if len(candidatas) > 1 and del_lugar:
        anio, veces = Counter(del_lugar).most_common(1)[0]
        if 2 * veces > len(del_lugar):
            candidatas = [c for c in candidatas if c.year == anio]
    return candidatas[0] if len(candidatas) == 1 else None


def fechas_con_el_anio_de_la_serie(
    fechas: Sequence[date | None], rango: tuple[int, int] | None = None
) -> list[date | None]:
    """Las fechas con el año mal leído cambiado por el de su serie (``anios_corregidos_por_la_serie``); el día y el mes, los leídos."""
    corregidos = anios_corregidos_por_la_serie([fecha.year if fecha else None for fecha in fechas], rango)
    resultado: list[date | None] = []
    for fecha, (anio, corregido) in zip(fechas, corregidos, strict=True):
        if fecha is not None and corregido and anio is not None:
            try:
                fecha = fecha.replace(year=anio)
            except ValueError:  # el 29 de febrero de un año que no lo tiene
                fecha = None
        resultado.append(fecha)
    return resultado


def completar_por_la_serie(fechas: Sequence[date | None]) -> list[date | None]:
    """Las fechas que faltan en la serie, por las de sus vecinas.

    En un legajo los números van en orden de fecha: en el inventario de la
    carpeta 3220 - 3259, el 98,9 % de las resoluciones seguidas tienen la fecha
    igual o creciente, y el 98,9 % de las que quedan entre dos de la misma
    fecha la comparten. A la que no se le pudo leer la fórmula -- «Dada en
    Cartagena de Indias^ajos^^^ e 2.025» -- se le pone la de su vecina anterior,
    que es su cota inferior (y la exacta si la siguiente dice lo mismo); sin
    anterior, la de la siguiente.
    """
    completas = list(fechas)
    for i, fecha in enumerate(fechas):
        if fecha is not None:
            continue
        antes = next((f for f in reversed(fechas[:i]) if f is not None), None)
        despues = next((f for f in fechas[i + 1 :] if f is not None), None)
        completas[i] = antes if antes is not None else despues
    return completas


def copias_fuera_de_la_serie(codigos: Sequence[str | None]) -> set[str]:
    """Los números de rectoría que aparecen en el legajo sin ser de su serie: copias."""
    serie = serie_del_legajo(codigos)
    return {
        codigo
        for codigo in codigos
        if codigo is not None and _DE_RECTORIA.match(codigo) and codigo not in serie
    }


# -- el consecutivo de las resoluciones de la UdeC (2026-12-02) -----------------------------------------------
#
# El operador: «las resoluciones en UdeC de ahora en adelante, la idea es que
# vayan los PDF en un orden consecutivo: si llevamos la resolución 23, y la
# siguiente es 98, anexarás la resolución 98 a la 23». Y la excepción: «si no
# vienen los números en consecutivo, no apliques la regla; sólo si desde el
# primero o hay un seguimiento de más de 3 resoluciones en consecutivo». El
# salto que rompe el orden es el lejano -- más de ``SALTO_QUE_SIGUE`` hacia
# adelante -- o hacia atrás, también cuando cambia el año. Un número que abre
# él mismo una racha de más de 3 seguidas es una serie nueva, no un anexo: si
# no, un año entero quedaría pegado a la última del anterior.

#: Cuánto puede saltar hacia adelante una resolución sin romper el orden: en el
#: libro puede faltar alguna (23 → 25).
SALTO_QUE_SIGUE = 5
#: Cuántas resoluciones seguidas hacen que el libro «vaya en consecutivo»: más de 3.
SEGUIDAS_PARA_EL_CONSECUTIVO = 4


def _sigue(anterior: int | None, siguiente: int | None) -> bool:
    return anterior is not None and siguiente is not None and 1 <= siguiente - anterior <= SALTO_QUE_SIGUE


def _llena_su_hueco(huecos: set[int], ultimo: int, numero: int) -> bool:
    """Si ``numero`` es uno que la cuenta acaba de saltar, a menos de ``SALTO_QUE_SIGUE`` de la última."""
    return numero in huecos and ultimo - numero <= SALTO_QUE_SIGUE


def _abre_su_racha(numeros: Sequence[int | None], desde: int) -> bool:
    """Si la resolución ``desde`` abre una racha de más de 3 seguidas: es una serie nueva, no un anexo.

    La que llena el hueco que la racha acaba de saltar también cuenta: el año
    que empieza con la 001, la 002, la 004 y la 003 abre su serie igual que en
    orden, y no se anexa entero a la última del año anterior (2026-12-04).
    """
    cuenta, previo = 1, numeros[desde]
    huecos: set[int] = set()
    for numero in numeros[desde + 1 :]:
        if numero is None:
            continue
        if _sigue(previo, numero):
            huecos.update(range(previo + 1, numero))
            cuenta, previo = cuenta + 1, numero
        elif previo is not None and _llena_su_hueco(huecos, previo, numero):
            huecos.discard(numero)
            cuenta += 1
        else:
            break
        if cuenta >= SEGUIDAS_PARA_EL_CONSECUTIVO:
            return True
    return cuenta >= SEGUIDAS_PARA_EL_CONSECUTIVO


def _el_consecutivo(numeros: Sequence[int | None]) -> tuple[dict[int, int], dict[int, int]]:
    """Las anexas, con la anterior a la que van, y las que llenan su hueco, con la que las precede en la serie."""
    anexas: dict[int, int] = {}
    llenan: dict[int, int] = {}
    ultima: int | None = None
    racha = 0
    huecos: set[int] = set()
    for posicion, numero in enumerate(numeros):
        if numero is None:
            continue
        if ultima is None:
            ultima, racha = posicion, 1
            continue
        if _sigue(numeros[ultima], numero):
            huecos.update(range(numeros[ultima] + 1, numero))
            ultima, racha = posicion, racha + 1
            continue
        if _llena_su_hueco(huecos, numeros[ultima], numero):
            # La que faltaba también es del libro: cuenta en la racha.
            huecos.discard(numero)
            llenan[posicion] = ultima
            racha += 1
            continue
        if racha >= SEGUIDAS_PARA_EL_CONSECUTIVO and not _abre_su_racha(numeros, posicion):
            anexas[posicion] = ultima
            continue
        ultima, racha, huecos = posicion, 1, set()
    return anexas, llenan


def anexas_por_el_consecutivo(numeros: Sequence[int | None]) -> dict[int, int]:
    """Las resoluciones que rompen el consecutivo del libro y la anterior a la que van anexas, por su posición.

    Sólo cuando el libro va en consecutivo: la racha que lleva tiene más de 3
    resoluciones seguidas. Tras un anexo la cuenta sigue desde la última buena
    -- 23, 98, 24: la 98 va anexa a la 23 y la 24 sigue a la 23 --. Las que no
    tienen número no cuentan.

    La que llena un hueco que la cuenta acaba de saltar no es un anexo: es la
    que faltaba, encuadernada una hoja más allá -- la 023, la 025 y luego la
    024 (UPD3859716, 1942; 2026-12-04) --. Sólo si el hueco quedó a menos de
    ``SALTO_QUE_SIGUE`` de la última: una copia lejana sigue siendo un anexo.
    Cuenta en la racha, y en la de la serie que empieza (``_abre_su_racha``).
    Va a Revisión con su motivo (``llenan_su_hueco``).
    """
    return _el_consecutivo(numeros)[0]


def llenan_su_hueco(numeros: Sequence[int | None]) -> dict[int, int]:
    """Las que llenan el hueco que la cuenta acaba de saltar, con la posición de la que las precede en el papel.

    No se anexan (``anexas_por_el_consecutivo``), pero no es la regla que dictó
    el operador -- «rompe el orden el número que va hacia atrás» --: la hoja
    va a Revisión con su motivo, y el revisor mira en el papel que sea la que
    faltaba y no un anexo de la anterior (2026-12-04).
    """
    return _el_consecutivo(numeros)[1]


# -- el número leído con una cifra de más, de menos o cambiada (2026-12-04) ----------------------------------------
#
# En el libro manuscrito del Decano de Medicina de 1939-1946 (UPD3859716) la
# mano se lee con una cifra cambiada: «345» entre la 342 y la 344, «112» entre
# la 411 y la 413, «083» entre la 052 y la 054, «096» y «097» entre la 024 y
# la 028. Cada una salía con el nombre de otra: la «345» se juntaba con la 345
# de verdad, dos hojas más allá, y la regla del consecutivo anexaba la «112» a
# la 411.

#: Cuántas resoluciones puede haber entre las dos que encierran el hueco.
RACHA_QUE_SE_REPARA = 4
#: Cuántas cifras puede cambiar una mala lectura: una sola.
CIFRAS_DE_UNA_MALA_LECTURA = 1


def numeros_reparados_por_la_serie(
    numeros: Sequence[int | None],
    ultimos: Sequence[int | None] | None = None,
    dudosos: Sequence[bool] | None = None,
) -> dict[int, int]:
    """Las resoluciones cuyo número leído no es el que les da la serie: ``{posición: número}``.

    Dos resoluciones encierran un hueco cuando entre ellas hay justo tantas
    como números libres dejan: cada una tiene el suyo, en orden. Si lo leído
    difiere de él en una sola cifra -- cambiada, de más, de menos, o dos
    vecinas trocadas --, es una mala lectura y vale el de la serie. Lo que
    difiere en más se respeta: puede ser otro papel, y lo juzga la regla del
    consecutivo.

    Salvo la única de un hueco de un solo número, leída hacia atrás: entre la
    414 y la 416 sólo cabe la 415, y la mano se leyó «112» y «442»; entre la 035
    y la 037, «024», y la hoja se iba al PDF de la 024, doce hojas antes
    (UPD3859716, 2026-12-04). Lo leído hacia adelante -- la 98 entre la 23 y la
    25 -- sigue siendo de la regla del consecutivo, como lo dictó el operador.

    Libres son los números del hueco que no aparecen cerca: dos resoluciones
    encuadernadas al revés -- la 025 antes de la 024 -- no le quitan su sitio a
    la 026 y la 027 que siguen. Y no encierra nada un número que aparece dos
    veces cerca: uno de los dos es el mal leído.

    Lo leído que cabe en la serie tal cual no se toca, y el hueco no se
    repara: en 40, 41, 44, 43, 45 la 44 encuadernada antes de la 43, con la 42
    que falta, lo explica igual que una 42 mal leída, y ante la duda vale lo
    leído. Cabe tal cual el número que queda entre las vecinas sin repetirse;
    no cabe el que se repite cerca (la «345» con la 345 dos hojas más allá) ni
    el que cae fuera de ellas (la «112» entre la 414 y la 416). Sin esto, un
    hueco de verdad junto a dos al revés renombraba tres bien leídas, y la
    serie del Consejo intercalada en la de la Presidencia, cuatro (revisión del
    2026-12-04).

    ``numeros``: el de cada resolución, en orden (``None`` la que no cuenta: la
    BIS, la que trae su año, la de rectoría). ``ultimos``: el último que abre
    su primera hoja, si trae varias (``hoja_compartida``). ``dudosos``: las
    leídas de la imagen; el número de la capa de texto es el del papel y nunca
    se toca.

    La numeración que vuelve a la 1 empieza otra serie (``series_del_libro``):
    el libro que numera cada año (UPD3859691, 1951-1963) no mezcla la 006 de
    1953 con la 007 y la 008 de 1952 para inventarse un hueco (2026-12-07).
    """
    if ultimos is None:
        ultimos = numeros
    series = series_del_libro(numeros)
    if len(series) > 1:
        reparados: dict[int, int] = {}
        for serie in series:
            de_la_serie = numeros_reparados_por_la_serie(
                numeros[serie.start : serie.stop],
                ultimos[serie.start : serie.stop],
                dudosos[serie.start : serie.stop] if dudosos is not None else None,
            )
            reparados.update({serie.start + posicion: numero for posicion, numero in de_la_serie.items()})
        return reparados
    return _reparados_en_su_serie(numeros, ultimos, dudosos)


def series_del_libro(numeros: Sequence[int | None]) -> list[range]:
    """Las posiciones de cada serie del libro: una nueva empieza donde la numeración vuelve a la 1.

    El libro de resoluciones del Consejo Directivo de Medicina de 1951-1963
    (UPD3859691) numera cada año desde la 1: «Año de 1.959 / Resolución Nº 1».
    Sólo la 1 leída corta, detrás de un número mayor: lo demás que va hacia
    atrás puede ser una mala lectura o dos encuadernadas al revés, y lo juzga
    la serie como siempre. Cortar sólo quita reparaciones, nunca las añade.
    """
    cortes = [0]
    anterior: int | None = None
    for posicion, numero in enumerate(numeros):
        if numero is None:
            continue
        if numero == 1 and anterior is not None and anterior > 1:
            cortes.append(posicion)
        anterior = numero
    cortes.append(len(numeros))
    return [range(desde, hasta) for desde, hasta in zip(cortes, cortes[1:], strict=False) if desde < hasta]


def _reparados_en_su_serie(
    numeros: Sequence[int | None],
    ultimos: Sequence[int | None],
    dudosos: Sequence[bool] | None,
) -> dict[int, int]:
    """``numeros_reparados_por_la_serie`` dentro de una sola serie del libro."""
    presentes = [i for i, numero in enumerate(numeros) if numero is not None]
    reparados: dict[int, int] = {}
    k = 0
    while k < len(presentes):
        desde = presentes[k]
        ultimo = ultimos[desde] if ultimos[desde] is not None else numeros[desde]
        cierra = None
        for m in range(k + 1, min(k + 2 + RACHA_QUE_SE_REPARA, len(presentes))):
            hasta = presentes[m]
            entre = presentes[k + 1 : m]
            hueco = numeros[hasta] - ultimo - 1
            if hueco < 0 or hueco > len(entre) + 2 * RACHA_QUE_SE_REPARA:
                continue
            if any(ultimos[s] not in (None, numeros[s]) for s in entre):
                # Una hoja del hueco abre varias: no se sabe cuántos números gasta.
                break
            ventana = [i for i in presentes[max(0, k - RACHA_QUE_SE_REPARA) : m + 1 + RACHA_QUE_SE_REPARA] if i != hasta]
            if any(numeros[i] == numeros[hasta] for i in ventana):
                continue
            vecinas = {numeros[i] for i in ventana if i not in entre}
            libres = [n for n in range(ultimo + 1, numeros[hasta]) if n not in vecinas]
            if len(libres) == len(entre):
                if any(
                    _cabe_como_se_leyo(numeros, posicion, esperado, ventana, entre, numeros[hasta])
                    for posicion, esperado in zip(entre, libres, strict=True)
                ):
                    continue
                cierra = m
                # La única de un hueco de un solo número: entre la 414 y la 416
                # sólo cabe la 415, aunque la mano se lea «112» (UPD3859716).
                sola = hueco == 1 and len(entre) == 1
                for posicion, esperado in zip(entre, libres, strict=True):
                    leido = numeros[posicion]
                    if leido == esperado or not (dudosos is None or dudosos[posicion]):
                        continue
                    if _una_mala_lectura(leido, esperado) or (sola and leido < esperado):
                        reparados[posicion] = esperado
                break
        k = cierra if cierra is not None else k + 1
    _la_de_un_hueco_de_varios(numeros, ultimos, dudosos, presentes, reparados)
    return reparados


def _la_de_un_hueco_de_varios(
    numeros: Sequence[int | None],
    ultimos: Sequence[int | None],
    dudosos: Sequence[bool] | None,
    presentes: Sequence[int],
    reparados: dict[int, int],
) -> None:
    """La que quedó fuera de la serie en un hueco de varios números, si uno solo de los libres está a una cifra de lo leído.

    «1469» entre la 144 y la 147, con la 145 sin leer en el papel, es la 146
    (UPD3859716, pág. 308): el hueco tiene dos números y una sola leída, y la
    cuenta no lo encierra. Sólo lo leído con una cifra de más que las de su
    serie -- no puede ser de ella tal cual --, y con un único candidato: con
    dos, se respeta. Lo demás de un hueco de varios lo juzga la regla del
    consecutivo: sin saber qué hoja abre dos, la «38» entre la 26 y la 29
    puede ser la 28 o no.
    """
    for indice in range(1, len(presentes) - 1):
        posicion = presentes[indice]
        leido = numeros[posicion]
        if leido is None or posicion in reparados or not (dudosos is None or dudosos[posicion]):
            continue
        anterior, siguiente = presentes[indice - 1], presentes[indice + 1]
        desde = reparados.get(anterior, ultimos[anterior] if ultimos[anterior] is not None else numeros[anterior])
        hasta = reparados.get(siguiente, numeros[siguiente])
        if desde is None or hasta is None or not 2 <= hasta - desde <= RACHA_QUE_SE_REPARA + 1:
            continue
        if len(str(leido)) <= len(str(hasta)):
            continue
        ventana = presentes[max(0, indice - RACHA_QUE_SE_REPARA) : indice + 1 + RACHA_QUE_SE_REPARA]
        otras = {numeros[i] for i in ventana if i != posicion}
        cerca = [n for n in range(desde + 1, hasta) if n not in otras and _una_mala_lectura(leido, n)]
        if len(cerca) == 1:
            reparados[posicion] = cerca[0]


def _cabe_como_se_leyo(
    numeros: Sequence[int | None],
    posicion: int,
    esperado: int,
    ventana: Sequence[int],
    entre: Sequence[int],
    cierre: int,
) -> bool:
    """Si lo leído en ``posicion`` puede ser de la serie tal cual: queda entre sus vecinas y no se repite cerca.

    Las vecinas son las de fuera del hueco: en 072, «013», «014», 075 la 013 no
    deja dentro a la 014.

    La que se repite cerca fuera de su orden no le quita el sitio: en 012,
    014, 015, 016, «014» la segunda va hacia atrás y es la mala lectura -- la
    17 del papel --, y la primera es la 014 de verdad (UPD3859691, 1952;
    2026-12-07). La «345» de la hoja de la 343, entre la 342 y la 344, sí se
    repara: la otra 345 va en su orden.
    """
    leido = numeros[posicion]
    if leido is None or leido == esperado:
        return False
    if leido == cierre or any(numeros[i] == leido and _en_su_orden(numeros, i) for i in ventana if i != posicion):
        return False
    vecinas = [n for n in (*(numeros[i] for i in ventana if i not in entre), cierre) if n is not None]
    return min(vecinas) < leido < max(vecinas)


def _en_su_orden(numeros: Sequence[int | None], posicion: int) -> bool:
    """Si el número de ``posicion`` no va hacia atrás: ni menor que el que lo precede ni mayor que el que lo sigue.

    Dos seguidas con el mismo número van las dos en su orden: una es la mala
    lectura de la siguiente, y la serie lo decide.
    """
    numero = numeros[posicion]
    antes = next((n for n in reversed(numeros[:posicion]) if n is not None), None)
    despues = next((n for n in numeros[posicion + 1 :] if n is not None), None)
    return numero is not None and (antes is None or antes <= numero) and (despues is None or numero <= despues)


def _una_mala_lectura(leido: int, esperado: int) -> bool:
    """Si ``leido`` es ``esperado`` con una cifra cambiada, de más, de menos o dos vecinas trocadas."""
    return damerau_levenshtein(f"{leido:03d}", f"{esperado:03d}", ceiling=CIFRAS_DE_UNA_MALA_LECTURA) <= (
        CIFRAS_DE_UNA_MALA_LECTURA
    )


# -- el número que se quedó sin su año (2026-12-14) ----------------------------------

#: El número del legajo sin su año: «0005», «0005 BIS».
_SOLO_EL_NUMERO = re.compile(r"^(\d+)( BIS)?$")
#: El número completo: «005-1962», «002 BIS-1963».
_EL_NUMERO_CON_SU_ANIO = re.compile(r"^(\d+)( BIS)?-(\d{4})$")


def codigos_con_su_anio(codigos: Sequence[str], anios_del_papel: Sequence[int | None]) -> list[tuple[int, str, str]]:
    """El número que salió sin su año, con el de la serie: «0005» entre la 004-1962 y la 002-1963 es la «005-1962».

    El operador, 2026-12-14, ante UPD3859691: «RESOLUCION 0005», «0006»,
    «0005 BIS» y «0019» salían sin año y con cuatro cifras, entre las
    «004-1962» y «020-1963» del mismo libro. Las partió el corte por las
    puntas después de que la serie pusiera los años, y heredaron el número
    tal cual de su encabezado. Aquí, con todos los códigos ya puestos: el año
    de su papel (``anios_del_papel``) o, si no lo dice, el de la serie
    (``anios_de_la_serie``); la BIS, el de la resolución que la precede. Y el
    número con tres cifras, como las demás. Si nada lo sostiene, se queda.
    Sólo en el legajo que escribe sus números con el año -- la mayoría y dos
    por lo menos --: el que numera sin año, «00073», «00410 BIS», va así.

    Devuelve (índice, código, nota) de cada uno que cambia.
    """
    con_su_anio = sum(1 for codigo in codigos if _EL_NUMERO_CON_SU_ANIO.match(codigo or ""))
    sin_su_anio = sum(1 for codigo in codigos if _SOLO_EL_NUMERO.match(codigo or ""))
    if con_su_anio < 2 or con_su_anio <= sin_su_anio:
        return []
    numeros: list[int | None] = []
    anios: list[int | None] = []
    for codigo, del_papel in zip(codigos, anios_del_papel, strict=True):
        if (completo := _EL_NUMERO_CON_SU_ANIO.match(codigo or "")) is not None:
            numeros.append(None if completo.group(2) else int(completo.group(1)))
            anios.append(int(completo.group(3)))
        elif (solo := _SOLO_EL_NUMERO.match(codigo or "")) is not None:
            numeros.append(None if solo.group(2) else int(solo.group(1)))
            anios.append(del_papel)
        else:
            numeros.append(None)
            anios.append(None)
    por_la_serie = anios_de_la_serie(numeros, anios)
    usados = set(codigos)
    cambios: list[tuple[int, str, str]] = []
    ultimo: int | None = None
    for indice, codigo in enumerate(codigos):
        solo = _SOLO_EL_NUMERO.match(codigo or "")
        anio = anios[indice] if solo and solo.group(2) else por_la_serie[indice][0]
        if solo is not None and solo.group(2) and anio is None:
            anio = ultimo  # la BIS va tras su resolución: su año
        if solo is not None and anio is not None:
            nuevo = f"{int(solo.group(1)):03d}{solo.group(2) or ''}-{anio}"
            if nuevo not in usados:
                usados.add(nuevo)
                de_donde = "su papel" if anios_del_papel[indice] == anio else "la serie del legajo"
                cambios.append(
                    (
                        indice,
                        nuevo,
                        f"el número «{codigo}» salió sin su año; el año {anio} lo dice {de_donde}: "
                        f"va como «{nuevo}», revíselo en el papel",
                    )
                )
        if (con_anio := _EL_NUMERO_CON_SU_ANIO.match(codigo or "")) is not None:
            ultimo = int(con_anio.group(3))
        elif anio is not None:
            ultimo = anio
    return cambios
