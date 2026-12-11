"""El agente del estándar: antes de entregar, cada nombre cumple el estándar o se arregla o se dice por qué no.

El operador, 2026-12-07: «coloca un agente bajo un estándar para que estos
casos no se nos pasen de las manos», «necesito tener la seguridad de que todo
ya esté ok, bajo un margen de errores controlado» y «obliga a que antes de
entregarme los documentos el bot se asegure de que sí se cumple el estándar».

La regla -- qué cumple y qué no -- es ``domain/estandar_de_nombres.py``. Aquí
el agente que la aplica a una entrega entera, en tres pasos:

1. **Arregla lo que se puede arreglar con la verdad.** Un nombre con una
   forma que el estándar no tiene -- «ACTA DE GRADO - fecha» en un libro de
   posesiones, la persona sin título, «DOCTORA …» -- se reescribe con la forma
   verídica del libro (``al_estandar_del_libro``): el operador, 2026-12-07,
   «agregar un nombre nuevo que no exista en el estándar de calidad no
   debería ocurrir». Un nombre que no
   identifica al PDF -- genérico, prohibido o repetido en otro PDF de la misma
   entrega -- lleva sus parámetros (``con_identificador``) y, si con ellos
   todavía no se distingue, sus páginas en el PDF de origen, que siempre son
   verdad. Nunca se inventa un dato: lo que no se leyó no se pone.
2. **Mide.** Cuántos nombres cumplen el estándar después de arreglarlos, y por
   qué no los demás.
3. **Dice lo que queda.** Cada PDF que no cumple lleva su motivo, para la
   Revisión y para el informe; nada se entrega en silencio.

Lo que sólo se arregla volviendo al papel -- el alumno que no se ancló, el
título que no se leyó -- lo hace la habilidad antes de llamar al agente (para
las actas, ``acta_consejo``); el agente lo comprueba y, si sigue faltando, lo
dice.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from ..domain.acta_grado import lo_que_es_el_papel, tipo_del_libro
from ..domain.estandar_de_nombres import (
    ALUMNO_NO_CREIBLE,
    CONECTOR_AL_FINAL,
    MAS_DE_UNA_PERSONA,
    PERSONA_SOLA,
    REPETIDO,
    SE_REESCRIBEN,
    SIN_IDENTIFICADOR,
    CumplimientoDelLibro,
    al_estandar_del_libro,
    con_los_titulos_del_libro,
    cumplimiento_de_la_entrega,
    cumplimiento_del_libro,
    faltas_del_nombre,
    repetidos,
    sin_alumnos_no_creibles,
    titulos_del_libro,
)
from ..domain.nombre_con_identificador import (
    con_identificador,
    paginas_del_pdf,
    sin_conector_al_final,
    sin_paginas,
)
from ..domain.nombres import una_vez

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EntregaAsegurada:
    """Lo que deja el agente del estándar: los nombres arreglados, lo medido y lo que cambió."""

    nombres: tuple[str, ...]
    cumplimiento: CumplimientoDelLibro
    #: Lo que cambió el agente, «antes → después», en el orden de la entrega.
    cambios: tuple[tuple[str, str], ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, object]:
        return {
            **self.cumplimiento.as_dict(),
            "arreglados": [{"antes": antes, "despues": despues} for antes, despues in self.cambios],
        }


#: La fecha completa al final de un nombre: «… - 28-02-1946».
_FECHA_AL_FINAL = re.compile(r"^(?P<cabeza>.+) - (?P<fecha>\d{2}-\d{2}-\d{4})$")


def con_lo_del_papel(nombre: str, dato: str) -> str:
    """El nombre con un dato más de su papel: la fecha al final; lo demás, antes de la fecha (``QUIÉN - QUÉ - DETALLE - FECHA``)."""
    hallada = _FECHA_AL_FINAL.match(nombre)
    if hallada is None or re.fullmatch(r"\d{2}-\d{2}-\d{4}", dato):
        return f"{nombre} - {dato}"
    return f"{hallada.group('cabeza')} - {dato} - {hallada.group('fecha')}"


def _con_sus_paginas(nombre: str, paginas: tuple[int, int] | None) -> str:
    """El nombre con sus páginas al final si no las lleva: lo último que distingue a un PDF y siempre es verdad."""
    de_paginas = paginas_del_pdf(*paginas) if paginas else None
    if not de_paginas or de_paginas in nombre:
        return nombre
    return f"{nombre} - {de_paginas}"


def unicos_por_sus_paginas(
    nombres: Sequence[str], paginas: Sequence[tuple[int, int] | None], *, documento: str | None = None
) -> list[str]:
    """Los nombres de una entrega sin repetidos: al que se repite, sus páginas, que nunca se repiten y siempre son verdad.

    La pieza que cualquier habilidad llama antes de escribir, con el nombre que
    va al PDF y a su fila: dos PDF que se llaman igual -- la misma estudiante
    en dos historias, la misma resolución dos veces -- no tienen un
    identificador único (el estándar de nombres, 2026-12-07). Los demás no cambian.
    """
    arreglados = list(nombres)
    for orden in sorted(repetidos(dict(enumerate(arreglados)))):
        arreglados[orden] = _con_sus_paginas(arreglados[orden], paginas[orden])
    for antes, despues in zip(nombres, arreglados, strict=True):
        if antes != despues:
            logger.warning("%s: «%s» se repetía en la entrega; se escribe «%s»", documento or "documento", antes, despues)
    return arreglados


def asegurar_la_entrega(
    nombres: Sequence[str],
    *,
    paginas: Sequence[tuple[int, int] | None],
    de_grado: Sequence[bool],
    titulos: Sequence[str | None] = (),
    conocidas: Collection[str] = (),
    documento: str | None = None,
    anios: tuple[int, int] | None = None,
    del_papel: Sequence[Sequence[str]] = (),
) -> EntregaAsegurada:
    """Los nombres de los PDF de una entrega, cada uno con un identificador único, y lo que mide el estándar.

    ``nombres`` y ``paginas`` van en el orden de la entrega, sin el «NN_» ni la
    extensión; ``de_grado`` dice qué PDF son actas de grado o de examen, que
    llevan alumno y título; ``titulos``, los títulos que confieren las actas
    del libro, para reconocer un título cortado o con restos; ``anios``, los
    que dice cubrir el nombre del libro, para la fecha mal leída. ``documento``
    es el libro: su tipo (``tipo_del_libro``) dice qué forma cabe en él.
    ``del_papel``, por PDF, lo que su fila leyó en el papel -- el número, la
    fecha, la asignatura --: lo único que distingue un PDF de otro.

    Nunca sus páginas (el operador, 2026-12-11: «nada de PAGINAS en el
    nombre»; ``paginas`` queda para quien las mide, no para el nombre). Lo que
    el papel no distingue -- la misma hoja escaneada dos veces, el acta sin
    ningún dato legible -- queda como es y el estándar lo lleva a Revisión.
    """
    del_libro = titulos_del_libro(titulos)
    tipo = tipo_del_libro(documento)
    arreglados = [sin_paginas(nombre) for nombre in nombres]
    cambios: list[tuple[str, str]] = []
    for orden, nombre in enumerate(list(arreglados)):
        if de_grado[orden]:
            # El título con la cola de la frase o cortado se escribe como lo
            # dicen las demás actas del libro, antes de medir nada (2026-12-07).
            nombre = arreglados[orden] = con_los_titulos_del_libro(nombre, del_libro)
        faltas = faltas_del_nombre(
            nombre, de_grado=de_grado[orden], del_libro=del_libro, conocidas=conocidas, anios=anios, tipo=tipo
        )
        if any(falta.regla in SE_REESCRIBEN for falta in faltas):
            nombre = arreglados[orden] = al_estandar_del_libro(
                nombre,
                tipo=tipo,
                libro=documento,
                paginas=None,
                conocidas=conocidas,
                del_papel=del_papel[orden] if orden < len(del_papel) else (),
            )
            faltas = faltas_del_nombre(
                nombre, de_grado=de_grado[orden], del_libro=del_libro, conocidas=conocidas, anios=anios, tipo=tipo
            )
        cabeza, *resto = nombre.split(" - ")
        if any(falta.regla == MAS_DE_UNA_PERSONA for falta in faltas) and una_vez(cabeza) != cabeza:
            # La persona repetida se dice una vez; el alumno con su padre no se
            # parte a ojo: queda medido y va a Revisión (2026-12-09).
            nombre = arreglados[orden] = " - ".join([una_vez(cabeza), *resto])
            faltas = faltas_del_nombre(
                nombre, de_grado=de_grado[orden], del_libro=del_libro, conocidas=conocidas, anios=anios, tipo=tipo
            )
        if any(falta.regla in (CONECTOR_AL_FINAL, PERSONA_SOLA) for falta in faltas):
            # El nombre cortado en un conector pierde el conector; la persona
            # sola lleva lo que es su papel (el operador, 2026-12-09).
            if any(falta.regla == CONECTOR_AL_FINAL for falta in faltas):
                nombre = sin_conector_al_final(nombre)
            if any(falta.regla == PERSONA_SOLA for falta in faltas):
                nombre = f"{nombre} - {lo_que_es_el_papel(None, libro=documento)}"
            arreglados[orden] = nombre
            faltas = faltas_del_nombre(
                nombre, de_grado=de_grado[orden], del_libro=del_libro, conocidas=conocidas, anios=anios, tipo=tipo
            )
        if any(falta.regla == ALUMNO_NO_CREIBLE for falta in faltas):
            # Lo que está en el lugar del alumno y no es una persona no va en el
            # nombre (el operador, 2026-12-09): «… - DE VILLAMAR», «… - QUINTERO».
            nombre = arreglados[orden] = sin_alumnos_no_creibles(
                nombre,
                conocidas=conocidas,
                del_papel=del_papel[orden] if orden < len(del_papel) else (),
                paginas=None,
            )
            faltas = faltas_del_nombre(
                nombre, de_grado=de_grado[orden], del_libro=del_libro, conocidas=conocidas, anios=anios, tipo=tipo
            )
        if any(falta.regla in SIN_IDENTIFICADOR for falta in faltas):
            arreglados[orden] = sin_paginas(con_identificador(nombre))
    # Lo que todavía se repite -- la misma persona en dos actas, «ALFONSO …
    # - ACTA DE JURADO DE TESIS» en las hojas 83 y 185 de UPD3859680; el mismo
    # alumno examinado el mismo día de dos asignaturas, UPD3859689 hojas 223 y
    # 224 -- se distingue por lo que dice su papel, dato a dato y en su orden:
    # el número, la fecha, la asignatura (el operador, 2026-12-07 y 2026-12-11).
    # Nunca por sus páginas: lo que el papel no distingue va a Revisión.
    while True:
        cambiados = False
        for orden in sorted(repetidos(dict(enumerate(arreglados)))):
            suyos = del_papel[orden] if orden < len(del_papel) else ()
            propio = next((dato for dato in suyos if dato and dato not in arreglados[orden]), None)
            if propio:
                arreglados[orden] = con_lo_del_papel(arreglados[orden], propio)
                cambiados = True
        if not cambiados:
            break
    for antes, despues in zip(nombres, arreglados, strict=True):
        if antes != despues:
            cambios.append((antes, despues))
            logger.warning(
                "%s: el PDF se iba a llamar «%s», fuera del estándar; se escribe «%s»", documento or "documento", antes, despues
            )
    cumplimiento = cumplimiento_del_libro(
        arreglados, de_grado=list(de_grado), conocidas=conocidas, titulos=titulos, anios=anios, tipo=tipo
    )
    return EntregaAsegurada(tuple(arreglados), cumplimiento, tuple(cambios))


def motivos_del_nombre(
    nombre: str,
    *,
    de_grado: bool,
    titulos: Sequence[str | None] = (),
    conocidas: Collection[str] = (),
    repetido: bool = False,
    anios: tuple[int, int] | None = None,
    documento: str | None = None,
) -> list[str]:
    """Por qué un nombre no cumple el estándar, en palabras del operador; vacío si cumple."""
    motivos = [
        falta.motivo
        for falta in faltas_del_nombre(
            nombre,
            de_grado=de_grado,
            del_libro=titulos_del_libro(titulos),
            conocidas=conocidas,
            anios=anios,
            tipo=tipo_del_libro(documento),
        )
    ]
    if repetido:
        motivos.append(f"otro PDF se llama igual ({REPETIDO})")
    return motivos


def revisar_la_entrega(
    informe: dict,
    *,
    habilidad: str,
    de_la_universidad: bool,
    conocidas: Collection[str] = (),
    documento: str | None = None,
) -> CumplimientoDelLibro | None:
    """La puerta común: los PDF que entrega cualquier habilidad, medidos contra el estándar antes de entregar.

    Corre sobre ``informe["outputs"]``, después de que la habilidad escribió y
    antes de que el servicio entregue. No renombra: el nombre ya está en la
    fila del FUID y en el índice, y cambiarlo aquí los desharía. Lo que hace es
    que nada salga en silencio: ``estandar_de_la_entrega`` con lo medido, cada
    PDF que no cumple a la Revisión con su motivo y, si alguno falta, el aviso.
    Lo que se arregla, se arregla donde cada habilidad decide el nombre.
    ``None`` si el trabajo no entregó ningún PDF.
    """
    from ..domain.serie_del_legajo import rango_de_anios_del_nombre

    archivos = [str(a) for a in informe.get("outputs") or []]
    # Los años que dice cubrir el documento: la fecha que no cabe es una mala lectura.
    anios = rango_de_anios_del_nombre(documento) if documento else None
    cumplimiento = cumplimiento_de_la_entrega(
        archivos, de_la_universidad=de_la_universidad, conocidas=conocidas, anios=anios
    )
    if not cumplimiento.total:
        return None
    informe["estandar_de_la_entrega"] = {"habilidad": habilidad, **cumplimiento.as_dict()}
    if cumplimiento.faltas:
        cola = informe.setdefault("review_queue", [])
        cola.extend(
            {"page": 1, "reason": f"estándar de nombres, «{nombre}»: {'; '.join(motivos)}"}
            for nombre, motivos in cumplimiento.faltas.items()
        )
        informe.setdefault("notices", []).append(
            f"Estándar de nombres ({habilidad}): {cumplimiento.cumplen} de {cumplimiento.total} PDF lo cumplen "
            f"({cumplimiento.porcentaje} %); los demás van a Revisión con su motivo."
        )
        logger.warning(
            "estándar de nombres de %s: %s de %s PDF lo cumplen", habilidad, cumplimiento.cumplen, cumplimiento.total
        )
    return cumplimiento
