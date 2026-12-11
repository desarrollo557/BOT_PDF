"""Las historias académicas de la Facultad de Medicina: un expediente por estudiante, unido por su nombre.

Lo pidió el operador el 2026-11-03 para «17. FACULTAD DE MEDICINA 3261- 3268 P»:
49 PDF de historias académicas, de 1941 a 2002, en las cajas 00C003261 a
00C003266. La regla de Enfermería (``historia_academica.py``) no sirve aquí:

* **Cada estudiante trae una o varias cartulinas**, y cada cartulina son dos
  páginas: delante la ficha «UNIVERSIDAD DE CARTAGENA - Facultad de Medicina ·
  REGISTRO DE MATRICULA · Nombre del alumno», con foto; detrás el «REGISTRO DE
  ESTUDIOS», con el nombre a máquina al pie. La segunda cartulina trae la ficha
  en blanco o sólo con el nombre. Con «una ficha abre siempre» cada estudiante
  salía partido en dos.
* **El orden del escaneo no es fiable**: las notas de Ferrer Triana van antes
  de su ficha (INTERNADOS ROTATORIO 1978-1984, págs. 3 y 4), y la segunda
  cartulina de Flórez de la Hoz va antes de la primera (págs. 5 a 8).

Lo que dice quién es cada página es **su nombre**, que la ficha escribe con los
nombres primero -- «ALVARO ANIBAL YAMHURE MURILLO» -- y el pie de las notas con
los apellidos primero -- «YAMHURE MURILLO ALVARO ANIBAL» --. El operador lo
señaló así (2026-11-03): «de esta manera podríamos relacionar; usemos la IA
para leer los nombres». La capa de texto no basta: de 98 páginas de internados
sólo dejaba relacionar 5 pares. La IA, leyendo sólo esos dos renglones en
mosaico, los leyó casi todos. Desde el 2026-11-28 el nombre que se entrega va en
el orden de la ficha, «tal cual el papel»; el pie sólo vota la grafía.

Cuando el mismo estudiante vuelve a aparecer más adelante, separado por otro
-- Baleta, Ballestas y otra vez Baleta (UPD 3859613, págs. 1 a 6) --, cada tramo
sale en su PDF y la nota lo dice: el operador prefirió no reordenar el escaneo
(2026-11-03).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from .doble_lectura import Franja
from .historia_academica import Expediente, Ficha, plano
from .nombres import DE_LA_IMAGEN, mas_de_una_persona, una_vez
from .rotulo_de_cedula import tiene_rotulo
from .text_distance import damerau_levenshtein

#: Qué es cada página de una historia de Medicina.
FICHA_DE_MEDICINA = "FICHA DE MEDICINA"
NOTAS_DE_MEDICINA = "NOTAS DE MEDICINA"

#: Los rótulos que sólo trae la ficha de Medicina, de 1941 a 2002. Con dos
#: basta: la capa de texto rompe a veces «Nombre del alumno» («Nombre drl
#: alumno»).
LEYENDAS_DE_LA_FICHA = (
    "NOMBRE DEL ALUMNO",
    "REGISTRO DE MATRICULA",
    "NOMBRE DEL PADRE",
    "NOMBRE DE LA MADRE",
    "COLEGIO DONDE TERMINO",
    "DIRECCION DEL ALUMNO",
    "RETRATO",
    "PADRES O ACUDIENTES",
)
#: El «REGISTRO DE ESTUDIOS» cuando la capa perdió el título: la cabecera de
#: su tabla.
_CABECERA_DE_NOTAS = ("HABILITACION", "REVALIDACION", "CALIFICACION DEFINITIVA", "SUPLETORIO")


def clase_de_pagina(texto: str) -> str | None:
    """Si la página es la ficha, la hoja de notas o ninguna de las dos (una carta, la portada)."""
    p = plano(texto)
    if "REGISTRO DE ESTUDIOS" in p or ("ASIGNATURAS" in p and any(c in p for c in _CABECERA_DE_NOTAS)):
        return NOTAS_DE_MEDICINA
    if "NOMBRE DEL ALUMNO" in p or "REGISTRO DE MATRICULA" in p:
        return FICHA_DE_MEDICINA
    if sum(1 for leyenda in LEYENDAS_DE_LA_FICHA if leyenda in p) >= 2:
        return FICHA_DE_MEDICINA
    return None


#: «REGISTRO DE ESTUDIOS» de una hoja escaneada al revés, tal como lo deja la
#: capa de texto: «soianxsa aa oaxsioaa», «soiaaisa m oaxsioaH» (INTERNADOS
#: ROTATORIO 1978-1984, págs. 30, 59, 65 y 96).
_NOTAS_AL_REVES = re.compile(r"\bSO[IL1]A\w{2,4}\s+\w{1,2}\s+O\w{1,3}SIO\w{1,2}\b")
#: Lo que la ficha imprime al revés en su mitad de arriba -- el «Registro de
#: actividades» --: si se lee derecho y la matrícula no, la ficha está al revés.
_ACTIVIDADES = ("NOMBRE DE LA TESIS", "EXAMENES PREPARATORIOS", "CONDUCTA QUE HA OBSERVADO", "GRADO DE DOCTOR")


def al_reves(texto: str) -> bool:
    """Si la página de Medicina se escaneó cabeza abajo, por lo que dice su capa de texto."""
    p = plano(texto)
    if _NOTAS_AL_REVES.search(p):
        return True
    return (
        "REGISTRO DE ACTIVIDADES" in p
        and clase_de_pagina(texto) is None
        and any(leyenda in p for leyenda in _ACTIVIDADES)
    )


#: Cuántas páginas de Medicina tiene que traer un PDF para ser de Medicina.
MINIMO_DE_PAGINAS = 0.25
#: El margen de la ventana de años del PDF (``ventana_de_anios``): los años van
#: a máquina, y con el de Enfermería, de 2, el «PRIMER AÑO 1989» de Ferrer
#: Triana quedaba fuera de «INTERNADOS ROTATORIO 1978-1984».
MARGEN_DE_MEDICINA = 6


def es_de_medicina(textos: Sequence[str]) -> bool:
    """Si el PDF son historias de Medicina: alguna ficha y una cuarta parte de fichas y notas.

    La ficha de Enfermería dice «Nombre del estudiante» y «Nombre de los
    padres», nunca «Nombre del alumno» ni «Nombre del padre».
    """
    clases = [clase_de_pagina(texto) for texto in textos]
    fichas = clases.count(FICHA_DE_MEDICINA)
    return fichas > 0 and fichas + clases.count(NOTAS_DE_MEDICINA) >= MINIMO_DE_PAGINAS * len(textos)


# -- el renglón del nombre ----------------------------------------------------------

#: Los dos renglones que la IA lee de cada página, diez por página facturada.
#: El de la ficha va justo debajo de «REGISTRO DE MATRICULA»; el del pie, en la
#: última franja de la hoja de notas, con «Matrícula No.» al lado. En las de
#: los 80 y 90 el nombre va un renglón por debajo del rótulo: por eso el del pie
#: es más alto.
FRANJA_DEL_ALUMNO = Franja(
    campo="el nombre de la ficha",
    leyendas=("ALUMNO",),
    rotulo=r"NOMBRE\W+DEL\W+ALUMNO",
    alto=0.03,
    margen=0.015,
)
FRANJA_DEL_PIE = Franja(
    campo="el nombre al pie de las notas",
    leyendas=("NOMBRE", "MATRICULA"),
    # Sin excluir «NOMBRE DE…»: el pie no trae padre ni madre, y «NOMBRE /
    # DEL PORTILLO RONCALLO» quedaba sin rótulo y descuadraba el mosaico.
    rotulo=r"\bNOMBRE\b",
    alto=0.065,
    # Poco por encima del rótulo: más arriba está la última asignatura, que se
    # pegaba al nombre («OROZCO CABEZA JAIRO MEDICINA LEGAL», UPD0077293).
    margen=0.008,
)
#: El renglón de la cédula de la ficha -- «Cédula - Tarjeta No.» de 1941 a 1965,
#: «C. de C. No.» después --, para el último intento de leerla: ampliado y por
#: la IA, cuando ni la capa, ni la ficha leída entera, ni Tesseract la dieron.
#: Con margen por arriba: a veces va escrita encima del renglón («39' 693.597»).
FRANJA_DE_LA_CEDULA = Franja(
    campo="la cédula de la ficha",
    leyendas=("CEDULA", "C. DE C", "TARJETA"),
    rotulo=r"C[EÉ]DULA|\bC\.?\s?(?:DE|de)\s?C\b",
    alto=0.035,
    margen=0.022,
)
#: Desde qué altura se busca cada rótulo: la mitad de arriba de la ficha es el
#: «Registro de actividades», impreso al revés, y el pie va abajo del todo.
DESDE_LA_ALTURA = {FRANJA_DEL_ALUMNO.campo: 0.35, FRANJA_DEL_PIE.campo: 0.75, FRANJA_DE_LA_CEDULA.campo: 0.5}

_ROTULO_DEL_NOMBRE = re.compile(r"\bNOMBRE\b(?:\W+DEL\W+ALUMNO)?(?!\W+DE(?:L\W+PADRE|\W+LA\W+MADRE))")
#: Lo que acompaña al nombre en su renglón y no es nombre. «DE» y «DEL» no:
#: tras el rótulo son del apellido, «DEL PORTILLO RONCALLO LUIS ADOLFO».
_NO_SON_NOMBRE = frozenset({
    "NOMBRE", "ALUMNO", "MATRICULA", "NO", "N", "CODIGO", "COD", "REGISTRO", "PROFESION",
}) | DE_LA_IMAGEN
_CONECTORES = frozenset({"DE", "DEL", "LA", "LAS", "LOS", "Y", "SAN", "SANTA"})
#: Las asignaturas que van justo encima del pie y se pegan al nombre en el
#: mismo renglón: el nombre acaba antes de ellas.
_DE_ASIGNATURA = frozenset({
    "MEDICINA", "ETICA", "MEDICA", "LEGAL", "CIRUGIA", "PEDIATRIA", "INTERNA", "SALUD", "CLINICA",
    "DEONTOLOGIA", "UROLOGICA", "OBSTETRICIA", "HIGIENE", "RADIOLOGIA", "PATOLOGIA", "TERAPEUTICA",
    "PSIQUIATRIA", "ORTOPEDIA", "GINECOLOGIA", "EPIDEMIOLOGIA", "DERMATOLOGIA", "OFTALMOLOGIA",
})


def _plenas(palabras: Sequence[str]) -> list[str]:
    return [p for p in palabras if len(p) >= 3 and re.search(r"[AEIOUY]", p) and p not in _CONECTORES]


def _solo_el_nombre(renglon: str) -> str | None:
    """Las palabras del renglón sin rótulos ni cifras, si son por lo menos dos con vocales."""
    palabras = [p for p in re.findall(r"[A-Z]+", renglon) if p not in _NO_SON_NOMBRE]
    if len(palabras) > 2 and palabras[0] in ("DEL", "DE") and _a_medias(palabras[1], "ALUMNO"):
        # El rótulo mal leído que se cuela delante: «DEL ALMO RAJMUN
        # VILLALOBOS» por «del alumno RAMON VILLALOBOS» (Tesseract, UPD
        # 3859597, pág. 60).
        palabras = palabras[2:]
    if corte := next((i for i, p in enumerate(palabras) if p in _DE_ASIGNATURA), None):
        palabras = palabras[:corte]
    while palabras and palabras[-1] in _CONECTORES:
        palabras.pop()
    return " ".join(palabras) if len(_plenas(palabras)) >= 2 else None


def nombre_del_renglon(texto: str) -> str | None:
    """El nombre que dice el renglón leído: lo que sigue a «Nombre del alumno» o a «Nombre».

    Si el rótulo va solo, el nombre está en uno de los renglones de abajo: en
    las hojas de notas de los 80 va debajo, y la IA devuelve a veces «Matrícula
    No.» en medio. Lo que trae otro rótulo de la ficha -- «Nombre del padre» --
    no es el nombre del estudiante.

    Si el trozo trae además el nombre completo de **otra** persona, no se sabe
    cuál es el suyo y no se da ninguno: el proveedor devuelve a veces los
    nombres de un mosaico juntos, lejos de sus rótulos, y un nombre dado a la
    página de al lado une a dos estudiantes.
    """
    renglones = [plano(renglon) for renglon in (texto or "").splitlines() if renglon.strip()]
    for numero, renglon in enumerate(renglones):
        if not (hallado := _ROTULO_DEL_NOMBRE.search(renglon)):
            continue
        for candidato in [renglon[hallado.end():], *renglones[numero + 1 : numero + 4]]:
            if re.search(r"NOMBRE\W+DE(?:L\W+PADRE|\W+LA\W+MADRE)|PROFESION", candidato):
                break
            if nombre := _solo_el_nombre(candidato):
                # Una persona, una vez: el nombre repetido se dice una vez; el
                # alumno con su padre y el oficio no se parte a ojo (2026-12-09).
                nombre = una_vez(nombre)
                if mas_de_una_persona(nombre) or _otro_nombre_completo(renglones, nombre):
                    return None
                return nombre
        return None
    return None


def _otro_nombre_completo(renglones: Sequence[str], nombre: str) -> bool:
    """Si algún renglón trae el nombre completo -- tres palabras o más -- de alguien que no es ``nombre``.

    Tres palabras: el del padre, que a veces se cuela en la franja de la ficha
    («Alejandro Elijardo»), lleva dos.
    """
    for renglon in renglones:
        if re.search(r"NOMBRE\W+DE(?:L\W+PADRE|\W+LA\W+MADRE)|PROFESION", renglon):
            continue
        otro = _solo_el_nombre(_ROTULO_DEL_NOMBRE.sub(" ", renglon))
        if otro and len(_plenas(otro.split())) >= 3 and mismo_estudiante(nombre, otro) is False:
            return True
    return False


# -- la cédula de la ficha -----------------------------------------------------------

#: El número de una cédula como se escribe en la ficha: «877851», «8'748.124».
#: Detrás de «Cédula - Tarjeta No.» (de 1941 a 1965) o de «C. de C. No.» (de los
#: 70 en adelante), que comprueba ``tiene_rotulo``. El guion también separa los
#: miles: «7'374-983» (GALVAN CARRASCAL MIGUEL ANGEL).
_NUMERO = r"(?<![\d.,'’])(\d{1,4}(?:\s?[.,'’\-]\s?\d{3}|\s\d{3}){1,2}|\d{5,10})(?![\d\-])"
#: La cédula escrita a máquina en su casilla pero encima del renglón «C. de C.
#: No.» -- «73'105.869 C/gena» sobre él (HERRERA RODRIGUEZ DANILO), «689.282»
#: (JIMENEZ LAGARES ARMANDO ANTONIO) --: en el texto queda justo antes del
#: rótulo, sin otro número en medio. Salían sin cédula (el operador, en el
#: servidor, 2026-11-03).
_ENCIMA_DEL_ROTULO = re.compile(_NUMERO + r"[^\d]{0,30}?\bC\.?\s?DE\s?C\.?\s*N[O0]?\b")
_CIFRAS_ENCIMA = range(6, 9)
#: De cinco cifras también: las cédulas de los 40 y 50 -- «Cédula - Tarjeta No.
#: 77975» (Castillo), «79921» (Carrasquilla), UPD 3859597 -- salían sin cédula
#: aun leídas por la IA.
_CIFRAS_TRAS_EL_ROTULO = range(5, 9)
#: Si la ficha no trae cédula, el número de la libreta militar identifica al
#: estudiante (el operador, 2026-11-03: «lo que importa es que el bot logre
#: identificar la cédula o la tarjeta de identidad o la libreta militar»). Sólo
#: aquí y después de la cédula: en un acta de grado la libreta va junto a la
#: cédula y no la reemplaza.
_TRAS_LA_LIBRETA = re.compile(r"\bMILITAR[\s.:\-|]*(?:N\.?[O0°º]?|#)?[\s.:\-°º|]*" + _NUMERO)


def cedula_de_la_ficha(texto: str) -> str | None:
    """La cédula que escribe la ficha de Medicina, sin puntos; ``None`` si no la trae o no parece una.

    **Con su rótulo justo a la izquierda** -- «Cédula - Tarjeta No.», «C. de
    C. No.», «C.C.», «T.I.» (``rotulo_de_cedula``) --, como dictó el operador
    el 2026-11-03; o **en su casilla, escrita encima del renglón «C. de C.
    No.»**, que en el texto queda justo antes del rótulo («73'105.869 C/gena /
    C. de C. No.»): de 6 a 8 cifras y sin otro número en medio. Detrás del
    rótulo, de 5 a 8 cifras (las de los 40 y 50 tienen cinco), o 10 si
    empieza por 1; con puntos, apóstrofos, guiones o espacios de miles
    («3082 912», «7'374-983»), y con la barra de la tabla en que la IA
    devuelve la ficha. Si no trae cédula, el número de la libreta militar.
    La tarjeta de identidad la lee ``leer_ficha``.
    """
    p = plano(texto)
    for hallado in re.finditer(_NUMERO, p):
        if not tiene_rotulo(p[: hallado.start()]):
            continue
        cifras = re.sub(r"\D", "", hallado.group(1))
        if len(cifras) in _CIFRAS_TRAS_EL_ROTULO or (len(cifras) == 10 and cifras.startswith("1")):
            return cifras
    if hallado := _ENCIMA_DEL_ROTULO.search(p):
        cifras = re.sub(r"\D", "", hallado.group(1))
        if len(cifras) in _CIFRAS_ENCIMA or (len(cifras) == 10 and cifras.startswith("1")):
            return cifras
    if hallado := _TRAS_LA_LIBRETA.search(p):
        cifras = re.sub(r"\D", "", hallado.group(1))
        if 5 <= len(cifras) <= 10:
            return cifras
    return None


def cedula_del_expediente(textos: Sequence[str]) -> str | None:
    """La cédula del estudiante, buscada en todas las páginas de su expediente.

    El operador (2026-11-03): «siempre que un documento tenga cédula y nombre
    de una persona, y después de haber buscado la cédula la encuentres, va en
    el nombre». Primero en cada ficha -- «Cédula - Tarjeta No. 4312325», la de
    RAMON VILLALOBOS LOPEZ (UPD 3859597, pág. 58), salía sin ella --, y si no,
    la que traiga cualquier otra hoja con su rótulo («C.C. 45.474.260»). Sin
    rótulo no: un número suelto puede ser un folio o un teléfono.
    """
    from .historia_academica import leer_ficha

    for texto in textos:
        if cedula := cedula_de_la_ficha(texto):
            return cedula
    for texto in textos:
        if cedula := leer_ficha(texto).cedula:
            return cedula
    return None


# -- el mismo estudiante -------------------------------------------------------------

#: Cuánto se tienen que parecer dos palabras para ser la misma mal leída:
#: «PAYARES» y «PALLARES» (el papel de Cantillo escribe las dos), «CASTILLC» y
#: «CASTILLO».
PARECIDO_DE_PALABRA = 0.75
#: Una palabra que no llega a eso pero se le acerca cuenta media: «VELESEUZ»
#: por VELASQUEZ (UPD 3859597, pág. 66). La de un hermano no: «LUIS» y
#: «ARMANDO» no se parecen en nada.
PARECIDO_A_MEDIAS = 0.6
#: Qué parte de las palabras del nombre más corto tiene que estar en el otro.
#: Tres de tres, o tres de cuatro: dos hermanos «CASTILLO CASTILLO» comparten
#: dos palabras y no son la misma persona.
PARTE_COMUN = 0.75


#: Cuántos nombres partidos y cuántas parejas de palabras comparadas se
#: recuerdan (2026-11-28). El revisor de nombres busca a cada graduado de un
#: libro colectivo entre las personas parecidas del padrón, y compara MARIA con
#: MARIA o GARCIA con GARCIA cientos de veces por graduado: cada nombre se parte
#: y cada pareja se compara una vez. Sólo las parejas que la cota del largo no
#: descarta, que son las caras. Medido con 2281 graduados contra un padrón de
#: 3700 personas: de 690 s a ~70 s, con el mismo resultado. Unos megabytes.
NOMBRES_EN_MEMORIA = 1 << 14
PAREJAS_EN_MEMORIA = 1 << 16


@lru_cache(maxsize=NOMBRES_EN_MEMORIA)
def _palabras(nombre: str) -> tuple[str, ...]:
    return tuple(p for p in re.findall(r"[A-Z]+", plano(nombre)) if len(p) >= 3 and p not in _CONECTORES)


@lru_cache(maxsize=PAREJAS_EN_MEMORIA)
def _parecido(una: str, otra: str) -> float:
    return SequenceMatcher(None, una, otra).ratio()


@lru_cache(maxsize=PAREJAS_EN_MEMORIA)
def _distancia(una: str, otra: str) -> int:
    return damerau_levenshtein(una, otra)


def _parecidas(una: str, otra: str) -> bool:
    """Iguales, o con ``PARECIDO_DE_PALABRA`` de ``difflib``.

    Antes de comparar letra a letra, el largo (2026-11-28): el parecido nunca
    pasa de ``2·menor/(los dos largos)``, así que dos palabras de largos muy
    distintos no pueden parecerse. El mismo resultado, sin comparar.
    """
    if una == otra:
        return True
    if 2.0 * min(len(una), len(otra)) / (len(una) + len(otra)) < PARECIDO_DE_PALABRA:
        return False
    return _parecido(una, otra) >= PARECIDO_DE_PALABRA


def _a_medias(una: str, otra: str) -> bool:
    """Por la distancia de edición: «VELESEUZ» y «VELASQUEZ» son tres cambios en nueve letras.

    La distancia nunca es menor que la diferencia de largos: si ya con ella no
    llegan, no se calcula (2026-11-28). El mismo resultado.
    """
    mas_largo = max(len(una), len(otra))
    if 1 - abs(len(una) - len(otra)) / mas_largo < PARECIDO_A_MEDIAS:
        return False
    return 1 - _distancia(una, otra) / mas_largo >= PARECIDO_A_MEDIAS


def mismo_estudiante(uno: str | None, otro: str | None) -> bool | None:
    """Si dos nombres son del mismo estudiante, en cualquier orden; ``None`` si alguno no se leyó.

    «ALVARO ANIBAL YAMHURE MURILLO» (la ficha) y «YAMHURE MURILLO ALVARO
    ANIBAL» (el pie de sus notas) son el mismo. Cada palabra del más corto
    busca su pareja en el otro, una sola vez: una palabra, o dos seguidas que
    la IA leyó pegadas («FELIXMARTIN», UPD0077293, pág. 49).
    """
    if not uno or not otro:
        return None
    unas, otras = _palabras(uno), _palabras(otro)
    if len(unas) < 2 or len(otras) < 2:
        return None
    if len(unas) > len(otras):
        unas, otras = otras, unas
    libres: list[str | None] = list(otras)
    comunes = 0
    sueltas = []
    for palabra in unas:
        if (sola := next((i for i, otra in enumerate(libres) if otra and _parecidas(palabra, otra)), None)) is not None:
            libres[sola] = None
            comunes += 1
            continue
        for i in range(len(libres) - 1):
            if libres[i] and libres[i + 1] and _parecidas(palabra, libres[i] + libres[i + 1]):
                libres[i] = libres[i + 1] = None
                comunes += 1
                break
        else:
            sueltas.append(palabra)
    medias = sum(0.5 for palabra in sueltas if any(otra and _a_medias(palabra, otra) for otra in libres))
    return comunes >= 2 and comunes + medias >= PARTE_COMUN * len(unas)


#: Lo que tiene que tener la palabra más larga de los apellidos para buscar por
#: ellos: un apellido corto («GIL», «RUA») lo comparte media Universidad.
LETRAS_DEL_APELLIDO_QUE_BUSCA = 5


def comparte_los_apellidos(leido: str | None, otro: str | None) -> bool:
    """Si ``otro`` trae todas las palabras de ``leido`` salvo la primera -- sus apellidos --, aunque estén mal leídas.

    Para cuando el nombre de pila se leyó tan mal que ya no se le parece a
    nada: la cursiva de 1924 «Ma-/teo J. de la Barrionuevo», partida por el
    renglón, el OCR la lee «ISFATEZ J DE LA BARRIONEVO», y el mismo alumno,
    en sus otros preparatorios del libro, «MATEO J DE LA BARRIONUEVO»
    (UPD3859683 hoja 228, 2026-12-04; los nombres, inventados).
    ``mismo_estudiante`` pide dos palabras: aquí sólo queda el apellido.

    No dice que sean la misma persona -- el libro puede traer a otro De la
    Barrionuevo --: sólo quién se le puede enseñar a la IA que mira la hoja.
    """
    if not leido or not otro:
        return False
    apellidos = _palabras(leido)[1:]
    if not apellidos or max(len(palabra) for palabra in apellidos) < LETRAS_DEL_APELLIDO_QUE_BUSCA:
        return False
    suyas = _palabras(otro)
    if len(suyas) < 2:
        return False
    # Sus apellidos contra los apellidos del otro, nunca contra su nombre de
    # pila: un apellido mal leído que se parece al nombre de pila de otro
    # alumno del padrón («JAMES» a «JAIME») no es un apellido compartido, y el
    # bot le ponía a un acta el nombre de otra persona (UPD3859688, 2026-12-11;
    # nombres de ejemplo inventados).
    libres: list[str | None] = list(suyas[1:])
    for palabra in apellidos:
        pareja = next((i for i, otra in enumerate(libres) if otra and _parecidas(palabra, otra)), None)
        if pareja is None:
            return False
        libres[pareja] = None
    return True


# -- el nombre correcto --------------------------------------------------------------
#
# El operador (2026-11-03): «si el nombre está mal escrito, que la IA tenga la
# habilidad de colocarle una aproximación correcta y muy cercana». Tres pasos,
# del más seguro al más libre, y la fila dice siempre qué se leyó:
#
# 1. Las lecturas del mismo estudiante votan cada palabra: la ficha y el pie de
#    cada hoja de notas lo escriben dos a cuatro veces («LEIDY» en la ficha,
#    «LEYDY» al pie). En un empate desempata la lista de nombres conocidos.
# 2. Si queda una palabra que nada confirma, se vuelve a mirar el renglón del
#    PDF con zoom, y esa lectura vota también (``historias (worker)``).
# 3. Lo que siga sin confirmar lo corrige la IA: sólo esas palabras, y sólo a
#    una muy cercana a la leída. Una aproximación, nunca otro nombre.
#
# Lo que el papel confirma no se toca, y la lista nunca corrige por su cuenta:
# en INTERNADOS ROTATORIO 1978-1984, pág. 63, el renglón dice «BARCENAS
# CIFUENTES ARGELINA», y la lista lo volvía FUENTES ANGELINA (2026-11-03).


@dataclass(frozen=True, slots=True)
class NombreVotado:
    """El nombre que queda, lo que se leyó, y las palabras que nada confirma."""

    nombre: str | None
    #: La lectura de la que se partió, tal cual: la que va en la nota si cambia.
    leido: str | None
    #: Las palabras que ni otra lectura ni la lista confirman: las que la IA puede corregir.
    sin_confirmar: tuple[str, ...] = ()

    @property
    def corregido(self) -> bool:
        return bool(self.nombre and self.leido and self.nombre != self.leido)


def nombre_por_consenso(lecturas: Sequence[str | None], conocidas: Collection[str] = ()) -> NombreVotado:
    """El nombre que dicen las lecturas del mismo estudiante, palabra por palabra.

    Se parte de la primera -- en Medicina el pie de las notas, a máquina -- y
    cada palabra suya se vota con su pareja en las demás lecturas, en
    cualquier orden. El voto elige la grafía; el orden del nombre que se
    entrega lo pone después el campo del nombre de la ficha (``tal_cual_el_papel``
    de ``revision_de_nombres``, 2026-11-28). Gana la grafía con más lecturas; en un empate, la de la
    lista de nombres conocidos y si no, la de la primera. Una palabra que no
    confirma ni otra lectura ni la lista queda como se leyó y en
    ``sin_confirmar``: la lista no corrige por su cuenta («CIFUENTES
    ARGELINA» no es FUENTES ANGELINA). Una palabra que otra lectura parte en
    dos -- «FELIXMARTIN» y «FELIX MARTIN» -- se parte.
    """
    leidas = [lectura.split() for lectura in lecturas if lectura and lectura.split()]
    if not leidas:
        return NombreVotado(None, None)
    base, otras = leidas[0], leidas[1:]
    votado: list[str] = []
    sin_confirmar: list[str] = []
    for palabra in base:
        if palabra in _CONECTORES or len(palabra) < 3:
            votado.append(palabra)
            continue
        partida = next(
            (otra[i : i + 2] for otra in otras for i in range(len(otra) - 1)
             if otra[i] + otra[i + 1] == palabra),
            None,
        )
        if partida:
            votado.extend(partida)
            continue
        votos = Counter({palabra: 1})
        for otra in otras:
            pareja = max(
                (p for p in otra if p not in _CONECTORES),
                key=lambda p: SequenceMatcher(None, palabra, p).ratio(),
                default=None,
            )
            if pareja and (_parecidas(palabra, pareja) or _a_medias(palabra, pareja)):
                votos[pareja] += 1
        ganadora = max(votos, key=lambda p: (votos[p], p in conocidas, p == palabra))
        # Un empate que la lista no decide tampoco confirma nada: «NIMMEER» al
        # pie y «NIMMLER» en la ficha, dos y dos (internados, págs. 1 y 2).
        empatadas = [p for p in votos if votos[p] == votos[ganadora]]
        empate = len(empatadas) > 1 and sum(1 for p in empatadas if p in conocidas) != 1
        # Tampoco el que la lista no puede decidir porque las dos están en ella:
        # «OLEA» en la página y OLGA en el renglón, las dos nombres reales
        # (ALVAREZ LONDOÑO, UPD3859718, pág. 3, 2026-11-17). Se vuelve a mirar.
        if empate or (votos[ganadora] < 2 and ganadora not in conocidas):
            sin_confirmar.append(ganadora)
        votado.append(ganadora)
    return NombreVotado(" ".join(votado), " ".join(base), tuple(sin_confirmar))


#: Lo que se le pide a la IA cuando, después de votar, al nombre le quedan
#: palabras que nada confirma.
INSTRUCCIONES_PARA_CORREGIR_EL_NOMBRE = (
    "Eres archivista de la Universidad de Cartagena (Colombia). Recibes una o varias lecturas OCR del "
    "nombre de UNA misma persona, tomadas de distintas hojas de su expediente. El OCR confunde letras "
    "(O/Q/D, I/L/1, E/F, M/N, RN/M, U/V, C/G, S/5), pega o parte palabras, y el orden puede variar "
    "(nombres primero o apellidos primero).\n\n"
    "Devuelve solo el nombre completo correcto más probable, en mayúsculas y sin tildes, con los "
    "apellidos primero y luego los nombres. Por ejemplo, de «VELESEUZ CANO RAFAEL» devuelve "
    "VELASQUEZ CANO RAFAEL.\n"
    "- Corrige solo los errores de lectura: cada palabra tiene que ser la forma correcta, de un nombre o "
    "apellido real, de una palabra leída, y parecerse mucho a ella.\n"
    "- Si varias lecturas dicen la misma palabra de dos maneras, elige la que es un nombre o apellido real.\n"
    "- No cambies un nombre o apellido por otro distinto, no agregues ni quites palabras, no inventes.\n"
    "- Si una palabra ya es un nombre o apellido real, déjala como está.\n"
    "- Si no puedes corregir con seguridad, devuelve la primera lectura tal cual."
)

#: Cuánto puede alejarse una palabra corregida por la IA de una leída: dos de
#: cada cinco letras, y al menos una. «VELESEUZ» → VELASQUEZ son tres de ocho;
#: «SIPOZ» → LOPEZ, tres de cinco, ya no es lo que dice el renglón (el
#: operador, 2026-11-03: «lo más parecido a lo que se pueda leer en el
#: renglón»). Para eso está la relectura del renglón con zoom.
DISTANCIA_DE_LA_IA = 0.4


def aproximacion_de_la_ia(respuesta: str, lecturas: Sequence[str | None]) -> str | None:
    """El nombre corregido por la IA, si es una aproximación de lo leído; ``None`` si no.

    Cada palabra de la respuesta tiene que estar cerca de una palabra leída
    -- a ``DISTANCIA_DE_LA_IA`` de sus letras --; alguna lectura tiene que
    tener cada palabra suya en la respuesta, y la respuesta no puede traer más
    palabras que la lectura más larga. Así la IA arregla «VELESEUZ» y «KARL»
    o elige entre dos lecturas del renglón, pero no cambia a la persona.
    """
    palabras = [p for p in re.findall(r"[A-Z]+", plano(respuesta)) if p != "NINGUNO"]
    por_lectura = [[p for p in lectura.split() if p not in _CONECTORES] for lectura in lecturas if lectura]
    leidas = [p for lectura in lecturas if lectura for p in lectura.split()]
    if not palabras or not leidas:
        return None
    if len([p for p in palabras if p not in _CONECTORES]) > max(len(lectura) for lectura in por_lectura):
        return None

    def cerca(una: str, otra: str) -> bool:
        return damerau_levenshtein(una, otra) <= max(1, round(DISTANCIA_DE_LA_IA * len(otra)))

    if not all(p in _CONECTORES or any(cerca(p, leida) for leida in leidas) for p in palabras):
        return None
    if not any(all(any(cerca(p, leida) for p in palabras) for leida in lectura) for lectura in por_lectura):
        return None
    return " ".join(palabras)


def _corrige_a(corregida: str, leida: str) -> bool:
    """Si ``corregida`` es la misma palabra que ``leida`` bien escrita: cerca, y con una letra de más o de menos como mucho.

    Quitar o poner dos letras ya es otra palabra: «CIFUENTES» no es FUENTES.
    """
    return abs(len(corregida) - len(leida)) <= 1 and damerau_levenshtein(corregida, leida) <= max(
        1, round(DISTANCIA_DE_LA_IA * len(leida))
    )


def corregir_con_la_ia(votado: NombreVotado, respuesta: str, lecturas: Sequence[str | None]) -> str | None:
    """El nombre votado con las palabras sin confirmar cambiadas por las de la IA; ``None`` si no cambia nada.

    Sólo esas palabras: lo que el papel confirma no lo toca la IA (el renglón
    de la pág. 54 de internados dice LEIDY; el de la 63, CIFUENTES ARGELINA).
    Y sólo si la respuesta entera es una aproximación de lo leído
    (``aproximacion_de_la_ia``) y cada palabra cambiada corrige a la suya
    (``_corrige_a``).
    """
    if not votado.nombre or not votado.sin_confirmar or not aproximacion_de_la_ia(respuesta, lecturas):
        return None
    libres = [p for p in re.findall(r"[A-Z]+", plano(respuesta)) if p not in _CONECTORES]
    resultado = []
    for palabra in votado.nombre.split():
        if palabra in votado.sin_confirmar and libres:
            mejor = min(libres, key=lambda propuesta: damerau_levenshtein(propuesta, palabra))
            if mejor != palabra and _corrige_a(mejor, palabra):
                resultado.append(mejor)
                libres.remove(mejor)
                continue
        resultado.append(palabra)
    corregido = " ".join(resultado)
    return corregido if corregido != votado.nombre else None


# -- la IA mira el renglón -------------------------------------------------------
#
# El operador (2026-11-17, Enfermería): «que esté la IA para saber aproximar el
# nombre y acertar con el nombre comparando». Las lecturas del OCR se equivocan
# juntas -- IANACHO en la página y en el renglón ampliado, CORTEZ en las dos --
# porque son el mismo lector sobre la misma letra, y compararlas en texto no lo
# arregla: la IA de texto contestó «TORREGROZA LEONOR» a CAMPO TERNEGROZA ETDRIA
# LEONOR. Mirando la imagen del renglón con las lecturas al lado, el modelo de
# visión leyó CAMPO TORREGROZA ETILVIA LEONOR, que es lo que dice el papel.

#: Lo que se le pide a la IA que mira el renglón: la imagen con el renglón del
#: nombre de la ficha y, debajo, donde se repite; y las lecturas del OCR.
INSTRUCCIONES_PARA_MIRAR_EL_NOMBRE = (
    "Eres archivista de la Universidad de Cartagena (Colombia). La imagen trae el nombre de UNA estudiante, "
    "escrito a mano o a máquina: arriba, el renglón «Nombre del estudiante» de su ficha; debajo, si las hay, "
    "otras partes de su expediente donde se repite (Observaciones de la ficha, el pie de su hoja de notas). "
    "También recibes lo que un OCR leyó de esos renglones; el OCR confunde letras.\n\n"
    "Mira la imagen, compárala con las lecturas y devuelve el nombre completo tal como está escrito, en "
    "mayúsculas y sin tildes, con los apellidos primero y luego los nombres.\n"
    "- Cada palabra tiene que ser la que se ve escrita: usa las lecturas para entender la letra y corrige las "
    "letras que el OCR leyó mal.\n"
    "- No cambies un nombre o apellido por otro distinto ni por uno más común, no agregues palabras que no "
    "estén escritas y no quites las que sí.\n"
    "- Devuelve solo el nombre, en una línea."
)


def nombre_mirado(nombre: str | None, respuesta: str, lecturas: Sequence[str | None]) -> str | None:
    """El nombre con lo que la IA vio en el renglón; ``None`` si no cambia nada o no es de fiar.

    * Toda palabra de la respuesta tiene que estar cerca de una leída
      (``DISTANCIA_DE_LA_IA``): la IA corrige letras, no pone a otra persona.
    * Cada palabra del nombre se cambia por la de la respuesta que es esa
      misma bien escrita (``_corrige_a``), de ella o de una lectura suya:
      ETDRIA por ETILVIA, que es ETILIA con una letra más.
    * Las palabras que el nombre no traía y la respuesta pone al final se
      añaden: el nombre que la página dejó sin CONCEPCION, sin SOFIA. Las del
      medio no («CASTILLO DE BLANCO» es el apellido de casada, no otro nombre).
    """
    propuestas = [p for p in re.findall(r"[A-Z]+", plano(respuesta)) if len(p) > 1 and p != "NINGUNO"]
    leidas = [p for lectura in lecturas if lectura for p in lectura.split()]
    if not nombre or not propuestas or not leidas:
        return None

    def cerca(una: str, otra: str) -> bool:
        return damerau_levenshtein(una, otra) <= max(1, round(DISTANCIA_DE_LA_IA * len(otra)))

    if not all(p in _CONECTORES or any(cerca(p, leida) for leida in leidas) for p in propuestas):
        return None
    if len([p for p in propuestas if p not in _CONECTORES]) > max(
        len([p for p in lectura.split() if p not in _CONECTORES]) for lectura in lecturas if lectura
    ):
        return None
    usadas: set[int] = set()
    resultado: list[str] = []
    #: Por cada palabra del nombre, el índice de la respuesta con que casó (``None`` si ninguno).
    pareja: list[int | None] = []
    for palabra in nombre.split():
        # Las grafías de esta palabra en las lecturas: ella y las que se le parecen.
        suyas = {palabra, *(leida for leida in leidas if _parecidas(palabra, leida) or _a_medias(palabra, leida))}
        opciones = [
            (damerau_levenshtein(propuesta, palabra), i)
            for i, propuesta in enumerate(propuestas)
            if i not in usadas and any(propuesta == suya or _corrige_a(propuesta, suya) for suya in suyas)
        ]
        if opciones:
            _, elegida = min(opciones)
            usadas.add(elegida)
            resultado.append(propuestas[elegida])
            pareja.append(elegida)
        else:
            resultado.append(palabra)
            pareja.append(None)
    if len(usadas) < 2:
        # Ni dos palabras del nombre en la respuesta: es otra persona.
        return None
    # La IA también elige entre las lecturas: la palabra que el nombre no casó
    # se cambia por la de la respuesta que ocupa su hueco -- entre las que sí
    # casaron --, si es la única y otra lectura la trae tal cual. Una hoja de
    # la nómina de 1975 se leyó «CASTELLAR AGUA» y la otra «CASTELLAR MEZA
    # TULIO»: la IA, mirando la cabecera, dijo MEZA (2026-11-17).
    exactas = set(leidas)
    for indice, elegida in enumerate(pareja):
        if elegida is not None:
            continue
        antes = max((j for j in pareja[:indice] if j is not None), default=-1)
        despues = min((j for j in pareja[indice + 1 :] if j is not None), default=len(propuestas))
        hueco = [j for j in range(antes + 1, despues) if j not in usadas]
        if len(hueco) == 1 and propuestas[hueco[0]] in exactas and propuestas[hueco[0]] not in _CONECTORES:
            resultado[indice] = propuestas[hueco[0]]
            usadas.add(hueco[0])
    sobrantes = [i for i in range(len(propuestas)) if i not in usadas]
    if sobrantes and min(sobrantes) > max(usadas):
        al_final = [propuestas[i] for i in sobrantes]
        while al_final and al_final[-1] in _CONECTORES:
            al_final.pop()
        resultado.extend(al_final)
    mirado = " ".join(resultado)
    return mirado if mirado != nombre else None


# -- las hojas sueltas ---------------------------------------------------------------
#
# Las cajas 00C003267 y 00C003268 no son historias: son legajos de hojas sueltas,
# una por estudiante -- la matrícula de cada uno, su certificado, su recibo de
# caja --, detrás de una portada escrita a mano. El operador pidió un PDF por
# hoja (2026-10-30), y que el asunto del FUID diga qué hoja es (2026-11-03):
# «ALVAREZ OROZCO HAROLD ANTONIO - CERTIFICADO DE MATRICULA».

CERTIFICADO_DE_MATRICULA = "CERTIFICADO DE MATRICULA"
CERTIFICADO_DE_NOTAS = "CERTIFICADO DE NOTAS"
MATRICULA_ACADEMICA = "MATRICULA ACADEMICA"
RECIBO_DE_CAJA = "RECIBO DE CAJA"

#: «Admisiones Registro y Control Académico», el membrete de la matrícula,
#: como lo deja la capa: «Registro 7 Control», «Contool», «Contsol».
_MEMBRETE_DE_MATRICULA = re.compile(r"REGISTRO\s*[Y7]?\s*CON\w{2,4}\s*AC\w*D")
_MATRICULA = re.compile(r"\bMA\W?\w?\W?R\W?I\W?C\W?U\W?[LR]\W?A\W+ACA\W?D\w*M\W?I\W?C\W?A")


def tipo_de_hoja(texto: str) -> str | None:
    """Qué hoja suelta es la página, o ``None`` si no es ninguna (la portada, una carta)."""
    p = plano(texto)
    if re.search(r"CERTIFICADO DE [NW]OTAS", p):
        return CERTIFICADO_DE_NOTAS
    if "CERTIFICADO DE MATRICULA" in p:
        return CERTIFICADO_DE_MATRICULA
    if "RECIBO DE CAJA" in p or ("LA SUMA DE" in p and "POR CONCEPTO DE" in p):
        return RECIBO_DE_CAJA
    if _MATRICULA.search(p) or _MEMBRETE_DE_MATRICULA.search(p):
        return MATRICULA_ACADEMICA
    return None


#: Cuántas páginas tienen que ser hojas sueltas para que el PDF sea un legajo de ellas.
MINIMO_DE_HOJAS = 0.5


def es_de_hojas_sueltas(textos: Sequence[str]) -> bool:
    """Si el PDF es un legajo de matrículas, certificados o recibos: la mitad de sus páginas lo son."""
    return bool(textos) and sum(1 for texto in textos if tipo_de_hoja(texto)) >= MINIMO_DE_HOJAS * len(textos)


def hojas_sueltas(tipos: Sequence[str | None]) -> list[Expediente]:
    """Un expediente por hoja: cada hoja con tipo abre el suyo, y lo demás sigue al anterior.

    Lo que no es una hoja -- una carta o la certificación de otra universidad
    archivada con la matrícula -- va con la hoja de antes. Lo de antes de la
    primera, la portada, no es de nadie.
    """
    resultado: list[Expediente] = []
    for numero, tipo in enumerate(tipos, start=1):
        if tipo is not None:
            resultado.append(Expediente(paginas=[numero], ficha=Ficha(), plantilla=tipo, pagina_de_la_ficha=numero))
        elif resultado:
            resultado[-1].paginas.append(numero)
        else:
            resultado.append(Expediente(paginas=[numero], ficha=None))
    return resultado


@dataclass(frozen=True, slots=True)
class Hoja:
    """Lo que dice una hoja suelta. Lo que no se leyó, ``None``."""

    nombre: str | None = None
    codigo: str | None = None
    #: La fecha de la hoja, día, mes y año, si la trae entera.
    fecha: tuple[int, int, int] | None = None
    #: El año, si sólo se sabe el año: el del período «1o-91».
    anio: int | None = None


#: El código del estudiante: «51-8810043», «519210037».
_CODIGO_DE_HOJA = re.compile(r"(?<![\d\-])(5\d\s?[-.]\s?\d{7,8}|5\d{8,9})(?![\d\-])")
#: «APELLIDOS: ARRIETA VALENCIA | NOMBRES: LEONARDO ANTONIO».
#: Con el punto de una inicial: «NOMBRES: CESAR J.» (EXONERADOS 1991, pág. 7).
_APELLIDOS = re.compile(r"APELLIDOS\W{0,3}([A-Z][A-Z .]{1,40}?)\s*(?:\||NOMBRES|$)", re.M)
_NOMBRES = re.compile(r"NOMBRES\W{0,3}([A-Z][A-Z .]{1,40}?)\s*(?:\||CARRERA|SEM|PERIODO|$)", re.M)
#: «RECIBIDO DE Beleno González Edinson Medicina», «RECIBO DE Martinez RuP2 Alvaro. Medicina.».
_RECIBIDO_DE = re.compile(r"RECIBI?D?O DE\W{0,3}([A-Z][A-Z0-9 .]{4,60}?)\s*(?:\||DIRECCION|$)", re.M)
#: «Cartagena 08-08-96»: la fecha del recibo en cifras.
_FECHA_EN_CIFRAS = re.compile(r"FECHA\W{0,3}[A-Z ,]{0,20}?(\d{1,2})\s?[-/.]\s?(\d{1,2})\s?[-/.]\s?(\d{2}|\d{4})\b")
#: «FECHA EXPEDICION … DIA 26 | MES 03 | AÑO 92».
_FECHA_DE_EXPEDICION = re.compile(r"DIA\W{0,3}(\d{1,2})\W{1,6}MES\W{0,3}(\d{1,2})\W{1,6}ANO\W{0,3}(\d{2,4})")
#: El período de la matrícula: «10-91», «1o-91», «20/93», «1/88».
_PERIODO = re.compile(r"PERIODO\W{0,6}([12])\s?[O0°]?\s?[-/]\s?(\d{2})\b")
#: «Cartagena, Nov. 18 de 1.996», «julio 30 de 1996».
_FECHA_ESCRITA = re.compile(r"\b(\d{1,2})\s*(?:DE\s+)?([A-Z]{3})[A-Z]*\.?\s*(?:DE|DEL)?\s*([12])\.?\s?(\d{3})\b")
_FECHA_ESCRITA_MES_PRIMERO = re.compile(r"\b([A-Z]{3})[A-Z]*\.?\s*(\d{1,2})\s*(?:DE|DEL)\s*([12])\.?\s?(\d{3})\b")
_MESES = {"ENE": 1, "FEB": 2, "MAR": 3, "ABR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AGO": 8,
          "SEP": 9, "SET": 9, "OCT": 10, "NOV": 11, "DIC": 12}
#: Lo que la matrícula, el certificado y el recibo ponen detrás del nombre.
_DESPUES_DEL_NOMBRE = frozenset({"MEDICINA", "CARRERA", "SEM", "SEMEST", "PERIODO", "ANO", "CODIGO"})


_ANIO = re.compile(r"(?<!\d)(19[2-9]\d|20[0-3]\d)(?!\d)")


def _anios_de(nombre: str, portada: str) -> list[int]:
    return [int(anio) for anio in _ANIO.findall(nombre or "")] or [
        int(anio) for anio in _ANIO.findall(re.sub(r"(?<=\b[12])\.(?=\d{3}\b)", "", portada or ""))
    ]


def anios_del_legajo(nombre: str, portada: str = "") -> tuple[int | None, int | None]:
    """El primer y el último año del legajo: los del nombre del PDF o, si no trae, los de su portada.

    «CUARTO AÑO 1996 - 1997» es 1996-1997. Es lo que dice el inventario del
    cliente, y la fecha de la hoja que no deja leer la suya: ninguna fila sin
    fecha.
    """
    anios = _anios_de(nombre, portada)
    return (min(anios), max(anios)) if anios else (None, None)


def ventana_del_legajo(nombre: str, portada: str = "") -> tuple[int, int]:
    """Los años posibles de las hojas: los del legajo, con margen.

    «RECIBOS DE CAJA» no dice años en el nombre; su portada, «05-09-1995
    18-11-1996». Sin ninguno, de 1950 a 2030.
    """
    anios = _anios_de(nombre, portada)
    return (min(anios) - 3, max(anios) + 3) if anios else (1950, 2030)


def _nombre_limpio(palabras: str, *, cortar: bool = False) -> str | None:
    """Las palabras del nombre; con ``cortar``, hasta lo que la hoja pone detrás de él.

    Sólo en el recibo, que es texto libre: en la matrícula y el certificado el
    nombre viene en su celda, y «CARRERA» puede ser un apellido («DE LA
    CARRERA ALVARADO CESAR J.», EXONERADOS 1991, pág. 7).
    """
    lista = []
    for palabra in re.findall(r"[A-Z]+", palabras):
        if cortar and palabra in _DESPUES_DEL_NOMBRE:
            break
        lista.append(palabra)
    if cortar and lista and _a_medias(lista[-1], "MEDICINA"):
        # La carrera escrita a mano detrás del nombre, mal leída: «MEDICINE»,
        # «MODICINA», «PIEDICINA» (RECIBOS DE CAJA, 2026-11-03).
        lista.pop()
    return " ".join(lista) if len(_plenas(lista)) >= 2 else None


def _siglo(corto: int) -> int:
    return corto if corto >= 100 else (1900 + corto if corto >= 30 else 2000 + corto)


def _celdas_de_la_fila_de(p: str, rotulo: str) -> list[str]:
    """Las celdas de la fila de valores que sigue a la cabecera con ``rotulo``, en una tabla del OCR."""
    renglones = [r for r in p.splitlines() if r.strip()]
    for numero, renglon in enumerate(renglones):
        if rotulo in renglon and "|" in renglon:
            for siguiente in renglones[numero + 1 : numero + 3]:
                if "|" in siguiente and not re.fullmatch(r"[\s|\-:]+", siguiente):
                    return [celda.strip() for celda in siguiente.strip().strip("|").split("|")]
    return []


def leer_hoja(texto: str, tipo: str | None, *, ventana: tuple[int, int] | None = None) -> Hoja:
    """El nombre, el código y la fecha de una hoja suelta, de lo que leyó la IA o la capa.

    ``ventana`` son los años posibles del legajo: el «1.476» del recibo es un
    1996 mal leído, y un año fuera de la ventana no se da.
    """
    p = "\n".join(plano(renglon) for renglon in (texto or "").splitlines())
    nombre = None
    if tipo == MATRICULA_ACADEMICA:
        apellidos, nombres = _APELLIDOS.search(p), _NOMBRES.search(p)
        if apellidos and nombres:
            nombre = _nombre_limpio(f"{apellidos.group(1)} {nombres.group(1)}")
    elif tipo in (CERTIFICADO_DE_MATRICULA, CERTIFICADO_DE_NOTAS):
        celdas = _celdas_de_la_fila_de(p, "NOMBRE DEL ESTUDIANTE")
        nombre = _nombre_limpio(" ".join(c for c in celdas if not re.search(r"\d", c)))
    elif tipo == RECIBO_DE_CAJA and (hallado := _RECIBIDO_DE.search(p)):
        nombre = _nombre_limpio(hallado.group(1), cortar=True)
    codigo = None
    if hallado := _CODIGO_DE_HOJA.search(p):
        codigo = re.sub(r"\s", "", hallado.group(1))

    def en_la_ventana(anio: int) -> bool:
        return ventana is None or ventana[0] <= anio <= ventana[1]

    fecha = anio = None
    if (hallado := _FECHA_DE_EXPEDICION.search(p)) and 1 <= int(hallado.group(2)) <= 12:
        candidata = (int(hallado.group(1)), int(hallado.group(2)), _siglo(int(hallado.group(3))))
        if 1 <= candidata[0] <= 31 and en_la_ventana(candidata[2]):
            fecha = candidata
    if fecha is None and tipo == RECIBO_DE_CAJA and (hallado := _FECHA_EN_CIFRAS.search(p)):
        dia, mes, anio_escrito = int(hallado.group(1)), int(hallado.group(2)), _siglo(int(hallado.group(3)))
        if 1 <= dia <= 31 and 1 <= mes <= 12 and en_la_ventana(anio_escrito):
            fecha = (dia, mes, anio_escrito)
    if fecha is None and tipo == RECIBO_DE_CAJA:
        for patron, dia_mes in ((_FECHA_ESCRITA, (1, 2)), (_FECHA_ESCRITA_MES_PRIMERO, (2, 1))):
            if (hallado := patron.search(p)) and (mes := _MESES.get(hallado.group(dia_mes[1]))):
                anio_escrito = int(hallado.group(3) + hallado.group(4))
                dia = int(hallado.group(dia_mes[0]))
                if 1 <= dia <= 31 and en_la_ventana(anio_escrito):
                    fecha = (dia, mes, anio_escrito)
                    break
    if fecha is None and (hallado := _PERIODO.search(p)) and en_la_ventana(_siglo(int(hallado.group(2)))):
        anio = _siglo(int(hallado.group(2)))
    return Hoja(nombre=nombre, codigo=codigo, fecha=fecha, anio=fecha[2] if fecha else anio)


# -- los expedientes -----------------------------------------------------------------


def _nombre_siguiente(clases: Sequence[str | None], nombres: Mapping[int, str], desde: int) -> str | None:
    """El nombre de la hoja de notas que sigue a una ficha en blanco: el reverso de su cartulina."""
    for numero in range(desde + 1, min(desde + 3, len(clases)) + 1):
        if clases[numero - 1] == FICHA_DE_MEDICINA:
            return None
        if clases[numero - 1] == NOTAS_DE_MEDICINA:
            return nombres.get(numero)
    return None


def expedientes_de_medicina(
    clases: Sequence[str | None], nombres: Mapping[int, str]
) -> list[Expediente]:
    """Los expedientes de un PDF de Medicina, por el nombre de cada ficha y de cada hoja de notas.

    ``clases`` dice qué es cada página (``clase_de_pagina``), en orden, y
    ``nombres`` el nombre que se leyó en las que lo dicen. Una página con un
    nombre distinto del estudiante en curso abre otro expediente; con el mismo,
    o sin nombre, sigue. Una ficha en blanco -- la de la segunda cartulina --
    va con quien diga la hoja de notas de su reverso. Las cartas y lo que no es
    ni ficha ni notas siguen al estudiante en curso. Lo de antes del primer
    estudiante no es de nadie, como en Enfermería.
    """
    resultado: list[Expediente] = []
    del_expediente: list[str | None] = []

    def abrir(numero: int, nombre: str | None, ficha_en: int | None) -> None:
        resultado.append(Expediente(paginas=[numero], ficha=Ficha(nombre=nombre), pagina_de_la_ficha=ficha_en))
        del_expediente.append(nombre)

    for numero, clase in enumerate(clases, start=1):
        actual = resultado[-1] if resultado and resultado[-1].ficha is not None else None
        if clase is None:
            if resultado:
                resultado[-1].paginas.append(numero)
            else:
                resultado.append(Expediente(paginas=[numero], ficha=None))
                del_expediente.append(None)
            continue
        nombre = nombres.get(numero)
        en_blanco = clase == FICHA_DE_MEDICINA and nombre is None
        quien = _nombre_siguiente(clases, nombres, numero) if en_blanco else nombre
        ficha_en = numero if clase == FICHA_DE_MEDICINA else None
        if actual is None:
            abrir(numero, quien, ficha_en)
            continue
        igual = mismo_estudiante(del_expediente[-1], quien)
        if igual is False:
            abrir(numero, quien, ficha_en)
            continue
        if en_blanco and quien is None and del_expediente[-1] and _cartulina_completa(actual, clases):
            # Una cartulina nueva que no dice de quién es -- ni su ficha ni el
            # pie de sus notas se dejan leer -- detrás de la cartulina entera
            # de otro estudiante: no se le pega. Unida, la de VELASQUEZ CANO
            # RAFAEL quedaba dentro del PDF de RAMON VILLALOBOS LOPEZ (UPD
            # 3859597, págs. 58 a 63; el operador, 2026-11-03: «te fijas que
            # no tiene el mismo nombre?»). Se separa y se anota.
            abrir(numero, None, ficha_en)
            resultado[-1].dudas.append(
                f"la ficha de la página {numero} y su reverso no dejan leer el nombre: se separó de "
                f"{del_expediente[-2]}; revise si es suyo"
            )
            continue
        if clase == FICHA_DE_MEDICINA and nombre and del_expediente[-1] is None and _cartulina_completa(actual, clases):
            # Y al revés: la ficha con nombre que llega detrás de una cartulina
            # entera que no dijo de quién es abre la suya. Unidas, la de
            # Velásquez -- su pie no se dejó leer -- se llevaba la de FABIO
            # VELASCO REYES (UPD 3859597, págs. 62 a 65, con «Solo OCR»).
            actual.dudas.append(f"no deja leer el nombre; la ficha siguiente es de {nombre}: revise si es suya")
            abrir(numero, nombre, ficha_en)
            continue
        actual.paginas.append(numero)
        if del_expediente[-1] is None and quien:
            del_expediente[-1] = quien
        if ficha_en and (actual.pagina_de_la_ficha is None or (nombre and not nombres.get(actual.pagina_de_la_ficha))):
            actual.pagina_de_la_ficha = ficha_en
        if en_blanco and quien is None and igual is None:
            actual.dudas.append(
                f"la ficha de la página {numero} no deja leer el nombre: va con el estudiante de la página anterior"
            )

    for expediente in resultado:
        if expediente.ficha is not None:
            expediente.ficha = Ficha(nombre=_nombre_del_expediente(expediente, clases, nombres))
    return _unir_los_tramos(resultado, nombres)


def _cartulina_completa(expediente: Expediente, clases: Sequence[str | None]) -> bool:
    """Si el expediente ya tiene una cartulina entera: una ficha y una hoja de notas."""
    suyas = {clases[numero - 1] for numero in expediente.paginas}
    return FICHA_DE_MEDICINA in suyas and NOTAS_DE_MEDICINA in suyas


def _nombre_del_expediente(expediente: Expediente, clases: Sequence[str | None], nombres: Mapping[int, str]) -> str | None:
    """El del pie de sus notas, a máquina; si no, el de su ficha.

    Es el que compara ``_unir_los_tramos`` y el que llevan las unidades al
    salir de aquí. El orden del nombre que se entrega ya no es el del pie, con
    los apellidos primero, sino el de «Nombre del alumno» de la ficha: lo pone
    el worker al final (``_tal_cual_el_papel``; el operador, 2026-11-28).
    """
    for clase in (NOTAS_DE_MEDICINA, FICHA_DE_MEDICINA):
        for numero in expediente.paginas:
            if clases[numero - 1] == clase and nombres.get(numero):
                return nombres[numero]
    return None


def _unir_los_tramos(
    expedientes: list[Expediente], nombres: Mapping[int, str]
) -> list[Expediente]:
    """El mismo estudiante en dos tramos separados del escaneo: un solo expediente.

    El operador (2026-11-03): «no puede existir 2 PDF con el mismo nombre, ya
    que obviamente cada diploma, estudiante es único». Antes salía un PDF por
    tramo -- Baleta, Ballestas y otra vez Baleta (UPD 3859613, págs. 1 a 6) --;
    ahora el segundo tramo se suma al primero, sus páginas en orden, y la
    ficha que manda es la que dice el nombre (``_con_la_ficha_primero`` la
    pone delante al escribir el PDF). Sólo por el nombre bien leído: lo que no
    dice de quién es no se une a nadie.
    """
    resultado: list[Expediente] = []
    for expediente in expedientes:
        nombre = expediente.ficha.nombre if expediente.ficha is not None else None
        suyo = next(
            (
                otro
                for otro in resultado
                if nombre and otro.ficha is not None and mismo_estudiante(otro.ficha.nombre, nombre)
            ),
            None,
        )
        if suyo is None:
            resultado.append(expediente)
            continue
        suyo.dudas.append(
            f"se unieron las páginas {expediente.paginas[0]} a {expediente.paginas[-1]}, del mismo estudiante, "
            "que estaban separadas en el escaneo"
        )
        suyo.dudas.extend(expediente.dudas)
        suyo.paginas = sorted({*suyo.paginas, *expediente.paginas})
        ficha_suya = suyo.pagina_de_la_ficha
        if expediente.pagina_de_la_ficha and not (ficha_suya and nombres.get(ficha_suya)):
            suyo.pagina_de_la_ficha = expediente.pagina_de_la_ficha
    return resultado


# -- qué habilidad le toca -------------------------------------------------------------
#
# El operador (2026-11-03): «que cuando yo suba esta ruta o cualquiera, sepa
# detectar la habilidad automáticamente». Con «Detectar automáticamente» el
# despachador pregunta esto a cada PDF antes que nada: si es de la familia de
# las historias académicas, va a esa habilidad. Antes el reconocedor general
# las tomaba por matrículas y las mandaba a la ruta vieja, que entregaba 9 PDF
# donde había 60 estudiantes.

HISTORIAS_DE_MEDICINA = "historias académicas de Medicina"
HOJAS_DE_MATRICULA = "matrículas, certificados o recibos, una hoja por estudiante"
HISTORIAS_DE_FICHA = "historias académicas, una ficha por estudiante"

#: Lo que dice que una hoja suelta es de la Universidad: las matrículas, los
#: certificados y los recibos de caja que no traen su membrete en la capa.
_DE_LA_UNIVERSIDAD = ("UNIVERSIDAD DE CARTAGENA", "ADMISIONES", "MEDICINA")
#: Lo que dice el nombre de un legajo de hojas sueltas de la Universidad.
_NOMBRE_DE_LEGAJO = re.compile(r"MATRICUL|RECIBOS? DE CAJA|EXONERAD|CERTIFICAD")
#: Lo que dice el nombre de un PDF de historias, cuando no se puede abrir para
#: mirarlo: los de más de 25 MB de una carpeta de red no se bajan para sugerir.
NOMBRE_DE_HISTORIAS = re.compile(
    r"HISTORIA\w*\s+ACAD|INTERNADO|MATRICUL|RECIBOS? DE CAJA|EXONERAD|\b(?:PRIMER|SEGUNDO|TERCER|CUARTO|QUINTO|SEXTO)\s+ANO\b"
)
#: Cuántas fichas de Enfermería -- con dos rótulos de datos personales o más --
#: hacen falta para tomar el PDF por unas historias, y qué parte de las páginas
#: tienen que ser fichas u hojas de notas.
MINIMO_DE_FICHAS = 2
PARTE_DE_FICHAS_Y_NOTAS = 0.3
#: Cuántas veces más hojas con el núcleo de una resolución que fichas hacen de
#: un PDF un tomo de resoluciones con fichas de soporte, y no unas historias.
#: Los tomos de Decanatura de Odontología de 2003-2010 traen de 3 a 5 fichas y
#: decenas de hojas de asignaturas entre 28 a 80 hojas de resoluciones: «001-029
#: TOMO 2» llegaba al 32 % de fichas y notas (2026-11-27).
VECES_LAS_RESOLUCIONES = 3


def familia_de_historias(textos: Sequence[str], nombre: str = "") -> str | None:
    """Si el PDF es de los que parte «Historias académicas», cuál de ellos; ``None`` si no.

    Sólo con la capa de texto, sin pagar nada:

    * **Historias de Medicina**: la ficha «REGISTRO DE MATRICULA · Nombre del
      alumno» y el «REGISTRO DE ESTUDIOS» (``es_de_medicina``).
    * **Hojas sueltas**: la mitad de las páginas son matrículas, certificados o
      recibos (``es_de_hojas_sueltas``), y son de la Universidad -- su membrete,
      o el nombre del legajo --: un recibo de caja de otra empresa no es esto.
    * **Historias de Enfermería**: dos fichas de ingreso por lo menos, con dos
      rótulos de datos personales cada una o la ficha de 2003 o la de
      alrededor del 2000, y fichas y notas en un tercio de las páginas.
      «Nombre del estudiante» solo no basta: lo dicen también los recibos. Y
      no si las hojas con el núcleo de una resolución triplican a las fichas
      (``VECES_LAS_RESOLUCIONES``): eso es un tomo de resoluciones con las
      fichas y las tablas de asignaturas de sus soportes.
    """
    from .doctype import DocumentType
    from .historia_academica import (
        FICHA,
        es_de_notas,
        leyendas_de_la_ficha,
        plantilla_de_apertura,
    )
    from .patrones import tipos_de_la_pagina

    if not textos:
        return None
    if es_de_medicina(textos):
        return HISTORIAS_DE_MEDICINA
    if es_de_hojas_sueltas(textos) and (
        any(marca in plano(texto) for texto in textos for marca in _DE_LA_UNIVERSIDAD)
        or _NOMBRE_DE_LEGAJO.search(plano(nombre))
    ):
        return HOJAS_DE_MATRICULA
    fichas = notas = 0
    for texto in textos:
        plantilla = plantilla_de_apertura(texto)
        if plantilla is not None and (plantilla != FICHA or leyendas_de_la_ficha(texto) >= 2):
            fichas += 1
        elif es_de_notas(texto):
            notas += 1
    if fichas >= MINIMO_DE_FICHAS and fichas + notas >= PARTE_DE_FICHAS_Y_NOTAS * len(textos):
        resoluciones = sum(1 for texto in textos if DocumentType.RESOLUCION in tipos_de_la_pagina(texto))
        if resoluciones >= VECES_LAS_RESOLUCIONES * fichas:
            return None
        return HISTORIAS_DE_FICHA
    return None
