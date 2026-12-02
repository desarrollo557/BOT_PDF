"""El índice probabilístico de una hoja: cada posición, sus lecturas posibles y la probabilidad de cada una (2026-12-02).

El operador: «implementa un sistema de probabilidad, por indexación
probabilística… que el bot pueda entender un manuscrito completo de pie a
cabeza». Es la idea de la indexación probabilística de los manuscritos
(PRHLT, Transkribus): en lugar de una transcripción única que se da por
buena, cada sitio de la hoja guarda **todas** sus lecturas posibles con su
probabilidad, y buscar una palabra es preguntar con qué probabilidad está.

De dónde salen las hipótesis: las lecturas de varias familias de lectores
(``consenso_de_lectores``: el OCR, la visión, el HTR…), alineadas palabra por
palabra; las alternativas que el propio lector propuso para una palabra
dudosa; y, en una segunda pasada, la verificación contra los píxeles (el CTC
del HTR, ``ctc.py``), que reparte la probabilidad entre las candidatas de un
sitio según lo que la imagen apoya.

Cómo se pesa: cada hipótesis tiene rasgos -- qué familias la leyeron y de
qué clase es la palabra (una cifra, un mes, un nombre, una palabra común),
la confianza propia del lector, la marca ``[?]``, si está en el léxico, lo
que dice el CTC -- y un modelo logístico (``modelos_base.RegresionLogistica``,
aprendido de la verdad; sin modelo, unos pesos de partida sacados de lo
medido en la carpeta 13) da la probabilidad de que esté bien. Dentro de una
familia cuenta la mejor lectura, nunca la suma. Una masa «ninguna» queda
para lo que nadie leyó: una sola lectura nunca da 100 %.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import StrEnum

from .consenso_de_lectores import Lectura, alinear, palabras_con_posicion, plano
from .marcas_de_duda import Duda, leer_marcas
from .modelos_base import RegresionLogistica, sigmoide


class Clase(StrEnum):
    """De qué clase es una palabra: cada lector se equivoca distinto en cada una (medido)."""

    CIFRA = "cifra"
    MES = "mes"
    NOMBRE = "nombre"
    COMUN = "comun"


MESES = frozenset(
    {
        "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO",
        "SEPTIEMBRE", "SETIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE",
    }
)  # fmt: skip

#: Los pesos de partida, mientras no haya un modelo aprendido. Salen de lo medido
#: en 32 hojas de la carpeta 13 (2026-11-30): el OCR acierta los apellidos raros
#: y rompe números y fechas; la visión acierta números, fechas y palabras
#: comunes y cambia nombres raros por comunes; el HTR lee letra por letra.
PESOS_DE_PARTIDA: dict[str, float] = {
    "familia:ocr-documentos:nombre": 1.6,
    "familia:ocr-documentos:cifra": 0.9,
    "familia:ocr-documentos:mes": 0.6,
    "familia:ocr-documentos:comun": 1.1,
    "familia:vision-chat:nombre": 1.0,
    "familia:vision-chat:cifra": 1.6,
    "familia:vision-chat:mes": 1.6,
    "familia:vision-chat:comun": 1.5,
    "familia:htr:nombre": 1.2,
    "familia:htr:cifra": 0.6,
    "familia:htr:mes": 0.8,
    "familia:htr:comun": 0.8,
    "unanime": 0.8,
    "confianza": 2.0,
    "marcada": -1.2,
    "lexico": 0.5,
    "alternativa": -0.7,
    "ctc": 3.0,
}
SESGO_DE_PARTIDA = -1.2
#: El peso de una familia que no está en la tabla.
PESO_DE_OTRA_FAMILIA = 0.8


@dataclass(frozen=True, slots=True)
class Hipotesis:
    """Una lectura posible de un sitio de la hoja."""

    forma: str
    p: float
    familias: tuple[str, ...]
    lectores: tuple[str, ...]
    #: Sólo la propuso un lector como alternativa de una palabra dudosa.
    alternativa: bool = False
    #: Lo que la imagen apoya esta forma frente a las otras del sitio (CTC), si se midió.
    ctc: float | None = None
    #: Los rasgos con que se pesó: con ellos vuelve como ejemplo para reentrenar
    #: el modelo de palabra cuando se sabe si estaba bien (2026-12-02).
    rasgos: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Posicion:
    """Un sitio de la hoja: una palabra o cifra de la lectura base, con todas sus lecturas."""

    orden: int
    renglon: int
    inicio: int
    fin: int
    clase: Clase
    hipotesis: tuple[Hipotesis, ...]
    p_ninguna: float

    @property
    def mejor(self) -> Hipotesis | None:
        return self.hipotesis[0] if self.hipotesis else None

    @property
    def probabilidad(self) -> float:
        return self.hipotesis[0].p if self.hipotesis else 0.0

    def p_de(self, palabra: str, parecido: float = 1.0) -> float:
        """La probabilidad de que en este sitio diga ``palabra`` (o algo con ese parecido)."""
        buscada = plano(palabra)
        total = 0.0
        for hipotesis in self.hipotesis:
            forma = plano(hipotesis.forma)
            if forma == buscada or (
                parecido < 1.0
                and SequenceMatcher(None, forma, buscada).ratio() >= parecido
            ):
                total += hipotesis.p
        return min(1.0, total)


@dataclass(frozen=True, slots=True)
class Ubicacion:
    """Dónde dice la hoja un dato: su probabilidad, las familias que lo leyeron y la cita del papel."""

    probabilidad: float
    familias: tuple[str, ...]
    renglon: int
    cita: str
    #: Los sitios de la hoja donde está cada palabra del dato, en su orden.
    sitios: tuple[Posicion, ...] = ()


@dataclass(frozen=True, slots=True)
class IndiceDeHoja:
    """El índice de una hoja: la lectura base y, por cada sitio, sus hipótesis."""

    base: str
    posiciones: tuple[Posicion, ...]
    familias: tuple[str, ...]

    def texto_mas_probable(self) -> str:
        """El texto de la base con cada palabra cambiada por la más probable: lo que leen los extractores."""
        partes: list[str] = []
        cursor = 0
        for posicion in self.posiciones:
            partes.append(self.base[cursor : posicion.inicio])
            partes.append(
                posicion.mejor.forma
                if posicion.mejor
                else self.base[posicion.inicio : posicion.fin]
            )
            cursor = posicion.fin
        partes.append(self.base[cursor:])
        return "".join(partes)

    def donde(
        self, palabra: str, *, parecido: float = 1.0
    ) -> list[tuple[Posicion, float]]:
        """Los sitios donde puede decir ``palabra``, de más a menos probable."""
        hallados = [
            (posicion, posicion.p_de(palabra, parecido)) for posicion in self.posiciones
        ]
        return sorted(((pos, p) for pos, p in hallados if p > 0), key=lambda par: -par[1])

    def relevancia(self, palabra: str, *, parecido: float = 1.0) -> float:
        """La probabilidad de que la palabra esté en la hoja: 1 − Π(1 − P de cada sitio)."""
        nada = 1.0
        for _, p in self.donde(palabra, parecido=parecido):
            nada *= 1.0 - p
        return 1.0 - nada

    def relevancia_de_frase(
        self, palabras: Sequence[str], *, parecido: float = 1.0
    ) -> float:
        """La mejor probabilidad de que la frase esté seguida en algún sitio de la hoja."""
        buscadas = [p for p in palabras if plano(p)]
        if not buscadas:
            return 0.0
        mejor = 0.0
        for i in range(len(self.posiciones) - len(buscadas) + 1):
            p = 1.0
            for k, palabra in enumerate(buscadas):
                p *= self.posiciones[i + k].p_de(palabra, parecido)
                if p <= mejor:
                    break
            mejor = max(mejor, p)
        return mejor

    def dudosas(self, umbral: float) -> tuple[Posicion, ...]:
        return tuple(
            posicion for posicion in self.posiciones if posicion.probabilidad < umbral
        )

    def ubicar(self, palabras: Sequence[str], *, parecido: float = 1.0) -> Ubicacion | None:
        """Dónde dice la hoja esas palabras, en cualquier orden, y con qué probabilidad.

        Para un dato -- «QUINTANA TEODORO» del papel «Teodoro Quintana» --: cada
        palabra en su sitio más probable; la probabilidad del dato es el producto
        y sus familias, las que leyeron todas sus palabras. Las iniciales no
        cuentan. ``None`` si alguna palabra no está en la hoja.
        """
        buscadas = [p for p in palabras if len(plano(p)) > 1 or plano(p).isdigit()]
        if not buscadas:
            return None
        p_total = 1.0
        familias: set[str] | None = None
        sitios: list[Posicion] = []
        for palabra in buscadas:
            hallados = self.donde(palabra, parecido=parecido)
            if not hallados:
                return None
            posicion, p = hallados[0]
            p_total *= p
            buscada = plano(palabra)
            suyas = {
                familia
                for h in posicion.hipotesis
                if plano(h.forma) == buscada
                or (parecido < 1.0 and SequenceMatcher(None, plano(h.forma), buscada).ratio() >= parecido)
                for familia in h.familias
            }
            familias = suyas if familias is None else familias & suyas
            sitios.append(posicion)
        primero = min(sitios, key=lambda pos: pos.orden)
        ultimo = max(sitios, key=lambda pos: pos.orden)
        renglon = self.base.splitlines()[primero.renglon] if self.base else ""
        return Ubicacion(
            probabilidad=p_total,
            familias=tuple(sorted(familias or ())),
            renglon=primero.renglon,
            cita=renglon.strip() if ultimo.renglon == primero.renglon else self.base[primero.inicio : ultimo.fin],
            sitios=tuple(sitios),
        )

    def como_dict(self) -> dict:
        return {
            "familias": list(self.familias),
            "posiciones": [
                {
                    "orden": pos.orden,
                    "renglon": pos.renglon,
                    "clase": str(pos.clase),
                    "p_ninguna": round(pos.p_ninguna, 4),
                    "hipotesis": [
                        {
                            "forma": h.forma,
                            "p": round(h.p, 4),
                            "familias": list(h.familias),
                        }
                        for h in pos.hipotesis
                    ],
                }
                for pos in self.posiciones
            ],
        }


@dataclass(frozen=True, slots=True)
class PesosDelIndice:
    """Con qué se pesa cada hipótesis: el modelo aprendido o los pesos de partida."""

    modelo: RegresionLogistica | None = None
    de_partida: Mapping[str, float] = field(
        default_factory=lambda: dict(PESOS_DE_PARTIDA)
    )
    sesgo_de_partida: float = SESGO_DE_PARTIDA

    def probabilidad(self, rasgos: Mapping[str, float]) -> float:
        if self.modelo is not None:
            return self.modelo.probabilidad(rasgos)
        valor = self.sesgo_de_partida
        for rasgo, x in rasgos.items():
            if rasgo.startswith("familia:"):
                valor += x * self.de_partida.get(rasgo, PESO_DE_OTRA_FAMILIA)
            elif rasgo.startswith("confianza:"):
                valor += x * self.de_partida.get("confianza", 0.0)
            else:
                valor += x * self.de_partida.get(rasgo, 0.0)
        return sigmoide(valor)


def clase_de(
    palabra: str,
    *,
    lexico: Mapping[str, float] | frozenset[str] = frozenset(),
    al_empezar: bool = False,
) -> Clase:
    """La clase de una palabra: cifra, mes, nombre (en el léxico, o con mayúscula sin abrir la frase) o común."""
    forma = plano(palabra)
    if forma.isdigit():
        return Clase.CIFRA
    if forma in MESES:
        return Clase.MES
    if forma in lexico or (palabra[:1].isupper() and not al_empezar and len(forma) > 2):
        return Clase.NOMBRE
    return Clase.COMUN


def rasgos(
    *,
    familias: Sequence[str],
    clase: Clase,
    familias_de_la_hoja: int,
    confianzas: Mapping[str, float] | None = None,
    marcada: bool = False,
    en_el_lexico: bool = False,
    alternativa: bool = False,
    ctc: float | None = None,
) -> dict[str, float]:
    """Los rasgos de una hipótesis: lo que el modelo logístico mira para dar su probabilidad."""
    salida: dict[str, float] = {
        f"familia:{familia}:{clase}": 1.0 for familia in sorted(set(familias))
    }
    if familias_de_la_hoja >= 2 and len(set(familias)) >= familias_de_la_hoja:
        salida["unanime"] = 1.0
    for familia, confianza in (confianzas or {}).items():
        salida[f"confianza:{familia}"] = confianza - 0.75
    if marcada:
        salida["marcada"] = 1.0
    if en_el_lexico:
        salida["lexico"] = 1.0
    if alternativa:
        salida["alternativa"] = 1.0
    if ctc is not None:
        salida["ctc"] = ctc - 0.5
    return salida


def _repartir(probabilidades: Sequence[float]) -> tuple[list[float], float]:
    """Las probabilidades de cada hipótesis, excluyentes entre sí, y la de «ninguna», por sus razones."""
    razones = [p / max(1e-9, 1.0 - p) for p in probabilidades]
    total = 1.0 + sum(razones)
    return [r / total for r in razones], 1.0 / total


def _limpia(lectura: Lectura) -> tuple[str, list[tuple[int, int]]]:
    """El texto sin las marcas y los tramos que el lector marcó dudosos."""
    marcado = leer_marcas(lectura.texto)
    return marcado.limpio, [
        (m.inicio, m.fin) for m in marcado.marcas if m.duda is Duda.PROBABLE
    ]


def indexar(
    lecturas: Sequence[Lectura],
    *,
    pesos: PesosDelIndice | None = None,
    lexico: Mapping[str, float] | frozenset[str] = frozenset(),
    alternativas: Sequence[tuple[str, str, Sequence[str]]] = (),
    ctc: Mapping[int, Mapping[str, float]] | None = None,
) -> IndiceDeHoja:
    """El índice de la hoja con esas lecturas; la primera pone los sitios y la estructura.

    ``alternativas``: (lector, palabra, [otras formas]) que un lector propuso
    para una palabra dudosa -- el lector de la hoja las da en su JSON --.
    ``ctc``: por orden de sitio, {forma plana: posterior CTC}, de la segunda
    pasada que verifica contra la imagen.
    """
    pesos = pesos or PesosDelIndice()
    con_texto = [lectura for lectura in lecturas if (lectura.texto or "").strip()]
    if not con_texto:
        return IndiceDeHoja(base="", posiciones=(), familias=())
    familias_de_la_hoja = len(
        {lectura.familia for lectura in con_texto if lectura.familia}
    )
    base_texto, base_marcas = _limpia(con_texto[0])
    de_la_base = palabras_con_posicion(base_texto)
    planos_base = [plano(p) for p, _, _ in de_la_base]
    otras = []
    for lectura in con_texto[1:]:
        texto, marcas = _limpia(lectura)
        suyas = palabras_con_posicion(texto)
        otras.append(
            (
                lectura,
                suyas,
                marcas,
                alinear(planos_base, [plano(p) for p, _, _ in suyas]),
            )
        )
    propuestas: dict[str, list[tuple[str, str]]] = {}
    for lector, palabra, formas in alternativas:
        for forma in formas:
            if plano(forma):
                propuestas.setdefault(plano(palabra), []).append((lector, forma))

    posiciones: list[Posicion] = []
    for i, (palabra, inicio, fin) in enumerate(de_la_base):
        renglon = base_texto.count("\n", 0, inicio)
        al_empezar = inicio == 0 or base_texto[:inicio].rstrip()[-1:] in (
            "",
            ".",
            "\n",
            ":",
        )
        clase = clase_de(palabra, lexico=lexico, al_empezar=al_empezar)
        # forma plana -> [forma escrita, {familia: mejor confianza o None}, {lectores}, marcada, sólo alternativa]
        votos: dict[str, list] = {}

        def sumar(
            forma: str,
            lectura: Lectura,
            confianza: float | None,
            marcada: bool,
            alternativa: bool,
            votos: dict[str, list] = votos,
        ) -> None:
            voto = votos.setdefault(plano(forma), [forma, {}, set(), False, True])
            familia = lectura.familia or lectura.lector
            previa = voto[1].get(familia)
            if confianza is not None and (previa is None or confianza > previa):
                voto[1][familia] = confianza
            else:
                voto[1].setdefault(familia, previa)
            voto[2].add(lectura.lector)
            voto[3] = voto[3] or marcada
            voto[4] = voto[4] and alternativa

        def dentro(tramos: list[tuple[int, int]], a: int, b: int) -> bool:
            return any(x <= a and b <= y for x, y in tramos)

        base = con_texto[0]
        sumar(
            palabra,
            base,
            base.confianzas[i] if i < len(base.confianzas) else None,
            dentro(base_marcas, inicio, fin),
            False,
        )
        for lectura, suyas, marcas, pares in otras:
            j = pares.get(i)
            if j is not None:
                forma, a, b = suyas[j]
                confianza = lectura.confianzas[j] if j < len(lectura.confianzas) else None
                sumar(forma, lectura, confianza, dentro(marcas, a, b), False)
        for forma_leida in list(votos):
            for lector, forma in propuestas.get(forma_leida, ()):
                quien = next(
                    (lect for lect in con_texto if lect.lector == lector),
                    Lectura(lector=lector, familia=lector, texto=""),
                )
                if plano(forma) not in votos:
                    sumar(forma, quien, None, False, True)

        del_ctc = (ctc or {}).get(i, {})
        crudas = []
        rasgos_de: dict[str, dict[str, float]] = {}
        for forma_plana, (
            forma,
            confianzas,
            lectores,
            marcada,
            alternativa,
        ) in votos.items():
            familias = tuple(sorted(confianzas))
            suyos = rasgos(
                familias=familias,
                clase=clase,
                familias_de_la_hoja=familias_de_la_hoja,
                confianzas={f: c for f, c in confianzas.items() if c is not None},
                marcada=marcada,
                en_el_lexico=forma_plana in lexico,
                alternativa=alternativa,
                ctc=del_ctc.get(forma_plana),
            )
            rasgos_de[forma] = suyos
            p = pesos.probabilidad(suyos)
            crudas.append(
                (
                    forma,
                    p,
                    familias,
                    tuple(sorted(lectores)),
                    alternativa,
                    del_ctc.get(forma_plana),
                )
            )
        repartidas, ninguna = _repartir([c[1] for c in crudas])
        hipotesis = sorted(
            (
                Hipotesis(
                    forma=f, p=p, familias=fam, lectores=lec, alternativa=alt, ctc=c, rasgos=rasgos_de.get(f, {})
                )
                for (f, _, fam, lec, alt, c), p in zip(crudas, repartidas, strict=True)
            ),
            key=lambda h: (-h.p, h.alternativa),
        )
        posiciones.append(
            Posicion(
                orden=i,
                renglon=renglon,
                inicio=inicio,
                fin=fin,
                clase=clase,
                hipotesis=tuple(hipotesis),
                p_ninguna=ninguna,
            )
        )
    familias = tuple(sorted({lectura.familia or lectura.lector for lectura in con_texto}))
    return IndiceDeHoja(base=base_texto, posiciones=tuple(posiciones), familias=familias)


def lexico_de(formas: Sequence[str] | Mapping[str, float]) -> dict[str, float]:
    """Un léxico {forma plana: log P}: de una lista (todas iguales) o de un conteo."""
    if isinstance(formas, Mapping):
        total = sum(max(0.0, float(v)) for v in formas.values()) or 1.0
        return {
            plano(f): math.log(max(1e-9, float(v)) / total)
            for f, v in formas.items()
            if plano(f)
        }
    lista = [plano(f) for f in formas if plano(f)]
    return {forma: -math.log(len(lista)) for forma in lista} if lista else {}
