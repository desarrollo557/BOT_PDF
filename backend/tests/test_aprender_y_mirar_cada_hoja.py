"""Lo que el bot corrige se aprende solo, cada hoja se mira con todas sus lecturas y el margen va sobre cada PDF (2026-12-11).

El operador: «que aprenda la corrección que hizo y de qué manera la hizo»,
«debes analizar muy bien cada hoja» y «el estándar de calidad y las reglas del
margen de error, sobre cada PDF procesado». Nombres inventados.
"""

from __future__ import annotations

from resolutions.adapters.memoria_de_lecturas import MemoriaDeLecturas
from resolutions.application.process_document import el_de_su_encabezado
from resolutions.domain.aprendizaje import (
    REGLA_DEL_BOT,
    Verdad,
    verdades_de_lo_confirmado,
)
from resolutions.domain.estandar_de_nombres import (
    PALABRA_QUE_NO_EXISTE,
    SIN_NUMERO_LEGIBLE,
    faltas_del_margen,
)
from resolutions.domain.puntas_del_documento import (
    abre_una_resolucion,
    cierra_su_documento,
    tramos_por_las_puntas,
)
from resolutions.domain.resolution_code import ResolutionCode
from resolutions.domain.revision_de_nombres import con_los_apellidos_reparados

VOCABULARIO = frozenset({"PEDRO", "GONZALEZ", "RODRIGUEZ", "TORRES", "CORTES"})


def test_el_apellido_deformado_en_su_z_final_se_repara():
    assert con_los_apellidos_reparados("PEDRO GONZALES", VOCABULARIO)[0] == "PEDRO GONZALEZ"
    assert con_los_apellidos_reparados("PEDRO RODRIGUER", VOCABULARIO)[0] == "PEDRO RODRIGUEZ"
    # Lo que existe no se toca: CORTES es un apellido.
    assert not con_los_apellidos_reparados("PEDRO CORTES TORRES", VOCABULARIO)[1]


def test_la_correccion_de_la_regla_es_una_verdad_que_se_aprende():
    fila = {
        "nombre": "PEDRO GONZALEZ",
        "pagina_inicial": 4,
        "revision_del_nombre": {"estado": "corregido", "leido": "PEDRO GONZALES", "pagina_de_la_ficha": 4, "regla": "el apellido: z final"},
    }
    [verdad] = verdades_de_lo_confirmado([fila], libro="UPD0000001")
    assert (verdad.fuente, verdad.leido, verdad.valor, verdad.regla) == (
        REGLA_DEL_BOT, "PEDRO GONZALES", "PEDRO GONZALEZ", "el apellido: z final",
    )
    assert 0 < verdad.peso < 0.4


def test_la_memoria_guarda_la_regla_tambien_en_una_base_de_antes(tmp_path):
    import sqlite3

    from resolutions.adapters import memoria_de_lecturas

    ruta = tmp_path / "memoria.sqlite3"
    vieja = sqlite3.connect(ruta)
    vieja.executescript(memoria_de_lecturas._ESQUEMA.replace(",\n    regla TEXT", ""))
    vieja.close()
    memoria = MemoriaDeLecturas(ruta)
    assert memoria.anotar(Verdad("nombre", "PEDRO GONZALEZ", REGLA_DEL_BOT, leido="PEDRO GONZALES", regla="z final"))
    assert [v.regla for v in memoria.verdades()] == ["z final"]


def test_la_hoja_cierra_si_alguna_lectura_la_lee_cerrando():
    elegido = {
        10: "- Resolución Nº 2 -\nEl Consejo",
        11: "considera\nEmisplase, comu mi quere. Cel Presidule — Cel Secretario",
        12: "# Resolución 70003 -\nEl Decano",
        13: "cuerpo",
    }
    otras = {11: ("Cúmplase, comuníquese y publíquese. El Presidente El Secretario",)}
    tramos = tramos_por_las_puntas(
        [10, 11, 12, 13], lambda p: elegido.get(p, ""), abre_una_resolucion, lecturas_de=lambda p: otras.get(p, ())
    )
    assert tramos == [[10, 11], [12, 13]]
    assert cierra_su_documento("Notifíquese y publiquere. Cel Presidule")
    assert not cierra_su_documento("el consejo considera necesario nombrar al profesor")


def test_el_numero_del_encabezado_sale_de_cualquier_lectura_y_del_anio_nuevo():
    grupo = ResolutionCode(value="001-1962", raw="1")
    assert el_de_su_encabezado("ilegible", grupo, set(), ("- Resolución Nº 2 -",)).value == "002-1962"
    # Dos lecturas con números distintos: no se elige.
    assert el_de_su_encabezado("Resolución Nº 2", grupo, set(), ("Resolución Nº 3",)) is None
    # La serie vuelve a empezar con el año.
    anterior = ResolutionCode(value="005-1961", raw="5")
    assert el_de_su_encabezado("Resolución Nº 1", anterior, set(), (), 1962).value == "001-1962"


def test_el_margen_va_sobre_el_nombre_de_cada_pdf():
    reglas = [f.regla for f in faltas_del_margen("07_PEDRO GONZALES - REVALIDACION", VOCABULARIO)]
    assert reglas == [PALABRA_QUE_NO_EXISTE]
    assert [f.regla for f in faltas_del_margen("112_RESOLUCION SIN NUMERO-1962", VOCABULARIO)] == [SIN_NUMERO_LEGIBLE]
    assert faltas_del_margen("111_RESOLUCION 001-1962", VOCABULARIO) == []
