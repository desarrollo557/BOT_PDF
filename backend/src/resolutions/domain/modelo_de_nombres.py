"""El corrector de nombres y cédulas: un canal ruidoso por letra, aprendido de lo leído y lo confirmado.

El primero de los cuatro modelos del aprendizaje automático local (2026-11-28).
Lo que un lector -- Tesseract, el OCR de pago, la IA -- escribe de una palabra
a mano es la palabra real pasada por un **canal ruidoso**: cada letra se lee
bien casi siempre, a veces como otra («G» como «Q», «I» como «L») y a veces no
se lee o sobra. El canal se aprende de los pares «leído → confirmado»:

* **las verdades del operador**, con peso alto (``aprendizaje.PESO``);
* **el consenso y la IA que confirmó** otra lectura, con peso medio;
* **el padrón**: lo leído de una persona contra su nombre en el padrón.

Con el canal y un **vocabulario** con sus frecuencias -- el padrón, lo
confirmado y ``nombres_hispanos.txt`` --, la corrección más probable de una
palabra es la de siempre del corrector ortográfico: la que maximiza
P(real) · P(leído | real). Así «ORDOSGUITIA» es ORDOSGOITIA y «EUQENIA» es
EUGENIA, y una palabra que ya es conocida casi nunca se cambia.

**Separado por mano cuando hay datos:** un libro con ``PARES_DEL_LIBRO`` pares
propios usa su canal (la mano de 1958 escribe el 7 como un 4); los demás, el
global.

**Uso prudente** (``corregir_nombre``): se propone, y se aplica sólo si la
palabra propuesta **está en otra lectura del mismo papel** -- nunca se escribe
una letra que ningún lector vio -- y con la confianza por encima del umbral,
que también se aprende (el que más acierta sobre lo de práctica).

Las **cédulas** tienen su canal de cifras: de las candidatas -- las otras
lecturas, la del padrón -- se queda la más probable que tenga el largo y el
rango de una cédula (``aprendizaje.CIFRAS_DE_UNA_CEDULA``).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from .aprendizaje import CIFRAS_DE_UNA_CEDULA, alinear
from .modelos_base import DECIMALES, VUELTAS_ENTRE_COMPROBACIONES, Comprobar, _nada
from .text_distance import damerau_levenshtein

NOMBRE_DEL_MODELO = "nombres"

#: Las letras de un nombre y las cifras de una cédula.
LETRAS = "ABCDEFGHIJKLMNÑOPQRSTUVWXYZ"
CIFRAS = "0123456789"
#: Lo que se cree de una letra sin datos: leída bien unas 9 de cada 10 veces.
PSEUDO_IDENTIDAD = 50.0
PSEUDO_CAMBIO = 0.2
PSEUDO_SOBRA = 0.05
#: Cuántos pares propios necesita un libro para tener su canal.
PARES_DEL_LIBRO = 20
#: Hasta cuántas ediciones se buscan candidatas: una por cada tres letras.
LETRAS_POR_EDICION = 3
#: Las palabras que no se corrigen: los conectores de un nombre y lo muy corto.
CONECTORES = frozenset({"DE", "DEL", "LA", "LAS", "LOS", "Y", "SAN", "SANTA", "VDA", "VIUDA"})
LETRAS_MINIMAS = 4
#: El umbral de confianza por omisión, si no hay con qué calibrarlo.
UMBRAL_POR_OMISION = 0.9
#: Los umbrales entre los que se elige el que más acierta.
UMBRALES = (0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 0.98)
#: Entre qué valores se aprende cuánto se lee una letra como otra (el
#: pseudoconteo de cada cambio) y cuánto se cree en una palabra desconocida:
#: los que más aciertan sobre lo de práctica. Entre iguales, lo más prudente
#: -- menos cambios y más fe en lo leído --.
CAMBIOS = (0.2, 0.5, 1.0, 2.0, 4.0)
DESCONOCIDAS = (0.002, 0.01, 0.05, 0.2)


def palabras_del_nombre(texto: str | None) -> list[str]:
    """Las palabras de un nombre en mayúsculas, sin tildes, la Ñ incluida."""
    from .aprendizaje import NOMBRE, normalizar

    return normalizar(NOMBRE, texto or "").split()


@dataclass
class Canal:
    """P(leído | real) por símbolo, con lo que se cree sin datos como pseudoconteo."""

    alfabeto: str = LETRAS
    #: real → leído → peso; leído «» es una letra real que no se leyó.
    conteos: dict[str, dict[str, float]] = field(default_factory=dict)
    #: Las letras leídas que no estaban, y sobre cuántas letras.
    sobras: dict[str, float] = field(default_factory=dict)
    letras: float = 0.0
    pares: float = 0.0
    #: El pseudoconteo de cada cambio de letra: lo que se cree, sin datos, que
    #: una letra se lee como otra. Se aprende (``ModeloDeNombres.entrenar``).
    cambio: float = PSEUDO_CAMBIO

    def aprender(self, leido: str, real: str, peso: float = 1.0) -> None:
        for de, a in alinear(leido, real):
            if a == "":
                self.sobras[de] = self.sobras.get(de, 0.0) + peso
            else:
                fila = self.conteos.setdefault(a, {})
                fila[de] = fila.get(de, 0.0) + peso
                self.letras += peso
        self.pares += peso

    def log_p_simbolo(self, leido: str, real: str) -> float:
        fila = self.conteos.get(real, {})
        cuenta = fila.get(leido, 0.0) + (PSEUDO_IDENTIDAD if leido == real else self.cambio)
        total = sum(fila.values()) + PSEUDO_IDENTIDAD + self.cambio * len(self.alfabeto)
        return math.log(cuenta / total)

    def log_p_sobra(self, leido: str) -> float:
        return math.log((self.sobras.get(leido, 0.0) + PSEUDO_SOBRA) / (self.letras + PSEUDO_IDENTIDAD * 10))

    def log_p(self, leido: str, real: str) -> float:
        """log P(leído | real) de la palabra entera, por su alineamiento letra a letra."""
        return self.log_p_de(alinear(leido, real))

    def log_p_de(self, pares: Sequence[tuple[str, str]]) -> float:
        total = 0.0
        for de, a in pares:
            total += self.log_p_sobra(de) if a == "" else self.log_p_simbolo(de, a)
        return total

    def como_dict(self) -> dict:
        return {
            "alfabeto": self.alfabeto,
            "conteos": {real: {k: round(v, DECIMALES) for k, v in sorted(f.items())} for real, f in sorted(self.conteos.items())},
            "sobras": {k: round(v, DECIMALES) for k, v in sorted(self.sobras.items())},
            "letras": round(self.letras, DECIMALES),
            "pares": round(self.pares, DECIMALES),
            "cambio": self.cambio,
        }

    @classmethod
    def de_dict(cls, datos: Mapping) -> Canal:
        return cls(
            alfabeto=str(datos.get("alfabeto") or LETRAS),
            conteos={str(r): {str(k): float(v) for k, v in f.items()} for r, f in (datos.get("conteos") or {}).items()},
            sobras={str(k): float(v) for k, v in (datos.get("sobras") or {}).items()},
            letras=float(datos.get("letras") or 0.0),
            pares=float(datos.get("pares") or 0.0),
            cambio=float(datos.get("cambio") or PSEUDO_CAMBIO),
        )


@dataclass(frozen=True, slots=True)
class ParLeidoConfirmado:
    """Una palabra (o una cédula) leída y lo que se confirmó que era."""

    leido: str
    confirmado: str
    peso: float = 1.0
    libro: str | None = None
    #: «nombre» o «cedula».
    campo: str = "nombre"
    oro: bool = False


@dataclass(frozen=True, slots=True)
class Propuesta:
    """La corrección más probable de una palabra, con su confianza (la probabilidad a posteriori)."""

    original: str
    palabra: str
    confianza: float

    @property
    def cambia(self) -> bool:
        return self.palabra != self.original


@dataclass(frozen=True, slots=True)
class NombreCorregido:
    """Un nombre con las palabras que el modelo corrigió, cada una sostenida por otra lectura."""

    nombre: str
    confianza: float
    cambios: tuple[tuple[str, str], ...]


def _bigramas(palabra: str) -> set[str]:
    rodeada = f"^{palabra}$"
    return {rodeada[i : i + 2] for i in range(len(rodeada) - 1)}


@dataclass
class ModeloDeNombres:
    """El canal ruidoso global, el de cada libro con datos, el de las cifras y el vocabulario."""

    canal: Canal = field(default_factory=Canal)
    canales: dict[str, Canal] = field(default_factory=dict)
    cifras: Canal = field(default_factory=lambda: Canal(alfabeto=CIFRAS))
    vocabulario: dict[str, float] = field(default_factory=dict)
    #: Cuánto se cree que una palabra desconocida es buena tal cual (la parte
    #: de palabras confirmadas que no estaban en el vocabulario).
    desconocidas: float = 0.05
    umbral: float = UMBRAL_POR_OMISION
    _por_largo: dict[int, list[tuple[str, set[str]]]] = field(default_factory=dict, repr=False)
    _total: float = field(default=0.0, repr=False)

    # -- aprender ------------------------------------------------------------------

    @classmethod
    def entrenar(
        cls,
        pares: Iterable[ParLeidoConfirmado],
        vocabulario: Mapping[str, float],
        *,
        comprobar: Comprobar = _nada,
    ) -> ModeloDeNombres:
        modelo = cls(vocabulario={p: float(v) for p, v in vocabulario.items() if p and float(v) > 0})
        lista = list(pares)
        por_libro: dict[str, list[ParLeidoConfirmado]] = {}
        nuevas = vistas = 0.0
        for vuelta, par in enumerate(lista):
            if vuelta % VUELTAS_ENTRE_COMPROBACIONES == 0:
                comprobar()
            if par.campo == "cedula":
                modelo.cifras.aprender(par.leido, par.confirmado, par.peso)
                continue
            modelo.canal.aprender(par.leido, par.confirmado, par.peso)
            if par.libro:
                por_libro.setdefault(par.libro, []).append(par)
            vistas += par.peso
            if par.confirmado not in modelo.vocabulario:
                nuevas += par.peso
        for libro, suyos in sorted(por_libro.items()):
            if len(suyos) >= PARES_DEL_LIBRO:
                propio = Canal()
                for par in suyos:
                    propio.aprender(par.leido, par.confirmado, par.peso)
                modelo.canales[libro] = propio
        if vistas:
            modelo.desconocidas = min(0.5, max(0.01, nuevas / vistas))
        de_palabras = [par for par in lista if par.campo != "cedula" and len(par.leido) >= LETRAS_MINIMAS]
        modelo._ajustar(de_palabras, comprobar)
        modelo.umbral = modelo._calibrar(de_palabras, comprobar)
        return modelo

    def _poner(self, cambio: float, desconocidas: float) -> None:
        self.canal.cambio = cambio
        for canal in self.canales.values():
            canal.cambio = cambio
        self.desconocidas = desconocidas

    def _ajustar(self, pares: Sequence[ParLeidoConfirmado], comprobar: Comprobar) -> None:
        """El pseudoconteo de los cambios y la fe en lo desconocido que más aciertan en lo de práctica."""
        if not pares:
            return
        casos = []
        for vuelta, par in enumerate(pares):
            if vuelta % 50 == 0:
                comprobar()
            otras = [c for c in self.candidatas(par.leido) if c != par.leido]
            casos.append((par, [(c, alinear(par.leido, c)) for c in [par.leido, *otras]]))
        mejor: tuple | None = None
        for cambio in CAMBIOS:
            for desconocidas in DESCONOCIDAS:
                comprobar()
                self._poner(cambio, desconocidas)
                aciertos = 0.0
                for par, candidatas in casos:
                    canal = self.canales.get(par.libro or "", self.canal)
                    elegida = max(
                        sorted(candidatas), key=lambda c, canal=canal: self._log_prior(c[0]) + canal.log_p_de(c[1])
                    )[0]
                    aciertos += par.peso if elegida == par.confirmado else 0.0
                clave = (round(aciertos, 6), -cambio, desconocidas)
                if mejor is None or clave > mejor[0]:
                    mejor = (clave, cambio, desconocidas)
        assert mejor is not None
        self._poner(mejor[1], mejor[2])

    def _calibrar(self, pares: Sequence[ParLeidoConfirmado], comprobar: Comprobar) -> float:
        """El umbral que más acierta sobre lo de práctica; entre iguales, el más alto (el más prudente)."""
        if not pares:
            return UMBRAL_POR_OMISION
        propuestas = []
        for vuelta, par in enumerate(pares):
            if vuelta % 50 == 0:
                comprobar()
            propuestas.append((self.corregir(par.leido, par.libro), par.confirmado))
        mejor, mejor_umbral = -1.0, UMBRAL_POR_OMISION
        for umbral in UMBRALES:
            aciertos = sum(
                1
                for propuesta, bueno in propuestas
                if (propuesta.palabra if propuesta.confianza >= umbral else propuesta.original) == bueno
            )
            if aciertos >= mejor:
                mejor, mejor_umbral = aciertos, umbral
        return mejor_umbral

    # -- corregir -----------------------------------------------------------------

    def _indice(self) -> dict[int, list[tuple[str, set[str]]]]:
        if not self._por_largo and self.vocabulario:
            for palabra in sorted(self.vocabulario):
                self._por_largo.setdefault(len(palabra), []).append((palabra, _bigramas(palabra)))
        return self._por_largo

    def candidatas(self, palabra: str) -> list[str]:
        """Las palabras del vocabulario a pocas ediciones: una cada ``LETRAS_POR_EDICION`` letras."""
        tope = max(1, len(palabra) // LETRAS_POR_EDICION)
        suyos = _bigramas(palabra)
        salida = []
        indice = self._indice()
        for largo in range(len(palabra) - tope, len(palabra) + tope + 1):
            for otra, bigramas in indice.get(largo, ()):
                comunes = len(suyos & bigramas)
                if 2 * comunes < 0.3 * (len(suyos) + len(bigramas)):
                    continue
                if damerau_levenshtein(palabra, otra, ceiling=tope) <= tope:
                    salida.append(otra)
        return salida

    def _log_prior(self, palabra: str) -> float:
        if not self._total:
            self._total = sum(self.vocabulario.values()) or 1.0
        total = self._total
        if palabra in self.vocabulario:
            return math.log((1.0 - self.desconocidas) * self.vocabulario[palabra] / total)
        return math.log(self.desconocidas / max(1.0, len(self.vocabulario)))

    def corregir(self, palabra: str, libro: str | None = None) -> Propuesta:
        """La palabra real más probable para lo leído, con su probabilidad a posteriori."""
        leida = "".join(re.findall(r"[A-ZÑ]", str(palabra or "").upper()))
        if len(leida) < LETRAS_MINIMAS or leida in CONECTORES:
            return Propuesta(leida, leida, 1.0)
        canal = self.canales.get(libro or "", self.canal)
        puntos = {leida: self._log_prior(leida) + canal.log_p(leida, leida)}
        for otra in self.candidatas(leida):
            if otra not in puntos:
                puntos[otra] = self._log_prior(otra) + canal.log_p(leida, otra)
        tope = max(puntos.values())
        suma = sum(math.exp(valor - tope) for valor in puntos.values())
        mejor = max(sorted(puntos), key=lambda otra: puntos[otra])
        return Propuesta(leida, mejor, math.exp(puntos[mejor] - tope) / suma)

    def corregir_nombre(
        self, nombre: str | None, lecturas: Sequence[str | None], libro: str | None = None
    ) -> NombreCorregido | None:
        """El nombre con las palabras corregidas que otra lectura del mismo papel sostiene; ``None`` si nada cambia.

        Una palabra se cambia sólo si la propuesta supera el umbral **y** está,
        tal cual, entre las palabras de otra lectura: el modelo elige entre lo
        que los lectores vieron, nunca escribe lo que ninguno vio.
        """
        propias = palabras_del_nombre(nombre)
        if not propias:
            return None
        vistas = {palabra for lectura in lecturas for palabra in palabras_del_nombre(lectura)}
        salida, cambios, confianza = [], [], 1.0
        for palabra in propias:
            propuesta = self.corregir(palabra, libro)
            if propuesta.cambia and propuesta.confianza >= self.umbral and propuesta.palabra in vistas:
                salida.append(propuesta.palabra)
                cambios.append((palabra, propuesta.palabra))
                confianza = min(confianza, propuesta.confianza)
            else:
                salida.append(palabra)
        if not cambios:
            return None
        return NombreCorregido(" ".join(salida), confianza, tuple(cambios))

    def corregir_cedula(self, leida: str | None, candidatas: Sequence[str | None]) -> Propuesta | None:
        """La cédula más probable entre la leída y las candidatas válidas, por el canal de cifras.

        Válida es sólo cifras, con el largo de una cédula y a lo sumo una cifra
        de más o de menos que lo leído: una cédula de otro largo es otra persona.
        """
        propia = re.sub(r"\D", "", str(leida or ""))
        minimo, maximo = CIFRAS_DE_UNA_CEDULA
        if not propia:
            return None
        validas = {
            cifras
            for candidata in candidatas
            if (cifras := re.sub(r"\D", "", str(candidata or "")))
            and minimo <= len(cifras) <= maximo
            and abs(len(cifras) - len(propia)) <= 1
        }
        validas.add(propia)
        puntos = {c: self.cifras.log_p(propia, c) + (0.0 if c == propia else math.log(0.5)) for c in validas}
        tope = max(puntos.values())
        suma = sum(math.exp(valor - tope) for valor in puntos.values())
        mejor = max(sorted(puntos), key=lambda c: puntos[c])
        return Propuesta(propia, mejor, math.exp(puntos[mejor] - tope) / suma)

    # -- guardar -------------------------------------------------------------------

    def como_dict(self) -> dict:
        return {
            "canal": self.canal.como_dict(),
            "canales": {libro: canal.como_dict() for libro, canal in sorted(self.canales.items())},
            "cifras": self.cifras.como_dict(),
            "vocabulario": {p: round(v, DECIMALES) for p, v in sorted(self.vocabulario.items())},
            "desconocidas": round(self.desconocidas, DECIMALES),
            "umbral": self.umbral,
        }

    @classmethod
    def de_dict(cls, datos: Mapping) -> ModeloDeNombres:
        return cls(
            canal=Canal.de_dict(datos.get("canal") or {}),
            canales={str(k): Canal.de_dict(v) for k, v in (datos.get("canales") or {}).items()},
            cifras=Canal.de_dict(datos.get("cifras") or {"alfabeto": CIFRAS}),
            vocabulario={str(k): float(v) for k, v in (datos.get("vocabulario") or {}).items()},
            desconocidas=float(datos.get("desconocidas") or 0.05),
            umbral=float(datos.get("umbral") or UMBRAL_POR_OMISION),
        )


# -- de una verdad, sus pares de palabras ---------------------------------------------------------

#: Hasta qué parte de su largo pueden diferir dos palabras para ser la misma mal leída.
DIFERENCIA_DE_UNA_PALABRA = 0.5


def pares_de_palabras(leido: str | None, confirmado: str | None) -> list[tuple[str, str]]:
    """Cada palabra leída con la confirmada que le toca, en orden: («ORDOSGUITIA», «ORDOSGOITIA»).

    Alineamiento de palabras por programación dinámica: emparejar dos cuesta su
    distancia relativa, y saltarse una cuesta lo mismo que la peor pareja
    aceptable. Lo que difiere en más de ``DIFERENCIA_DE_UNA_PALABRA`` no es la
    misma palabra y no empareja: la basura de una lectura no enseña nada.
    """
    a, b = palabras_del_nombre(leido), palabras_del_nombre(confirmado)
    if not a or not b:
        return []

    def costo(x: str, y: str) -> float:
        return damerau_levenshtein(x, y) / max(len(x), len(y))

    salto = DIFERENCIA_DE_UNA_PALABRA
    filas, columnas = len(a), len(b)
    tabla = [[0.0] * (columnas + 1) for _ in range(filas + 1)]
    for i in range(1, filas + 1):
        tabla[i][0] = i * salto
    for j in range(1, columnas + 1):
        tabla[0][j] = j * salto
    for i in range(1, filas + 1):
        for j in range(1, columnas + 1):
            tabla[i][j] = min(
                tabla[i - 1][j - 1] + costo(a[i - 1], b[j - 1]), tabla[i - 1][j] + salto, tabla[i][j - 1] + salto
            )
    pares = []
    i, j = filas, columnas
    while i > 0 and j > 0:
        c = costo(a[i - 1], b[j - 1])
        if abs(tabla[i][j] - (tabla[i - 1][j - 1] + c)) < 1e-9:
            # El camino empareja estas dos; sólo cuenta si son la misma palabra mal leída.
            if c <= DIFERENCIA_DE_UNA_PALABRA:
                pares.append((a[i - 1], b[j - 1]))
            i, j = i - 1, j - 1
        elif abs(tabla[i][j] - (tabla[i - 1][j] + salto)) < 1e-9:
            i -= 1
        else:
            j -= 1
    pares.reverse()
    return pares
