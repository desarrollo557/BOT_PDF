"""Los nombres del inventario del cliente aseguran el nombre leído (2026-12-01).

El operador: «hay PDF que tienen nombre y no se los colocas, sino un nombre
genérico», y «el margen de error muy pero muy pequeño». Todos los nombres de
estas pruebas son inventados.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from resolutions.domain.nombres_del_cliente import (
    NombreOficial,
    en_el_orden_del_libro,
    nombre_arbitrado,
    nombres_del_asunto,
    oficiales_del_inventario,
    pareja_oficial,
)

sys.path.insert(0, str(Path(__file__).parent))


def _oficiales(*nombres: str) -> list[NombreOficial]:
    return [NombreOficial(nombre, orden) for orden, nombre in enumerate(nombres)]


class TestElNombreDelAsunto:
    def test_el_que_sigue_a_acta_de_grado_hasta_la_tesis(self):
        assert nombres_del_asunto("ACTA DE GRADO PEDRO PEREZ MORA TESIS TITULADA ALGUNAS OBSERVACIONES") == [
            "PEDRO PEREZ MORA"
        ]

    def test_el_que_sigue_a_alumno_hasta_la_frase(self):
        asunto = "ACTA DE EXAMENES SUPLEMENTARIOS OBJETO EXAMEN DEL ALUMNO LUIS ARIZA EN LAS MATERIAS DE ANATOMIA"
        assert nombres_del_asunto(asunto) == ["LUIS ARIZA"]

    def test_con_tildes_y_con_de_la_dentro_del_nombre(self):
        assert nombres_del_asunto("ACTA DE EXAMEN FINAL DE GRADO TEOFILO DE LA PAVA TESIS TITULADA «N/A»") == [
            "TEOFILO DE LA PAVA"
        ]
        assert nombres_del_asunto("ACTA DE GRADO AURELIO CASTAÑO ÁVILA TESIS") == ["AURELIO CASTAÑO AVILA"]

    def test_lo_que_no_es_un_nombre_no_da_ninguno(self):
        assert nombres_del_asunto("ACTA DE GRADO DE LOS ALUMNOS DE LA PROMOCION 1974") == []
        assert nombres_del_asunto("ACTA DE CALIFICACION JURADO ELIAS MORA TOMAS RIVAS") == []
        assert nombres_del_asunto("RESOLUCIÓN No. 341 - POR LA CUAL SE CREAN LOS CARGOS") == []

    def test_la_frase_que_sigue_tras_una_y_no_es_del_nombre(self):
        assert nombres_del_asunto("ACTA DE GRADO DARIO VALDES PINEDA Y RESOLVIO CONCEDER") == ["DARIO VALDES PINEDA"]

    def test_cada_fila_con_su_orden(self):
        oficiales = oficiales_del_inventario(
            ["ACTA DE GRADO ANA RUIZ MORA TESIS", "RESOLUCION 3", "ACTA DE GRADO LUIS PEÑA SOTO TESIS"]
        )
        assert [(o.nombre, o.orden) for o in oficiales] == [("ANA RUIZ MORA", 0), ("LUIS PEÑA SOTO", 2)]


class TestLaPareja:
    def test_lo_mal_leido_casa_con_el_oficial(self):
        pareja = pareja_oficial(["TEODORO VILLAR HOYA"], _oficiales("ANA RUIZ MORA", "TEODORO VILLAR MOYA"))
        assert pareja is not None and pareja.nombre == "TEODORO VILLAR MOYA" and pareja.ordenes == (1,)

    def test_el_nombre_de_pila_solo_no_basta(self):
        """«JOSE MARIA PEREZ» no es «JOSE QUINTANA MACIAS»: hace falta un apellido casi idéntico."""
        assert pareja_oficial(["JOSE MARIA PEREZ"], _oficiales("JOSE QUINTANA MACIAS")) is None

    def test_dos_alumnos_que_casan_igual_no_dan_ninguno(self):
        oficiales = _oficiales("JUAN PEREZ GOMEZ", "JUAN PEREZ DIAZ")
        assert pareja_oficial(["JUAN PEREZ"], oficiales) is None

    def test_el_mismo_alumno_escrito_dos_veces_no_es_un_empate(self):
        pareja = pareja_oficial(["LUIS ORTEGA PRADA"], _oficiales("LUIS B ORTEGA P", "LUIS B ORTEGA PRADA"))
        assert pareja is not None and pareja.nombre == "LUIS B ORTEGA PRADA" and pareja.ordenes == (0, 1)

    def test_la_inicial_no_descoloca_la_alineacion(self):
        pareja = pareja_oficial(["ARIEL NULE SALAS"], _oficiales("ARIEL S NULE SALAS"))
        assert pareja is not None and pareja.nombre == "ARIEL S NULE SALAS"

    def test_dos_lecturas_de_alumnos_distintos_no_dan_ninguno(self):
        oficiales = _oficiales("ANA RUIZ MORA", "LUIS PEÑA SOTO")
        assert pareja_oficial(["ANA RUIZ MORA", "LUIS PENA SOTO"], oficiales) is None

    def test_sin_inventario_no_hay_pareja(self):
        assert pareja_oficial(["ANA RUIZ MORA"], []) is None


class TestElOrdenDelLibro:
    def test_lo_que_se_sale_del_orden_no_se_toma(self):
        """La página 51 no es la fila 112 cuando sus vecinas van por la 48 y la 50."""
        quedan = en_el_orden_del_libro([(50, [47]), (51, [112]), (52, [49]), (53, [50])])
        assert 1 not in quedan and quedan == {0: 47, 2: 49, 3: 50}

    def test_el_alumno_con_varios_examenes_toma_la_fila_de_su_pagina(self):
        quedan = en_el_orden_del_libro([(10, [5]), (12, [7, 40]), (14, [8]), (20, [9, 40])])
        assert quedan == {0: 5, 1: 7, 2: 8, 3: 9}


class TestElArbitraje:
    def test_si_dicen_lo_mismo_queda_confirmado(self):
        arbitraje = nombre_arbitrado("PEDRO PEREZ MUNOZ", "PEDRO PEREZ MUÑOZ")
        assert arbitraje.confirmado and arbitraje.nombre == "PEDRO PEREZ MUÑOZ"

    def test_la_inicial_que_la_lectura_se_salto_no_es_una_diferencia(self):
        arbitraje = nombre_arbitrado("RODRIGO MIRANDA", "RODRIGO E MIRANDA")
        assert arbitraje.confirmado and arbitraje.nombre == "RODRIGO E MIRANDA"

    def test_sin_ia_gana_el_inventario_y_la_fila_se_mira(self):
        arbitraje = nombre_arbitrado("TEODORO VILLAR HOYA", "TEODORO VILLAR MOYA")
        assert arbitraje.nombre == "TEODORO VILLAR MOYA"
        assert not arbitraje.confirmado and arbitraje.diferencias == (("MOYA", "HOYA"),)

    def test_la_errata_del_inventario_pierde(self):
        """La «RR» sólo va entre vocales: «ISRRAEL» es ISRAEL mal escrito en el inventario."""
        arbitraje = nombre_arbitrado("ISRAEL TOVAR LUNA", "ISRRAEL TOVAR LUNA")
        assert arbitraje.nombre == "ISRAEL TOVAR LUNA" and not arbitraje.confirmado

    def test_lo_que_la_ia_vio_en_el_papel_manda(self):
        """«RAMON VEZA ARIAS» en el papel; el inventario escribe «ROMEN VEGA ARIAS»."""
        arbitraje = nombre_arbitrado("RAMON VEZA ARIAS", "ROMEN VEGA ARIAS", manda_lo_leido=True)
        assert arbitraje.nombre == "RAMON VEZA ARIAS" and not arbitraje.confirmado

    def test_la_palabra_entera_que_no_coincide_es_un_choque(self):
        """«SAUL C. VARELA MEJIA» en el papel; el inventario escribe «SAUL C DAVILA MEJIA»."""
        arbitraje = nombre_arbitrado("SAUL VARELA MEJIA", "SAUL C DAVILA MEJIA")
        assert arbitraje.choques == (("DAVILA", "VARELA"),)
        assert nombre_arbitrado("SAUL VARELA MEJIA", "SAUL C DAVILA MEJIA", manda_lo_leido=True).nombre == (
            "SAUL C VARELA MEJIA"
        )

    def test_lo_que_nadie_leyo_va_entero_pero_se_mira(self):
        arbitraje = nombre_arbitrado("TOMAS ELIAS", "TOMAS ELIAS QUIROGA BELTRAN")
        assert arbitraje.nombre == "TOMAS ELIAS QUIROGA BELTRAN"
        assert not arbitraje.confirmado and ("QUIROGA", "") in arbitraje.diferencias


# -- dentro de la habilidad de actas de grado -----------------------------------------

_LEIDO = "TOMAS ELIAS QUIROGA BELTRAN"
_ASUNTOS = (
    "ACTA DE GRADO MARIA LUISA ARANGO PEÑA TESIS TITULADA ALGO",
    "ACTA DE GRADO TOMAS ELIAS QUIROGA BELTRAN TESIS TITULADA OTRA COSA",
)


def _acta(nombre: str) -> str:
    from test_acta_grado import MODERNA_COMPLETA

    return MODERNA_COMPLETA.replace("ANDRES FELIPE BALLESTAS MENDOZA", nombre)


def _inventariar(nombre: str, asuntos=_ASUNTOS, **opciones):
    from test_acta_consejo import Fuente

    from resolutions.application.acta_consejo import GRADO, InventariarActa

    outcome = InventariarActa(perfil=GRADO, asuntos_del_cliente=asuntos, **opciones).execute(
        Fuente([_acta(nombre)]), document_name="acta.pdf"
    )
    (fila,) = outcome.filas
    return fila


class TestEnLaHabilidad:
    def test_lo_leido_igual_al_inventario_queda_confirmado(self):
        fila = _inventariar(_LEIDO)
        assert fila.nombre == _LEIDO and fila.nombre_seguro
        assert fila.revision_del_nombre["estado"] == "confirmado"
        assert fila.revision_del_nombre["inventario"] == _LEIDO

    def test_una_letra_distinta_nombra_el_pdf_y_va_a_revision(self):
        fila = _inventariar("TOMAS ELIAS QUIRQGA BELTRAN")
        assert fila.nombre == _LEIDO and fila.nombre_seguro
        assert fila.revision_del_nombre["estado"] == "duda"
        assert "QUIRQGA" in fila.revision_del_nombre["motivo"] and "QUIROGA" in fila.revision_del_nombre["motivo"]
        assert _LEIDO in fila.revision_del_nombre["padron"]

    def test_sin_inventario_todo_sigue_como_antes(self):
        fila = _inventariar("TOMAS ELIAS QUIRQGA BELTRAN", asuntos=())
        assert fila.nombre == "TOMAS ELIAS QUIRQGA BELTRAN"
        assert "inventario" not in (fila.revision_del_nombre or {})

    def test_la_ia_ve_el_nombre_del_inventario_y_decide_mirando_el_papel(self):
        preguntas: list[str] = []

        class Juez:
            def resumir(self, texto, imagen=None):
                preguntas.append(texto)
                return _LEIDO

        fila = _inventariar("TOMAS ELIAS QUIRQGA BELTRAN", juez_del_nombre=Juez())
        assert preguntas and _LEIDO in preguntas[0] and "inventario del cliente" in preguntas[0]
        assert fila.nombre == _LEIDO and fila.revision_del_nombre["estado"] == "confirmado"

    def test_si_la_ia_ve_otra_cosa_en_el_papel_manda_ella_y_se_mira(self):
        class Juez:
            def resumir(self, texto, imagen=None):
                return "TOMAS ELIAS QUIROGA BELTRAM"

        fila = _inventariar("TOMAS ELIAS QUIROGA BELTRAM", juez_del_nombre=Juez())
        assert fila.nombre == "TOMAS ELIAS QUIROGA BELTRAM"
        assert fila.revision_del_nombre["estado"] == "duda"


# -- el Excel del cliente -------------------------------------------------------------


def _fo_gd_008(ruta: Path, filas: list[tuple[str, str]]) -> Path:
    """Un FO-GD-008 como el del cliente: el asunto bajo «Nombre de las Series…» y el UPD bajo «Carp»."""
    from openpyxl import Workbook

    libro = Workbook()
    hoja = libro.active
    hoja.append(["", "", "GESTIÓN DOCUMENTAL"])
    hoja.append([])
    hoja.append(["No. de Orden", "Codigo", "Nombre de las Series, Subseries o Asuntos", "CONSECUTIVO", "", "", "", "UNIDAD"])
    hoja.append(["", "", "", "Inicial", "Final", "Caja", "Carp"])
    for orden, (asunto, upd) in enumerate(filas, start=1):
        hoja.append([orden, "1700", asunto, "N/A", "N/A", "00C000001", upd])
    libro.save(ruta)
    return ruta


def test_los_asuntos_del_excel_del_cliente_por_upd(tmp_path):
    from resolutions.adapters.inventario_del_cliente import asuntos_por_upd

    ruta = _fo_gd_008(
        tmp_path / "INVENTARIO.xlsx",
        [("ACTA DE GRADO ANA RUIZ MORA TESIS", "UPD1000001"), ("ACTA DE GRADO LUIS PEÑA SOTO", "UPD1000002"),
         ("ACTA DE GRADO EVA LARA RIOS TESIS", "UPD1000001")],
    )
    assert asuntos_por_upd(ruta) == {
        "UPD1000001": ["ACTA DE GRADO ANA RUIZ MORA TESIS", "ACTA DE GRADO EVA LARA RIOS TESIS"],
        "UPD1000002": ["ACTA DE GRADO LUIS PEÑA SOTO"],
    }


def test_la_corrida_le_da_a_cada_pdf_los_asuntos_de_su_upd(tmp_path):
    from resolutions.api.folders import (
        FolderRunner,
        asuntos_por_upd_de_la_carpeta_de_origen,
    )

    origen = tmp_path / "13"
    origen.mkdir()
    _fo_gd_008(tmp_path / "INVE.xlsx", [("ACTA DE GRADO ANA RUIZ MORA TESIS", "UPD1000001")])
    # El inventario suelto en la carpeta de arriba, como el de la Universidad.
    asuntos = asuntos_por_upd_de_la_carpeta_de_origen(str(origen))
    assert asuntos == {"UPD1000001": ["ACTA DE GRADO ANA RUIZ MORA TESIS"]}

    class Corrida:
        asuntos_del_cliente = asuntos

    assert FolderRunner._asuntos_del_upd(Corrida, "UPD1000001 ACTAS DE GRADO 1950.pdf") == asuntos["UPD1000001"]
    assert FolderRunner._asuntos_del_upd(Corrida, "00C000001\\UPD1000001\\libro.pdf") == asuntos["UPD1000001"]
    assert FolderRunner._asuntos_del_upd(Corrida, "UPD1000009 OTRO.pdf") is None


def test_el_trabajo_lleva_los_asuntos_al_proceso_y_no_a_la_pantalla():
    from resolutions.api.jobs import JobRegistry

    registro = JobRegistry()
    trabajo = registro.create(filename="a.pdf", source=Path("a.pdf"), asuntos_del_cliente=["ACTA DE GRADO ANA RUIZ MORA"])
    assert trabajo.asuntos_del_cliente == ["ACTA DE GRADO ANA RUIZ MORA"]
    assert "asuntos_del_cliente" not in trabajo.as_dict()


@pytest.mark.parametrize("asunto", ["", "RESOLUCION 12"])
def test_un_asunto_sin_nombre_no_da_oficiales(asunto):
    assert oficiales_del_inventario([asunto]) == []
