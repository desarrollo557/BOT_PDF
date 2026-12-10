"""El alumno al lado de la palabra «alumno», el documento de varios con su primer alumno y la fecha por su letra (2026-12-02).

El operador revisó la carpeta 13 de Medicina:

* UPD3859700 (Forma F3-19): «a los veintisiete (24) días del mes de Enero de
  1961» -- el 7 a mano leído como 4 -- salía 24-01-1961; y un acta se llamaba
  «ESTUVIERON PRESENTES», lo impreso del formulario.
* UPD3859683 (1914-1915): «no tomas el nombre del acta aun así existiendo».
  Las actas de calificación de varios alumnos salían «ACTA DE GRADO SIN NUMERO»;
  el documento de varios lleva su tipo y el primer alumno.
* «Al lado de la palabra alumno en las actas, la mayoría de las veces siempre
  está el nombre del estudiante.»

Los nombres son inventados.
"""

from __future__ import annotations

from datetime import date

from resolutions.domain import fechas
from resolutions.domain.acta_grado import (
    POR_LA_FORMA,
    POR_LAS_LETRAS,
    _alumno_del_texto,
    _encabezado_de_lo_cosido,
    es_alumno_de_la_lista,
    es_nombre_de_persona,
    examen_antiguo,
    examen_de_la_frase,
    fecha_de_grado_y_como,
    nombre_completo_en_la_tabla,
)

_F319 = (
    "UNIVERSIDAD DE CARTAGENA\nFacultad de Medicina y Ciencias Naturales\n(Forma F3 - 19)\n"
    "En la ciudad de Cartagena, a los veintisiete (24) días del mes de Enero de 1961 se constituyó en el Paraninfo "
    "de la Universidad de Cartagena, el Jurado Examinador integrado por los Profesores Dres. Pedro Mora, Decano de "
    "la Facultad quien la preside, Luis Rivas y el Dr. Ana Gil, Secretario de la Facultad y del Jurado, con el fin "
    "de practicar el examen final de Grado del Alumno Andres F. Lopez Mora. Presidió el acto el señor Decano y "
    "estuvieron presentes, el señor Presidente de Tesis Dr. Luis Rivas. Declarada abierta la Sesión por la "
    "Presidencia, y estando presente el postulante, el Secretario dió lectura al informe. Concluido el examen el "
    "Consejo Examinador se declaró en sesión secreta con el fin de acordar la calificación la cual fue de Cinco (5)."
)

_DE_1915 = (
    "1.915\nEn la Ciudad de Cartagena a los cuatro\ndías del mes de Junio de 1.915, se cons-\ntituyó en el local "
    "de la Policlínica el Jurado de examen, compues-\nto de los tres Dres Pedro Mora, Luis Rivas y Ana Gil, con el\n"
    "fin de practicar el primer preparatorio\nde grado del alumno Tomas Lara R.\nEl Jurado fue presidido por el "
    "Sr. Dr. Luis Rivas.\nDeclarado abierto el examen fueron distribuidas entre los alumnos, para su resolución "
    "las siguientes cuestiones."
)

_DE_VARIOS_CON_TABLA = (
    "Acta de Calificacion.\nEn la Ciudad de Cartagena a los cuatro dias del mes de Septiembre de 1914 se constituyo "
    "el Jurado de examen compuesto de los Profesores Pedro Mora y Luis Rivas, con el fin de calificar los trabajos "
    "presentados por los\nalumnos Lara, Pino, Vega y\nSolis en el 4º preparatorio de grado.\nEl resultado fue el "
    "siguiente:\nAlumnos Calificaciones\nTomas R. Lara 5 cinco\nAbel Pino 5 cinco\nDario Vega 5 cinco\n"
    "Ramon Solis 5 cinco\nHecho lo que antecede se dio lectura a las Calificaciones en presencia de los alumnos.\n"
    "Para constancia firman."
)


class TestLaFechaPorSuLetra:
    def test_la_letra_manda_sobre_la_cifra_que_no_coincide(self):
        assert fecha_de_grado_y_como(_F319) == (date(1961, 1, 27), POR_LAS_LETRAS)
        assert fecha_de_grado_y_como("a los veinte y siete (24) días del mes de Enero de 1961")[0] == date(1961, 1, 27)

    def test_si_coinciden_o_no_hay_letra_es_la_de_siempre(self):
        assert fecha_de_grado_y_como("a los trece (13) días del mes de Abril de 1961") == (date(1961, 4, 13), POR_LA_FORMA)
        assert fecha_de_grado_y_como("a los (13) días del mes de Abril de 1961") == (date(1961, 4, 13), POR_LA_FORMA)

    def test_las_demas_rutas_tambien(self):
        assert "27 días del mes de Enero" in fechas._todas_las_formas("a los veintisiete (24) días del mes de Enero de 1961")
        assert "7 de octubre" in fechas._todas_las_formas("el día siete (7) de octubre de 1950")

    def test_el_anio_con_el_punto_de_los_miles_y_el_dia_en_letras(self):
        assert fecha_de_grado_y_como(_DE_1915)[0] == date(1915, 6, 4)

    def test_un_trozo_del_numero_no_corrige_la_cifra(self):
        """La revisión del 2026-12-02: la unidad de un número partido o la decena sola no le ganan a la cifra."""
        for leido, dia in (
            ("a los veinti siete (27) días del mes de Noviembre de 1980", 27),
            ("a los veinte siete (27) días del mes de Noviembre de 1980", 27),
            ("a los veinti un (21) días del mes de Enero de 1961", 21),
            ("a los treinta v un (31) días del mes de Diciembre de 1980", 31),
            ("a los trese (13) días del mes de Marzo de 1961", 13),
            ("a los veinte (21) días del mes de Febrero de 1940", 21),
        ):
            fecha, como = fecha_de_grado_y_como(leido)
            assert fecha.day == dia and como == POR_LA_FORMA, leido
        assert "27 de octubre" in fechas._todas_las_formas("el día siete (27) de octubre de 1950")
        assert "31 de mayo" in fechas._todas_las_formas("el día uno (31) de mayo de 1950")

    def test_con_el_anio_en_cifras_el_dia_va_delante(self):
        from resolutions.domain.acta_grado import fecha_en_letras

        assert fecha_en_letras("A 4 DE JUNIO DE 1.915, SE CONSTITUYO EL JURADO COMPUESTO DE LOS TRES DRES") is None


class TestElAlumnoAlLadoDeAlumno:
    def test_el_examen_de_1915_es_un_examen_de_un_alumno(self):
        nombre, titulo = examen_antiguo(_DE_1915)
        assert nombre == "TOMAS LARA" and titulo == "PRIMER EXAMEN PREPARATORIO DE GRADO"

    def test_lo_impreso_del_formulario_no_es_un_nombre(self):
        for leido in ("ESTUVIERON PRESENTES", "YA ESTUVIERON PRESENTES", "NOS CONTINUACION ENUMERAN",
                      "ELA CAFIFICACION LA CUAL FUE", "ANTES MENCIONADO"):
            assert not es_nombre_de_persona(leido), leido
        assert es_nombre_de_persona("ANDRES LOPEZ MORA")

    def test_el_nombre_tras_el_alumno_y_no_lo_que_sigue(self):
        assert _alumno_del_texto(_F319) == "ANDRES LOPEZ MORA"
        assert _alumno_del_texto("… presentados por el alumno Tomas Lara, en el primer preparatorio") == "TOMAS LARA"
        assert _alumno_del_texto("… fue examinado el alumno antes mencionado en las materias") is None
        # La marca nueva delante de un verbo no da nombre (la revisión del 2026-12-02).
        assert _alumno_del_texto("Leídas las cuestiones, el alumno sacó la suerte número tres") is None
        assert _alumno_del_texto("terminado el examen, el alumno contestó satisfactoriamente las preguntas") is None

    def test_el_f3_19_lleva_su_alumno_y_su_fecha(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import GRADO, InventariarActa

        outcome = InventariarActa(perfil=GRADO).execute(
            Fuente([_F319]), document_name="UPD0000004 ACTAS DE GRADO 1961-1975.pdf"
        )
        (fila,) = outcome.filas
        assert "LOPEZ" in fila.nombre and "ESTUVIERON" not in fila.nombre
        assert fila.fecha == "27-01-1961"

    def test_la_frase_del_acta_y_el_desempate_por_los_nombres_conocidos(self):
        from resolutions.application.acta_consejo import nombre_de_la_frase_del_acta

        assert nombre_de_la_frase_del_acta(["… examen final de Grado del Alumno Miguel B. Lopez A. Presidió el acto"]) == (
            "MIGUEL LOPEZ"
        )
        empate = ["del Alumno Juan Lopez Mora Presidió el acto", "del Alumno Asnie Qa Islam Cacu Presidió el acto"]
        assert nombre_de_la_frase_del_acta(empate) == "JUAN LOPEZ MORA"


class TestElDocumentoDeVarios:
    def test_el_preparatorio_de_la_frase(self):
        assert examen_de_la_frase("…en el 4º preparatorio de grado.") == "CUARTO EXAMEN PREPARATORIO DE GRADO"
        assert examen_de_la_frase("…en el 3er se amen preparatorio de grado") == "TERCER EXAMEN PREPARATORIO DE GRADO"
        assert examen_de_la_frase("…el Jurado de examen compuesto de los Profesores") is None

    def test_lo_que_no_es_un_alumno_de_la_lista(self):
        for basura in ("DECLARO", "LAS MATERIAS DE EXAMEN FUERON", "DISTRIBUYERONSE ENTRE LOS ALUMNOS",
                       "PRESIDIO EL DR PEDRO MORA"):
            assert not es_alumno_de_la_lista(basura), basura
        assert es_alumno_de_la_lista("LARA") and es_alumno_de_la_lista("ELEUTERIO DE LA CRUZ")
        # Los apellidos que acaban como un verbo y los que llevan partícula (la revisión del 2026-12-02).
        for alumno in ("CALDERON", "AARON PINO", "CERON", "DE LA HOZ", "DEL CASTILLO"):
            assert es_alumno_de_la_lista(alumno), alumno
        assert not es_alumno_de_la_lista("FUERON")

    def test_el_apellido_suelto_con_su_nombre_de_la_tabla(self):
        assert nombre_completo_en_la_tabla("LARA", _DE_VARIOS_CON_TABLA) == "TOMAS R LARA"
        # El renglón de la frase, con sus comas, no es de la tabla.
        assert nombre_completo_en_la_tabla("SOLIS", "alumnos Lara, Pino, Vega y\nPerez Diaz, Mora y Solis en el") is None
        # Ni quien firma el acta, aunque se apellide igual; y con su Ñ.
        assert nombre_completo_en_la_tabla("LARA", "por los alumnos Lara y Pino.\nPara constancia firman.\nPedro R. Lara") is None
        assert nombre_completo_en_la_tabla("PENA", "Alumnos Calificaciones\nTomas R. Peña 5 cinco\n") == "TOMAS R PEÑA"

    def test_su_pdf_lleva_el_tipo_y_el_primer_alumno(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import (
            GRADO,
            InventariarActa,
            nombre_de_la_sesion,
        )

        outcome = InventariarActa(perfil=GRADO).execute(
            Fuente([_DE_VARIOS_CON_TABLA]), document_name="UPD0000005 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf"
        )
        # Una fila por PDF (2026-12-10): la del acta, y la nota dice a quiénes examina.
        assert [fila.nombre for fila in outcome.filas] == ["TOMAS LARA"]
        assert "TOMAS LARA, ABEL PINO, DARIO VEGA, RAMON SOLIS" in outcome.filas[0].observaciones
        assert {nombre_de_la_sesion(fila) for fila in outcome.filas} == {"CUARTO PREPARATORIO VARIOS ESTUDIANTES - TOMAS LARA"}

    def test_el_tipo_sin_examen_es_el_del_libro(self):
        from resolutions.application.acta_consejo import (
            FilaDeActa,
            tipo_del_documento_de_varios,
        )

        base = {"folio_inicial": 1, "folio_final": 1, "folios": 1, "resumen": "N/A", "tipo": "ACTA DE GRADO",
                "pagina_inicial": 1, "pagina_final": 1, "acta": "N/A", "fecha": "N/A"}
        del_libro = FilaDeActa(archivo="UPD0000005 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf", **base)
        assert tipo_del_documento_de_varios(del_libro) == "EXAMEN PREPARATORIO"
        # El acta de grado de varios, un solo tipo: «ACTA DE GRADO COLECTIVA» (el operador, 2026-12-03).
        assert tipo_del_documento_de_varios(FilaDeActa(archivo="UPD0000006 ACTAS DE GRADO 1961-1975.pdf", **base)) == (
            "ACTA DE GRADO COLECTIVA"
        )
        # El examen de varios en un libro de grado no es «ACTA DE GRADO» (la revisión del 2026-12-02).
        examen = FilaDeActa(archivo="UPD0000006 ACTAS DE GRADO 1961-1975.pdf", **{**base, "acta": "ACTA DE EXAMEN FINAL DE GRADO"})
        assert tipo_del_documento_de_varios(examen) == "EXAMEN DE GRADO"

    def test_la_lista_de_alumnos_lleva_al_primero(self):
        lista = (
            "LISTA DE ALUMNOS QUE TERMINARON ESTUDIOS EN 1962\n1. Andres Lopez Mora\n2. Pedro Ruiz Vela\n3. Ana Gil Soto\n"
            "4. Luis Rivas Paz\n5. Abel Pino Rua\n6. Dario Vega Sol\n7. Tomas Lara Rey\n8. Ines Mora Cano\n9. Rosa Diaz Leal\n"
        )
        assert _encabezado_de_lo_cosido([lista]).endswith(" - ANDRES LOPEZ MORA")


_ESPECIAL_1967 = (
    "UNIVERSIDAD DE CARTAGENA\nACTA DE GRADO ESPECIAL:\n"
    "En la ciudad de Cartagena, a los 27 días del mes de Junio de 1.967, se instaló en el Decanato de la Facultad "
    "de Medicina, las Directivas de esta Facultad, integradas por los doctores: PEDRO MORA RUIZ, Decano, con el fin "
    "de conferir el grado de doctor en MEDICINA-CIRUGIA, a los alumnos de esta Facultad, señores:\n\n"
    "TOMAS F. LARA REY y ABEL JOSE PIN-\nTO VEGA.-\n\ndebidamente autorizada por el Decanato de la Facultad."
)
_PROMOCION_1973 = (
    "UNIVERSIDAD DE CARTAGENA\nACTA DE GRADO - Promoción - 1.972.-\nGraduación - Junio 29/73.-\n"
    "En la ciudad de Cartagena, a los 28 días del mes de Junio de 1.973, se instaló en el Decanato de la Facultad "
    "de Medicina, el Honorable Consejo Directivo de esta Facultad, integrado por los doctores: PEDRO MORA RUIZ, "
    "Decano, con el fin de acordar la nota final de grado del-\nalumno: ANDRES LOPEZ MORA, quien finalizó su "
    "Internado.-\nEl suscrito SECRETARIO dió lectura a las calificaciones.\nLOPEZ MORA ANDRES ---- Tres cincuenta y "
    "cinco (3.55).-\nEn consideración de lo anterior el Consejo Directivo resuelve conceder el título de doctor en "
    "Medicina y Cirugía, sin trabajo de Tesis, y le otorgará el Diploma que lo acreditará como DOCTOR EN MEDICINA Y CIRUGIA."
)
_DOS_DE_1962 = (
    "En la ciudad de Cartagena a los diez y seis (16) días del mes de Febrero de mil novecientos sesenta y dos "
    "(1.962) se instaló en el Decanato de la Facultad de Medicina el Honorable Consejo Directivo, con el fin de "
    "acordar la nota final de grado de los alumnos que finalizaron su Internado 1.961/1.962 señores:\n"
    "TOMAS FRANCISCO LARA REY 3.82\nABEL PINTO VEGA 4.30\nEn consideración a lo anterior el Consejo Directivo acuerda:"
)


class TestUnoOVariosEstudiantes:
    """El operador, 2026-12-02: el documento de un estudiante lleva su nombre, sí o sí; el de varios, «ACTA DE GRADO - primer estudiante»."""

    def test_reconoce_a_sus_alumnos(self):
        from resolutions.domain.nombres import alumnos_de_varios

        assert alumnos_de_varios(_ESPECIAL_1967) == ["TOMAS F LARA REY", "ABEL JOSE PINTO VEGA"]
        assert alumnos_de_varios(_DOS_DE_1962) == ["TOMAS FRANCISCO LARA REY", "ABEL PINTO VEGA"]
        assert alumnos_de_varios("…de los alumnos: LUIS PAZ REY y ANA GIL SOTO, quienes finalizaron su Internado") == [
            "LUIS PAZ REY",
            "ANA GIL SOTO",
        ]

    def test_la_cabeza_colectiva_y_su_tabla_de_notas(self):
        from resolutions.domain.acta_grado import (
            alumnos_de_la_tabla_de_notas,
            es_de_ceremonia_colectiva,
        )

        assert es_de_ceremonia_colectiva(_PROMOCION_1973)
        assert es_de_ceremonia_colectiva("rA DE GRADO COLECTIVO:\nEn la ciudad de Cartagena a los nueve (9) días")
        assert not es_de_ceremonia_colectiva("ACTA DE GRADO No. 054 … en ceremonia de graduación colectiva")
        tabla = "Alumnos Notas\n1.-Lara Rey Tomas 4,25   2)-Pinto Vega Abel 4,30\n3.-Paz Rey Luis 4,00"
        assert alumnos_de_la_tabla_de_notas(tabla) == ["LARA REY TOMAS", "PINTO VEGA ABEL", "PAZ REY LUIS"]

    def test_el_alumno_tras_el_guion_del_renglon_y_tras_la_clausula(self):
        assert _alumno_del_texto(_PROMOCION_1973) == "ANDRES LOPEZ MORA"
        assert _alumno_del_texto(
            "acordar la nota final de grado del alumno que finalizó su Internado 1.961/1.962:\nencargado\nt\n"
            "ANDRES LOPEZ MORA—\nTres ochenta y dos (3.82)"
        ) == "ANDRES LOPEZ MORA"

    def test_el_acta_a_maquina_de_capa_sucia_abre_su_acta(self):
        from resolutions.domain.acta_grado import GRADUADO, SIGUE, clase_de_hoja

        sucia = (
            "UNIVERSIDAD DE CARTAGENA\nACTA I)ij¡ ÜRADÜ\nHn la ciudad d© Ga.vtagena .a I0G di®a y seis (I6) d^as d«l _\n"
            "mes de Pob.rero d© mil nevcoicntes sesenta y des - -\ninstalé ®n ®1 Becanate de la Facultad de Medioina"
        )
        assert clase_de_hoja(sucia) == GRADUADO
        # La fórmula de cierre de abajo no abre ninguna: «Dada en la ciudad …».
        cierre = "x " * 400 + "Dada en la ciudad de Cartagena a los 3 días del mes de Mayo, se instaló la sesión"
        assert clase_de_hoja(cierre) == SIGUE

    def test_el_pdf_de_varios_y_el_de_uno_en_su_ceremonia(self):
        from test_acta_consejo import Fuente

        from resolutions.application.acta_consejo import (
            GRADO,
            InventariarActa,
            nombre_de_la_sesion,
        )

        outcome = InventariarActa(perfil=GRADO).execute(Fuente([_ESPECIAL_1967]), document_name="UPD0000008 ACTAS DE GRADO 1961-1975.pdf")
        # Una fila por PDF (2026-12-10): la del acta, con los dos en su nota.
        assert [fila.nombre for fila in outcome.filas] == ["TOMAS LARA REY"]
        assert "ABEL JOSE PINTO VEGA" in outcome.filas[0].observaciones
        # El acta de grado de varios, «ESPECIAL» o «COLECTIVO» en su título, con
        # un solo tipo y el primer estudiante (el operador, 2026-12-03, el
        # «bloque estándar»). Sin la IA no se lee su título, y no lo lleva.
        assert {nombre_de_la_sesion(fila) for fila in outcome.filas} == {"ACTA DE GRADO COLECTIVA - TOMAS LARA REY - ABEL JOSE PINTO VEGA"}
        # El acta de la ceremonia colectiva que nombra a uno es de uno: lleva su nombre.
        outcome = InventariarActa(perfil=GRADO).execute(Fuente([_PROMOCION_1973]), document_name="UPD0000008 ACTAS DE GRADO 1961-1975.pdf")
        (fila,) = outcome.filas
        assert nombre_de_la_sesion(fila) == "ANDRES LOPEZ MORA - DOCTOR EN MEDICINA Y CIRUGIA"

    def test_la_capa_sucia(self):
        from resolutions.application.acta_consejo import capa_sucia

        assert capa_sucia("Hn la ciudad d© Ga.vtagena .a I0G di®a y seis (I6) d^as d«l mes ■ • » " * 10)
        assert not capa_sucia("En la ciudad de Cartagena, a los diez y seis (16) días del mes de Febrero de 1962. " * 5)



class TestElBloqueEstandar:
    """El operador, 2026-12-03, eligió el «bloque estándar» para el PDF del acta de grado.

    * De uno: «07_TOMAS LARA PINO - DOCTOR EN MEDICINA Y CIRUGIA».
    * De varios -- desde la tarde del 2026-12-03 --: «ACTA DE GRADO COLECTIVA», su
      número si lo imprime, los dos primeros estudiantes y el título:
      «ACTA DE GRADO COLECTIVA No. 03 - <primero> - <segundo> - <título>».
    * De varios sin ningún nombre legible: lo que identifica el acta en su lugar.

    Decide «varios» el número de estudiantes, no el título que imprime el acta.
    """

    BASE = {"archivo": "UPD0000008 ACTAS DE GRADO 1961-1975.pdf", "folio_inicial": 1, "folio_final": 1, "folios": 1,
            "resumen": "N/A", "tipo": "ACTA DE GRADO", "pagina_inicial": 40, "pagina_final": 41, "acta": "ACTA DE GRADO",
            "fecha": "22-12-1966", "titulo": "DOCTOR EN MEDICINA Y CIRUGIA"}

    def test_el_de_uno_su_nombre_y_su_titulo(self):
        from resolutions.application.acta_consejo import FilaDeActa, nombre_de_la_sesion

        fila = FilaDeActa(nombre="TOMAS LARA REY", **self.BASE)
        assert nombre_de_la_sesion(fila) == "TOMAS LARA REY - DOCTOR EN MEDICINA Y CIRUGIA"

    def test_el_de_varios_su_tipo_el_primero_y_su_titulo(self):
        from resolutions.application.acta_consejo import FilaDeActa, nombre_de_la_sesion

        comun = {"acta_colectiva": "ACTA DE GRADO SIN NUMERO", "segundo_alumno": "PINTO VEGA ABEL", **self.BASE}
        primero = FilaDeActa(nombre="LARA REY TOMAS", **comun)
        segundo = FilaDeActa(nombre="PINTO VEGA ABEL", folios_en="LARA REY TOMAS", **comun)
        # Los dos primeros, nunca más (el operador: «límite siempre 2 estudiantes»).
        esperado = "ACTA DE GRADO COLECTIVA - LARA REY TOMAS - PINTO VEGA ABEL - DOCTOR EN MEDICINA Y CIRUGIA"
        # Todas las filas del acta dan el mismo PDF.
        assert nombre_de_la_sesion(primero) == nombre_de_la_sesion(segundo) == esperado

    def test_el_de_varios_sin_nombre_legible_su_numero_o_su_fecha(self):
        from resolutions.application.acta_consejo import FilaDeActa, nombre_de_la_sesion

        sin_numero = FilaDeActa(acta_colectiva="ACTA DE GRADO SIN NUMERO", **self.BASE)
        assert nombre_de_la_sesion(sin_numero) == "ACTA DE GRADO COLECTIVA - 22-12-1966 - DOCTOR EN MEDICINA Y CIRUGIA"
        con_numero = FilaDeActa(acta_colectiva="ACTA DE GRADO No. 03", **self.BASE)
        assert nombre_de_la_sesion(con_numero) == "ACTA DE GRADO COLECTIVA No. 03 - 22-12-1966 - DOCTOR EN MEDICINA Y CIRUGIA"

    def test_la_anulada_sin_graduados_se_queda_como_estaba(self):
        from resolutions.application.acta_consejo import FilaDeActa, nombre_de_la_sesion

        anulada = FilaDeActa(acta_colectiva="ACTA DE GRADO No. 05 ANULADA", **{**self.BASE, "fecha": "12-12-2003"})
        assert nombre_de_la_sesion(anulada) == "ACTA DE GRADO No. 05 ANULADA - 12-12-2003"

    def test_la_anulada_con_su_primero_y_su_fila_sin_el_titulo_dos_veces(self):
        from resolutions.adapters.fuid_actas_de_grado import fila_del_fuid
        from resolutions.application.acta_consejo import FilaDeActa, nombre_de_la_sesion

        datos = {**self.BASE, "acta": "ACTA DE GRADO No. 05 ANULADA", "titulo": "ENFERMERA"}
        fila = FilaDeActa(nombre="LARA REY TOMAS", acta_colectiva="ACTA DE GRADO No. 05 ANULADA", **datos)
        nombre = nombre_de_la_sesion(fila)
        assert nombre == "ACTA DE GRADO COLECTIVA No. 05 - LARA REY TOMAS - ENFERMERA - ANULADA"
        del_fuid = fila_del_fuid({**datos, "acta_colectiva": fila.acta_colectiva, "resultado": f"Dividido en 07_{nombre}.pdf"})
        assert del_fuid.asunto == nombre


class TestElActaEspecialDeCapaSucia:
    """El «ACTA DE GRADO ESPECIAL» a máquina de 1967 con la capa del escáner sucia (UPD3859700 hoja 92, 2026-12-04).

    Salía «UPD3859700 ACTAS DE GRADO 1961-1975 - PAGINAS 92-92», sin fila en el
    FUID: el título destrozado no abría el acta, «mediante Resolución Nº 17» la
    hacía pasar por la hoja de la resolución, el guion blando partía «Oc­tubre»,
    el año venía «1*967» y entre «señor:» y el nombre, las manchas de la hoja.
    La capa tiene la misma forma; el nombre, inventado.
    """

    CAPA = (
        "Apartado Poatsl \n« :\nD DE MEDICINA\n^^ECRETJSIA\nUNIVERSIDAD DE CARTAGENA\nCARTAGENA - COLOMBIA\n"
        "(Sur America)\nAPTA T)E ftljATin ESPECIALt\n"
        "En la ciudad de Cartagena, a les 27 días del mes de Oc\xad\ntubre de 1*967» se instalé en el Decanate de "
        "la acui\xad\ntad de Medicina la directiva de esta Facultad, integra\xad\nda per les doctores: PEDRO MORA "
        "RIVAS,Decano|LUIS \nGIL VEGA, Decan® Asociede y ANA SOLIS PINO, \nSecrecario Académico, con el fin de "
        "conferior el grado- \nde Doctore en Medicina y Cirugía al alumno de esta P^^— \ncuitad, señorI\n-t\nV-\nt\n"
        "f\n■\n. ■\nTOMAS LARA REYES\n■ ■»;\ní\ndebidamente autorizada por el Decart?.to de la Facultad \nde "
        "Medicina, mediante Resolución Ne 17 de Octubre 23/67^-\nEl Señor Decano le tomé el juramento de rigor y en "
        "nom\xad\nbre de la Repdbiica de Colombia y de la Universidad de- \nCartagena, le hizo entrega del Diploma "
        "que lo acredita- \ncorno DOCTOR EN MEDICINA Y CIRUGIA.-\n"
    )

    def test_abre_su_acta_y_no_es_la_hoja_de_la_resolucion(self):
        from resolutions.domain.acta_grado import GRADUADO, clase_de_hoja, tipo_de_hoja

        assert clase_de_hoja(self.CAPA) == GRADUADO
        assert tipo_de_hoja(self.CAPA) == GRADUADO

    def test_la_hoja_de_la_resolucion_sigue_siendo_de_la_ceremonia(self):
        from resolutions.domain.acta_grado import CEREMONIA, clase_de_hoja

        resolucion = (
            "UNIVERSIDAD DE CARTAGENA\nRESOLUCION No. 17\n(Octubre 23 de 1967)\nPor medio de la cual se autoriza un "
            "grado.\nEl Decano de la Facultad de Medicina, en uso de sus facultades,\nRESUELVE:\nAutorizar el grado "
            "del alumno TOMAS LARA REYES.\nDada en Cartagena, a los 23 días del mes de Octubre de 1967."
        )
        assert clase_de_hoja(resolucion) == CEREMONIA

    def test_la_fecha_con_el_mes_partido_y_el_anio_sucio(self):
        assert fecha_de_grado_y_como(self.CAPA) == (date(1967, 10, 27), POR_LA_FORMA)

    def test_el_alumno_tras_el_senor_y_las_manchas(self):
        assert _alumno_del_texto(self.CAPA) == "TOMAS LARA REYES"

    def test_tras_los_senores_no_toma_al_primero(self):
        # «señores» es el acta de varios: el tratamiento en singular es el que da el nombre.
        varios = self.CAPA.replace("señorI", "señores:").replace("TOMAS LARA REYES", "TOMAS LARA REYES y ABEL PINO VEGA")
        assert _alumno_del_texto(varios) is None
