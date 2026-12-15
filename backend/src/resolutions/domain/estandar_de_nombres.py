"""El estándar de los nombres de un libro de actas: lo que el agente del estándar revisa antes de entregar.

El operador, 2026-12-07, con la entrega de UPD3859700 delante: «mira el
desorden de los nombres, no hay un estándar, necesito que todo esté
organizado bajo un estándar de calidad», «coloca un agente bajo un estándar
para que estos casos no se nos pasen de las manos» y «necesito tener la
seguridad de que todo ya esté ok, bajo un margen de errores controlado».

El estándar no es nuevo: es el que el operador fue dictando y que ya escriben
las piezas que nombran (``asunto_del_graduado``, ``_nombre_del_acta_de_varios``,
``con_identificador``). Lo nuevo es que alguien lo compruebe nombre por nombre
y libro por libro, y que diga por qué uno no cumple:

* **Un alumno** -- «NOMBRE - TITULO» --: el nombre tal cual el papel, creíble
  (``es_nombre_de_persona``) y su título al final.
* **El acta de grado de varios** -- «ACTA DE GRADO COLECTIVA[ No. X] - 1º[ -
  2º] - TITULO» --: hasta dos alumnos creíbles y el título al final.
* **El examen de varios** -- «EXAMEN … VARIOS ESTUDIANTES - PRIMERO» --.
* **Sin alumno legible**, el identificador del acta: su número, su folio, su
  cédula, su fecha y, como último recurso, sus páginas. Es válido, pero el
  agente lo cuenta aparte: es un acta de la que no se ancló el alumno y va a
  la Revisión con su motivo.

Lo que no cumple:

* ``GENERICO``: nada lo distingue (``es_nombre_simple``).
* ``PROHIBIDO``: «CEREMONIA DE GRADO» o «DOCUMENTO» al frente (2026-11-28).
* ``REPETIDO``: otro PDF del mismo libro se llama igual, y entonces ninguno
  de los dos es un identificador único (UPD3859695: 109 PDF «ACTA -
  CALIFICACION DE OPOSICION», 2026-12-04).
* ``FORMA_AJENA``: el rótulo delante del alumno -- «ACTA DE GRADO - NOMBRE»,
  «COPIA DE ACTA DE GRADO - NOMBRE» --, que no es la forma de nadie.
* ``SIN_TITULO``: el acta de grado sin el título que confiere.
* ``TITULO_CON_RESTOS``: el título con lo que sigue en la frase pegado -- «…
  CIRUGIA, SEIGIINLO DISPUESTO EN EL ACUERDO NO», «… CIRUGIA LOS» --.
* ``ALUMNO_NO_CREIBLE``: lo que va en el lugar del alumno no es un nombre --
  la nota en letras, «TRES SESENTA Y OCHO», o un trozo del membrete --.
* ``SIN_ALUMNO``: el acta de grado o de examen nombrada por su identificador
  porque no se ancló ningún alumno.
* ``FUERA_DEL_ESTANDAR``: una forma que el estándar no tiene en un libro de un
  solo tipo -- «ACTA DE GRADO - fecha» o «LISTA DE ALUMNOS - …» en un libro de
  posesiones, de jurados o de exámenes --, la persona sin título, el
  tratamiento delante del nombre («DOCTORA …») o el jurado tomado por un acta
  de grado de varios. El agente no lo deja pasar: lo reescribe con la forma
  verídica (``al_estandar_del_libro``) y lo manda a la Revisión (el operador,
  2026-12-07: «agregar un nombre nuevo que no exista en el estándar de calidad
  no debería ocurrir»).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from .acta_grado import (
    SIN_DILIGENCIAR,
    TITULOS_QUE_NO_SON_DE_GRADO,
    empieza_por_su_grado,
    es_nombre_de_persona,
    es_un_titulo,
    nombre_interno_del_acta_de_grado,
)
from .esqueleto_de_nombres import (
    CARGO_ILEGIBLE,
    NOMBRE_ILEGIBLE,
    POSESION,
    SIN_FECHA,
    nombre_interno_de_la_posesion,
)
from .esqueleto_de_nombres import es_nombre_de_posesion as _es_esqueleto_de_posesion
from .nombre_con_identificador import es_nombre_simple, raiz_del_nombre
from .nombres import mas_de_una_persona, una_vez

GENERICO = "generico"
PROHIBIDO = "prohibido"
REPETIDO = "repetido"
FORMA_AJENA = "forma ajena"
SIN_TITULO = "sin titulo"
TITULO_CON_RESTOS = "titulo con restos"
ALUMNO_NO_CREIBLE = "alumno no creible"
SIN_ALUMNO = "sin alumno"
TITULO_INCOMPLETO = "titulo incompleto"
FECHA_FUERA_DEL_LIBRO = "fecha fuera del libro"
FUERA_DEL_ESTANDAR = "fuera del estandar"
PERSONA_SOLA = "persona sola"
CONECTOR_AL_FINAL = "conector al final"
PAGINAS_DE_RELLENO = "paginas de relleno"
MAS_DE_UNA_PERSONA = "mas de una persona"
#: El esqueleto con su bloque de la fecha vacío: «… - SIN FECHA» (2026-12-10).
SIN_FECHA_EN_EL_NOMBRE = "sin fecha"
#: El margen de error sobre cada PDF de cualquier ruta (el operador,
#: 2026-12-11: «el estándar de calidad y las reglas del margen de error, sobre
#: cada PDF procesado»): la palabra del nombre que no existe y cuya forma en
#: «-Z» sí («FERNANDER»), y el número que no se leyó («SIN NUMERO»).
PALABRA_QUE_NO_EXISTE = "palabra que no existe"
SIN_NUMERO_LEGIBLE = "sin numero legible"
#: Cuántos años antes o después de los que dice el nombre del libro todavía
#: caben: el libro de 1913-1928 puede cerrar con un acta de enero de 1929.
HOLGURA_DE_LOS_ANIOS = 1
_FECHA_DEL_NOMBRE = re.compile(r"^\d{1,2}-\d{1,2}-(\d{4})$")

#: Las faltas que dejan el PDF sin un identificador único: el agente tiene que
#: arreglarlas antes de escribir, no basta con avisar.
SIN_IDENTIFICADOR = frozenset({GENERICO, PROHIBIDO, REPETIDO})
#: Las que el agente reescribe con la forma del estándar antes de escribir.
SE_REESCRIBEN = frozenset({FUERA_DEL_ESTANDAR})

#: El tipo del acta de grado de varios, al frente de su nombre.
COLECTIVA = "ACTA DE GRADO COLECTIVA"
#: Lo que lleva el tipo del examen de varios detrás.
VARIOS_ESTUDIANTES = "VARIOS ESTUDIANTES"
#: La ceremonia, prohibida sola: «nunca CEREMONIA DE GRADO… solos» (2026-11-28).
#: Con lo que la identifica -- «CEREMONIA DE GRADO - 18-11-1980 - PAGINAS
#: 33-33», la hoja que no dice qué es, con su fecha y sus páginas
#: (``nombre_de_lo_que_no_es_un_graduado``) -- es un nombre del estándar.
_CEREMONIA = "CEREMONIA DE GRADO"


def _prohibida(cabeza: str, nombre: str, conocidas: Collection[str] = ()) -> bool:
    """Si la cabeza del nombre está prohibida: «DOCUMENTO» siempre; la ceremonia, si nada más la identifica."""
    if cabeza.startswith(_CEREMONIA):
        return es_nombre_simple(nombre, conocidas)
    return cabeza in _NOMBRES_PROHIBIDOS or cabeza.startswith("DOCUMENTO SIN ")
#: Los rótulos que no van delante de un alumno: el alumno va primero, «NOMBRE - TITULO».
_ROTULOS_QUE_NO_VAN_DELANTE = ("ACTA DE GRADO", "COPIA DE ACTA DE GRADO", "COPIA DEL ACTA DE GRADO", "LISTA DE ALUMNOS")
#: Lo que añade el identificador del acta sin alumno.
_DEL_IDENTIFICADOR = re.compile(r"^(?:PAGINAS\s+\d+-\d+|ACTA\s+(?:NO\.?|FOLIO)\b.*|N[O0]\.?\s*\S+|FOLIOS?\s+\S+|\d[\d\-]*|ANULADA)$")
#: La nota escrita en letras: «TRES SESENTA Y OCHO» no es de nadie.
_NOTA_EN_LETRAS = re.compile(
    r"\b(?:UNO|DOS|TRES|CUATRO|CINCO|CERO)\s+(?:PUNTO\s+|COMA\s+)?"
    r"(?:DIEZ|VEINTE|TREINTA|CUARENTA|CINCUENTA|SESENTA|SETENTA|OCHENTA|NOVENTA|UNO|DOS|TRES|CUATRO|CINCO|SEIS|SIETE|OCHO|NUEVE)\b"
)
#: Lo que se pega detrás del título y no es suyo: un signo y lo que sigue en la
#: frase, o una palabra de la frase sola.
_COLA_DE_LA_FRASE = frozenset({"LOS", "LAS", "EL", "LA", "DE", "DEL", "QUE", "CON", "SEGUN", "POR", "A", "AL", "Y", "EN"})


@dataclass(frozen=True, slots=True)
class FaltaAlEstandar:
    """Por qué un nombre no cumple el estándar, en palabras del operador."""

    regla: str
    motivo: str


def _plano(texto: str) -> str:
    return " ".join(unicodedata.normalize("NFD", str(texto or "")).encode("ascii", "ignore").decode().upper().split())


def _interno(raiz: str) -> str:
    """La raíz del nombre en la forma con que se mide: el acta de grado y la posesión con la persona en su bloque.

    Sus formas de entrega -- «ACTA DE GRADO NO. 2 NOMBRE - TITULO» (2026-12-14),
    «POSESION NOMBRE CARGO …» (2026-12-15) -- no son formas ajenas: se miden
    en la de siempre.
    """
    return nombre_interno_de_la_posesion(nombre_interno_del_acta_de_grado(raiz))


def es_nombre_de_posesion(nombre: str | None) -> bool:
    """Si el nombre es de una posesión, en su esqueleto o en su forma de entrega, con o sin su «NN_» y su «.pdf»."""
    return _es_esqueleto_de_posesion(_interno(raiz_del_nombre(str(nombre or ""))))


def _partes(nombre: str) -> list[str]:
    # El acta de grado en su forma nueva -- «ACTA DE GRADO NO. 2 NOMBRE - TITULO»,
    # la colectiva con su primero pegado al tipo (el operador, 2026-12-14) -- se
    # mide en la de siempre, con la persona en su bloque: no es una forma ajena.
    raiz = _interno(raiz_del_nombre(nombre))
    return [parte.strip() for parte in _plano(raiz).split(" - ") if parte.strip()]


def titulo_canonico(titulo: str | None, del_libro: Collection[str]) -> str | None:
    """El título del libro que el título leído lleva al principio con una cola de la frase; ``None`` si no la lleva.

    «DOCTOR EN MEDICINA Y CIRUGIA, SEIGIINLO DISPUESTO EN EL ACUERDO NO» y
    «DOCTOR EN MEDICINA Y CIRUGIA LOS» son «DOCTOR EN MEDICINA Y CIRUGIA»
    (UPD3859700, 2026-12-07). Un título más largo de verdad -- «ODONTOLOGO
    CIRUJANO» frente a «ODONTOLOGO» -- no tiene cola de la frase: se queda.
    """
    plano = _plano(titulo or "")
    canonicos = sorted({_plano(t) for t in del_libro if t}, key=len, reverse=True)
    if plano in canonicos:
        return None
    for canonico in canonicos:
        if not plano.startswith(canonico):
            continue
        resto = plano[len(canonico) :]
        palabras = re.findall(r"[A-Z]+", resto)
        if re.match(r"\s*[,;:.(]", resto) or (palabras and palabras[0] in _COLA_DE_LA_FRASE):
            return canonico
    return None


def con_los_titulos_del_libro(nombre: str, del_libro: Collection[str]) -> str:
    """El nombre con cada título limpio: sin la cola de la frase y entero; tal cual si ya lo está.

    «… - DOCTOR EN MEDICINA Y CIRUGIA LOS» → «… - DOCTOR EN MEDICINA Y
    CIRUGIA»; «… - DOCTOR EN MEDICINA» cortado → el del libro entero; y el que
    lleva pegada la frase tras una coma -- «DRS. EN MEDICINA Y CIRUGIA,
    PRESENTARON LOS» (UPD3859681, 2026-12-07) -- hasta la coma. Sólo quita o
    completa con lo que dicen las demás actas del libro: nada se inventa.
    """
    partes = [p.strip() for p in raiz_del_nombre(nombre).split(" - ") if p.strip()]
    limpias = []
    for parte in partes:
        plano = _plano(parte)
        if not es_un_titulo(plano):
            limpias.append(parte)
            continue
        limpio = titulo_canonico(plano, del_libro) or titulo_incompleto(plano, del_libro)
        if limpio is None and "," in plano:
            palabras = plano.split(",", 1)[0].split()
            while palabras and palabras[-1] in _FINAL_IMPOSIBLE:
                palabras.pop()
            antes = " ".join(palabras)
            limpio = antes if antes and es_un_titulo(antes) else None
        limpias.append(limpio or parte)
    return " - ".join(limpias) if limpias != partes else nombre


def titulos_del_libro(titulos: Sequence[str | None], *, minimo: int = 2) -> list[str]:
    """Los títulos que confieren las actas del libro: los que se leen limpios, enteros, en ``minimo`` actas o más."""
    cuenta = Counter(_plano(t) for t in titulos if t and es_un_titulo(t))
    frecuentes = [titulo for titulo, veces in cuenta.most_common() if veces >= minimo]
    # El principio de otro más leído no es un título del libro: es ése, cortado
    # -- «DOCTOR EN MEDICINA» de «DOCTOR EN MEDICINA Y CIRUGIA» --.
    return [
        titulo
        for titulo in frecuentes
        if not any(otro.startswith(titulo + " ") and cuenta[otro] > cuenta[titulo] for otro in frecuentes)
    ]


#: Las partículas con que empieza un apellido en la lista de apellidos primero:
#: «DEL PORTILLO GONZALEZ JAIME», «DE AVILA QUINTANA ROQUE».
_PARTICULA_DELANTE = re.compile(r"^(?:(?:DE|DEL|DE LA|DE LOS|DE LAS)\s+)+")


#: Lo que ningún nombre lleva al final: un artículo, un conector, «UN».
_FINAL_IMPOSIBLE = frozenset({"UN", "UNA", "EL", "LA", "LOS", "LAS", "DE", "DEL", "Y", "E", "EN", "AL"})


#: Lo que nunca va en el nombre de una persona: la fórmula del juramento y de
#: la frase que lo rodea -- «BLANCO Y DECLARO», «CABALLERO CUMPLIR BIEN», «ROJO
#: Y LE DIO» (UPD3859675, 2026-12-07) --, y la del examen: «QUINTO
#: PREPARATORIO VARIOS ESTUDIANTES» se tomaba por una persona y el agente le
#: metía el examen del libro detrás (UPD3859683, 2026-12-07).
_NUNCA_DE_UNA_PERSONA = frozenset({
    "DECLARO", "DECLARADO", "CUMPLIR", "BIEN", "FIELMENTE", "PROMETIO", "DIO", "JURAMENTO", "PRESENTARON",
    "PRESENTO", "RECIBIO", "TOMO", "POSESION", "POSESIONADO", "CARGO", "NOMBRADO", "CONSEJO", "FACULTAD",
    "EXAMEN", "EXAMENES", "PREPARATORIO", "PREPARATORIOS", "ESTUDIANTES", "ALUMNOS", "CALIFICACION",
})  # fmt: skip


def _es_alumno(parte: str, conocidas: Collection[str]) -> bool:
    palabras = parte.split()
    if _NOTA_EN_LETRAS.search(parte) or not palabras or palabras[-1] in _FINAL_IMPOSIBLE:
        return False
    if any(palabra in _NUNCA_DE_UNA_PERSONA for palabra in palabras):
        return False
    if len(palabras) == 3 and palabras[1] == "Y" and palabras[0] not in conocidas:
        # «GONDREI Y ANATRE»: dos palabras sueltas unidas por «y» son una
        # cuestión del examen, no una persona; «PEDRO DIAZ Y DIAZ» lleva su
        # nombre de pila delante (UPD3859683, entrega del 2026-12-04).
        return False
    return es_nombre_de_persona(parte, conocidas) or es_nombre_de_persona(_PARTICULA_DELANTE.sub("", parte), conocidas)


def titulo_incompleto(titulo: str | None, del_libro: Collection[str]) -> str | None:
    """El título del libro del que el leído es sólo el principio: «DOCTOR EN MEDICINA» de «… Y CIRUGIA»; ``None`` si no.

    Lo deja así el recorte del nombre para caber en la ruta (UPD3859700, PDF
    30, 96 y 100, 2026-12-07): el título se pierde por la cola.
    """
    plano = _plano(titulo or "")
    canonicos = {_plano(t) for t in del_libro if t}
    if not plano or plano in canonicos:
        return None
    return next((c for c in sorted(canonicos, key=len) if c.startswith(plano + " ")), None)


# -- la forma del libro --------------------------------------------------------
#
# El operador, 2026-12-07, con la carpeta 13 de Medicina entregada: «revisa
# aquellas carpetas que le estás colocando nombre fuera del estándar, el bot no
# debería dejar hacer eso, agregar un nombre nuevo que no exista en el estándar
# de calidad no debería ocurrir». En sus libros de posesiones salían «ACTA DE
# GRADO - 18-08-1932 - PAGINAS 11-11» (37 PDF), personas sin título («VICTOR
# SANCHEZ»), «LISTA DE ALUMNOS - LEYES DE LOS GASES», «DOCTORA PAULINA … - …» y
# el jurado de tesis como «ACTA DE GRADO COLECTIVA - … - ACTA DE JURADO DE
# TESIS». En un libro de un solo tipo, lo que va al frente del nombre es su
# alumno, ese tipo, su portada o el propio libro; nada más.

#: Los exámenes, como los nombra el estándar.
_EXAMEN = (
    r"(?:(?:PRIMER|SEGUNDO|TERCER|CUARTO|QUINTO|SEXTO)\s+(?:EXAMEN\s+)?PREPARATORIO(?:\s+DE\s+GRADO)?"
    r"|EXAMEN\s+(?:PREPARATORIO|ANUAL|SUPLETORIO|FINAL"
    r"|DE\s+(?:HABILITACION|REVALIDACION|REVISION|SUFICIENCIA|ADMISION|LOS\s+ASPIRANTES))"
    r"|EXAMENES\s+ANUALES\s+Y\s+PREPARATORIOS)"
)
_CABEZA_DE_EXAMEN = re.compile(rf"^(?:{_EXAMEN}(?:\s+{VARIOS_ESTUDIANTES})?|ACTA\s+(?:NO\.?\s*\S+|FOLIO\s+\S+))$")
_CABEZA_DE_POSESION = re.compile(r"^(?:DILIGENCIA DE POSESION(?:\s+NO\.?\s*\S+)?|POSESION DEL CARGO DE .+)$")
_CABEZA_DE_JURADO = re.compile(r"^ACTA DE JURADO DE TESIS(?:\s+NO\.?\s*\S+)?$")
#: Lo que va al frente en cualquier libro: su portada y el libro con sus páginas.
_CABEZA_DE_CUALQUIER_LIBRO = re.compile(r"^(?:PORTADA|UPD\d+\b.*)$")
#: El tratamiento, el grado o el cargo que el papel pone delante de la persona y
#: el nombre no lleva: «DOCTORA PAULINA …», «ARQUITECTO …», «TENIENTE …».
_TRATAMIENTO_DELANTE = re.compile(
    r"^(?:DOCTORA?|DRA?|DRS|ARQUITECT[OA]|TENIENTE|CAPITAN|CORONEL|SARGENTO|PROFESORA?|INGENIER[OA]|"
    r"LICENCIAD[OA]|SENORA?|SENORITA|SRA?|SRTA|SRITA|DONA?|HERMAN[OA]|PADRE|MONSENOR)\.?\s+"
)
_FECHA_O_CEDULA = re.compile(r"^(?:\d{1,2}-\d{1,2}-\d{4}|\d[\d\.]{4,})$")
#: El acta de un órgano sin número: «ACTA DE CONSEJO DE FACULTAD», o «ACTA» con
#: su órgano detrás -- «ACTA - CALIFICACION DE OPOSICION», «ACTA - CONSEJO
#: DIRECTIVO» (``nombre_del_acta_de_consejo``) --.
_CABEZA_DE_CONSEJO = re.compile(r"^ACTA(?: DE CONSEJO DE FACULTAD)?$")
#: El día entero, no «09-1925»: el mes y el año los comparten varias sesiones.
_FECHA_COMPLETA = re.compile(r"^\d{1,2}-\d{1,2}-\d{4}$")


def _cabeza_del_tipo(cabeza: str, tipo: str) -> bool:
    """Si la cabeza del nombre es la de un papel del tipo del libro."""
    if tipo.startswith("DILIGENCIA DE POSESION"):
        return bool(_CABEZA_DE_POSESION.match(cabeza))
    if tipo.startswith("ACTA DE JURADO DE TESIS"):
        return bool(_CABEZA_DE_JURADO.match(cabeza))
    return bool(_CABEZA_DE_EXAMEN.match(cabeza)) or cabeza in (tipo, f"{tipo} {VARIOS_ESTUDIANTES}")


def fuera_del_estandar(nombre: str, *, tipo: str | None, conocidas: Collection[str] = ()) -> str | None:
    """Por qué la forma del nombre no es del estándar del libro; ``None`` si lo es.

    ``tipo`` es el del libro (``tipo_del_libro``): con él, sólo vale al frente
    el alumno con su título, ese tipo, la portada o el libro. Sin él -- el
    libro de grado, el que trae de varios --, sólo se mira lo que nunca es de
    nadie: la persona sin título donde el libro dice qué es, el tratamiento
    delante y el jurado tomado por un acta de grado de varios.
    """
    partes = _partes(nombre)
    if not partes:
        return None
    if es_nombre_de_posesion(nombre):
        # El esqueleto único de la posesión (2026-12-10): su forma es la del estándar.
        return None
    cabeza, resto = partes[0], partes[1:]
    if (tratamiento := _TRATAMIENTO_DELANTE.match(cabeza)) and _es_alumno(cabeza[tratamiento.end() :], conocidas):
        return f"«{tratamiento.group(0).strip()}» delante de la persona: el nombre va sin tratamiento"
    if cabeza.startswith(COLECTIVA) and any(p.startswith(TITULOS_QUE_NO_SON_DE_GRADO) for p in resto):
        return "un jurado o una posesión no es un acta de grado de varios: es de una persona"
    if _es_alumno(cabeza, conocidas):
        if not any(es_un_titulo(p) for p in resto) and tipo:
            return f"la persona sin lo que es su papel: en este libro, «{tipo}»"
        return None
    if not tipo or _CABEZA_DE_CUALQUIER_LIBRO.match(cabeza) or _cabeza_del_tipo(cabeza, tipo):
        return None
    return f"«{cabeza}» no es una forma del estándar en un libro de «{tipo}»"


def _propio_con_lo_del_papel(partes: Sequence[str]) -> bool:
    """La posesión, el Jurado de Tesis o el examen sin su persona, con lo que el papel dice de él.

    «POSESION DEL CARGO DE PROFESOR DE HISTOLOGIA - 22-09-1936», «PRIMER
    PREPARATORIO - 21-06-1915»: el cargo o el examen y el día en que se tomó
    lo distinguen, y no lleva páginas de relleno (el operador, 2026-12-07:
    «todo debería estar anclado al papel y ser lógico»). Si dos se llaman
    igual, el repetido sí las lleva. «CEREMONIA DE GRADO - fecha» sigue
    siendo genérico: la fecha la comparten cientos de diplomas.
    """
    if partes and _CABEZA_DE_CONSEJO.match(partes[0]):
        # El acta de consejo sin número, con el día de su sesión: «ACTA DE
        # CONSEJO DE FACULTAD - 18-09-1925», «ACTA - CALIFICACION DE OPOSICION -
        # 21-05-1926». Un libro lleva una sesión por día; la fecha la dice el
        # acta al constituirse (UPD3859693, UPD3859695; 2026-12-09).
        return any(_FECHA_COMPLETA.match(p) for p in partes[1:])
    return (
        bool(partes)
        and (partes[0].startswith(TITULOS_QUE_NO_SON_DE_GRADO) or bool(_CABEZA_DE_EXAMEN.match(partes[0])))
        and any(_FECHA_O_CEDULA.match(p) or p.startswith(("FOLIO ", SIN_DILIGENCIAR)) for p in partes[1:])
    )


def lo_distingue_su_papel(nombre: str | None) -> bool:
    """Si el nombre que parece simple ya lo distingue lo que dice su papel: la posesión o el Jurado con su fecha.

    «DILIGENCIA DE POSESION - 02-05-1910», «DILIGENCIA DE POSESION - 21-06-1951
    - SIN DILIGENCIAR»: ``es_nombre_simple`` dice que la fecha sola no
    distingue -- verdad en una ceremonia de grado, donde la comparten cientos
    de diplomas --, pero en un libro de posesiones es el día en que alguien
    tomó su cargo. Las redes que escriben el PDF y su fila
    (``sin_nombre_simple``, ``_sin_asunto_simple``) no le añaden páginas de
    relleno; si se repite en la entrega, el repetido sí las lleva, el último
    recurso (UPD3859678, 2026-12-07: cuarenta «… - fecha - PAGINAS n-n»).
    """
    partes = _partes(nombre or "")
    if es_nombre_de_posesion(nombre):
        # La persona o el número de la diligencia la distinguen; el nombre sin
        # fecha desde el 2026-12-11, y en los de antes, también su día.
        return (
            partes[0] != NOMBRE_ILEGIBLE
            or partes[1].upper() != POSESION
            or bool(_FECHA_COMPLETA.match(partes[-1]))
        )
    return _propio_con_lo_del_papel(partes)


def _faltas_de_la_posesion(partes: Sequence[str]) -> list[FaltaAlEstandar]:
    """Lo que el papel no dejó leer en el esqueleto de la posesión: cada bloque vacío, su falta, a Revisión."""
    faltas: list[FaltaAlEstandar] = []
    if partes[0] == NOMBRE_ILEGIBLE:
        faltas.append(FaltaAlEstandar(SIN_ALUMNO, "la persona no se leyó en el papel: «NOMBRE ILEGIBLE»"))
    if len(partes) > 2 and partes[2] == CARGO_ILEGIBLE:
        faltas.append(FaltaAlEstandar(SIN_TITULO, "el cargo no se leyó en el papel: «CARGO ILEGIBLE»"))
    if partes[-1] == SIN_FECHA and partes[0] != SIN_DILIGENCIAR:
        # Los nombres de antes del 2026-12-11, que llevaban la fecha; el
        # formulario en blanco no tiene día: no le falta.
        faltas.append(FaltaAlEstandar(SIN_FECHA_EN_EL_NOMBRE, "ni el papel ni las vecinas dieron la fecha: «SIN FECHA»"))
    return faltas


def _paginas(paginas: tuple[int, int] | None) -> list[str]:
    return [f"PAGINAS {paginas[0]}-{paginas[1]}"] if paginas else []


def al_estandar_del_libro(
    nombre: str,
    *,
    tipo: str | None,
    libro: str | None,
    paginas: tuple[int, int] | None,
    conocidas: Collection[str] = (),
    del_papel: Sequence[str] = (),
) -> str:
    """El nombre fuera del estándar escrito con la forma verídica del libro; tal cual si ya cumple.

    ``del_papel`` es lo que la fila del PDF leyó en su papel y lo distingue --
    su fecha, su folio --: va antes que sus páginas, que sólo entran si el
    papel no dio nada.

    Nada se inventa: sólo se quita lo que no va -- el tratamiento, el rótulo
    ajeno -- y se pone lo que es verdad de todos los papeles del libro, su
    tipo, con lo leído que sí identifica el acta -- su persona, su cédula, su
    fecha -- y sus páginas, que siempre son verdad. Lo que ni así cumple, el
    libro y sus páginas. En su orden:

    * «DOCTORA PAULINA … - POSESION …» → «PAULINA … - POSESION …»;
    * «VICTOR SANCHEZ» en las posesiones → «VICTOR SANCHEZ - DILIGENCIA DE POSESION»;
    * «LISTA DE ALUMNOS - ALVEAR RAFAEL» en un libro de exámenes →
      «<EXAMEN> VARIOS ESTUDIANTES - ALVEAR RAFAEL»;
    * «ACTA DE GRADO - 18-08-1932 - PAGINAS 11-11» en las posesiones →
      «DILIGENCIA DE POSESION - 18-08-1932 - PAGINAS 11-11».
    """
    if fuera_del_estandar(nombre, tipo=tipo, conocidas=conocidas) is None:
        return nombre
    # Las partes tal cual, con su Ñ; las comprobaciones, sobre su forma plana.
    partes = [p.strip() for p in raiz_del_nombre(nombre).split(" - ") if p.strip()]
    planas = [_plano(p) for p in partes]
    if tratamiento := _TRATAMIENTO_DELANTE.match(planas[0]):
        quitar = len(partes[0].split()) - len(planas[0][tratamiento.end() :].split())
        partes[0] = " ".join(partes[0].split()[quitar:])
        planas[0] = _plano(partes[0])
    cabeza, resto, resto_plano = planas[0], partes[1:], planas[1:]
    titulos = [p for p in resto_plano if es_un_titulo(p)]
    no_de_grado = next((p for p in resto if _plano(p).startswith(TITULOS_QUE_NO_SON_DE_GRADO)), None)
    examen = tipo if tipo and not tipo.startswith(TITULOS_QUE_NO_SON_DE_GRADO) else None
    # Lo que el lector dio por un grado -- «ACTA DE GRADO - fecha», un título
    # como «FARMACEUTICO» al frente -- en un libro de exámenes es un examen
    # del libro: en el papel, el jurado, el alumno y sus materias (UPD3859683
    # hojas 80, 99, 100 y 102, 2026-12-07). Va con el examen del libro y su
    # fecha, no con el nombre del libro, que no lo ancla a nada; un alumno
    # suelto detrás no se toma por su examen de varios.
    dice_grado = cabeza.startswith(("ACTA DE GRADO", _CEREMONIA)) or es_un_titulo(cabeza)
    alumnos = [p for p, plano in zip(resto, resto_plano, strict=True) if _es_alumno(plano, conocidas) and not es_un_titulo(plano)]
    candidatos: list[str] = []
    if tipo and tipo.startswith("DILIGENCIA DE POSESION") and _es_alumno(cabeza, conocidas):
        # La persona de un libro de posesiones, con el esqueleto único (2026-12-10):
        # «VICTOR SANCHEZ» → «VICTOR SANCHEZ - POSESION - CARGO ILEGIBLE - fecha».
        from .esqueleto_de_nombres import nombre_de_la_posesion

        cargo = next((p for p in resto_plano if p.startswith(TITULOS_QUE_NO_SON_DE_GRADO)), None)
        candidatos.append(nombre_de_la_posesion(partes[0], cargo))
    if _es_alumno(cabeza, conocidas) and not cabeza.startswith(COLECTIVA):
        candidatos.append(" - ".join([partes[0], *(resto if titulos else [*([tipo] if tipo else []), *resto])]))
    if examen and alumnos and not no_de_grado and (not dice_grado or cabeza.startswith(COLECTIVA)):
        # El examen de varios con su primer alumno, como el bloque estándar (2026-12-03).
        candidatos.append(f"{examen} {VARIOS_ESTUDIANTES} - {alumnos[0]}")
    lo_que_identifica = [p for p in resto_plano if _FECHA_O_CEDULA.match(p) or p.startswith(("FOLIO ", SIN_DILIGENCIAR))]
    # Las páginas sólo cuando el papel no da nada más: «POSESION DEL CARGO DE
    # PROFESOR - 22-09-1936 - PAGINAS 15-15» no es un nombre lógico (el
    # operador, 2026-12-07: «todo debería estar anclado al papel»).
    de_relleno = lo_que_identifica or [_plano(d) for d in del_papel if d] or _paginas(paginas)
    if propio := no_de_grado or tipo:
        candidatos.append(" - ".join([propio, *de_relleno]))
    if libro:
        libro_raiz = re.sub(r"\.pdf$", "", re.split(r"[\\/]", libro)[-1], flags=re.IGNORECASE).strip()
        candidatos.append(" - ".join([libro_raiz.upper(), *de_relleno]))
    for candidato in candidatos:
        if fuera_del_estandar(candidato, tipo=tipo, conocidas=conocidas) is None:
            return candidato
    return candidatos[-1] if candidatos else nombre


def sin_alumnos_no_creibles(
    nombre: str,
    *,
    conocidas: Collection[str] = (),
    del_papel: Sequence[str] = (),
    paginas: tuple[int, int] | None = None,
) -> str:
    """El nombre de varios sin lo que ocupa el lugar de un alumno y no es una persona; tal cual si no es de varios.

    El operador, 2026-12-09: «todo lo que lleve nombre esté validado, que sí
    pertenece a una persona y es en realidad un nombre». «SEGUNDO PREPARATORIO
    VARIOS ESTUDIANTES - EXAMEN PREPARATORIO - DE VILLAMAR» (UPD3859683 hoja 30)
    se medía «alumno no creíble» y se escribía igual. Se quita; si no queda
    ningún alumno, lo que el papel dice del acta -- su fecha, su folio -- y,
    si nada, sus páginas: «SEGUNDO PREPARATORIO VARIOS ESTUDIANTES - 06-06-1914».
    """
    partes = [p.strip() for p in raiz_del_nombre(nombre).split(" - ") if p.strip()]
    if not partes:
        return nombre
    cabeza = _plano(partes[0])
    if not (cabeza.startswith(COLECTIVA) or VARIOS_ESTUDIANTES in cabeza):
        return nombre

    def en_el_lugar_del_alumno(parte: str) -> bool:
        plano = _plano(parte)
        return not (_DEL_IDENTIFICADOR.match(plano) or _FECHA_O_CEDULA.match(plano) or es_un_titulo(plano))

    def creible(parte: str) -> bool:
        plano = _plano(parte)
        return (VARIOS_ESTUDIANTES in cabeza and bool(re.search(r"\d", plano))) or _es_alumno(plano, conocidas)

    def repite_el_tipo(parte: str) -> bool:
        # «SEGUNDO PREPARATORIO VARIOS ESTUDIANTES - EXAMEN PREPARATORIO»: el
        # examen ya lo dice la cabeza.
        return all(palabra in cabeza.split() or palabra in ("EXAMEN", "DE", "GRADO") for palabra in _plano(parte).split())

    quedan = [
        partes[0],
        *(p for p in partes[1:] if (not en_el_lugar_del_alumno(p) or creible(p)) and not repite_el_tipo(p)),
    ]
    if quedan == partes:
        return nombre
    if not any(en_el_lugar_del_alumno(p) for p in quedan[1:]) and not any(re.search(r"\d", _plano(p)) for p in quedan[1:]):
        propio = [d for d in del_papel if d and _plano(d) not in map(_plano, quedan)]
        quedan += propio[:1] or _paginas(paginas)
    return " - ".join(quedan)


def faltas_del_margen(nombre: str, conocidas: Collection[str] = ()) -> list[FaltaAlEstandar]:
    """Lo que el margen de error no deja pasar en el nombre de ningún PDF, de cualquier ruta (2026-12-11).

    * Una palabra que no existe y que, con la «z» final que la mano deja
      leer «r», «s» o «x», sí existe (``revision_de_nombres.apellido_reparado``):
      «FERNANDER» es FERNANDEZ. Sin la lista de nombres conocidos no se mide.
    * «SIN NUMERO»: el número de la resolución no se leyó ni lo dio la serie.

    No renombra: va a Revisión con su motivo, para que nada salga en silencio.
    """
    from .historia_academica import plano as sin_tildes
    from .revision_de_nombres import apellido_reparado

    faltas: list[FaltaAlEstandar] = []
    if conocidas:
        for palabra in dict.fromkeys(re.findall(r"[A-ZÑ]{5,}", (nombre or "").upper())):
            if (buena := apellido_reparado(palabra, conocidas)) is not None:
                faltas.append(
                    FaltaAlEstandar(
                        PALABRA_QUE_NO_EXISTE,
                        f"«{palabra}» no existe y «{buena}» sí: la «z» final a mano se lee «r», «s» o «x»",
                    )
                )
    if re.search(r"\bSIN\s+NUMERO\b", sin_tildes(nombre or "")):
        faltas.append(FaltaAlEstandar(SIN_NUMERO_LEGIBLE, "el número no se leyó ni lo da la serie: revíselo en el papel"))
    return faltas


def faltas_del_nombre(
    nombre: str,
    *,
    de_grado: bool,
    del_libro: Collection[str] = (),
    conocidas: Collection[str] = (),
    anios: tuple[int, int] | None = None,
    tipo: str | None = None,
) -> list[FaltaAlEstandar]:
    """Lo que el nombre de un PDF no cumple del estándar; vacío si cumple.

    ``de_grado`` dice que el PDF es un acta de grado o de examen de un libro de
    actas, que lleva su alumno y su título. ``del_libro`` son los títulos que
    confieren las demás actas del libro (``titulos_del_libro``). ``anios``, los
    que dice cubrir el nombre del libro (``rango_de_anios_del_nombre``);
    ``tipo``, el de todos sus papeles (``tipo_del_libro``).
    """
    partes = _partes(nombre)
    if not partes:
        return [FaltaAlEstandar(GENERICO, "el PDF no tiene nombre")]
    faltas: list[FaltaAlEstandar] = _faltas_de_forma(partes, conocidas, de_la_persona=False)
    cabeza = partes[0]
    if es_nombre_de_posesion(nombre):
        if not lo_distingue_su_papel(nombre):
            faltas.append(FaltaAlEstandar(GENERICO, "ni la persona ni la fecha distinguen a este PDF de otro"))
        faltas.extend(_fechas_fuera_del_libro(partes, anios))
        return [*faltas, *_faltas_de_la_posesion(partes)]
    if _prohibida(cabeza, nombre, conocidas):
        faltas.append(FaltaAlEstandar(PROHIBIDO, f"«{cabeza}» no es un nombre: nunca va al frente"))
    elif es_nombre_simple(nombre) and not _propio_con_lo_del_papel(partes):
        faltas.append(FaltaAlEstandar(GENERICO, "nada en el nombre distingue a este PDF de otro"))
    # La fecha que no cabe en los años del libro es una mala lectura: «13-05-1904»
    # en el de 1913-1928, donde el papel dice «treinta de mayo de 1924»
    # (UPD3859683 pág. 232, 2026-12-07). Un dato dudoso no va callado.
    faltas.extend(_fechas_fuera_del_libro(partes, anios))
    if not de_grado:
        return faltas
    if motivo := fuera_del_estandar(nombre, tipo=tipo, conocidas=conocidas):
        faltas.append(FaltaAlEstandar(FUERA_DEL_ESTANDAR, motivo))
    titulos = [parte for parte in partes if es_un_titulo(parte)]
    for titulo in titulos:
        if titulo_canonico(titulo, del_libro):
            faltas.append(FaltaAlEstandar(TITULO_CON_RESTOS, f"el título lleva pegado lo que sigue en la frase: «{titulo}»"))
        elif completo := titulo_incompleto(titulo, del_libro):
            faltas.append(FaltaAlEstandar(TITULO_INCOMPLETO, f"el título quedó cortado: «{titulo}» es «{completo}»"))
    if any(f.regla in (TITULO_CON_RESTOS, TITULO_INCOMPLETO) for f in faltas):
        # Del título que acaba en «LOS» o en «Y» habla su falta, más precisa: un solo aviso por lo mismo.
        faltas = [f for f in faltas if f.regla != CONECTOR_AL_FINAL]
    # Lo que va detrás del tipo y no es ni el identificador ni el título: los alumnos.
    sin_identificador = [cabeza, *(p for p in partes[1:] if not _DEL_IDENTIFICADOR.match(p) and not es_un_titulo(p))]
    if cabeza.startswith(COLECTIVA):
        alumnos = [p for p in sin_identificador[1:] if not re.fullmatch(r"\d{1,2}-\d{1,2}-\d{4}", p)]
        if not alumnos:
            faltas.append(FaltaAlEstandar(SIN_ALUMNO, "el acta colectiva sin ningún alumno anclado en el papel"))
        for alumno in alumnos:
            if not _es_alumno(alumno, conocidas):
                faltas.append(FaltaAlEstandar(ALUMNO_NO_CREIBLE, f"«{alumno}» no es el nombre de un alumno"))
        if not titulos:
            faltas.append(FaltaAlEstandar(SIN_TITULO, "el acta colectiva sin el título que confiere"))
        return faltas
    if VARIOS_ESTUDIANTES in cabeza:
        alumnos = sin_identificador[1:]
        if not alumnos:
            faltas.append(FaltaAlEstandar(SIN_ALUMNO, "el examen de varios sin ningún alumno anclado en el papel"))
        for alumno in alumnos:
            if not re.search(r"\d", alumno) and not _es_alumno(alumno, conocidas):
                faltas.append(FaltaAlEstandar(ALUMNO_NO_CREIBLE, f"«{alumno}» no es el nombre de un alumno"))
        return faltas
    if cabeza.startswith(_ROTULOS_QUE_NO_VAN_DELANTE) and any(_es_alumno(p, conocidas) for p in partes[1:]):
        faltas.append(FaltaAlEstandar(FORMA_AJENA, f"«{cabeza}» va delante del alumno: el estándar es «NOMBRE - TITULO»"))
        return faltas
    if _es_alumno(cabeza, conocidas):
        if not titulos:
            faltas.append(FaltaAlEstandar(SIN_TITULO, "el alumno sin el título que confiere el acta"))
        return faltas
    if SIN_DILIGENCIAR in partes:
        # La diligencia que el papel dejó en blanco no es de nadie: no le falta persona.
        return faltas
    if not any(f.regla in SIN_IDENTIFICADOR for f in faltas):
        # Ni alumno ni nada prohibido: el identificador del acta, válido pero sin alumno.
        faltas.append(FaltaAlEstandar(SIN_ALUMNO, "el acta sin ningún alumno anclado en el papel: va por su identificador"))
    return faltas


def repetidos(nombres: Mapping[int, str]) -> set[int]:
    """Las sesiones cuyo nombre lleva también otro PDF del libro: ninguno de ellos es un identificador único."""
    cuenta = Counter(_plano(raiz_del_nombre(nombre)) for nombre in nombres.values())
    return {orden for orden, nombre in nombres.items() if cuenta[_plano(raiz_del_nombre(nombre))] > 1}


@dataclass(frozen=True, slots=True)
class CumplimientoDelLibro:
    """Lo que mide el agente del estándar en un libro: cuántos cumplen y qué falta en los demás."""

    total: int
    cumplen: int
    #: Por regla, cuántos PDF la incumplen.
    por_regla: Mapping[str, int]
    #: Por PDF que no cumple, sus motivos.
    faltas: Mapping[str, tuple[str, ...]]

    @property
    def porcentaje(self) -> float:
        return round(100 * self.cumplen / self.total, 1) if self.total else 100.0

    def as_dict(self) -> dict[str, object]:
        return {
            "total": self.total,
            "cumplen": self.cumplen,
            "porcentaje": self.porcentaje,
            "por_regla": dict(self.por_regla),
            "faltas": {nombre: list(motivos) for nombre, motivos in self.faltas.items()},
        }


def cumplimiento_del_libro(
    nombres: Sequence[str],
    *,
    de_grado: Sequence[bool],
    conocidas: Collection[str] = (),
    titulos: Sequence[str | None] = (),
    anios: tuple[int, int] | None = None,
    tipo: str | None = None,
) -> CumplimientoDelLibro:
    """El estándar medido sobre los nombres de los PDF de un libro, en su orden."""
    del_libro = titulos_del_libro(titulos)
    repetido = repetidos(dict(enumerate(nombres)))
    por_regla: Counter[str] = Counter()
    faltas: dict[str, tuple[str, ...]] = {}
    cumplen = 0
    for orden, (nombre, es_de_grado) in enumerate(zip(nombres, de_grado, strict=True)):
        suyas = faltas_del_nombre(
            nombre, de_grado=es_de_grado, del_libro=del_libro, conocidas=conocidas, anios=anios, tipo=tipo
        )
        if orden in repetido:
            suyas.append(FaltaAlEstandar(REPETIDO, "otro PDF del libro se llama igual"))
        if not suyas:
            cumplen += 1
            continue
        por_regla.update({falta.regla for falta in suyas})
        faltas[nombre] = tuple(falta.motivo for falta in suyas)
    return CumplimientoDelLibro(len(nombres), cumplen, dict(por_regla), faltas)


# -- la entrega de cualquier habilidad -----------------------------------------
#
# El operador, 2026-12-07: «aplícalo para todo UdeC, para todo Afinia, para
# todas las habilidades… obliga a que antes de entregarme los documentos el bot
# se asegure de que sí se cumple el estándar». Lo que vale para cualquier PDF
# que se entrega, sea de la habilidad que sea; lo propio de cada una -- el
# alumno y su título en las actas, el RE en la correspondencia -- lo revisan
# su agente y su auditoría.

MINUSCULAS = "minusculas"

#: Lo que nunca es el nombre de un documento: ni solo ni al frente
#: (``ningun-documento-sin-nombre``, ``identificador-unico-en-el-nombre``).
_NOMBRES_PROHIBIDOS = frozenset({"DOCUMENTO", "NO SE", "ANEXO", "SIN NOMBRE", "SIN TITULO"})
#: El orden de la correspondencia por mes, «2026-05_», y el RE detrás del tipo.
_MES_DELANTE = re.compile(r"^\d{4}-\d{2}_")
_RE_DETRAS = re.compile(r"[\s\-]+RE\s*\d+$")


def _es_un_pdf(archivo: str) -> bool:
    return str(archivo or "").lower().endswith(".pdf")


def faltas_del_archivo(
    archivo: str,
    *,
    de_la_universidad: bool,
    conocidas: Collection[str] = (),
    del_libro: Collection[str] = (),
    anios: tuple[int, int] | None = None,
) -> list[FaltaAlEstandar]:
    """Lo que el nombre de un PDF entregado no cumple del reglamento (``REGLAMENTO``); vacío si cumple.

    Para todos: el nombre en mayúsculas (``nombres-de-archivo-en-mayusculas``)
    y nunca «DOCUMENTO», «NO SÉ», «ANEXO» ni «CEREMONIA DE GRADO» por nombre.
    Para las habilidades de la Universidad, además: nada de un nombre simple
    (``es_nombre_simple``), ni la persona sola, ni lo que no es una persona en
    su lugar, ni un nombre cortado en un conector o con el título a medias
    (``del_libro``, los títulos de la entrega), ni una fecha fuera de los años
    del libro (``anios``). ``conocidas``, los nombres y apellidos que se saben:
    PAZ o BOLIVAR en un nombre son de una persona.
    """
    # El acta de grado en su forma nueva se mide en la de siempre (``_partes``).
    raiz = _interno(_MES_DELANTE.sub("", raiz_del_nombre(archivo)))
    if not raiz:
        return [FaltaAlEstandar(GENERICO, "el PDF no tiene nombre")]
    faltas: list[FaltaAlEstandar] = []
    if re.search(r"[a-zñáéíóú]", raiz):
        faltas.append(FaltaAlEstandar(MINUSCULAS, "el nombre no va en mayúsculas"))
    # La cabeza del nombre: lo que va antes del primer « - »; en la
    # correspondencia, el tipo escrito con guiones y sin su RE,
    # «DERECHO-DE-PETICION-RE123» (``kind_fragment``).
    if " - " in raiz:
        cabeza = _plano(raiz.split(" - ", 1)[0])
    else:
        cabeza = _plano(_RE_DETRAS.sub("", raiz).replace("-", " "))
    if _prohibida(cabeza, archivo, conocidas):
        faltas.append(FaltaAlEstandar(PROHIBIDO, f"«{cabeza}» no es el nombre de un documento"))
    elif de_la_universidad and es_nombre_simple(archivo, conocidas) and not lo_distingue_su_papel(raiz):
        # Lo que su papel ya distingue no es genérico: la posesión con su
        # persona, el acta de un órgano o el examen con el día entero -- «ACTA -
        # CONSEJO DIRECTIVO - 17-01-1950», «EXAMEN PREPARATORIO - 21-04-1955» --
        # (2026-12-09). La misma vara que ``pdf_con_nombre_simple``: sólo con la
        # de la posesión, la auditoría de la carpeta 13 contaba 266 genéricos
        # que la otra cuenta daba por buenos (2026-12-15).
        faltas.append(FaltaAlEstandar(GENERICO, "nada en el nombre distingue a este PDF de otro"))
    # El margen de error, sobre cada PDF de cualquier ruta (2026-12-11).
    faltas.extend(faltas_del_margen(raiz, conocidas))
    if not de_la_universidad:
        return faltas
    partes = _partes(archivo)
    if es_nombre_de_posesion(raiz):
        # El esqueleto de la posesión: cada bloque que el papel no dejó leer, su falta.
        faltas.extend(_faltas_de_la_posesion(partes))
    faltas.extend(_faltas_de_forma(partes, conocidas, de_la_persona=True))
    faltas.extend(_fechas_fuera_del_libro(partes, anios))
    for titulo in (p for p in partes if es_un_titulo(p)):
        if completo := titulo_incompleto(titulo, del_libro):
            faltas.append(FaltaAlEstandar(TITULO_INCOMPLETO, f"el título quedó cortado: «{titulo}» es «{completo}»"))
    if partes and (partes[0].startswith(COLECTIVA) or VARIOS_ESTUDIANTES in partes[0]):
        faltas.extend(
            falta
            for falta in faltas_del_nombre(archivo, de_grado=True, conocidas=conocidas)
            if falta.regla == ALUMNO_NO_CREIBLE
        )
    if any(f.regla == TITULO_INCOMPLETO for f in faltas):
        faltas = [f for f in faltas if f.regla != CONECTOR_AL_FINAL]
    return faltas


#: Lo que abre el nombre de un documento que no es el de una persona: su tipo,
#: su número o su libro. Detrás de él no se busca una persona.
_CABEZA_DE_DOCUMENTO = re.compile(
    r"^(?:ACTA|ACTAS|COPIA|EXAMEN|EXAMENES|LISTA|PORTADA|RESOLUCION|DILIGENCIA|POSESION|CEREMONIA|CONSTANCIA"
    r"|CERTIFICAD\w*|CALIFICACION\w*|DIPLOMA|HISTORIA|NOMINA\w*|PRIMER|SEGUNDO|TERCER|CUARTO|QUINTO|SEXTO"
    r"|SEPTIMO|OCTAVO|UPD\d*|PAGINAS?|FOLIOS?|SOLICITUD|CARTA|OFICIO|MATRICULA|REGISTRO|LIBRO|INDICE|RELACION"
    r"|PROMOCION|AUTORIZACION|PAZ Y SALVO|RECIBO|DOCUMENTO|SIN)\b"
)


def _faltas_de_forma(partes: Sequence[str], conocidas: Collection[str], *, de_la_persona: bool) -> list[FaltaAlEstandar]:
    """Lo que la forma del nombre no cumple, sea de la ruta que sea: el conector al final y la persona sola.

    Con ``de_la_persona``, además, lo que va en el lugar de la persona --
    delante de su título -- y no es una persona: «SILVA LUEGO - DOCTOR EN
    MEDICINA Y CIRUGIA». El operador, 2026-12-09: «que todo lo que lleve
    nombre esté validado, que sí pertenece al nombre de una persona», y «que
    todos los documentos tengan la misma regla, el mismo estándar».
    """
    from .titulo_impreso import CONECTORES

    faltas: list[FaltaAlEstandar] = []
    if not partes:
        return faltas
    palabras = partes[-1].split()
    if palabras and palabras[-1] in CONECTORES:
        faltas.append(FaltaAlEstandar(CONECTOR_AL_FINAL, f"el nombre acaba en «{palabras[-1]}»: quedó cortado"))
    cabeza = partes[0]
    if una_vez(cabeza) != cabeza or (de_la_persona and _en_el_lugar_de_la_persona(partes) and mas_de_una_persona(cabeza)):
        # Una persona, una vez (2026-12-09): el nombre repetido, en cualquier
        # ruta; en la Universidad, además, el alumno con su padre y el oficio.
        faltas.append(FaltaAlEstandar(MAS_DE_UNA_PERSONA, f"«{cabeza}» trae más de una persona o repetida"))
        return faltas
    if len(partes) == 1 and _es_alumno(cabeza, conocidas):
        faltas.append(FaltaAlEstandar(PERSONA_SOLA, f"«{cabeza}» sola: el nombre no dice qué documento es"))
    elif (
        de_la_persona
        and len(partes) >= 2
        and _en_el_lugar_de_la_persona(partes)
        and any(es_un_titulo(p) for p in partes[1:])
        and not _es_alumno(cabeza, conocidas)
    ):
        faltas.append(FaltaAlEstandar(ALUMNO_NO_CREIBLE, f"«{cabeza}» no es el nombre de una persona"))
    return faltas


def _en_el_lugar_de_la_persona(partes: Sequence[str]) -> bool:
    """Si la cabeza del nombre es el sitio de una persona: ni un número, ni la cabeza de un documento, ni un título."""
    cabeza = partes[0]
    return (
        not re.search(r"\d", cabeza)
        and not _CABEZA_DE_DOCUMENTO.match(cabeza)
        and not (es_un_titulo(cabeza) and empieza_por_su_grado(cabeza))
    )


def faltas_de_la_forma(nombre: str, conocidas: Collection[str] = ()) -> list[FaltaAlEstandar]:
    """Lo que la forma de un nombre o de un asunto no cumple: el conector al final y la persona sola."""
    return _faltas_de_forma(_partes(nombre), conocidas, de_la_persona=False)


def _fechas_fuera_del_libro(partes: Sequence[str], anios: tuple[int, int] | None) -> list[FaltaAlEstandar]:
    """Las fechas del nombre que no caben en los años del libro, con su holgura: una mala lectura no va callada."""
    if anios is None:
        return []
    return [
        FaltaAlEstandar(FECHA_FUERA_DEL_LIBRO, f"la fecha «{parte}» no cabe en los años del libro ({anios[0]}-{anios[1]})")
        for parte in partes
        if (fecha := _FECHA_DEL_NOMBRE.match(parte))
        and not anios[0] - HOLGURA_DE_LOS_ANIOS <= int(fecha.group(1)) <= anios[1] + HOLGURA_DE_LOS_ANIOS
    ]


_LAS_PAGINAS = re.compile(r"^PAGINAS \d+-\d+$")


def _paginas_de_relleno(pdfs: Sequence[str]) -> set[int]:
    """Los PDF con «PAGINAS a-b» que el papel ya distingue: sin las páginas no se repiten con ningún otro."""
    sin_paginas = [" - ".join(p for p in _partes(a) if not _LAS_PAGINAS.match(p)) for a in pdfs]
    cuenta = Counter(sin_paginas)
    return {
        orden
        for orden, archivo in enumerate(pdfs)
        if any(_LAS_PAGINAS.match(p) for p in _partes(archivo))
        and cuenta[sin_paginas[orden]] == 1
        and lo_distingue_su_papel(sin_paginas[orden])
    }


#: Desde cuántas posesiones se juzga si el libro numera sus diligencias, y qué
#: parte de ellas tiene que traer su número para que el que falta sea una mala
#: lectura y no el papel. Medido el 2026-12-15: UPD3859677, que numera, trae su
#: número en el 88 %; los cuatro libros de la caja 00C003270, que no numeran, en
#: el 0 al 6 % (los 7 de 3678 son los miembros de un jurado, su propia serie).
POSESIONES_PARA_JUZGAR_EL_LIBRO = 10
PARTE_NUMERADA_DE_UN_LIBRO_QUE_NUMERA = 0.2
_POSESION_CON_NUMERO = re.compile(r"^POSESION NO\.? ?\S+$")


def libro_que_no_numera_sus_posesiones(archivos: Sequence[str]) -> bool:
    """Si las posesiones de la entrega son de un libro que no numera sus diligencias.

    «En la ciudad de Cartagena, a los diez días del mes de Febrero de 1921,
    compareció…»: las posesiones de 1921-1936 (UPD3859675) no llevan «Diligencia
    de Posesión No.»; el número de la esquina es el folio. Allí «POSESION SIN
    NUMERO» es la verdad del papel, no un número que no se leyó (la decisión D
    del libro de posesiones uniforme, 2026-12-14, lo manda a Revisión pensando
    en el libro que sí numera). Sin posesiones bastantes no se juzga: ``False``.
    """
    posesiones = [_interno(raiz) for raiz in map(raiz_del_nombre, archivos) if es_nombre_de_posesion(raiz)]
    if len(posesiones) < POSESIONES_PARA_JUZGAR_EL_LIBRO:
        return False
    con_numero = sum(1 for raiz in posesiones if _POSESION_CON_NUMERO.match(_plano(raiz.split(" - ")[1])))
    return con_numero < PARTE_NUMERADA_DE_UN_LIBRO_QUE_NUMERA * len(posesiones)


def cumplimiento_de_la_entrega(
    archivos: Sequence[str],
    *,
    de_la_universidad: bool,
    conocidas: Collection[str] = (),
    anios: tuple[int, int] | None = None,
) -> CumplimientoDelLibro:
    """El estándar común medido sobre los PDF que entrega un trabajo; lo que no es PDF no cuenta.

    En la Universidad, además, ningún nombre repetido: dos PDF que se llaman
    igual salvo el «-P3» del choque no tienen un identificador único. En la
    correspondencia sí se repiten -- dos «RECLAMO» sin RE -- y eso lo dice la
    auditoría de los radicados, con su motivo.
    """
    pdfs = [str(a) for a in archivos if _es_un_pdf(str(a))]
    sin_numeros = de_la_universidad and libro_que_no_numera_sus_posesiones(pdfs)
    repetido = repetidos(dict(enumerate(pdfs))) if de_la_universidad else set()
    relleno = _paginas_de_relleno(pdfs) if de_la_universidad else set()
    # Los títulos de la entrega: con ellos se ve el cortado, «DOCTOR EN MEDICINA» de «… Y CIRUGIA».
    del_libro = titulos_del_libro([p for a in pdfs for p in _partes(a) if es_un_titulo(p)]) if de_la_universidad else []
    por_regla: Counter[str] = Counter()
    faltas: dict[str, tuple[str, ...]] = {}
    cumplen = 0
    for orden, archivo in enumerate(pdfs):
        suyas = faltas_del_archivo(
            archivo, de_la_universidad=de_la_universidad, conocidas=conocidas, del_libro=del_libro, anios=anios
        )
        if sin_numeros and es_nombre_de_posesion(raiz_del_nombre(archivo)):
            # «POSESION SIN NUMERO» es lo que dice el papel de un libro que no
            # numera sus diligencias: no hay número que revisar.
            suyas = [falta for falta in suyas if falta.regla != SIN_NUMERO_LEGIBLE]
        if orden in repetido:
            suyas.append(FaltaAlEstandar(REPETIDO, "otro PDF de la entrega se llama igual"))
        if orden in relleno:
            suyas.append(FaltaAlEstandar(PAGINAS_DE_RELLENO, "las páginas sobran: lo que dice el papel ya lo distingue"))
        if not suyas:
            cumplen += 1
            continue
        por_regla.update({falta.regla for falta in suyas})
        nombre = re.split(r"[\/]", archivo)[-1]
        faltas[nombre] = tuple(falta.motivo for falta in suyas)
    return CumplimientoDelLibro(len(pdfs), cumplen, dict(por_regla), faltas)


# -- el reglamento -------------------------------------------------------------
#
# El operador, 2026-12-09: «necesito un sistema centralizado a nivel de reglas,
# para que no se nos escape ni un solo error». Cada regla del estándar de
# nombres, en un solo lugar: lo que exige, a qué alcanza y un nombre que la
# cumple y otro que no. Una prueba recorre el catálogo con sus ejemplos
# (``test_estandar_de_nombres.TestElReglamento``): una regla que deja de medir
# lo que dice rompe la prueba.


@dataclass(frozen=True, slots=True)
class ReglaDelEstandar:
    """Una regla del estándar de nombres, como la lee el operador."""

    regla: str
    exige: str
    #: «todas» (cualquier habilidad), «universidad» (las de la UdeC) o «entrega»
    #: (se mide entre los PDF de un mismo trabajo).
    alcance: str
    cumple: str = ""
    falla: str = ""


REGLAMENTO: tuple[ReglaDelEstandar, ...] = (
    ReglaDelEstandar(MINUSCULAS, "el nombre va en mayúsculas", "todas", "TOMAS LARA PINO - MEDICO", "Tomas Lara - Medico"),
    ReglaDelEstandar(
        PROHIBIDO, "nunca «DOCUMENTO», «ANEXO», «SIN NOMBRE» ni «CEREMONIA DE GRADO» solos", "todas", "", "DOCUMENTO"
    ),
    ReglaDelEstandar(GENERICO, "algo en el nombre lo distingue de otro PDF", "universidad", "", "ACTA DE GRADO"),
    ReglaDelEstandar(REPETIDO, "ningún otro PDF de la entrega se llama igual", "entrega"),
    ReglaDelEstandar(
        PERSONA_SOLA,
        "la persona nunca va sola: detrás, su título o lo que es el papel",
        "universidad",
        "TOMAS LARA PINO - DOCTOR EN MEDICINA Y CIRUGIA",
        "TOMAS LARA PINO",
    ),
    ReglaDelEstandar(
        MAS_DE_UNA_PERSONA,
        "una persona, una vez: ni el nombre repetido ni el alumno con su padre",
        "universidad",
        "LARA PINO TOMAS - MEDICINA",
        "LARA PINO TOMAS LARA PINO TOMAS - MEDICINA",
    ),
    ReglaDelEstandar(
        ALUMNO_NO_CREIBLE,
        "lo que va en el lugar de la persona es una persona entera",
        "universidad",
        "CUARTO PREPARATORIO VARIOS ESTUDIANTES - TOMAS LARA PINO",
        "CUARTO PREPARATORIO VARIOS ESTUDIANTES - DE",
    ),
    ReglaDelEstandar(
        CONECTOR_AL_FINAL,
        "el nombre no acaba en «DE», «Y», «DEL»…: no quedó cortado",
        "universidad",
        "TOMAS LARA PINO - DOCTOR EN MEDICINA Y CIRUGIA",
        "TOMAS LARA PINO - DOCTOR EN MEDICINA Y",
    ),
    ReglaDelEstandar(TITULO_INCOMPLETO, "el título entero, como lo dicen las demás actas", "entrega"),
    ReglaDelEstandar(PAGINAS_DE_RELLENO, "las páginas sólo si el papel no lo distingue", "entrega"),
    ReglaDelEstandar(FECHA_FUERA_DEL_LIBRO, "la fecha cabe en los años del libro", "entrega"),
    ReglaDelEstandar(FORMA_AJENA, "el alumno primero: «NOMBRE - TITULO»", "libro de actas"),
    ReglaDelEstandar(SIN_TITULO, "el acta de grado con el título que confiere", "libro de actas"),
    ReglaDelEstandar(TITULO_CON_RESTOS, "el título sin la frase pegada", "libro de actas"),
    ReglaDelEstandar(SIN_ALUMNO, "el acta con su alumno; si no se ancló, por su identificador y a Revisión", "libro de actas"),
    ReglaDelEstandar(FUERA_DEL_ESTANDAR, "una forma del estándar del tipo del libro", "libro de actas"),
    ReglaDelEstandar(
        SIN_FECHA_EN_EL_NOMBRE,
        "el esqueleto «QUIÉN - QUÉ ES - DETALLE - DD-MM-AAAA» lleva siempre su fecha",
        "libro de actas",
        "TOMAS LARA PINO - POSESION - PROFESOR TITULAR DE FISIOLOGIA - 04-08-1921",
        "TOMAS LARA PINO - POSESION - PROFESOR TITULAR DE FISIOLOGIA - SIN FECHA",
    ),
    ReglaDelEstandar(
        PALABRA_QUE_NO_EXISTE,
        "ninguna palabra que no existe cuando su forma en «-Z» sí: «FERNANDER» es FERNANDEZ",
        "todas",
    ),
    ReglaDelEstandar(
        SIN_NUMERO_LEGIBLE,
        "el número de la resolución, leído en el papel; «SIN NUMERO» va a Revisión",
        "todas",
        "RESOLUCION 001-1962",
        "RESOLUCION SIN NUMERO-1962",
    ),
)
