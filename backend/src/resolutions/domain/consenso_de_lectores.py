"""El voto palabra por palabra entre lectores de familias distintas (2026-11-30).

El operador: «es súper importante que funcione mejor que ahora… los manuscritos
no se están leyendo bien». Cada lector se equivoca en cosas distintas, medido
en la carpeta 13 de Medicina:

* el OCR de documentos de Mistral acierta los apellidos raros y rompe palabras
  comunes, números y fechas -- «a los tres días» donde dice «dos» --;
* la transcripción con visión acierta la estructura, las palabras comunes y
  las fechas, y cambia los nombres raros por otros más comunes;
* el HTR local (kraken con PP-OCRv6) lee letra por letra, sin modelo de
  lenguaje: confunde letras -- «Villannera» -- pero no inventa palabras ni
  cambia un apellido por otro.

Aquí se alinean sus lecturas palabra por palabra, como ROVER, y se vota: gana
la forma que dicen más **familias** de lectores. Dos pasadas del mismo modelo
sobre la misma imagen son una sola familia y no se cuentan dos veces. La
lectura base -- la primera -- pone la estructura (renglones, puntuación) y
gana los empates: es la del OCR, que conserva mejor los apellidos.

Nada se inventa: sólo gana una forma que algún lector leyó.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum

#: Una palabra o una cifra: lo que se vota. La puntuación queda como la base la escribió.
_PALABRA = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)

#: Las familias de lectores (2026-12-02, la lectura probabilística). Dos
#: lectores de la misma familia se equivocan en lo mismo -- el OCR repite
#: su error en la página y en el renglón ampliado --: dentro de una familia
#: cuenta la mejor lectura, nunca la suma.
FAMILIA_OCR = "ocr-documentos"
FAMILIA_VISION = "vision-chat"
FAMILIA_HTR = "htr"
FAMILIA_VISION_LOCAL = "vision-local"
FAMILIA_LOCAL = "local"

#: De qué familia es cada lector, por el principio de su nombre. El conciliador
#: no es de ninguna: mezcla lo que leyeron el OCR y la visión, y contarlo como
#: un voto más sería contar dos veces lo mismo (medido: además estropea fechas).
_FAMILIAS_POR_LECTOR = (
    (("conciliador", "conciliada"), None),
    (("mistral-ocr", "ocr"), FAMILIA_OCR),
    (("paleografo", "lector-de-la-hoja", "juez", "mistral", "vision-chat", "ia"), FAMILIA_VISION),
    (("htr", "kraken", "ppocr", "pp-ocr", "mccatmus"), FAMILIA_HTR),
    (("vision-local", "qwen"), FAMILIA_VISION_LOCAL),
    (("tesseract", "capa", "local", "tinta"), FAMILIA_LOCAL),
)


def familia_de(lector: str) -> str | None:
    """La familia de un lector: «mistral-ocr-renglon» es del OCR; el conciliador, de ninguna.

    Un lector que no se conoce es su propia familia: cuenta, pero solo.
    """
    nombre = (lector or "").strip().lower()
    for prefijos, familia in _FAMILIAS_POR_LECTOR:
        if nombre.startswith(prefijos):
            return familia
    return nombre or None


class Nivel(StrEnum):
    """Cuánto se fía uno de una palabra, para la pantalla y para la Revisión."""

    ALTA = "alta"
    MEDIA = "media"
    BAJA = "baja"


@dataclass(frozen=True, slots=True)
class Lectura:
    """Lo que leyó un lector de una hoja o de un renglón."""

    #: Quién leyó: «ocr», «paleografo», «htr», «tesseract».
    lector: str
    #: De qué familia es: dos lectores de la misma familia no se cuentan dos veces.
    familia: str
    texto: str
    #: La confianza del lector por palabra (de 0 a 1), en el orden de sus
    #: palabras; vacía si el lector no la da.
    confianzas: tuple[float | None, ...] = ()


@dataclass(frozen=True, slots=True)
class PalabraVotada:
    """Una palabra de la lectura base, después del voto."""

    texto: str
    #: Dónde está en el texto votado: ``texto_votado[inicio:fin] == texto``.
    inicio: int
    fin: int
    #: Las familias que leyeron esta forma.
    familias: tuple[str, ...]
    #: Las otras formas que se leyeron en su lugar, con sus familias.
    alternativas: tuple[tuple[str, tuple[str, ...]], ...]
    #: La mayor confianza propia de quienes la leyeron, si alguno la da.
    confianza: float | None
    nivel: Nivel
    #: Si el voto cambió la palabra de la base.
    cambiada: bool


@dataclass(frozen=True, slots=True)
class TextoVotado:
    texto: str
    palabras: tuple[PalabraVotada, ...]
    #: Cuántas familias distintas votaron.
    familias: int

    @property
    def dudosas(self) -> tuple[PalabraVotada, ...]:
        return tuple(p for p in self.palabras if p.nivel is not Nivel.ALTA)


def plano(palabra: str) -> str:
    """La forma con que se comparan dos lecturas: mayúsculas, sin tildes."""
    return unicodedata.normalize("NFD", palabra).encode("ascii", "ignore").decode().upper()


def _palabras(texto: str) -> list[tuple[str, int, int]]:
    return [(m.group(0), m.start(), m.end()) for m in _PALABRA.finditer(texto or "")]


def alinear(base: list[str], otra: list[str]) -> dict[int, int]:
    """Para cada palabra de la base, la que le corresponde en la otra lectura (si alguna)."""
    return _alinear(base, otra)


def palabras_con_posicion(texto: str) -> list[tuple[str, int, int]]:
    """Las palabras y cifras de un texto, con dónde empiezan y acaban."""
    return _palabras(texto)


def _alinear(base: list[str], otra: list[str]) -> dict[int, int]:
    """Para cada palabra de la base, la que le corresponde en la otra lectura (si alguna)."""
    pares: dict[int, int] = {}
    for etiqueta, i1, i2, j1, j2 in SequenceMatcher(None, base, otra, autojunk=False).get_opcodes():
        if etiqueta == "equal" or (etiqueta == "replace" and i2 - i1 == j2 - j1):
            pares.update(zip(range(i1, i2), range(j1, j2), strict=True))
        elif etiqueta == "replace":
            # Distinto número de palabras: se casan por parecido, en orden.
            j = j1
            for i in range(i1, i2):
                mejor = max(
                    range(j, j2),
                    key=lambda k: SequenceMatcher(None, base[i], otra[k], autojunk=False).ratio(),
                    default=None,
                )
                if mejor is None:
                    break
                if SequenceMatcher(None, base[i], otra[mejor], autojunk=False).ratio() >= 0.5:
                    pares[i] = mejor
                    j = mejor + 1
    return pares


def _nivel(apoyo: int, familias: int, discrepan: bool, confianza: float | None) -> Nivel:
    if familias >= 2 and apoyo >= 2 and apoyo * 2 > familias:
        return Nivel.ALTA if not discrepan or apoyo >= 3 else Nivel.MEDIA
    if familias >= 2 and apoyo >= 2:
        return Nivel.MEDIA
    if not discrepan and confianza is not None and confianza >= 0.9:
        return Nivel.MEDIA
    return Nivel.BAJA


def _sumar(votos: dict[str, list], texto: str, familia: str, confianza: float | None) -> None:
    """Un voto por ``texto``: su familia y, si la trae, la mejor confianza de quienes lo leyeron."""
    voto = votos.setdefault(plano(texto), [texto, set(), None])
    voto[1].add(familia)
    if confianza is not None and (voto[2] is None or confianza > voto[2]):
        voto[2] = confianza


def votar(lecturas: Sequence[Lectura]) -> TextoVotado:
    """El texto de la primera lectura con cada palabra decidida por el voto de las familias.

    Gana la forma que más familias leyeron; a igual apoyo, la de mayor
    confianza propia y, si nadie la da, la de la base.
    """
    if not lecturas:
        return TextoVotado(texto="", palabras=(), familias=0)
    base = lecturas[0]
    familias = len({lectura.familia for lectura in lecturas if (lectura.texto or "").strip()})
    de_la_base = _palabras(base.texto)
    planos_base = [plano(p) for p, _, _ in de_la_base]
    otras = []
    for lectura in lecturas[1:]:
        suyas = _palabras(lectura.texto)
        otras.append((lectura, suyas, _alinear(planos_base, [plano(p) for p, _, _ in suyas])))

    trozos: list[str] = []
    votadas: list[PalabraVotada] = []
    cursor = 0
    largo = 0
    for i, (palabra, inicio, fin) in enumerate(de_la_base):
        # forma plana -> (texto escrito, familias, mejor confianza)
        votos: dict[str, list] = {}
        _sumar(votos, palabra, base.familia, base.confianzas[i] if i < len(base.confianzas) else None)
        for lectura, suyas, pares in otras:
            j = pares.get(i)
            if j is not None:
                _sumar(votos, suyas[j][0], lectura.familia, lectura.confianzas[j] if j < len(lectura.confianzas) else None)
        forma_base = plano(palabra)
        ganadora = max(
            votos,
            key=lambda forma: (len(votos[forma][1]), votos[forma][2] or 0.0, forma == forma_base),
        )
        texto, quienes, confianza = votos[ganadora]
        trozos.append(base.texto[cursor:inicio])
        largo += inicio - cursor
        nuevo_inicio = largo
        trozos.append(texto)
        largo += len(texto)
        cursor = fin
        alternativas = tuple(
            (votos[forma][0], tuple(sorted(votos[forma][1]))) for forma in votos if forma != ganadora
        )
        votadas.append(
            PalabraVotada(
                texto=texto,
                inicio=nuevo_inicio,
                fin=largo,
                familias=tuple(sorted(quienes)),
                alternativas=alternativas,
                confianza=confianza,
                nivel=_nivel(len(quienes), familias, bool(alternativas), confianza),
                cambiada=ganadora != forma_base,
            )
        )
    trozos.append(base.texto[cursor:])
    return TextoVotado(texto="".join(trozos), palabras=tuple(votadas), familias=familias)
