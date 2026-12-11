"""Nada de «PAGINAS» en el nombre de un PDF de un libro de actas.

El operador, 2026-12-11, al revisar «prueba - PROCESADO»: 38 PDF llevaban
«PAGINAS n-n» (la portada, el mismo alumno examinado dos veces el mismo día,
las actas de consejo sin número). Las páginas del PDF no son un dato del papel:
lo que distingue a un PDF es lo que dice su papel. Si el papel no da nada, el
nombre queda como es y el PDF va a Revisión; el «NN_» lo hace único.

Datos inventados.
"""

from __future__ import annotations

from resolutions.application.agente_del_estandar import (
    asegurar_la_entrega,
    con_lo_del_papel,
)
from resolutions.domain.acta_grado import (
    asignatura_del_examen,
    nombre_de_lo_que_no_es_un_graduado,
)
from resolutions.domain.nombre_con_identificador import sin_paginas

LIBRO_DE_EXAMENES = "UPD0000003 EXAMENES SUPLETORIOS, REVISION Y REVALIDACION.pdf"


class TestSinPaginas:
    def test_quita_el_bloque_de_las_paginas(self):
        assert sin_paginas("ACTA DE CONSEJO DE FACULTAD - 03-10-1929 - PAGINAS 37-37") == (
            "ACTA DE CONSEJO DE FACULTAD - 03-10-1929"
        )
        assert sin_paginas("TOMAS LARA - DOCTOR EN MEDICINA - PAGINAS 1-2 - ANULADA") == (
            "TOMAS LARA - DOCTOR EN MEDICINA - ANULADA"
        )

    def test_sin_paginas_no_cambia_nada(self):
        assert sin_paginas("TOMAS LARA PINO - EXAMEN SUPLETORIO - 12-02-1946") == "TOMAS LARA PINO - EXAMEN SUPLETORIO - 12-02-1946"

    def test_la_fecha_con_rayas_no_es_una_pagina(self):
        assert sin_paginas("ACTA DE CONSEJO DE FACULTAD - 12-12-1990") == "ACTA DE CONSEJO DE FACULTAD - 12-12-1990"


class TestLaPortada:
    def test_la_primera_hoja_que_no_dice_que_es_es_la_portada(self):
        fila = {
            "acta": "CEREMONIA DE GRADO",
            "fecha": "N/A",
            "pagina_inicial": 1,
            "pagina_final": 1,
            "archivo": "UPD0000004 ACTAS DE GRADO 1958-1961-2.pdf",
        }
        assert nombre_de_lo_que_no_es_un_graduado(fila) == "PORTADA - UPD0000004 ACTAS DE GRADO 1958-1961-2"

    def test_otra_hoja_que_no_dice_que_es_no_es_portada(self):
        fila = {
            "acta": "CEREMONIA DE GRADO",
            "fecha": "N/A",
            "pagina_inicial": 40,
            "pagina_final": 40,
            "archivo": "UPD0000004 ACTAS DE GRADO 1958-1961-2.pdf",
        }
        assert not nombre_de_lo_que_no_es_un_graduado(fila).startswith("PORTADA")


class TestLaAsignaturaDelExamen:
    def test_la_lee_con_la_palabra_partida_por_el_renglon(self):
        texto = (
            "En Cartagena a (28) veintiocho de Febrero de 1946. Se constituyó el jurado con el fin de verificar "
            "el examen de Revalidación del curso de Bio-\nlogía General al alumno Tomas Lara P."
        )
        assert asignatura_del_examen(texto) == "BIOLOGIA GENERAL"

    def test_de_la_asignatura(self):
        assert asignatura_del_examen("Examen de Habilitación de la asignatura de Química Orgánica, presentado") == (
            "QUIMICA ORGANICA"
        )

    def test_el_acta_que_no_la_dice(self):
        assert asignatura_del_examen("se constituyó el jurado del examen final de grado del alumno") is None


class TestLosRepetidos:
    def test_la_asignatura_va_antes_de_la_fecha(self):
        assert con_lo_del_papel("TOMAS LARA - EXAMEN DE REVALIDACION - 28-02-1946", "DIBUJO ANATOMICO") == (
            "TOMAS LARA - EXAMEN DE REVALIDACION - DIBUJO ANATOMICO - 28-02-1946"
        )
        assert con_lo_del_papel("TOMAS LARA - EXAMEN DE REVALIDACION", "28-02-1946") == (
            "TOMAS LARA - EXAMEN DE REVALIDACION - 28-02-1946"
        )

    def test_el_mismo_alumno_el_mismo_dia_se_distingue_por_la_asignatura(self):
        nombres = ["TOMAS LARA PINO - EXAMEN DE REVALIDACION"] * 2
        asegurada = asegurar_la_entrega(
            nombres,
            paginas=[(223, 223), (224, 224)],
            de_grado=[True, True],
            documento=LIBRO_DE_EXAMENES,
            del_papel=[["28-02-1946", "BIOLOGIA GENERAL"], ["28-02-1946", "DIBUJO ANATOMICO"]],
        )
        assert list(asegurada.nombres) == [
            "TOMAS LARA PINO - EXAMEN DE REVALIDACION - BIOLOGIA GENERAL - 28-02-1946",
            "TOMAS LARA PINO - EXAMEN DE REVALIDACION - DIBUJO ANATOMICO - 28-02-1946",
        ]
        assert not any("PAGINAS" in nombre for nombre in asegurada.nombres)

    def test_lo_que_el_papel_no_distingue_va_a_revision_sin_paginas(self):
        """La misma hoja escaneada dos veces: el mismo alumno, el mismo día y nada más."""
        nombres = ["TOMAS LARA PINO - DOCTOR EN MEDICINA Y CIRUGIA - 27-08-1958 - PAGINAS 71-71"] * 2
        asegurada = asegurar_la_entrega(
            nombres,
            paginas=[(71, 71), (73, 73)],
            de_grado=[True, True],
            titulos=["DOCTOR EN MEDICINA Y CIRUGIA"] * 2,
            del_papel=[["27-08-1958"], ["27-08-1958"]],
        )
        assert list(asegurada.nombres) == ["TOMAS LARA PINO - DOCTOR EN MEDICINA Y CIRUGIA - 27-08-1958"] * 2
        assert asegurada.cumplimiento.cumplen == 0
        assert all(
            "otro PDF del libro se llama igual" in motivos for motivos in asegurada.cumplimiento.faltas.values()
        )
