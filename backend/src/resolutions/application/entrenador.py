"""El entrenador: al cerrar cada corrida, cada modelo aprende, se mide y se adopta solo si mejora (2026-11-28).

El operador eligió que el bot aprenda **al terminar cada corrida**, con
**modelos locales** y adopción **automática si mejora**. El entrenador:

1. **Mide en vivo al campeón** sobre lo que llegó después de adoptarlo; si cayó
   (``decidir_el_retroceso``), vuelve solo a la versión anterior.
2. **Arma los datos** de cada modelo, partidos por libro
   (``application/aprendizaje_automatico.py``).
3. **Entrena al retador** con la práctica y **lo mide** sobre la prueba, junto
   al campeón -- sobre la misma prueba -- y la línea base (la regla de hoy).
4. **Lo adopta** sólo si gana con margen y con el mínimo de casos
   (``decidir_la_adopcion``). Todo queda en el historial.

**Nunca frena ni tumba una corrida:**

* corre en un hilo aparte, de fondo, cuando la corrida ya cerró;
* cada modelo tiene su **tiempo tope** (``SEGUNDOS_POR_MODELO``) y un **tope de
  memoria**, que son los topes de casos y de rasgos de cada modelo: lo que pasa
  del tope no se carga;
* lo que falla se registra en el log y en el historial, y se sigue con el
  siguiente modelo;
* **se puede cancelar**: el plazo se comprueba dentro de cada bucle largo, y
  cada pocas vueltas suelta el intérprete para que el servicio siga atendiendo.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from ..domain.modelos_adopcion import Medida, decidir_el_retroceso, decidir_la_adopcion
from .aprendizaje_automatico import ESPECIFICACIONES, Especificacion, FuentesParaAprender

logger = logging.getLogger(__name__)

#: El tiempo tope de cada modelo, en segundos.
SEGUNDOS_POR_MODELO = 300.0

ADOPTADO = "adoptado"
RECHAZADO = "rechazado"
RETROCEDIDO = "retrocedido"
FALLO = "fallo"
CORTADO = "cortado"
SIN_DATOS = "sin datos"


class EntrenamientoCortado(Exception):
    """Se acabó el tiempo del modelo o se canceló el entrenamiento."""


class AlmacenDeModelos(Protocol):
    """Dónde viven las versiones de cada modelo, cuál está activa y lo que pasó (``adapters/almacen_de_modelos.py``)."""

    def guardar_version(self, nombre: str, contenido: dict) -> int: ...

    def activo(self, nombre: str) -> dict | None: ...

    def version(self, nombre: str, version: int) -> dict | None: ...

    def activar(self, nombre: str, version: int, meta: dict) -> None: ...

    def retroceder(self, nombre: str) -> int | None: ...

    def anotar(self, evento: dict) -> None: ...

    def anotar_entrenamiento(self, resumen: dict) -> None: ...


@dataclass
class Plazo:
    """El tiempo de un modelo y la orden de cancelar: ``comprobar`` lanza si se acabó cualquiera de los dos."""

    segundos: float
    cancelar: threading.Event = field(default_factory=threading.Event)
    reloj: Callable[[], float] = time.monotonic
    _hasta: float = 0.0
    _vueltas: int = 0

    def empezar(self) -> Plazo:
        self._hasta = self.reloj() + self.segundos
        return self

    def comprobar(self) -> None:
        if self.cancelar.is_set():
            raise EntrenamientoCortado("se canceló el entrenamiento")
        if self.reloj() > self._hasta:
            raise EntrenamientoCortado(f"pasó su tiempo tope de {self.segundos:.0f} s")
        self._vueltas += 1
        if self._vueltas % 20 == 0:
            # Suelta el intérprete: el servicio sigue atendiendo mientras se entrena.
            time.sleep(0)


def _ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _medida(medicion) -> Medida:
    return Medida(float(medicion.metrica), int(medicion.casos))


@dataclass
class Entrenador:
    almacen: AlmacenDeModelos
    fuentes: FuentesParaAprender
    especificaciones: Sequence[Especificacion] = ESPECIFICACIONES
    segundos_por_modelo: float = SEGUNDOS_POR_MODELO
    reloj: Callable[[], float] = time.monotonic

    def entrenar_todo(self, corrida: str | None = None, cancelar: threading.Event | None = None) -> dict:
        """Entrena los modelos uno tras otro. Nunca lanza: devuelve el resumen y lo deja en el almacén."""
        cancelar = cancelar or threading.Event()
        resumen: dict = {"corrida": corrida, "inicio": _ahora(), "modelos": {}}
        for especificacion in self.especificaciones:
            if cancelar.is_set():
                resumen["modelos"][especificacion.nombre] = {"estado": CORTADO, "motivo": "se canceló el entrenamiento"}
                continue
            inicio = self.reloj()
            try:
                plazo = Plazo(self.segundos_por_modelo, cancelar, self.reloj).empezar()
                resultado = self._uno(especificacion, plazo, corrida)
            except EntrenamientoCortado as corte:
                logger.warning("el entrenamiento del modelo %s se cortó: %s", especificacion.nombre, corte)
                resultado = {"estado": CORTADO, "motivo": str(corte)}
                self._anotar(especificacion.nombre, CORTADO, corrida, motivo=str(corte))
            except Exception as error:  # noqa: BLE001 - un modelo que falla no tumba a los demás ni a la corrida
                logger.exception("el entrenamiento del modelo %s falló", especificacion.nombre)
                resultado = {"estado": FALLO, "motivo": f"{type(error).__name__}: {error}"[:300]}
                self._anotar(especificacion.nombre, FALLO, corrida, motivo=resultado["motivo"])
            resultado["segundos"] = round(self.reloj() - inicio, 2)
            resumen["modelos"][especificacion.nombre] = resultado
        resumen["fin"] = _ahora()
        try:
            self.almacen.anotar_entrenamiento(resumen)
        except Exception:  # noqa: BLE001 - el resumen es un extra
            logger.warning("no se pudo guardar el resumen del entrenamiento", exc_info=True)
        return resumen

    def _anotar(self, nombre: str, evento: str, corrida: str | None, **datos) -> None:
        try:
            self.almacen.anotar({"fecha": _ahora(), "modelo": nombre, "evento": evento, "corrida": corrida, **datos})
        except Exception:  # noqa: BLE001 - el historial no tumba el entrenamiento
            logger.warning("no se pudo anotar en el historial del modelo %s", nombre, exc_info=True)

    def _cargar(self, especificacion: Especificacion, contenido: Mapping | None):
        if not contenido:
            return None
        return especificacion.de_dict(contenido.get("parametros") or {})

    def _uno(self, especificacion: Especificacion, plazo: Plazo, corrida: str | None) -> dict:
        nombre = especificacion.nombre
        datos = especificacion.armar(self.fuentes, plazo.comprobar)
        resultado: dict = {
            "estado": SIN_DATOS,
            "datos": {"oro": datos.oro, "debiles": datos.debiles, "practica": len(datos.practica), "prueba": len(datos.prueba), **dict(datos.resumen)},
        }
        activo = self.almacen.activo(nombre)
        campeon = self._cargar(especificacion, activo)

        # 1. El campeón, medido en vivo con lo que llegó después de adoptarlo.
        if campeon is not None and activo:
            desde = str((activo.get("activo") or {}).get("desde") or "")
            nuevos = [caso for caso in datos.prueba if especificacion.fecha_de(caso) > desde]
            en_vivo = especificacion.medir(campeon, nuevos)
            al_adoptar = float((activo.get("activo") or {}).get("metrica") or 0.0)
            veredicto = decidir_el_retroceso(_medida(en_vivo), al_adoptar)
            resultado["en_vivo"] = {"metrica": en_vivo.metrica, "casos": en_vivo.casos, "motivo": veredicto.motivo}
            if veredicto.si:
                anterior = self.almacen.retroceder(nombre)
                self._anotar(
                    nombre, RETROCEDIDO, corrida, version=activo.get("version"), a=anterior,
                    metrica=en_vivo.metrica, referencia=al_adoptar, motivo=veredicto.motivo,
                )
                resultado["retroceso"] = {"de": activo.get("version"), "a": anterior, "motivo": veredicto.motivo}
                activo = self.almacen.activo(nombre)
                campeon = self._cargar(especificacion, activo)

        if not datos.practica or not datos.prueba:
            resultado["motivo"] = "todavía no hay datos para entrenar y medir"
            self._anotar(nombre, SIN_DATOS, corrida, motivo=resultado["motivo"], datos=resultado["datos"])
            return resultado

        # 2. El retador.
        plazo.comprobar()
        retador = especificacion.entrenar(datos.practica, plazo.comprobar)
        plazo.comprobar()
        medicion = especificacion.medir(retador, datos.prueba)
        base = especificacion.medir(None, datos.prueba)
        del_campeon = especificacion.medir(campeon, datos.prueba) if campeon is not None else None
        aparte = dict(especificacion.medir_aparte(datos.practica, datos.prueba, plazo.comprobar)) if especificacion.medir_aparte else {}

        # 3. ¿Lo adopta?
        veredicto = decidir_la_adopcion(_medida(medicion), _medida(del_campeon) if del_campeon else None, _medida(base))
        metricas = {
            "metrica": medicion.metrica,
            "casos": medicion.casos,
            "detalle": dict(medicion.detalle),
            "linea_base": base.metrica,
            "detalle_de_la_linea_base": dict(base.detalle),
            "activo_antes": del_campeon.metrica if del_campeon else None,
            **({"aparte": aparte} if aparte else {}),
        }
        version = self.almacen.guardar_version(
            nombre,
            {
                "modelo": nombre,
                "creado": _ahora(),
                "corrida": corrida,
                "parametros": especificacion.como_dict(retador),
                "metricas": metricas,
                "datos": resultado["datos"],
                "veredicto": veredicto.motivo,
            },
        )
        evento = ADOPTADO if veredicto.si else RECHAZADO
        if veredicto.si:
            self.almacen.activar(
                nombre,
                version,
                {"desde": _ahora(), "metrica": medicion.metrica, "casos": medicion.casos,
                 "anterior": (activo or {}).get("version")},
            )
        self._anotar(
            nombre, evento, corrida, version=version, metrica=medicion.metrica, casos=medicion.casos,
            linea_base=base.metrica, activo_antes=metricas["activo_antes"], motivo=veredicto.motivo,
        )
        resultado.update({"estado": evento, "version": version, "motivo": veredicto.motivo, "metricas": metricas})
        return resultado


@dataclass
class Lanzamiento:
    """Un entrenamiento de fondo: su hilo, su orden de cancelar y, al acabar, su resumen."""

    corrida: str | None
    hilo: threading.Thread
    cancelar: threading.Event
    inicio: str = field(default_factory=_ahora)
    resumen: dict | None = None

    @property
    def en_curso(self) -> bool:
        return self.hilo.is_alive()


def lanzar_en_segundo_plano(entrenador: Entrenador, corrida: str | None = None) -> Lanzamiento:
    """Entrena en un hilo de fondo que no retiene el cierre del servicio; nunca lanza."""
    cancelar = threading.Event()
    lanzamiento: Lanzamiento

    def correr() -> None:
        try:
            lanzamiento.resumen = entrenador.entrenar_todo(corrida, cancelar)
        except Exception:  # noqa: BLE001 - nunca tumba nada
            logger.exception("el entrenamiento de fondo falló")

    hilo = threading.Thread(target=correr, name="entrenamiento-de-modelos", daemon=True)
    lanzamiento = Lanzamiento(corrida=corrida, hilo=hilo, cancelar=cancelar)
    hilo.start()
    return lanzamiento
