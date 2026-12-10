"""El esqueleto único del nombre de un PDF: «QUIÉN - QUÉ ES - DETALLE - DD-MM-AAAA».

El operador, 2026-12-10, con la lista de 280 posesiones de Medicina delante:
«unos llevan fecha, otros no, otros tienen un texto largo… necesito
estandarizar todos los nombres que agrega el bot, para tener una estructura
uniforme». Eligió:

* la fecha **siempre** al final, la del papel, y nunca sólo para desempatar;
* para la posesión, «POSESION» y el cargo corto, cortado en palabra entera;
* sin persona legible, «NOMBRE ILEGIBLE» en su lugar, para que la estructura
  no se corra; el formulario en blanco sigue diciendo «SIN DILIGENCIAR»;
* para todas las habilidades menos las actas de grado, que conservan
  «NOMBRE - ESPECIALIDAD».

El consecutivo «NN_» lo pone quien escribe el PDF, delante de esto. Los bloques
no cambian de lugar: lo que falta lo dice su bloque («NOMBRE ILEGIBLE», «CARGO
ILEGIBLE», «SIN FECHA») y el PDF va a Revisión; nada se inventa.
"""

from __future__ import annotations

import re

#: El bloque de quien, cuando el papel no deja leer la persona.
NOMBRE_ILEGIBLE = "NOMBRE ILEGIBLE"
#: El bloque del detalle, cuando el papel no deja leer el cargo.
CARGO_ILEGIBLE = "CARGO ILEGIBLE"
#: El bloque de la fecha, cuando ni el papel ni las vecinas la dan.
SIN_FECHA = "SIN FECHA"
#: Qué es: la diligencia de posesión de un cargo.
POSESION = "POSESION"
#: El formulario que el papel dejó en blanco: no es de nadie.
SIN_DILIGENCIAR = "SIN DILIGENCIAR"

#: El largo del cargo corto: «PRACTICANTE INTERNO DEL HOSPITAL SANTA CLARA» cabe
#: entero; lo que pase, se corta en la última palabra entera.
LARGO_DEL_CARGO = 50

#: Lo que el papel pone entre el cargo y su materia y no la dice: «PROFESOR
#: TITULAR DEL CURSO DE HISTOLOGIA» es «PROFESOR TITULAR DE HISTOLOGIA».
_RELLENO_DEL_CARGO = re.compile(
    r"\b(?:DEL|DE\s+(?:LOS|LA|LAS)|AL)\s+(?:CURSOS?|CATEDRAS?|ASIGNATURAS?|SERVICIOS?|CLASES?)\s+(?:DE|DEL)\b"
)
#: La institución del final, que es la de todo el libro: «PORTERO DE LA FACULTAD».
_COLA_DE_LA_INSTITUCION = re.compile(
    r"\s+(?:DE|EN)\s+(?:LA|DICHA|ESTA)\s+(?:FACULTAD|ESCUELA|UNIVERSIDAD)\b.*$"
)
#: Lo que se coló de la frase siguiente: «… QUIMICA Y BACTERIOLOGIA EL SENOR HUGO».
_LO_QUE_SIGUE = re.compile(r"\s+\b(?:EL|LA)\s+(?:SENORA?|SRA?|DRA?|DOCTORA?|ALUMN[OA])\b.*$")
#: Para qué se nombró, que no es el cargo: «JURADO DE CLINICA PARA EL CONCURSO DE PROFESORES».
_PARA_QUE = re.compile(r"\s+PARA\s+(?:EL|LA|LOS|LAS)\b.*$")
_HOSPITAL_DE_SANTA_CLARA = re.compile(r"\bHOSPITAL\s+DE\s+SANTA\s+CLARA\b")
#: La palabra que el lector partió en dos: «PRACTICAN TE».
_PARTIDA = re.compile(r"\bPRACTICAN\s+TES?\b")
#: Lo que no puede cerrar el cargo: el conector, o «SANTA» sin su «CLARA».
_NO_CIERRA = frozenset({"DE", "DEL", "LA", "LAS", "LOS", "EL", "Y", "E", "EN", "AL", "A", "O", "POR", "PARA", "SANTA", "SAN"})
_PREFIJOS_DEL_CARGO = ("POSESION DEL CARGO DE ", "DILIGENCIA DE POSESION")
_ESPACIOS = re.compile(r"\s+")


def cargo_corto(cargo: str | None) -> str | None:
    """El cargo como va en el nombre: sin el relleno, sin la institución del libro y en palabras enteras.

    «PROFESOR INTERINO DEL CURSO DE ANATOMIA TOPOGRAFICA» → «PROFESOR INTERINO
    DE ANATOMIA TOPOGRAFICA»; «SECRETARIO DE LA FACULTAD DE MEDICINA» →
    «SECRETARIO»; «PREPARADOR DE QUIMICA Y BACTERIOLOGIA EL SENOR HUGO» →
    «PREPARADOR DE QUIMICA Y BACTERIOLOGIA». Nunca «… DE LOS CURSOS DE CLIN»
    ni «… DEL HOSPITAL SANTA». ``None`` si no queda nada.
    """
    texto = _ESPACIOS.sub(" ", str(cargo or "").upper()).strip()
    for prefijo in _PREFIJOS_DEL_CARGO:
        texto = texto.removeprefix(prefijo).strip()
    texto = texto.removesuffix(SIN_DILIGENCIAR).strip()
    texto = _PARTIDA.sub(lambda m: m.group(0).replace(" ", ""), texto)
    texto = _LO_QUE_SIGUE.sub("", texto)
    texto = _PARA_QUE.sub("", texto)
    texto = _RELLENO_DEL_CARGO.sub("DE", texto)
    texto = _HOSPITAL_DE_SANTA_CLARA.sub("HOSPITAL SANTA CLARA", texto)
    sin_la_institucion = _COLA_DE_LA_INSTITUCION.sub("", texto)
    texto = sin_la_institucion if sin_la_institucion.strip() else texto
    palabras = texto.split()
    while palabras and len(" ".join(palabras)) > LARGO_DEL_CARGO:
        palabras.pop()
    while palabras and palabras[-1] in _NO_CIERRA:
        palabras.pop()
    return " ".join(palabras) or None


def nombre_de_la_posesion(
    persona: str | None,
    cargo: str | None,
    fecha: str | None,
    *,
    numero: str | None = None,
    en_blanco: bool = False,
) -> str:
    """«HUGO PARDO RUIZ - POSESION - PROFESOR TITULAR DE FISIOLOGIA - 04-08-1921».

    ``persona`` es la ya validada: ``None`` si el papel no la deja leer, y
    entonces su bloque dice «NOMBRE ILEGIBLE». La diligencia en blanco dice
    «SIN DILIGENCIAR» en ese lugar: no es de nadie. El número de la diligencia,
    si el papel lo trae, va con lo que es: «POSESION No. 5».
    """
    quien = SIN_DILIGENCIAR if en_blanco else (persona or NOMBRE_ILEGIBLE)
    que_es = f"{POSESION} No. {numero}" if numero else POSESION
    dia = str(fecha or "").strip()
    return " - ".join([quien, que_es, cargo_corto(cargo) or CARGO_ILEGIBLE, dia if dia and dia != "N/A" else SIN_FECHA])


_QUE_ES_LA_POSESION = re.compile(r"^POSESION(?: NO\.? ?\S+)?$")


def es_nombre_de_posesion(nombre: str | None) -> bool:
    """Si el nombre (sin su «NN_» ni su «.pdf») tiene el esqueleto de la posesión."""
    partes = [p.strip() for p in str(nombre or "").upper().split(" - ")]
    return len(partes) >= 4 and bool(_QUE_ES_LA_POSESION.match(partes[1]))
