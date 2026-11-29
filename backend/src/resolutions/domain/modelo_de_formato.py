"""Reconocer el formato de una hoja: qué habilidad la procesa, y cuándo es un formato que nunca se vio.

El tercero de los cuatro modelos del aprendizaje automático local (2026-11-28).
Un **Naive Bayes multinomial** sobre el texto de cada hoja -- su capa de texto
o lo que leyó el OCR --: las palabras de la hoja y los n-gramas de cuatro
letras de su cabecera, donde va el título impreso. Las etiquetas son la
habilidad con que se procesó cada PDF en los trabajos que terminaron sin fallo.

**Ayuda al clasificador por PDF** (``clasificador-por-pdf-y-formato-nuevo``),
no lo reemplaza: las reglas de ``domain/patrones.py`` siguen mandando, y el
modelo nunca desvía solo un PDF contra una regla fuerte.

**«FORMATO NUEVO»**, pendiente desde el 2026-11-27: un PDF cuya probabilidad
máxima, templada, queda baja en todas las clases -- o cuyas palabras son raras
para la clase que más se le parece (su **tipicidad**: lo que cada palabra suya
le cuesta, en promedio, a esa clase) -- es un papel que nunca se procesó. Los
umbrales se aprenden de los propios datos: se entrena con la mitad de los
libros y se mira cómo de típicos son los de la otra mitad, que son papel
conocido; por debajo de lo que dejó fuera al 5 % de lo conocido de su clase,
es nuevo. Se nombra por sus títulos impresos comunes (``titulos_comunes``),
nunca con un nombre genérico.

Las palabras cuentan con su logaritmo (1 + log de las veces): una hoja que
repite cien veces «RESOLUCIÓN» no es cien veces más resolución.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from .modelos_base import (
    Comprobar,
    Ejemplo,
    NaiveBayes,
    _nada,
    contar,
    cuantil,
    cubeta,
    ngramas,
    palabras,
    plano,
)

NOMBRE_DEL_MODELO = "formato"

#: Cuánto texto de cada hoja se mira: el principio, donde está lo que la distingue.
LARGO_MIRADO = 1500
#: La cabecera, de donde salen los n-gramas: el título impreso y el membrete.
LARGO_DE_LA_CABECERA = 400
#: Cuántos rasgos distintos como mucho de una hoja.
RASGOS_POR_HOJA = 300
#: Cuántos rasgos distintos como mucho en el modelo entero: el tope de memoria.
RASGOS_DEL_MODELO = 60_000
#: Una hoja con menos palabras que éstas no tiene capa que decir nada.
PALABRAS_DE_UNA_HOJA = 5
#: Qué parte de lo conocido puede quedar por debajo del umbral de «nuevo».
FALSOS_NUEVOS = 0.05
#: Cuántos libros de prueba de una habilidad hacen falta para darle su propio umbral de tipicidad.
LIBROS_PARA_LA_TIPICIDAD = 3
#: Lo que se usa si no hay datos para calibrar.
UMBRAL_POR_OMISION = 0.5
COBERTURA_POR_OMISION = 0.3


def rasgos_de_la_hoja(texto: str | None) -> dict[str, float]:
    """Las palabras de la hoja y los n-gramas de su cabecera, contados."""
    llano = plano(texto or "")[:LARGO_MIRADO]
    if len(palabras(llano)) < PALABRAS_DE_UNA_HOJA:
        return {}
    rasgos = [f"p:{palabra}" for palabra in palabras(llano)]
    rasgos += [f"c:{n}" for n in ngramas(llano[:LARGO_DE_LA_CABECERA], 4)]
    return {rasgo: 1.0 + math.log(veces) for rasgo, veces in contar(rasgos, tope=RASGOS_POR_HOJA).items()}


@dataclass(frozen=True, slots=True)
class Reconocido:
    """Lo que el modelo cree de un PDF."""

    habilidad: str | None
    #: La probabilidad media, templada, de la habilidad elegida en sus hojas con capa.
    confianza: float
    #: Qué parte de sus rasgos conoce el modelo.
    cobertura: float
    #: Si es un formato que el modelo nunca vio.
    nuevo: bool
    hojas: int
    #: Lo que cada rasgo suyo le cuesta, en promedio, a la habilidad elegida (log-probabilidad).
    tipicidad: float = 0.0


@dataclass
class ModeloDeFormato:
    nb: NaiveBayes
    umbral: float = UMBRAL_POR_OMISION
    cobertura_minima: float = COBERTURA_POR_OMISION
    #: Por habilidad, la tipicidad por debajo de la cual un PDF es nuevo; «*» vale para las demás.
    tipicidad_minima: dict[str, float] = field(default_factory=dict)

    @classmethod
    def entrenar(cls, ejemplos: Sequence[Ejemplo], *, comprobar: Comprobar = _nada) -> ModeloDeFormato:
        """El modelo de las hojas, con los umbrales de lo nuevo calibrados con una mitad de los libros."""
        utiles = [ejemplo for ejemplo in ejemplos if ejemplo.rasgos]
        modelo = cls(nb=NaiveBayes.entrenar(utiles, tope_de_rasgos=RASGOS_DEL_MODELO, comprobar=comprobar))
        libros = sorted({ejemplo.libro or "" for ejemplo in utiles})
        mitad_a = {libro for libro in libros if cubeta(libro, 7) < 0.5}
        a = [ejemplo for ejemplo in utiles if (ejemplo.libro or "") in mitad_a]
        b = [ejemplo for ejemplo in utiles if (ejemplo.libro or "") not in mitad_a]
        if a and b:
            parcial = cls(nb=NaiveBayes.entrenar(a, tope_de_rasgos=RASGOS_DEL_MODELO, comprobar=comprobar))
            vistos = {ejemplo.etiqueta for ejemplo in a}
            confianzas, coberturas = [], []
            tipicidades: dict[str, list[float]] = {}
            for _libro, suyos in sorted(_por_libro(e for e in b if e.etiqueta in vistos).items()):
                comprobar()
                reconocido = parcial.de_las_hojas([e.rasgos for e in suyos])
                confianzas.append(reconocido.confianza)
                coberturas.append(reconocido.cobertura)
                tipicidades.setdefault(reconocido.habilidad or "*", []).append(reconocido.tipicidad)
            if confianzas:
                modelo.umbral = round(cuantil(confianzas, FALSOS_NUEVOS), 4)
                modelo.cobertura_minima = round(cuantil(coberturas, FALSOS_NUEVOS), 4)
                todas = [t for suyas in tipicidades.values() for t in suyas]
                modelo.tipicidad_minima = {"*": round(cuantil(todas, FALSOS_NUEVOS), 4)}
                for clase, suyas in sorted(tipicidades.items()):
                    if len(suyas) >= LIBROS_PARA_LA_TIPICIDAD:
                        modelo.tipicidad_minima[clase] = round(cuantil(suyas, FALSOS_NUEVOS), 4)
        return modelo

    def tipicidad(self, rasgos: Mapping[str, float], clase: str) -> float:
        """Lo que cada rasgo de la hoja le cuesta, en promedio, a esa clase: muy negativo es raro para ella."""
        suyos = self.nb.conteos.get(clase, {})
        denominador = self.nb.totales.get(clase, 0.0) + self.nb.alfa * max(1, self.nb.vocabulario)
        peso = sum(rasgos.values())
        if not peso or denominador <= 0:
            return 0.0
        return sum(v * math.log((suyos.get(r, 0.0) + self.nb.alfa) / denominador) for r, v in rasgos.items()) / peso

    def hoja(self, rasgos: Mapping[str, float]) -> dict[str, float]:
        """P(habilidad | hoja), templada; vacío si la hoja no dice nada."""
        if not rasgos:
            return {}
        return self.nb.probabilidades(rasgos, templado=True)

    def de_las_hojas(self, hojas: Iterable[Mapping[str, float]]) -> Reconocido:
        """Lo que cree de un PDF por sus hojas: la media de sus probabilidades y cuánto conoce de ellas."""
        sumas: dict[str, float] = {}
        n = conocidos = total = 0
        utiles = [rasgos for rasgos in hojas if rasgos]
        for rasgos in utiles:
            for clase, p in self.hoja(rasgos).items():
                sumas[clase] = sumas.get(clase, 0.0) + p
            n += 1
            total += sum(rasgos.values())
            conocidos += sum(v for r, v in rasgos.items() if self.nb.conocido(r))
        if not n or not sumas:
            return Reconocido(None, 0.0, 0.0, False, 0)
        mejor = max(sorted(sumas), key=lambda clase: sumas[clase])
        confianza = sumas[mejor] / n
        cobertura = conocidos / total if total else 0.0
        tipicidad = sum(self.tipicidad(rasgos, mejor) for rasgos in utiles) / n
        minima = self.tipicidad_minima.get(mejor, self.tipicidad_minima.get("*"))
        nuevo = (
            confianza < self.umbral
            or cobertura < self.cobertura_minima
            or (minima is not None and tipicidad < minima)
        )
        return Reconocido(mejor, confianza, cobertura, nuevo, n, tipicidad)

    def del_pdf(self, textos: Sequence[str | None]) -> Reconocido:
        return self.de_las_hojas(rasgos_de_la_hoja(texto) for texto in textos)

    def como_dict(self) -> dict:
        return {
            "nb": self.nb.como_dict(),
            "umbral": self.umbral,
            "cobertura_minima": self.cobertura_minima,
            "tipicidad_minima": dict(sorted(self.tipicidad_minima.items())),
        }

    @classmethod
    def de_dict(cls, datos: Mapping) -> ModeloDeFormato:
        return cls(
            nb=NaiveBayes.de_dict(datos.get("nb") or {}),
            umbral=float(datos.get("umbral", UMBRAL_POR_OMISION)),
            cobertura_minima=float(datos.get("cobertura_minima", COBERTURA_POR_OMISION)),
            tipicidad_minima={str(k): float(v) for k, v in (datos.get("tipicidad_minima") or {}).items()},
        )


def _por_libro(ejemplos: Iterable[Ejemplo]) -> dict[str, list[Ejemplo]]:
    salida: dict[str, list[Ejemplo]] = {}
    for ejemplo in ejemplos:
        salida.setdefault(ejemplo.libro or "", []).append(ejemplo)
    return salida


# -- el nombre de un formato nuevo -------------------------------------------------------------

#: Cuántos renglones de arriba de cada hoja se miran para los títulos.
RENGLONES_DEL_TITULO = 6
#: Cuántos títulos se dicen.
TITULOS_QUE_SE_DICEN = 3


def titulos_comunes(textos: Sequence[str | None]) -> list[str]:
    """Los títulos impresos que más se repiten en las cabeceras de un PDF: con ellos se nombra un formato nuevo.

    Un título es un renglón de dos a ocho palabras, casi todo letras, de los
    ``RENGLONES_DEL_TITULO`` primeros de la hoja, sin sus cifras: «RECIBO DE
    CAJA No 12» y «No 13» son el mismo título. Primero los que salen en más
    hojas; si ninguno se repite, los de la primera hoja con alguno.
    """
    cuenta: Counter[str] = Counter()
    primeros: list[str] = []
    for texto in textos:
        vistos = set()
        for renglon in str(texto or "").splitlines()[:RENGLONES_DEL_TITULO]:
            llano = " ".join(re.sub(r"\d+", " ", plano(renglon)).split())
            letras = sum(1 for c in llano if c.isalpha())
            partes = re.findall(r"[A-ZÑ]{2,}", llano)
            if 2 <= len(partes) <= 8 and letras >= 0.7 * len(llano.replace(" ", "")) and llano not in vistos:
                vistos.add(llano)
                cuenta[llano] += 1
                if not cuenta.total() > len(vistos):
                    primeros.append(llano)
    repetidos = [titulo for titulo, veces in cuenta.most_common() if veces >= 2]
    return (repetidos or primeros)[:TITULOS_QUE_SE_DICEN]
