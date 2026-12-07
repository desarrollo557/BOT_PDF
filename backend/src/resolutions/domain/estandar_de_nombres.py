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
    es_nombre_de_persona,
    es_un_titulo,
)
from .nombre_con_identificador import es_nombre_simple, raiz_del_nombre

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
#: Lo que nunca va al frente de un nombre (2026-11-28).
_CABEZAS_PROHIBIDAS = ("CEREMONIA DE GRADO", "DOCUMENTO")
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


def _partes(nombre: str) -> list[str]:
    return [parte.strip() for parte in _plano(raiz_del_nombre(nombre)).split(" - ") if parte.strip()]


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
    return _propio_con_lo_del_papel(_partes(nombre or ""))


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
    faltas: list[FaltaAlEstandar] = []
    cabeza = partes[0]
    if _prohibida(cabeza, nombre):
        faltas.append(FaltaAlEstandar(PROHIBIDO, f"«{cabeza}» no es un nombre: nunca va al frente"))
    elif es_nombre_simple(nombre) and not _propio_con_lo_del_papel(partes):
        faltas.append(FaltaAlEstandar(GENERICO, "nada en el nombre distingue a este PDF de otro"))
    if anios is not None:
        # La fecha que no cabe en los años del libro es una mala lectura: «13-05-1904»
        # en el de 1913-1928, donde el papel dice «treinta de mayo de 1924»
        # (UPD3859683 pág. 232, 2026-12-07). Un dato dudoso no va callado.
        for parte in partes:
            if (fecha := _FECHA_DEL_NOMBRE.match(parte)) and not (
                anios[0] - HOLGURA_DE_LOS_ANIOS <= int(fecha.group(1)) <= anios[1] + HOLGURA_DE_LOS_ANIOS
            ):
                faltas.append(
                    FaltaAlEstandar(
                        FECHA_FUERA_DEL_LIBRO, f"la fecha «{parte}» no cabe en los años del libro ({anios[0]}-{anios[1]})"
                    )
                )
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


def faltas_del_archivo(archivo: str, *, de_la_universidad: bool, conocidas: Collection[str] = ()) -> list[FaltaAlEstandar]:
    """Lo que el nombre de un PDF entregado no cumple del estándar común; vacío si cumple.

    Para todos: el nombre en mayúsculas (``nombres-de-archivo-en-mayusculas``)
    y nunca «DOCUMENTO», «NO SÉ», «ANEXO» ni «CEREMONIA DE GRADO» por nombre.
    Para las habilidades de la Universidad, además, nada de un nombre simple:
    lo que nada distingue de otro PDF (``es_nombre_simple``). ``conocidas``, los
    nombres y apellidos que se saben: PAZ o BOLIVAR en un nombre son de una persona.
    """
    raiz = _MES_DELANTE.sub("", raiz_del_nombre(archivo))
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
    elif de_la_universidad and es_nombre_simple(archivo, conocidas):
        faltas.append(FaltaAlEstandar(GENERICO, "nada en el nombre distingue a este PDF de otro"))
    return faltas


def cumplimiento_de_la_entrega(
    archivos: Sequence[str], *, de_la_universidad: bool, conocidas: Collection[str] = ()
) -> CumplimientoDelLibro:
    """El estándar común medido sobre los PDF que entrega un trabajo; lo que no es PDF no cuenta.

    En la Universidad, además, ningún nombre repetido: dos PDF que se llaman
    igual salvo el «-P3» del choque no tienen un identificador único. En la
    correspondencia sí se repiten -- dos «RECLAMO» sin RE -- y eso lo dice la
    auditoría de los radicados, con su motivo.
    """
    pdfs = [str(a) for a in archivos if _es_un_pdf(str(a))]
    repetido = repetidos(dict(enumerate(pdfs))) if de_la_universidad else set()
    por_regla: Counter[str] = Counter()
    faltas: dict[str, tuple[str, ...]] = {}
    cumplen = 0
    for orden, archivo in enumerate(pdfs):
        suyas = faltas_del_archivo(archivo, de_la_universidad=de_la_universidad, conocidas=conocidas)
        if orden in repetido:
            suyas.append(FaltaAlEstandar(REPETIDO, "otro PDF de la entrega se llama igual"))
        if not suyas:
            cumplen += 1
            continue
        por_regla.update({falta.regla for falta in suyas})
        nombre = re.split(r"[\/]", archivo)[-1]
        faltas[nombre] = tuple(falta.motivo for falta in suyas)
    return CumplimientoDelLibro(len(pdfs), cumplen, dict(por_regla), faltas)
