"""El nombre del alumno en el acta de un solo alumno, y el acta de varios (2026-12-01).

El operador: «que el bot sepa cuándo un documento está dedicado a un solo
estudiante y cuándo no… y cuando sepa que está el nombre, que se obligue», y
«cuando esté dedicado a un solo estudiante, asegúrate de que el nombre del PDF
lleve el nombre del estudiante». Ningún inventario del cliente sirve de
referencia. Todos los nombres de estas pruebas son inventados.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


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
        # A la IA no se le pide el nombre de un solo alumno: el acta es de varios.
        assert not any("Ninguna lectura del OCR" in pregunta for pregunta in juez.preguntas)
        primera = outcome.filas[0]
        assert "acta de varios alumnos (TOMAS LARA; COSME R VILLAR; ABEL PINO; DARIO VEGA V)" in primera.observaciones
        assert "no se pudo leer el nombre del alumno" not in primera.observaciones

    def test_un_pdf_del_acta_y_una_sola_fila(self):
        """La regla del operador del 2026-11-30: el PDF por el acta y el examen; el FUID, una fila por alumno."""
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import (
            GRADO,
            InventariarActa,
            nombre_de_la_sesion,
        )

        outcome = InventariarActa(perfil=GRADO).execute(
            Fuente([_DE_VARIOS]), document_name="UPD0000002 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf"
        )
        # Un PDF y una fila (2026-12-10): la del acta entera, con los folios, y
        # la nota dice a quiénes examina.
        assert [fila.nombre for fila in outcome.filas] == ["TOMAS LARA"]
        assert "acta de 4 alumnos: TOMAS LARA, COSME VILLAR, ABEL PINO, DARIO VEGA" in outcome.filas[0].observaciones
        assert {fila.titulo for fila in outcome.filas} == {"PRIMER PREPARATORIO"}
        assert {nombre_de_la_sesion(fila) for fila in outcome.filas} == {"PRIMER PREPARATORIO VARIOS ESTUDIANTES - TOMAS LARA"}
        assert [fila.folios_en for fila in outcome.filas] == [""]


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

    def test_el_de_varios_lleva_su_tipo_y_el_primer_alumno(self):
        """El operador, 2026-12-02: «el consecutivo, tipo de archivo estandarizado y el nombre del primer estudiante»."""
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import (
            GRADO,
            InventariarActa,
            nombre_de_la_sesion,
        )

        outcome = InventariarActa(perfil=GRADO).execute(
            Fuente([_DE_VARIOS]), document_name="UPD0000002 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf"
        )
        assert nombre_de_la_sesion(outcome.filas[0]) == "PRIMER PREPARATORIO VARIOS ESTUDIANTES - TOMAS LARA"
        # Y una sola fila, la del acta: una fila por PDF (2026-12-10).
        assert len(outcome.filas) == 1 and outcome.filas[0].del_acta_entera


class TestElNombreArribaYEnLaFrase:
    """El examen manuscrito de 1926: el nombre arriba, con «(5º Preparatorio)», y en «…de grado del alumno N.» (2026-12-01)."""

    _HOJA = (
        "Tomás Mª Quijano I.\n(5º Preparatorio)\n1\nEn la ciudad de Cartagena, a los veinticuatro días del mes de Febrero "
        "de mil novecientos veintiséis (1926), se constituyó en la Sala de Conferencias del Hospital Santa Clara el Consejo "
        "Examinador designado por el Rectorado de la Facultad, con el fin de practicar el quinto examen preparatorio de "
        "grado del alumno Tomás Mª Quijano I.\nEl Consejo Examinador fue constituido por los siguientes Profesores de la "
        "Facultad: doctores Pedro Mora, quien lo presidió, Luis Rivas y Ana Gil.\nDeclarada abierta la sesión por la "
        "presidencia, fue examinado dicho alumno en las asignaturas correspondientes al examen mencionado. El Consejo, en "
        "sesión privada, acordó la calificación: Tres (3), con lo cual se dió por terminada la sesión.\nEn testimonio de "
        "todo lo consignado en la presente acta, es firmada por todos los que en ella han intervenido.\nEl Presidente,"
    )

    def test_es_de_un_solo_alumno_y_lleva_su_nombre_y_su_fecha(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa
        from resolutions.domain.nombres import habla_de_un_solo_alumno, zona_del_nombre

        assert habla_de_un_solo_alumno(self._HOJA)
        assert zona_del_nombre(self._HOJA) == "TOMAS M QUIJANO I"
        outcome = InventariarActa(perfil=GRADO).execute(
            Fuente([self._HOJA]), document_name="UPD0000003 EXAMENES PREPARATORIOS DE GRADO 1926.pdf"
        )
        (fila,) = outcome.filas
        assert "QUIJANO" in fila.nombre and fila.nombre.startswith("TOMAS") and fila.nombre_seguro
        assert fila.fecha == "24-02-1926"


class TestElRenglonDelFormatoManda:
    """La Forma F3-19 dice dónde va el nombre: lo que la IA lee en ese renglón manda sobre lo leído en otra parte (2026-12-01)."""

    def test_la_lectura_de_otra_parte_de_la_hoja_cede_ante_el_renglon(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa
        from resolutions.domain.formulario import Trozo

        class ConFormulario(Fuente):
            def trozos_of(self, pagina):
                return [Trozo("Alumno", 245, 370, 290, 384, "f|0")]

            def size_of(self, pagina):
                return 600.0, 950.0

        hoja = _F3_19.replace("del Alumno\n", "del Alumno MOCHA EAT LETO FE\n")
        juez = _Juez("TEODORO VILLAR MOYA")
        outcome = InventariarActa(perfil=GRADO, juez_del_nombre=juez).execute(
            ConFormulario([hoja]), document_name="UPD0000001 ACTAS DE GRADO 1961.pdf"
        )
        (fila,) = outcome.filas
        assert fila.nombre == "TEODORO VILLAR MOYA" and fila.nombre_seguro
        assert fila.revision_del_nombre["estado"] == "duda"
        assert "renglón del alumno" in fila.revision_del_nombre["motivo"]

    def test_sin_formato_no_manda(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        hoja = _F3_19.replace("del Alumno\n", "del Alumno MOCHA EAT LETO FE\n")
        outcome = InventariarActa(perfil=GRADO, juez_del_nombre=_Juez("TEODORO VILLAR MOYA")).execute(
            Fuente([hoja]), document_name="UPD0000001 ACTAS DE GRADO 1961.pdf"
        )
        assert outcome.filas[0].nombre != "TEODORO VILLAR MOYA"


class TestElExamenQueNombraConSr:
    """«puedes también filtrar por la palabra alumno, o Sr.» (el operador, 2026-12-01): el examen del Sr. N. es de un solo alumno."""

    def test_el_examen_del_senor_es_de_un_solo_alumno(self):
        from resolutions.domain.nombres import habla_de_un_solo_alumno

        assert habla_de_un_solo_alumno("con el fin de verificar el primer examen de grado del Sr. Teodoro M. Quijano V.")
        assert habla_de_un_solo_alumno("Declarado abierto el acto fue llamado a examen el Senor Villar y este contesto")

    def test_el_senor_del_cargo_y_la_lista_no(self):
        from resolutions.domain.nombres import habla_de_un_solo_alumno

        assert not habla_de_un_solo_alumno("el examen final de grado; presidio el Sr. Presidente de Tesis")
        assert not habla_de_un_solo_alumno("presentados por los alumnos Tomas Lara, Abel Pino y Dario Vega en el examen del Sr. Lara")


class TestLaRevisionDiceElMotivo:
    """Lo que dice la Revisión de un acta de un solo alumno sin nombre: su motivo, no uno genérico (2026-12-01)."""

    def test_el_motivo_del_acta_de_un_solo_alumno_llega_a_la_revision(self):
        from dataclasses import asdict

        from resolutions.api.routers.datos import datos_por_revisar

        fila = _del_formato()
        datos = datos_por_revisar({"inventario_actas": [asdict(fila)], "review_queue": []})
        (del_nombre,) = [dato for dato in datos if dato["campo"] == "nombre"]
        assert del_nombre["motivo"].startswith("acta de un solo alumno")


class TestLaIaDelActaTieneSusInstrucciones:
    """La IA que mira el nombre del acta lo escribe en el orden del papel, no con los apellidos primero (2026-12-01)."""

    def test_el_worker_le_pasa_las_instrucciones_del_acta(self):
        from resolutions.api.worker import inventario
        from resolutions.domain.acta_grado import (
            INSTRUCCIONES_PARA_MIRAR_EL_NOMBRE_DEL_ACTA,
        )

        pedidas = []

        class Taller:
            def juez_del_nombre(self, instrucciones=None):
                pedidas.append(instrucciones)
                return "juez"

        assert inventario._juez_del_nombre(Taller()) == "juez"
        assert pedidas == [INSTRUCCIONES_PARA_MIRAR_EL_NOMBRE_DEL_ACTA]

    def test_las_instrucciones_piden_el_orden_del_papel_y_ninguno(self):
        from resolutions.domain.acta_grado import (
            INSTRUCCIONES_PARA_MIRAR_EL_NOMBRE_DEL_ACTA as instrucciones,
        )

        assert "mismo orden del papel" in instrucciones and "NINGUNO" in instrucciones
        assert "inventario" not in instrucciones


class TestLoMedidoEnElPapelDe1913a1928:
    """Lo que el papel de los preparatorios 1913-1928 enseñó (UPD3859683, 2026-12-02). Nombres inventados."""

    def test_el_plural_suelto_no_anula_al_alumno(self):
        from resolutions.domain.nombres import habla_de_un_solo_alumno

        texto = (
            "con el fin de practicar el primer preparatorio de grado del alumno Tomas Lara R. El Jurado fue presidido. "
            "Declarado abierto el examen fueron distribuidas entre los alumnos las siguientes cuestiones."
        )
        assert habla_de_un_solo_alumno(texto)

    def test_la_lista_con_su_numero_y_la_de_apellidos(self):
        from resolutions.domain.nombres import alumnos_de_varios

        assert alumnos_de_varios("el Cuarto de grado de los Tres alumnos Abel Pino. Juan A. Vega y Dario Mora. Presidido el Jurado") == [
            "ABEL PINO",
            "JUAN A VEGA",
            "DARIO MORA",
        ]
        assert alumnos_de_varios("calificar los trabajos presentados por los alumnos Vega, Pino, Lara y Mora, en el 5º preparatorio") == [
            "VEGA",
            "PINO",
            "LARA",
            "MORA",
        ]
        lista = alumnos_de_varios("de los alumnos Tomas Lara y Abel Pino. A la 1 p.m. se declaró abierto el examen")
        assert lista == ["TOMAS LARA", "ABEL PINO"]

    def test_lo_que_sigue_en_minuscula_no_es_un_alumno(self):
        from resolutions.domain.nombres import alumnos_de_varios

        assert alumnos_de_varios("se dio a los alumnos examinando las siguientes cuestiones, aprobadas por el Jurado") == []

    def test_el_nombre_se_corta_donde_abre_la_frase_de_despues(self):
        from resolutions.domain.nombres import zona_del_nombre

        assert zona_del_nombre("del alumno Tomas C. de la Vega.  Señalado abierto el Jurado se dio") == "TOMAS C DE LA VEGA"
        assert zona_del_nombre("preparatorio de grado del alumno Abel Pino Seclarado abierto el acto") == "ABEL PINO"
        assert zona_del_nombre("preparatorio de grado del alumno Abel Pino Abirto el acto se presento") == "ABEL PINO"

    def test_el_senor_del_presidente_o_del_profesor_no_es_el_alumno(self):
        from resolutions.domain.nombres import zona_del_nombre

        assert zona_del_nombre("Declarado abierto el acto por el Sr Presi- dente Sr J. M. Rivas, que examino") is None
        assert zona_del_nombre("El Jurado fue presidido por el Sr. Dr. L. A. Rivas, Presidente de la Facultad.") is None


class TestElRenglonDeLaFormaF319AunquePiseLaLetra:
    """La letra a mano pisa el rótulo «Alumno» y la capa lo trae roto (3700 y 3684, 2026-12-02)."""

    def test_el_rotulo_roto_se_reconoce_y_el_plural_no(self):
        from resolutions.application.acta_consejo import _es_el_rotulo_del_alumno

        for roto in ("Alumno", "Alumno__", "Alumno^£;;^^^^", "Alumn", "Alumnc", "del,^lumno", "AlumnoVÜT]^"):
            assert _es_el_rotulo_del_alumno(roto), roto
        for otro in ("alumnos", "aluiunos", "Presidió", "Grado"):
            assert not _es_el_rotulo_del_alumno(otro), otro

    def test_sin_rotulo_el_renglon_de_practicar(self):
        from resolutions.application.acta_consejo import _banda_del_alumno
        from resolutions.domain.formulario import Trozo

        trozos = [
            Trozo("practicar", 123, 377, 163, 389, "f|0"),
            Trozo("el examen final de", 166, 377, 270, 389, "f|0"),
            Trozo("Grado'^^", 275, 376, 328, 388, "f|0"),
            Trozo("Presidió", 123, 400, 159, 412, "f|0"),
            # El de más abajo: «examinaron al alumno en la mencionada Tesis».
            Trozo("7on^alumno", 227, 537, 280, 549, "f|0"),
        ]
        banda = _banda_del_alumno(trozos, 692.0, 953.0)
        assert banda is not None and banda.y0 < 377 / 953 < banda.y1 < 420 / 953 and 0.35 < banda.x0 < 0.42

    def test_la_lista_tras_los_dos_puntos(self):
        from resolutions.domain.nombres import alumnos_de_varios

        texto = "el examen de Habilitacion de los alumnos: Tomas Lara, Abel Pino, Dario Vega. El Jurado quedo integrado"
        assert alumnos_de_varios(texto) == ["TOMAS LARA", "ABEL PINO", "DARIO VEGA"]

    def test_el_examen_de_los_alumnos_de_un_curso_es_de_varios(self):
        from resolutions.domain.nombres import (
            habla_de_un_solo_alumno,
            habla_de_varios_alumnos,
        )

        texto = "para verificar el examen Supletorio de los alumnos de Biologia. El Consejo fue integrado por los Profesores"
        assert habla_de_varios_alumnos(texto) and not habla_de_un_solo_alumno(texto)
        uno = "el examen del alumno Tomas Lara. Terminado el examen se leyo la nota en presencia de los alumnos."
        assert not habla_de_varios_alumnos(uno) and habla_de_un_solo_alumno(uno)


class TestElLibroDeExamenesSupletorios:
    """El libro de exámenes supletorios, de habilitación y de revalidación de 1926-1946 (el operador, 2026-12-03).

    «Donde dice la etiqueta alumno es donde está el nombre, o las otras páginas
    que lo tienen en la parte superior». Y «no necesito nombres genéricos».
    Todos los nombres son inventados.
    """

    _CON_ANIO_ESCOLAR = (
        "AÑO ESCOLAR 1936\n210\nEn la ciudad de Cartagena, a veintinueve de febrero de 1936, se reunieron en el Salón de "
        "la Rectoría de la Facultad de Medicina el Consejo Examinador designado por el Presidente de la Facultad, con el "
        "fin de practicar el Examen Supletorio del Alumnio señor Ramiro T. Quevedo, de los cursos correspondientes al año "
        "premédico.\nEl Consejo Examinador fue integrado por los Profesores doctores Pedro Mora y Luis Rivas."
    )

    def test_la_etiqueta_alumno_mal_leida_sigue_marcando_el_nombre(self):
        from resolutions.domain.acta_grado import _alumno_del_texto

        # Sin la inicial suelta, como todos los nombres del libro.
        assert _alumno_del_texto(self._CON_ANIO_ESCOLAR) == "RAMIRO QUEVEDO"

    def test_el_anio_escolar_de_arriba_no_es_un_nombre(self):
        from resolutions.domain.acta_grado import (
            _nombre_de_arriba,
            es_nombre_de_persona,
        )

        assert not es_nombre_de_persona("ANO ESCOLAR")
        assert not es_nombre_de_persona("TODOS LOS TRABAJOS PROPUESTOS")
        assert not es_nombre_de_persona("AGENTE OFICIAL")
        assert _nombre_de_arriba(self._CON_ANIO_ESCOLAR) is None

    def test_el_nombre_de_arriba_y_el_de_alumno(self):
        from resolutions.domain.acta_grado import leer_acta_de_grado

        hoja = (
            "- 1938 -\n- Ramiro T. Quevedo -\n4/V\nEn la ciudad de Cartagena, a los ocho (8) días del año de mil "
            "novecientos treinta y ocho (1938), se constituyó en la Facultad de Medicina el Consejo Examinador designado "
            "para practicar el examen supletorio del alumno Ramiro T. Quevedo en el curso de Bacteriología.\nEl Consejo "
            "Examinador fue integrado por los Profesores doctores Pedro Mora, Decano, quien lo presidió, y Luis Rivas."
        )
        assert "QUEVEDO" in (leer_acta_de_grado([hoja]).nombre or "")

    def test_el_acta_que_no_dice_alumno_tambien_busca_su_nombre(self):
        """Sin nombre, su PDF sería genérico: la IA mira el renglón aunque el acta no se reconozca como de un alumno."""
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        sin_alumno = _F3_19.replace("practicar el examen final de Grado del Alumno", "practicar el examen final de Grado de")
        juez = _Juez("TEODORO VILLAR MOYA")
        outcome = InventariarActa(perfil=GRADO, juez_del_nombre=juez).execute(
            Fuente([sin_alumno]), document_name="UPD0000001 ACTAS DE GRADO 1961.pdf"
        )
        (fila,) = outcome.filas
        assert any("Ninguna lectura del OCR" in pregunta for pregunta in juez.preguntas)
        assert fila.nombre == "TEODORO VILLAR MOYA" and fila.nombre_seguro
        assert fila.revision_del_nombre["estado"] == "duda"

    def test_la_tabla_con_la_nota_entera_tras_su_raya(self):
        """«Apellido Nombre - 5 -» y «- no se examinó -» también son renglones de la tabla (UPD3859689 pág. 15)."""
        from resolutions.domain.acta_grado import alumnos_de_la_tabla_de_notas

        hoja = (
            "En la ciudad de Cartagena, a los treinta días de enero de 1943, se reunió el Consejo Examinador para "
            "practicar el examen supletorio de los alumnos de Biología, con el resultado final siguiente:\n"
            "Quevedo Ramiro - 4,50 -\nVillar Teodoro - 5 -\nMoya Paz Andrés - 3 -\nRivas Luis - no se examinó -\n"
            "Mora Pedro - 4\nPara constancia se firma."
        )
        assert alumnos_de_la_tabla_de_notas(hoja) == [
            "QUEVEDO RAMIRO", "VILLAR TEODORO", "MOYA PAZ ANDRÉS", "RIVAS LUIS", "MORA PEDRO",
        ]  # fmt: skip

    def test_olivar_es_un_apellido_aunque_acabe_como_bolivar(self):
        from resolutions.domain.acta_grado import _alumno_del_texto, es_palabra_del_papel

        hoja = (
            "En la ciudad de Cartagena, a los seis (6) días del mes de octubre de mil novecientos veintiocho (1928), "
            "se constituyó en el Salón de Grados de la Facultad\nde Medicina, el Consejo Examinador con el fin de "
            "practicar el Examen\nde Habilitación del Alumno Ramiro\nOlivar C. en el Curso de Higiene."
        )
        assert _alumno_del_texto(hoja) == "RAMIRO OLIVAR"
        assert es_palabra_del_papel("LIVAR")  # el trozo de Bo- livar sigue siendo del membrete

    def test_las_composiciones_y_la_fecha_no_son_renglones_con_nota(self):
        """«Aprobadas las composiciones números 4, 6, 7» y «febrero de 1. 9. 45» parecen un nombre con su nota."""
        from resolutions.domain.acta_grado import alumnos_de_la_tabla_de_notas

        hoja = (
            "En Cartagena, a los 24 días del mes de febrero de 1. 9. 31, se constituyó el Tribunal Examinador.\n"
            "Aplicadas las composiciones números 4, 6, 7 y 9, correspondientes a los aspirantes.\n"
            "Aprobadas las composiciones números 2, 3 y 5."
        )
        assert alumnos_de_la_tabla_de_notas(hoja) == []


class TestLosTiposDelLibroDeExamenes:
    """Cada acta del libro de 1926-1946 con su tipo aunque el OCR rompa la apertura o el tipo (2026-12-03).

    Lo que quedaba genérico en la repetición de UPD3859689: actas sin tipo, de
    varios sin reconocer o con «DOCTOR EN ODONTOLOGIA» por tipo. Todos los
    nombres son inventados.
    """

    def test_la_apertura_sin_ciudad_tambien_abre_el_acta(self):
        """«En Cátedra, a los seis (6) días del mes de…»: el OCR se comió «Cartagena» (págs. 143 y 148)."""
        from resolutions.domain.acta_grado import examen_antiguo

        hoja = (
            "En Cátedra, a los seis (6) días del mes de mayo de 1941, se reunió el Jurado Examinador para "
            "practicar el examen de habilitación del alumno Ramiro Quevedo C. en el curso de Fisiología."
        )
        nombre, tipo = examen_antiguo(hoja)
        assert tipo == "EXAMEN DE HABILITACION"
        assert "QUEVEDO" in (nombre or "")

    def test_el_tipo_mal_leido_y_los_alumnos_examinados(self):
        """«justificar el número de "Habitación"» y «fue un examinador de los alumnos» (pág. 178)."""
        from resolutions.domain.acta_grado import examen_antiguo
        from resolutions.domain.nombres import habla_de_varios_alumnos

        hoja = (
            'En Cartagena a los seis (6) días del mes de Enero de 1945, se reunió el Jurado Examinador con el fin de '
            'justificar el número de "Habitación" de los Cursos de Anatomía Descriptiva. Declarada abierta la sesión '
            "fue un examinador de los alumnos en la asignatura mencionada."
        )
        assert examen_antiguo(hoja)[1] == "EXAMEN DE HABILITACION"
        assert habla_de_varios_alumnos(hoja)

    def test_los_examenes_en_plural_son_de_varios(self):
        from resolutions.domain.acta_grado import examen_antiguo
        from resolutions.domain.nombres import habla_de_varios_alumnos

        hoja = (
            "En la ciudad de Cartagena, a los diez días del mes de marzo de 1940, se reunió el Jurado Examinador "
            "para practicar los exámenes de habilitación en los cursos de Química, y fueron examinados los alumnos "
            "que a continuación se expresan."
        )
        assert examen_antiguo(hoja)[1] == "EXAMEN DE HABILITACION"
        assert habla_de_varios_alumnos(hoja)

    def test_los_aspirantes_y_el_examen_de_admision(self):
        from resolutions.domain.acta_grado import examen_antiguo
        from resolutions.domain.nombres import habla_de_varios_alumnos

        apertura = "En Cartagena, a los 24 días del mes de febrero de 1931, se constituyó el Tribunal Examinador "
        admision = apertura + "para practicar el examen de admisión de los aspirantes a la Facultad."
        assert examen_antiguo(admision)[1] == "EXAMEN DE ADMISION"
        assert habla_de_varios_alumnos(admision)
        # Sin tipo escrito, los aspirantes son los del examen de revisión.
        postulantes = apertura + "para examinar a los postulantes en las composiciones propuestas."
        assert examen_antiguo(postulantes)[1] == "EXAMEN DE REVISION"

    def test_el_examen_pegado_a_la_letra_de_antes(self):
        """«el Iexámen supletorio»: el OCR pega la raya del renglón a la palabra."""
        from resolutions.domain.acta_grado import examen_antiguo

        hoja = (
            "En la ciudad de Cartagena, a los ocho días del mes de mayo de 1938, se constituyó el Consejo Examinador "
            "para practicar el Iexámen supletorio del alumno Ramiro Quevedo en el curso de Bacteriología."
        )
        assert examen_antiguo(hoja)[1] == "EXAMEN SUPLETORIO"

    def test_el_pdf_del_examen_lleva_su_tipo(self):
        """Sin «SUFICIENCIA» ni «ADMISION» en ``_DEL_GRADO``, el PDF salía «RAMIRO QUEVEDO» a secas (pág. 34)."""
        from resolutions.domain.acta_grado import asunto_del_examen

        for tipo in ("EXAMEN DE SUFICIENCIA", "EXAMEN DE ADMISION", "EXAMEN DE REVISION"):
            assert asunto_del_examen("RAMIRO QUEVEDO", tipo) == f"RAMIRO QUEVEDO - {tipo}"

    def test_el_examen_de_varios_sin_nombrarlos_lleva_el_bloque(self):
        """«EXAMEN SUPLETORIO VARIOS ESTUDIANTES - fecha», nunca «EXAMEN SUPLETORIO - fecha - PAGINAS» (págs. 17 y 179)."""
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import (
            GRADO,
            InventariarActa,
            nombre_de_la_sesion,
        )

        hoja = (
            "En la ciudad de Cartagena, a los treinta días del mes de enero de 1943, se reunió el Consejo Examinador "
            "designado por el señor Decano para practicar el examen supletorio de los alumnos de Biología. Abierta "
            "la sesión, el Consejo procedió al examen y para constancia se firma."
        )
        outcome = InventariarActa(perfil=GRADO).execute(Fuente([hoja]), document_name="UPD0000002 EXAMENES SUPLETORIOS.pdf")
        (fila,) = outcome.filas
        assert nombre_de_la_sesion(fila).startswith("EXAMEN SUPLETORIO VARIOS ESTUDIANTES - 30-01-1943")


    def test_el_rotulo_del_lomo_es_la_portada(self):
        """«Supletorios 1927 Al 1946 …» salía «<libro> - PAGINAS 1-1» (hoja 1)."""
        from resolutions.domain.acta_grado import (
            PORTADA_DEL_LIBRO,
            encabezado_de_la_ceremonia,
        )

        assert encabezado_de_la_ceremonia(["Supletorios 1927 Al 1946 5/2/1927 - 20/2/1946 F.118"]) == PORTADA_DEL_LIBRO
        assert encabezado_de_la_ceremonia(["AÑO ESCOLAR 1936"]) != PORTADA_DEL_LIBRO


class TestLosFormulariosDePreparatorioDe1953:
    """El formulario impreso de examen preparatorio de 1951-1954, con el nombre a mano tras «del Alumno».

    El operador, 2026-12-03, con tres formularios de UPD3859702 delante. Todos
    los nombres son inventados.
    """

    _FORMULARIO = (
        "REPUBLICA DE COLOMBIA\nUNIVERSIDAD DE CARTAGENA\nFACULTAD DE MEDICINA Y CIENCIAS NATURALES\n"
        "En Cartagena, a 7 días del mes de Abril de 1953 se constituyó en la Facultad de Medicina de la "
        "Universidad de Cartagena, el Jurado Examinador designado por el señor Decano con el fin de practicar "
        "el {ORDINAL} examen preparatorio de grado del Alumno\n\n{NOMBRE}\n\nEl Jurado Examinador quedó integrado "
        "por los Profesores Pedro Mora, Luis Rivas y Ana Gil. Abierta la Sesión por la Presidencia, fué "
        "examinado dicho Alumno en las asignaturas correspondientes del preparatorio mencionado."
    )

    def test_el_primero_que_el_ocr_lee_ier_y_el_nombre_con_jr(self):
        from resolutions.domain.acta_grado import leer_acta_de_grado

        for ordinal in ("Ier", "ler", "1er"):
            acta = leer_acta_de_grado([self._FORMULARIO.format(ORDINAL=ordinal, NOMBRE="Ramiro Quevedo Jr.")])
            assert acta.nombre == "RAMIRO QUEVEDO", ordinal
            assert acta.titulo == "PRIMER EXAMEN PREPARATORIO DE GRADO", ordinal

    def test_la_palabra_lista_suelta_no_hace_el_acta_de_varios(self):
        """«AL Lista. Mirozo» era la firma de un profesor mal leída (UPD3859702 pág. 367)."""
        from resolutions.domain.nombres import habla_de_varios_alumnos

        assert not habla_de_varios_alumnos("integrado por los Profesores AL Lista. Mirozo y Drgal As")
        assert habla_de_varios_alumnos("LISTA DE ALUMNOS QUE OBTUVIERON EL TITULO")
        assert habla_de_varios_alumnos("los graduandos según la siguiente lista: 1. Pedro Mora")

    def test_la_lectura_sucia_no_hace_de_varios_el_acta_que_la_ia_lee_de_uno(self):
        from resolutions.application.acta_consejo import (
            PESO_DE_LA_IA,
            PESO_DE_UNA_LECTURA,
            _las_de_varios_alumnos,
            _Lectura,
        )
        from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa

        de_la_ia = self._FORMULARIO.format(ORDINAL="3er", NOMBRE="Ramiro Quevedo")
        sucia = de_la_ia.replace("del Alumno\n\nRamiro Quevedo", "de los Alumnos . ? pete Dominga! Pb Q.")
        lectura = _Lectura(
            tramo=TramoDeActa(5, 5),
            acta=ActaDeConsejo(rotulo="ACTA DE GRADO", nombre="RAMIRO QUEVEDO", examen="PREPARATORIO"),
            foliadas=[5],
            textos=[(sucia, PESO_DE_UNA_LECTURA), (de_la_ia, PESO_DE_LA_IA)],
        )
        _las_de_varios_alumnos([lectura])
        assert lectura.varios_alumnos == ()
        assert lectura.acta.nombre == "RAMIRO QUEVEDO"


#: El acta de grado especial a máquina de 1971, con su apertura rota por el
#: OCR y la resolución del Decanato citada en el cuerpo (UPD3859700 hoja 103).
#: Datos inventados.
_ACTA_ESPECIAL_ROTA = (
    "En la oiudncl ele Cartagena, a loe 26 días del mes de Noviembre de 1971, se reunieron\n"
    "en el Despacho del señor Decano los Doctores PEDRO MORA DIAZ, Decano;LUIS RIVAS GIL, Director Medico,De-\n"
    "cano Asociado y ANA GIL VERA, Secretaria Académica, con el fin de conferior el grado de doctor en —\n"
    "Medicina y Cirugía*,al alumno de esta Facultad, señor; ’\n"
    "■■ íT.\n"
    "CAMILO TORRES PINEDA.-\n"
    "debidamente autorizada por el Decanato de la Facultad-\n"
    "de Medicina,mediante su Resolución N9 20 de Nov.19/71«-\n"
    "El Señor Decano le tomó;el juramento de rigor, y en —\n"
    "nombre de la República de Colombia y de la Universidad de Cartagena le confirió el título."
)


class TestElActaEspecialQueCitaSuResolucion:
    """UPD3859700 hojas 98 y 103, 2026-12-07: «al alumno de esta Facultad, Sr. N.»,
    que salían como la hoja de la ceremonia y su alumno sin nombre."""

    def test_es_el_acta_de_un_graduado(self) -> None:
        from resolutions.domain.acta_grado import GRADUADO, clase_de_hoja

        assert clase_de_hoja(_ACTA_ESPECIAL_ROTA) == GRADUADO

    def test_el_nombre_sin_la_basura_de_delante_ni_el_adverbio_de_detras(self) -> None:
        from resolutions.domain.nombres import zona_del_nombre

        assert zona_del_nombre(_ACTA_ESPECIAL_ROTA) == "CAMILO TORRES PINEDA"

    def test_la_resolucion_que_autoriza_a_los_alumnos_sigue_siendolo(self) -> None:
        from resolutions.domain.acta_grado import _CONFIERE_EL_GRADO_A_UN_ALUMNO

        assert not _CONFIERE_EL_GRADO_A_UN_ALUMNO.search(
            "AUTORIZAR AL DECANO PARA CONFERIR EL GRADO DE DOCTOR EN MEDICINA A LOS ALUMNOS QUE APROBARON"
        )

    def test_clemente_sigue_siendo_un_nombre(self) -> None:
        from resolutions.domain.nombres import zona_del_nombre

        assert zona_del_nombre("con el fin de conferir el grado al alumno CLEMENTE ROJAS PAZ, quien") == (
            "CLEMENTE ROJAS PAZ"
        )
