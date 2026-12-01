"""Los nombres del inventario del cliente aseguran el nombre leído (2026-12-01).

El operador: «hay PDF que tienen nombre y no se los colocas, sino un nombre
genérico», y «el margen de error muy pero muy pequeño». Todos los nombres de
estas pruebas son inventados.
"""

from __future__ import annotations

import sys
from datetime import datetime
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
    hoja.append(
        ["No. de Orden", "Codigo", "Nombre de las Series, Subseries o Asuntos", "CONSECUTIVO", "",
         "FECHAS EXTREMAS (DD-MM-AAAA)", "", "UNIDAD"]
    )
    hoja.append(["", "", "", "Inicial", "Final", "Inicial", "Final", "Caja", "Carp"])
    for orden, (asunto, upd) in enumerate(filas, start=1):
        hoja.append([orden, "1700", asunto, "N/A", "N/A", datetime(1961, 1, 27), "27-01-1961", "00C000001", upd])
    libro.save(ruta)
    return ruta


def test_los_asuntos_del_excel_del_cliente_por_upd(tmp_path):
    from resolutions.adapters.inventario_del_cliente import asuntos_por_upd

    ruta = _fo_gd_008(
        tmp_path / "INVENTARIO.xlsx",
        [("ACTA DE GRADO ANA RUIZ MORA TESIS", "UPD1000001"), ("ACTA DE GRADO LUIS PEÑA SOTO", "UPD1000002"),
         ("ACTA DE GRADO EVA LARA RIOS TESIS", "UPD1000001")],
    )
    fila = {"fecha": "27-01-1961"}
    assert asuntos_por_upd(ruta) == {
        "UPD1000001": [{"asunto": "ACTA DE GRADO ANA RUIZ MORA TESIS", **fila}, {"asunto": "ACTA DE GRADO EVA LARA RIOS TESIS", **fila}],
        "UPD1000002": [{"asunto": "ACTA DE GRADO LUIS PEÑA SOTO", **fila}],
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
    assert asuntos == {"UPD1000001": [{"asunto": "ACTA DE GRADO ANA RUIZ MORA TESIS", "fecha": "27-01-1961"}]}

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


# -- el acta de un solo alumno lleva su nombre (2026-12-01) ---------------------------

#: La Forma F3-19 de Medicina, con el renglón del alumno vacío en la capa de
#: texto: el nombre va a mano y el escáner no lo trae. Datos inventados.
_F3_19 = (
    "UNIVERSIDAD DE CARTAGENA\nFacultad de Medicina y Ciencias Naturales\n(Forma F3-19)\n"
    "En la ciudad de Cartagena, a los trece (13) días del mes de Abril\n"
    "de 1961 se constituyó en el Paraninfo de la Universidad de Cartagena, el Jurado Examinador\n"
    "integrado por los Profesores Dres. Pedro Mora y Luis Rivas\n"
    "y el Dr. Ana Gil Secretario de la Facultad y del Jurado, con el fin de\n"
    "practicar el examen final de Grado del Alumno\n"
    "Presidió el acto el señor Decano y estuvieron presentes, el señor Presidente de Tesis Dr. Juan Paz.\n"
    "Los Profesores en su orden examinaron al alumno en la mencionada Tesis de acuerdo con las disposiciones.\n"
    "le confirió el título de Doctor en Medicina y Cirugía y le entregó el Diploma que lo acredita como tal."
)


class _Juez:
    def __init__(self, respuesta: str) -> None:
        self.respuesta, self.preguntas = respuesta, []

    def resumir(self, texto, imagen=None):
        self.preguntas.append(texto)
        return self.respuesta


def _del_formato(**opciones):
    from test_acta_consejo import Fuente

    from resolutions.application.acta_consejo import GRADO, InventariarActa

    outcome = InventariarActa(perfil=GRADO, **opciones).execute(
        Fuente([_F3_19]), document_name="UPD0000001 ACTAS DE GRADO 1961.pdf"
    )
    (fila,) = outcome.filas
    return fila


class TestUnSoloAlumno:
    def test_el_acta_que_lo_nombra_en_singular(self):
        from resolutions.domain.nombres import habla_de_un_solo_alumno

        assert habla_de_un_solo_alumno(_F3_19)
        assert habla_de_un_solo_alumno("el examen supletorio del alumno en los cursos de Biologia")

    def test_la_lista_y_la_promocion_no(self):
        from resolutions.domain.nombres import habla_de_un_solo_alumno

        assert not habla_de_un_solo_alumno("LISTA DE ALUMNOS QUE OBTUVIERON EL TITULO")
        assert not habla_de_un_solo_alumno("acta de grado de los alumnos de la promocion 1974")
        assert not habla_de_un_solo_alumno("Acta No. 20 del Consejo Directivo. Se aprobo el acta anterior.")


class TestLosCandidatosPorElOrden:
    def test_los_de_entre_las_vecinas(self):
        from resolutions.domain.nombres_del_cliente import candidatos_por_el_orden

        oficiales = _oficiales("ANA RUIZ MORA", "LUIS PEÑA SOTO", "EVA LARA RIOS", "TEO VILLAR MOYA")
        assert [c.nombre for c in candidatos_por_el_orden(12, [(10, 0), (14, 2)], oficiales)] == ["LUIS PEÑA SOTO"]

    def test_un_hueco_grande_no_da_ninguno(self):
        from resolutions.domain.nombres_del_cliente import candidatos_por_el_orden

        oficiales = _oficiales(*(f"ALUMNO{n} PEREZ GOMEZ" for n in range(10)))
        assert candidatos_por_el_orden(12, [(10, 0), (30, 9)], oficiales) == []
        assert candidatos_por_el_orden(12, [], oficiales) == []


class TestElNombreObligatorio:
    def test_la_ia_lo_lee_en_el_renglon_y_nombra_el_pdf(self):
        juez = _Juez("TEODORO VILLAR MOYA")
        fila = _del_formato(juez_del_nombre=juez)
        assert fila.nombre == "TEODORO VILLAR MOYA" and fila.nombre_seguro
        # Nadie más lo leyó: va a la Revisión, con lo que dijo la IA.
        assert fila.revision_del_nombre["estado"] == "duda"
        assert "acta de un solo alumno" in fila.revision_del_nombre["motivo"]
        assert any("Ninguna lectura del OCR" in pregunta for pregunta in juez.preguntas)

    def test_si_la_ia_no_ve_ninguno_se_dice(self):
        fila = _del_formato(juez_del_nombre=_Juez("NINGUNO"))
        assert not fila.nombre
        assert fila.revision_del_nombre["estado"] == "duda"
        assert "no se encontró su nombre" in fila.revision_del_nombre["motivo"]

    def test_sin_ia_tambien_se_dice(self):
        fila = _del_formato()
        assert fila.revision_del_nombre["estado"] == "duda"

    def test_la_lista_de_alumnos_no_lo_pide(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        juez = _Juez("TEODORO VILLAR MOYA")
        lista = "UNIVERSIDAD DE CARTAGENA\nLISTA DE ALUMNOS QUE OBTUVIERON EL TITULO DE DOCTOR EN MEDICINA\n1. ANA RUIZ\n2. LUIS PEÑA"
        InventariarActa(perfil=GRADO, juez_del_nombre=juez).execute(Fuente([lista]), document_name="lista.pdf")
        assert not any("Ninguna lectura del OCR" in pregunta for pregunta in juez.preguntas)


class TestElRenglonDelFormato:
    def test_la_ia_mira_el_renglon_del_alumno_y_no_la_franja(self):
        """La franja del examen (0-40 %) cortaba el renglón del alumno de la Forma F3-19 (38-43 %)."""
        from resolutions.application.acta_consejo import InventariarActa
        from resolutions.domain.formulario import Trozo

        pedidas = []

        class Hoja:
            def trozos_of(self, pagina):
                return [
                    Trozo("practicar el examen final de Grado del", 40, 370, 236, 384, "f|0"),
                    Trozo("Alumno", 245, 370, 290, 384, "f|0"),
                    Trozo("examinaron al alumno en la mencionada", 40, 560, 380, 574, "f|0"),
                ]

            def size_of(self, pagina):
                return 600.0, 950.0

            def render(self, pagina, banda, dpi, formato=None):
                pedidas.append((banda, dpi))
                return b"jpeg"

        habilidad = InventariarActa(juez_del_nombre=_Juez("X"))
        assert habilidad._franja_para_mirar(Hoja(), 18) == b"jpeg"
        banda, dpi = pedidas[0]
        # El renglón de «del Alumno»: el de arriba, no el de «examinaron al alumno».
        assert banda.y0 < 370 / 950 < banda.y1 < 0.45 and 0.35 < banda.x0 < 0.45 and dpi == 300


#: El acta de calificación de varios alumnos de 1913 (UPD3859683 pág. 27), con
#: nombres inventados.
_DE_VARIOS = (
    "Acta de Calificacion.\nEn la Ciudad de Cartagena a los veinte dias del mes de Junio de 1913 se constituyo el "
    "Jurado de examen, compuesto de los Dres. Pedro Mora y Luis Rivas, con el fin de calificar los trabajos "
    "presentados por los alumnos Tomas Lara, Cosme R. Villar, Abel Pino y Dario Vega V., en el 1er examen "
    "preparatorio de Grado.\nEl resultado de los examenes fue el siguiente:\nTomas Lara 5 ap. plenamente\n"
    "Cosme R. Villar 5 ap.\nPara constancia firman."
)


class TestElActaDeVariosAlumnos:
    def test_los_alumnos_que_nombra(self):
        from resolutions.domain.nombres import alumnos_de_varios

        assert alumnos_de_varios(_DE_VARIOS) == ["TOMAS LARA", "COSME R VILLAR", "ABEL PINO", "DARIO VEGA V"]

    def test_el_acta_de_uno_y_la_frase_suelta_no_son_de_varios(self):
        from resolutions.domain.nombres import alumnos_de_varios

        assert alumnos_de_varios("del alumno Reginaldo Mora V. Las materias de examen fueron") == []
        assert alumnos_de_varios("se dio lectura a las calificaciones en presencia de los alumnos. Para constancia") == []

    def test_no_lleva_el_nombre_de_uno_ni_se_le_busca(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        juez = _Juez("TOMAS LARA")
        outcome = InventariarActa(perfil=GRADO, juez_del_nombre=juez).execute(
            Fuente([_DE_VARIOS]), document_name="UPD0000002 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf"
        )
        (fila,) = outcome.filas
        assert not fila.nombre and not juez.preguntas
        assert "acta de varios alumnos (TOMAS LARA; COSME R VILLAR; ABEL PINO; DARIO VEGA V)" in fila.observaciones
        assert "no se pudo leer el nombre del alumno" not in fila.observaciones


# -- las fechas del inventario del cliente (2026-12-01) --------------------------------


class TestLaFechaArbitrada:
    def test_si_coinciden_no_hay_nada_que_mirar(self):
        from resolutions.domain.nombres_del_cliente import fecha_arbitrada

        assert fecha_arbitrada("27-01-1961", "27-01-1961").motivo == ""

    def test_la_que_no_se_leyo_la_da_el_inventario_y_se_mira(self):
        from resolutions.domain.nombres_del_cliente import fecha_arbitrada

        arbitrada = fecha_arbitrada("", "04-02-1942")
        assert arbitrada.fecha == "04-02-1942" and "revísela" in arbitrada.motivo

    def test_si_difieren_gana_el_inventario_y_se_mira(self):
        """«veintisiete (27)… Enero» leído 24 (UPD3859700 pág. 1): el inventario dice 27."""
        from resolutions.domain.nombres_del_cliente import fecha_arbitrada

        arbitrada = fecha_arbitrada("24-01-1961", "27-01-1961")
        assert arbitrada.fecha == "27-01-1961" and "no coinciden" in arbitrada.motivo

    def test_el_orden_del_libro_desempata(self):
        """«marzo de 1.933» bien leído; el inventario escribe 1939, y las vecinas son de 1933."""
        from resolutions.domain.nombres_del_cliente import fecha_arbitrada

        arbitrada = fecha_arbitrada("18-03-1933", "18-03-1939", anterior="10-03-1933", siguiente="25-03-1933")
        assert arbitrada.fecha == "18-03-1933" and "orden del libro" in arbitrada.motivo

    def test_las_filas_del_worker_con_su_fecha(self):
        from dataclasses import replace

        from resolutions.application.acta_consejo import (
            FilaDeActa,
            con_las_fechas_del_cliente,
        )

        base = FilaDeActa(
            archivo="a.pdf", acta="ACTA DE EXAMEN FINAL DE GRADO", fecha="24-01-1961", folio_inicial=1, folio_final=1,
            folios=1, resumen="N/A", observaciones="", carpeta="", pagina_inicial=1, pagina_final=1,
        )
        filas = con_las_fechas_del_cliente(
            [replace(base, fecha_del_cliente="27-01-1961"), replace(base, fecha="N/A", fecha_del_cliente="03-02-1961"), base]
        )
        assert [f.fecha for f in filas] == ["27-01-1961", "03-02-1961", "24-01-1961"]
        assert "no coinciden" in filas[0].observaciones and "no se leyó" in filas[1].observaciones
        assert filas[2].observaciones == ""


class TestElPdfDeUnSoloAlumnoLlevaSuNombre:
    """El operador, 2026-12-01: «cuando esté dedicado a un solo estudiante, asegúrate de que el nombre del PDF lleve el nombre»."""

    _UNO = (
        "En la ciudad de Cartagena a los 1 dias del mes de Setiembre de 1916 se constituyo el Jurado de examen compuesto "
        "por el Dr. Pedro Mora, Presidente de la Facultad, y de los Profesores Dres. Luis Rivas y Ana Gil con el fin de "
        "verificar el primer examen de grado del Sr. Teodoro M. Quijano V. alumno de la Facultad.\n"
        "Declarado abierto el acto fue llamado a examen el Sr. Quijano quien respondio por el tiempo reglamentario.\n"
        "El resultado del examen fue el siguiente:\nMaterias Calificaciones\nFisica medica 5 Sobresaliente\n"
        "Para constancia firman la presente."
    )

    def test_el_nombre_entre_el_tratamiento_y_alumno(self):
        from resolutions.domain.nombres import zona_del_nombre

        assert zona_del_nombre(self._UNO) == "TEODORO M QUIJANO V"

    def test_el_nombre_no_confirmado_va_en_el_pdf_y_a_revision(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        outcome = InventariarActa(perfil=GRADO).execute(
            Fuente([self._UNO]), document_name="UPD0000002 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf"
        )
        (fila,) = outcome.filas
        assert "QUIJANO" in fila.nombre and fila.nombre_seguro
        assert fila.revision_del_nombre["estado"] == "duda"
        assert "acta de un solo alumno" in fila.revision_del_nombre["motivo"]

    def test_el_de_varios_sigue_sin_nombre(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        outcome = InventariarActa(perfil=GRADO).execute(
            Fuente([_DE_VARIOS]), document_name="UPD0000002 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf"
        )
        assert not outcome.filas[0].nombre
