"""El libro de exámenes anuales de 1912-1926 y lo que el agente del estándar ya no deja pasar (2026-12-07).

El operador, de UPD3859682 «EXAMENES ANUALES Y PREPARATORIOS DE GRADOS
1912-1926»: «lleva una fila por acta, por documento», y «todo bajo un estándar
de calidad, necesito todo asegurado de que no se escape algún error». Cada acta
examina a un curso entero, asignatura por asignatura, con la lista de los
alumnos y su nota. Las hojas de estas pruebas siguen las del libro (págs. 20,
90, 180 y 260), con todos los nombres inventados.
"""

from __future__ import annotations

import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

#: «… con el fin de verificar los exámenes anuales reglamentarios de los cursos…» (pág. 260, 1925).
_DE_1925 = (
    "En la ciudad de Cartagena a los veintinueve dias del mes de Octubre de 1925, se constituyo en la Facultad "
    "de Medicina y Ciencias Naturales el Jurado de Examinadores No 4 compuesto de los Profesores Dres. Pedro Mora, "
    "Luis Rivas y Ana Gil, presidido por el primero, con el fin de verificar los examenes anuales reglamentarios "
    "de los cursos que han sido designados a este Jurado.\nAbierta la sesion, se dio principio al acto con el "
    "examen de la asignatura de Patologia General. Cada uno de los alumnos inscritos en el curso insaculo uno de "
    "los numeros del programa correspondiente y sobre el diserto por el termino reglamentario.\n"
    "Patologia General\n(Prof. Dr. Pedro Mora)\nAlumnos inscritos: Calificaciones:\n"
    "Arias Tomas Tres (3) pasable\nCogollo Duque Abel Cinco (5) Muy bien\nGomez Dario Dos (2) aplazado\n"
)
#: «El día 4 de Noviembre de mil novecientos doce … el Jurado que ha de examinar a
#: los alumnos de tercer y cuarto año» (pág. 20, 1912), con las cuestiones y la
#: tabla «cuatro 4 ap. plenamente» (pág. 180).
_DE_1912 = (
    "El dia 4 de Noviembre de mil novecientos doce a las 7 p.m. se reunieron en la Policlinica los senores "
    "doctores Pedro Mora (Presidente), Luis Rivas y Ana Gil con el objeto de constituir el Jurado que ha de "
    "examinar a los alumnos de tercer y cuarto ano de la Facultad de Medicina.\nInstalado el Jurado se resolvio "
    "a senalar las cuestiones que han de servir para el examen del siguiente modo:\nDiseccion 3o\n"
    "1. Direccion y preparacion del cerebro\n2. Triangulo de Scarpa\nHigiene\n"
    "Vega Dario cuatro 4 ap. plenamente\nLara Tomas cuatro 4 ap. plenamente\nPino Abel tres 3 aprobado\n"
)
_LIBRO = "UPD0000003 EXAMENES ANUALES Y PREPARATORIOS DE GRADOS 1912-1926.pdf"


def _el_libro(libro: str = _LIBRO):
    from test_acta_consejo import Fuente

    from resolutions.application.acta_consejo import GRADO, InventariarActa

    return InventariarActa(perfil=GRADO).execute(Fuente([_DE_1925, _DE_1912]), document_name=libro)


class TestElExamenAnual:
    def test_el_acta_dice_que_es_el_anual(self):
        from resolutions.domain.acta_grado import EXAMEN_ANUAL, examen_antiguo

        assert examen_antiguo(_DE_1925)[1] == EXAMEN_ANUAL

    def test_el_de_1912_por_el_curso_que_examina(self):
        from resolutions.domain.acta_grado import EXAMEN_ANUAL, examen_antiguo

        assert examen_antiguo(_DE_1912)[1] == EXAMEN_ANUAL

    def test_el_preparatorio_de_un_curso_sigue_siendo_preparatorio(self):
        """«los exámenes preparatorios de cuarto año» de 1913 (UPD3859683) no es el anual."""
        from resolutions.domain.acta_grado import EXAMEN_ANUAL, examen_antiguo

        hoja = (
            "En la ciudad de Cartagena, a los cinco dias del mes de Abril de 1913, se constituyo el Jurado de examen "
            "para practicar los examenes preparatorios de los alumnos de cuarto año de la Facultad."
        )
        assert examen_antiguo(hoja)[1] != EXAMEN_ANUAL

    def test_el_examen_anual_del_grado_de_un_alumno_no_es_el_anual(self):
        """«el cuarto examen anual del Grado del Alumno …» es su preparatorio (UPD3859683, hoja 92)."""
        from resolutions.domain.acta_grado import EXAMEN_ANUAL, examen_antiguo

        hoja = (
            "En la ciudad de Cartagena a los tres dias del mes de Septiembre de 1917, se reunio el Jurado compuesto "
            "de los Doctores Pedro Mora, Luis Rivas y Ana Gil, presidido por el primero, con el fin de practicar el "
            "cuarto examen anual del Grado del Alumno Abel Pino C.\nLas materias de examen fueron las siguientes:"
        )
        assert examen_antiguo(hoja)[1] != EXAMEN_ANUAL

    def test_el_libro_que_trae_de_los_dos_no_adivina(self):
        from resolutions.domain.acta_grado import (
            EXAMEN_ANUAL,
            EXAMENES_ANUALES_Y_PREPARATORIOS,
            examen_del_libro,
        )

        # Lo que dice el lomo, nunca «EXAMEN DE GRADO» (el operador, 2026-12-07).
        assert examen_del_libro(_LIBRO) == EXAMENES_ANUALES_Y_PREPARATORIOS
        assert examen_del_libro("UPD0000005 EXAMENES ANUALES 1912-1920.pdf") == EXAMEN_ANUAL
        assert examen_del_libro("UPD0000006 EXAMENES PREPARATORIOS DE GRADO.pdf") == "EXAMEN PREPARATORIO"

    def test_la_hoja_de_1912_abre_un_acta(self):
        from resolutions.domain.acta_grado import GRADUADO, clase_de_hoja

        assert clase_de_hoja(_DE_1912) == GRADUADO

    def test_la_fecha_de_el_dia(self):
        from datetime import date

        from resolutions.domain.acta_grado import fecha_de_grado

        assert fecha_de_grado(_DE_1912) == date(1912, 11, 4)
        assert fecha_de_grado("El dia 4 de Noviembre de 1925 se reunieron") == date(1925, 11, 4)
        # La hora de la cuestión no es una fecha.
        assert fecha_de_grado("Para el dia 5 de 9 a 12") is None

    def test_la_tabla_con_la_nota_en_letras(self):
        from resolutions.domain.acta_grado import alumnos_de_la_tabla_de_notas

        assert alumnos_de_la_tabla_de_notas(_DE_1912) == ["VEGA DARIO", "LARA TOMAS", "PINO ABEL"]
        assert alumnos_de_la_tabla_de_notas("Luis C. Rivas 5 Cinco\nAbel Pino 5 cinco\n") == [
            "LUIS C RIVAS",
            "ABEL PINO",
        ]

    def test_los_examenes_de_un_curso_son_de_varios(self):
        from resolutions.domain.nombres import habla_de_varios_alumnos

        assert habla_de_varios_alumnos(_DE_1912)
        assert habla_de_varios_alumnos("Alumnos inscritos: Calificaciones:")
        assert not habla_de_varios_alumnos("el examen del alumno Tomas Lara en presencia de los alumnos")


class TestUnaFilaPorActa:
    def test_cada_acta_su_pdf_y_una_fila(self):
        from resolutions.application.acta_consejo import nombre_de_la_sesion

        outcome = _el_libro()
        assert [sesion.nombre for sesion in outcome.sesiones] == [
            "EXAMEN ANUAL VARIOS ESTUDIANTES - ARIAS TOMAS",
            "EXAMEN ANUAL VARIOS ESTUDIANTES - VEGA DARIO",
        ]
        assert len(outcome.filas) == 2 and all(fila.del_acta_entera for fila in outcome.filas)
        assert [fila.fecha for fila in outcome.filas] == ["29-10-1925", "04-11-1912"]
        assert [nombre_de_la_sesion(fila) for fila in outcome.filas] == [s.nombre for s in outcome.sesiones]
        # La nota dice a quiénes examina, y no lo que es sólo del primero.
        assert "acta de 3 alumnos: VEGA DARIO, LARA TOMAS, PINO ABEL" in outcome.filas[1].observaciones

    def test_el_fuid_dice_lo_mismo_que_el_pdf(self):
        from resolutions.adapters.fuid_actas_de_grado import fila_del_fuid
        from resolutions.application.acta_consejo import resultado_de_cada_acta

        outcome = _el_libro()
        salidas = [f"x/{sesion.orden:02d}_{sesion.nombre}.pdf" for sesion in outcome.sesiones]
        for dividida in (True, False):
            filas = resultado_de_cada_acta(outcome.filas, salidas if dividida else None, pidio_dividir=dividida)
            asuntos = [fila_del_fuid(asdict(fila)).asunto for fila in filas]
            assert asuntos == [sesion.nombre for sesion in outcome.sesiones], dividida
            # Sin cédula: el acta examina a todo un curso.
            assert all(fila_del_fuid(asdict(fila)).consecutivo_final == "N/A" for fila in filas)

    def test_los_demas_libros_siguen_con_una_fila_por_alumno(self):
        """La decisión es de este libro: el de preparatorios colectivos (UPD3859683) sigue por alumno."""
        outcome = _el_libro("UPD0000004 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf")
        assert len(outcome.filas) == 6 and not any(fila.del_acta_entera for fila in outcome.filas)

    def test_que_libro_lleva_una_fila_por_acta(self):
        from resolutions.domain.acta_grado import una_fila_por_acta

        assert una_fila_por_acta(_LIBRO)
        assert not una_fila_por_acta("UPD0000004 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf")


class TestElAgenteNoDejaPasar:
    """Lo que la entrega de UPD3859683 del 2026-12-04 traía y el agente daba por bueno."""

    def test_una_cuestion_del_examen_no_es_un_alumno(self):
        from resolutions.domain.estandar_de_nombres import (
            ALUMNO_NO_CREIBLE,
            faltas_del_nombre,
        )

        for tema in (
            "ORGANOS DE LA FECUNDACION",
            "CLASIFICACION DE LAS GLANDULAS",
            "BACILO DE KOCH CARACTERES GENERALES",
            "REGION DE LA PLANTA DEL PIE",
            "SECCIONES NERVIOSAS NEURITIS QUIRURGICA",
            "GONDREI Y ANATRE",
        ):
            faltas = faltas_del_nombre(f"PRIMER PREPARATORIO VARIOS ESTUDIANTES - {tema}", de_grado=True)
            assert [falta.regla for falta in faltas] == [ALUMNO_NO_CREIBLE], tema

    def test_los_alumnos_de_verdad_siguen_cumpliendo(self):
        from resolutions.domain.estandar_de_nombres import faltas_del_nombre

        for nombre in (
            "TOMAS PEREZ Y PEREZ - CUARTO PREPARATORIO",
            "PRIMER PREPARATORIO VARIOS ESTUDIANTES - ABEL DE LA ROSA",
            "MARIA CONCEPCION LARA - SEGUNDO PREPARATORIO",
            "EXAMEN ANUAL VARIOS ESTUDIANTES - DARIO VEGA",
        ):
            assert faltas_del_nombre(nombre, de_grado=True) == [], nombre

    def test_la_fecha_fuera_de_los_anios_del_libro(self):
        """«SEGUNDO PREPARATORIO - 13-05-1904» en el libro de 1913-1928: el papel dice 1924 (pág. 232)."""
        from resolutions.domain.estandar_de_nombres import (
            FECHA_FUERA_DEL_LIBRO,
            faltas_del_nombre,
        )

        fuera = faltas_del_nombre("SEGUNDO PREPARATORIO - 13-05-1904 - PAGINAS 232-232", de_grado=True, anios=(1913, 1928))
        assert FECHA_FUERA_DEL_LIBRO in [falta.regla for falta in fuera]
        # Un año de holgura: el libro puede cerrar en enero del siguiente.
        for fecha in ("10-01-1929", "15-12-1912", "05-04-1920"):
            dentro = faltas_del_nombre(f"SEGUNDO PREPARATORIO - {fecha} - PAGINAS 2-2", de_grado=True, anios=(1913, 1928))
            assert FECHA_FUERA_DEL_LIBRO not in [falta.regla for falta in dentro], fecha
        # Sin los años del libro no se mide.
        assert FECHA_FUERA_DEL_LIBRO not in [
            falta.regla for falta in faltas_del_nombre("SEGUNDO PREPARATORIO - 13-05-1904", de_grado=True)
        ]

    def test_el_agente_lo_dice_en_la_entrega(self):
        from resolutions.application.agente_del_estandar import asegurar_la_entrega

        asegurada = asegurar_la_entrega(
            ["SEGUNDO PREPARATORIO - 13-05-1904 - PAGINAS 3-3", "ABEL PINO - CUARTO PREPARATORIO"],
            paginas=[(3, 3), (4, 4)],
            de_grado=[True, True],
            anios=(1913, 1928),
        )
        assert asegurada.cumplimiento.por_regla.get("fecha fuera del libro") == 1

    def test_una_cuestion_no_es_el_nombre_de_una_persona(self):
        from resolutions.domain.acta_grado import es_nombre_de_persona

        assert not es_nombre_de_persona("ORGANOS DE LA FECUNDACION")
        assert not es_nombre_de_persona("CONMEMORACION DE LA REFUNDACION DEL MUNICIPIO")
        assert es_nombre_de_persona("MARIA CONCEPCION LARA")
        assert es_nombre_de_persona("ABEL DE LA ROSA PINO")
