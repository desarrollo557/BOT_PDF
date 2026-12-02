"""El modelo de lenguaje propio: cómo se escribe en estos libros, aprendido del texto que el bot ya confirmó (2026-12-02).

Un paleógrafo lee mejor una palabra borrosa porque sabe qué suele venir: tras
«a los veinte y» viene un número, tras «examen» viene «preparatorio», tras
«del alumno» viene un nombre. Ese saber se aprende aquí, gratis y sin nadie
de fuera, de **todo el texto que el propio bot ya confirmó**: las fórmulas
de las actas, las fechas en letras, los nombres.

Es un modelo de n-gramas de **caracteres** con interpolación de Witten-Bell,
en Python puro: no tiene vocabulario cerrado, así que da probabilidad también
a un apellido que nunca vio, letra por letra.

**Nunca decide solo.** Guía la búsqueda en haz del CTC y pesa en el índice
como un rasgo más; lo que la imagen no apoya no gana por sonar bien. Es
justo el fallo medido de la visión -- cambiar un apellido raro por uno común
-- y no se va a repetir aquí.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

#: Cuántas letras de historia mira: 5 da para «PREPA» → «R».
ORDEN = 5
#: El principio del texto.
INICIO = "^"
#: Las letras distintas que se suponen al repartir lo nunca visto.
LETRAS = 40


def normalizar(texto: str, *, recortar: bool = True) -> str:
    """Mayúsculas sin tildes (la Ñ se queda), cifras y un solo espacio; lo demás, fuera."""
    salida: list[str] = []
    for letra in str(texto or ""):
        if letra in "ñÑ":
            salida.append("Ñ")
            continue
        base = (
            unicodedata.normalize("NFD", letra).encode("ascii", "ignore").decode().upper()
        )
        if base.isalnum():
            salida.append(base)
        elif (letra.isspace() or letra in ".,;:-") and salida and salida[-1] != " ":
            salida.append(" ")
    unido = "".join(salida)
    return unido.strip() if recortar else unido


@dataclass
class ModeloDeLenguaje:
    """``cuentas[historia][letra]``: cuántas veces vino esa letra tras esa historia (de 0 a ORDEN-1 letras)."""

    orden: int = ORDEN
    cuentas: dict[str, dict[str, int]] = field(default_factory=dict)

    @classmethod
    def entrenar(cls, textos: Iterable[str], *, orden: int = ORDEN) -> ModeloDeLenguaje:
        modelo = cls(orden=orden)
        for texto in textos:
            limpio = normalizar(texto)
            if not limpio:
                continue
            serie = INICIO * (orden - 1) + limpio
            for i in range(orden - 1, len(serie)):
                letra = serie[i]
                for largo in range(orden):
                    historia = serie[i - largo : i]
                    fila = modelo.cuentas.setdefault(historia, {})
                    fila[letra] = fila.get(letra, 0) + 1
        return modelo

    def p_siguiente(self, historia: str, letra: str) -> float:
        """P(letra | historia), interpolada de Witten-Bell desde la historia vacía hasta la más larga."""
        p = 1.0 / LETRAS
        for largo in range(0, self.orden):
            if largo > len(historia):
                break
            fila = self.cuentas.get(historia[len(historia) - largo :] if largo else "")
            if not fila:
                continue
            total = sum(fila.values())
            distintas = len(fila)
            p = (fila.get(letra, 0) + distintas * p) / (total + distintas)
        return p

    def log_p_siguiente(self, historia: str, letra: str) -> float:
        historia = (
            (INICIO * (self.orden - 1) + normalizar(historia, recortar=False).lstrip())[
                -(self.orden - 1) :
            ]
            if self.orden > 1
            else ""
        )
        simbolo = normalizar(letra) or (" " if letra.isspace() else "")
        if not simbolo:
            return 0.0  # la puntuación no la juzga
        return math.log(self.p_siguiente(historia, simbolo[0]))

    def log_p(self, texto: str) -> float:
        limpio = normalizar(texto)
        serie = INICIO * (self.orden - 1) + limpio
        return sum(
            math.log(self.p_siguiente(serie[max(0, i - self.orden + 1) : i], serie[i]))
            for i in range(self.orden - 1, len(serie))
        )

    def por_letra(self, texto: str) -> float:
        """El log P medio por letra: para comparar textos de distinto largo."""
        largo = len(normalizar(texto))
        return self.log_p(texto) / largo if largo else 0.0

    def como_dict(self) -> dict:
        return {
            "orden": self.orden,
            "cuentas": {
                h: dict(sorted(f.items())) for h, f in sorted(self.cuentas.items())
            },
        }

    @classmethod
    def de_dict(cls, datos: object) -> ModeloDeLenguaje:
        if not isinstance(datos, Mapping):
            return cls()
        return cls(
            orden=int(datos.get("orden", ORDEN)),
            cuentas={
                str(h): {str(k): int(v) for k, v in (f or {}).items()}
                for h, f in (datos.get("cuentas") or {}).items()
            },
        )
