"""Dónde cortar: el clasificador de costuras, un juez local antes del juez de pago.

El segundo de los cuatro modelos del aprendizaje automático local (2026-11-28).
Cada costura -- dos hojas seguidas, cortadas o unidas por las reglas -- se
describe con los rasgos que el revisor de cortes ya sabe ver
(``domain/revision_de_cortes.py``): lo que decidieron las reglas, las pruebas
del papel en contra (la cláusula que sigue, la «página 2 de 3», el folio de la
esquina, el sello, la otra cédula), si la hoja de la derecha trae un título
impreso, un sello, una fecha, si está casi vacía… Una **regresión logística**
aprende de esos rasgos si al final la costura quedó **cortada**.

**Etiquetas:** los cortes finales de lo entregado -- después del revisor, de lo
que decidió la IA y de las correcciones --, de las corridas cuya auditoría de
cierre quedó dentro del margen, y las correcciones del operador cuando las haya.

**Uso** (``application/revisor_de_cortes.py``): sólo en las costuras fuera del
margen que hoy se le preguntarían a la IA. Si el modelo está muy seguro
(``umbral``, calibrado para no errar en lo de práctica), decide sin preguntar,
y así ahorra; si no, sigue lo de hoy. Nunca toca una costura que decidió una
regla del operador ni una hoja fija.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .modelos_base import Comprobar, Ejemplo, RegresionLogistica, _nada, plano
from .revision_de_cortes import Costura, cedulas, frase_partida, pagina_declarada

NOMBRE_DEL_MODELO = "costuras"
CORTE = "corte"
UNION = "union"
#: La confianza por omisión para decidir sin la IA, si no hay con qué calibrarla.
UMBRAL_POR_OMISION = 0.95
#: Los umbrales entre los que se elige: el más bajo que no se equivoca en lo de práctica.
UMBRALES = (0.8, 0.85, 0.9, 0.95, 0.97, 0.99)
#: Lo que se le exige al umbral en lo de práctica.
ACIERTO_EXIGIDO = 0.98

#: Lo que se busca al principio de la hoja derecha: lo que abre un documento.
_CLAVES = {
    "resolucion": r"\bRESOLUCI",
    "acta": r"\bACTA\b",
    "constancia": r"\bCONSTANCIA\b",
    "certifica": r"\bCERTIFIC",
    "solicitud": r"\bSOLICITUD\b",
    "senores": r"\bSE[NÑ]ORES\b",
    "sello": r"\bRECIBIDO\b|\bRADICACI",
    "asunto": r"\bASUNTO\b|\bREF(?:ERENCIA)?\b",
    "cedula": r"\bCEDULA\b|\bC\.?\s?C\.?\s",
}
_FECHA = re.compile(r"\b\d{1,2}\s*(?:DE\s+[A-Z]+|[/.-]\s*\d{1,2})\s*(?:DE\s+|[/.-]\s*)\d{2,4}\b")
#: Una hoja con menos palabras que éstas está casi vacía.
PALABRAS_DE_UNA_HOJA_VACIA = 12


def _categoria(motivo: str) -> str:
    """De qué es una prueba del revisor, por sus palabras: «folio», «cláusula», «página»…"""
    llano = plano(motivo)
    for clave, patron in (
        ("folio", r"FOLIO"),
        ("clausula", r"CLAUSULA"),
        ("pagina", r"PAGINA \d+ DE"),
        ("frase", r"FRASE"),
        ("persona", r"OTRA PERSONA|C\.C\."),
        ("sello", r"SELLO|\bRE\b"),
        ("salto", r"SALTANDO"),
        ("regla", r"REGLA"),
    ):
        if re.search(patron, llano):
            return clave
    return "otra"


def _palabras(texto: str) -> int:
    return len(re.findall(r"[A-ZÑ]{3,}", plano(texto)))


def rasgos_de_la_costura(
    costura: Costura,
    izquierda: str,
    derecha: str,
    *,
    habilidad: str | None = None,
    abre_por_regla: bool = False,
    folios: tuple[int | None, int | None] = (None, None),
) -> dict[str, float]:
    """Los rasgos de una costura: lo que decidieron las reglas, lo que dice el papel en contra y cómo son las dos hojas."""
    rasgos: dict[str, float] = {f"decision:{costura.decision}": 1.0}
    fuertes = sum(1 for prueba in costura.pruebas if prueba.fuerte)
    debiles = len(costura.pruebas) - fuertes
    rasgos[f"fuertes:{min(fuertes, 2)}"] = 1.0
    rasgos[f"debiles:{min(debiles, 2)}"] = 1.0
    for prueba in costura.pruebas:
        rasgos[f"prueba:{_categoria(prueba.motivo)}:{'fuerte' if prueba.fuerte else 'debil'}"] = 1.0
    if costura.contra_una_regla:
        rasgos["contra_una_regla"] = 1.0
    if abre_por_regla:
        rasgos["abre_por_regla"] = 1.0
    if _palabras(derecha) < PALABRAS_DE_UNA_HOJA_VACIA:
        rasgos["derecha:vacia"] = 1.0
    if _palabras(izquierda) < PALABRAS_DE_UNA_HOJA_VACIA:
        rasgos["izquierda:vacia"] = 1.0
    if frase_partida(izquierda, derecha):
        rasgos["frase_partida"] = 1.0
    de_izquierda, de_derecha = pagina_declarada(izquierda), pagina_declarada(derecha)
    if de_derecha and de_derecha[0] == 1:
        rasgos["pagina_declarada:uno"] = 1.0
    elif de_izquierda and de_derecha and de_derecha[0] == de_izquierda[0] + 1:
        rasgos["pagina_declarada:sigue"] = 1.0
    antes, despues = cedulas(izquierda), cedulas(derecha)
    if antes and despues:
        rasgos["cedulas:comparten" if antes & despues else "cedulas:distintas"] = 1.0
    cabecera = plano(derecha)[:300]
    # El primer renglón con algo, en mayúsculas en el papel: un título impreso.
    primera = next((r.strip() for r in (derecha or "").splitlines() if r.strip()), "")
    if len(re.findall(r"[A-ZÑ]{3,}", plano(primera))) >= 2 and not re.search(r"[a-zñ]", primera):
        rasgos["derecha:titulo"] = 1.0
    for clave, patron in _CLAVES.items():
        if re.search(patron, cabecera):
            rasgos[f"derecha:{clave}"] = 1.0
    if _FECHA.search(cabecera):
        rasgos["derecha:fecha"] = 1.0
    folio_izquierda, folio_derecha = folios
    if folio_izquierda is not None and folio_derecha is not None:
        if folio_derecha == folio_izquierda + 1:
            rasgos["folio:sigue"] = 1.0
        elif folio_derecha == 1:
            rasgos["folio:uno"] = 1.0
        else:
            rasgos["folio:otro"] = 1.0
    if habilidad:
        rasgos[f"habilidad:{plano(habilidad).replace(' ', '_')}"] = 1.0
    return rasgos


@dataclass(frozen=True, slots=True)
class Dictamen:
    """Lo que el modelo dice de una costura: cortada o unida, con cuánta confianza."""

    decision: str
    confianza: float
    #: Si la confianza alcanza el umbral para decidir sin la IA.
    seguro: bool


@dataclass
class ModeloDeCosturas:
    lr: RegresionLogistica
    umbral: float = UMBRAL_POR_OMISION

    @classmethod
    def entrenar(cls, ejemplos: Sequence[Ejemplo], *, comprobar: Comprobar = _nada) -> ModeloDeCosturas:
        """El modelo, con el umbral más bajo que acierta ``ACIERTO_EXIGIDO`` en lo de práctica fuera del margen."""
        lr = RegresionLogistica.entrenar(ejemplos, positiva=CORTE, comprobar=comprobar)
        modelo = cls(lr=lr)
        dudosas = [e for e in ejemplos if e.extra.get("fuera_del_margen")] or list(ejemplos)
        for umbral in UMBRALES:
            modelo.umbral = umbral
            decididas = [(modelo.dictamen(e.rasgos), e.etiqueta) for e in dudosas]
            seguras = [(d.decision == etiqueta) for d, etiqueta in decididas if d.seguro]
            if seguras and sum(seguras) / len(seguras) >= ACIERTO_EXIGIDO:
                break
        return modelo

    def dictamen(self, rasgos: Mapping[str, float]) -> Dictamen:
        p = self.lr.probabilidad(rasgos)
        decision, confianza = (CORTE, p) if p >= 0.5 else (UNION, 1.0 - p)
        return Dictamen(decision, confianza, confianza >= self.umbral)

    def como_dict(self) -> dict:
        return {"lr": self.lr.como_dict(), "umbral": self.umbral}

    @classmethod
    def de_dict(cls, datos: Mapping) -> ModeloDeCosturas:
        return cls(
            lr=RegresionLogistica.de_dict(datos.get("lr") or {"positiva": CORTE}),
            umbral=float(datos.get("umbral", UMBRAL_POR_OMISION)),
        )
