"""El nombre y la cédula de un graduado, decididos entre todas las lecturas de su hoja.

Una misma hoja se lee varias veces -- la capa del escáner, Tesseract sobre la
franja del graduado, la hoja con la tinta realzada y, si se pidió, la IA -- y
cada lectura se equivoca en un sitio distinto. Medido sobre la caja de
Odontología: «ROSA HARÍA CABALLERO MONTÜXA», «ROSA VARIA CABALLERO MONTOYA» y
«MOSA MARRA CABALLENO MONTOYA» son ROSA MARIA CABALLERO MONTOYA. Ninguna
lectura sola lo trae bien; votadas palabra a palabra, sí.

Aquí está lo que no depende de cómo se leyó:

* ``zona_del_nombre``: el nombre tal como va en el formulario, entre «al
  estudiante» y «portador de la cédula», con sus dos renglones, sin el relleno
  de la máquina y sin lo que se le cuela del título o de la fecha;
* ``consenso``: el nombre que sale de votar las lecturas palabra a palabra, y
  si quedó confirmado o dudoso;
* ``consenso_de_cedulas``: lo mismo para la cédula.

Un diccionario de nombres -- una lista genérica más las palabras que se repiten
entre los graduados del mismo libro -- sólo desempata. Nunca reemplaza una
palabra que las lecturas confirman: usado solo, convertía URBINA en RINA.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass

#: Lo que el formulario dice antes del nombre: «al estudiante», «al
#: profesional», «a la señorita». El OCR los estropea -- «atediante»,
#: «EStUdiante» --, así que se reconocen por parecido.
#: «… examen final de Grado del Alumno JULIO PEREZ GOMEZ / Presidió el
#: acto…»: el formulario de Medicina de 1946-1975, con el nombre a mano al lado
#: de «Alumno» (lo señaló el operador el 2026-12-01; UPD3859700, UPD3859684).
_ANTES_DEL_NOMBRE = ("ESTUDIANTE", "PROFESIONAL", "EGRESADO", "EGRESADA", "ALUMNO", "ALUMNA")
#: «… el cuarto preparatorio de Grado que presentará el Sr. NOMBRE APELLIDO. Las
#: materias…»: sin «alumno», el tratamiento dice que sigue el nombre
#: (UPD3859683, el operador, 2026-12-01: «por razonamiento es el nombre»).
_TRATAMIENTOS = {"SENOR", "SENORA", "SENORITA", "SRITA", "SRTA", "SR", "SRA"}
#: Y lo que va después: «portador de la cédula», «con cédula», «identificado».
_DESPUES_DEL_NOMBRE = (
    "PORTADOR", "PORTADORA", "IDENTIFICADO", "IDENTIFICADA", "EXPEDIDA",
    # «Presidió el acto», «El Jurado Examinador»: lo que sigue al alumno.
    "PRESIDIO", "JURADO",
)
#: El renglón recortado que acaba en el nombre no trae lo de después: si tras
#: el rótulo quedan a lo sumo estas palabras, el final del texto cierra la zona.
PALABRAS_DE_UN_RENGLON = 6
PARECIDO_DEL_ROTULO = 0.72
#: Cuántas palabras, como mucho, hay entre los dos rótulos: dos renglones.
PALABRAS_DE_LA_ZONA = 16

#: Lo que nunca es parte de un nombre aunque se cuele en su zona: el título,
#: la fecha en letras, el formulario.
_NO_ES_NOMBRE = {
    "ESPECIALISTA", "ESPEC", "EN", "SALUD", "OCUPACIONAL", "ENFERMERA", "ENFERMERO",
    "ENFERMERIA", "LICENCIADA", "LICENCIADO", "LICENCIADAS", "MAGISTER", "ODONTOLOGO",
    "ODONTOLOGA", "TITULO", "COMO", "ESTUDIANTE", "PROFESIONAL", "PORTADOR", "PORTADORA",
    "CEDULA", "CIUDADANIA", "EXPEDIDA", "CARTAGENA", "BOLIVAR", "MIL", "NOVECIENTOS",
    "OCHENTA", "NOVENTA", "SETENTA", "DIAS", "MES", "ANO", "CON", "ENFASIS", "MATERNO",
    "PERINATAL", "URGENCIAS", "GERENCIA", "ACTA", "GRADO", "QUIEN", "SE", "LE", "EL",
    "AL", "OTORGA", "SEGUN", "CEREMONIA", "SOLEMNE", "UNIVERSIDAD", "FACULTAD",
    "DISPOSICIONES", "VIGENTES", "QUE", "PARA", "POR", "EJERCICIO", "PROFESION", "DIPLOMA",
    "ENTREGA", "JURAMENTO", "RIGOR", "AUTORIZA", "ESTE", "ES", "EQUIVALENTE", "ANTES",
    "PROMULGACION", "LEY", "TOMO", "HIZO", "ESPECIALIDAD", "SENORITA", "SENOR",
    # Lo de los títulos de especialización, que se cuela cuando el título se
    # leyó mal y no se puede restar entero: «Cuidados intensivos», «Quirófano
    # y recuperación».
    "INTENSIVOS", "INTENSIVO", "CUIDADO", "CUIDADOS", "QUIROFANO", "RECUPERACION",
    "QUIRURGICA", "QUIRURGICO", "ADMINISTRACION", "SERVICIOS", "HOSPITALARIOS",
    "INFANTIL", "NEFROLOGIA", "ONCOLOGIA", "PEDIATRIA", "FAMILIAR", "MENTAL", "PUBLICA",
    "AUDITORIA", "CALIDAD", "GESTION", "EPIDEMIOLOGIA", "ENFERMERAS", "MEDICO", "MEDICA",
    "CLINICA", "CRITICO", "ADULTO", "NEONATAL", "PSIQUIATRIA", "OBSTETRICIA",
    # Los meses de la fecha, que también se cuelan: «I DICIEMBRE DE ERIKA LENIS».
    # Sin JULIO, MAYO, ABRIL ni MARZO, que también son apellidos y nombres:
    # «EUGENIA JULIO ALVAREZ» está en la caja.
    "ENERO", "FEBRERO", "JUNIO", "AGOSTO", "SEPTIEMBRE", "SETIEMBRE", "OCTUBRE", "NOVIEMBRE",
    "DICIEMBRE",
}
#: Las palabras que unen un nombre y nunca se votan solas.
CONECTORES = {"DE", "DEL", "LA", "LAS", "LOS", "Y", "SAN", "SANTA", "VDA", "VIUDA"}

#: Lo que deja en el texto la imagen del Markdown del proveedor de OCR,
#: «![img-0.jpeg](img-0.jpeg)»: sin los signos, «IMG JPEG IMG JPEG», que se
#: entregó como nombre de 3 historias de Medicina (2026-12-09). Nunca es de un nombre.
DE_LA_IMAGEN = frozenset({"IMG", "JPEG", "JPG", "PNG"})

#: Cuántas palabras propias lleva como mucho una persona, sin contar «DE», «DEL»,
#: «LA»: «ANA MARIA DEL CARMEN ALVAREZ CASTILLO» son cinco. Medido sobre los PDF
#: ya entregados de la Universidad (2026-12-09): de las «personas» de seis
#: palabras o más ninguna era una -- el alumno pegado al renglón de su padre con
#: el oficio, una frase del acta --, y un asunto de resolución («NOMBRAR
#: COORDINADORES …») tampoco es nadie.
PALABRAS_DE_UNA_PERSONA = 5


def una_vez(nombre: str) -> str:
    """El nombre dicho una sola vez: «LARA PINO TOMAS LARA PINO TOMAS» es «LARA PINO TOMAS».

    La ficha que trae el nombre en dos casillas lo deja dos veces seguidas, a
    veces con las palabras en otro orden («RUBEN LARA PINO LARA PINO RUBEN»):
    79 PDF de la Universidad se entregaron así (2026-12-09). Queda la primera
    vez, como la escribe el papel. Cada mitad lleva por lo menos dos palabras:
    «PORTO PORTO» son dos apellidos, no una persona dos veces.
    """
    palabras = _sin_lo_pegado(nombre.split())
    mitad = len(palabras) // 2
    if mitad >= 2 and len(palabras) % 2 == 0 and sorted(palabras[:mitad]) == sorted(palabras[mitad:]):
        return " ".join(palabras[:mitad])
    return " ".join(palabras) if len(palabras) != len(nombre.split()) else nombre


#: Lo que el lector pega al final de un apellido cuando la frase sigue: «Pinedo- con el objeto».
_PEGADO_AL_FINAL = ("CON", "DEL", "EL", "EN", "DE", "Y")
#: Lo que tiene que quedar de la palabra sin lo pegado para ser otra del nombre.
_LETRAS_DE_LA_RAIZ = 4


def _sin_lo_pegado(palabras: list[str]) -> list[str]:
    """Las palabras sin la que es otra del mismo nombre con un conector pegado.

    «RAFAEL LARA PINEDOCON PINEDO» (UPD3859677 hoja 91, 2026-12-10):
    el lector pegó el «con el objeto» al apellido, y el voto lo dejó dos
    veces. Sólo si la raíz está entera en el nombre: «FALCON» o «CALDERON»
    solos no se tocan.
    """
    restantes = []
    for orden, palabra in enumerate(palabras):
        otras = set(palabras[:orden] + palabras[orden + 1 :])
        if any(
            palabra.endswith(pegado) and len(palabra) - len(pegado) >= _LETRAS_DE_LA_RAIZ and palabra[: -len(pegado)] in otras
            for pegado in _PEGADO_AL_FINAL
        ):
            continue
        restantes.append(palabra)
    return restantes


def mas_de_una_persona(nombre: str) -> bool:
    """Si lo que va en el lugar de una persona trae más palabras de las que tiene una, ya dicho una vez.

    «LARA PINO TOMAS RAFAEL LARA CONTADOR»: el alumno, su padre y el oficio del
    padre. No se adivina dónde acaba el alumno: se lee otra vez o va a Revisión.
    """
    propias = [p for p in re.findall(r"[A-ZÑ]+", una_vez(nombre).upper()) if p not in CONECTORES]
    return len(propias) > PALABRAS_DE_UNA_PERSONA
#: Los números en letras de la fecha: «noventa y siete» no es un apellido.
_NUMEROS_EN_LETRAS = {
    "UNO", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE", "DIEZ",
    "ONCE", "DOCE", "TRECE", "CATORCE", "QUINCE", "VEINTE", "TREINTA", "CUARENTA",
    "CINCUENTA", "SESENTA",
}

#: Lo que la máquina de escribir y el OCR confunden dentro de un nombre, medido
#: sobre la caja: «$ARAY» es SARAY, «5OCORRO» SOCORRO, «4l estudiante» al.
_CIFRA_POR_LETRA = str.maketrans({"$": "S", "5": "S", "0": "O", "1": "I", "|": "I", "4": "A", "8": "B"})
#: El relleno con que se completaba el renglón a máquina: «.X.X.X», «-----», «nnnn».
_RELLENO = re.compile(r"(?:[.,]?X){2,}[.,]?|[-_=—–~\"“”*#|]+|^[NMEO]{4,}$", re.IGNORECASE)


def clave(texto: str) -> str:
    """El texto en mayúsculas, sin tildes ni diéresis -- la Ñ se queda -- y sin signos."""
    texto = texto.upper().replace("Ñ", "\0")
    plano = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode()
    return plano.replace("\0", "Ñ")


#: El relleno con letras por medio: «.X.XeXoXoXoX.X» -- la e y la o son los
#: puntos del relleno leídos como letras --.
_RELLENO_CON_LETRAS = re.compile(r"[.,]*(?:X[.,EO]*){3,}[.,]*", re.IGNORECASE)


def _palabra_limpia(token: str) -> str:
    """Una palabra de nombre sin lo que el OCR le pega: cifras por letras, signos."""
    if _RELLENO_CON_LETRAS.fullmatch(token):
        return ""
    sin_relleno = _RELLENO_CON_LETRAS.sub("", _RELLENO.sub("", token))
    return re.sub(r"[^A-ZÑ]", "", clave(sin_relleno.translate(_CIFRA_POR_LETRA)))


#: Los rótulos que se parecen a palabras del resto del acta piden más parecido:
#: «la profesión de» no es «al profesional».
#: «ALUMNO» y «ALUMNA» sin margen: «ALUMNOS», en plural, es un acta colectiva,
#: y de ella no sale el nombre de nadie (el operador, 2026-12-01: «cuando sean
#: actas colectivas, no»).
_PARECIDO_EXIGIDO = {"PROFESIONAL": 0.9, "ALUMNO": 0.95, "ALUMNA": 0.95}
#: Lo que se parece a un rótulo y no lo es: «Delegado Estudiantil» firma el acta; su
#: nombre no es el del alumno (UPD3859700 págs. 34 y 46-48, 2026-12-02).
_NO_SON_ROTULOS = frozenset({"ESTUDIANTIL", "ESTUDIANTILES", "ESTUDIANTADO"})
#: Lo que sigue al nombre del alumno en la frase del acta: «del alumno: JUAN
#: PEREZ, quien finalizó…», «del alumno ANTONIO RIVAS B. Las materias…».
_TRAS_EL_ALUMNO = frozenset(
    # Sin «Y»: «DE LA HOZ Y MORA» es un apellido. Y el «alumno» que va detrás
    # del nombre: «del Sr. TEODORO M. VILLAR V. alumno de la Facultad» (1916, 2026-12-01).
    {"QUIEN", "QUE", "LAS", "LOS", "CON", "PARA", "EN", "FUE", "SE", "HA", "EL", "LA", "AL", "A", "LE", "POR", "ESTE", "ESTA",
     "ALUMNO", "ALUMNA", "ESTUDIANTE",
     # Y lo que abre la frase de después en los exámenes manuscritos: «…del
     # alumno N. Declarado abierto el Jurado», que el OCR lee también
     # «Señalado abierto» o «Incluido abierto» (UPD3859683, 2026-12-02).
     "DECLARADO", "DECLARADA", "SENALADO", "SENALADA", "INCLUIDO", "ABIERTO", "ABIERTA", "PRESIDIDO", "PRESIDIDA"}
)


def _es_rotulo(palabra: str, rotulos: Sequence[str]) -> bool:
    if len(palabra) < 6 or palabra in _NO_SON_ROTULOS:
        return False
    for rotulo in rotulos:
        exigido = _PARECIDO_EXIGIDO.get(rotulo, PARECIDO_DEL_ROTULO)
        if difflib.SequenceMatcher(None, palabra, rotulo).ratio() >= exigido:
            return True
    return False


def palabras_de(
    nombre: str | None, *, titulo: str | None = None, conocidas: Collection[str] = ()
) -> list[str]:
    """Las palabras de un nombre leído, limpias y sin lo que no es nombre.

    Une las letras de una palabra escrita espaciada -- «E D N A» es EDNA --,
    quita las palabras del título de esa misma acta -- «SARAY ELENA OCUPACIONAL
    CASTILLO» -- y las de la fecha en letras.
    """
    if not nombre:
        return []
    del_titulo = {clave(p) for p in (titulo or "").split()} - CONECTORES
    crudas = [_palabra_limpia(token) for token in nombre.split()]
    unidas: list[str] = []
    sueltas: list[str] = []
    for palabra in [*crudas, ""]:
        if len(palabra) == 1 and palabra != "Y":
            sueltas.append(palabra)
            continue
        if len(sueltas) >= 2:
            junta = "".join(sueltas)
            # «E DNA D N A»: la segunda tanda repite el final de la primera.
            if not (unidas and unidas[-1].endswith(junta)):
                unidas.append(junta)
        elif sueltas:
            # «C LAUDIA», «I VAN», «E DNA»: la letra suelta es la primera de la
            # palabra que sigue, si juntas son un nombre que se conoce.
            if palabra and (sueltas[0] + palabra) in conocidas:
                palabra = sueltas[0] + palabra
            else:
                unidas.append(sueltas[0])
        sueltas = []
        if palabra:
            unidas.append(palabra)
    return [
        p
        for p in unidas
        if p
        and not _no_es_nombre(p)
        and not _es_numero_en_letras(p)
        and (p in CONECTORES or p not in del_titulo)
    ]


def _no_es_nombre(palabra: str) -> bool:
    """Si es una palabra del formulario o del título, aunque mal leída: «RECUPERACIOON»."""
    if palabra in _NO_ES_NOMBRE:
        return True
    largas = [p for p in _NO_ES_NOMBRE if len(p) >= 8]
    corte = 0.8 if len(palabra) >= 10 else 0.88
    return len(palabra) >= 9 and bool(difflib.get_close_matches(palabra, largas, n=1, cutoff=corte))


#: La fecha en letras que se cuela, también mal leída: «SXETE» es SIETE.
_DE_LA_FECHA = _NUMEROS_EN_LETRAS | {"MIL", "NOVECIENTOS", "OCHENTA", "NOVENTA", "SETENTA"}


def _es_numero_en_letras(palabra: str) -> bool:
    """Si es un número de la fecha, aunque con una letra mal leída: «SXETE» es SIETE.

    Una sola letra y del mismo largo: con más holgura CASTRO pasaba por CUATRO
    y TERESA por TRES, y se perdían apellidos de verdad.
    """
    if palabra in _DE_LA_FECHA:
        return True
    return len(palabra) >= 5 and any(
        len(numero) == len(palabra) and sum(a != b for a, b in zip(numero, palabra, strict=True)) == 1
        for numero in _DE_LA_FECHA
    )


def _sin_conectores_sueltos(palabras: list[str]) -> list[str]:
    """Sin el «DE» que se cuela delante -- «DE JAIRO JOSE» -- ni el conector final.

    «DE LA OSSA» sí empieza por DE: va seguido de LA, LAS o LOS.
    """
    palabras = list(palabras)
    while palabras and palabras[0] in {"DE", "DEL", "Y"} and (
        len(palabras) < 2 or palabras[1] not in {"LA", "LAS", "LOS"}
    ):
        palabras.pop(0)
    while palabras and palabras[-1] in CONECTORES:
        palabras.pop()
    return palabras


def _ordenado(palabras: list[str]) -> list[str]:
    """Lo que nunca va así en un nombre, arreglado.

    * una letra suelta delante -- «A DES CARMEN» -- o detrás -- «TOVAR E» --:
      las iniciales van en medio («ANA J MONTAÑEZ»);
    * la misma palabra dos veces seguidas: «VILLADIEGO VILLADIEGO»;
    * un «Y» pegado a un conector: «ROSARIO DEL Y SOCORRO».
    """
    salida: list[str] = []
    for palabra in palabras:
        if salida and palabra == salida[-1] and palabra not in CONECTORES:
            continue
        if palabra == "Y" and salida and salida[-1] in {"DE", "DEL", "LA", "LAS", "LOS"}:
            continue
        salida.append(palabra)
    while salida and len(salida[0]) == 1 and salida[0] != "Y":
        salida.pop(0)
    utiles = [p for p in salida if p not in CONECTORES and len(p) > 1]
    while len(utiles) >= 2 and salida and len(salida[-1]) == 1:
        salida.pop()
    return salida


def _sin_trozos(palabras: list[str]) -> list[str]:
    """Sin el trozo de palabra que repite la siguiente: «GONZAL E GONZALEZ» es GONZALEZ."""
    salida: list[str] = []
    saltar_letra = False
    for indice, palabra in enumerate(palabras):
        siguientes = palabras[indice + 1 : indice + 3]
        if len(palabra) >= 4 and any(
            otra != palabra and otra.startswith(palabra) for otra in siguientes
        ):
            saltar_letra = True
            continue
        if saltar_letra and len(palabra) == 1:
            saltar_letra = False
            continue
        saltar_letra = False
        salida.append(palabra)
    return salida


#: Cuántas palabras, como mucho, tiene el nombre que sigue a «alumno».
PALABRAS_DEL_ALUMNO = 7
#: Lo que sigue a «señor» y no es un nombre: un cargo.
_CARGOS = frozenset(
    {"DECANO", "DECANA", "PRESIDENTE", "SECRETARIO", "SECRETARIA", "RECTOR", "VICERRECTOR", "VOCAL",
     "DIRECTOR", "DIRECTORA", "PROFESOR", "PROFESORA", "MINISTRO", "GOBERNADOR", "ALCALDE", "JEFE"}
)


#: «Declarado abierto el acto», como lo deforma el OCR de la letra a mano:
#: «Seclarado», «Oeclarado», «Abirto» (UPD3859683 págs. 194 y 218, 2026-12-02).
_ABRE_LA_FRASE_DE_DESPUES = re.compile(r"^(?:[DSO]ECLARAD|ABI?E?RT[OA]$)")
#: El adverbio en -mente: «debidamente», «legalmente». Desde nueve letras,
#: para que CLEMENTE siga siendo un nombre.
_ADVERBIO = re.compile(r"^[A-Z]{4,}MENTE$")
#: Lo que el OCR deja delante del nombre: «íT.», «eL» -- la minúscula y luego
#: la mayúscula en la misma palabra, que ninguna palabra de un nombre escribe
#: así -- y los signos sueltos («’», «■■»). UPD3859700 hoja 103, 2026-12-07.
_BASURA_DELANTE = re.compile(r"^(?:[^A-Za-zÁÉÍÓÚÑáéíóúñ]*|[^A-Za-zÁÉÍÓÚÑáéíóúñ]*[a-záéíóúñ]+[A-ZÁÉÍÓÚÑ]\W*)$")


def _sin_signos(palabra: str) -> str:
    """La palabra sólo con sus letras, la Ñ como N: «SEÑOR» es SENOR y «SEÑALADO» SENALADO.

    Sin esto la Ñ se perdía -- «SEOR» --, y «Señor» nunca era el tratamiento
    que sigue al nombre (UPD3859683, 2026-12-02).
    """
    return re.sub(r"[^A-Z]", "", palabra.replace("Ñ", "N"))


def _fin_tras_el_alumno(tokens: Sequence[str], claves: Sequence[str], inicio: int) -> int | None:
    """Dónde acaba el nombre que sigue a «alumno» en la frase de un acta de un solo alumno.

    «… del alumno: JUAN PEREZ GOMEZ, quien finalizó …», «… del alumno ANTONIO
    RIVAS B. Las materias de examen …», «… del Alumno JULIO PEREZ / Presidió el
    acto …» (Medicina 1913-1975, 2026-12-01): hasta la coma, hasta la palabra
    que sigue a un nombre en la frase (``_TRAS_EL_ALUMNO``) o hasta el rótulo
    de después. «De la», como en «DE LA HOZ», es del nombre. ``None`` si tras
    «alumno» no viene ningún nombre: «examinaron al alumno en la mencionada…».
    """
    siguiente = _sin_signos(claves[inicio + 1]) if inicio + 1 < len(claves) else ""
    anterior_al_rotulo = _sin_signos(claves[inicio - 1]) if inicio > 0 else ""
    if siguiente in _CARGOS or siguiente in _DE_UN_PROFESOR:
        return None  # «el señor Decano», «el Sr. Dr. N., Presidente»: un cargo o un profesor, no el alumno
    if anterior_al_rotulo in _CARGOS:
        return None  # «el Presidente Sr. J. M. N.»: quien tiene el cargo, no el alumno (UPD3859683 pág. 62)
    fin = inicio + 1
    while fin < len(tokens) and fin - inicio - 1 < PALABRAS_DEL_ALUMNO:
        limpia = _sin_signos(claves[fin])
        anterior = _sin_signos(claves[fin - 1]) if fin - 1 > inicio else ""
        if _ABRE_LA_FRASE_DE_DESPUES.match(limpia):
            break
        if limpia in _TRAS_EL_ALUMNO and not (limpia in ("LA", "EL", "LOS", "LAS") and anterior == "DE"):
            break
        if _es_rotulo(limpia, _DESPUES_DEL_NOMBRE):
            break
        if _ADVERBIO.match(limpia):
            break  # «… N. N.- debidamente autorizada»: el adverbio es de la frase de después
        fin += 1
        # «.-»: el punto y guion que cierra la frase de la máquina de escribir
        # (UPD3859700 hoja 103, 2026-12-07).
        if tokens[fin - 1].endswith((",", ";", ".-", ".—", ".–")):
            break
    return fin if fin > inicio + 1 else None


#: Lo que dice el acta de un solo alumno: «del Alumno», «al estudiante», «el
#: postulante», «el examinando».
_UN_SOLO_ALUMNO = re.compile(r"\b(?:ALUMN[OA]|ESTUDIANTE|POSTULANTE|EXAMINANDO|GRADUANDO|EGRESAD[OA])\b")
#: Y lo que dice la que es de varios aunque no traiga la frase con su lista:
#: la lista, la promoción, «los siguientes estudiantes». «Los alumnos» suelto
#: no: el acta de uno dice «fueron distribuidas entre los alumnos las
#: cuestiones» o «en presencia de los alumnos» (UPD3859683 pág. 57, 2026-12-02).
#: La lista, la de alumnos: «LISTA» suelta era la firma de un profesor mal
#: leída en el formulario de un solo alumno, «AL Lista. Mirozo» (UPD3859702
#: pág. 367, 2026-12-03).
_VARIOS_ALUMNOS = re.compile(
    r"\b(?:LISTA\s+(?:DE\s+)?(?:L[OA]S\s+)?(?:ALUMN|ESTUDIANT|GRADUAND|GRADUAD|EGRESAD|BACHILLER)\w*"
    r"|SIGUIENTE\s+LISTA|LISTA\s+SIGUIENTE"
    r"|PROMOCION|GRADUANDOS|EGRESADOS|SIGUIENTES\s+(?:ALUMN[OA]S|ESTUDIANTES|GRADUANDOS)"
    # El examen anual de un curso: «Alumnos inscritos», «el Jurado que ha de
    # examinar a los alumnos de tercer y cuarto año» (UPD3859682, 2026-12-07).
    r"|ALUMN[OA]S\s+INSCRITOS|EXAMINAR\s+A\s+LOS\s+(?:ALUMN[OA]S|ESTUDIANTES))\b"
)
#: Lo que sigue al «Sr.» de un profesor: «el Sr. Dr. N., Presidente de la Facultad».
_DE_UN_PROFESOR = frozenset({"DR", "DOCTOR", "DRES", "DRA", "PROFESOR", "PROF"})


#: A quiénes examina el acta de varios: los alumnos, y en los exámenes de
#: revisión y de admisión de 1926-1932 los aspirantes a ingresar (UPD3859689).
_QUIENES_SE_EXAMINAN = (
    r"alumn[oa]s|estudiantes|aspirantes|postulantes|bachilleres|j[óo]venes|candidatos|examinandos"
)
#: Y los que el acta nombra sin decir que son alumnos: «…un memorial suscrito
#: por los señores N. N. y N. N.», «Dígase a los memorialistas N. N. y N. N.»
#: (UPD3859689 págs. 97-98, 1929; el operador, 2026-12-07: «no estás buscando
#: muy bien en el papel»). «Los señores» también son los del jurado: valen sólo
#: si no lo son -- ni «compuesto de los señores», ni «los señores Doctores» --
#: y si el papel escribe a cada uno también en otro sitio (``alumnos_de_varios``).
_LOS_SENORES = r"memorialistas|peticionarios|solicitantes|se[ñn]or(?:es|itas)|sres\.?|srtas\.?"
#: Lo que sigue a «los señores» del jurado: «los Señores Doctores N. N.», «los señores Profesores».
_SENORES_DEL_JURADO = (
    r"(?!\W{0,3}(?:d(?:octo)?r(?:es|s|a|as)?|dres|profesor\w*|catedr[aá]tic\w*|miembros|consejer\w*|examinador\w*"
    r"|jurados?|decanos?|secretari\w*|vocales|rector\w*)\b)"
)
#: Lo que dice el acta delante de los del jurado: «el Jurado compuesto de los señores N. N.».
_COMPUESTO_DE = re.compile(
    r"\b(?:compuest|integrad|formad|constituid|presidid|conformad)[oa]s?\s+(?:de|por)\s+l[oa]s\s*$", re.IGNORECASE
)
#: «… presentados por los alumnos A, B, C y D, en el 1er examen
#: preparatorio» (UPD3859683, 1913), «… de los Tres alumnos A, B y C»: el
#: acta de varios. En el texto tal cual, con sus mayúsculas.
_LOS_ALUMNOS = re.compile(
    # «de -\nlos alumnos»: el guion del renglón entre las dos palabras (UPD3859700 pág. 112).
    # Y sin la preposición, tras lo que se hizo con ellos: «Fueron declarados
    # suficientemente preparados y por consiguiente aprobados los alumnos
    # siguientes: A, B, C…» (UPD3859689 págs. 66-67, 1926; el operador,
    # 2026-12-07: «¿no buscas los nombres?»).
    r"(?:\b(?:por|de|a)[\s\-–]+|\b(?:aprobad|reprobad|aplazad|declarad|examinad|calificad)[oa]s\s+)"
    r"l[oa]s\s+(?:(?:dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|\d{1,2})\s+)?"
    # «de los siguientes alumnos: A, B y C» (UPD3859689 págs. 164-168, 1944).
    r"(?:siguientes\s+)?"
    # «de los alumnos: Agapito N., Emiliano N., …», con los dos puntos (UPD3859689 pág. 163).
    # Y los aspirantes a ingresar de 1926-1932: «a los aspirantes N. y N.», «a
    # los Bachilleres N. y N.», «los postulantes N. y N.» (págs. 68-78).
    rf"(?:{_QUIENES_SE_EXAMINAN}|(?P<senores>{_LOS_SENORES}){_SENORES_DEL_JURADO})"
    # «los alumnos siguientes:», con «siguientes» detrás (1926).
    r"(?:\s+siguientes)?"
    # «a los alumnos de esta Facultad, señores: A y B» (1967), «de los alumnos
    # que finalizaron su Internado 1.961/1.962 señores: A 3,82 B 4,30» (1962);
    # UPD3859700, 2026-12-02.
    r"(?:\s+de\s+(?:esta|la)\s+Facultad(?:\s+de\s+[a-záéíóúñ]+(?:\s+y\s+[a-záéíóúñ]+)*)?(?=\s*(?:,|:|se[ñn]or|sres)))?"
    r"(?:\s+que\s+[^:;]{0,80}?(?=\s+(?:se[ñn]or|sres)))?"
    r"\W{0,3}(?:se[ñn]or(?:es|itas)|sres\.?|srtas\.?)?"
    rf"\s*:?\s+(?P<lista>(?:(?!\b(?:por|de|a)[\s\-–]+l[oa]s\s+(?:{_QUIENES_SE_EXAMINAN}))[^;:]){{3,300}})",
    re.IGNORECASE,
)
#: La nota que va tras cada alumno en la lista del acta: «… PEREZ 3,82 GUTIERREZ …».
_NOTA_EN_LA_LISTA = re.compile(r"\s*[-_.]*\s*\b[0-5][.,]\s?\d{1,2}\b\s*")
#: Donde acaba la lista de los alumnos en la frase: «… en el 1er examen», «…
#: A la 1 p.m. se declaró abierto el examen», «… Declarado abierto el Jurado».
_TRAS_LA_LISTA = re.compile(
    r"\b(?:en\s+el|en\s+la|en\s+los|en\s+las|para|con\s+el|que|quienes|el\s+resultado|el\s+jurado"
    r"|a\s+las?\s+\d|se\s+declar\w*|[dso]eclarad\w*|se[ñn]alad\w*|abiert\w*|presidid\w*|precid\w*"
    r"|las\s+siguientes|los\s+siguientes|fueron\s+llamad\w*"
    # «… José N. F. El Tribunal Examinador quedó…» (UPD3859689 pág. 189).
    r"|el\s+tribunal|el\s+c[oa]n?[cs]ejo"
    # «Abierto el acto», como lo deforma el OCR: «Aliento», «Ahiento», «Abirto».
    r"|aliento|ahiento|abirto)\b",
    re.IGNORECASE,
)
#: Lo que va entre «los alumnos» y sus nombres: «de los alumnos de la Facultad
#: N. N.», «de esta Facultad N. N.», «de la Facultad de M. y C. N., N. N.»
#: (UPD3859683, 2026-12-02); y el «=» o el «por» de delante.
_ANTES_DE_LA_LISTA = re.compile(
    r"^\s*(?:[=\-–—]+\s*)?(?:por\s+)?(?:de\s+(?:la|esta)\s+Facultad(?:\s+de\s+[^,]{1,25},)?\s*)?(?:[=\-–—]+\s*)?",
    re.IGNORECASE,
)
#: Dónde se separan dos alumnos de la lista: la coma, la «y», el punto tras una
#: palabra entera -- «Policarpo Lafont. Juan A. Ibarra» -- y no tras la inicial.
_ENTRE_ALUMNOS = re.compile(r",|;|\s+[yY]\s+|(?<=[A-Za-zÁÉÍÓÚÑáéíóúñ]{3})\.\s+(?=[A-ZÁÉÍÓÚÑ])")
#: De dónde viene el alumno de la lista de los exámenes de revisión de 1926-1932:
#: «, Bachilleres de la Universidad de Cartagena;», «, Bachiller del Colegio
#: Pinillos de Mompós;». Tras la coma del nombre, hasta la coma, el punto y
#: coma o el punto que la cierran; «a los Bachilleres de …» no es la aposición.
_DE_DONDE_VIENE = re.compile(r",\s*\bBachiller(?:es)?\s+(?:de|del)\b[^;,.]*[;,]?", re.IGNORECASE)


def alumnos_de_varios(texto: str | None) -> list[str]:
    """Los alumnos que nombra el acta de varios -- «por los alumnos A, B, C y D» --; vacío si no es de varios.

    El operador, 2026-12-01, con un acta de calificación de 1913 que nombra a
    cuatro: el acta de varios no lleva el nombre de uno solo. Cada alumno de la
    lista empieza en mayúscula, como los escribe el papel; el apellido solo
    vale («por los alumnos Vargas, Pape, James, Zapata y Castro»). Lo que sigue
    en minúscula -- «a los alumnos examinando las siguientes cuestiones» -- no
    es un alumno, y «en presencia de los alumnos.» no da ninguno. Hacen falta
    dos (2026-12-02, UPD3859683 págs. 3, 44 y 49).
    """
    plano = " ".join((texto or "").split())
    # El nombre partido por el guion del renglón: «Ma- nuel». Pero el guion
    # también rellena el renglón a máquina tras una palabra entera -- «…la nota
    # final de grado-» y abajo «de los alumnos: N. N. y N. N.» -- y unido
    # quedaba «gradode los alumnos»: la frase que ancla a los alumnos
    # desaparecía (UPD3859700 hoja 130, 2026-12-07). Las dos lecturas: unida y,
    # si así el papel no nombra a nadie, con el guion como espacio.
    unido = re.sub(r"(?<=[A-Za-zÁÉÍÓÚÑáéíóúñ])-\s+(?=[a-záéíóúñ])", "", plano)
    for seguido in dict.fromkeys((unido, re.sub(r"(?<=[A-Za-zÁÉÍÓÚÑáéíóúñ])-\s+", " ", plano))):
        if len(nombres := _alumnos_de_varios_en(seguido)) >= 2:
            return nombres
    return []


def _alumnos_de_varios_en(seguido: str) -> list[str]:
    """Los alumnos de la frase de varios en el texto ya seguido en un renglón; vacío si no nombra a dos."""
    # Y en mayúsculas: «PAN- TOJA» es PANTOJA, pero «QUINERO- MORALES» son dos
    # apellidos (UPD3859700, 2026-12-02).
    seguido = _APELLIDO_PARTIDO.sub(_juntar_el_apellido, seguido)
    # Lo que la lista dice de cada uno no es otro alumno, y su «;» no la acaba:
    # «… Raúl Vargas Vélez, Bachilleres de la Universidad de Cartagena;
    # Francisco N. N., Bachiller del Colegio San Pedro Claver de esta ciudad, y
    # José N. N., …» (UPD3859689 pág. 66, 1926).
    seguido = _DE_DONDE_VIENE.sub(",", seguido)
    for hallada in _LOS_ALUMNOS.finditer(seguido):
        if hallada.group("lista").lstrip().startswith((".", ",")):
            continue
        if _CARGO_ANTES_DE_LOS_ALUMNOS.search(seguido[max(0, hallada.start() - 30) : hallada.start()]):
            # «…Representante de los estudiantes de Post-Grado y N. N.»: el cargo
            # de quien firma, no la lista de los alumnos (UPD3859700 pág. 112).
            continue
        nombres = _los_de_la_lista(hallada)
        if hallada.group("senores") and hallada.group("senores").upper().startswith(("S", "Ñ")):
            # «Los señores» del jurado no son alumnos; los de un memorial sí, si el
            # papel los escribe también en otro sitio: «Dígase a los
            # memorialistas N. N. y N. N.» (UPD3859689 pág. 97).
            if _COMPUESTO_DE.search(seguido[max(0, hallada.start() - 40) : hallada.start("senores")]):
                continue
            nombres = [nombre for nombre in nombres if escrito_tambien_en(nombre, seguido, veces=2)]
        if len(nombres) >= 2:
            return nombres
    return []


#: Cuántas letras tiene por lo menos el apellido que confirma a un alumno en otro sitio del papel.
LETRAS_DEL_APELLIDO_QUE_CONFIRMA = 4


def escrito_tambien_en(nombre: str, texto: str, *, veces: int = 1) -> bool:
    """Si el papel escribe a este alumno en ``texto`` -- ``veces`` veces o más --: alguno de sus apellidos, no sólo el de pila.

    Es el margen mínimo de un nombre sacado de la hoja: dos sitios del papel
    que lo escriben -- arriba y en las calificaciones, en el memorial y en la
    resolución que le contesta -- (el operador, 2026-12-07).
    """
    palabras = re.sub(r"[^A-ZÑ ]", " ", clave(texto)).split()
    apellidos = [p for p in clave(nombre).split()[1:] if p not in CONECTORES and len(p) >= LETRAS_DEL_APELLIDO_QUE_CONFIRMA]
    return any(palabras.count(p) >= veces for p in apellidos)


def _tras_su_inicial(parte: str) -> list[str]:
    """La parte de la lista partida tras la inicial que acaba un alumno: «Jose N. J. Efrain N.».

    La lista sin comas del libro de supletorios (UPD3859689 pág. 45, 1946): la
    inicial con su punto tras el nombre y un apellido es el segundo apellido y
    acaba al alumno; en medio -- «Luis J. Torres» -- no.
    """
    trozos: list[str] = []
    actual: list[str] = []
    for palabra in parte.split():
        plenas = [p for p in actual if len(p.strip(".,")) >= 3]
        actual.append(palabra)
        if re.fullmatch(r"[A-ZÁÉÍÓÚÑ]\.", palabra) and len(plenas) >= 2:
            trozos.append(" ".join(actual))
            actual = []
    if actual:
        trozos.append(" ".join(actual))
    return trozos


def _los_de_la_lista(hallada: re.Match[str]) -> list[str]:
    """Los alumnos de la lista que sigue a «los alumnos», hasta lo primero que no es un alumno."""
    # La nota tras cada alumno, como una coma: «EFRAIM … PEREZ 3,82 GUTIERREZ …».
    lista = _NOTA_EN_LA_LISTA.sub(", ", hallada.group("lista"))
    lista = _TRAS_LA_LISTA.split(_ANTES_DE_LA_LISTA.sub("", lista, count=1) + " ", maxsplit=1)[0]
    nombres: list[str] = []
    # La lista empieza justo tras «alumnos» y acaba en lo primero que no es un
    # alumno: «el examen supletorio de los alumnos de Biología. El Consejo fue
    # integrado por los Profesores Drs. N. N., …» no nombra a ningún alumno, y
    # los profesores no son la lista (UPD3859689 págs. 15 y 17, 2026-12-02).
    for parte in (trozo for entre in _ENTRE_ALUMNOS.split(lista) for trozo in _tras_su_inicial(entre)):
        palabras = [palabra for palabra in re.sub(r"[^\wÑñ ]", " ", parte).split() if palabra]
        if not palabras:
            continue
        # El último alumno sin coma detrás: «… PINTO VEGA.- debidamente
        # autorizada…». El nombre acaba en la primera palabra en minúscula.
        corte = next(
            (i for i, palabra in enumerate(palabras) if i and palabra[:1].islower() and palabra.upper() not in CONECTORES),
            len(palabras),
        )
        if (
            not palabras[0][:1].isupper()
            or palabras[0].upper() in _NO_EMPIEZA_UN_ALUMNO
            or (corte < len(palabras) and corte < 2)
            or corte > PALABRAS_DEL_ALUMNO
            or not any(len(palabra) >= 3 and palabra[:1].isupper() for palabra in palabras[:corte])
        ):
            break
        nombres.append(" ".join(clave(palabra) for palabra in palabras[:corte]))
        if corte < len(palabras):
            break
    return nombres


#: El cargo delante de «los estudiantes»: «Representante de los estudiantes», «Delegado de los alumnos».
_CARGO_ANTES_DE_LOS_ALUMNOS = re.compile(r"\b(?:represent\w*|delegad\w*|vocer\w*|consejer\w*)\W*$", re.IGNORECASE)
#: Lo que nunca abre el nombre de un alumno de la lista: «El Jurado…», «Con el fin…».
_NO_EMPIEZA_UN_ALUMNO = frozenset({
    "EL", "LA", "LOS", "LAS", "UN", "UNA", "EN", "CON", "POR", "PARA", "SE", "QUE", "AL", "DEL", "A", "Y", "LE", "LES",
})  # fmt: skip
#: Las palabras cortas que son enteras: no se pegan a la de al lado aunque las parta el
#: renglón: «PAZ- REY», «DE- LA» (la revisión del 2026-12-02).
_ENTERAS_CORTAS = frozenset({
    "DE", "DEL", "LA", "LAS", "LOS", "Y", "SAN", "PAZ", "REY", "GIL", "RUA", "LUZ", "SOL", "MAR", "RIO", "ORO", "MAS",
    "LEY", "LEON", "VEGA", "MORA", "ROA", "DIAZ", "RUIZ", "SOSA", "MESA", "LARA", "CRUZ", "PAEZ", "BAEZ", "PENA", "PEÑA",
})  # fmt: skip
#: Un apellido en mayúsculas partido por el guion del renglón: «PAN- TOJA», «QUINERO- MORALES».
_APELLIDO_PARTIDO = re.compile(r"\b([A-ZÁÉÍÓÚÑ]{2,})-\s+([A-ZÁÉÍÓÚÑ]{2,})\b")


def _juntar_el_apellido(hallado: re.Match[str]) -> str:
    """El trozo corto va junto -- «PAN-TOJA» es PANTOJA --; dos trozos largos son dos apellidos."""
    uno, otro = hallado.group(1), hallado.group(2)
    if uno in _ENTERAS_CORTAS or otro in _ENTERAS_CORTAS:
        return f"{uno} {otro}"
    return uno + otro if min(len(uno), len(otro)) <= 3 else f"{uno} {otro}"


#: El examen de un grupo de alumnos, sin nombrarlos: «…el examen supletorio de
#: los alumnos de Biología», «…Examen Supletorio de Patología General a los
#: alumnos…» (UPD3859689, 2026-12-02).
_EXAMEN_DE_LOS_ALUMNOS = re.compile(
    r"\b(?:EXAMEN\w*|SU\w{0,2}LETORIO\w*|PREPARATORIO\w*|HABILITACION\w*)\b(?P<entre>.{0,90}?)"
    r"\b(?:DE|A|POR)\s+LOS\s+(?:ALUMN[OA]S|ESTUDIANTES)\b"
)


def habla_de_varios_alumnos(texto: str | None) -> bool:
    """Si la hoja es de varios alumnos: su lista, la promoción, o el examen «de los alumnos de» un curso.

    «En presencia de los alumnos» no cuenta: lo dice también el acta de uno.
    """
    plano = " ".join(re.sub(r"[^A-Z ]", " ", clave(texto or "")).split())
    if _VARIOS_ALUMNOS.search(plano) or _LOS_ASPIRANTES.search(plano) or alumnos_de_varios(texto):
        return True
    return any("PRESENCIA" not in hallado.group("entre") for hallado in _EXAMEN_DE_LOS_ALUMNOS.finditer(plano))


#: Las actas de los exámenes de revisión y de admisión de 1926-1932, siempre de
#: varios: «practicar los exámenes de revisión», «las composiciones de los
#: aspirantes», «el examen de los tres candidatos», «verificar los exámenes de
#: admisión para aspirantes a ingresar» (UPD3859689 págs. 62-113, 2026-12-03).
#: Y los exámenes de varios alumnos en plural: «practicar los exámenes de
#: habilitación en los cursos de…», «fueron examinados los alumnos que a
#: continuación se expresan», «examinados dichos alumnos» (págs. 160 y 179).
_LOS_ASPIRANTES = re.compile(
    r"\bLOS\s+(?:\w+\s+)?EXAMENES\s+(?:DE\s+(?:REVISION|ADMISION|HABILITACION|REVALIDACION)|SUPLETORIOS)\b"
    # «fue un examinador de los alumnos»: así lee el OCR «fueron examinados los alumnos» (pág. 178).
    r"|\bEXAMINAD\w{0,3}\s+(?:DE\s+|A\s+)?(?:DICH[OA]S|L[OA]S)\s+(?:ALUMN[OA]S|ESTUDIANTES)\b"
    r"|\b(?:DE|A|POR|PARA)\s+(?:LOS\s+)?(?:(?:DOS|TRES|CUATRO|CINCO|SEIS|SIETE|OCHO|NUEVE|DIEZ)\s+)?"
    r"(?:ASPIRANTES|POSTULANTES|BACHILLERES|CANDIDATOS|EXAMINANDOS)\b"
)


def habla_de_un_solo_alumno(texto: str | None) -> bool:
    """Si el texto de la hoja es el de un acta de un solo alumno: lo nombra en singular y no trae una lista.

    Es lo que obliga al bot a buscar su nombre con todo lo que tiene
    (2026-12-01, el operador: «saber cuándo un documento está dedicado a un
    solo estudiante y cuándo no… y cuando sepa que está el nombre, que se
    obligue»). «LISTA DE ALUMNOS», la promoción o el acta colectiva no lo son.
    """
    if habla_de_varios_alumnos(texto):
        return False
    plano = " ".join(re.sub(r"[^A-Z ]", " ", clave(texto or "")).split())
    return bool(_UN_SOLO_ALUMNO.search(plano)) or _examen_del_senor(plano)


#: El examen que nombra a su alumno sólo con el tratamiento: «… el examen del
#: Sr. N.», «… fue llamado a examen el Señor N.» (el operador, 2026-12-01:
#: «puedes también filtrar por la palabra alumno, o Sr.»).
_EXAMEN_DEL_SENOR = re.compile(r"\bEXAMEN\b(?P<entre>.{0,240}?)\b(?:DEL?|AL|EL)\s+(?:SR|SRA|SRTA|SRITA|SENOR|SENORA|SENORITA)\s+(?P<siguiente>[A-Z]+)")


def _examen_del_senor(plano: str) -> bool:
    """Si el examen nombra a su alumno con «Sr.» o «Señor» delante de un nombre, y no de un cargo («el señor Decano»)."""
    return any(hallado.group("siguiente") not in _CARGOS for hallado in _EXAMEN_DEL_SENOR.finditer(plano))


#: El cargo que va tras el nombre de quien firma: «Sr. N. N., Delegado estudiantil», «…, Jefe del Depto.».
_CARGO_DETRAS = re.compile(
    r"^\W*(?:DELEGAD|JEFE|DECAN|VICE|SECRETARI|PRESIDENT|DIRECTOR|REPRESENTANT|RECTOR|PROFESOR|COORDINADOR|SUB-?JEFE|MIEMBRO)"
)
#: Cuántas palabras del nombre se miran buscando la coma tras la que va el cargo.
PALABRAS_HASTA_EL_CARGO = 6


def _lleva_su_cargo_detras(tokens: Sequence[str], inicio: int, fin: int) -> bool:
    """Si tras el nombre que sigue al tratamiento va un cargo: «Sr. N. N., Delegado …» es quien firma."""
    for indice in range(inicio + 1, min(len(tokens), inicio + 2 + PALABRAS_HASTA_EL_CARGO)):
        if tokens[indice].rstrip().endswith((",", ";")) and indice + 1 < len(tokens):
            return bool(_CARGO_DETRAS.match(clave(tokens[indice + 1])))
    return fin < len(tokens) and bool(_CARGO_DETRAS.match(clave(tokens[fin])))


def zona_del_nombre(
    texto: str, *, titulo: str | None = None, conocidas: Collection[str] = ()
) -> str | None:
    """El nombre tal como va en el formulario: de «al estudiante» a «portador».

    Con sus dos renglones -- «al estudiante LEDA MARIA / GARCES GUERRA portador
    de la cédula» --, que es justo lo que se perdía al cortar en el primero.
    ``None`` si la hoja no trae esa zona o lo que hay no parece un nombre.
    """
    # «del alumno:JUAN B. PEREZ»: los dos puntos pegados al nombre (UPD3859700 pág. 105).
    texto = re.sub(r"(?i)\b(alumn[oa])\s*:\s*", r"\1 ", texto)
    # La palabra partida por el guion del renglón: «el Sr Presi- dente», que
    # sin unirla no se reconoce como cargo (UPD3859683 pág. 62, 2026-12-02).
    # Sólo entre minúsculas: «Le-Frane» es un apellido.
    texto = re.sub(r"(?<=[a-záéíóúñ])-\s+(?=[a-záéíóúñ])", "", texto)
    tokens = texto.split()
    claves = [clave(t) for t in tokens]
    for inicio, palabra in enumerate(claves):
        limpia = _sin_signos(palabra)
        if not (_es_rotulo(limpia, _ANTES_DEL_NOMBRE) or limpia in _TRATAMIENTOS):
            continue
        fin = None
        if limpia in ("ALUMNO", "ALUMNA") or limpia in _TRATAMIENTOS:
            fin = _fin_tras_el_alumno(tokens, claves, inicio)
            if fin is None:
                continue  # «al alumno en la mencionada Tesis»: no lo sigue un nombre
        for indice in range(inicio + 1, min(len(claves), inicio + 1 + PALABRAS_DE_LA_ZONA)) if fin is None else ():
            siguiente = _sin_signos(claves[indice])
            con_cedula = siguiente == "CON" and indice + 1 < len(claves) and claves[indice + 1].startswith("C")
            if _es_rotulo(siguiente, _DESPUES_DEL_NOMBRE) or con_cedula:
                fin = indice
                break
            # «PNORTADOR», «DORTADOR»: el rótulo con una letra de más o de menos.
            if "ORTADOR" in siguiente:
                fin = indice
                break
        if fin is None and 0 < len(claves) - inicio - 1 <= PALABRAS_DE_UN_RENGLON:
            fin = len(claves)
        if fin is None:
            continue
        # «…; Sr. SEBASTIAN N. N., Delegado estudiantil»: el nombre con su cargo
        # detrás es de quien firma el acta, no del alumno (UPD3859700 pág. 34).
        if limpia in _TRATAMIENTOS and _lleva_su_cargo_detras(tokens, inicio, fin):
            continue
        desde = inicio + 1
        while desde < fin - 1 and _BASURA_DELANTE.match(tokens[desde]):
            desde += 1
        palabras = _sin_conectores_sueltos(
            palabras_de(" ".join(tokens[desde:fin]), titulo=titulo, conocidas=conocidas)
        )
        utiles = [p for p in palabras if p not in CONECTORES]
        largas = [p for p in utiles if len(p) >= 3]
        if 2 <= len(utiles) <= 7 and len(largas) >= 2:
            return " ".join(palabras)
    return None


# -- el consenso --------------------------------------------------------------

#: Desde cuánto parecido dos palabras de lecturas distintas son la misma.
PARECIDO_DE_LA_MISMA = 0.72


def _parecido(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def _peso_al_alinear(a: str, b: str) -> float:
    """Lo que suma emparejar dos palabras: un conector casi nada.

    Sin esto el «Y» de una lectura se emparejaba con el «Y» de otra -- parecido
    perfecto -- y descolocaba MARRHA de su MARTHA.
    """
    if a in CONECTORES or b in CONECTORES:
        return 0.3 if a == b else 0.0
    if _una_confusion(a, b):
        # «IUZ» y «LUZ»: una sola letra de las que se confunden, aunque sea corta.
        return max(_parecido(a, b), PARECIDO_DE_LA_MISMA)
    return _parecido(a, b)


def _empareja(peso: float) -> bool:
    return peso == 0.3 or peso >= PARECIDO_DE_LA_MISMA


def _alinear(base: list[str], otra: list[str]) -> list[tuple[int, int]]:
    """Las parejas de palabras de dos lecturas que son la misma, sin cruzar el orden."""
    filas, columnas = len(base), len(otra)
    puntos = [[0.0] * (columnas + 1) for _ in range(filas + 1)]
    for a in range(1, filas + 1):
        for b in range(1, columnas + 1):
            parecido = _peso_al_alinear(base[a - 1], otra[b - 1])
            juntas = puntos[a - 1][b - 1] + parecido if _empareja(parecido) else -1.0
            puntos[a][b] = max(puntos[a - 1][b], puntos[a][b - 1], juntas)
    parejas: list[tuple[int, int]] = []
    a, b = filas, columnas
    while a and b:
        parecido = _peso_al_alinear(base[a - 1], otra[b - 1])
        if _empareja(parecido) and puntos[a][b] == puntos[a - 1][b - 1] + parecido:
            parejas.append((a - 1, b - 1))
            a, b = a - 1, b - 1
        elif puntos[a][b] == puntos[a - 1][b]:
            a -= 1
        else:
            b -= 1
    return parejas[::-1]


def parece_palabra_de_nombre(palabra: str) -> bool:
    """Si una palabra puede ser de un nombre: «MSCSDSS» o «AAAAANONO» no pueden."""
    if palabra in CONECTORES:
        return True
    if len(palabra) < 2 or not re.search(r"[AEIOU]", palabra):
        return False
    if (len(palabra) >= 7 and len(set(palabra)) <= 3) or (len(palabra) >= 9 and len(set(palabra)) <= 4):
        # «NAANNANCANAACANAA», «ECOCECCNEC»: el relleno de la máquina leído
        # como letras -- muchas y casi siempre las mismas --.
        return False
    return not (re.search(r"(.)\1\1", palabra) or re.search(r"[^AEIOUY]{5,}", palabra))


@dataclass(frozen=True, slots=True)
class Consenso:
    """El nombre que sale de votar las lecturas, y qué tan seguro es."""

    nombre: str | None
    #: Si cada palabra la conoce el diccionario o la confirman tres lecturas: con
    #: dos no basta, porque dos lecturas de la misma imagen se equivocan igual
    #: («PIÍAMA» en la capa y en la franja, por DIANA).
    confirmado: bool
    #: Cuántas lecturas tenían un nombre que votar.
    lecturas: int
    #: Si alguna palabra no la conoce el diccionario ni la repite otra lectura:
    #: eso sí es un nombre dudoso, que se dice en observaciones.
    dudoso: bool = False


#: Desde cuánto parecido una palabra desconocida es la conocida mal leída:
#: ANTONO es ANTONIO. Alto a propósito: URBINA no es RINA.
PARECIDO_PARA_CORREGIR = 0.9


#: Las letras que la máquina de escribir y el OCR confunden, medidas en la caja:
#: «HARIA» por MARIA, «SUILLERMO» por GUILLERMO, «MERCEDBB» por MERCEDES.
_CONFUSIONES = {
    frozenset(par) for par in ("SG", "HM", "BE", "KR", "CG", "IL", "OQ", "VY", "NM", "UO", "EF")
}


def _una_confusion(leida: str, conocida: str) -> bool:
    """Si dos palabras sólo se diferencian en una letra, y es una de las que se confunden."""
    if len(leida) != len(conocida) or len(leida) < 3:
        return False
    distintas = [(a, b) for a, b in zip(leida, conocida, strict=True) if a != b]
    return len(distintas) == 1 and frozenset(distintas[0]) in _CONFUSIONES


def calidad(palabras: Sequence[str], conocidas: Collection[str]) -> float:
    """Cuánto parece un nombre: palabras conocidas, posibles e imposibles."""
    total = 0.0
    for palabra in palabras:
        if palabra in CONECTORES or len(palabra) < 2:
            continue
        if palabra in conocidas:
            total += 2
        elif parece_palabra_de_nombre(palabra):
            # Una posible pero desconocida vale poco: no puede ganar a una conocida.
            total += 0.5
        else:
            total -= 2
    return total


def consenso(
    candidatos: Sequence[tuple[str | None, float]],
    conocidas: Collection[str] = (),
    *,
    titulo: str | None = None,
    de_pila: Collection[str] = (),
    apellidos: Collection[str] = (),
) -> Consenso:
    """El nombre de todas las lecturas, votado palabra a palabra.

    ``candidatos`` son los nombres leídos, cada uno con su peso -- una lectura
    de la IA cuenta doble --; ``conocidas``, las palabras que se saben de
    nombre. Se elige como base la lectura que más palabras confirmadas trae
    -- así gana la que tiene los apellidos sobre la que los cortó -- y cada una
    de sus palabras se cambia por la variante más votada entre las lecturas
    alineadas con ella; en un empate, la que el diccionario conoce.
    """
    conocidas = set(conocidas)
    lecturas = [
        (palabras_de(nombre, titulo=titulo, conocidas=conocidas), peso)
        for nombre, peso in candidatos
        if nombre
    ]
    lecturas = [(palabras, peso) for palabras, peso in lecturas if len(palabras) >= 2]
    if not lecturas:
        return Consenso(None, False, 0)

    def apoyo(palabra: str, propia: int) -> float:
        return sum(
            peso
            for indice, (otras, peso) in enumerate(lecturas)
            if indice != propia and any(_parecido(palabra, otra) >= PARECIDO_DE_LA_MISMA for otra in otras)
        )

    def puntos(indice: int) -> float:
        palabras = lecturas[indice][0]
        total = 0.0
        for palabra in palabras:
            if palabra in CONECTORES or len(palabra) < 2:
                continue
            if apoyo(palabra, indice) > 0 or palabra in conocidas:
                total += 1.0
            elif parece_palabra_de_nombre(palabra):
                # Una palabra posible que sólo trae esta lectura también cuenta:
                # es el apellido que las otras cortaron (DABEIBA, MONTAÑEZ NIÑO).
                total += 0.3
            else:
                total -= 1.0
        return total + 0.1 * lecturas[indice][1]

    base_indice = max(range(len(lecturas)), key=puntos)
    base = _con_lo_que_le_falta(
        list(lecturas[base_indice][0]), lecturas, base_indice, conocidas, de_pila, apellidos
    )

    # Cada palabra de la base, por la variante más votada de las alineadas.
    variantes: list[Counter] = [Counter({palabra: lecturas[base_indice][1]}) for palabra in base]
    for indice, (otras, peso) in enumerate(lecturas):
        if indice == base_indice:
            continue
        for en_base, en_otra in _alinear(base, otras):
            variantes[en_base][otras[en_otra]] += peso
    elegidas: list[str] = []
    for palabra, votos in zip(base, variantes, strict=True):
        if palabra in CONECTORES:
            elegidas.append(palabra)
            continue
        mejor = max(
            votos,
            key=lambda v: (votos[v], v in conocidas, parece_palabra_de_nombre(v), -abs(len(v) - len(palabra))),
        )
        if mejor not in conocidas:
            # Una variante conocida gana a la desconocida que se le parece,
            # aunque tenga menos votos: dos lecturas de la misma imagen se
            # equivocan igual -- ENCARDO por EDGARDO, HARIA por MARIA --, y el
            # diccionario no se equivoca de esa manera.
            conocidas_aqui = [
                v for v in votos if v in conocidas and _parecido(v, mejor) >= PARECIDO_DE_LA_MISMA
            ]
            if conocidas_aqui:
                mejor = max(conocidas_aqui, key=lambda v: votos[v])
        # Un empate entre una palabra imposible y una conocida lo gana la conocida
        # aunque tenga menos votos: «HARIA» contra «MARIA».
        if mejor not in conocidas and not parece_palabra_de_nombre(mejor):
            conocida = next((v for v in votos if v in conocidas), None)
            if conocida:
                mejor = conocida
        if mejor not in conocidas and votos[mejor] <= lecturas[base_indice][1]:
            # Nadie más la votó: si el diccionario conoce una casi igual, es ésa.
            parecida = difflib.get_close_matches(mejor, conocidas, n=1, cutoff=0.8)
            if parecida and not parece_palabra_de_nombre(mejor):
                mejor = parecida[0]
        if mejor not in conocidas and votos[mejor] < 2:
            # Las lecturas no se ponen de acuerdo -- VARIA, HARIA, ARIA, MARRA --
            # pero todas se parecen a una misma palabra conocida: es ésa (MARIA).
            mejor = _la_conocida_de_todas(votos, conocidas) or mejor
        if mejor not in conocidas and len(mejor) >= 3:
            casi = [
                c
                for c in difflib.get_close_matches(mejor, conocidas, n=1, cutoff=PARECIDO_PARA_CORREGIR)
                if c[0] == mejor[0]
            ] or [c for c in conocidas if _una_confusion(mejor, c)][:1]
            if casi:
                mejor = casi[0]
        elegidas.append(mejor)
    # Lo que no puede ser de un nombre se queda fuera: una palabra imposible
    # («NAANNANCANAACANAA») o un resto de dos letras que nadie conoce («UZ», «ME»).
    elegidas = [
        p
        for p in elegidas
        if p in CONECTORES
        or p in conocidas
        or len(p) == 1
        or (len(p) > 2 and parece_palabra_de_nombre(p))
    ]
    elegidas = _sin_conectores_sueltos(_ordenado(_sin_trozos(elegidas)))
    if len([p for p in elegidas if p not in CONECTORES and len(p) > 1]) < 2:
        return Consenso(None, False, len(lecturas))

    def votos_de(palabra: str) -> float:
        return sum(peso for otras, peso in lecturas if palabra in otras)

    confirmado = all(
        palabra in CONECTORES or palabra in conocidas or votos_de(palabra) >= 3
        for palabra in elegidas
    )
    dudoso = any(
        palabra not in CONECTORES
        and len(palabra) > 1
        and palabra not in conocidas
        and (votos_de(palabra) < 2 or not parece_palabra_de_nombre(palabra))
        for palabra in elegidas
    )
    return Consenso(" ".join(elegidas), confirmado, len(lecturas), dudoso)


#: Desde cuánto parecido una variante leída cuenta como la palabra conocida.
PARECIDO_A_LA_CONOCIDA = 0.75


def _la_conocida_de_todas(votos: Counter, conocidas: set[str]) -> str | None:
    """La palabra conocida a la que se parecen más variantes, si son al menos dos votos."""
    mejor, sus_votos = None, 0.0
    for variante in votos:
        for conocida in difflib.get_close_matches(variante, conocidas, n=3, cutoff=PARECIDO_A_LA_CONOCIDA):
            total = sum(
                v for otra, v in votos.items() if _parecido(otra, conocida) >= PARECIDO_A_LA_CONOCIDA
            )
            if total > sus_votos:
                mejor, sus_votos = conocida, total
    return mejor if sus_votos >= 2 else None


def _con_lo_que_le_falta(
    base: list[str],
    lecturas: list[tuple[list[str], float]],
    base_indice: int,
    conocidas: set[str],
    de_pila: Collection[str] = (),
    apellidos: Collection[str] = (),
) -> list[str]:
    """La base con el nombre de pila o el apellido que sólo trae otra lectura más completa.

    «GONZALEZ VIDES» lo leen bien dos lecturas y una tercera trae además
    «SUILLERMO» delante: es GUILLERMO. Sólo se añade lo que va antes de la
    primera palabra de la base o después de la última, de una lectura que
    contiene a la base entera, y si es una palabra conocida o casi.
    """
    for indice, (otras, _peso) in enumerate(lecturas):
        if indice == base_indice:
            continue
        parejas = _alinear(base, otras)
        utiles = [i for i, palabra in enumerate(base) if palabra not in CONECTORES]
        if len({a for a, _ in parejas} & set(utiles)) < len(utiles):
            continue
        primera, ultima = parejas[0][1], parejas[-1][1]
        # Delante sólo van nombres de pila, y detrás sólo apellidos: «ROSA MARIA
        # ANA» o «RUIZ STELLA» serían palabras de otro renglón.
        delante = [_conocida_o_none(p, set(de_pila) or conocidas) for p in otras[:primera]]
        detras = [_conocida_o_none(p, set(apellidos) or conocidas) for p in otras[ultima + 1 :]]
        if delante and all(delante) and len(delante) <= 2:
            base = [*delante, *base]
        if detras and all(detras) and len(detras) <= 2:
            base = [*base, *detras]
    return base


def _conocida_o_none(palabra: str, conocidas: set[str]) -> str | None:
    if palabra in conocidas:
        return palabra
    parecida = difflib.get_close_matches(palabra, conocidas, n=1, cutoff=0.8)
    return parecida[0] if parecida else None


def sin_perder_conocidas(
    leidas: Sequence[str], votadas: Sequence[str], conocidas: Collection[str]
) -> list[str] | None:
    """El nombre votado sin perder ninguna palabra conocida del leído, o ``None``.

    El voto no puede empeorar lo que ya estaba bien: si la lectura original
    traía EDGARDO y el voto dice ENCARDO, se repone EDGARDO en su sitio --
    el de la palabra desconocida que más se le parece --. Si no hay dónde
    reponerla, el voto no vale y se queda el nombre leído.
    """
    resultado = list(votadas)
    for palabra in leidas:
        if palabra not in conocidas or len(palabra) <= 2 or palabra in resultado:
            continue
        sitios = [
            i
            for i, otra in enumerate(resultado)
            if otra not in conocidas and otra not in CONECTORES and _parecido(palabra, otra) >= 0.5
        ]
        if not sitios:
            return None
        sitio = max(sitios, key=lambda i: _parecido(palabra, resultado[i]))
        resultado[sitio] = palabra
    return resultado


# -- la cédula ----------------------------------------------------------------

CIFRAS_DE_UNA_CEDULA = (6, 10)


def consenso_de_cedulas(candidatas: Sequence[tuple[str | None, float]]) -> tuple[str | None, bool]:
    """La cédula más votada entre las lecturas, y si más de una coincide.

    El «1» de más delante -- «133155659» por 33155659, del «No.l» leído como
    cifra -- se cuenta como la otra cuando otra lectura trae el número sin él.
    """
    votos: Counter = Counter()
    for cedula, peso in candidatas:
        cifras = re.sub(r"\D", "", cedula or "")
        if CIFRAS_DE_UNA_CEDULA[0] <= len(cifras) <= CIFRAS_DE_UNA_CEDULA[1]:
            votos[cifras] += peso
    if not votos:
        return None, False
    for cifras in list(votos):
        corta = cifras[1:]
        if cifras.startswith("1") and len(cifras) == 9 and corta in votos:
            votos[corta] += votos.pop(cifras)
    ordenadas = votos.most_common()
    ganadora, cuantos = ordenadas[0]
    empate = len(ordenadas) > 1 and ordenadas[1][1] == cuantos
    return (None if empate else ganadora), cuantos >= 2 and not empate
