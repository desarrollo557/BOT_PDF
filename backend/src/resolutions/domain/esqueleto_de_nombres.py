"""El esqueleto único del nombre de un PDF: «QUIÉN - QUÉ ES - DETALLE - DD-MM-AAAA».

El operador, 2026-12-10, con la lista de 280 posesiones de Medicina delante:
«unos llevan fecha, otros no, otros tienen un texto largo… necesito
estandarizar todos los nombres que agrega el bot, para tener una estructura
uniforme». Eligió:

* la fecha **siempre** al final, la del papel, y nunca sólo para desempatar
  -- menos en la posesión, que desde el 2026-12-11 no la lleva (abajo) --;
* para la posesión, «POSESION» y el cargo corto, cortado en palabra entera;
* sin persona legible, «NOMBRE ILEGIBLE» en su lugar, para que la estructura
  no se corra; el formulario en blanco sigue diciendo «SIN DILIGENCIAR»;
* para todas las habilidades menos las actas de grado, que conservan
  «NOMBRE - ESPECIALIDAD».

La posesión sin la fecha (el operador, 2026-12-11, con «… - POSESION NO. 168 -
PRACTICANTE EXTERNO - 15-06-1948» delante: «quita la fecha de la cadena de
parámetros»): «QUIÉN - POSESION No. N - CARGO». La fecha sigue
en las columnas de fechas del FUID; en el nombre la distinguen la persona y el
número de la diligencia.

El consecutivo «NN_» lo pone quien escribe el PDF, delante de esto. Los bloques
no cambian de lugar: lo que falta lo dice su bloque («NOMBRE ILEGIBLE», «CARGO
ILEGIBLE», «SIN FECHA») y el PDF va a Revisión; nada se inventa.
"""

from __future__ import annotations

import difflib
import re
import unicodedata

#: El bloque de quien, cuando el papel no deja leer la persona.
NOMBRE_ILEGIBLE = "NOMBRE ILEGIBLE"
#: El bloque del detalle, cuando el papel no deja leer el cargo.
CARGO_ILEGIBLE = "CARGO ILEGIBLE"
#: El bloque de la fecha, cuando ni el papel ni las vecinas la dan.
SIN_FECHA = "SIN FECHA"
#: Qué es: la diligencia de posesión de un cargo.
POSESION = "POSESION"
#: La diligencia cuyo número no se leyó ni lo dio la serie: lo dice su bloque,
#: como en las resoluciones («RESOLUCION SIN NUMERO-1962»), y va a Revisión.
SIN_NUMERO = "SIN NUMERO"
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

#: Los oficios con que empieza un cargo de verdad, en masculino singular: el
#: femenino y el plural los admite ``_OFICIO``. «PRACTICARTO» no es un cargo
#: aunque empiece como «Practicante» (el operador, 2026-12-10: «que sean
#: razonablemente reales»; 74 de 1.151 cargos entregados no lo eran).
OFICIOS = (
    "PRACTICANTE", "PREPARADOR", "PROFESOR", "CATEDRATICO", "JEFE", "MONITOR", "AYUDANTE", "AUXILIAR",
    "ASISTENTE", "INTERNO", "EXTERNO", "BIBLIOTECARIO", "SECRETARIO", "SUBSECRETARIO", "PORTERO", "ESCRIBIENTE",
    "DECANO", "VICEDECANO", "DIRECTOR", "SUBDIRECTOR", "RECTOR", "VICERRECTOR", "SINDICO", "TESORERO", "CONSERJE",
    "MAYORDOMO", "JURADO", "SUPLENTE", "ALUMNO", "SUSTITUTO", "REGISTRADOR", "DEPOSITARIO", "BACHILLER",
    "ENCARGADO", "PROSECTOR", "DISECTOR", "INSTRUCTOR", "INSPECTOR", "ADMINISTRADOR", "ALMACENISTA", "MEDICO",
    "ENFERMERO", "CELADOR", "MENSAJERO", "VIGILANTE", "CUIDADOR", "ANESTESISTA", "PASANTE", "EXAMINADOR",
    "PRESIDENTE", "VICEPRESIDENTE", "VOCAL", "DELEGADO", "REPRESENTANTE", "CONTADOR", "OFICIAL", "CONSERVADOR",
    "MIEMBRO", "JUEZ", "SIRVIENTE", "SERVIENTE", "FACULTATIVO", "TITULAR", "INTERINO", "VICE", "CURSO",
    "CATEDRA", "CLINICA", "ASIGNATURA", "DISECCION", "FINANCIERO", "LABORATORISTA", "FARMACEUTICO", "ECONOMO",
    "PAGADOR", "HABILITADO", "AGREGADO", "ODONTOLOGO", "CIRUJANO", "OPERADOR",
)
#: Lo que califica al oficio y el lector también deforma: «PRACTICANTE ELTERNO».
CALIFICATIVOS = (
    "INTERNO", "EXTERNO", "INTERINO", "TITULAR", "AUXILIAR", "AGREGADO", "HONORARIO", "SUPLENTE", "JURIDICO",
    "EXTRAORDINARIO", "ADJUNTO", "PRINCIPAL", "GENERAL", "DENTISTA", "PRIMERO", "SEGUNDO", "TERCERO",
)


def _con_su_genero(palabra: str) -> str:
    """La palabra con su femenino y su plural: «BIBLIOTECARI[OA]S?», «PROFESOR(?:A|ES|AS)?»."""
    if palabra.endswith("O"):
        return palabra[:-1] + "[OA]S?"
    if palabra.endswith(("OR", "AR", "AL", "ER")):
        return palabra + "(?:A|ES|AS)?"
    if palabra.endswith(("E", "A")):
        return palabra + "S?"
    return palabra + "(?:ES)?"


_OFICIO = re.compile("|".join(_con_su_genero(p) for p in sorted(OFICIOS, key=len, reverse=True)))
_CALIFICATIVO = re.compile("|".join(_con_su_genero(p) for p in sorted(CALIFICATIVOS, key=len, reverse=True)))
#: El ordinal delante del oficio o de la materia: «PRIMER VICE», «ANATOMIA 1A».
_ORDINAL = re.compile(r"PRIMER[OA]?|SEGUND[OA]|TERCER[OA]?|\d{1,2}(?:[OA]|ER)?")
_ENLACES_DEL_CARGO = frozenset({"DE", "DEL", "LA", "LAS", "LOS", "EL", "Y", "E", "EN", "A", "AL", "O"})


def empieza_por_un_oficio(texto: str | None) -> bool:
    """Si el texto abre con un oficio de la Facultad, con su ordinal delante si lo lleva: «PROFESOR DE …», «PRIMER VICE»."""
    palabras = str(texto or "").upper().split()
    if palabras and _ORDINAL.fullmatch(palabras[0]):
        palabras = palabras[1:]
    return bool(palabras) and _OFICIO.fullmatch(palabras[0]) is not None
#: Cómo fue nombrado, que el lector pega al cargo y no es él: «PREPARADOR POR
#: CONCURSO», deformado «POR CANCUSO», «EN PROPIEDAD», «AD HONOREM» (UPD3859677).
_COMO_FUE_NOMBRADO = re.compile(
    r"\b(?:EN\s+PROPIEDAD|EN\s+INTERINIDAD|(?:POR|FOR|EN)\s+C[AO]N[CK]\w*|AD\W{0,2}HONOREM|POR\s+NOMBRAMIENTO"
    r"|POR\s+(?:\w+\s+)?\(?\d+\)?\s+DIAS)\b"
)
#: Lo que acaba el cargo y todo lo de detrás: «… CON SUELDO MENSUAL DE $ 40».
_CON_SUELDO = re.compile(r"\s*\bCON\s+SUELDO\b.*$")
#: La materia o el lugar que sigue al oficio sin «de»: «PREPARADOR ANATOMIA
#: PATOLOGICA», «PRACTICANTE SALA RADIOGRAFIA». También abreviada: «ANAT».
MATERIAS = (
    "ANATOMIA", "HISTOLOGIA", "FISIOLOGIA", "QUIMICA", "BIOLOGIA", "BACTERIOLOGIA", "PARASITOLOGIA", "PATOLOGIA",
    "PATOLOGICA", "CIRUGIA", "CLINICA", "GINECOLOGIA", "OBSTETRICIA", "PEDIATRIA", "FARMACOLOGIA", "FARMACIA",
    "TERAPEUTICA", "HIGIENE", "MEDICINA", "RADIOLOGIA", "RADIOGRAFIA", "DERMATOLOGIA", "OFTALMOLOGIA",
    "PSIQUIATRIA", "NEUROLOGIA", "UROLOGIA", "TOPOGRAFICA", "EXPERIMENTAL", "FISICA", "BOTANICA", "ZOOLOGIA",
    "EMBRIOLOGIA", "SEMIOLOGIA", "TISIOLOGIA", "ODONTOLOGIA", "MICROBIOLOGIA", "BIOQUIMICA", "DISECCION",
    "LABORATORIO", "ANFITEATRO", "HOSPITAL", "SERVICIO", "CONSULTORIO", "SALA", "PENSIONADOS", "EMERGENCIA",
    "ENFERMERIA", "ESCRITURA", "ORTOGRAFIA", "MORAL", "INSTITUTO", "BIBLIOTECA", "FACULTAD", "ESCUELA",
    # Las que trajo el libro de posesiones 1947-1951 (UPD3859677, 2026-12-14).
    "CARDIOLOGIA", "ORGANICA", "INORGANICA", "QUIRURGICA", "PROPEDEUTICA", "HUMANA", "HEMATOLOGIA",
    "TRAUMATOLOGIA", "ORTOPEDIA", "OTORRINOLARINGOLOGIA", "NEUMOLOGIA", "ANESTESIA",
)
#: Lo que nunca sigue al oficio: «PRACTICANTE EL TENO», «PRACTICANTE Y PATINO».
_ARTICULOS = frozenset({"EL", "LA", "LOS", "LAS", "Y", "E", "O"})
#: Desde qué parecido una palabra deformada es el oficio: «PRACTICARTE» con
#: «PRACTICANTE» da 0,91; «PRACTICAR», 0,90. Y cuánto le debe sacar a la segunda.
PARECIDO_DEL_OFICIO = 0.8
_VENTAJA_DEL_OFICIO = 0.05


def _sin_tildes(texto: str) -> str:
    return unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().upper()


def quitar_como_fue_nombrado(cargo: str) -> str:
    """El cargo sin «por concurso», «en propiedad», «ad honorem», y sin el sueldo ni lo que le sigue.

    «PREPARADOR POR CONCURSO DE HISTOLOGIA» es «PREPARADOR DE HISTOLOGIA»: se quita
    la frase, no la materia que va detrás.
    """
    return _ESPACIOS.sub(" ", _COMO_FUE_NOMBRADO.sub(" ", _CON_SUELDO.sub("", cargo))).strip()


def es_cargo_con_sentido(cargo: str | None) -> bool:
    """Si lo leído es un cargo tal cual: empieza por un oficio entero y no lleva palabras rotas.

    «PRACTICANTE INTERNO» sí; «PRACTICARTO INTERNA», «PREPARADO», «JEFE DE FR» no.
    """
    palabras = re.sub(r"[^A-Z0-9 ]", " ", _sin_tildes(cargo or "")).split()
    if palabras and _ORDINAL.fullmatch(palabras[0]):
        palabras = palabras[1:]
    if not palabras or not _OFICIO.fullmatch(palabras[0]):
        return False
    return all(len(p) >= 3 or p in _ENLACES_DEL_CARGO or _ORDINAL.fullmatch(p) for p in palabras)


def _reparada(palabra: str, vocabulario: tuple[str, ...]) -> str | None:
    """La palabra del ``vocabulario`` que el lector deformó, si es una sola y muy parecida; ``None`` si no.

    Muy parecida: 0,8 de parecido con 0,05 de ventaja sobre la segunda, o las
    siete primeras letras que sólo comparte con ella -- «PRACTICARLO» es
    «PRACTICANTE», «PREPARADOS» es «PREPARADOR» --.
    """
    if len(palabra) < 5:
        return None
    del_principio = [buena for buena in vocabulario if len(palabra) >= 7 and buena[:7] == palabra[:7]]
    if len(del_principio) == 1:
        return del_principio[0]
    parecidos = sorted(
        ((difflib.SequenceMatcher(None, palabra, buena).ratio(), buena) for buena in vocabulario), reverse=True
    )
    mejor, buena = parecidos[0]
    segundo = parecidos[1][0] if len(parecidos) > 1 else 0.0
    return buena if mejor >= PARECIDO_DEL_OFICIO and mejor - segundo >= _VENTAJA_DEL_OFICIO else None


def cargo_con_sentido(cargo: str | None) -> str | None:
    """El cargo hecho real, o ``None`` si no lo es: la puerta final del cargo del nombre.

    * Lo que sigue a una palabra rota no es del cargo: «PRACTICANTE INTERNO EN UN»
      es «PRACTICANTE INTERNO».
    * El oficio y su calificativo deformados se reparan sólo si una única
      palabra real está muy cerca: «PRACTICARTE ELTERNO» → «PRACTICANTE EXTERNO».
    * Si aun así no empieza por un oficio, no es un cargo: ``None`` («CARGO ILEGIBLE»).
    """
    palabras = re.sub(r"[^A-Z0-9 ]", " ", _sin_tildes(cargo or "")).split()
    for i, palabra in enumerate(palabras):
        if len(palabra) < 3 and palabra not in _ENLACES_DEL_CARGO and not _ORDINAL.fullmatch(palabra):
            palabras = palabras[:i]
            break
    while palabras and palabras[-1] in _NO_CIERRA:
        palabras.pop()
    inicio = 1 if palabras and _ORDINAL.fullmatch(palabras[0]) else 0
    if len(palabras) <= inicio:
        return None
    if not _OFICIO.fullmatch(palabras[inicio]):
        reparada = _reparada(palabras[inicio], OFICIOS)
        if reparada is None:
            return None
        palabras[inicio] = reparada
    siguiente = inicio + 1
    if siguiente < len(palabras):
        detras = palabras[siguiente]
        if detras in _ARTICULOS:
            # Tras el oficio va «de» o su calificativo, nunca un artículo.
            palabras = palabras[:siguiente]
        elif detras not in _ENLACES_DEL_CARGO and not (
            _CALIFICATIVO.fullmatch(detras) or _OFICIO.fullmatch(detras) or _es_materia(detras)
        ):
            reparado = _reparada(detras, CALIFICATIVOS)
            # Lo que sigue al oficio sin ser enlace, calificativo, oficio ni
            # materia es lo que el lector deformó: «PRACTICANTE SOTURNO» queda
            # «PRACTICANTE»; «PRACTICANTE INTENUO DEL HOSPITAL», «… INTERNO DEL HOSPITAL».
            if reparado:
                palabras[siguiente] = reparado
            else:
                palabras = palabras[:siguiente]
    return " ".join(palabras)


def _es_materia(palabra: str) -> bool:
    """Si la palabra es una materia o un lugar, o su abreviatura de cuatro letras o más («ANAT»)."""
    return any(materia == palabra or (len(palabra) >= 4 and materia.startswith(palabra)) for materia in MATERIAS)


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
    texto = quitar_como_fue_nombrado(texto)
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
    return cargo_uniforme(cargo_con_sentido(" ".join(palabras)))


#: Las abreviaturas que no son el principio de una sola materia: «STA CLARA».
_ABREVIATURAS_DEL_CARGO = {"STA": "SANTA", "ORG": "ORGANICA", "INORG": "INORGANICA"}
#: El lugar que va siempre con «DEL»: «PRACTICANTE DE / AL / EN HOSPITAL» es
#: «PRACTICANTE DEL HOSPITAL». Los demás conservan el «DE» o «DEL» del papel
#: («AYUDANTE DE LABORATORIO»); si el papel no lo trae, «DE», o «DE LA» si es
#: un lugar en femenino.
_CON_DEL = frozenset({"HOSPITAL"})
_CON_DE_LA = frozenset({"SALA", "FACULTAD", "ESCUELA", "BIBLIOTECA"})
#: Los lugares en masculino, los únicos que admiten el «DEL» del papel: ante
#: una materia es «DE» («DEL PROP» es «DE PROPEDEUTICA»).
_EN_MASCULINO = frozenset({"HOSPITAL", "LABORATORIO", "SERVICIO", "INSTITUTO", "CONSULTORIO", "ANFITEATRO"})
#: Lo que el papel pone entre el oficio y su materia en lugar de «de»:
#: «PREPARADOR EN FARMACOLOGIA», «PRACTICANTE AL HOSPITAL», «… DEL CURSO FISIOLOGIA».
_EN_LUGAR_DE_DE = frozenset({"DE", "DEL", "EN", "AL"})
_RELLENO_SIN_DE = frozenset({"CURSO", "CATEDRA", "ASIGNATURA", "CLASE"})
#: Desde qué parecido una palabra rota detrás de «de» es la materia mal leída:
#: más alto que el del oficio, porque una materia rara no está en la lista.
#: «CARDIOTOLOGIA» da 0,92 con CARDIOLOGIA; «HEMATOLOGIA», que es otra materia,
#: 0,87 con DERMATOLOGIA (UPD3859677, 2026-12-14).
PARECIDO_DE_LA_MATERIA = 0.9


def _materia_completa(palabra: str) -> str:
    """La materia de la abreviatura -- «ANAT», «HIST», «EMBRIOL», «STA» --, si es el principio de una sola."""
    if palabra in _ABREVIATURAS_DEL_CARGO:
        return _ABREVIATURAS_DEL_CARGO[palabra]
    if len(palabra) < 4 or palabra in MATERIAS or _OFICIO.fullmatch(palabra) or _CALIFICATIVO.fullmatch(palabra):
        return palabra
    suyas = [materia for materia in MATERIAS if materia.startswith(palabra)]
    return suyas[0] if len(suyas) == 1 else palabra


def _materia_reparada(palabra: str) -> str | None:
    """La materia que el lector deformó tras «de» -- «FILOLOGIA» por FISIOLOGIA --, si es una sola y muy parecida."""
    if len(palabra) < 6 or palabra in MATERIAS:
        return None
    parecidos = sorted(((difflib.SequenceMatcher(None, palabra, m).ratio(), m) for m in MATERIAS), reverse=True)
    mejor, materia = parecidos[0]
    segundo = parecidos[1][0] if len(parecidos) > 1 else 0.0
    return materia if mejor >= PARECIDO_DE_LA_MATERIA and mejor - segundo >= _VENTAJA_DEL_OFICIO else None


def _enlace_de(materia: str, del_papel: str | None = None) -> list[str]:
    """El enlace entre el oficio y su materia: el del papel si es «DE» o «DEL», salvo «DEL HOSPITAL»."""
    if materia in _CON_DEL:
        return ["DEL"]
    if del_papel == "DEL" and materia in _EN_MASCULINO:
        return ["DEL"]
    if del_papel == "DE" or (del_papel == "DEL" and materia not in _CON_DE_LA):
        return ["DE"]
    if materia in _CON_DE_LA:
        return ["DE", "LA"]
    return ["DE"]


def cargo_uniforme(cargo: str | None) -> str | None:
    """El cargo con una sola forma en todo el libro: sin abreviaturas y con su «de» (el operador, 2026-12-14).

    Lo que el papel dice no cambia; cambia cómo se escribe:

    * las abreviaturas, enteras: «DIRECTOR DE ANAT» → «DIRECTOR DE ANATOMIA»,
      «HIST Y EMBRIOL» → «HISTOLOGIA Y EMBRIOLOGIA», «STA CLARA» → «SANTA CLARA»;
    * la materia tras el oficio, siempre con su enlace: «PREPARADOR ANATOMIA» y
      «PREPARADOR EN FARMACOLOGIA» → «PREPARADOR DE …»; «PRACTICANTE DE
      HOSPITAL» y «… AL HOSPITAL» → «PRACTICANTE DEL HOSPITAL»; «PREPARADOR DEL
      CURSO FISIOLOGIA» → «PREPARADOR DE FISIOLOGIA»;
    * el calificativo, sin enlace: «PRACTICANTE DE EXTERNO» → «PRACTICANTE EXTERNO»;
    * la materia rota tras «de», si una sola está muy cerca: «FILOLOGIA» → FISIOLOGIA.

    El oficio no se toca: «INTERNO», «PRACTICANTE» y «PRACTICANTE INTERNO» son
    lo que dice cada hoja (el cargo es el oficio real, 2026-12-11).
    """
    if not cargo:
        return cargo
    palabras = [_materia_completa(p) for p in cargo.split()]
    # La cabeza: el ordinal, el oficio y sus calificativos u otros oficios.
    cabeza = 1 if palabras and _ORDINAL.fullmatch(palabras[0]) else 0
    if cabeza < len(palabras) and _OFICIO.fullmatch(palabras[cabeza]):
        cabeza += 1
        while cabeza < len(palabras) and (
            _CALIFICATIVO.fullmatch(palabras[cabeza]) or _ORDINAL.fullmatch(palabras[cabeza])
        ):
            cabeza += 1
        resto = palabras[cabeza:]
        # «DE EXTERNO»: el calificativo no lleva enlace.
        if len(resto) >= 2 and resto[0] in _EN_LUGAR_DE_DE and _CALIFICATIVO.fullmatch(resto[1]):
            resto = resto[1:]
        # El enlace del papel y el relleno («DEL CURSO»), fuera: se pone el de la materia.
        sin_enlace = resto
        del_papel = None
        if sin_enlace and sin_enlace[0] in _EN_LUGAR_DE_DE:
            del_papel = sin_enlace[0]
            sin_enlace = sin_enlace[1:]
            if len(sin_enlace) >= 2 and sin_enlace[0] in _RELLENO_SIN_DE and sin_enlace[1] not in _EN_LUGAR_DE_DE:
                # «DEL CURSO FISIOLOGIA»: el relleno se va y el enlace es «DE».
                sin_enlace, del_papel = sin_enlace[1:], "DE"
        if sin_enlace and sin_enlace is not resto and (reparada := _materia_reparada(sin_enlace[0])):
            sin_enlace = [reparada, *sin_enlace[1:]]
        if sin_enlace and sin_enlace[0] in MATERIAS:
            resto = [*_enlace_de(sin_enlace[0], del_papel), *sin_enlace]
        palabras = [*palabras[:cabeza], *resto]
    while palabras and len(" ".join(palabras)) > LARGO_DEL_CARGO:
        palabras.pop()
    while palabras and palabras[-1] in _NO_CIERRA:
        palabras.pop()
    return " ".join(palabras) or None


def nombre_de_la_posesion(
    persona: str | None,
    cargo: str | None,
    *,
    numero: str | None = None,
    en_blanco: bool = False,
) -> str:
    """«HUGO PARDO RUIZ - POSESION No. 5 - PROFESOR TITULAR DE FISIOLOGIA», sin la fecha (2026-12-11).

    ``persona`` es la ya validada: ``None`` si el papel no la deja leer, y
    entonces su bloque dice «NOMBRE ILEGIBLE». La diligencia en blanco dice
    «SIN DILIGENCIAR» en ese lugar: no es de nadie. El número de la diligencia,
    si el papel lo trae, va con lo que es: «POSESION No. 5»; si no, «POSESION
    SIN NUMERO» (el operador, 2026-12-14: «173_NOMBRE - POSESION -
    PRACTICANTE EXTERNO» se saltaba el número sin decirlo).
    """
    quien = SIN_DILIGENCIAR if en_blanco else (persona or NOMBRE_ILEGIBLE)
    que_es = f"{POSESION} No. {numero}" if numero else f"{POSESION} {SIN_NUMERO}"
    return " - ".join([quien, que_es, cargo_corto(cargo) or CARGO_ILEGIBLE])


_QUE_ES_LA_POSESION = re.compile(r"^POSESION(?: SIN NUMERO| NO\.? ?\S+)?$")


def asunto_de_la_posesion(nombre: str) -> str:
    """El asunto de la posesión en el FUID, de su nombre: «POSESION PEDRO PEREZ CARGO PREPARADOR DE QUIMICA».

    El operador, 2026-12-11, con «CALIXTO MANOTAS - POSESION NO. 1 -
    PREPARADOR» delante: «Asunto: POSESION <persona> CARGO <cargo>», el número
    de la diligencia en «desde» y la cédula en «hasta». El nombre del PDF no
    cambia: sale de él para que el FUID y la carpeta digan la misma persona y
    el mismo cargo. La diligencia en blanco, «POSESION SIN DILIGENCIAR»; la
    anulada, con «ANULADA» al final.
    """
    partes = [p.strip() for p in str(nombre).split(" - ")]
    anulada = len(partes) > 3 and partes[-1].upper() == "ANULADA"
    if anulada:
        partes = partes[:-1]
    quien, cargo = partes[0], " - ".join(partes[2:])
    if quien.upper() == SIN_DILIGENCIAR:
        asunto = f"{POSESION} {SIN_DILIGENCIAR}"
    else:
        # «CARGO CARGO ILEGIBLE» no: «POSESION PEDRO PEREZ CARGO ILEGIBLE» (2026-12-15).
        cargo = "ILEGIBLE" if cargo.upper() == CARGO_ILEGIBLE else cargo
        asunto = f"{POSESION} {quien} CARGO {cargo}" if cargo else f"{POSESION} {quien}"
    return f"{asunto} ANULADA" if anulada else asunto


#: Una fecha entera del papel, «22-04-1997», la única cola que conserva el PDF de la posesión.
_FECHA_DE_LA_POSESION = re.compile(r"^\d{2}-\d{2}-\d{4}$")


def nombre_del_pdf_de_la_posesion(nombre: str, fecha: str | None = None) -> str:
    """«POSESION PEDRO PEREZ CARGO PREPARADOR DE BACTERIOLOGIA»: el PDF de la posesión, igual a su asunto del FUID.

    El operador, 2026-12-15: «la estructura de los nombres de posesiones será
    POSESION + NOMBRE + CARGO», «en el FUID y en el nombre del PDF… entre más
    uniforme mejor»; el PDF con su «NNN_» delante y el asunto sin él. El número
    de la diligencia va en «desde» y la fecha en sus columnas, no en el nombre;
    sólo el nombre que se repite en el libro lleva su ``fecha`` detrás, «… -
    22-04-1997», para tener un identificador único. Sale del esqueleto de
    siempre, «PEDRO PEREZ - POSESION No. 5 - PREPARADOR …», con el que razonan
    el agente del estándar y el recorte: la forma nueva se pone al final. Lo
    que el agente añadió para distinguirlo -- el número, el folio -- no pasa;
    la fecha, si no se da otra, sí. Lo que no es una posesión, igual.
    """
    if not es_nombre_de_posesion(nombre):
        return nombre
    partes = [p.strip() for p in str(nombre).split(" - ")]
    detras = partes[3:]
    anulada = any(p.upper() == "ANULADA" for p in detras)
    if fecha is None:
        fecha = next((p for p in detras if _FECHA_DE_LA_POSESION.match(p)), None)
    asunto = asunto_de_la_posesion(" - ".join([*partes[:3], *(["ANULADA"] if anulada else [])]))
    return f"{asunto} - {fecha}" if fecha else asunto


#: El PDF de la posesión en su forma de entrega (2026-12-15).
_POSESION_DE_ENTREGA = re.compile(
    # La persona no empieza por «DE»/«DEL» -- «POSESION DEL CARGO DE …» es el
    # título leído, no esta forma -- y ni ella ni el cargo llevan « - ».
    r"^POSESION (?P<quien>(?!DEL? )(?:(?! - ).)+?) CARGO (?P<cargo>(?:(?! - ).)+?)"
    r"(?P<anulada> ANULADA)?(?: - (?P<fecha>\d{2}-\d{2}-\d{4}))?(?P<copia> - COPIA)?$"
)
_EN_BLANCO_DE_ENTREGA = re.compile(
    r"^POSESION SIN DILIGENCIAR(?P<anulada> ANULADA)?(?: - (?P<fecha>\d{2}-\d{2}-\d{4}))?(?P<copia> - COPIA)?$"
)


def nombre_interno_de_la_posesion(nombre: str) -> str:
    """El PDF de la posesión en el esqueleto con que razonan el estándar y el recorte: la persona primero.

    «POSESION PEDRO PEREZ CARGO PORTERO ANULADA - 22-04-1997» es «PEDRO PEREZ -
    POSESION - PORTERO - ANULADA - 22-04-1997»; la diligencia en blanco,
    «SIN DILIGENCIAR - POSESION - SIN DILIGENCIAR». Lo demás, igual. Lo usan
    los que miden el nombre ya escrito (la puerta del estándar, la auditoría,
    el FUID): la forma nueva (2026-12-15) no es una falta.
    """
    texto = str(nombre or "")
    if blanco := _EN_BLANCO_DE_ENTREGA.match(texto):
        partes = [SIN_DILIGENCIAR, POSESION, SIN_DILIGENCIAR]
    elif posesion := _POSESION_DE_ENTREGA.match(texto):
        cargo = posesion.group("cargo")
        partes = [posesion.group("quien"), POSESION, CARGO_ILEGIBLE if cargo == "ILEGIBLE" else cargo]
        blanco = posesion
    else:
        return texto
    if blanco.group("anulada"):
        partes.append("ANULADA")
    if blanco.group("fecha"):
        partes.append(blanco.group("fecha"))
    # La misma hoja escaneada otra vez (2026-12-15).
    if blanco.group("copia"):
        partes.append("COPIA")
    return " - ".join(partes)


def es_pdf_de_posesion(nombre: str | None) -> bool:
    """Si el nombre (sin «NN_» ni «.pdf») tiene la forma de entrega de la posesión, «POSESION NOMBRE CARGO …»."""
    texto = str(nombre or "")
    return nombre_interno_de_la_posesion(texto) != texto


#: Los asuntos del FUID que dictó el operador el 2026-12-11 para la persona de
#: un acta de grado o de una posesión: un solo bloque, sin « - ».
_ASUNTO_DE_UNA_PERSONA = re.compile(r"^(?:ACTA DE GRADO(?: No\. \S+)?|POSESION) (?!.* - )\S")


def es_asunto_de_una_persona(asunto: str | None) -> bool:
    """Si el asunto del FUID es «ACTA DE GRADO [NO. N] NOMBRE[ - TITULO]» o «POSESION NOMBRE CARGO …».

    Formas dictadas por el operador (2026-12-11 y, la del acta de grado con su
    título, igual a su PDF, 2026-12-14): el reglamento de nombres no las
    «arregla».
    """
    from .acta_grado import es_nombre_del_acta_de_grado

    texto = str(asunto or "")
    if texto.upper().startswith("ACTA DE GRADO COLECTIVA"):
        return False
    # La posesión repetida en el libro lleva su fecha detrás, «… - 22-04-1997» (2026-12-15).
    return bool(_ASUNTO_DE_UNA_PERSONA.match(texto)) or es_nombre_del_acta_de_grado(texto) or es_pdf_de_posesion(texto)


def es_nombre_de_posesion(nombre: str | None) -> bool:
    """Si el nombre (sin su «NN_» ni su «.pdf») tiene el esqueleto de la posesión."""
    partes = [p.strip() for p in str(nombre or "").upper().split(" - ")]
    # Tres bloques desde el 2026-12-11; los de antes, con la fecha, son cuatro.
    return len(partes) >= 3 and bool(_QUE_ES_LA_POSESION.match(partes[1]))
