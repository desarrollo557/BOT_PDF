"""Quién manda entre dos versiones de un modelo: el campeón y el retador, con margen, mínimo y retroceso.

El operador, 2026-11-28, eligió que un modelo nuevo se adopte **solo, si
mejora**: «se mide contra lo confirmado, reemplaza al anterior solo si acierta
más con margen, y si empeora vuelve solo a la versión anterior». Aquí están esas
tres reglas, sin E/S: lo que se mide lo trae quien entrena.

* **Adoptar** (``decidir_la_adopcion``): el retador reemplaza al campeón si su
  métrica principal, medida sobre **la misma prueba**, lo supera por
  ``MARGEN_DE_ADOPCION`` y con ``MINIMO_DE_CASOS`` casos de prueba por lo
  menos. Sin campeón, tiene que superar por el mismo margen a la **línea base**,
  que es lo que hace hoy el código sin modelo: un modelo que no gana a la regla
  no tiene nada que hacer en el proceso.
* **Retroceder** (``decidir_el_retroceso``): en la corrida siguiente se mide el
  campeón sobre lo que llegó después de adoptarlo -- su métrica en vivo --; si
  cae ``CAIDA_PARA_RETROCEDER`` por debajo de lo que midió al entrar, con
  ``MINIMO_EN_VIVO`` casos, se vuelve a la versión anterior (o a ninguna: la
  regla).

Con pocas etiquetas de oro -- 22 verdades del operador el día que se escribió
esto -- casi ningún modelo llega al mínimo y casi nada se adopta. Es lo
esperado: el margen mejora a medida que hay datos, y adoptar con diez casos
sería adoptar por suerte.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Cuánto tiene que mejorar el retador la métrica principal: un punto (0,01).
MARGEN_DE_ADOPCION = 0.01
#: Con cuántos casos de prueba como mínimo se puede adoptar. Con menos, un
#: punto de diferencia es un caso o dos: suerte, no mejora.
MINIMO_DE_CASOS = 30
#: Cuánto puede caer en vivo la métrica del campeón antes de retroceder: dos
#: puntos, el doble del margen con que entró, para no ir y volver por ruido.
CAIDA_PARA_RETROCEDER = 0.02
#: Con cuántos casos nuevos como mínimo se mide la caída en vivo.
MINIMO_EN_VIVO = 30


@dataclass(frozen=True, slots=True)
class Medida:
    """La métrica principal de un modelo sobre una prueba, con cuántos casos."""

    metrica: float
    casos: int


@dataclass(frozen=True, slots=True)
class Veredicto:
    """Lo que se decidió, y por qué, en palabras del operador."""

    si: bool
    motivo: str


def _pct(valor: float) -> str:
    return f"{valor * 100:.1f} %".replace(".", ",")


def decidir_la_adopcion(retador: Medida, campeon: Medida | None, linea_base: Medida | None) -> Veredicto:
    """Si el retador reemplaza al campeón (o, sin campeón, entra por encima de la regla)."""
    if retador.casos < MINIMO_DE_CASOS:
        return Veredicto(
            False,
            f"sólo {retador.casos} caso(s) de prueba confirmados; hacen falta {MINIMO_DE_CASOS} para adoptar",
        )
    if campeon is not None:
        referencia, contra = campeon.metrica, "la versión activa"
    elif linea_base is not None:
        referencia, contra = linea_base.metrica, "la regla de hoy (sin modelo)"
    else:
        return Veredicto(False, "no hay con qué compararlo")
    if retador.metrica >= referencia + MARGEN_DE_ADOPCION - 1e-12:
        return Veredicto(
            True,
            f"acierta {_pct(retador.metrica)} contra {_pct(referencia)} de {contra} en {retador.casos} casos",
        )
    return Veredicto(
        False,
        f"acierta {_pct(retador.metrica)} contra {_pct(referencia)} de {contra}: "
        f"no mejora {_pct(MARGEN_DE_ADOPCION)} o más",
    )


def decidir_el_retroceso(en_vivo: Medida, al_adoptar: float) -> Veredicto:
    """Si el campeón cayó en vivo lo bastante como para volver a la versión anterior."""
    if en_vivo.casos < MINIMO_EN_VIVO:
        return Veredicto(
            False, f"sólo {en_vivo.casos} caso(s) nuevos; hacen falta {MINIMO_EN_VIVO} para medirlo en vivo"
        )
    if en_vivo.metrica < al_adoptar - CAIDA_PARA_RETROCEDER:
        return Veredicto(
            True,
            f"en vivo acierta {_pct(en_vivo.metrica)} y al adoptarlo acertaba {_pct(al_adoptar)} "
            f"({en_vivo.casos} casos nuevos)",
        )
    return Veredicto(
        False, f"en vivo acierta {_pct(en_vivo.metrica)}; al adoptarlo, {_pct(al_adoptar)}: se queda"
    )
