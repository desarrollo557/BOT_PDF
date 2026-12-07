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
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from .acta_grado import es_nombre_de_persona, es_un_titulo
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
#: Cuántos años antes o después de los que dice el nombre del libro todavía
#: caben: el libro de 1913-1928 puede cerrar con un acta de enero de 1929.
HOLGURA_DE_LOS_ANIOS = 1
_FECHA_DEL_NOMBRE = re.compile(r"^\d{1,2}-\d{1,2}-(\d{4})$")

#: Las faltas que dejan el PDF sin un identificador único: el agente tiene que
#: arreglarlas antes de escribir, no basta con avisar.
SIN_IDENTIFICADOR = frozenset({GENERICO, PROHIBIDO, REPETIDO})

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


def _es_alumno(parte: str, conocidas: Collection[str]) -> bool:
    palabras = parte.split()
    if _NOTA_EN_LETRAS.search(parte) or not palabras or palabras[-1] in _FINAL_IMPOSIBLE:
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


def faltas_del_nombre(
    nombre: str,
    *,
    de_grado: bool,
    del_libro: Collection[str] = (),
    conocidas: Collection[str] = (),
    anios: tuple[int, int] | None = None,
) -> list[FaltaAlEstandar]:
    """Lo que el nombre de un PDF no cumple del estándar; vacío si cumple.

    ``de_grado`` dice que el PDF es un acta de grado o de examen de un libro de
    actas, que lleva su alumno y su título. ``del_libro`` son los títulos que
    confieren las demás actas del libro (``titulos_del_libro``). ``anios``, los
    que dice cubrir el nombre del libro (``rango_de_anios_del_nombre``).
    """
    partes = _partes(nombre)
    if not partes:
        return [FaltaAlEstandar(GENERICO, "el PDF no tiene nombre")]
    faltas: list[FaltaAlEstandar] = []
    cabeza = partes[0]
    if _prohibida(cabeza, nombre):
        faltas.append(FaltaAlEstandar(PROHIBIDO, f"«{cabeza}» no es un nombre: nunca va al frente"))
    elif es_nombre_simple(nombre):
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
) -> CumplimientoDelLibro:
    """El estándar medido sobre los nombres de los PDF de un libro, en su orden."""
    del_libro = titulos_del_libro(titulos)
    repetido = repetidos(dict(enumerate(nombres)))
    por_regla: Counter[str] = Counter()
    faltas: dict[str, tuple[str, ...]] = {}
    cumplen = 0
    for orden, (nombre, es_de_grado) in enumerate(zip(nombres, de_grado, strict=True)):
        suyas = faltas_del_nombre(nombre, de_grado=es_de_grado, del_libro=del_libro, conocidas=conocidas, anios=anios)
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
