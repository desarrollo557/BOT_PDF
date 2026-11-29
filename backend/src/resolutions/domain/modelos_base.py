"""Las piezas del aprendizaje automático local: modelos pequeños, en Python puro, deterministas y en JSON.

El operador, 2026-11-28: «necesito que el bot aprenda totalmente de manera
automatizada con machine learning», y eligió **sólo modelos locales**, gratis y
sin GPU. El proyecto es Python puro a propósito -- el dominio no tiene ninguna
dependencia --, así que aquí no entra numpy ni scikit-learn: los modelos son
los de toda la vida, escritos a mano y pequeños.

* **Naive Bayes multinomial** sobre rasgos dispersos (n-gramas de caracteres y
  palabras): reconocer el formato de una hoja.
* **Regresión logística binaria con SGD** sobre rasgos dispersos: decidir una
  costura.
* **Partir por libro** en práctica y prueba: todas las hojas, filas o costuras
  de un mismo libro caen del mismo lado, o el modelo se examinaría con la letra
  que ya vio (fuga).

Todo es determinista con ``SEMILLA``: el mismo dato, el mismo modelo, byte a
byte. Y todo va y vuelve de un diccionario que se guarda en JSON, con los
números redondeados a ``DECIMALES`` para que el archivo no cambie por ruido.

Lo largo se puede cortar: los bucles de entrenamiento llaman cada tanto a
``comprobar`` (el plazo del entrenador: tiempo tope y cancelación), que lanza
si se acabó el tiempo. Aquí no se sabe qué hora es: lo sabe quien lo pasa.
"""

from __future__ import annotations

import hashlib
import math
import random
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

#: La semilla de todo lo que se baraja: el mismo dato da el mismo modelo.
SEMILLA = 20261128
#: Con cuántos decimales se guardan los números de un modelo.
DECIMALES = 6
#: Cada cuántas vueltas de un bucle largo se llama a ``comprobar``.
VUELTAS_ENTRE_COMPROBACIONES = 500
#: Qué parte de los libros va a la prueba.
PARTE_DE_PRUEBA = 0.3

Comprobar = Callable[[], None]


def _nada() -> None:
    return None


# -- el texto en rasgos -----------------------------------------------------------------


def plano(texto: str) -> str:
    """Mayúsculas, sin tildes (la Ñ se queda) y un solo espacio entre palabras."""
    salida = []
    for letra in str(texto or ""):
        if letra in "ñÑ":
            salida.append("Ñ")
            continue
        base = unicodedata.normalize("NFD", letra)[:1]
        salida.append(base.upper() if base.isascii() else " ")
    return re.sub(r"\s+", " ", "".join(salida)).strip()


def palabras(texto: str, *, minimo: int = 3) -> list[str]:
    """Las palabras de letras de un texto, en plano, de ``minimo`` letras o más."""
    return [palabra for palabra in re.findall(r"[A-ZÑ]+", plano(texto)) if len(palabra) >= minimo]


def ngramas(texto: str, n: int = 4) -> list[str]:
    """Los n-gramas de caracteres del texto en plano, con un espacio a cada lado de cada palabra."""
    salida = []
    for palabra in re.findall(r"[A-ZÑ0-9]+", plano(texto)):
        rodeada = f" {palabra} "
        salida.extend(rodeada[i : i + n] for i in range(max(1, len(rodeada) - n + 1)))
    return salida


def contar(rasgos: Iterable[str], tope: int | None = None) -> dict[str, float]:
    """Cuántas veces sale cada rasgo; con ``tope``, sólo los ``tope`` primeros distintos."""
    cuenta: dict[str, float] = {}
    for rasgo in rasgos:
        if tope is not None and rasgo not in cuenta and len(cuenta) >= tope:
            continue
        cuenta[rasgo] = cuenta.get(rasgo, 0.0) + 1.0
    return cuenta


# -- los ejemplos y cómo se parten -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Ejemplo:
    """Un caso para aprender: sus rasgos, lo que es, cuánto se le cree y de qué libro sale."""

    rasgos: Mapping[str, float]
    etiqueta: str
    #: Cuánto se le cree: lo del operador pesa más que lo que dio el consenso.
    peso: float = 1.0
    #: El libro -- la mano, el PDF de origen --: todo lo de un libro cae del mismo lado.
    libro: str | None = None
    #: Si lo confirmó una persona: la prueba se mide sobre esto cuando lo hay.
    oro: bool = False
    #: Lo que el caso necesita además para medirse (la decisión inicial de una costura…).
    extra: Mapping[str, object] = field(default_factory=dict)


def cubeta(clave: str, semilla: int = SEMILLA) -> float:
    """Un número de 0 a 1 fijo para cada clave: decide de qué lado cae un libro sin barajar nada."""
    huella = hashlib.sha256(f"{semilla}:{clave}".encode()).hexdigest()
    return int(huella[:12], 16) / float(0xFFFFFFFFFFFF)


def es_de_prueba(libro: str | None, parte: float = PARTE_DE_PRUEBA, semilla: int = SEMILLA) -> bool:
    """Si ese libro va a la prueba. Sin libro no se sabe de qué mano es: va a la práctica."""
    return bool(libro) and cubeta(str(libro), semilla) < parte


def partir_por_libro(
    casos: Sequence, libro_de: Callable[[object], str | None], parte: float = PARTE_DE_PRUEBA, semilla: int = SEMILLA
) -> tuple[list, list]:
    """Práctica y prueba, con cada libro entero de un lado: sin fuga de una a otra.

    Si con ``parte`` no cae ningún libro en la prueba -- pocos libros --, va el
    de cubeta más baja: un modelo sin prueba no se puede adoptar, pero tampoco
    se puede medir. Con un solo libro no hay partición posible: todo es práctica.
    """
    libros = sorted({str(libro) for caso in casos if (libro := libro_de(caso))})
    de_prueba = {libro for libro in libros if cubeta(libro, semilla) < parte}
    if not de_prueba and len(libros) >= 2:
        de_prueba = {min(libros, key=lambda libro: cubeta(libro, semilla))}
    practica = [caso for caso in casos if str(libro_de(caso) or "") not in de_prueba]
    prueba = [caso for caso in casos if str(libro_de(caso) or "") in de_prueba]
    return practica, prueba


# -- Naive Bayes multinomial --------------------------------------------------------------------


@dataclass
class NaiveBayes:
    """Naive Bayes multinomial con suavizado de Laplace: P(clase | rasgos) ∝ P(clase) · Π P(rasgo | clase)."""

    alfa: float = 0.5
    #: Por clase, el peso de sus ejemplos (el prior) y cuánto pesa cada rasgo.
    documentos: dict[str, float] = field(default_factory=dict)
    conteos: dict[str, dict[str, float]] = field(default_factory=dict)
    totales: dict[str, float] = field(default_factory=dict)
    vocabulario: int = 0

    @classmethod
    def entrenar(
        cls,
        ejemplos: Iterable[Ejemplo],
        *,
        alfa: float = 0.5,
        tope_de_rasgos: int | None = None,
        comprobar: Comprobar = _nada,
    ) -> NaiveBayes:
        """El modelo de esos ejemplos. Con ``tope_de_rasgos`` se quedan los más frecuentes: el tope de memoria."""
        modelo = cls(alfa=alfa)
        frecuencia: dict[str, float] = {}
        for vuelta, ejemplo in enumerate(ejemplos):
            if vuelta % VUELTAS_ENTRE_COMPROBACIONES == 0:
                comprobar()
            clase = ejemplo.etiqueta
            modelo.documentos[clase] = modelo.documentos.get(clase, 0.0) + ejemplo.peso
            suyos = modelo.conteos.setdefault(clase, {})
            for rasgo, veces in ejemplo.rasgos.items():
                suyos[rasgo] = suyos.get(rasgo, 0.0) + veces * ejemplo.peso
                frecuencia[rasgo] = frecuencia.get(rasgo, 0.0) + veces * ejemplo.peso
        if tope_de_rasgos is not None and len(frecuencia) > tope_de_rasgos:
            # Los más frecuentes, y entre iguales por orden alfabético: determinista.
            quedan = {rasgo for rasgo, _ in sorted(frecuencia.items(), key=lambda par: (-par[1], par[0]))[:tope_de_rasgos]}
            for clase, suyos in modelo.conteos.items():
                modelo.conteos[clase] = {rasgo: veces for rasgo, veces in suyos.items() if rasgo in quedan}
            frecuencia = {rasgo: frecuencia[rasgo] for rasgo in quedan}
        modelo.vocabulario = len(frecuencia)
        modelo.totales = {clase: sum(suyos.values()) for clase, suyos in modelo.conteos.items()}
        return modelo

    @property
    def clases(self) -> list[str]:
        return sorted(self.documentos)

    def conocido(self, rasgo: str) -> bool:
        return any(rasgo in suyos for suyos in self.conteos.values())

    def log_verosimilitud(self, rasgos: Mapping[str, float]) -> dict[str, float]:
        """Por clase, log P(clase) + Σ veces · log P(rasgo | clase). Los rasgos que nunca vio no cuentan."""
        total = sum(self.documentos.values()) or 1.0
        clases = len(self.documentos) or 1
        vistos = {rasgo: veces for rasgo, veces in rasgos.items() if self.conocido(rasgo)}
        salida = {}
        for clase in self.clases:
            suyos = self.conteos.get(clase, {})
            denominador = self.totales.get(clase, 0.0) + self.alfa * max(1, self.vocabulario)
            puntos = math.log((self.documentos[clase] + 1.0) / (total + clases))
            for rasgo, veces in vistos.items():
                puntos += veces * math.log((suyos.get(rasgo, 0.0) + self.alfa) / denominador)
            salida[clase] = puntos
        return salida

    def probabilidades(self, rasgos: Mapping[str, float], *, templado: bool = False) -> dict[str, float]:
        """P(clase | rasgos). ``templado`` divide entre cuántos rasgos conocidos hay: no se fía de cien palabras como de cien pruebas."""
        puntos = self.log_verosimilitud(rasgos)
        if templado:
            n = sum(veces for rasgo, veces in rasgos.items() if self.conocido(rasgo))
            if n > 0:
                puntos = {clase: valor / math.sqrt(n) for clase, valor in puntos.items()}
        return suavizar(puntos)

    def como_dict(self) -> dict:
        return {
            "alfa": self.alfa,
            "documentos": _redondear(self.documentos),
            "conteos": {clase: _redondear(suyos) for clase, suyos in sorted(self.conteos.items())},
            "vocabulario": self.vocabulario,
        }

    @classmethod
    def de_dict(cls, datos: Mapping) -> NaiveBayes:
        modelo = cls(
            alfa=float(datos.get("alfa", 0.5)),
            documentos={str(k): float(v) for k, v in (datos.get("documentos") or {}).items()},
            conteos={
                str(clase): {str(k): float(v) for k, v in suyos.items()}
                for clase, suyos in (datos.get("conteos") or {}).items()
            },
            vocabulario=int(datos.get("vocabulario") or 0),
        )
        modelo.totales = {clase: sum(suyos.values()) for clase, suyos in modelo.conteos.items()}
        return modelo


def suavizar(puntos: Mapping[str, float]) -> dict[str, float]:
    """Softmax de unos log-puntos: probabilidades que suman uno, sin desbordar."""
    if not puntos:
        return {}
    tope = max(puntos.values())
    exps = {clase: math.exp(valor - tope) for clase, valor in puntos.items()}
    suma = sum(exps.values()) or 1.0
    return {clase: valor / suma for clase, valor in exps.items()}


# -- regresión logística ------------------------------------------------------------------------


def sigmoide(valor: float) -> float:
    if valor >= 0:
        return 1.0 / (1.0 + math.exp(-valor))
    exp = math.exp(valor)
    return exp / (1.0 + exp)


@dataclass
class RegresionLogistica:
    """Regresión logística binaria sobre rasgos dispersos, entrenada con SGD y regularización L2.

    La etiqueta positiva es ``positiva`` («corte»); cualquier otra es la negativa.
    """

    positiva: str = "1"
    pesos: dict[str, float] = field(default_factory=dict)
    sesgo: float = 0.0

    @classmethod
    def entrenar(
        cls,
        ejemplos: Sequence[Ejemplo],
        *,
        positiva: str = "1",
        epocas: int = 12,
        tasa: float = 0.2,
        l2: float = 1e-4,
        semilla: int = SEMILLA,
        comprobar: Comprobar = _nada,
    ) -> RegresionLogistica:
        """El modelo de esos ejemplos: ``epocas`` pasadas en un orden barajado con ``semilla``."""
        modelo = cls(positiva=positiva)
        orden = list(range(len(ejemplos)))
        azar = random.Random(semilla)
        vueltas = 0
        for epoca in range(epocas):
            azar.shuffle(orden)
            paso = tasa / (1.0 + epoca)
            for indice in orden:
                vueltas += 1
                if vueltas % VUELTAS_ENTRE_COMPROBACIONES == 0:
                    comprobar()
                ejemplo = ejemplos[indice]
                y = 1.0 if ejemplo.etiqueta == positiva else 0.0
                error = (modelo.probabilidad(ejemplo.rasgos) - y) * ejemplo.peso
                modelo.sesgo -= paso * error
                for rasgo, valor in ejemplo.rasgos.items():
                    actual = modelo.pesos.get(rasgo, 0.0)
                    modelo.pesos[rasgo] = actual - paso * (error * valor + l2 * actual)
        return modelo

    def probabilidad(self, rasgos: Mapping[str, float]) -> float:
        """P(positiva | rasgos)."""
        return sigmoide(self.sesgo + sum(self.pesos.get(rasgo, 0.0) * valor for rasgo, valor in rasgos.items()))

    def como_dict(self) -> dict:
        return {"positiva": self.positiva, "sesgo": round(self.sesgo, DECIMALES), "pesos": _redondear(self.pesos)}

    @classmethod
    def de_dict(cls, datos: Mapping) -> RegresionLogistica:
        return cls(
            positiva=str(datos.get("positiva", "1")),
            pesos={str(k): float(v) for k, v in (datos.get("pesos") or {}).items()},
            sesgo=float(datos.get("sesgo") or 0.0),
        )


def _redondear(valores: Mapping[str, float]) -> dict[str, float]:
    return {clave: round(float(valor), DECIMALES) for clave, valor in sorted(valores.items())}


# -- medir ------------------------------------------------------------------------------------------


def exactitud(aciertos: Iterable[bool]) -> tuple[float, int]:
    """La parte de aciertos y cuántos casos hubo; sin casos, 0."""
    lista = list(aciertos)
    return (sum(1 for acierto in lista if acierto) / len(lista) if lista else 0.0), len(lista)


def cuantil(valores: Sequence[float], q: float) -> float:
    """El cuantil ``q`` de los valores, interpolado; sin valores, 0."""
    ordenados = sorted(valores)
    if not ordenados:
        return 0.0
    posicion = (len(ordenados) - 1) * min(1.0, max(0.0, q))
    bajo = math.floor(posicion)
    alto = math.ceil(posicion)
    return ordenados[bajo] + (ordenados[alto] - ordenados[bajo]) * (posicion - bajo)
