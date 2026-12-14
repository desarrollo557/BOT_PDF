"""Un nombre sin evidencia no nombra el PDF (el operador, 2026-12-14; nombres inventados).

Con «Solo OCR», la letra a mano de un libro de jurado de tesis salió como
«CEL ZAC» o «PALOIA ZAC PESDO»: tiene forma de nombre, y el PDF lo llevaba. Lo
que ya daba qué dudar -- sus lecturas no dicen igual, o lo trajo la relectura
con la tinta realzada -- y no trae un nombre o un apellido conocido, ni lo
confirmó quien miró la hoja, va con lo que identifica el acta y a la Revisión.
El que se leyó limpio a la primera sigue nombrando su PDF (2026-12-10).
"""

from __future__ import annotations

import pytest

from resolutions.application.acta_consejo import _fila_de_grado, _Lectura
from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa
from resolutions.domain.acta_grado import (
    NOMBRE_SIN_EVIDENCIA,
    con_alguna_palabra_conocida,
    es_nombre_de_persona,
    nombre_con_evidencia,
)

CONOCIDAS = frozenset({"MARIA", "PEDRO", "QUINTERO", "ANTONIO", "GUILLERMO", "MORA", "DIAZ"})


class TestLaEvidencia:
    @pytest.mark.parametrize("leido", ["CEL ZAC", "PALOIA ZAC PESDO", "YCEITI ECRETAIUA DALNS NERS"])
    def test_la_forma_de_nombre_no_es_evidencia(self, leido):
        # Pasan por nombres de persona…
        assert es_nombre_de_persona(leido)
        # …pero nada dice que lo sean.
        assert not nombre_con_evidencia(leido, CONOCIDAS)

    @pytest.mark.parametrize("leido", ["PEDRO ZWALSKY", "MARIA OLIVEROS", "ANTONO BELTRAN", "SUILLERMO RIVAS"])
    def test_un_nombre_o_apellido_conocido_lo_es(self, leido):
        # Exacto, o mal leído por una letra: ANTONO es ANTONIO.
        assert nombre_con_evidencia(leido, CONOCIDAS)

    def test_quien_miro_la_hoja_lo_confirma(self):
        assert nombre_con_evidencia("CEL ZAC", CONOCIDAS, mirado=True)
        assert not nombre_con_evidencia("CEL ZAC", CONOCIDAS, mirado=False)

    def test_sin_nombre_no_hay_evidencia(self):
        assert not nombre_con_evidencia("", CONOCIDAS, mirado=True)

    def test_sin_la_lista_no_se_le_quita_el_nombre_a_nadie(self):
        assert con_alguna_palabra_conocida("CEL ZAC", ())

    def test_una_letra_pegada_delante_no_la_hace_conocida(self):
        # «TOMAR» no es OMAR: la máquina cambia letras, no añade una delante.
        assert not con_alguna_palabra_conocida("TOMAR LIZ", frozenset({"OMAR"}))


def _lectura(nombre: str, **campos) -> _Lectura:
    return _Lectura(
        tramo=TramoDeActa(10, 10),
        acta=ActaDeConsejo(rotulo="ACTA DE GRADO", nombre=nombre, titulo="DOCTOR EN MEDICINA Y CIRUGIA", numero="7"),
        foliadas=[10],
        **campos,
    )


class TestElPdfDelActa:
    def test_el_nombre_de_la_relectura_sin_evidencia_no_nombra_el_pdf_y_va_a_revision(self):
        lectura = _lectura("CEL ZAC", nombre_de_la_relectura=True)
        fila = _fila_de_grado(lectura, archivo="LIBRO.pdf", carpeta="", ilegibles=[])
        assert fila.nombre_seguro is False
        assert lectura.revision_del_nombre["estado"] == "duda"
        assert lectura.revision_del_nombre["motivo"].startswith(NOMBRE_SIN_EVIDENCIA)
        assert any(NOMBRE_SIN_EVIDENCIA in aviso for aviso in fila.observaciones.split("; "))
        # Lo leído queda en su columna, para corregirlo en la Revisión.
        assert "CEL ZAC" in fila.nombre

    def test_el_que_la_revision_dio_por_confirmado_tampoco(self):
        # Una sola lectura no se contradice: el revisor lo daba por confirmado.
        lectura = _lectura(
            "PALOIA ZAC PESDO",
            nombre_dudoso=True,
            revision_del_nombre={"estado": "confirmado", "leido": "PALOIA ZAC PESDO"},
        )
        fila = _fila_de_grado(lectura, archivo="LIBRO.pdf", carpeta="", ilegibles=[])
        assert fila.nombre_seguro is False
        assert lectura.revision_del_nombre["estado"] == "duda"

    def test_un_nombre_de_verdad_nombra_el_pdf(self):
        fila = _fila_de_grado(_lectura("PEDRO MORA DIAZ", nombre_dudoso=True), archivo="LIBRO.pdf", carpeta="", ilegibles=[])
        assert fila.nombre_seguro is True
        assert NOMBRE_SIN_EVIDENCIA not in fila.observaciones

    def test_el_que_confirmo_la_ia_mirando_la_hoja_nombra_el_pdf(self):
        lectura = _lectura("CEL ZAC", nombre_de_la_relectura=True, nombre_mirado=True)
        fila = _fila_de_grado(lectura, archivo="LIBRO.pdf", carpeta="", ilegibles=[])
        assert fila.nombre_seguro is True

    def test_el_apellido_del_padron_es_evidencia(self):
        lectura = _lectura("ZOLTAN KRAWCZYK", nombre_dudoso=True, palabras_del_padron=frozenset({"KRAWCZYK"}))
        fila = _fila_de_grado(lectura, archivo="LIBRO.pdf", carpeta="", ilegibles=[])
        assert fila.nombre_seguro is True

    def test_el_leido_limpio_a_la_primera_nombra_el_pdf_aunque_no_este_en_la_lista(self):
        # A máquina con «Solo OCR»: a la lista le faltan muchos nombres de verdad.
        fila = _fila_de_grado(_lectura("ZOILO URQUIJO TUBARA"), archivo="LIBRO.pdf", carpeta="", ilegibles=[])
        assert fila.nombre_seguro is True
        assert NOMBRE_SIN_EVIDENCIA not in fila.observaciones
