"""La certeza de cada dato: su valor, su probabilidad, su estado y el porqué (2026-12-02).

El operador: «que el bot sea asertivo… llegar a la asertividad por medio de un
porcentaje probabilístico», con un margen de error «muy pero muy pequeño».
Hasta hoy cada dato de un manuscrito -- el nombre del alumno, la fecha, el
número del acta, el examen, la cédula -- se decidía con un sí o un no en
quince sitios distintos, con pesos puestos a mano. Aquí se decide en uno:

1. Cada lectura que dijo algo del dato es una ``Evidencia``: quién la leyó,
   de qué **familia** es (``consenso_de_lectores.familia_de``), con qué cita
   del papel, y lo que la imagen apoya ese valor (el CTC).
2. Las evidencias que dicen lo mismo se juntan (los nombres, sin orden ni
   iniciales: ``dice_lo_mismo``; los números, sin ceros delante…). Dentro de
   una familia cuenta la mejor, nunca la suma.
3. La probabilidad sale de la fiabilidad de cada familia en ese dato
   (aprendida; de partida, la medida), de lo que dice la imagen y de la
   estructura del libro, que **restringe pero no dice**: el orden de las
   fechas o la serie de números suben o bajan la probabilidad, nunca cuentan
   como fuente.
4. El estado:

   * **CONFIRMADO** -- dos familias independientes coinciden, la imagen no lo
     contradice, nada de la estructura lo contradice, y la probabilidad de
     abajo (``calibracion.beta_inferior``) pasa el umbral del dato. Lo que
     dio el operador confirma siempre.
   * **SEGUNDA_MIRADA** -- no llega, pero está cerca: vale la pena mirar
     otra vez (el renglón ampliado, el juez).
   * **REVISION** -- lo demás: se nombra igual y va a la Revisión con su
     porcentaje y sus alternativas.
   * **SIN_DATO** -- nadie lo leyó.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from .calibracion import Platt, beta_inferior, logit
from .consenso_de_lectores import FAMILIA_HTR, FAMILIA_LOCAL, FAMILIA_OCR, FAMILIA_VISION
from .revision_de_nombres import dice_lo_mismo


class Campo(StrEnum):
    NOMBRE = "nombre"
    FECHA = "fecha"
    NUMERO = "numero"
    FOLIO = "folio"
    EXAMEN = "examen"
    CEDULA = "cedula"


class Estado(StrEnum):
    CONFIRMADO = "confirmado"
    SEGUNDA_MIRADA = "segunda mirada"
    REVISION = "revision"
    SIN_DATO = "sin dato"


#: La fiabilidad de partida de cada familia en cada dato, mientras no haya una
#: aprendida: la tasa de acierto medida en las 32 hojas de la carpeta 13
#: (número / fecha / nombres), con la del HTR de una sola lectura.
FIABILIDAD_DE_PARTIDA: dict[str, dict[str, float]] = {
    FAMILIA_OCR: {
        "nombre": 0.74,
        "fecha": 0.55,
        "numero": 0.91,
        "folio": 0.85,
        "examen": 0.75,
        "cedula": 0.85,
    },
    FAMILIA_VISION: {
        "nombre": 0.74,
        "fecha": 0.76,
        "numero": 0.95,
        "folio": 0.85,
        "examen": 0.85,
        "cedula": 0.80,
    },
    FAMILIA_HTR: {
        "nombre": 0.55,
        "fecha": 0.34,
        "numero": 0.55,
        "folio": 0.60,
        "examen": 0.55,
        "cedula": 0.60,
    },
    FAMILIA_LOCAL: {
        "nombre": 0.60,
        "fecha": 0.60,
        "numero": 0.70,
        "folio": 0.70,
        "examen": 0.60,
        "cedula": 0.70,
    },
}
#: La de una familia que no está en la tabla.
FIABILIDAD_DE_OTRA = 0.6
#: El umbral de partida de la probabilidad de abajo para confirmar.
UMBRAL_DE_PARTIDA = 0.85
#: Sin calibración aprendida, la probabilidad dicha vale como respaldada por
#: estos casos: dos familias que coinciden en un nombre no bastan sin la
#: imagen; con la imagen a favor, sí.
CASOS_DE_PARTIDA = 40
#: Desde qué probabilidad vale la pena una segunda mirada.
UMBRAL_DE_SEGUNDA_MIRADA = 0.5
#: Cuánto pesa lo que dice la imagen (el CTC) y la estructura, en log-odds.
PESO_DEL_CTC = 3.0
PESO_DE_LA_ESTRUCTURA = 1.5
#: La previa de «ninguno de estos»: algo que nadie leyó bien.
LOGIT_DE_NINGUNO = 0.0
#: Por debajo de esto, el CTC prefiere otra forma: contradice.
CTC_QUE_CONTRADICE = 0.3


@dataclass(frozen=True, slots=True)
class Evidencia:
    """Una lectura de un dato: qué dice, quién y de dónde."""

    campo: Campo
    valor: object
    lector: str
    #: La familia del lector; ``None`` (el conciliador) no vota.
    familia: str | None
    pagina: int | None = None
    renglon: int | None = None
    cita: str = ""
    #: La seguridad que el lector dice de sí mismo, si la dice: un rasgo, no una verdad.
    p_lector: float | None = None
    #: Lo que la imagen apoya este valor frente a sus rivales (CTC), de 0 a 1.
    ctc: float | None = None
    #: Lo que dice la estructura del libro: ``True`` casa, ``False`` contradice.
    estructura: bool | None = None
    #: Lo dio el operador (el padrón, la Revisión): manda.
    del_operador: bool = False
    #: La probabilidad del valor según el índice probabilístico de la hoja (el
    #: modelo de palabra aprendido): cuando la hay, manda sobre la tabla de
    #: fiabilidad de partida.
    p_indice: float | None = None


@dataclass(frozen=True, slots=True)
class DecisionDeCampo:
    campo: Campo
    valor: object
    p: float
    #: La probabilidad de abajo, con la que se decide.
    p_inferior: float
    estado: Estado
    fuentes: tuple[str, ...]
    alternativas: tuple[tuple[object, float], ...]
    cita: str
    renglon: int | None
    motivo: str
    #: Los sitios de la hoja del dato, cada uno con sus formas y los rasgos con
    #: que se pesaron: lo que vuelve como ejemplo para reentrenar el modelo de
    #: palabra cuando se sabe el valor bueno (2026-12-02).
    palabras: tuple[tuple[tuple[str, Mapping[str, float]], ...], ...] = ()

    def como_dict(self) -> dict:
        return {
            "valor": _texto(self.valor),
            "probabilidad": round(self.p, 4),
            "probabilidad_inferior": round(self.p_inferior, 4),
            "estado": str(self.estado),
            "fuentes": list(self.fuentes),
            "alternativas": [
                {"valor": _texto(v), "probabilidad": round(p, 4)}
                for v, p in self.alternativas
            ],
            "cita": self.cita,
            "renglon": self.renglon,
            "motivo": self.motivo,
            **(
                {
                    "palabras": [
                        [{"forma": forma, "rasgos": dict(rasgos)} for forma, rasgos in sitio] for sitio in self.palabras
                    ]
                }
                if self.palabras
                else {}
            ),
        }


@dataclass(frozen=True, slots=True)
class CalibracionDeCampos:
    """Lo aprendido para decidir: la fiabilidad de cada familia, el Platt y el umbral de cada dato."""

    fiabilidad: Mapping[str, Mapping[str, float]] = field(
        default_factory=lambda: FIABILIDAD_DE_PARTIDA
    )
    platt: Mapping[str, Platt] = field(default_factory=dict)
    umbral: Mapping[str, float] = field(default_factory=dict)
    #: Los datos en que el bot ya decide solo: su error medido sobre lo que
    #: confirmó el operador quedó, por su cota de Wilson, bajo el objetivo
    #: (``aprendizaje_automatico``, 2026-12-02). Fuera de aquí, sólo sombra.
    autonomos: tuple[str, ...] = ()

    def fiable(self, familia: str, campo: Campo) -> float:
        return (self.fiabilidad.get(familia) or {}).get(str(campo), FIABILIDAD_DE_OTRA)

    def umbral_de(self, campo: Campo) -> float:
        return self.umbral.get(str(campo), UMBRAL_DE_PARTIDA)

    def como_dict(self) -> dict:
        return {
            "fiabilidad": {f: dict(v) for f, v in self.fiabilidad.items()},
            "platt": {c: p.como_dict() for c, p in self.platt.items()},
            "umbral": dict(self.umbral),
            "autonomos": list(self.autonomos),
        }

    @classmethod
    def de_dict(cls, datos: object) -> CalibracionDeCampos:
        if not isinstance(datos, Mapping):
            return cls()
        return cls(
            fiabilidad={
                str(f): {str(c): float(v) for c, v in (t or {}).items()}
                for f, t in (datos.get("fiabilidad") or FIABILIDAD_DE_PARTIDA).items()
            },
            platt={
                str(c): Platt.de_dict(p) for c, p in (datos.get("platt") or {}).items()
            },
            umbral={str(c): float(v) for c, v in (datos.get("umbral") or {}).items()},
            autonomos=tuple(str(c) for c in datos.get("autonomos") or ()),
        )


def _texto(valor: object) -> str:
    if isinstance(valor, date):
        return valor.strftime("%d-%m-%Y")
    return "" if valor is None else str(valor)


def _letras(valor: object) -> str:
    plano = (
        unicodedata.normalize("NFD", str(valor))
        .encode("ascii", "ignore")
        .decode()
        .upper()
    )
    return re.sub(r"[^A-Z0-9]", "", plano)


def mismo_numero(a: object, b: object) -> bool:
    return str(a).strip().lstrip("0") == str(b).strip().lstrip("0")


def mismas_cifras(a: object, b: object) -> bool:
    return re.sub(r"\D", "", str(a)) == re.sub(r"\D", "", str(b)) != ""


_IGUALES: dict[Campo, Callable[[object, object], bool]] = {
    Campo.NOMBRE: lambda a, b: dice_lo_mismo(str(a), str(b)),
    Campo.FECHA: lambda a, b: _texto(a) == _texto(b),
    Campo.NUMERO: mismo_numero,
    Campo.FOLIO: mismo_numero,
    Campo.EXAMEN: lambda a, b: _letras(a) == _letras(b),
    Campo.CEDULA: mismas_cifras,
}


def mismo_valor(campo: Campo, a: object, b: object) -> bool:
    """Si dos lecturas del dato dicen lo mismo."""
    if a is None or b is None:
        return False
    return _IGUALES.get(campo, lambda x, y: _letras(x) == _letras(y))(a, b)


@dataclass
class _Grupo:
    valor: object
    evidencias: list[Evidencia]

    def familias(self) -> set[str]:
        return {e.familia for e in self.evidencias if e.familia}

    def ctc(self) -> float | None:
        medidas = [e.ctc for e in self.evidencias if e.ctc is not None]
        return max(medidas) if medidas else None

    def p_indice(self) -> float | None:
        medidas = [e.p_indice for e in self.evidencias if e.p_indice is not None]
        return max(medidas) if medidas else None

    def estructura(self) -> bool | None:
        dichas = [e.estructura for e in self.evidencias if e.estructura is not None]
        if not dichas:
            return None
        return all(dichas)


def _agrupar(campo: Campo, evidencias: Sequence[Evidencia]) -> list[_Grupo]:
    grupos: list[_Grupo] = []
    for evidencia in evidencias:
        for grupo in grupos:
            if mismo_valor(campo, grupo.valor, evidencia.valor):
                grupo.evidencias.append(evidencia)
                break
        else:
            grupos.append(_Grupo(valor=evidencia.valor, evidencias=[evidencia]))
    for grupo in grupos:
        # El valor que se escribe: el de la familia más fiable del grupo para ese dato
        # (en los nombres, el OCR, que conserva los apellidos raros).
        preferida = max(
            grupo.evidencias,
            key=lambda e: (
                e.del_operador,
                FIABILIDAD_DE_PARTIDA.get(e.familia or "", {}).get(str(campo), 0.0),
                e.p_lector or 0.0,
            ),
        )
        grupo.valor = preferida.valor
    return grupos


def _puntos(campo: Campo, grupo: _Grupo, calibracion: CalibracionDeCampos) -> float:
    """Los log-odds de un valor: la fiabilidad de cada familia que lo dijo, la imagen y la estructura."""
    p_indice = grupo.p_indice()
    if p_indice is not None:
        puntos = logit(p_indice)
    else:
        puntos = sum(logit(calibracion.fiable(familia, campo)) for familia in grupo.familias())
    ctc = grupo.ctc()
    if ctc is not None:
        puntos += PESO_DEL_CTC * (ctc - 0.5) * 2
    estructura = grupo.estructura()
    if estructura is not None:
        puntos += PESO_DE_LA_ESTRUCTURA if estructura else -PESO_DE_LA_ESTRUCTURA
    return puntos


def decidir_campo(
    campo: Campo,
    evidencias: Sequence[Evidencia],
    *,
    calibracion: CalibracionDeCampos | None = None,
) -> DecisionDeCampo:
    """El valor del dato, su probabilidad y su estado, con todas sus evidencias."""
    calibracion = calibracion or CalibracionDeCampos()
    con_valor = [e for e in evidencias if e.valor not in (None, "")]
    if not con_valor:
        return DecisionDeCampo(
            campo, None, 0.0, 0.0, Estado.SIN_DATO, (), (), "", None, "nadie lo leyó"
        )
    grupos = _agrupar(campo, con_valor)
    del_operador = [g for g in grupos if any(e.del_operador for e in g.evidencias)]
    if del_operador:
        grupo = del_operador[0]
        cita = next((e.cita for e in grupo.evidencias if e.cita), "")
        return DecisionDeCampo(
            campo,
            grupo.valor,
            1.0,
            1.0,
            Estado.CONFIRMADO,
            ("operador",),
            (),
            cita,
            None,
            "lo dio el operador",
        )
    puntos = [_puntos(campo, grupo, calibracion) for grupo in grupos]
    platt = calibracion.platt.get(str(campo))
    # Los valores se reparten la probabilidad entre sí y con «ninguno de estos».
    mayor = max([*puntos, LOGIT_DE_NINGUNO])
    exps = [math.exp(p - mayor) for p in puntos]
    total = sum(exps) + math.exp(LOGIT_DE_NINGUNO - mayor)
    repartidas = [e / total for e in exps]
    if platt is not None:
        repartidas = [platt.probabilidad(logit(p)) for p in repartidas]
    orden = sorted(range(len(grupos)), key=lambda k: -repartidas[k])
    ganador = grupos[orden[0]]
    p = repartidas[orden[0]]
    casos = platt.casos if platt is not None else 0
    p_inferior = min(p, beta_inferior(p, casos or CASOS_DE_PARTIDA))
    familias = tuple(sorted(ganador.familias()))
    ctc = ganador.ctc()
    estructura = ganador.estructura()
    cita = next((e.cita for e in ganador.evidencias if e.cita), "")
    renglon = next((e.renglon for e in ganador.evidencias if e.renglon is not None), None)
    alternativas = tuple((grupos[k].valor, repartidas[k]) for k in orden[1:])

    faltas: list[str] = []
    if len(familias) < 2:
        faltas.append(
            f"sólo lo leyó {familias[0] if familias else 'un lector sin familia'}"
        )
    if ctc is not None and ctc < CTC_QUE_CONTRADICE:
        faltas.append(f"la imagen apoya otra lectura (CTC {ctc:.0%})")
    if estructura is False:
        faltas.append("no casa con el orden o la serie del libro")
    if p_inferior < calibracion.umbral_de(campo):
        faltas.append(f"seguridad {p:.0%}, por debajo de lo exigido")
    if not faltas:
        estado, motivo = (
            Estado.CONFIRMADO,
            f"lo dicen {', '.join(familias)}"
            + (f"; la imagen lo apoya ({ctc:.0%})" if ctc is not None else ""),
        )
    elif (
        p >= UMBRAL_DE_SEGUNDA_MIRADA
        and estructura is not False
        and (ctc is None or ctc >= CTC_QUE_CONTRADICE)
    ):
        # Cerca y sin nada en contra: otra mirada puede confirmarlo.
        estado, motivo = Estado.SEGUNDA_MIRADA, "; ".join(faltas)
    else:
        estado, motivo = Estado.REVISION, "; ".join(faltas)
    return DecisionDeCampo(
        campo=campo,
        valor=ganador.valor,
        p=p,
        p_inferior=p_inferior,
        estado=estado,
        fuentes=familias,
        alternativas=alternativas,
        cita=cita,
        renglon=renglon,
        motivo=motivo,
    )
