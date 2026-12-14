"""Lo que el agente aprende de lo que confirma una persona: las verdades de cada campo, sin E/S.

El operador (2026-11-28): «para leer los manuscritos a la perfección […]
implementar un agente que se entrene solo y vaya aprendiendo, para tener un
margen de errores pequeño». No se reentrena ningún modelo: el agente aprende
como un archivista nuevo, con lo que una persona ya miró en el papel. Cada dato
que el operador corrige o confirma -- y, desde el 2026-12-04, lo que el bot
deja confirmado con dos fuentes iguales -- es una **verdad**: el valor bueno, lo que se había
leído, lo que leyó cada motor, de qué libro y de qué hoja.

Con las verdades se hacen tres cosas, y las tres viven aquí:

* **normalizar** cada campo igual en todas partes, con las reglas que ya
  existían (``nombres.clave`` para los nombres, sólo cifras en la cédula,
  dd/mm/aaaa en la fecha);
* **las confusiones** de cada mano: alineando «leído → correcto» letra a letra
  sale la matriz «aquí el 7 se lee 9»;
* **los ejemplos** para leer un libro: primero los del mismo libro y campo,
  luego los de la misma habilidad; los del operador antes que los del
  consenso, y los más recientes antes.

Lo del operador manda: la última verdad del operador sobre la misma fila y el
mismo campo deja sin efecto a las anteriores, y un consenso posterior no la
pisa (``vigentes``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date

from .nombres import clave
from .padron import (
    CONFIRMADO_POR_EL_OPERADOR,
    CORREGIDO_POR_EL_OPERADOR,
    nombre_de_persona,
)
from .text_distance import damerau_levenshtein

# -- los campos que se enseñan ---------------------------------------------------------

#: Los campos que el operador eligió enseñar (2026-11-28). El valor es el que
#: viaja en la API de la Revisión por campo (``datos-por-revisar``).
NOMBRE = "nombre"
CEDULA = "cedula"
FECHA = "fecha"
NUMERO = "numero"
FOLIO = "folio"
RE = "re"
CAMPOS = (NOMBRE, CEDULA, FECHA, NUMERO, FOLIO, RE)

# -- de dónde sale una verdad, y cuánto pesa ---------------------------------------------

#: Lo que una persona miró en el papel: mandan. Son las mismas palabras que el
#: padrón (``domain/padron.py``), para que se lean igual en los dos.
OPERADOR_CORRIGIO = CORREGIDO_POR_EL_OPERADOR
OPERADOR_CONFIRMO = CONFIRMADO_POR_EL_OPERADOR
#: Lo que el bot dejó confirmado con dos fuentes que dicen lo mismo -- la IA
#: mirando la hoja y el OCR o el padrón; la fecha que el revisor corrigió con
#: prueba del papel -- (``verdades_de_lo_confirmado``, 2026-12-04). Pesa menos
#: y sólo enseña: el examen de los modelos es lo del operador.
CONSENSO = "consenso de dos fuentes"
#: Lo que una regla del bot corrigió en la ejecución, con la regla que lo
#: corrigió (el operador, 2026-12-11: «que aprenda la corrección que hizo y de
#: qué manera la hizo»): «FERNANDER» → FERNANDEZ por la «z» final leída «r».
#: Pesa menos que el consenso y, como él, sólo enseña mientras el operador no
#: le encuentre errores (``auditar_el_consenso``).
REGLA_DEL_BOT = "corregido por una regla del bot"
FUENTES = (OPERADOR_CORRIGIO, OPERADOR_CONFIRMO, CONSENSO, REGLA_DEL_BOT)
DEL_OPERADOR = frozenset({OPERADOR_CORRIGIO, OPERADOR_CONFIRMO})
#: Lo que el bot dio por bueno sin que una persona lo mirara: sólo enseña.
DEL_BOT = frozenset({CONSENSO, REGLA_DEL_BOT})
#: Cuánto se le cree a cada fuente. Corregir pesa algo más que confirmar: quien
#: corrige escribió la letra mirando el papel; quien confirma pudo dejarla pasar.
PESO = {OPERADOR_CORRIGIO: 1.0, OPERADOR_CONFIRMO: 0.9, CONSENSO: 0.4, REGLA_DEL_BOT: 0.3}


@dataclass(frozen=True, slots=True)
class Verdad:
    """Un dato que se sabe bueno, con lo que se había leído de él y de dónde salió."""

    campo: str
    valor: str
    fuente: str
    #: Lo que se había leído, si era distinto del valor bueno.
    leido: str | None = None
    #: Lo que leyó cada motor: {«tesseract»: «…», «mistral-ocr»: «…», «ia»: «…»}.
    lecturas: Mapping[str, str] = field(default_factory=dict)
    #: La habilidad del documento: «actas-de-grado», «historias», «correspondencia»…
    habilidad: str | None = None
    #: El libro o la mano: la UPD o la ruta relativa del PDF de origen. Los
    #: ejemplos de la misma mano son los que más enseñan.
    libro: str | None = None
    pagina: int | None = None
    #: Qué fila del libro es (su número en el trabajo, o su PDF): en un acta
    #: colectiva varios graduados comparten la hoja.
    fila: str | None = None
    #: La huella del recorte guardado junto a la verdad (``memoria_de_lecturas``).
    huella_del_recorte: str | None = None
    #: Cuándo, en ISO.
    fecha: str = ""
    #: Cómo se corrigió, si lo corrigió una regla del bot (``REGLA_DEL_BOT``).
    regla: str | None = None

    @property
    def peso(self) -> float:
        return PESO.get(self.fuente, 0.0)

    @property
    def del_operador(self) -> bool:
        return self.fuente in DEL_OPERADOR

    @property
    def donde(self) -> tuple[str, str | None, int | None, str | None]:
        """La fila y el campo de los que habla: dos verdades del mismo sitio hablan de lo mismo."""
        return (self.campo, self.libro, self.pagina, self.fila)

    def como_dict(self) -> dict:
        datos = asdict(self)
        datos["lecturas"] = dict(self.lecturas)
        return datos

    @classmethod
    def de_dict(cls, datos: object) -> Verdad | None:
        """La verdad de un diccionario guardado, o ``None`` si no es una."""
        if not isinstance(datos, Mapping):
            return None
        campo, valor, fuente = datos.get("campo"), datos.get("valor"), datos.get("fuente")
        if campo not in CAMPOS or not valor or not fuente:
            return None
        lecturas = datos.get("lecturas")
        pagina = datos.get("pagina")
        return cls(
            campo=str(campo),
            valor=str(valor),
            fuente=str(fuente),
            leido=str(datos["leido"]) if datos.get("leido") else None,
            lecturas={str(k): str(v) for k, v in lecturas.items()} if isinstance(lecturas, Mapping) else {},
            habilidad=str(datos["habilidad"]) if datos.get("habilidad") else None,
            libro=str(datos["libro"]) if datos.get("libro") else None,
            pagina=int(pagina) if isinstance(pagina, int) or (isinstance(pagina, str) and pagina.isdigit()) else None,
            fila=str(datos["fila"]) if datos.get("fila") not in (None, "") else None,
            huella_del_recorte=str(datos["huella_del_recorte"]) if datos.get("huella_del_recorte") else None,
            fecha=str(datos.get("fecha") or ""),
            regla=str(datos["regla"]) if datos.get("regla") else None,
        )


#: «UPD3859802», también con un espacio en medio, en la ruta de un PDF.
_UPD = re.compile(r"\bUPD\s?(\d{7})(?!\d)", re.IGNORECASE)


def libro_de(ruta: str | None) -> str | None:
    """El libro -- la mano -- de un documento: su UPD si la ruta la trae; si no, la ruta relativa con «/».

    «CAJA 1/UPD3859802-ACTAS DE GRADO.pdf» es el libro «UPD3859802»: el mismo
    libro procesado otra vez, o desde otra caja, enseña con sus mismos ejemplos.
    """
    texto = str(ruta or "").strip().replace("\\", "/")
    if not texto:
        return None
    if hallada := _UPD.search(texto):
        return f"UPD{hallada.group(1)}"
    return texto


# -- normalizar y validar cada campo -----------------------------------------------------

#: Una fecha en cifras: «3/3/2005», «03-03-2005», «03.03.2005».
_DIA_MES_ANIO = re.compile(r"^\s*(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{4})\s*$")
#: Y al revés, como la guarda una máquina: «2005-03-03».
_ANIO_MES_DIA = re.compile(r"^\s*(\d{4})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*$")
#: Un RE: «RE» y trece cifras.
_RE = re.compile(r"^RE\d{13}$")
#: Un folio: «140» o, si el acta ocupa dos hojas foliadas, «140-141».
_FOLIO = re.compile(r"^(\d{1,5})(?:\s*-\s*(\d{1,5}))?$")
#: Las cifras de una cédula, una tarjeta de identidad o una libreta militar: las
#: de los libros de 1930 tienen tres (lo mismo que acepta la pantalla).
CIFRAS_DE_UNA_CEDULA = (3, 12)


def _fecha(texto: str) -> date | None:
    for patron, orden in ((_DIA_MES_ANIO, (0, 1, 2)), (_ANIO_MES_DIA, (2, 1, 0))):
        if hallado := patron.match(texto):
            partes = [int(parte) for parte in hallado.groups()]
            dia, mes, anio = (partes[i] for i in orden)
            try:
                return date(anio, mes, dia)
            except ValueError:
                return None
    return None


def normalizar(campo: str, texto: object) -> str:
    """El texto en la forma en que se compara ese campo; vacío si no trae nada.

    * nombre: mayúsculas sin tildes -- la Ñ se queda -- y sin signos (``nombres.clave``);
    * cédula y folio: sólo cifras (el folio, con su guion si es un rango);
    * fecha: dd/mm/aaaa si es una fecha de verdad; si no, sus cifras con «/»;
    * número del acta: mayúsculas y un espacio entre palabras;
    * RE: mayúsculas, sin espacios, puntos ni guiones.
    """
    crudo = str(texto or "").strip()
    if not crudo:
        return ""
    if campo == NOMBRE:
        return " ".join(re.findall(r"[A-ZÑ]+", clave(crudo)))
    if campo == CEDULA:
        return re.sub(r"\D", "", crudo)
    if campo == FECHA:
        if (fecha := _fecha(crudo)) is not None:
            return fecha.strftime("%d/%m/%Y")
        return "/".join(re.findall(r"\d+", crudo))
    if campo == FOLIO:
        return "-".join(re.findall(r"\d+", crudo))
    if campo == RE:
        return re.sub(r"[\s.\-_]", "", crudo).upper()
    return " ".join(clave(crudo).split())


def validar(campo: str, texto: object) -> str | None:
    """El valor normalizado si tiene la forma de ese campo; ``None`` si no.

    Lo que el operador escribe en la Revisión pasa por aquí antes de tocar nada:
    un nombre de dos palabras de tres letras (``nombre_de_persona``), una cédula
    de tres a doce cifras, una fecha que existe, un folio o un rango de folios,
    un número de acta con alguna cifra y un RE de trece cifras.
    """
    crudo = str(texto or "").strip()
    if not crudo:
        return None
    if campo == NOMBRE:
        return nombre_de_persona(crudo)
    if campo == CEDULA:
        cifras = normalizar(CEDULA, crudo)
        minimo, maximo = CIFRAS_DE_UNA_CEDULA
        # Sólo cifras y separadores: «49.731.465» sí, «49731465 de Cartagena» no.
        if re.search(r"[^\d\s.,]", crudo) or not minimo <= len(cifras) <= maximo:
            return None
        return cifras
    if campo == FECHA:
        fecha = _fecha(crudo)
        return fecha.strftime("%d/%m/%Y") if fecha is not None else None
    if campo == FOLIO:
        hallado = _FOLIO.match(crudo)
        if hallado is None:
            return None
        desde, hasta = int(hallado.group(1)), int(hallado.group(2)) if hallado.group(2) else None
        if desde < 1 or (hasta is not None and hasta < desde):
            return None
        return f"{desde}-{hasta}" if hasta is not None and hasta != desde else str(desde)
    if campo == RE:
        valor = normalizar(RE, crudo)
        return valor if _RE.match(valor) else None
    if campo == NUMERO:
        valor = normalizar(NUMERO, crudo)
        return valor if re.search(r"\d", valor) and len(valor) <= 40 else None
    return None


# -- las confusiones de cada mano -------------------------------------------------------

#: Hasta qué parte del largo pueden diferir lo leído y lo correcto para contar
#: como una mala lectura: más allá es otro dato, no una confusión de letras.
DIFERENCIA_MAXIMA = 0.5


def alinear(leido: str, correcto: str) -> list[tuple[str, str]]:
    """Lo leído y lo correcto, letra con letra: («9», «7») es un 9 leído donde iba un 7.

    La letra que falta en lo leído va como («», «A»); la que sobra, como
    («A», «»). Es el alineamiento de Levenshtein de siempre: entre dos
    caminos igual de cortos, la sustitución, que es lo que hace el OCR.
    """
    filas, columnas = len(leido), len(correcto)
    costo = [[0] * (columnas + 1) for _ in range(filas + 1)]
    for i in range(1, filas + 1):
        costo[i][0] = i
    for j in range(1, columnas + 1):
        costo[0][j] = j
    for i in range(1, filas + 1):
        for j in range(1, columnas + 1):
            igual = 0 if leido[i - 1] == correcto[j - 1] else 1
            costo[i][j] = min(costo[i - 1][j - 1] + igual, costo[i - 1][j] + 1, costo[i][j - 1] + 1)
    pares: list[tuple[str, str]] = []
    i, j = filas, columnas
    while i > 0 or j > 0:
        if i > 0 and j > 0 and costo[i][j] == costo[i - 1][j - 1] + (0 if leido[i - 1] == correcto[j - 1] else 1):
            pares.append((leido[i - 1], correcto[j - 1]))
            i, j = i - 1, j - 1
        elif i > 0 and costo[i][j] == costo[i - 1][j] + 1:
            pares.append((leido[i - 1], ""))
            i -= 1
        else:
            pares.append(("", correcto[j - 1]))
            j -= 1
    pares.reverse()
    return pares


def confusiones(pares: Iterable[tuple[str | None, str | None]], campo: str | None = None) -> dict[str, dict[str, int]]:
    """La matriz «leído → correcto» de las letras que se confundieron: ``matriz["9"]["7"]`` es cuántas veces un 7 se leyó 9.

    Con ``campo``, cada par se normaliza antes como ese campo. Los pares iguales
    no enseñan nada, y los que difieren en más de la mitad de su largo
    (``damerau_levenshtein``) son otro dato y no una confusión: no cuentan.
    """
    matriz: dict[str, dict[str, int]] = {}
    for leido, correcto in pares:
        a = normalizar(campo, leido) if campo else str(leido or "")
        b = normalizar(campo, correcto) if campo else str(correcto or "")
        if not a or not b or a == b:
            continue
        if damerau_levenshtein(a, b) > DIFERENCIA_MAXIMA * max(len(a), len(b)):
            continue
        for de, a_ in alinear(a, b):
            if de != a_:
                fila = matriz.setdefault(de, {})
                fila[a_] = fila.get(a_, 0) + 1
    return matriz


def confusiones_de(verdades: Iterable[Verdad], campo: str | None = None) -> dict[str, dict[str, int]]:
    """Las confusiones de las verdades vigentes que traen lo que se había leído mal."""
    return confusiones(
        ((verdad.leido, verdad.valor) for verdad in vigentes(verdades) if verdad.leido and (campo is None or verdad.campo == campo)),
        campo,
    )


# -- cuál vale y cuáles enseñan -----------------------------------------------------------


def vigentes(verdades: Iterable[Verdad]) -> list[Verdad]:
    """Las verdades que valen, en el orden en que llegaron: una por fila y campo.

    De una misma fila y campo (``Verdad.donde``) vale la última del operador;
    sin ninguna del operador, el último consenso. Un consenso que llega después
    de lo que dijo el operador no lo pisa: lo del operador manda. Una verdad sin
    página ni fila no habla de ningún sitio concreto y vale siempre.
    """
    todas = list(verdades)
    ganadora: dict[tuple, int] = {}
    for indice, verdad in enumerate(todas):
        if verdad.pagina is None and verdad.fila is None:
            continue
        actual = ganadora.get(verdad.donde)
        if actual is None or verdad.del_operador or not todas[actual].del_operador:
            ganadora[verdad.donde] = indice
    validos = set(ganadora.values())
    return [
        verdad
        for indice, verdad in enumerate(todas)
        if (verdad.pagina is None and verdad.fila is None) or indice in validos
    ]


def ejemplos_para(
    campo: str,
    libro: str | None,
    habilidad: str | None,
    verdades: Sequence[Verdad],
    k: int = 4,
) -> list[Verdad]:
    """Las ``k`` verdades que mejor enseñan a leer ese campo en ese libro.

    Primero las del mismo libro -- la misma mano --, luego las de la misma
    habilidad; las de otras habilidades no enseñan esa letra y no entran.
    Dentro de cada grupo, las del operador antes que las del consenso (por su
    peso) y las más recientes antes.
    """
    if k <= 0:
        return []
    candidatas = []
    for orden, verdad in enumerate(vigentes(verdades)):
        if verdad.campo != campo:
            continue
        if libro and verdad.libro == libro:
            cercania = 0
        elif habilidad and verdad.habilidad == habilidad:
            cercania = 1
        else:
            continue
        candidatas.append((cercania, -verdad.peso, _al_reves(verdad.fecha), -orden, verdad))
    candidatas.sort(key=lambda candidata: candidata[:4])
    return [candidata[-1] for candidata in candidatas[:k]]


def _al_reves(fecha: str) -> tuple[int, ...]:
    """La fecha ISO como clave que ordena de la más reciente a la más vieja; sin fecha, al final."""
    cifras = [int(parte) for parte in re.findall(r"\d+", fecha or "")]
    return tuple(-cifra for cifra in cifras) if cifras else (1,)


# -- el dato dentro de un nombre de archivo o un asunto ---------------------------------------

#: El número del acta tras su rótulo: «ACTA DE GRADO NO. 01», «Acta N° 12».
_ROTULO_DEL_NUMERO = r"(\bN[OoºÚ°]?\.?\s*|\bN°\s*|\bNUMERO\s+|\bNÚMERO\s+)"


def con_el_dato_cambiado(texto: str | None, campo: str, viejo: str | None, nuevo: str | None) -> str | None:
    """El texto -- el nombre de un PDF, un asunto -- con el dato viejo cambiado por el nuevo; ``None`` si no lo trae.

    Sólo donde se le reconoce sin duda, una vez:

    * la cédula, como cifras sueltas (no dentro de un número más largo);
    * la fecha, en la forma en que la traiga: «27-11-1980» en un PDF,
      «27/11/1980» en un asunto;
    * el número del acta, sólo tras su rótulo («NO. 01»): un número suelto
      puede ser el orden del PDF;
    * el folio no va en el nombre de ningún PDF: nunca se cambia aquí.

    El nombre tiene su propio camino (``revision_de_nombres.con_el_nombre_cambiado``).
    """
    if not texto or not viejo or not nuevo or viejo == nuevo:
        return None
    if campo == CEDULA:
        antes, despues = normalizar(CEDULA, viejo), normalizar(CEDULA, nuevo)
        patron = re.compile(rf"(?<!\d){re.escape(antes)}(?!\d)") if antes else None
        if patron is None or len(patron.findall(texto)) != 1:
            return None
        return patron.sub(despues, texto, count=1)
    if campo == FECHA:
        antes, despues = _fecha(str(viejo)), _fecha(str(nuevo))
        if antes is None or despues is None:
            return None
        for separador in ("-", "/", "."):
            forma = antes.strftime(f"%d{separador}%m{separador}%Y")
            if forma in texto:
                return texto.replace(forma, despues.strftime(f"%d{separador}%m{separador}%Y"), 1)
        return None
    if campo == NUMERO:
        # En el nombre del PDF la «/» va como «-»: «ACTA DE GRADO NO. 01-05 …»
        # (el acta de grado con su número, 2026-12-14).
        antes, despues = str(viejo).strip(), str(nuevo).strip()
        for buscado, puesto in ((antes, despues), (antes.replace("/", "-"), despues.replace("/", "-"))):
            patron = re.compile(_ROTULO_DEL_NUMERO + re.escape(buscado) + r"(?![\w/-])", re.IGNORECASE)
            if patron.search(texto):
                return patron.sub(lambda hallado, puesto=puesto: hallado.group(1) + puesto, texto, count=1)
        return None
    return None


# -- lo que el bot confirmó con dos fuentes (2026-12-04) --------------------------------

#: Los estados de la revisión del nombre que lo dejan decidido; «duda» y «sin
#: dato» no enseñan nada.
_NOMBRE_DECIDIDO = frozenset({"confirmado", "corregido"})
def _verdad_de_la_regla(
    revision: Mapping,
    nombre: str | None,
    numero: int,
    pagina: object,
    libro: str | None,
    habilidad: str | None,
    fecha: str,
) -> Verdad | None:
    """El nombre que corrigió una regla del bot, con lo leído y la regla: lo aprendido en la ejecución (2026-12-11).

    El operador: «que aprenda la corrección que hizo y de qué manera la hizo».
    La fila lo trae en ``revision_del_nombre.regla``. Sin regla, sin lo leído o
    sin cambio, no hay nada que aprender.
    """
    regla = str(revision.get("regla") or "").strip()
    leido = validar(NOMBRE, revision.get("leido"))
    if not regla or not nombre or not leido or leido == nombre or not lee_el_mismo_nombre(leido, nombre):
        return None
    de_la_ficha = revision.get("pagina_de_la_ficha")
    return Verdad(
        campo=NOMBRE,
        valor=nombre,
        fuente=REGLA_DEL_BOT,
        leido=leido,
        lecturas={"leido": leido},
        habilidad=habilidad,
        libro=libro,
        pagina=de_la_ficha if isinstance(de_la_ficha, int) else pagina if isinstance(pagina, int) else None,
        fila=str(numero),
        fecha=fecha,
        regla=regla,
    )


#: El revisor de fechas sólo corrige con prueba del papel: dos pruebas, o la IA
#: citándolo (``application/revisor_de_fechas.py``).
_FECHA_CORREGIDA = "corregida"


def auditar_el_consenso(verdades: Iterable[Verdad], campos: Iterable[str]) -> tuple[int, int]:
    """Cuántos datos del consenso del bot miró después el operador, y en cuántos se equivocaba el bot.

    El operador, 2026-12-04: «el bot debe asegurarse de que lo que está
    aprendiendo sí está bien». Cada dato que el bot dio por bueno con dos
    fuentes y que el operador confirmó o corrigió después en la Revisión (la
    misma fila y campo, ``Verdad.donde``) mide al consenso: si lo último que
    dijo el operador es otro valor, el bot se había equivocado. Devuelve
    ``(comparados, errores)``.
    """
    de_los_campos = set(campos)
    ultimas: dict[tuple, dict[bool, Verdad]] = {}
    for verdad in verdades:
        if verdad.campo not in de_los_campos or (verdad.pagina is None and verdad.fila is None):
            continue
        if verdad.del_operador or verdad.fuente in DEL_BOT:
            ultimas.setdefault(verdad.donde, {})[verdad.del_operador] = verdad
    comparados = errores = 0
    for suyas in ultimas.values():
        if True in suyas and False in suyas:
            comparados += 1
            consenso, operador = suyas[False], suyas[True]
            errores += normalizar(consenso.campo, consenso.valor) != normalizar(operador.campo, operador.valor)
    return comparados, errores


def lee_el_mismo_nombre(lectura: str | None, nombre: str | None) -> bool:
    """Si la lectura es este nombre mal leído y no otro renglón: lo que puede enseñar «leído → bueno».

    Las lecturas de una fila traen a veces otro renglón de la hoja: «QUE LO
    ACREDITA COMO TAL», «RESIDENTE DE …». Alineadas palabra a palabra con el
    nombre, daban pares que no son confusiones del OCR -- «PRESIDENTE →
    PRESCIADO», «PRESENTES → PRESTES» --: la mitad de los 72 distintos de los
    trabajos guardados del 2026-12-04. Vale la que cubre todas las palabras
    del nombre menos una, con al menos dos emparejadas y una igual.
    """
    from .modelo_de_nombres import palabras_del_nombre, pares_de_palabras

    pares = pares_de_palabras(lectura, nombre)
    suyas = palabras_del_nombre(nombre)
    return len(pares) >= 2 and len(pares) >= len(suyas) - 1 and any(leida == buena for leida, buena in pares)


def verdades_de_lo_confirmado(
    filas: Sequence[object],
    *,
    libro: str | None,
    habilidad: str | None = None,
    fecha: str = "",
    revision_de_fechas: Mapping | None = None,
) -> list[Verdad]:
    """Lo que el bot dejó confirmado con dos fuentes en un trabajo terminado: verdades de consenso para aprender.

    El operador, 2026-12-04: «necesito que aprenda a buscar los nombres, las
    fechas, que aprenda de todo lo posible». Hasta hoy los modelos sólo
    aprendían de lo que el operador corregía en la Revisión -- seis verdades en
    un equipo --, y lo que el bot confirmaba en cada trabajo se perdía.

    Con la regla del margen mínimo (el operador, 2026-12-01: dos fuentes iguales):

    * **El nombre**, si la IA, mirando la hoja, dice lo mismo que una lectura
      del OCR o que una persona del padrón (``dice_lo_mismo``). Lo que
      confirma una sola fuente no entra: la IA que corrige letras sola, o el
      voto sin mirada. Las lecturas que difieren son las que enseñan
      («BARRIONEVO» → «BARRIONUEVO»).
    * **La fecha** que el revisor de fechas corrigió con prueba del papel, con
      día, mes y año: «lo que decía la fila → lo que dice el papel». Son los
      pares de cifras que el modelo de fechas y números no tenía.

    ``filas`` van en el orden en que la Revisión las numera
    (``filas_de_personas``): la verdad lleva ese número y la página de su
    ficha, como la del operador, para que lo que él diga después de ese dato
    la deje sin efecto (``vigentes``). Pesan ``PESO[CONSENSO]``, y el
    entrenador las usa para practicar y nunca para examinar: el examen es lo
    del operador.
    """
    from .revision_de_nombres import dice_lo_mismo, es_una_negativa

    verdades: list[Verdad] = []
    paginas: dict[int, list[int]] = {}
    for numero, fila in enumerate(filas, start=1):
        if not isinstance(fila, Mapping):
            continue
        pagina = fila.get("pagina_inicial")
        if isinstance(pagina, int):
            paginas.setdefault(pagina, []).append(numero)
        revision = fila.get("revision_del_nombre")
        if not isinstance(revision, Mapping) or revision.get("estado") not in _NOMBRE_DECIDIDO:
            continue
        nombre = validar(NOMBRE, fila.get("nombre"))
        if (de_la_regla := _verdad_de_la_regla(revision, nombre, numero, pagina, libro, habilidad, fecha)) is not None:
            verdades.append(de_la_regla)
            continue
        de_la_ia = str(revision.get("de_la_ia") or "")
        if not nombre or es_una_negativa(de_la_ia) or not dice_lo_mismo(de_la_ia, nombre):
            continue
        lecturas = [str(texto) for texto in dict.fromkeys(revision.get("lecturas") or []) if texto]
        del_padron = [str(texto) for texto in revision.get("padron") or [] if texto]
        if not any(dice_lo_mismo(otra, nombre) for otra in (*lecturas, *del_padron)):
            continue
        # Sólo enseña lo que lee este nombre -- lo demás es otro renglón --, y
        # escrito como el valor (``validar``): «MUÑOZ» frente a «MUNOZ» no es un
        # error de lectura, es la forma de escribirlo.
        lecturas = [validar(NOMBRE, texto) or texto for texto in lecturas if lee_el_mismo_nombre(texto, nombre)]
        leido = validar(NOMBRE, revision.get("leido"))
        leido = leido if leido and lee_el_mismo_nombre(leido, nombre) else None
        de_la_ficha = revision.get("pagina_de_la_ficha")
        verdades.append(
            Verdad(
                campo=NOMBRE,
                valor=nombre,
                fuente=CONSENSO,
                leido=leido if leido and leido != nombre else None,
                lecturas={
                    **{f"lectura {orden}": texto for orden, texto in enumerate(lecturas, start=1)},
                    "ia": validar(NOMBRE, de_la_ia) or de_la_ia,
                },
                habilidad=habilidad,
                libro=libro,
                pagina=de_la_ficha if isinstance(de_la_ficha, int) else pagina if isinstance(pagina, int) else None,
                fila=str(numero),
                fecha=fecha,
            )
        )
    for documento in (revision_de_fechas or {}).get("detalle") or []:
        if not isinstance(documento, Mapping) or documento.get("estado") != _FECHA_CORREGIDA:
            continue
        pagina = documento.get("pagina")
        de_la_pagina = paginas.get(pagina, []) if isinstance(pagina, int) else []
        # La fila que corrigió, por su página; si el trabajo tiene filas y no
        # se sabe cuál, no se adivina.
        if filas and len(de_la_pagina) != 1:
            continue
        for correccion in documento.get("correcciones") or []:
            if not isinstance(correccion, Mapping) or correccion.get("precision") != "dia":
                continue
            bueno, leido = validar(FECHA, correccion.get("papel")), validar(FECHA, correccion.get("fila"))
            if not bueno or not leido or bueno == leido:
                continue
            verdades.append(
                Verdad(
                    campo=FECHA,
                    valor=bueno,
                    fuente=CONSENSO,
                    leido=leido,
                    lecturas={"fila": leido},
                    habilidad=habilidad,
                    libro=libro,
                    pagina=pagina if isinstance(pagina, int) else None,
                    fila=str(de_la_pagina[0]) if de_la_pagina else None,
                    fecha=fecha,
                )
            )
    return verdades
