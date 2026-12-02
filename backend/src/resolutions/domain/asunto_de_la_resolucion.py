"""Lo que resuelve una resolución, escrito para el asunto del FUID con la ortografía de siempre (2026-12-02).

El operador revisó el inventario de la carpeta 13 de Medicina:

    «en el inventario hay resoluciones manuscritas que están en mayúsculas y
    tienen poco texto… que esté todo el inventario estandarizado: no pueden
    estar las resoluciones de manuscritos en mayúsculas en el resuelve o el
    resumen y las otras, que están bien, diferentes. Las de manuscritos: sacar
    el resuelve y un resumen, pero manteniendo el estándar ortográfico».

En el mismo FUID, las actas de consejo llevan su rótulo en mayúsculas y, detrás,
un resumen en la ortografía de siempre: «ACTA DE CONSEJO DIRECTIVO - El Consejo
Directivo de la Facultad de Medicina, presidido por el Dr. …». Las resoluciones
llevaban todo en mayúsculas, con las palabras partidas por el renglón («DE-
PARTAMENTO»), la fórmula de cierre pegada («… DADA EN CARTAGENA A LOS 10 DÍAS…») y
cortadas con «…». Ahora, igual que las actas:

* ``en_ortografia_normal`` deja lo que resuelve como se escribe: sin los cortes
  del renglón, sin la fórmula de cierre ni puntos suspensivos y, si el papel
  lo trae todo en mayúsculas, en minúscula, con mayúscula al empezar, en los
  nombres tras «Dr.» o «Sr.» y en los de la Universidad.
* ``seccion_del_resuelve`` es lo que se le da a la IA para resumir: del
  RESUELVE a la fórmula de cierre.
* ``resumen_valido`` comprueba lo que contesta la IA: en la ortografía de
  siempre, entero y anclado al papel. Un nombre que la resolución no dice no
  entra.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Collection, Sequence

#: El guion con que el renglón parte una palabra: «de-\\npartamento», «SE- CRETARIO».
_GUION_DEL_RENGLON = re.compile(r"(?<=[A-Za-zÁÉÍÓÚÑÜáéíóúñü])-\s+(?=[A-Za-zÁÉÍÓÚÑÜáéíóúñü])")
#: La fórmula con que se cierra la resolución, que no es lo que resuelve.
_CIERRE = re.compile(
    r"\b(?:COMUN[IÍ]QUESE|PUBL[IÍ]QUESE|C[UÚ]MPLASE|NOTIF[IÍ]QUESE|REG[IÍ]STRESE|ARCH[IÍ]VESE"
    r"|DAD[AO]\s+EN\b|EXPEDID[AO]\s+EN\b"
    # «Todo en Cartagena, a los 3 días del mes de enero…» (UPD3859716, 2026-12-02).
    r"|(?:TODO|HECHO|DADO)\s+EN\s+CARTAGENA\b|EN\s+CARTAGENA\W{0,3}\s*A\s+LOS\s+\S+\s+(?:\(\s*\d+\s*\)\s+)?D[IÍ]AS\b)",
    re.IGNORECASE,
)
#: Lo que se lee del RESUELVE: «RESUELVE:», «Resuélvese», «RESUELVO».
_RESUELVE = re.compile(r"\bR\s?E\s?S\s?U\s?[EÉ]\s?L\s?V\s?(?:[EO]|ESE)\b\s*[:.;]?", re.IGNORECASE)
#: Desde cuántas letras una orden es lo que se resolvió y no un rótulo suelto.
LETRAS_DE_LA_ORDEN = 20
#: Cuánta parte de las letras en mayúscula hace que el texto venga en mayúsculas sostenidas.
PARTE_EN_MAYUSCULAS = 0.7
#: Hasta cuántas letras va lo que resuelve en el asunto: entero, pero no una página.
LETRAS_DEL_ASUNTO = 600
#: Cuánto texto se le da a la IA para resumir lo que resuelve.
LETRAS_PARA_RESUMIR = 4000

#: Lo que va delante del nombre de una persona y le da su mayúscula: «al Dr. Andres Lopez Mora».
_TRATAMIENTOS = frozenset({
    "DR", "DRA", "DRES", "SR", "SRA", "SRES", "SRTA", "SRITA", "SENOR", "SENORA", "SENORITA", "SENORES", "DOCTOR",
    "DOCTORA", "DOCTORES", "PROFESOR", "PROFESORA", "PROF", "DON", "DONA", "DN", "JOVEN", "ALUMNO", "ALUMNA", "BR",
    "LIC", "ING", "PBRO",
})  # fmt: skip
#: Las abreviaturas de los tratamientos, como se escriben: «Dr.», «Sr.», «Prof.».
_ABREVIATURAS = {
    "DR": "Dr", "DRA": "Dra", "DRES": "Dres", "SR": "Sr", "SRA": "Sra", "SRES": "Sres", "SRTA": "Srta",
    "SRITA": "Srita", "PROF": "Prof", "DN": "Dn", "BR": "Br", "LIC": "Lic", "ING": "Ing", "PBRO": "Pbro",
}  # fmt: skip
#: Lo que nunca es parte de un nombre propio y lo termina: «al Dr. Pedro Ruiz V. EN interinidad».
_ACABAN_EL_NOMBRE = frozenset({
    "EN", "A", "AL", "POR", "PARA", "COMO", "CON", "QUE", "EL", "LOS", "LAS", "SU", "SUS", "SE", "QUIEN", "CUYO",
    "PROFESOR", "PROFESORA", "DEL", "Y",
})  # fmt: skip
#: Los enlaces dentro de un nombre, que van en minúscula: «José de la Cruz».
_ENLACES = frozenset({"DE", "DEL", "LA", "LAS", "LOS", "Y"})
#: Los nombres de la Universidad y de la ciudad, que van con mayúscula.
_PROPIOS = {
    "UNIVERSIDAD": "Universidad", "FACULTAD": "Facultad", "CARTAGENA": "Cartagena", "BOLIVAR": "Bolívar",
    "COLOMBIA": "Colombia", "REPUBLICA": "República",
}  # fmt: skip
#: Lo que la IA contesta cuando no resume: «No puedo…», «El texto no…».
_NO_ES_UN_RESUMEN = re.compile(r"^\W*(?:NO\s+(?:PUEDO|ES\s+POSIBLE|HAY)|EL\s+TEXTO\s+NO|LO\s+SIENTO|NINGUNO)\b", re.IGNORECASE)
#: Las palabras con mayúscula del resumen que no hace falta encontrar en el papel.
_MAYUSCULAS_SIN_ANCLA = frozenset({
    "UNIVERSIDAD", "FACULTAD", "CARTAGENA", "BOLIVAR", "COLOMBIA", "REPUBLICA", "CONSEJO", "DIRECTIVO", "RECTOR",
    "DECANO", "DR", "DRA", "SR", "SRA", "SRTA", "PROF", "DON", "DONA", "HOSPITAL", "ESCUELA", "MEDICINA",
})  # fmt: skip
#: Cuánto se tiene que parecer una palabra del resumen a una del papel para estar en él.
PARECIDO_AL_PAPEL = 0.8
#: Cuántas palabras con mayúscula del resumen pueden no estar en el papel: ninguna. La IA
#: «corregía» un apellido del papel -- «Paredo» por «Pardo» --: si cambia un nombre,
#: el asunto lleva lo que resuelve el papel (UPD3859716, medido el 2026-12-02).
SIN_ANCLA_PERMITIDAS = 0


#: Lo que se le pide a la IA que resume lo que resuelve una resolución (2026-12-02).
#: Lee sólo el texto, nunca la imagen: se paga por los tokens y no por página.
INSTRUCCIONES_PARA_RESUMIR_EL_RESUELVE = (
    "Eres archivista de la Universidad de Cartagena (Colombia) y preparas el Formato Único de Inventario "
    "Documental. Recibes lo que RESUELVE una resolución de una facultad, transcrito de un libro escrito a mano o "
    "a máquina; puede traer errores de lectura y palabras partidas.\n\n"
    "Escribe en una o dos frases lo que resuelve, para el asunto del inventario:\n"
    "- En español, con la ortografía de siempre: mayúscula sólo al empezar, en los nombres propios y en las "
    "abreviaturas (Dr., Sr.); nada en mayúsculas sostenidas; con sus tildes.\n"
    "- Empieza por lo que se ordena, como lo dice el papel: «Nombra a…», «Concede licencia a…», «Fija las "
    "fechas de…».\n"
    "- Nombra a las personas con su nombre tal como está escrito, y di su cargo, el curso o lo que se les "
    "concede. Si el texto lista nombramientos, nómbralos a todos.\n"
    "- Conserva las cifras, los cursos y las fechas tal como están. No inventes ni completes nada que no se lea; "
    "si un nombre está ilegible, omítelo.\n"
    "- No incluyas el número de la resolución, «Comuníquese», «Dada en…» ni las firmas.\n"
    "- Máximo 70 palabras. Devuelve sólo el resumen, en texto plano, sin comillas ni viñetas."
)


def _plano(texto: str) -> str:
    return unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode().upper()


def _en_mayusculas(texto: str) -> bool:
    letras = [c for c in texto if c.isalpha()]
    return bool(letras) and sum(c.isupper() for c in letras) / len(letras) >= PARTE_EN_MAYUSCULAS


def _con_mayuscula(palabra: str) -> str:
    return palabra[:1].upper() + palabra[1:].lower()


#: Lo que lleva detrás su nombre propio: «Facultad de Medicina y Ciencias Naturales».
_INSTITUCIONES = frozenset({"FACULTAD", "ESCUELA", "UNIVERSIDAD", "HOSPITAL", "CLINICA", "INSTITUTO"})


#: Cuántas palabras puede llevar el nombre que sigue a un tratamiento o a una institución.
PALABRAS_DE_UN_NOMBRE = 6


def _clave(parte: str) -> str:
    return _plano(re.sub(r"[^\wÁÉÍÓÚÑÜáéíóúñü]", "", parte))


def _de_mayusculas_sostenidas(texto: str, conocidas: Collection[str]) -> str:
    """El texto escrito todo en mayúsculas, en minúscula: con mayúscula al empezar, en los nombres y en lo propio.

    El nombre que sigue a «Dr.», «Sr.» o «señor» lleva mayúscula hasta la coma o
    hasta lo que no es un nombre; sus enlaces -- «José de la Cruz» -- sólo si
    detrás sigue un nombre conocido: «Lopez la licencia» acaba en Lopez, y
    «profesor del curso» no abre ningún nombre. Lo que sigue a «Facultad de» o
    «Universidad de» va con mayúscula: «Facultad de Ciencias Sociales y Educación».
    """
    partes = re.split(r"(\s+)", texto.lower())
    indices = [i for i, parte in enumerate(partes) if parte and not parte.isspace()]
    modo, quedan, dentro = "", 0, 0
    for posicion, i in enumerate(indices):
        parte = partes[i]
        cuerpo = re.sub(r"[^\wÁÉÍÓÚÑÜáéíóúñü]", "", parte)
        clave = _plano(cuerpo)
        siguiente = _clave(partes[indices[posicion + 1]]) if posicion + 1 < len(indices) else ""
        inicial = bool(re.fullmatch(r"[a-zñ]\.,?;?", parte))
        sigue = False
        if clave in _ABREVIATURAS and parte.rstrip(",;:").endswith("."):
            partes[i] = parte.replace(cuerpo, _ABREVIATURAS[clave], 1)
        elif clave in _PROPIOS:
            partes[i] = parte.replace(cuerpo, _PROPIOS[clave] if clave == "BOLIVAR" else _con_mayuscula(cuerpo), 1)
        elif quedan and clave in _ENLACES and clave not in _TRATAMIENTOS:
            # El enlace sigue el nombre de una institución, o el de una persona
            # ya empezado si detrás va un nombre conocido u otro enlace.
            sigue = modo == "institucion" or (dentro > 0 and (siguiente in conocidas or siguiente in _ENLACES))
        elif quedan and (inicial or (clave and clave not in _ACABAN_EL_NOMBRE and clave not in _TRATAMIENTOS)):
            partes[i] = parte.replace(cuerpo, cuerpo.upper() if inicial else _con_mayuscula(cuerpo), 1)
            sigue, dentro = True, dentro + 1
        elif clave in conocidas and len(clave) > 3 and clave not in _TRATAMIENTOS:
            partes[i] = parte.replace(cuerpo, _con_mayuscula(cuerpo), 1)
        if clave in _TRATAMIENTOS or clave in _INSTITUCIONES:
            modo = "institucion" if clave in _INSTITUCIONES else "persona"
            quedan, dentro = PALABRAS_DE_UN_NOMBRE, 0
        elif quedan:
            quedan = quedan - 1 if sigue and not re.search(r"[,;:]$", parte) else 0
    return "".join(partes)


def en_ortografia_normal(texto: str | None, conocidas: Collection[str] = ()) -> str | None:
    """Lo que resuelve como se escribe: sin cortes de renglón, sin fórmula de cierre ni «…», y sin mayúsculas sostenidas.

    «LAMENTASE PROFUNDAMENTE LA MUERTE … PARA EL DE- PARTAMENTO DE BOLÍVAR» es
    «Lamentase profundamente la muerte … para el departamento de Bolívar»; «…
    AL DR. PEDRO RUIZ V. DADA EN CARTAGENA A LOS 10 DÍAS…» acaba en «al Dr.
    Pedro Ruiz V.». Lo que ya viene en minúscula se deja como está: sólo
    lleva mayúscula al empezar. ``None`` si no queda nada que diga qué resolvió.
    """
    if not texto or not texto.strip():
        return None
    limpio = _GUION_DEL_RENGLON.sub("", texto)
    cierre = next((c for c in _CIERRE.finditer(limpio) if c.start() >= LETRAS_DE_LA_ORDEN), None)
    if cierre is not None:
        limpio = limpio[: cierre.start()]
    limpio = " ".join(limpio.replace("…", " ").split()).strip(" ,;:-–—_«»\"“”")
    if len(limpio) > LETRAS_DEL_ASUNTO:
        # Entero, pero no una página: hasta la última frase o cláusula que cabe, sin «…».
        corte = max(limpio.rfind(signo, 0, LETRAS_DEL_ASUNTO) for signo in (". ", "; ", ", "))
        limpio = limpio[: corte if corte > LETRAS_DE_LA_ORDEN else LETRAS_DEL_ASUNTO].rstrip(" ,;:-–—")
    if len(limpio) < 3:
        return None
    if _en_mayusculas(limpio):
        limpio = _de_mayusculas_sostenidas(limpio, conocidas)
    return limpio[:1].upper() + limpio[1:]


def seccion_del_resuelve(paginas: Sequence[str]) -> str:
    """Lo que se le da a la IA para resumir: del RESUELVE a la fórmula de cierre, o la resolución entera si no lo trae."""
    texto = "\n".join(pagina or "" for pagina in paginas)
    hallado = _RESUELVE.search(texto)
    seccion = texto[hallado.end() :] if hallado else texto
    cierre = next((c for c in _CIERRE.finditer(seccion) if c.start() >= LETRAS_DE_LA_ORDEN), None)
    if cierre is not None:
        seccion = seccion[: cierre.start()]
    return _GUION_DEL_RENGLON.sub("", seccion).strip()[:LETRAS_PARA_RESUMIR]


def _palabras_del_papel(paginas: Sequence[str]) -> set[str]:
    return {p for p in re.findall(r"[A-Z]{2,}", _plano(_GUION_DEL_RENGLON.sub("", " ".join(paginas))))}


def _esta_en_el_papel(palabra: str, del_papel: set[str]) -> bool:
    if palabra in del_papel:
        return True
    return bool(difflib.get_close_matches(palabra, del_papel, n=1, cutoff=PARECIDO_AL_PAPEL))


def resumen_valido(resumen: str | None, paginas: Sequence[str]) -> str | None:
    """El resumen de la IA si sirve para el asunto; ``None`` si no.

    Sirve si está en la ortografía de siempre, entero -- sin «…» --, si
    resume y no se disculpa, y si sus nombres están en la resolución: cada
    palabra con mayúscula que no abre la frase tiene que estar en el papel,
    salvo lo de la Universidad. Así no entra un nombre que la resolución no
    dice, ni uno que la IA «corrigió».
    """
    if not resumen:
        return None
    # Sin las marcas de Markdown que la IA pone a veces: «*ad honorem*».
    limpio = " ".join(re.sub(r"[*_`#]+", "", resumen).replace("\n", " ").split()).strip(" \"'«»“”")
    if len(limpio) < LETRAS_DE_LA_ORDEN or len(limpio) > LETRAS_DEL_ASUNTO + 100:
        return None
    if "…" in limpio or "..." in limpio or _en_mayusculas(limpio) or _NO_ES_UN_RESUMEN.match(limpio):
        return None
    del_papel = _palabras_del_papel(paginas)
    sin_ancla = 0
    for numero, palabra in enumerate(re.findall(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+", limpio)):
        if numero == 0 or not palabra[:1].isupper() or len(palabra) < 3:
            continue
        clave = _plano(palabra)
        if clave in _MAYUSCULAS_SIN_ANCLA or _esta_en_el_papel(clave, del_papel):
            continue
        sin_ancla += 1
    if sin_ancla > SIN_ANCLA_PERMITIDAS:
        return None
    return limpio[:1].upper() + limpio[1:].rstrip(" ,;:-")
