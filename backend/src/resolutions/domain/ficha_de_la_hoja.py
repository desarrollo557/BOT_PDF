"""La ficha de cada hoja, y lo que el bot razona con ellas antes de cortar (2026-12-03).

El operador, 2026-12-03, con «64_SINCLAIR PINEDA JUAN - DOCTOR EN MEDICINA Y
CIRUGIA, EN FORMA» de UPD3859700 delante -- tres documentos en un PDF --: «solo
divides por seguir los patrones, pero no estás razonando al analizar las
páginas… necesito que vaya anotando cada característica, que analice cada
página antes de procesarla y deduzca».

Hasta aquí cada regla miraba un solo patrón y decidía sola: si «MES» se leía
«RAES» o «COLECTIVO» se leía «COrACTIVO», la hoja 88 no abría nada y se pegaba a
la 87, aunque la 87 cerrara con sus firmas y la 88 trajera su título, su «En la
ciudad de Cartagena, a los 6 días… de 1.966» y otra fecha. Y la hoja 89, la
«-2-» del acta colectiva de diciembre de 1966, iba con la 88, el acta de un solo
alumno de agosto, porque nada miraba que su lista empieza en el 31 y que cierra
el 22-12-1966, la fecha del acta que abre la 90.

Ahora cada hoja tiene su ficha -- membrete, título, apertura con su fecha,
«-2-», lista numerada, cierre con su fecha, si es de uno o de varios alumnos y
las marcas a mano de la esquina, cuando se leyeron -- y cada hoja se decide con
todas las pistas a la vez: **abre** otro documento, **sigue** al de delante o
**va con otra acta**, la suya, que no es la de delante: la hoja 2 escaneada
antes que la 1 (hojas 89 y 90), o detrás de otra acta cosida en medio (la
promoción de 1971: su hoja 1, el acta especial del 26-11-1971 y su hoja 2).
Cada decisión lleva sus razones escritas, para que quien revise vea por qué.

Las marcas de la esquina de UPD3859700, medidas en sus 132 hojas: arriba, a
tinta y con su raya, el **número de acta** del libro («#73»), uno por acta y
nunca en la hoja que la continúa; a la derecha, a lápiz, el **folio** del
archivo («55/V»: el folio 55, con su vuelto escrito). El número de acta abre,
pero no va en el orden del escaneo (la hoja 35 lleva el #29 y la 29 el #30; las
hojas 86-88 llevan el #42-#44, detrás del #54 de la 66): no se le pide que siga
al anterior.

**La IA mira la esquina antes de cortar** (fase 2, 2026-12-03), sólo con
«OCR + IA». El OCR de pago no lee esas marcas: con el membrete al lado devuelve
la esquina como una imagen (``![img-0.jpeg]``), y sin él no lee el «#». Lo lee
el chat con visión (``mistral-medium``), una hoja por consulta: primero las dos
esquinas de arriba y, si ahí no ve nada y el número decidiría algo, la franja
entera (el #61 de la hoja 74 va en el centro). Medido en UPD3859700 contra 23
hojas miradas en el papel: vio el número en 15 de las 17 que lo llevan y no
inventó ninguno en las 6 que no; la cifra exacta, en 9 de las 15 (el 4 y el 7,
el 5 y el 6 se le confunden). En el libro entero tomó una vez una cifra a
máquina por el número («1.976/77» de la hoja 130). Por eso del número sólo
cuenta que **está**: abre. Y su falta en un libro que numera cada acta dice que
la hoja sigue, pero no lo **prueba**. Se le piden también el folio y el año para
que no los confunda con el número, pero no se usan: el año se lo inventa en
hojas que no lo llevan, y el folio ya lo lee la cadena de siempre, con la
foliación seguida que lo comprueba.
"""

from __future__ import annotations

import difflib
import json
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date

from .fechas import MESES
from .puntas_del_documento import cierra_su_documento

#: Lo que decide cada hoja.
ABRE = "abre"
SIGUE = "sigue"
VA_CON_OTRA = "va con otra acta"


@dataclass(frozen=True, slots=True)
class MarcasDeLaEsquina:
    """Lo escrito a mano en las esquinas de arriba de la hoja: lo lee la IA, el OCR no."""

    #: El número de acta del libro, a tinta con su raya: «#73». Que esté es
    #: seguro; la cifra, no siempre (el 4 y el 7 se confunden a mano).
    numero_de_acta: int | None = None
    #: Si alguien miró la esquina. Sin «OCR + IA» nadie la mira, y su silencio no dice nada.
    leida: bool = False


#: Dónde se mira el número de acta, como fracciones de la hoja (x0, y0, x1, y1).
#: La primera mirada, las dos esquinas de arriba: a la izquierda bajo «FACULTAD DE
#: MEDICINA / SECRETARIA» hasta 1966, a la derecha bajo «Apartado Aéreo 1382» en
#: 1970 (UPD3859700). En una prueba, de 17 hojas numeradas vio 16, y ninguno en
#: 6 sin número.
ESQUINA_IZQUIERDA = (0.03, 0.03, 0.32, 0.22)
ESQUINA_DERECHA = (0.62, 0.03, 0.99, 0.23)
#: La segunda mirada, la franja de arriba entera: el número que va en el centro,
#: sobre el membrete, cuando el año ocupa la esquina («1965» y el #61 de la hoja
#: 74). Sola vio 15 de las 17: se le escapan otros, por eso va detrás.
FRANJA_DE_ARRIBA = (0.0, 0.0, 1.0, 0.23)

#: Lo que se le pide a la IA que mira la parte de arriba de una hoja. Se le piden
#: también el folio y el año para que no los tome por el número del acta: con
#: sólo el número, de diez hojas numeradas vio una (2026-12-03). Sólo cuenta el número.
INSTRUCCIONES_PARA_LEER_LA_ESQUINA = (
    "Eres un archivista que revisa un libro de actas de grado. La imagen es la parte de arriba de una hoja, con su "
    "etiqueta impresa a la izquierda (P62): o sus dos esquinas, una al lado de la otra, o la franja entera de lado "
    "a lado. Lo impreso a máquina o en imprenta no cuenta: el membrete, «UNIVERSIDAD DE CARTAGENA», «FACULTAD DE "
    "MEDICINA», «Apartado Postal 195», «Apartado Aéreo 1382», «Forma F3-19», «-2-», «Pág. Nº 2». Di de la etiqueta "
    "solo lo escrito A MANO:\n"
    "- numero_de_acta: el número del acta, a tinta: un signo # escrito deprisa (parece una H inclinada o una cruz) "
    "seguido de una o dos cifras, con una raya larga en diagonal por debajo que lo subraya. La raya no es una cifra. "
    "«#53» es 53. Puede ir a la izquierda, en el centro sobre el membrete o a la derecha. Mira cada cifra con "
    "cuidado: el 4 y el 7, el 5 y el 6, el 3 y el 8 se parecen a mano.\n"
    "- folio: el número a lápiz del archivo, a veces con «/V» detrás: «39/V», «57».\n"
    "- anio: un año escrito en grande a mano: «1966».\n"
    "Si una marca no está, o no se ve clara, null. No inventes ni deduzcas números de las hojas vecinas."
)
#: La forma de la respuesta: la hoja de la etiqueta con sus tres marcas.
ESQUEMA_DE_LA_ESQUINA = {
    "type": "object",
    "properties": {
        "hojas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "etiqueta": {"type": "integer"},
                    "numero_de_acta": {"type": ["integer", "null"]},
                    "folio": {"type": ["string", "null"]},
                    "anio": {"type": ["integer", "null"]},
                },
                "required": ["etiqueta", "numero_de_acta", "folio", "anio"],
            },
        }
    },
    "required": ["hojas"],
}
#: El número de acta más alto que se cree: «486» es la raya leída como cifra.
NUMERO_DE_ACTA_MAXIMO = 999


def marcas_de_la_respuesta(texto: str | None, pagina: int | None = None) -> MarcasDeLaEsquina:
    """Las marcas que la IA dice ver en la hoja ``pagina``, de su respuesta en JSON. Sin respuesta que se entienda, sin mirar.

    ``{"hojas": [{"etiqueta": 62, "numero_de_acta": 53, …}]}`` es la hoja mirada
    con el #53; ``null``, la hoja mirada sin número. Si la etiqueta no es la de
    la hoja, la única que haya. También vale «"#53"» como texto.
    """
    try:
        respuesta = json.loads(texto or "")
    except ValueError:
        return MarcasDeLaEsquina()
    hojas = respuesta.get("hojas") if isinstance(respuesta, dict) else None
    if not isinstance(hojas, list):
        return MarcasDeLaEsquina()
    hojas = [hoja for hoja in hojas if isinstance(hoja, dict) and "numero_de_acta" in hoja]
    suya = [hoja for hoja in hojas if hoja.get("etiqueta") == pagina] or (hojas if len(hojas) == 1 else [])
    if not suya:
        return MarcasDeLaEsquina()
    valor = suya[0]["numero_de_acta"]
    if isinstance(valor, str):
        cifras = re.search(r"\d{1,4}", valor)
        valor = int(cifras.group()) if cifras else None
    numero = valor if isinstance(valor, int) and not isinstance(valor, bool) and 1 <= valor <= NUMERO_DE_ACTA_MAXIMO else None
    return MarcasDeLaEsquina(numero_de_acta=numero, leida=True)


#: Cuántas hojas se miran primero, repartidas por el libro, para saber si numera
#: sus actas: si no, el resto no se paga.
HOJAS_DE_MUESTRA = 10
#: Cuántas de la muestra tienen que traer número para mirar el libro entero. En
#: un libro que numera cada acta lo trae más de la mitad de sus hojas.
NUMERADAS_EN_LA_MUESTRA = 2


def hojas_de_muestra(total: int, cuantas: int = HOJAS_DE_MUESTRA) -> list[int]:
    """Las hojas que se miran primero, repartidas de la primera a la última: las del principio pueden ser portadas."""
    if total <= cuantas:
        return list(range(1, total + 1))
    return sorted({1 + round(indice * (total - 1) / (cuantas - 1)) for indice in range(cuantas)})


def numera_sus_actas(marcas: Iterable[MarcasDeLaEsquina]) -> bool:
    """Si las esquinas miradas dicen que el libro numera sus actas a mano: al menos ``NUMERADAS_EN_LA_MUESTRA`` con número."""
    return sum(1 for marca in marcas if marca.numero_de_acta is not None) >= NUMERADAS_EN_LA_MUESTRA


def pide_otra_mirada(ficha: FichaDeLaHoja) -> bool:
    """Si a la hoja mirada sin número le vale la pena la franja entera: sólo si su número decidiría algo.

    No la que ya abre por su texto -- título y apertura -- ni la que dice ser la
    hoja 2 de su acta, que no lo lleva.
    """
    return (
        ficha.marcas.leida
        and ficha.marcas.numero_de_acta is None
        and not (ficha.titulo is not None and ficha.apertura)
        and ficha.pagina_del_acta is None
    )


@dataclass(frozen=True, slots=True)
class FichaDeLaHoja:
    """Lo que se ve en una hoja, rasgo por rasgo, antes de decidir nada."""

    pagina: int
    #: El membrete impreso arriba: «UNIVERSIDAD DE CARTAGENA», «Apartado Postal 195».
    membrete: bool = False
    #: El título con que abre el documento: «ACTA DE GRADO COLECTIVO», «ACTA No. 4».
    titulo: str | None = None
    #: La fórmula con que abre el acta: «En la ciudad de Cartagena, a los…».
    apertura: bool = False
    fecha_de_apertura: date | None = None
    #: El número de la hoja dentro de su acta: «-2-», «Pág. Nº 3».
    pagina_del_acta: int | None = None
    #: El primer y el último número de la lista numerada: «31-CORREA… 43-MILANES».
    lista: tuple[int, int] | None = None
    #: Si la hoja acaba como acaba un documento: «En constancia… se firma», las firmas.
    cierre: bool = False
    fecha_del_cierre: date | None = None
    #: «de los alumnos» (True), «del alumno» (False) o no lo dice (None).
    de_varios: bool | None = None
    marcas: MarcasDeLaEsquina = field(default_factory=MarcasDeLaEsquina)

    def rasgos(self) -> list[str]:
        """Cada característica de la hoja, en palabras: lo que el bot anota antes de decidir."""
        rasgos: list[str] = []
        if self.marcas.numero_de_acta is not None:
            rasgos.append(f"número de acta a mano en la esquina (la IA leyó #{self.marcas.numero_de_acta})")
        elif self.marcas.leida:
            rasgos.append("sin número de acta en la esquina")
        if self.membrete:
            rasgos.append("membrete impreso")
        if self.titulo:
            rasgos.append(f"título «{self.titulo}»")
        if self.apertura:
            rasgos.append("abre con «En la ciudad de…»" + (f" del {_dia(self.fecha_de_apertura)}" if self.fecha_de_apertura else ""))
        if self.pagina_del_acta:
            rasgos.append(f"dice que es la hoja {self.pagina_del_acta} de su acta")
        if self.lista:
            rasgos.append(f"lista numerada del {self.lista[0]} al {self.lista[1]}")
        if self.de_varios is not None:
            rasgos.append("habla de varios alumnos" if self.de_varios else "habla de un solo alumno")
        if self.cierre:
            rasgos.append("cierra con su fórmula o sus firmas" + (f" el {_dia(self.fecha_del_cierre)}" if self.fecha_del_cierre else ""))
        return rasgos or ["nada que la abra ni la cierre"]


@dataclass(frozen=True, slots=True)
class DecisionDeLaHoja:
    """Qué es la hoja respecto de la de delante, y por qué."""

    pagina: int
    decision: str
    razones: tuple[str, ...]
    #: Si las pistas bastan para mover el corte. Una decisión dudosa no cambia
    #: nada de lo que ya decidieron las reglas: se anota para quien revise.
    segura: bool = True
    #: La hoja que abre el acta con que va, cuando va con otra (``VA_CON_OTRA``).
    con: int | None = None
    #: Si la hoja que sigue lo prueba -- su «-2-», su lista que sigue la de
    #: delante -- y no sólo no abre nada: une aunque las reglas la hubieran
    #: separado (``SIGUE``).
    prueba: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "decision": self.decision,
            "razones": list(self.razones),
            "segura": self.segura,
            **({"con": self.con} if self.con is not None else {}),
            **({"prueba": True} if self.prueba else {}),
        }


# -- leer la hoja ----------------------------------------------------------------


def _plano(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode()
    return sin_tildes.upper()


def _dia(fecha: date | None) -> str:
    return fecha.strftime("%d-%m-%Y") if fecha else ""


#: Un renglón que dice algo: tres letras seguidas. Las manchas del escaneo que la
#: capa lee como «r^v-i!», «•a.» o «#» no cuentan.
_CON_PALABRAS = re.compile(r"[A-Z]{3}")
#: Lo que dice el membrete de la universidad, en renglones cortos: «FACULTAD DE
#: MEDICINA», «SECRETARIA», «Apartado Aéreo 1382», «(Sur America)», «DIVISION DE
#: CIENCIAS DE LA SALUD».
_MEMBRETE = re.compile(
    r"UNIVERSID|FACUL|SECRETAR|DECANAT|APART\w*|POSTAL|A\w?R[EO]+\b|\bSUR\s*AM|COLOMBIA|REPUBLICA|MINISTERIO"
    r"|DIVISI\w*\s+DE|CIENCIAS\s+DE\s+LA\s+SALUD"
)
#: Un renglón del membrete tiene a lo sumo estas palabras de tres letras; uno más
#: largo ya es el cuerpo.
PALABRAS_DEL_MEMBRETE = 5
#: Hasta cuántos renglones con palabras se mira la cabeza de la hoja.
RENGLONES_DE_LA_CABEZA = 14


def _es_membrete(renglon: str) -> bool:
    return len(re.findall(r"[A-Z]{3,}", renglon)) <= PALABRAS_DEL_MEMBRETE and bool(_MEMBRETE.search(renglon))


def _parecida(palabra: str, otra: str, minimo: float) -> bool:
    return difflib.SequenceMatcher(None, palabra, otra).ratio() >= minimo


#: Lo que califica al acta de grado en su título: «ACTA DE GRADO COLECTIVO».
CALIFICATIVOS_DEL_ACTA = ("COLECTIVO", "ESPECIAL", "INDIVIDUAL", "EXTRAORDINARIO", "PRIVADO", "PUBLICO")
#: «ACTA No. 4», «ACTA Nº 15», «ACTA # 22».
_ACTA_CON_NUMERO = re.compile(r"^\W{0,4}[AO]CTA\s*N\W{0,3}[O0]?\W{0,3}(\d{1,4})\b")


#: «ACTA DE GRADO» sin espacios: el OCR los pone y los quita -- «ACTK D.E GRADO» --.
_ACTA_DE_GRADO = "ACTADEGRADO"
#: Cuánto tiene que parecerse: «ACTA HE GRAIX)» lo es (0,73); «ACTA DE CONSEJO» no (0,64).
PARECIDO_DEL_TITULO = 0.7
#: Las palabras sueltas de una o dos letras que el OCR pone delante: «i' ACTA», «* ACTA».
BASURA_DELANTE = 2


def _partes_del_titulo(renglon: str) -> list[str] | None:
    """Las palabras que siguen a «ACTA DE GRADO» si el renglón empieza por él, aunque el OCR cambie letras.

    «ACTA PE GRADO CORACTIVO», «ACTK D.E GRADO COLECTIVO», «A0T^ DE GRADO;
    PROMOCION», «i' ACTA DE GRADO - Promoción 1.971» (UPD3859700 hojas 88, 100,
    99 y 102): la regla de siempre pedía las tres palabras enteras y en su sitio.
    """
    palabras = re.findall(r"[A-Z]+", renglon.replace("0", "O"))
    mejor: tuple[float, int, int] | None = None
    for delante in range(BASURA_DELANTE + 1):
        if delante and (delante > len(palabras) or len(palabras[delante - 1]) > 2):
            break
        for cuantas in (2, 3, 4):
            junto = "".join(palabras[delante : delante + cuantas])
            if not junto.startswith("A") or len(junto) < len(_ACTA_DE_GRADO) - 2:
                continue
            # Se compara lo que ocupa el título y no más: la basura que el OCR
            # pega detrás -- «ACTA TE GR-DAVC» -- no lo hace menos título.
            parecido = difflib.SequenceMatcher(None, junto[: len(_ACTA_DE_GRADO)], _ACTA_DE_GRADO).ratio()
            if mejor is None or parecido > mejor[0]:
                mejor = (parecido, delante, cuantas)
    if mejor is None or mejor[0] < PARECIDO_DEL_TITULO:
        return None
    _parecido, delante, cuantas = mejor
    return palabras[delante + cuantas :]


def _calificativo_de(resto: Sequence[str]) -> str | None:
    """«COLECTIVO», «ESPECIAL»…, de lo que sigue al título: «CORACTIVO», «GOLEOTIVO», «EST'ECIAL»."""
    junto = "".join(resto[:2])
    for calificativo in CALIFICATIVOS_DEL_ACTA:
        if difflib.SequenceMatcher(None, junto[: len(calificativo) + 1], calificativo).ratio() >= PARECIDO_DEL_TITULO:
            return calificativo
    return None


def es_encabezado_de_la_hoja_2(renglon: str) -> bool:
    """«Acta de Grado - Dr. Alfonso N. N.- Abril 27/62, #2»: la cabecera de la hoja que sigue a la primera.

    La hoja de las firmas repite arriba el título con el nombre del graduado y
    la fecha (UPD3859700 hojas 32 y 38); no es el título de otra acta.
    """
    resto = _partes_del_titulo(renglon)
    return resto is not None and resto[:1] in (["DR"], ["DOCTOR"], ["DRA"])


def _titulo_de(renglon: str) -> str | None:
    """El título del acta, si el renglón lo es, aunque el OCR cambie letras: «ACTá pe grado COrACTIVO»."""
    numerada = _ACTA_CON_NUMERO.search(renglon)
    if numerada:
        return f"ACTA No. {numerada.group(1)}"
    resto = _partes_del_titulo(renglon)
    if resto is None or resto[:1] in (["DR"], ["DOCTOR"], ["DRA"]):
        return None
    titulo = "ACTA DE GRADO"
    if calificativo := _calificativo_de(resto):
        titulo += f" {calificativo}"
    elif resto[:2] in (["DE", "LOS"], ["DE", "LAS"]):
        titulo += " DE LOS ALUMNOS"
    return titulo


#: En cuántos renglones del cuerpo se busca el título: debajo del bloque
#: «Graduación: Mayo 10/77 · Ceremonia privada · Promoción: 1.975/76», que el
#: OCR lee antes que el título si comparten renglón (UPD3859700 hoja 131).
RENGLONES_DEL_TITULO = 6
#: Un renglón de hasta estas palabras puede ser medio título: «ACTA TE» y, en el
#: siguiente, «GR-DAVC» (hoja 131, «ACTA DE GRADO.- Graduación…» a tinta gastada).
PALABRAS_DE_MEDIO_TITULO = 3


def _titulo_desde(renglones: Sequence[str], indice: int) -> str | None:
    """El título que empieza en el renglón ``indice``, también partido en dos renglones: «ACTA TE» / «GR-DAVC»."""
    renglon = renglones[indice]
    if titulo := _titulo_de(renglon):
        return titulo
    if len(re.findall(r"[A-Z]+", renglon)) <= PALABRAS_DE_MEDIO_TITULO and indice + 1 < len(renglones):
        return _titulo_de(f"{renglon} {renglones[indice + 1]}")
    return None


def _titulo_en(renglones: Sequence[str]) -> str | None:
    """El título del acta en los primeros renglones del cuerpo."""
    ventana = renglones[:RENGLONES_DEL_TITULO]
    return next((titulo for indice in range(len(ventana)) if (titulo := _titulo_desde(ventana, indice))), None)


#: El número de la hoja dentro de su acta, solo en su renglón: «-2-», «#2.-».
_HOJA_SUELTA = re.compile(r"^\W{0,4}(?:[-–—]\s*([2-9])\s*[-–—]|#\s*([2-9])\b)\W{0,4}$")
#: Y rotulado: «Pág. Nº 3», «Pág. #2», «Hoja 2», y como lo deja el OCR: «PAFG. M
#: 2», «PI?G. NE 2» (UPD3859700 hojas 117 y 120).
_HOJA_ROTULADA = re.compile(
    r"\bP\W?[A-Z]{0,2}\W?G\w{0,3}\W{0,3}(?:[NM][A-Z0]?\W{0,3})?#?\s*([2-9])\b(?![\d/.,]\d|\d)"
    r"|\bHOJA\s+(?:N\W{0,3})?([2-9])\b"
)

#: «En la ciudad de Cartagena», y como lo deja el OCR: «SN LA CIUCLARL DE
#: CARTAJENA», «EN LA OIUDNCL ELE CARTAGENA», «EN LACIUDAD DE», «JTTIN 1Q CIUDAD
#: DE CARTAGENA» (UPD3859700 hojas 99, 103, 100 y 91). Se prueba en cada palabra:
#: la ciudad, la palabra corta del «de» y Cartagena.
_CIUDAD_DE = re.compile(r"(?P<ciudad>[A-Z]{4,9})\W+(?P<de>\S{1,3})\W+(?P<cartagena>[A-Z][A-Z.]{4,10})")
#: Lo que va delante de la ciudad: «En la», «Sn la», «En 1 a».
_EN_LA = re.compile(r"\b[ES][NM]\W+(?:L[AO]\W*|\S{1,2}\W+){0,2}$")
#: «En Cartagena», sin la ciudad.
_EN_CARTAGENA = re.compile(r"\bE[NM]\s+CART?A[GJ]E?N")
#: Lo que hace el órgano al abrir el acta: «se instaló», «se constituyó», «se reunió».
_SE_INSTALO = re.compile(r"\b(?:INSTAL|CONSTITU|REUNI)\w*")
#: Cuánto se tiene que parecer a «INSTALO» la palabra que el OCR estropeó:
#: «INATALD» (0,71) e «INETALO» (0,86) lo son (UPD3859700 hojas 132 y 46);
#: «INTEGRADO» (0,62) e «INSTITUTO» (0,62), no.
PARECIDO_DE_SE_INSTALO = 0.7


def _se_instalo(trozo: str) -> bool:
    """«se instaló», «se constituyó», «se reunió», también con letras cambiadas: «8 INATALD EN D 9CAATC»."""
    if _SE_INSTALO.search(trozo):
        return True
    return any(_parecida(palabra, "INSTALO", PARECIDO_DE_SE_INSTALO) for palabra in re.findall(r"\b[A-Z]{6,8}\b", trozo))


#: Hasta dónde del cuerpo puede estar la apertura: al principio, no en la cita del cierre.
LETRAS_DE_LA_APERTURA = 450


def apertura_en(trozo: str) -> int | None:
    """Dónde empieza «En la ciudad de Cartagena» en el trozo, aunque el OCR cambie letras; ``None`` si no está.

    La ciudad parecida a «CIUDAD» seguida de su «de» o de Cartagena, o
    Cartagena tras «En la». «UNIVERSIDAD DE CARTAGENA» no: no es la ciudad.
    """
    if hallado := _EN_CARTAGENA.search(trozo):
        return hallado.start()
    for palabra in re.finditer(r"\b[A-Z]{4,9}\b", trozo):
        trio = _CIUDAD_DE.match(trozo, palabra.start())
        if trio is None:
            continue
        ciudad = trio.group("ciudad")
        ciudad = ciudad[2:] if ciudad.startswith("LA") and len(ciudad) > len("CIUDAD") else ciudad
        es_ciudad = _parecida(ciudad, "CIUDAD", 0.6) and not ciudad.endswith("SIDAD")
        es_cartagena = _parecida(trio.group("cartagena").replace(".", ""), "CARTAGENA", 0.7)
        tras_en_la = _EN_LA.search(trozo[: palabra.start()]) is not None
        if (es_ciudad and (es_cartagena or trio.group("de") in ("DE", "DF", "D"))) or (es_cartagena and tras_en_la):
            return palabra.start()
    return None


#: «a los 22 días», «a los veintidós (22) días», y «a loo», «a loe», «a les», «a ios».
_A_LOS = re.compile(r"\bA\s*[LI1][O0QE][SEOAG5]\b")
#: Los días que se escriben en letras.
_DIAS_EN_LETRAS = {
    "UNO": 1, "PRIMERO": 1, "DOS": 2, "TRES": 3, "CUATRO": 4, "CINCO": 5, "SEIS": 6, "SIETE": 7, "OCHO": 8,
    "NUEVE": 9, "DIEZ": 10, "ONCE": 11, "DOCE": 12, "TRECE": 13, "CATORCE": 14, "QUINCE": 15, "DIECISEIS": 16,
    "DIECISIETE": 17, "DIECIOCHO": 18, "DIECINUEVE": 19, "VEINTE": 20, "VEINTIUNO": 21, "VEINTIUN": 21,
    "VEINTIDOS": 22, "VEINTITRES": 23, "VEINTICUATRO": 24, "VEINTICINCO": 25, "VEINTISEIS": 26,
    "VEINTISIETE": 27, "VEINTIOCHO": 28, "VEINTINUEVE": 29, "TREINTA": 30,
}  # fmt: skip
#: El año: «1.965», «1,966», «1965».
_ANIO = re.compile(r"(?<!\d)1\s*[.,]?\s*9\s*(\d)\s*(\d)(?!\d)|\b(20\d\d)\b")
#: Los dos dígitos tras la barra: «Diciembre/65».
_ANIO_CORTO = re.compile(r"^\s*/\s*(\d{2})\b")
#: Cuánto se lee tras «a los» buscando el día, el mes y el año.
LETRAS_DE_LA_FECHA = 140


def _dia_de(trozo: str) -> int | None:
    """El día que va tras «a los»: en cifras o en letras, «diez y seis», «veinte y seis»."""
    palabras = re.findall(r"[A-Z]+|\d{1,2}", trozo)[:6]
    for indice, palabra in enumerate(palabras):
        if palabra.isdigit():
            return int(palabra) if 1 <= int(palabra) <= 31 else None
        cercana = difflib.get_close_matches(palabra, list(_DIAS_EN_LETRAS), n=1, cutoff=0.8) if len(palabra) >= 4 else []
        dia = _DIAS_EN_LETRAS.get(palabra) or (_DIAS_EN_LETRAS[cercana[0]] if cercana else None)
        if dia is None:
            continue
        if dia in (10, 20, 30) and palabras[indice + 1 : indice + 2] == ["Y"] and indice + 2 < len(palabras):
            unidad = _DIAS_EN_LETRAS.get(palabras[indice + 2])
            if unidad and unidad < 10:
                dia += unidad
        return dia if dia <= 31 else None
    return None


def _mes_de(trozo: str) -> tuple[int, int] | None:
    """El mes y dónde acaba: la primera palabra que es un mes, aunque el OCR cambie una letra."""
    for palabra in re.finditer(r"[A-Z]{4,11}", trozo):
        cercano = difflib.get_close_matches(palabra.group(0).lower(), list(MESES), n=1, cutoff=0.75)
        if cercano:
            return MESES[cercano[0]], palabra.end()
    return None


def fecha_de_la_frase(trozo: str) -> date | None:
    """La fecha que sigue a «a los»: «a los 22 días del mes de Diciembre de 1.965», «…Diciembre/65».

    ``trozo`` va ya sin tildes y en mayúsculas. «del raes de Agosto» (el «mes»
    mal leído) no la estropea: se busca el mes por su nombre.
    """
    for hallado in _A_LOS.finditer(trozo):
        resto = trozo[hallado.end() : hallado.end() + LETRAS_DE_LA_FECHA]
        dia = _dia_de(resto)
        mes = _mes_de(resto)
        if dia is None or mes is None:
            continue
        tras_el_mes = resto[mes[1] :]
        corto = _ANIO_CORTO.search(tras_el_mes)
        largo = _ANIO.search(tras_el_mes)
        if corto:
            anio = 1900 + int(corto.group(1))
        elif largo:
            anio = int(largo.group(3)) if largo.group(3) else 1900 + int(largo.group(1) + largo.group(2))
        else:
            continue
        try:
            return date(anio, mes[0], dia)
        except ValueError:
            continue
    return None


def dice_dia_y_anio(trozo: str) -> bool:
    """Si tras «a los» vienen el día y el año, aunque el mes no se lea: «a les veiate y trea (23) dia dl d LAR d 1.978».

    Es la fórmula de la apertura sin el mes, que el OCR pierde en las actas a
    tinta gastada (UPD3859700 hojas 132 y 46, «del mes de EN RO de 1.963»). No
    da fecha: sin mes no la hay.
    """
    for hallado in _A_LOS.finditer(trozo):
        resto = trozo[hallado.end() : hallado.end() + LETRAS_DE_LA_FECHA]
        if _dia_de(resto) is not None and _ANIO.search(resto):
            return True
    return False


#: Un renglón de una lista numerada: «31-CORREA PUPO NELSON», «. • 28-CAOERES».
_RENGLON_NUMERADO = re.compile(r"^\W{0,6}(\d{1,3})\s*[-.)]\s*[-\s]*[A-Z]{2,}")
#: Cuántos renglones seguidos hacen una lista.
RENGLONES_DE_UNA_LISTA = 3
#: Cuánto puede saltar la lista sin dejar de ser la misma: el «31» leído «3L».
SALTO_DE_LA_LISTA = 3


def _lista_de(renglones: Sequence[str]) -> tuple[int, int] | None:
    """El primer y el último número de la lista numerada más larga de la hoja."""
    mejor: list[int] = []
    actual: list[int] = []
    for renglon in renglones:
        hallado = _RENGLON_NUMERADO.search(renglon)
        if not hallado:
            continue
        numero = int(hallado.group(1))
        actual = [*actual, numero] if actual and 1 <= numero - actual[-1] <= SALTO_DE_LA_LISTA else [numero]
        if len(actual) > len(mejor):
            mejor = actual
    return (mejor[0], mejor[-1]) if len(mejor) >= RENGLONES_DE_UNA_LISTA else None


_DE_VARIOS = re.compile(r"\b(?:DE|A|POR)[\s\-]+L[OA]S\s+(?:ALUMN[OA]S|ESTUDIANTES|GRADUANDOS)\b")
_DE_UNO = re.compile(r"\bDEL[\s\-]+ALUMN[OA]\b|\bAL\s+ALUMN[OA]\b|\bDE\s+LA\s+ALUMNA\b")
#: Cuánto del final de la hoja se mira para la fecha del cierre.
LETRAS_DEL_CIERRE = 600


def _cabeza_y_cuerpo(renglones: Sequence[str]) -> tuple[bool, int, int]:
    """Si hay membrete, dónde acaba (el renglón tras el último) y dónde empieza el cuerpo.

    El cuerpo empieza en el título, la apertura o el primer renglón largo de la
    cabeza; si no hay ninguno, tras el último renglón del membrete. Los
    renglones cortos que no son del membrete no lo cortan: «DECANATO» o un
    sello entre «FACULTAD DE MEDICINA» y «Apartado Postal».
    """
    ultimo_del_membrete = -1
    inicio_del_cuerpo = None
    for indice, renglon in enumerate(renglones[:RENGLONES_DE_LA_CABEZA]):
        if _titulo_desde(renglones, indice) or es_encabezado_de_la_hoja_2(renglon) or apertura_en(renglon) is not None:
            inicio_del_cuerpo = indice
            break
        if _es_membrete(renglon):
            ultimo_del_membrete = indice
        elif len(re.findall(r"[A-Z]{3,}", renglon)) > PALABRAS_DEL_MEMBRETE:
            inicio_del_cuerpo = indice
            break
    fin_del_membrete = ultimo_del_membrete + 1
    if inicio_del_cuerpo is None or inicio_del_cuerpo < fin_del_membrete:
        inicio_del_cuerpo = fin_del_membrete
    return ultimo_del_membrete >= 0, fin_del_membrete, inicio_del_cuerpo


def tipo_impreso(texto: str | None) -> str | None:
    """El tipo del acta como lo imprime su título, si lo califica: «ACTA DE GRADO ESPECIAL», «ACTA DE GRADO COLECTIVO».

    El operador, 2026-12-03, con el acta de grado especial de dos alumnos de
    1967 (UPD3859700 hoja 91): «debe colocar el tipo de documento, acta de grado
    especial, y el nombre del primer estudiante». El título a secas, «ACTA DE
    GRADO», no dice más que el rótulo de siempre: ``None``.
    """
    renglones = [r for r in (renglon.strip() for renglon in _plano(texto or "").splitlines()) if _CON_PALABRAS.search(r)]
    _membrete, _fin, inicio = _cabeza_y_cuerpo(renglones)
    titulo = _titulo_en(renglones[inicio:])
    return titulo if titulo and titulo.split()[-1] in CALIFICATIVOS_DEL_ACTA else None


def ficha_de_la_hoja(pagina: int, texto: str | None, marcas: MarcasDeLaEsquina | None = None) -> FichaDeLaHoja:
    """Lo que se ve en la hoja, rasgo por rasgo: lo que el bot anota antes de decidir nada."""
    crudos = [renglon.strip() for renglon in _plano(texto or "").splitlines() if renglon.strip()]
    con_palabras = [(indice, renglon) for indice, renglon in enumerate(crudos) if _CON_PALABRAS.search(renglon)]
    membrete, fin_del_membrete, inicio = _cabeza_y_cuerpo([renglon for _, renglon in con_palabras])
    cuerpo = con_palabras[inicio:]
    primeros = [renglon for _, renglon in cuerpo[:3]]
    titulo = _titulo_en([renglon for _, renglon in cuerpo])

    # La hoja de su acta: «-2-» o «#2» entre el membrete y el cuerpo, «Pág. Nº 3»
    # arriba, o la cabecera de la hoja de las firmas, «Acta de Grado - Dr. …».
    desde = con_palabras[fin_del_membrete - 1][0] + 1 if fin_del_membrete else 0
    hasta = cuerpo[2][0] + 1 if len(cuerpo) > 2 else len(crudos)
    pagina_del_acta = next(
        (int(s.group(1) or s.group(2)) for s in (_HOJA_SUELTA.search(r) for r in crudos[desde:hasta]) if s), None
    )
    if pagina_del_acta is None and (rotulada := _HOJA_ROTULADA.search(" ".join(primeros[:3]))):
        pagina_del_acta = int(rotulada.group(1) or rotulada.group(2))
    if pagina_del_acta is None and any(es_encabezado_de_la_hoja_2(renglon) for renglon in primeros[:2]):
        pagina_del_acta = 2

    texto_del_cuerpo = re.sub(r"\s+", " ", " ".join(renglon for _, renglon in cuerpo))
    principio = texto_del_cuerpo[:LETRAS_DE_LA_APERTURA]
    # La apertura: «En la ciudad…» y, detrás, su fecha -- o su día y su año,
    # si el mes no se lee -- o «se instaló».
    apertura = False
    fecha_de_apertura = None
    donde = apertura_en(principio)
    if donde is not None:
        tras_la_ciudad = principio[donde:]
        fecha_de_apertura = fecha_de_la_frase(tras_la_ciudad)
        apertura = fecha_de_apertura is not None or dice_dia_y_anio(tras_la_ciudad) or _se_instalo(tras_la_ciudad)

    cierre = cierra_su_documento(texto_del_cuerpo)
    fecha_del_cierre = fecha_de_la_frase(texto_del_cuerpo[-LETRAS_DEL_CIERRE:]) if cierre else None

    # Lo primero que dice: «de los alumnos» o «del alumno».
    varios = _DE_VARIOS.search(texto_del_cuerpo)
    uno = _DE_UNO.search(texto_del_cuerpo)
    if varios and uno:
        de_varios: bool | None = varios.start() < uno.start()
    else:
        de_varios = bool(varios) if (varios or uno) else None

    return FichaDeLaHoja(
        pagina=pagina,
        membrete=membrete,
        titulo=titulo,
        apertura=apertura,
        fecha_de_apertura=fecha_de_apertura,
        pagina_del_acta=pagina_del_acta,
        lista=_lista_de(crudos),
        cierre=cierre,
        fecha_del_cierre=fecha_del_cierre,
        de_varios=de_varios,
        marcas=marcas or MarcasDeLaEsquina(),
    )


# -- razonar el libro ------------------------------------------------------------

#: Cuántos días se le perdonan a dos fechas del mismo acta: se abre el 21 y se cierra el 22.
DIAS_DE_UNA_MISMA_ACTA = 3
#: Desde qué parte de las esquinas leídas con número se da por hecho que el libro
#: numera cada acta: entonces la hoja leída sin número la continúa.
PARTE_DE_HOJAS_NUMERADAS = 0.5
#: Cuántas actas hacia atrás se busca la suya a la hoja que continúa otra: la
#: promoción de 1971 sigue detrás del acta especial cosida en medio.
ACTAS_HACIA_ATRAS = 3
#: Lo que tiene que sumar la otra acta para llevarse la hoja: una prueba que no
#: sea sólo que sigue abierta (su lista sigue, o su fecha es la del cierre).
PUNTOS_PARA_LLEVARSELA = 2


@dataclass(slots=True)
class _Acta:
    """Un acta que se va armando: sus hojas y lo que se sabe de ella."""

    hojas: list[int]
    fecha: date | None
    lista_ultimo: int | None
    cerrada: bool

    @classmethod
    def de(cls, ficha: FichaDeLaHoja) -> _Acta:
        return cls([ficha.pagina], ficha.fecha_de_apertura or ficha.fecha_del_cierre, ficha.lista[1] if ficha.lista else None, ficha.cierre)

    def con(self, ficha: FichaDeLaHoja) -> None:
        """La hoja entra al acta: cierra si ella cierra."""
        self.hojas.append(ficha.pagina)
        if ficha.lista:
            self.lista_ultimo = max(self.lista_ultimo or 0, ficha.lista[1])
        self.cerrada = ficha.cierre
        self.fecha = self.fecha or ficha.fecha_de_apertura or ficha.fecha_del_cierre


def _lejos(una: date | None, otra: date | None) -> bool:
    return una is not None and otra is not None and abs((una - otra).days) > DIAS_DE_UNA_MISMA_ACTA


def _cerca(una: date | None, otra: date | None) -> bool:
    return una is not None and otra is not None and abs((una - otra).days) <= DIAS_DE_UNA_MISMA_ACTA


def _por_que_abre(ficha: FichaDeLaHoja) -> list[str]:
    razones = []
    if ficha.marcas.numero_de_acta is not None:
        razones.append(f"lleva número de acta a mano en la esquina (#{ficha.marcas.numero_de_acta})")
    if ficha.titulo:
        razones.append(f"trae el título «{ficha.titulo}»")
    if ficha.apertura:
        razones.append("abre con «En la ciudad de…»" + (f" del {_dia(ficha.fecha_de_apertura)}" if ficha.fecha_de_apertura else ""))
    return razones


def _por_que_continua(ficha: FichaDeLaHoja) -> list[str]:
    razones = []
    if ficha.pagina_del_acta:
        razones.append(f"dice que es la hoja {ficha.pagina_del_acta} de un acta")
    if ficha.lista and ficha.lista[0] > SALTO_DE_LA_LISTA:
        razones.append(f"su lista empieza en el {ficha.lista[0]}: sigue una lista que empezó antes")
    return razones


def _abre_de_verdad(ficha: FichaDeLaHoja, delante: _Acta) -> bool:
    """Si la hoja abre otra acta: su número de acta, o su título y su apertura, o uno de ellos tras un cierre o con otra fecha.

    El título con su apertura abre aunque la lista parezca seguir otra: el OCR
    pierde los primeros renglones -- «l)-Escorcia», «2Í-0rtiz» -- y la lista
    empieza en el 4 (UPD3859700 hoja 100). Una hoja 2 nunca trae «En la ciudad
    de Cartagena, a los… se instaló».
    """
    if ficha.marcas.numero_de_acta is not None or (ficha.titulo is not None and ficha.apertura):
        return True
    if _por_que_continua(ficha):
        return False
    return bool(_por_que_abre(ficha)) and (delante.cerrada or _lejos(ficha.fecha_de_apertura, delante.fecha))


def _como_casa(ficha: FichaDeLaHoja, acta: _Acta) -> tuple[int, list[str], list[str]]:
    """Cuánto casa la hoja que continúa un acta con ésta: sus puntos, lo que casa y lo que no."""
    primera = acta.hojas[0]
    puntos, si, no = 0, [], []
    if ficha.lista and acta.lista_ultimo is not None and 1 <= ficha.lista[0] - acta.lista_ultimo <= SALTO_DE_LA_LISTA:
        puntos += 3
        si.append(f"la lista del acta de la hoja {primera} acaba en el {acta.lista_ultimo} y la suya empieza en el {ficha.lista[0]}")
    elif ficha.lista and ficha.lista[0] > SALTO_DE_LA_LISTA:
        puntos -= 3
        no.append(
            f"su lista empieza en el {ficha.lista[0]} y el acta de la hoja {primera} "
            + (f"acabó la suya en el {acta.lista_ultimo}" if acta.lista_ultimo is not None else "no trae lista")
        )
    if _cerca(ficha.fecha_del_cierre, acta.fecha):
        puntos += 2
        si.append(f"cierra el {_dia(ficha.fecha_del_cierre)}, la fecha del acta de la hoja {primera}")
    elif _lejos(ficha.fecha_del_cierre, acta.fecha):
        puntos -= 3
        no.append(f"cierra el {_dia(ficha.fecha_del_cierre)} y el acta de la hoja {primera} es del {_dia(acta.fecha)}")
    if acta.cerrada:
        puntos -= 2
        no.append(f"el acta de la hoja {primera} ya cerró en la hoja {acta.hojas[-1]}")
    else:
        puntos += 1
    return puntos, si, no


def razonar_las_hojas(fichas: Sequence[FichaDeLaHoja]) -> tuple[DecisionDeLaHoja, ...]:
    """Qué es cada hoja respecto de la de delante, con todas sus pistas a la vez y sus razones.

    * **Abre** otra acta la hoja con su número de acta en la esquina, o con su
      título y su apertura, o con uno de los dos detrás de una hoja que cierra o
      con otra fecha; nunca la que dice ser la hoja 2 de su acta.
    * La hoja que **continúa** un acta -- «-2-», la lista que sigue en el 31, o
      la que no lleva número en un libro que numera cada acta -- se queda con
      la de delante si nada lo impide. Si la de delante ya cerró, o su lista o
      su fecha no casan, **va con otra acta**: una de las de atrás que no cerró
      y casa con ella (la promoción de 1971 detrás del acta especial cosida en
      medio), o la que abre la hoja siguiente sin cerrar (la hoja 2 escaneada
      antes que la 1).
    * Lo demás **sigue** a la de delante, como siempre. La hoja que continúa
      un acta que no casa con ninguna sigue, pero dudosa: ante la duda, se une.
    """
    leidas = [ficha for ficha in fichas if ficha.marcas.leida]
    numeradas = sum(1 for ficha in leidas if ficha.marcas.numero_de_acta is not None)
    libro_numerado = len(leidas) >= RENGLONES_DE_UNA_LISTA and numeradas >= PARTE_DE_HOJAS_NUMERADAS * len(leidas)

    decisiones: list[DecisionDeLaHoja] = []
    actas: list[_Acta] = []
    #: Las hojas que esperan al acta que abre la siguiente: su hoja 1 va detrás.
    esperan: list[FichaDeLaHoja] = []
    for indice, ficha in enumerate(fichas):
        if not actas:
            decisiones.append(DecisionDeLaHoja(ficha.pagina, ABRE, ("es la primera hoja", *_por_que_abre(ficha))))
            actas.append(_Acta.de(ficha))
            continue
        delante = actas[-1]
        anterior = ficha.pagina - 1
        if _abre_de_verdad(ficha, delante):
            razones = _por_que_abre(ficha)
            if libro_numerado and ficha.marcas.leida and ficha.marcas.numero_de_acta is None:
                razones.append("aunque no se le ve número de acta en la esquina")
            if delante.cerrada:
                razones.append(f"la hoja {delante.hojas[-1]} cierra su acta")
            if _lejos(ficha.fecha_de_apertura, delante.fecha):
                razones.append(f"su fecha no es la del acta de delante ({_dia(delante.fecha)})")
            decisiones.append(DecisionDeLaHoja(ficha.pagina, ABRE, tuple(razones)))
            nueva = _Acta.de(ficha)
            for espera in esperan:
                nueva.con(espera)
            nueva.cerrada = ficha.cierre or any(espera.cierre for espera in esperan)
            esperan = []
            actas.append(nueva)
            continue
        # Lo que prueba que continúa -- su «-2-», su lista -- y lo que sólo lo
        # sugiere: la esquina sin número, que puede ser un número que la IA no vio.
        pruebas = _por_que_continua(ficha)
        continua = list(pruebas)
        if libro_numerado and ficha.marcas.leida and ficha.marcas.numero_de_acta is None:
            continua.append("no lleva número de acta en la esquina, y en este libro cada acta lleva el suyo")
        if not continua:
            abre = _por_que_abre(ficha)
            razones = (
                [*abre, f"pero la hoja {anterior} no cierra y nada más dice que sea otra acta"]
                if abre
                else ["no abre nada: ni número de acta, ni título y apertura"]
            )
            decisiones.append(DecisionDeLaHoja(ficha.pagina, SIGUE, tuple(razones), segura=not abre))
            delante.con(ficha)
            continue

        puntos, si, no = _como_casa(ficha, delante)
        if not no:
            decisiones.append(
                DecisionDeLaHoja(
                    ficha.pagina,
                    SIGUE,
                    (*continua, *si, f"puede ser del acta de la hoja {delante.hojas[0]}"),
                    prueba=bool(pruebas),
                )
            )
            delante.con(ficha)
            continue
        # La de delante no es la suya: la de atrás que casa, o la que abre la siguiente.
        candidatas: list[tuple[int, list[str], _Acta | None, int]] = []
        for atras in reversed(actas[-1 - ACTAS_HACIA_ATRAS : -1]):
            if atras.cerrada:
                continue
            p, s, n = _como_casa(ficha, atras)
            if not n:
                candidatas.append((p, s, atras, atras.hojas[0]))
        siguiente = fichas[indice + 1] if indice + 1 < len(fichas) else None
        if siguiente is not None and not siguiente.cierre and _abre_de_verdad(siguiente, delante):
            p, s, n = _como_casa(ficha, _Acta.de(siguiente))
            if not n:
                candidatas.append((p, s, None, siguiente.pagina))
        mejor = max(candidatas, key=lambda candidata: candidata[0], default=None)
        if mejor is not None and mejor[0] >= PUNTOS_PARA_LLEVARSELA + 1:
            _p, por_que, acta, primera = mejor
            antes = "escaneada antes que ella" if acta is None else "con otra acta cosida en medio"
            decisiones.append(
                DecisionDeLaHoja(
                    ficha.pagina,
                    VA_CON_OTRA,
                    (*continua, *no, *por_que, f"es la continuación del acta de la hoja {primera}, {antes}"),
                    con=primera,
                )
            )
            if acta is None:
                esperan.append(ficha)
            else:
                acta.con(ficha)
            continue
        decisiones.append(
            DecisionDeLaHoja(
                ficha.pagina,
                SIGUE,
                (*continua, *no, "no casa con ninguna otra acta cercana: ante la duda, va con la de delante"),
                segura=False,
            )
        )
        delante.con(ficha)
    return tuple(decisiones)


def actas_razonadas(decisiones: Sequence[DecisionDeLaHoja]) -> list[tuple[int, ...]]:
    """Las hojas de cada acta en el orden en que van en su PDF: su primera, y detrás las que la continúan."""
    actas: list[list[int]] = []
    donde: dict[int, list[int]] = {}
    esperan: dict[int, list[int]] = {}
    for decision in decisiones:
        if decision.decision == ABRE or not actas:
            acta = [decision.pagina, *esperan.pop(decision.pagina, [])]
            actas.append(acta)
            donde[decision.pagina] = acta
        elif decision.decision == VA_CON_OTRA and decision.con is not None:
            if decision.con in donde:
                donde[decision.con].append(decision.pagina)
            else:
                esperan.setdefault(decision.con, []).append(decision.pagina)
        else:
            actas[-1].append(decision.pagina)
    return [tuple(acta) for acta in actas]
