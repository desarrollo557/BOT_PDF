"""La pantalla «Aprendizaje»: qué sabe cada modelo, qué versión manda y qué cambió en la última corrida (2026-11-28).

* ``GET /api/aprendizaje``: por modelo, la versión activa con su fecha y su
  métrica al adoptarla, la última versión entrenada con su métrica antes y
  después (contra la activa y contra la regla de hoy), los datos con que
  aprendió -- de oro y débiles -- y su historial de adopciones, rechazos y
  retrocesos; además, el último entrenamiento, si hay uno en curso, cuántas
  muestras se guardan y las reglas de adopción.
* ``POST /api/aprendizaje/cancelar``: para el entrenamiento en curso.

Lo que se dice al operador va tal cual: con pocas etiquetas de oro casi nada se
adopta, y el margen mejora a medida que hay datos.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from ...application.aprendizaje_automatico import ESPECIFICACIONES
from ...domain.modelos_adopcion import (
    CAIDA_PARA_RETROCEDER,
    MARGEN_DE_ADOPCION,
    MINIMO_DE_CASOS,
    MINIMO_EN_VIVO,
)
from .. import aprendizaje
from ..contexto import Ctx

router = APIRouter()

#: Cuántos sucesos del historial se enseñan de cada modelo.
SUCESOS_POR_MODELO = 15

AVISO = (
    "Los modelos aprenden solos al cerrar cada corrida, sólo con lo que ya hay en este equipo y sin IA de pago. "
    "Hay pocas etiquetas de oro -- lo que usted confirma o corrige en la Revisión --: casi todo sale de etiquetas "
    "débiles (el consenso, la IA que confirmó otra lectura, lo que la auditoría dio por bueno, el padrón), que pesan "
    "menos, y cada modelo se mide sobre lo confirmado. Un modelo sólo reemplaza al anterior si acierta más con "
    "margen, y si después empeora vuelve solo al anterior. El margen mejora a medida que hay datos."
)


def _version_breve(contenido: dict | None) -> dict | None:
    if not contenido:
        return None
    return {
        "version": contenido.get("version"),
        "creado": contenido.get("creado"),
        "corrida": contenido.get("corrida"),
        "metricas": contenido.get("metricas") or {},
        "datos": contenido.get("datos") or {},
        "veredicto": contenido.get("veredicto"),
    }


def _estado(ctx) -> dict:
    almacen = getattr(ctx, "modelos", None)
    muestras = getattr(ctx, "muestras", None)
    modelos = []
    for especificacion in ESPECIFICACIONES:
        activo = almacen.activo(especificacion.nombre) if almacen is not None else None
        versiones = almacen.versiones(especificacion.nombre) if almacen is not None else []
        ultima = almacen.version(especificacion.nombre, versiones[-1]) if almacen is not None and versiones else None
        modelos.append(
            {
                "nombre": especificacion.nombre,
                "titulo": especificacion.titulo,
                "metrica": especificacion.metrica,
                "activo": (
                    {**_version_breve(activo), "desde": (activo.get("activo") or {}).get("desde"),
                     "metrica_al_adoptar": (activo.get("activo") or {}).get("metrica")}
                    if activo
                    else None
                ),
                "ultima": _version_breve(ultima),
                "historial": almacen.historial(especificacion.nombre, SUCESOS_POR_MODELO) if almacen is not None else [],
            }
        )
    entrenamientos = almacen.entrenamientos(1) if almacen is not None else []
    return {
        "aviso": AVISO,
        "modelos": modelos,
        "ultimo_entrenamiento": entrenamientos[-1] if entrenamientos else None,
        "en_curso": aprendizaje.en_curso(),
        "muestras": muestras.cuantas() if muestras is not None else {},
        "reglas": {
            "margen_de_adopcion": MARGEN_DE_ADOPCION,
            "minimo_de_casos": MINIMO_DE_CASOS,
            "caida_para_retroceder": CAIDA_PARA_RETROCEDER,
            "minimo_en_vivo": MINIMO_EN_VIVO,
        },
        "al_cerrar": bool(getattr(ctx.settings, "aprender_al_cerrar", True)),
    }


@router.get("/api/aprendizaje")
async def estado_del_aprendizaje(ctx: Ctx) -> dict[str, object]:
    # Lee archivos y un SQLite: en un hilo, para no frenar la pantalla.
    return await asyncio.to_thread(_estado, ctx)


@router.post("/api/aprendizaje/cancelar")
async def cancelar_el_aprendizaje() -> dict[str, object]:
    return {"cancelado": aprendizaje.cancelar()}
