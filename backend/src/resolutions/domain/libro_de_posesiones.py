"""Lo que hace uniforme un libro de posesiones: una persona, una sola forma; el número, el de su serie.

El operador, 2026-12-14, ante los 430 PDF de UPD3859677 con «Mistral»: el
esqueleto «PERSONA - POSESION No. N - CARGO» se cumplía, pero lo de dentro no
era uniforme:

* la misma persona escrita de varias formas en el libro -- «ALFEDRO PINZUELA» y
  «ALFREDO PINZUELA», «CORNELIO TARMEDO» y «CORNELIO TALMEDO» --;
* el número de la diligencia leído con un trazo cambiado -- «1» por la No. 5,
  «937» por la 237, «23» por la 103 --, cuando sus vecinas, seguidas, dicen
  cuál le toca.

Aquí, el razonamiento sobre el libro entero, sin pagar ninguna lectura. Lo que
se cambia va a Revisión con su motivo: el operador lo mira en el papel.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Sequence

#: Cuántas diligencias de cada lado se miran para saber cuál le toca a una:
#: la vecina de al lado, o la de dos más allá si la de al lado no tiene número.
VECINAS_DE_LA_SERIE = 2


def _cifras(valor: str | None) -> str:
    return re.sub(r"\D", "", valor or "")


def numero_parecido(leido: str, de_la_serie: str) -> bool:
    """Si ``leido`` puede ser ``de_la_serie`` con un trazo mal leído.

    Del mismo largo, con una cifra cambiada: «1» por 5, «937» por 237. Con una
    cifra de más o de menos, si acaban igual: «23» por 103 (la mano hace del
    «10» un trazo que el lector no ve). Lo demás no es el mismo número mal
    leído: puede ser otra serie del libro.
    """
    if not leido or not de_la_serie or leido == de_la_serie:
        return False
    if len(leido) == len(de_la_serie):
        return sum(a != b for a, b in zip(leido, de_la_serie, strict=True)) == 1
    return abs(len(leido) - len(de_la_serie)) == 1 and leido[-1] == de_la_serie[-1]


def numeros_que_rompen_la_serie(numeros: Sequence[str | None]) -> list[tuple[int, str, str]]:
    """El número de cada diligencia que rompe la serie de sus vecinas, con el que le toca (2026-12-14).

    ``numeros``: el de cada diligencia en el orden del libro (``None`` si no
    tiene). Para la diligencia ``i`` se busca, a cada lado y a no más de
    ``VECINAS_DE_LA_SERIE``, la vecina más cercana con número; si las dos
    cuadran entre sí -- la de después menos la de antes es la distancia que las
    separa --, a ``i`` le toca la de antes más su distancia. Si lo leído no es
    eso y se le parece (``numero_parecido``), se cambia.

    Con las lecturas como estaban, no con las ya cambiadas: una reparación no
    arrastra a la siguiente. La diligencia del principio o del final del libro
    no se toca: con una vecina sola no se sabe si el libro empieza en otra
    serie. Ni la que encaja en otra serie seguida (450, 451, 452…): sus vecinas
    no cuadran con ella y con las de antes a la vez.

    Devuelve (índice, número, nota) de cada una que se cambia.
    """
    valores = [int(c) if (c := _cifras(n)) else None for n in numeros]
    cambios: list[tuple[int, str, str]] = []
    for indice, valor in enumerate(valores):
        if valor is None:
            continue
        antes = next(
            (j for j in range(indice - 1, max(-1, indice - 1 - VECINAS_DE_LA_SERIE), -1) if valores[j] is not None),
            None,
        )
        despues = next(
            (j for j in range(indice + 1, min(len(valores), indice + 1 + VECINAS_DE_LA_SERIE)) if valores[j] is not None),
            None,
        )
        if antes is None or despues is None:
            continue
        de_antes, de_despues = valores[antes], valores[despues]
        assert de_antes is not None and de_despues is not None
        if de_despues - de_antes != despues - antes:
            continue
        le_toca = de_antes + (indice - antes)
        if le_toca != valor and numero_parecido(str(valor), str(le_toca)):
            cambios.append(
                (
                    indice,
                    str(le_toca),
                    f"el número de la diligencia se leyó «{valor}» y la serie del libro dice {le_toca} "
                    f"(la {de_antes} antes y la {de_despues} después): revíselo en el papel",
                )
            )
    return cambios


def numeros_repetidos(numeros: Sequence[str | None]) -> list[tuple[int, str]]:
    """Las diligencias cuyo número lleva también otra del libro, con la nota de cuáles (2026-12-14).

    Dos posesiones no comparten número en un mismo libro: una de las dos está
    mal leída, o el libro trae dos series. No se decide cuál: se dice, en las
    dos, y van a Revisión.
    """
    cifras = [_cifras(n) for n in numeros]
    cuantas = Counter(c for c in cifras if c)
    notas = []
    for indice, cifra in enumerate(cifras):
        if cifra and cuantas[cifra] > 1:
            otras = [str(j + 1) for j, otra in enumerate(cifras) if otra == cifra and j != indice]
            notas.append(
                (
                    indice,
                    f"el número {cifra} lo lleva también la diligencia {', '.join(otras)} del libro: "
                    "revíselo en el papel",
                )
            )
    return notas


def _plano(texto: str | None) -> str:
    sin_tildes = unicodedata.normalize("NFD", (texto or "").upper().replace("Ñ", "N")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^A-Z ]", " ", sin_tildes).split())


def _distancia(uno: str, otro: str) -> int:
    """Las letras cambiadas, de más o de menos entre dos palabras (Levenshtein)."""
    previa = list(range(len(otro) + 1))
    for i, a in enumerate(uno, start=1):
        actual = [i]
        for j, b in enumerate(otro, start=1):
            actual.append(min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + (a != b)))
        previa = actual
    return previa[-1]


def misma_persona_mal_leida(uno: str, otro: str, conocidas: Collection[str] = ()) -> bool:
    """Si dos nombres del libro son la misma persona con una palabra mal leída.

    Las mismas palabras en el mismo orden menos una, y ésa a una letra -- dos
    si tiene seis o más --: «ALFEDRO PINZUELA» y «ALFREDO PINZUELA», «ATANO
    QUIRAMA» y «ATILANO QUIRAMA». Nunca con otro número de palabras: «ADALBERTO
    CUESTAS» y «ADALBERTO CUESTAS VILORIA» son lo que dice cada hoja, y el
    nombre va tal cual el papel. Ni con la palabra cambiada corta: «EVARISTO
    PAZ» no es «EVARISTO PAEZ». Ni si las dos palabras son nombres conocidos:
    «RAFAEL MORENO» y «RAFAEL MOLINA» son dos personas.
    """
    a, b = _plano(uno).split(), _plano(otro).split()
    if len(a) != len(b) or len(a) < 2 or a == b:
        return False
    distintas = [(x, y) for x, y in zip(a, b, strict=True) if x != y]
    if len(distintas) != 1:
        return False
    x, y = distintas[0]
    if min(len(x), len(y)) < 4 or (x in conocidas and y in conocidas):
        return False
    return _distancia(x, y) <= (2 if min(len(x), len(y)) >= 6 else 1)


def una_forma_por_persona(
    registros: Sequence[tuple[str | None, str | None, bool]],
    conocidas: Collection[str] = (),
) -> list[tuple[int, str, str]]:
    """Una persona, una sola forma en todo el libro (2026-12-14).

    ``registros``: (persona, cédula, confirmada) de cada diligencia en el orden
    del libro; ``confirmada`` si la miró la IA en su renglón o la dio el
    operador. Se juntan las formas que son la misma persona mal leída
    (``misma_persona_mal_leida``), salvo que sus cédulas, leídas las dos, digan
    personas distintas. De cada grupo queda la forma que más respalda:

    1. la confirmada por quien miró la hoja;
    2. la de más palabras conocidas (la lista hispana y el padrón): «ALFREDO»
       gana a «ALFEDRO»;
    3. entre ésas, la que más hojas del libro leyeron así.

    Las hojas solas no deciden: dos «TELMO CLAVE TORDECILLA» contra un «TELMO OLAVE
    TORDECILLA» no dicen cuál es el apellido. Si ninguna forma gana por 1 o 2, no
    se toca nada: no hay con qué decidir.
    Devuelve (índice, forma, nota) de cada diligencia que cambia.
    """
    formas = [_plano(persona) for persona, _cedula, _confirmada in registros]
    cedulas = [_cifras(cedula) for _persona, cedula, _confirmada in registros]
    raices = list(range(len(registros)))

    def raiz(indice: int) -> int:
        while raices[indice] != indice:
            raices[indice] = raices[raices[indice]]
            indice = raices[indice]
        return indice

    distintas = sorted({forma for forma in formas if forma})
    primera_de = {forma: formas.index(forma) for forma in distintas}
    for i, uno in enumerate(distintas):
        for otro in distintas[i + 1 :]:
            if not misma_persona_mal_leida(uno, otro, conocidas):
                continue
            de_uno = {cedulas[j] for j, f in enumerate(formas) if f == uno and cedulas[j]}
            de_otro = {cedulas[j] for j, f in enumerate(formas) if f == otro and cedulas[j]}
            if de_uno and de_otro and not de_uno & de_otro:
                # Las dos con su cédula y ninguna en común: son dos personas.
                continue
            raices[raiz(primera_de[otro])] = raiz(primera_de[uno])
    grupos: dict[int, set[str]] = {}
    for forma in distintas:
        grupos.setdefault(raiz(primera_de[forma]), set()).add(forma)
    cambios: list[tuple[int, str, str]] = []
    for suyas in grupos.values():
        if len(suyas) < 2:
            continue

        def respaldo(forma: str) -> tuple[int, int, int]:
            hojas = [j for j, f in enumerate(formas) if f == forma]
            confirmadas = sum(1 for j in hojas if registros[j][2])
            return confirmadas, sum(1 for p in forma.split() if p in conocidas), len(hojas)

        ordenadas = sorted(suyas, key=respaldo, reverse=True)
        if respaldo(ordenadas[0])[:2] == respaldo(ordenadas[1])[:2]:
            continue
        ganadora = ordenadas[0]
        otras = " / ".join(f"«{forma}»" for forma in ordenadas[1:])
        for j, forma in enumerate(formas):
            if forma in suyas and forma != ganadora:
                cambios.append(
                    (
                        j,
                        ganadora,
                        f"la misma persona se leyó de varias formas en el libro ({otras} y «{ganadora}»): "
                        f"queda «{ganadora}», la de más respaldo; revíselo en el papel",
                    )
                )
    return sorted(cambios)
