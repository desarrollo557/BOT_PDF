"""Las etiquetas impresas que anuncian cada parámetro en los formatos, y el renglón de la hoja donde está cada una.

El operador, 2026-12-11: «asegúrate que cada formato, cada documento, extraiga y
obligue a extraer los parámetros si existen en la página, que busque por
etiquetas» y «establece las etiquetas para que sea más fácil». En un formulario
impreso el dato a mano va al lado de su etiqueta: «Cédula de Ciudadanía No.
_______ Expedida en ____», con las cifras escritas a mano en la raya. La lectura de la hoja entera destroza esas cifras;
recortar el renglón de la etiqueta y leer sólo eso es obligar a leer el dato
donde el formato dice que está (UPD3859677: 327 de 430 diligencias sin cédula).

Aquí, el catálogo -- qué etiquetas anuncian cada parámetro -- y dónde está el
renglón de una etiqueta entre los renglones de la capa de la hoja, en
fracciones de su alto. Quien lee arma la franja y la pasa a sus lectores.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

#: Los parámetros que se buscan por su etiqueta.
CEDULA = "cedula"
NUMERO_DE_LA_DILIGENCIA = "numero de la diligencia"
NOMBRE_DEL_POSESIONADO = "nombre del posesionado"
NOMBRE_DEL_ALUMNO = "nombre del alumno"
CARGO = "cargo"
FECHA_DE_LA_DILIGENCIA = "fecha de la diligencia"

#: Las etiquetas de cada parámetro, de la más precisa a la más suelta. Se
#: comparan sin tildes, sin signos y sin espacios: «Ciudadanía  No.» y
#: «CIUDADANIA N°» son las dos «CIUDADANIANO». Al final, la más suelta, por si
#: el OCR deforma una letra de la precisa.
ETIQUETAS: dict[str, tuple[str, ...]] = {
    CEDULA: (
        "Cédula de Ciudadanía No.",
        "Cédula de Ciudadanía",
        "Ciudadanía No.",
        "C.C. No.",
        "Cédula No.",
        "Cédula de Identidad",
        # La tilde de «Ciudadanía» el OCR la lee «¡» o la pierde: «Cédula de»
        # sola todavía dice el renglón.
        "Cédula de",
    ),
    NUMERO_DE_LA_DILIGENCIA: ("Diligencia de Posesión No.", "Diligencia de Posesión"),
    NOMBRE_DEL_POSESIONADO: ("compareció ante el Despacho", "el Señor"),
    NOMBRE_DEL_ALUMNO: ("Grado del Alumno", "del Alumno"),
    CARGO: ("posesión del cargo de", "tomar posesión del cargo"),
    FECHA_DE_LA_DILIGENCIA: ("En Cartagena, a los", "días del mes de"),
}

#: Las palabras sueltas que también delatan la etiqueta, para la capa que la
#: trae partida en trozos («Cédula» en uno y «de Ciudadanía» en otro).
PALABRAS_DE_LA_ETIQUETA: dict[str, tuple[str, ...]] = {
    CEDULA: ("CEDULA", "CIUDADANIA"),
}

#: Cuánto de la hoja se toma por encima y por debajo del borde superior del
#: renglón de la etiqueta: la cifra a mano sube sobre la raya y baja de ella.
ARRIBA_DEL_RENGLON = 0.02
ABAJO_DEL_RENGLON = 0.035


def _compacto(texto: str | None) -> str:
    """Sin tildes, en mayúsculas y sólo letras y cifras: «Ciudadanía No.» es «CIUDADANIANO»."""
    plano = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]", "", plano)


def altura_de_la_etiqueta(renglones: Sequence[tuple[str, float]], campo: str) -> float | None:
    """El borde superior, en fracción del alto de la hoja, del renglón donde está la etiqueta del ``campo``.

    ``renglones``: (texto, borde superior) de cada renglón de la capa de la
    hoja (``PageSource.boxes_of``). Gana la etiqueta más precisa del catálogo
    que aparezca; ``None`` si ninguna está en la capa -- la hoja sin capa, o
    un formato que no la imprime --.
    """
    compactos = [(_compacto(texto), arriba) for texto, arriba in renglones]
    for etiqueta in ETIQUETAS.get(campo, ()):
        buscada = _compacto(etiqueta)
        for compacto, arriba in compactos:
            if buscada and buscada in compacto:
                return arriba
    return None


def trae_la_etiqueta(texto: str | None, campo: str) -> bool:
    """Si el trozo de la capa trae la etiqueta del ``campo``, entera o una de sus palabras sueltas."""
    compacto = _compacto(texto)
    if not compacto:
        return False
    return any(_compacto(etiqueta) in compacto for etiqueta in ETIQUETAS.get(campo, ())) or any(
        palabra in compacto for palabra in PALABRAS_DE_LA_ETIQUETA.get(campo, ())
    )


def franja_de_la_etiqueta(renglones: Sequence[tuple[str, float]], campo: str) -> tuple[float, float] | None:
    """De qué alto a qué alto de la hoja se lee el dato de la etiqueta del ``campo``: su renglón, con holgura."""
    arriba = altura_de_la_etiqueta(renglones, campo)
    if arriba is None:
        return None
    return max(0.0, arriba - ARRIBA_DEL_RENGLON), min(1.0, arriba + ABAJO_DEL_RENGLON)


#: La palabra impresa tras la que va escrito el dato, y la que la precede en su
#: renglón: «Ciudadanía No. ____», «Posesión No. ____».
ANCLA_DEL_DATO: dict[str, tuple[str, ...]] = {
    CEDULA: ("CIUDADAN", "CEDULA"),
    NUMERO_DE_LA_DILIGENCIA: ("POSESION",),
}
#: El recorte exacto de la cifra escrita: desde el final de «No.» este ancho de
#: la hoja; y por encima del renglón tantas alturas de renglón, porque la mano
#: escribe a menudo la cifra montada sobre la raya (UPD3859677, 2026-12-11).
ANCHO_DEL_DATO = 0.26
RENGLONES_SOBRE_EL_DATO = 2.2
RENGLONES_BAJO_EL_DATO = 0.8


def banda_del_dato(
    trozos: Sequence[tuple[str, float, float, float, float]], ancho: float, alto: float, campo: str
) -> tuple[float, float, float, float] | None:
    """Dónde está escrita a mano la cifra del ``campo``: justo tras el «No.» de su etiqueta, en fracciones (x0, y0, x1, y1).

    ``trozos``: (texto, x0, y0, x1, y1) de cada palabra de la capa, en puntos.
    Se busca la palabra del ancla («Ciudadanía») y, en su mismo renglón y a su
    derecha, «No.»; sin «No.» legible, el final del ancla. ``None`` si la capa
    no trae el ancla: entonces vale la franja del renglón entero.
    """
    if not ancho or not alto:
        return None
    ordenados = sorted(trozos, key=lambda t: (t[2], t[1]))
    # El ancla más precisa primero: «Ciudadanía» antes que «Cédula», que va
    # más a la izquierda en el mismo renglón.
    halladas = (
        next((t for t in ordenados if ancla in _compacto(t[0])), None) for ancla in ANCLA_DEL_DATO.get(campo, ())
    )
    for _texto, _x0, y0, x1, y1 in (t for t in halladas if t is not None):
        alto_del_renglon = max(y1 - y0, 1.0)
        siguiente = [
            t
            for t in trozos
            if abs(t[2] - y0) < alto_del_renglon and t[1] >= x1 - 2 and re.fullmatch(r"N[O0º°]?\W*", _compacto(t[0]) or "-")
            and t[1] - x1 < 60
        ]
        # Desde el «No.» mismo: la cifra montada sobre la raya empieza encima de él.
        desde = min(siguiente, key=lambda t: t[1])[1] if siguiente else x1
        return (
            max(0.0, (desde - 8) / ancho),
            max(0.0, (y0 - RENGLONES_SOBRE_EL_DATO * alto_del_renglon) / alto),
            min(1.0, desde / ancho + ANCHO_DEL_DATO),
            min(1.0, (y1 + RENGLONES_BAJO_EL_DATO * alto_del_renglon) / alto),
        )
    return None


#: Las cifras que siguen a la etiqueta de la cédula en un renglón leído: «Cédula
#: de Ciudadanía No. 2.580.976 Expedida en…», también con espacios o puntos
#: entre las cifras.
_TRAS_LA_CEDULA = re.compile(r"(?:CIUDADAN\w*|CEDULA|C\W?C)\W{0,4}(?:N[O0]?\W{0,3})?((?:\d[\s.,']{0,2}){4,12})")
#: Sin la etiqueta en lo leído -- el recorte la corta --, el número más largo.
_CIFRAS = re.compile(r"(?:\d[\s.,']{0,2}){5,12}")
CIFRAS_DE_UNA_CEDULA = (5, 11)


def cedula_del_renglon(texto: str | None, *, solo_tras_la_etiqueta: bool = False) -> str | None:
    """Las cifras de la cédula en lo leído del renglón de su etiqueta; ``None`` si no hay un número con largo de cédula.

    ``solo_tras_la_etiqueta``: sin la etiqueta en lo leído no se toma ningún
    número -- para la zona ancha, donde hay otras cifras --.
    """
    plano = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode().upper()
    hallado = _TRAS_LA_CEDULA.search(plano)
    if hallado:
        candidatas = [hallado.group(1)]
    elif solo_tras_la_etiqueta:
        return None
    else:
        candidatas = sorted(_CIFRAS.findall(plano), key=len, reverse=True)
    for candidata in candidatas:
        cifras = re.sub(r"\D", "", candidata)
        if CIFRAS_DE_UNA_CEDULA[0] <= len(cifras) <= CIFRAS_DE_UNA_CEDULA[1]:
            return cifras
    return None


#: El número que sigue a «Diligencia de Posesión No.» en lo leído de su renglón.
_TRAS_EL_NUMERO = re.compile(r"POSESION\W{0,4}N[O0]?\W{0,3}(\d{1,4})\b")


def numero_del_renglon(texto: str | None) -> str | None:
    """El número de la diligencia en lo leído del renglón de su etiqueta; ``None`` si no se lee."""
    plano = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode().upper()
    hallado = _TRAS_EL_NUMERO.search(plano)
    return hallado.group(1).lstrip("0") or None if hallado else None
