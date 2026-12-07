"""Los nombres de los archivos, en el estándar de la UdeC y sin frases (el operador, 2026-11-30).

Auditoría de «13 - PROCESADO» (carpeta 13 de Medicina): resoluciones con lo que
resuelven en el nombre del archivo, «ACTA DE EXAMEN DE GRADO» y «ACTA DE CONSEJO
DE FACULTAD» para lo que no lo era, el rango del libro leído como dos actas.
Nombres inventados.
"""

from __future__ import annotations

import pytest

from resolutions.domain.acta_consejo import numeros_del_nombre, organo_del_libro
from resolutions.domain.acta_grado import asunto_del_acta_de_grado, examen_del_libro
from resolutions.domain.grouping import PageGroup
from resolutions.domain.resolution_code import ResolutionCode
from resolutions.domain.revision_de_nombres import es_una_negativa

SUPLETORIOS = "UPD0000001 EXAMENES SUPLETORIOS, REVISION,HABILITACION Y REVALIDACION D.pdf"
PREPARATORIOS = "UPD0000002 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf"


class TestLaResolucionSeLlamaPorSuNumero:
    def test_sin_lo_que_resuelve(self):
        from resolutions.application.resolution_fuid import asunto, nombre_del_pdf

        grupo = PageGroup(code=ResolutionCode(value="007-1998", raw="7"), page_numbers=[3, 4])
        assert nombre_del_pdf(grupo) == "RESOLUCION 007-1998"
        # Lo que resuelve sigue en el asunto de su fila del FUID.
        # Lo que resuelve, en su ortografía (el operador, 2026-12-02: el inventario estandarizado).
        assert asunto(grupo, "Fijar la fecha del examen") == "RESOLUCION 007-1998 - Fijar la fecha del examen"


class TestElExamen:
    @staticmethod
    def fila(**campos):
        base = {
            "acta": "ACTA DE EXAMEN DE GRADO", "numero": "", "folio_inicial": "N/A", "nombre": "",
            "titulo": "", "fecha": "", "pagina_inicial": 6, "pagina_final": 6, "archivo": SUPLETORIOS,
        }
        return asunto_del_acta_de_grado({**base, **campos})

    def test_el_alumno_con_su_examen(self):
        assert self.fila(nombre="CASIMIRO LEDESMA PARDO", fecha="27-02-1936") == "CASIMIRO LEDESMA PARDO - EXAMEN SUPLETORIO"

    def test_sin_alumno_el_examen_y_la_fecha_sin_paginas(self):
        # Las páginas sólo si el papel no dice cuándo (el operador, 2026-12-07).
        assert self.fila(fecha="27-02-1936") == "EXAMEN SUPLETORIO - 27-02-1936"
        assert self.fila() == "EXAMEN SUPLETORIO - PAGINAS 6-6"

    def test_sin_alumno_con_folio(self):
        nombre = self.fila(archivo=PREPARATORIOS, titulo="TERCER EXAMEN PREPARATORIO DE GRADO", folio_inicial=113, fecha="01-06-1919")
        assert nombre == "ACTA FOLIO 113 - TERCER PREPARATORIO - 01-06-1919"

    def test_el_folio_cero_no_es_un_folio(self):
        nombre = self.fila(titulo="DOCTOR EN MEDICINA Y CIRUGIA", folio_inicial=0, fecha="27-01-1961", pagina_inicial=5, pagina_final=5)
        assert nombre == "DOCTOR EN MEDICINA Y CIRUGIA - 27-01-1961"

    def test_nunca_acta_de_examen_de_grado(self):
        for campos in ({"fecha": "05-04-1913"}, {}, {"nombre": "BELISARIO MONTES", "nombre_seguro": False, "fecha": "05-04-1913"}):
            assert "ACTA DE EXAMEN DE GRADO" not in self.fila(archivo=PREPARATORIOS, **campos)

    @pytest.mark.parametrize(
        ("libro", "examen"),
        [(SUPLETORIOS, "EXAMEN SUPLETORIO"), (PREPARATORIOS, "EXAMEN PREPARATORIO"), ("UPD1 ACTAS DE GRADO 1961-1975.pdf", None)],
    )
    def test_el_examen_del_nombre_del_libro(self, libro, examen):
        assert examen_del_libro(libro) == examen


class TestLasActasDeUnOrgano:
    def test_el_rango_del_nombre_es_un_rango(self):
        assert numeros_del_nombre("UPD1 ACTAS DEL CONSEJO DIRECTIVO N° 11-23-1960-1963.pdf") == set(range(11, 24))
        assert numeros_del_nombre("UPD2 LIBRO DE ACTAS DEL CONSEJO DIRECTIVO N°1-19 1945-1954.pdf") == set(range(1, 20))
        # Una lista de más de dos sigue siendo una lista.
        assert numeros_del_nombre("ACTAS N° 2-3-4-10-11-13 2018.pdf") == {2, 3, 4, 10, 11, 13}

    @pytest.mark.parametrize(
        ("libro", "organo"),
        [
            ("UPD1 ACTAS DEL CONSEJO DIRECTIVO N° 11-23-1960-1963.pdf", "CONSEJO DIRECTIVO"),
            ("UPD3 ACTAS DE COMITÉ EDUCACION MEDICA 1970-1972.pdf", "COMITE DE EDUCACION MEDICA"),
            ("UPD4 ACTAS DE CALIFICACION DE OPOSICION 1926-1947.pdf", "CALIFICACION DE OPOSICION"),
            ("UPD5 ACTAS DE CONSEJO DE FACULTAD 2012.pdf", None),
            # Lo que ya tiene su forma no cambia: el consejo a secas, de Odontología.
            ("1ACTAS DE CONSEJO N°22 Y 23 2016.pdf", None),
            ("ACTAS DE CONSEJO ACADEMICO 2015.pdf", None),
        ],
    )
    def test_el_organo_del_libro(self, libro, organo):
        assert organo_del_libro(libro) == organo

    def test_el_nombre_lleva_el_organo_y_el_numero(self):
        from resolutions.application.acta_consejo import nombre_del_acta_de_consejo

        directivo = "UPD1 ACTAS DEL CONSEJO DIRECTIVO N° 11-23-1960-1963.pdf"
        assert nombre_del_acta_de_consejo("ACTA", "11", "24-02-1961", (3, 9), libro=directivo) == (
            "ACTA No. 11 - CONSEJO DIRECTIVO - 24-02-1961"
        )
        oposicion = "UPD4 ACTAS DE CALIFICACION DE OPOSICION 1926-1947.pdf"
        # Sin número, el mes no la distingue de las otras oposiciones del mes:
        # van sus páginas (UPD3859695, 109 PDF con el mismo nombre, 2026-12-07).
        assert nombre_del_acta_de_consejo("ACTA", "N/A", "05-1926", (1, 8), libro=oposicion) == (
            "ACTA - CALIFICACION DE OPOSICION - 05-1926 - PAGINAS 1-8"
        )
        # El consejo de facultad conserva su forma.
        facultad = "UPD5 ACTAS DE CONSEJO DE FACULTAD 2012.pdf"
        assert nombre_del_acta_de_consejo("ACTA ORDINARIA No. 022", "022", "17-12-2012", (1, 4), libro=facultad) == (
            "ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012"
        )

    def test_el_asunto_del_fuid_lleva_el_organo(self):
        from resolutions.adapters.fuid_actas_de_consejo import asunto_con_resumen

        fila = {"acta": "ACTA", "archivo": "UPD1 ACTAS DEL CONSEJO DIRECTIVO N° 11-23-1960-1963.pdf"}
        assert asunto_con_resumen(fila, "El Consejo Directivo sesionó.") == "ACTA DE CONSEJO DIRECTIVO - El Consejo Directivo sesionó."


class TestLaNegativaDelJuez:
    @pytest.mark.parametrize(
        "respuesta",
        [
            "No hay suficiente información en la imagen proporcionada para identificar el nombre completo de la estudiante.",
            "No se puede leer el nombre.",
            "ilegible",
            "",
        ],
    )
    def test_no_opina_sobre_el_nombre(self, respuesta):
        assert es_una_negativa(respuesta)

    def test_un_nombre_si_opina(self):
        assert not es_una_negativa("CASIMIRO LEDESMA PARDO")


class TestLaVelocidad:
    def test_el_tope_de_consultas_a_la_vez(self, monkeypatch):
        from resolutions.api.settings import Settings

        monkeypatch.delenv("RESOLUTIONS_IA_A_LA_VEZ", raising=False)
        assert Settings.from_env().ia_a_la_vez == 24

    def test_el_libro_manuscrito_lee_ocho_hojas_a_la_vez(self):
        from resolutions.adapters.lector_de_manuscritos import HOJAS_A_LA_VEZ

        assert HOJAS_A_LA_VEZ == 8
