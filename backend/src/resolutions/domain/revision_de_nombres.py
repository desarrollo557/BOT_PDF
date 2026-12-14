"""El revisor de nombres: lo que se decide del nombre de la persona de un documento, sin E/S.

El operador (2026-11-17): «usar estas herramientas muy bien creadas para todas
las habilidades… centralizarlas y conectarlas a todas las habilidades para que
puedan hacer un mejor trabajo». Es el gemelo del revisor de fechas
(``domain/fechas_extremas.py``): cada habilidad declara cómo es el nombre de su
papel (``ReglaDelNombre``, en su perfil), y la decisión es una para todas.

La decisión reutiliza lo que ya se midió en las historias:

* el voto entre lecturas, palabra por palabra, donde la lista sólo desempata
  (``nombre_por_consenso``);
* lo que la IA vio en el renglón, que sólo vale como corrección de letras
  (``nombre_mirado``);
* el padrón: lo del operador manda con su cédula y lo leído en otro documento
  es candidato (``domain/padron.py``).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from .doble_lectura import bloques_del_nombre, en_el_orden_de, parejas_de_bloques
from .historia_academica import plano
from .historia_medicina import (
    NombreVotado,
    corregir_con_la_ia,
    mismo_estudiante,
    nombre_mirado,
)

#: Cómo está escrito el nombre: a mano, el OCR se equivoca igual en todas sus
#: lecturas (CORTEZ en la página y en el renglón), y la IA tiene que mirarlos todos.
A_MANO = "a mano"
A_MAQUINA = "a máquina"
MIXTA = "mixta"
#: En qué orden lo escribe el papel; el FUID lo lleva como lo escribe.
APELLIDOS_PRIMERO = "apellidos"
NOMBRES_PRIMERO = "nombres"

#: Cómo quedó el nombre de una persona.
CONFIRMADO = "confirmado"
CORREGIDO = "corregido"
A_REVISION = "a revisión"
SIN_DATO = "sin dato"
#: Lo que dice la fila para la pantalla de Revisión (``revision_del_nombre.estado``).
ESTADO_DE_LA_FILA = {CONFIRMADO: "confirmado", CORREGIDO: "corregido", A_REVISION: "duda", SIN_DATO: "sin dato"}
#: Los estados de una fila que una persona tiene que mirar: lo que las lecturas
#: no confirmaron y lo que cambió la IA. Los enseña la Revisión de nombres, y
#: con alguno así el trabajo se guarda para ella (2026-11-17).
POR_MIRAR = frozenset({ESTADO_DE_LA_FILA[A_REVISION], ESTADO_DE_LA_FILA[CORREGIDO]})


def por_mirar(fila: object) -> bool:
    """Si la persona de la fila está por mirar en la Revisión de nombres."""
    revision = fila.get("revision_del_nombre") if isinstance(fila, dict) else None
    return isinstance(revision, dict) and revision.get("estado") in POR_MIRAR

#: El motivo de lo que va a Revisión: lo busca también quien lo saca de la cola al corregirlo.
SE_LEYO_DISTINTO = "el nombre se leyó distinto en cada zona"


@dataclass(frozen=True, slots=True)
class ReglaDelNombre:
    """Cómo es el nombre de la persona en el papel de una habilidad: lo que declara su perfil."""

    #: La clave de la fila donde queda.
    campo: str = "nombre"
    orden: str = APELLIDOS_PRIMERO
    escritura: str = A_MANO
    #: Dónde está escrito en la hoja que abre el documento, en fracción de su
    #: alto (arriba, abajo): es lo que se recorta para la Revisión y para la IA.
    zonas: tuple[tuple[float, float], ...] = ((0.02, 0.26),)
    #: Y en la hoja que sigue, si lo repite (el pie de la hoja de notas).
    zonas_de_la_siguiente: tuple[tuple[float, float], ...] = ()


def palabras(texto: str | None) -> list[str]:
    """Las palabras del nombre, en mayúsculas y sin tildes."""
    return re.findall(r"[A-Z]+", plano(texto or ""))


#: Lo que contesta la IA cuando en la imagen no ve ningún nombre: «No hay
#: suficiente información en la imagen proporcionada para identificar el nombre»,
#: «No se puede leer», «ilegible».
_NEGATIVA = re.compile(
    r"\bNO\s+(?:HAY|PUEDO|APARECE|CONTIENE|ES\s+POSIBLE|SE\s+(?:VE|LEE|PUEDE|DISTINGUE|APRECIA|OBSERVA|IDENTIFICA|ENCUENTRA))\b"
    r"|\bINSUFICIENTE\b|\bILEGIBLE\b|\bNINGUN[OA]?\b"
)
#: Más palabras que esto no es un nombre: es una frase.
PALABRAS_DE_UNA_RESPUESTA_CON_NOMBRE = 8


def es_una_negativa(respuesta: str | None) -> bool:
    """Si la IA, en vez de un nombre, dijo que no lo ve: eso no es una opinión sobre el nombre.

    En los supletorios de la carpeta 13 (2026-11-30) el recorte del renglón no
    caía donde está el alumno, la IA contestaba «No hay suficiente información
    en la imagen…» y eso contaba como que no confirmaba: un nombre,
    bien leído, se iba del nombre del PDF. Una negativa no confirma ni desmiente.
    """
    if not respuesta or not respuesta.strip():
        return True
    return bool(_NEGATIVA.search(plano(respuesta))) or len(palabras(respuesta)) > PALABRAS_DE_UNA_RESPUESTA_CON_NOMBRE


def dice_lo_mismo(respuesta: str | None, nombre: str | None) -> bool:
    """Si la respuesta de la IA es el mismo nombre: las mismas palabras, aunque vengan en otro orden o sin las iniciales.

    Eso lo confirma. La IA que mira el renglón contesta a veces con el apellido
    delante: «VILLAR TEODORO» por «Teodoro Villar M.», escrito arriba y en «del
    alumno…» (UPD3859689 pág. 10, 2026-12-01). O añade la inicial que el voto
    dejó fuera: «… RIVAS T». Antes eso no confirmaba nada, y el PDF del examen
    salía «EXAMEN SUPLETORIO - 24-02-1941 - PAGINAS 10-10» teniendo su nombre.
    El nombre queda en el orden del papel, el de la lectura.
    """

    def plenas(texto: str | None) -> list[str]:
        return sorted(palabra for palabra in palabras(texto) if len(palabra) > 1)

    return bool(nombre) and bool(plenas(nombre)) and plenas(respuesta) == plenas(nombre)


@dataclass(frozen=True, slots=True)
class Decision:
    """Lo que se decide del nombre de una persona."""

    estado: str
    nombre: str | None
    #: La IA, mirando o comparando, dijo algo que se aceptó o que lo confirmó.
    por_la_ia: bool = False
    motivo: str | None = None


#: La «z» final a mano que el lector lee «r», «s» o «x»: «FERNANDER», «GONZALES»,
#: «RODRIGUEX» (UPD3859689, «Elías Fernández C.», 2026-12-11).
Z_FINAL_LEIDA_COMO = frozenset("RSX")
#: Desde cuántas letras se repara: lo corto se parece a demasiado.
LETRAS_DEL_APELLIDO_REPARABLE = 5
#: Cómo empieza el motivo de un nombre con el apellido reparado.
APELLIDO_REPARADO = "el apellido"


def apellido_reparado(palabra: str | None, vocabulario: Collection[str]) -> str | None:
    """El apellido en «-Z» que el lector deformó en la última letra, si es uno del ``vocabulario``; ``None`` si no.

    «FERNANDER» no es un apellido y FERNANDEZ sí: la «z» a mano se lee «r». Sólo
    si la palabra no está en el vocabulario -- CORTES y TORRES sí están y no se
    tocan --, acaba en vocal más «R», «S» o «X», tiene cinco letras o más, y la
    misma palabra con «Z» al final está en el vocabulario.
    """
    limpia = plano(palabra or "")
    if (
        len(limpia) < LETRAS_DEL_APELLIDO_REPARABLE
        or not limpia.isalpha()
        or limpia in vocabulario
        or limpia[-1] not in Z_FINAL_LEIDA_COMO
        or limpia[-2] not in "AEIOU"
    ):
        return None
    con_z = limpia[:-1] + "Z"
    return con_z if con_z in vocabulario else None


def con_los_apellidos_reparados(
    nombre: str | None, vocabulario: Collection[str]
) -> tuple[str | None, tuple[tuple[str, str], ...]]:
    """El nombre con cada apellido deformado en su «z» final reparado (``apellido_reparado``), y los cambios."""
    if not nombre or not vocabulario:
        return nombre, ()
    palabras_del_nombre = nombre.split()
    cambios: list[tuple[str, str]] = []
    for indice, palabra in enumerate(palabras_del_nombre):
        if (reparada := apellido_reparado(palabra, vocabulario)) is not None:
            cambios.append((palabra, reparada))
            palabras_del_nombre[indice] = reparada
    return (" ".join(palabras_del_nombre), tuple(cambios)) if cambios else (nombre, ())


def motivo_de_los_apellidos(cambios: Sequence[tuple[str, str]]) -> str:
    """«el apellido «FERNANDER» no existe y «FERNANDEZ» sí: la «z» final a mano se lee «r»; revíselo en el papel»."""
    dichos = ", ".join(f"«{viejo}» no existe y «{nuevo}» sí" for viejo, nuevo in cambios)
    return f"{APELLIDO_REPARADO}: {dichos} (la «z» final a mano se lee «r», «s» o «x»); revíselo en el papel"


def decidir_el_nombre(
    votado: NombreVotado,
    lecturas: Sequence[str | None],
    *,
    mirada: str | None = None,
    candidatos: Sequence[str] = (),
    corregida: str | None = None,
    del_operador: str | None = None,
    a_revision: bool = True,
    vocabulario: Collection[str] = (),
) -> Decision:
    """El nombre que queda y su estado, con lo que dijeron las lecturas, la IA y el padrón.

    * Lo que el operador ya dio para esa persona (``del_operador``) manda: lo
      miró una persona. Queda confirmado -- no vuelve a la Revisión -- si es
      lo leído o el mismo estudiante leído con otras letras; si no se le parece
      en nada (2026-11-28: se reconoce por la cédula), se pone igual, pero
      como corregido: la Revisión lo enseña para un vistazo, sin cola.
    * Lo que la IA vio en el renglón (``mirada``) vale si es una corrección de
      letras de lo leído o de un candidato del padrón (``nombre_mirado``); si
      dice lo mismo, lo confirma. Sin imagen, lo que corrigió comparando las
      lecturas (``corregida``).
    * Lo que ni así se confirma, si las lecturas no dicen igual, va a Revisión
      con todas (``a_revision``).
    * Un apellido que no existe y que, con la «z» final, es uno del
      ``vocabulario`` -- «FERNANDER» --, se repara y va a Revisión como
      corregido (``con_los_apellidos_reparados``, 2026-12-11).
    """
    leido = votado.leido
    final = votado.nombre
    if not final:
        return Decision(SIN_DATO, None)
    if del_operador:
        motivo = "el nombre que dio el operador para esa cédula"
        if dice_lo_mismo(del_operador, final) or dice_lo_mismo(del_operador, leido):
            return Decision(CONFIRMADO, del_operador, motivo=motivo)
        if mismo_estudiante(leido or final, del_operador):
            return Decision(CONFIRMADO, del_operador, motivo=f"{motivo}; se leyó «{leido or final}»")
        return Decision(
            CORREGIDO,
            del_operador,
            motivo=f"{motivo}; se leyó «{leido or final}», que no se le parece: mírelo en el papel",
        )
    por_la_ia = False
    if mirada is not None:
        todas = [final, *[lectura for lectura in lecturas if lectura and lectura != final], *candidatos]
        if aceptada := nombre_mirado(final, mirada, todas):
            final, por_la_ia = aceptada, True
        elif dice_lo_mismo(mirada, final):
            por_la_ia = True
    elif corregida:
        final, por_la_ia = corregida, True
    final, reparados = con_los_apellidos_reparados(final, vocabulario)
    if reparados:
        return Decision(CORREGIDO, final, motivo=motivo_de_los_apellidos(reparados), por_la_ia=por_la_ia)
    distintas = list(dict.fromkeys(lectura for lectura in lecturas if lectura))
    if a_revision and votado.sin_confirmar and not por_la_ia and len(distintas) > 1:
        leidas = " / ".join(f"«{lectura}»" for lectura in distintas)
        return Decision(A_REVISION, final, motivo=f"{SE_LEYO_DISTINTO}: {leidas}")
    estado = CORREGIDO if leido and final != leido else CONFIRMADO
    return Decision(estado, final, por_la_ia=por_la_ia)


def con_el_nombre_cambiado(texto: str | None, viejo: str | None, nuevo: str | None) -> str | None:
    """El texto -- el nombre de un PDF, un asunto -- con el nombre viejo cambiado por el nuevo; ``None`` si no lo trae.

    Cada habilidad escribe el nombre a su modo: con guiones en el PDF de una
    historia o de una nómina («03_CASTELLAR-MEZA-TULIO-9064111.pdf»), con
    espacios en el asunto («NOMINAS - CASTELLAR MEZA TULIO») o tal cual. Se
    cambia en la forma en que esté, una vez.
    """
    if not texto or not viejo or not nuevo:
        return None
    formas = [
        ("-".join(palabras(viejo)), "-".join(palabras(nuevo))),
        (" ".join(palabras(viejo)), " ".join(palabras(nuevo))),
        (viejo, nuevo),
    ]
    for antes, despues in formas:
        if antes and antes in texto:
            return texto.replace(antes, despues, 1)
    return None


#: La persona en «ACTA DE GRADO [NO. N] NOMBRE[ - TITULO][ - ANULADA]» y «POSESION NOMBRE CARGO …».
_DEL_ASUNTO_DE_UNA_PERSONA = re.compile(
    r"^(?:ACTA DE GRADO(?! COLECTIVA)(?: NO\. \S+)? (?P<persona>[^-\d]+?)(?: ANULADA)?(?: - .*)?"
    r"|POSESION (?P<poseido>[^-]+?) CARGO .*)$",
    re.IGNORECASE,
)


def nombre_del_asunto(asunto: str | None) -> str | None:
    """El nombre de la persona en el asunto «NOMBRE - TÍTULO» de un diploma o una matrícula; ``None`` si no lo trae.

    Para la auditoría de cierre, que lee el FUID entregado y éste no tiene
    columna de nombre: el asunto lo lleva delante del título o la carrera
    («ANGELICA MARIA CUELLO SALCEDO - ESPECIALISTA EN GERENCIA EN SALUD»). Sólo
    si trae las dos partes y la primera tiene forma de nombre, sin cifras: un
    asunto con el título solo -- el diploma sin nombre leído -- no es un nombre.

    Y las formas del FUID que dictó el operador el 2026-12-11: «ACTA DE GRADO
    No. 2 NOMBRE» y «POSESION NOMBRE CARGO …».
    """
    if not asunto:
        return None
    if una_persona := _DEL_ASUNTO_DE_UNA_PERSONA.match(asunto.strip()):
        primera = (una_persona.group("persona") or una_persona.group("poseido")).strip()
    elif " - " not in asunto:
        return None
    else:
        primera = asunto.split(" - ", 1)[0].strip()
    if re.search(r"\d", primera):
        return None
    from .padron import nombre_de_persona

    return nombre_de_persona(primera)

def corregida_comparando(votado: NombreVotado, respuesta: str, lecturas: Sequence[str | None]) -> str | None:
    """Lo que la IA de texto corrigió comparando las lecturas, sólo en las palabras sin confirmar."""
    return corregir_con_la_ia(votado, respuesta, lecturas)


# -- tal cual el papel ----------------------------------------------------------------
#
# El operador, 2026-11-28, para toda la Universidad: «primero número
# consecutivo, después nombre y apellido tal cual salen en el documento, en la
# misma posición de nombre y apellido, y luego la especialidad». De las
# historias, preguntado, eligió «Tal cual el papel», aunque la carpeta quede
# mezclada: «Betty Luz Zabaleta Muñoz» va así, y «Arroyo Vitola Elsa» también.
# El orden lo da el campo del nombre de la ficha; las otras apariciones -- el
# rótulo a máquina con los apellidos primero, el pie de las notas, los padres --
# sólo eligen la grafía de cada palabra.

#: Dónde escribe el nombre la ficha de Enfermería: lo que dice la nota de Revisión.
CAMPO_DEL_ESTUDIANTE = "el renglón «Nombre del estudiante»"


@dataclass(frozen=True, slots=True)
class NombreDelPapel:
    """El nombre en el orden del papel y, si el campo dice más palabras, por qué va a Revisión."""

    nombre: str | None
    #: Por qué revisarlo: el campo del nombre trae palabras que el nombre elegido
    #: no tiene. Empieza por ``SE_LEYO_DISTINTO``: la Revisión de nombres lo
    #: reconoce como suyo y lo saca de la cola al confirmar o corregir.
    motivo: str | None = None
    #: Las palabras que se le añadieron, del campo.
    completado_con: tuple[str, ...] = ()
    #: La lectura del campo que dio el orden o las palabras que faltaban.
    del_campo: str | None = None


def tal_cual_el_papel(
    nombre: str | None,
    del_campo: Sequence[str | None],
    *,
    campo: str = CAMPO_DEL_ESTUDIANTE,
    completar: bool = True,
) -> NombreDelPapel:
    """El nombre elegido, con sus palabras en el orden en que las escribe el campo del nombre de la ficha.

    ``del_campo`` son las lecturas de ese campo -- el renglón ampliado, la
    página leída por la IA, la capa de texto --, de la más fiable a la menos.
    Sólo cuentan las del mismo estudiante: dos palabras suyas, por lo menos,
    tienen que casar con las del nombre (``parejas_de_bloques``).

    * **El orden** es el de la lectura que más palabras casa con el nombre; en
      un empate, la primera. La grafía de cada palabra es la del nombre: la que
      ya votaron las lecturas, la IA y el padrón (``en_el_orden_de``).
    * **Un nombre con menos palabras que el campo** («ARROYO VITOLO» donde el
      papel dice «Arroyo Vitola Elsa», UPD3859724, 2026-11-28) va a Revisión
      con su motivo. Si cada palabra suya casa con una de esa lectura, se toma
      la lectura completa: su orden y sus palabras de más, con la grafía del
      nombre en las que comparten. Las palabras de más son del papel: no se
      inventa ninguna. Si no casan todas, se queda como estaba, y a Revisión.
    * **Sin** ``completar`` -- el nombre que dio el operador para esa cédula,
      que una persona miró en el papel -- sólo se pone en orden: lo que lee
      el OCR no le añade palabras ni lo devuelve a Revisión.
    """
    if not nombre:
        return NombreDelPapel(nombre)
    suyos = bloques_del_nombre(nombre)
    lecturas = []
    for lectura in dict.fromkeys(lectura for lectura in del_campo if lectura):
        bloques = bloques_del_nombre(lectura)
        if len(casadas := parejas_de_bloques(suyos, bloques)) >= 2:
            lecturas.append((lectura, bloques, casadas))
    if not lecturas:
        return NombreDelPapel(nombre)
    mas_larga = max(lecturas, key=lambda leida: len(leida[1]))
    if completar and len(mas_larga[1]) > len(suyos):
        lectura, bloques, casadas = mas_larga
        if len(casadas) == len(suyos):
            suyo_de = {j: i for i, j in casadas.items()}
            completo = [suyos[suyo_de[j]] if j in suyo_de else bloque for j, bloque in enumerate(bloques)]
            de_mas = tuple(palabra for j, bloque in enumerate(bloques) if j not in suyo_de for palabra in bloque)
            completado = " ".join(palabra for bloque in completo for palabra in bloque)
            return NombreDelPapel(
                completado,
                motivo=(
                    f"{SE_LEYO_DISTINTO}: «{nombre}» / «{lectura}»; {campo} trae {' '.join(de_mas)}, que el "
                    f"nombre elegido no tenía: se completó con lo que dice el papel"
                ),
                completado_con=de_mas,
                del_campo=lectura,
            )
        motivo = (
            f"{SE_LEYO_DISTINTO}: «{nombre}» / «{lectura}»; {campo} trae más palabras que el nombre elegido "
            "y no todas casan: se dejó como estaba"
        )
    else:
        motivo = None
    orden = max(lecturas, key=lambda leida: len(leida[2]))[0]
    return NombreDelPapel(en_el_orden_de(nombre, orden), motivo=motivo, del_campo=orden)
