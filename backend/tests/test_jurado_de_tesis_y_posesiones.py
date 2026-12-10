"""El acta del Jurado de Tesis y la diligencia de posesión: una persona por hoja (Medicina, carpeta 13).

Medido el 2026-12-07 sobre «13. ACTA 15 FACULTAD MEDICINA 3270-3276»: los
libros del Jurado de Tesis (UPD3859680, 3687, 3694) y los de posesión de
cargos (UPD3859675 a 3679) no los reconocía nadie. El de tesis salía en uno o
dos PDF; el de posesiones, en uno de 431 hojas.

Los textos imitan lo que deja la IA al leer la hoja y lo que deja la capa del
escáner, que lee lo impreso y rompe lo escrito a mano. Los nombres son
inventados.
"""

from __future__ import annotations

from datetime import date

import pytest

from resolutions.domain.acta_grado import (
    ACTA_DE_JURADO_DE_TESIS,
    DILIGENCIA_DE_POSESION,
    GRADUADO,
    actas_de_grado_del_pdf,
    asunto_del_graduado,
    clase_de_hoja,
    dia_y_mes_sin_anio,
    es_nombre_de_persona,
    fecha_de_grado_y_como,
    fecha_en_toda_la_hoja,
    identificador_del_acta,
    jurado_o_posesion,
    leer_acta_de_grado,
)
from resolutions.domain.estandar_de_nombres import SIN_ALUMNO, faltas_del_nombre

#: El acta del Jurado de Tesis como la lee la IA.
JURADO = (
    "REPUBLICA DE COLOMBIA\nUNIVERSIDAD DE CARTAGENA\nFacultad de Medicina y Ciencias Naturales\n"
    "Acta No. 12 de Marzo de 1958\n"
    "En el Decanato de la Facultad de Medicina de la Universidad de Cartagena, siendo las 5 p.m. del "
    "día doce del mes de Marzo de 1958 se reunieron los Miembros del Jurado de Tesis con el fin de "
    "dictaminar sobre la Tesis presentada por el Señor Andrés Felipe Quintana Roa, Titulada «Estudio "
    "de la fiebre en la costa», Se dió lectura por la Secretaría de los Informes del Presidente de "
    "Tesis, y Profesor de la Materia y después de algunas consideraciones el Jurado resolvió en "
    "votación clasificada como: Aceptada.\nEn constancia se firma la presente Acta.\n"
    "El Decano de la Facultad   El Presidente de Tesis   El Secretario de la Facultad"
)
#: La misma hoja en la capa del escáner: lo impreso por bloques y roto, los huecos basura.
JURADO_EN_LA_CAPA = (
    "UNIVERSIDAD DE CARTAGENA Ciencias Naturales Facultad de Medicina y ( Forma F 3 - 20 ) Hela No. de "
    "En el Decanato de la Fac^Út^ade Medicina de la üniuersidad de Cartagena, siendo las de IDCy se del "
    "mes de reunieron los Miembros del Jurada^de Tesis con el fin del dia / ictaminar sobre la Tesis "
    "presentada J^^g^Clitulad(^^yy£/ por el Señof7¿¿£^/_A£^ dio lectura por la Secretaría de los "
    "Informes del Presidente de Tesis, y Consejo Normativo y después de algunas consideraciones el Jurado "
    "resolvió en votación clasificada como: > S 1/ En constancia so firma la presente Antn"
)
#: El acta de grado de 1946-1961, que también nombra a los «Jueces de Tesis» y la tesis.
ACTA_DE_GRADO = (
    "REPUBLICA DE COLOMBIA - UNIVERSIDAD DE CARTAGENA FACULTAD DE MEDICINA Y CIENCIAS NATURALES En la "
    "ciudad de Cartagena, a los diez días del mes de Mayo de 1950 se constituyó en el Paraninfo de la "
    "Universidad de Cartagena, el Consejo Examinador integrado por los Profesores con el fin de practicar "
    "el examen final de Grado del Alumno Mario Gómez Peña y estando presente el postulante, el Secretario "
    "dio lectura al informe del señor Presidente de Tesis y el de los señores Jueces de Tesis, acto "
    "seguido el examinando dio lectura a su Tesis titulada «Sobre el paludismo»"
)
#: La diligencia de posesión como la lee la IA.
POSESION = (
    "UNIVERSIDAD DE CARTAGENA\nFACULTAD DE MEDICINA Y CIENCIAS NATURALES\nDiligencia de Posesión No. 7\n"
    "En Cartagena, a los quince días del mes de Mayo de 1947, compareció ante el Despacho de la "
    "Secretaría de la Facultad de Medicina el Señor Pedro Antonio Ruiz Gómez con el objeto de tomar "
    "posesión del cargo de Profesor de Anatomía Patológica, con sueldo mensual de $ 120, para que fué "
    "nombrado por Resolución No. 45 de fecha 2 de Mayo de 1947. Cédula de Ciudadanía No. 1.234.567 "
    "Expedida en Cartagena.\nAl efecto, prestó ante el Decano y el suscrito Secretario el juramento "
    "legal. Para constancia se firma la presente diligencia.\nEl Decano.  El Posesionado.  El Secretario."
)
#: La misma en la capa: el año impreso «194_» tras el «No.» y «días del mes» en el hueco del nombre.
POSESION_EN_LA_CAPA = (
    "REPUBLICA DE COLOMBIA UNIVERSIDAD DE CARTAGENA FACULTAD DE MEDICINA Y CIENCIAS NATURALES "
    "Diligencia de Posesión No. 194 / * días del mes de En Cartagena, a los comparee^ante el Despacho "
    "de la Secretaría le^ la Facultad de Medicina el Señor días del mes con el objeto de tomar posesión "
    "del cargo de con sueldo mensual de $ para que fué nombrado de fecha Cédula de Ciudadanía No. "
    "Expedida en Al efecto, prestó ante el Decano y el suscristo Secretario el juramento legal"
)


class TestElJuradoDeTesis:
    def test_cada_hoja_es_un_acta_de_una_persona(self):
        assert clase_de_hoja(JURADO) == GRADUADO
        assert clase_de_hoja(JURADO_EN_LA_CAPA) == GRADUADO

    def test_lee_el_alumno_el_numero_y_la_fecha(self):
        acta = leer_acta_de_grado([JURADO])
        assert acta.nombre == "ANDRES FELIPE QUINTANA ROA"
        assert acta.titulo == ACTA_DE_JURADO_DE_TESIS
        assert acta.numero == "12"
        assert acta.fecha == date(1958, 3, 12)
        assert acta.examen is None

    def test_en_la_capa_no_inventa_el_alumno(self):
        # El hueco a mano sale basura: ni nombre ni número, sólo lo que es.
        leido = jurado_o_posesion(JURADO_EN_LA_CAPA)
        assert leido is not None
        assert leido.titulo == ACTA_DE_JURADO_DE_TESIS
        assert leido.nombre is None

    def test_el_acta_de_grado_que_nombra_a_los_jueces_de_tesis_no_lo_es(self):
        # UPD3859684 hoja 192 y UPD3859688 hoja 117: «los señores Jueces de Tesis».
        assert jurado_o_posesion(ACTA_DE_GRADO) is None
        assert leer_acta_de_grado([ACTA_DE_GRADO]).titulo != ACTA_DE_JURADO_DE_TESIS

    def test_la_sesion_escrita_a_mano_que_estudia_la_tesis_del_bachiller(self):
        # UPD3859681 hoja 27 (2026-12-07): sin el formulario, la sesión dice
        # «el estudio de la Tesis del Br. …»; salía «CEREMONIA DE GRADO - PAGINAS».
        sesion = (
            "Sesión del día 18 de Marzo de 1943. En Cartagena a los diez y ocho días del mes de Marzo de 1943 se "
            "presentaron al Despacho del Sr. Decano los Profesores. El Sr. Decano expone el objeto de la sesión, "
            "cual es, el estudio de la Tesis del Br. Ramiro Ospina Lago titulada: \"Fiebre del lactante\". Acto "
            "seguido fueron leídos los informes y se procedió a la clasificación de la Tesis: Aceptada."
        )
        leido = jurado_o_posesion(sesion)
        assert leido is not None
        assert leido.titulo == ACTA_DE_JURADO_DE_TESIS
        assert leido.nombre == "RAMIRO OSPINA LAGO"
        # El acta de grado que examina la tesis para optar al título no lo es.
        grado = (
            "En la ciudad de Cartagena se reunieron los profesores con el objeto de verificar el examen de tesis "
            "del Sr. Juan Pérez Mora, para optar el título de Doctor en Medicina y Cirugía."
        )
        assert jurado_o_posesion(grado) is None

    def test_el_libro_sale_en_un_pdf_por_hoja(self):
        libro = [JURADO, JURADO_EN_LA_CAPA, JURADO.replace("12", "13")]
        tramos = actas_de_grado_del_pdf(libro, None, conocidas=set()).tramos
        assert [(t.desde, t.hasta) for t in tramos] == [(1, 1), (2, 2), (3, 3)]


class TestLaPosesionDelCargo:
    def test_cada_hoja_es_la_posesion_de_una_persona(self):
        assert clase_de_hoja(POSESION) == GRADUADO
        assert clase_de_hoja(POSESION_EN_LA_CAPA) == GRADUADO

    def test_lee_quien_el_cargo_el_numero_la_fecha_y_la_cedula(self):
        acta = leer_acta_de_grado([POSESION])
        assert acta.nombre == "PEDRO ANTONIO RUIZ GOMEZ"
        assert acta.titulo == "POSESION DEL CARGO DE PROFESOR DE ANATOMIA PATOLOGICA"
        assert acta.numero == "7"
        assert acta.fecha == date(1947, 5, 15)
        assert acta.cedula == "1234567"

    def test_en_la_capa_no_toma_el_formulario_por_dato(self):
        # «el Señor días del mes», «del cargo de con sueldo» y el «194_» del año.
        leido = jurado_o_posesion(POSESION_EN_LA_CAPA)
        assert leido is not None
        assert leido.nombre is None
        assert leido.titulo == DILIGENCIA_DE_POSESION
        assert leido.numero is None

    def test_el_cargo_leido_mejora_la_diligencia_de_una_lectura_anterior(self):
        de_la_capa = leer_acta_de_grado([POSESION_EN_LA_CAPA])
        from resolutions.domain.acta_grado import completar_acta

        releida = completar_acta(de_la_capa, POSESION)
        assert releida.titulo == "POSESION DEL CARGO DE PROFESOR DE ANATOMIA PATOLOGICA"
        assert releida.nombre == "PEDRO ANTONIO RUIZ GOMEZ"


#: La diligencia manuscrita de 1921-1946 como la lee la IA: «con el fin de», el
#: tratamiento doble, las iniciales y el cargo que sigue a «en propiedad»
#: (UPD3859675 y 3679; 3.799 de 5.180 lecturas salían sin persona, 2026-12-07).
MANUSCRITA = (
    "En Cartagena, a los veintidós días de septiembre de 1936 se presentó al Despacho de la Rectoría "
    "de la Facultad el Sr. Dr. Ramiro A. Estupiñán con el fin de tomar posesión del cargo de Profesor "
    "en propiedad del curso de Histología, para que fue nombrado por Resolución del Consejo Directivo."
)
#: La que el papel dejó sin diligenciar: ni persona ni día (UPD3859678 hoja 25).
EN_BLANCO = (
    "Diligencia de Posesión Nº 5 - En Cartagena a los días del mes de de 1952, compareció ante el "
    "Despacho de la Facultad de Medicina el Sr. Dr. con el objeto de tomar posesión del cargo como "
    "Miembro del Jurado para los exámenes de admisión en la Facultad de Medicina para que fué nombrado "
    "por Resolución Nº 220 de 1951, expedida por la Rectoría de la Universidad."
)


class TestUnNombreRazonable:
    """El operador, 2026-12-09: «lo que esté en la variable del nombre del estudiante … sea un nombre razonable»."""

    @pytest.mark.parametrize(
        "leido",
        [
            "MATERIA Y DESPUES DE ALGUNAS",  # lo impreso del formulario (UPD3859680 hoja 10)
            "INSTITUTO MANOLOD",  # hoja 137
            "UAD IL TITULADAL",  # hoja 138
            "ALTO ADM ISA",  # hoja 172
            "TOMAS PEREZ LINDO TITULADA ANALGESIA",  # el título de la tesis pegado
        ],
    )
    def test_lo_que_no_es_una_persona_no_nombra_el_pdf(self, leido):
        assert not es_nombre_de_persona(leido)

    @pytest.mark.parametrize(
        "nombre",
        ["TOMAS PEREZ LINDO", "ANA MA RUIZ", "CARLOS DE LA ROSA", "EVA ISA LARA", "ADOLFO DEL RIO"],
    )
    def test_un_nombre_de_verdad_sigue_siendolo(self, nombre):
        assert es_nombre_de_persona(nombre)


class TestLaDiligenciaManuscrita:
    def test_el_verbo_mal_leido_y_la_aposicion_no_pierden_la_persona(self):
        # 2026-12-07: 331 de las 1.401 lecturas de posesiones sin persona de la
        # caché eran así. Nombres inventados.
        verbo = (
            "En Cartagena, a los 6 días del mes de Mayo de 1951, COMPROCIO ante el Despacho de la Secretaría de "
            "la Facultad de Medicina el señor Tobías Mora Lindo con el objeto de tomar posesión del cargo de "
            "Practicante Interno, para que fué nombrado por Resolución No. 8."
        )
        aposicion = (
            "Se presentó al Despacho del Rectorado de la Facultad de Medicina el señor Octavio Rueda Pino, "
            "alumno de esta Facultad, con el fin de tomar debida posesión del cargo de Practicante Externo."
        )
        assert jurado_o_posesion(verbo).nombre == "TOBIAS MORA LINDO"
        assert jurado_o_posesion(aposicion).nombre == "OCTAVIO RUEDA PINO"
        # «del Sr. Decano» no es quien toma posesión.
        decano = verbo.replace("el señor Tobías Mora Lindo", "del Sr. Decano")
        assert jurado_o_posesion(decano).nombre is None

    def test_por_concurso_y_sin_dias_la_persona_y_la_fecha_del_papel(self):
        # UPD3859678 hojas 87 a 155 (2026-12-07): «… por concurso» se tomaba por
        # un título revuelto y tiraba la persona; «a los 28 del mes de junio»
        # no daba fecha. El PDF salía con el nombre del libro y sus páginas.
        texto = (
            "En Cartagena, a los 28 del mes de junio de 1951, compareció ante el Despacho de la Secretaría de "
            "la Facultad de Medicina el Señor Tobías Mora Lindo con el objeto de tomar posesión del cargo de "
            "Interno por concurso para que fue nombrado en propiedad por Resolución # 8."
        )
        acta = leer_acta_de_grado([texto])
        assert acta.nombre == "TOBIAS MORA LINDO"
        assert acta.fecha == date(1951, 6, 28)
        assert asunto_del_graduado(acta.nombre, acta.titulo, paginas=(87, 87), libro="UPD1 ACTA DE POSESIONES") == (
            "TOBIAS MORA LINDO - POSESION DEL CARGO DE INTERNO POR CONCURSO"
        )
        # «a los 22 de junio de 1951», sin «del mes».
        assert leer_acta_de_grado([texto.replace("28 del mes de junio", "22 de junio")]).fecha == date(1951, 6, 22)

    def test_la_persona_tras_con_el_fin_y_el_cargo_entero(self):
        leida = jurado_o_posesion(MANUSCRITA)
        assert leida is not None
        assert leida.nombre == "RAMIRO ESTUPINAN"
        assert leida.titulo == "POSESION DEL CARGO DE PROFESOR DEL CURSO DE HISTOLOGIA"

    def test_el_tratamiento_mal_leido_y_las_iniciales_delante(self):
        for texto, nombre in (
            ("se presentó al Despacho de la Facultad el Dator Celso Barbosa, con el fin de tomar posesión del cargo de Profesor", "CELSO BARBOSA"),
            ("se presentó a la Presidencia el Sr. Dr. R. R. Bermell y Córdoba, con el fin de tomar posesión del cargo de Profesor", "BERMELL Y CORDOBA"),
            ("se presentó al Despacho de la Presidencia la Sta. Dra. Irene Volkova en el fin de tomar posesión del cargo de Profesora", "IRENE VOLKOVA"),
            ("se presentó al Despacho el alumno Fabio A. Bastos con el propósito de tomar posesión del cargo de Practicante", "FABIO BASTOS"),
        ):
            leida = jurado_o_posesion(texto)
            assert leida is not None and leida.nombre == nombre, texto

    def test_la_diligencia_en_blanco_no_es_de_nadie_y_lo_dice(self):
        leida = jurado_o_posesion(EN_BLANCO)
        assert leida is not None and leida.nombre is None and leida.numero == "5"
        nombre = asunto_del_graduado(leida.nombre, leida.titulo, numero=leida.numero, paginas=(25, 25), libro="UPD1 LIBRO")
        assert nombre == "DILIGENCIA DE POSESION NO. 5 - MIEMBRO DEL JURADO PARA LOS EXAMENES DE ADMISION - SIN DILIGENCIAR"
        assert "PAGINAS" not in nombre


class TestElNombreDelPdf:
    def test_sin_persona_lo_que_dice_el_papel_y_nunca_sus_paginas(self):
        # El operador, 2026-12-07: «13_POSESION DEL CARGO DE PROFESOR -
        # 22-09-1936 - PAGINAS 15-15» no es un nombre lógico.
        assert identificador_del_acta("POSESION DEL CARGO DE PROFESOR", fecha="22-09-1936", paginas=(15, 15)) == (
            "POSESION DEL CARGO DE PROFESOR - 22-09-1936"
        )
        assert identificador_del_acta("POSESION DEL CARGO DE PROFESOR", folio=14, paginas=(15, 15)) == (
            "POSESION DEL CARGO DE PROFESOR - FOLIO 14"
        )
        # Sólo si el papel no da nada más, sus páginas.
        assert identificador_del_acta("POSESION DEL CARGO DE PROFESOR", paginas=(15, 15)) == (
            "POSESION DEL CARGO DE PROFESOR - PAGINAS 15-15"
        )

    def test_sin_persona_no_lleva_acta_de_grado_delante(self):
        assert (
            identificador_del_acta("POSESION DEL CARGO DE PROFESOR DE ANATOMIA", cedula="1234567", fecha="15-05-1947")
            == "POSESION DEL CARGO DE PROFESOR DE ANATOMIA - 1234567 - 15-05-1947"
        )
        assert (
            identificador_del_acta(ACTA_DE_JURADO_DE_TESIS, fecha="12-03-1958", paginas=(3, 3))
            == "ACTA DE JURADO DE TESIS - 12-03-1958"
        )

    def test_con_numero_lo_que_es_y_su_numero_sin_repetir_acta(self):
        # Nunca «ACTA No. 12 - ACTA DE JURADO DE TESIS» ni «ACTA No. 4 -
        # DILIGENCIA DE POSESION»: el operador, 2026-12-07, «ojo con el estándar».
        assert (
            identificador_del_acta(ACTA_DE_JURADO_DE_TESIS, numero="12", fecha="12-03-1958")
            == "ACTA DE JURADO DE TESIS No. 12 - 12-03-1958"
        )
        assert (
            identificador_del_acta("POSESION DEL CARGO DE PROFESOR DE ANATOMIA", numero="4", fecha="15-05-1947")
            == "DILIGENCIA DE POSESION No. 4 - PROFESOR DE ANATOMIA - 15-05-1947"
        )
        assert identificador_del_acta(DILIGENCIA_DE_POSESION, numero="4", paginas=(56, 56)) == (
            "DILIGENCIA DE POSESION No. 4 - PAGINAS 56-56"
        )

    def test_el_agente_no_toma_el_tipo_por_una_persona(self):
        # «DILIGENCIA DE POSESION - PAGINAS 2-2» pasaba por un alumno con su
        # título: 423 de los 431 PDF de UPD3859677 «cumplían» sin persona.
        for nombre in (
            "DILIGENCIA DE POSESION - PAGINAS 2-2",
            "DILIGENCIA DE POSESION NO. 4 - PAGINAS 56-56",
            "ACTA DE JURADO DE TESIS NO. 12 - 12-03-1958",
            "POSESION DEL CARGO DE PROFESOR DE ANATOMIA - 1234567 - 15-05-1947",
        ):
            assert [falta.regla for falta in faltas_del_nombre(nombre, de_grado=True)] == [SIN_ALUMNO], nombre

    def test_con_persona_cumple_el_estandar(self):
        assert faltas_del_nombre("ANDRES FELIPE QUINTANA ROA - ACTA DE JURADO DE TESIS", de_grado=True) == []
        assert (
            faltas_del_nombre(
                "PEDRO ANTONIO RUIZ GOMEZ - POSESION DEL CARGO DE PROFESOR DE ANATOMIA PATOLOGICA", de_grado=True
            )
            == []
        )


class TestLaFechaEnTodaLaHoja:
    """La fecha se busca en toda la hoja, no en una sola fórmula (el operador, 2026-12-10).

    La diligencia «En Cartagena, a 25 de Abril de 1946. Se presentó…» salía
    con la fecha en N/A: ninguna fórmula esperaba «a 25 de», en cifras y sin
    «los … días».
    """

    POSESION = (
        "211\nEn Cartagena, a 25 de Abril de 1946. Se presentó al Despacho de la Secretaría el señor "
        "Julio N. del Prado con el fin de tomar posesión del cargo de Interno del Hospital Santa Clara. "
        "El Decano le tomó el juramento legal, presentó c.c #1086419 y se le adhirió estampillas al 2% del sueldo."
    )

    def test_la_posesion_con_la_fecha_en_cifras(self):
        assert fecha_de_grado_y_como(self.POSESION)[0] == date(1946, 4, 25)

    def test_con_el_mes_delante(self):
        assert fecha_de_grado_y_como("En Cartagena, Abril 25 de 1946. Se presentó")[0] == date(1946, 4, 25)

    def test_en_letras_sin_la_formula_de_siempre(self):
        texto = "Se hizo presente en Cartagena el quince de Mayo de mil novecientos cuarenta y uno el señor"
        assert fecha_de_grado_y_como(texto)[0] == date(1941, 5, 15)

    def test_la_primera_de_la_hoja_es_la_del_acta(self):
        texto = "En Cartagena, a 3 de Marzo de 1947, nombrado por Decreto de 20 de Febrero de 1947, se presentó"
        assert fecha_de_grado_y_como(texto)[0] == date(1947, 3, 3)

    def test_la_cedula_y_el_folio_no_son_fechas(self):
        assert fecha_de_grado_y_como("211 se presentó el señor X, c.c. 1086419, al 2% del sueldo")[0] is None



class TestLaPosesionDeVarios:
    """Quiénes toman posesión, también cuando son varios o el lector partió la frase (2026-12-10).

    Del libro de posesiones de 1946-1947, con nombres inventados: siete
    diligencias salían sin persona y el PDF por su identificador.
    """

    def test_los_senores_el_primero_nombra_y_los_demas_van_aparte(self):
        texto = (
            "En Cartagena, a tres (3) de Mayo de 1946. Se presentaron al Despacho de la Secretaría los Señores "
            "Mario Tovar B. y Julio Prado Ríos con el fin de tomar posesión del cargo de Practicantes "
            "Externos del Hospital"
        )
        hallada = jurado_o_posesion(texto)
        assert hallada.nombre == "MARIO TOVAR"
        assert hallada.otros == ("JULIO PRADO RIOS",)

    def test_varios_separados_por_comas(self):
        texto = (
            "Se presentaron al despacho de la Secretaría, los Srs. Luis Peralta Cano, Hugo Barrios Fal- con y "
            "Pedro Ortiz Gómez, con el fin de tomar posesión de los cargos de Examinadores"
        )
        hallada = jurado_o_posesion(texto)
        assert hallada.nombre == "LUIS PERALTA CANO"
        assert hallada.otros == ("HUGO BARRIOS FALCON", "PEDRO ORTIZ GOMEZ")

    def test_la_palabra_posesion_deformada_sigue_siendo_una_diligencia(self):
        # «tomar poso- / sión»: salía como hoja de ceremonia, sin fila.
        texto = "Se presentaron al Secretario, los señores: Mario Tovar / y Julio Prado; con el fin de tomar poso-\nsión del cargo"
        assert clase_de_hoja(texto) == GRADUADO
        assert jurado_o_posesion(texto).nombre == "MARIO TOVAR"

    def test_el_ciudadano_es_quien_toma_posesion(self):
        texto = "se presentó al Despacho de la Secretaría, el ciudadano Antonio Rúa Ospino, con el fin de tomar posesión del cargo"
        assert jurado_o_posesion(texto).nombre == "ANTONIO RUA OSPINO"

    def test_el_guion_antes_de_con_el_objeto_no_pega_la_frase_al_apellido(self):
        # «Pinedo- con el objeto» daba «PINEDOCON» (UPD3859677 hoja 91).
        texto = (
            "compareció ante el Despacho de la Secretaría de la Facultad de Medicina el Señor\n"
            "Rafael Ospino Mendoza- con el objeto de tomar posesión del cargo de Ayudante de Laboratorios"
        )
        assert jurado_o_posesion(texto).nombre == "RAFAEL OSPINO MENDOZA"

    def test_la_fecha_del_formulario_sin_de_antes_del_anio(self):
        texto = "En Cartagena, a los 16- días del mes de Enero 1948-\ncompareció ante el Despacho"
        assert fecha_de_grado_y_como(texto)[0] == date(1948, 1, 16)

    def test_el_anio_con_puntos_entre_las_cifras(self):
        # «3 de Mayo de 1.9.46»: la hoja 9 salía con la fecha de la portada.
        texto = "En Cartagena, a tres (3) de Mayo de 1.9.46. Se presentaron al Despacho"
        assert fecha_de_grado_y_como(texto)[0] == date(1946, 5, 3)

    def test_el_numero_con_guion_al_final_del_renglon(self):
        # «Diligencia de Posesión No. 3- En Cartagena»: el guion pegaba «3EN».
        texto = (
            "Diligencia de Posesión No. 3-\nEn Cartagena, a 25 de Abril de 1946. Se presentó al Despacho "
            "el Señor Ernesto Pardo Ruiz, con el fin de tomar posesión del cargo"
        )
        assert jurado_o_posesion(texto).numero == "3"


class TestLosParametrosDeLaDiligencia:
    """Cada parámetro que la diligencia trae, extraído aunque lo diga a su manera (2026-12-10)."""

    def test_la_cedula_de_identidad_con_su_numero(self):
        texto = (
            "En Cartagena, a 2 de Mayo de 1946, se presentó al Despacho de la Secretaría el Sr. Ernesto Pardo Ruiz, "
            "con el fin de tomar posesión del cargo de Alumno Interno; el posesionado presentó su cédula de "
            "identidad N° 2345678 de Cúcuta"
        )
        assert jurado_o_posesion(texto).cedula == "2345678"

    def test_la_cedula_corta_de_la_firma(self):
        texto = (
            "En Cartagena a 13 de mayo de 1946. Se presentó al Despacho de la Secretaría, el señor Hugo Pardo, "
            "con el fin de tomar posesión del cargo de Externo.\nEl Posesionado\nHugo Pardo\nC#123456 Bogotá"
        )
        assert jurado_o_posesion(texto).cedula == "123456"

    def test_la_cedula_de_ciudadania_abreviada(self):
        # «C. de C. # 1234567» y «C. de C. f. 1234567»: las dos lecturas de la misma hoja.
        for cedula in ("C. de C. # 1234567 expedida en Cartagena", "C. de C. f. 1234567 expedido en Cartagena"):
            texto = (
                "En Cartagena, a los tres (3) días del mes de Mayo de 1950, se presentó al despacho de la Secretaría "
                f"el señor Hugo Pardo Ruiz, con el objeto de tomar posesión del cargo de Miembro del Jurado. {cedula}"
            )
            assert jurado_o_posesion(texto).cedula == "1234567"

    def test_la_diligencia_que_no_dice_posesion(self):
        texto = (
            "En Cartagena a 13 de mayo de 1946. Se presentó al Despacho de la Secretaría, el señor Hugo Pardo,\n"
            "con el fin de tomar el cargo de Externo del Hospital"
        )
        hallada = jurado_o_posesion(texto)
        assert hallada is not None and hallada.nombre == "HUGO PARDO"

    def test_el_nombre_de_la_firma_cuando_el_cuerpo_no_lo_dice(self):
        texto = (
            "En Cartagena, a 23 de diciembre de 1946. con el fin de tomar posesión del cargo de Practicante.\n"
            "El Decano\nX\nEl Posesionado\nA. Pardo Ruiz\n"
        )
        assert jurado_o_posesion(texto).nombre == "A PARDO RUIZ"

    def test_la_firma_ilegible_o_el_cuerpo_no_son_un_nombre(self):
        texto = (
            "con el fin de tomar posesión del cargo. el Posesionado susodicho suscribió de ce f.\n"
            "El Posesionado\nAmañuezapara\n"
        )
        assert jurado_o_posesion(texto).nombre is None

    def test_un_apellido_que_tambien_es_palabra_del_formulario(self):
        # «Jurado» en medio del nombre es un apellido, no el «Miembro del Jurado» del papel.
        texto = (
            "En la ciudad de Cartagena a los 5 días\ndel mes de Mayo de 1952, compareció ante el\n"
            "Despacho de la Secretaría de la Facultad\nde Medicina el Señor Hugo Jurado Pardo\n"
            "con el objeto de tomar posesión del cargo\nde Interno por Concurso"
        )
        assert jurado_o_posesion(texto).nombre == "HUGO JURADO PARDO"

    def test_la_inicial_y_el_apellido_son_lo_que_dice_el_papel(self):
        texto = (
            "En la ciudad de Cartagena, a los 30 días\ndel mes de Abril de 1.952, compareció ante\n"
            "el Despacho de la Secretaría de la Facul-\ntad de Medicina el señor... H. Pardillo\n"
            "con el objeto de tomar posesión del cargo\nde... Interno por Nombramiento"
        )
        assert jurado_o_posesion(texto).nombre == "H PARDILLO"

    def test_sin_el_senor_tras_la_facultad(self):
        texto = (
            "En la ciudad de Cartagena, a los 30 del mes de\njunio de 1957, compareció ante el Despacho de\n"
            "la Secretaría de la Facultad de Medicina y Odont.\nHugo Pardo Ruiz con el objeto de\n"
            "tomar posesión del cargo de Practicante\npor concurso"
        )
        assert jurado_o_posesion(texto).nombre == "HUGO PARDO RUIZ"

    def test_la_firma_bajo_el_profesor_nombrado(self):
        texto = (
            "En la ciudad de Cartagena, a los 5 días\ndel mes de Mayo de 1957, compareció ante\n"
            "el despacho de la Secretaría de la Facultad\nde Medicina el person...\n\n"
            "con el objeto de tomar posesión del cargo\nde Externo por Concurso\n\nEl Decano. -\n\n"
            "El Profesor nombrado.\nPardo Hugo\n\nEl Secretario -"
        )
        assert jurado_o_posesion(texto).nombre == "PARDO HUGO"

    def test_posesionarse_es_tomar_posesion(self):
        # Los años 20: «con el fin de posesionarse del cargo», «a tomar debida posesión».
        texto = (
            "En la ciudad de Cartagena, a primero (1º) de enero de mil novecientos veintinueve (1929) se presentó\n"
            "al Despacho Rectoral de la Facultad de Medicina el alumno\nHugo P. Pardo con el fin de posesionarse del\n"
            "cargo de Portero-Escribiente de la Facultad, para el que fue nombrado"
        )
        hallada = jurado_o_posesion(texto)
        assert hallada.nombre == "HUGO PARDO"
        assert hallada.titulo == "POSESION DEL CARGO DE PORTERO ESCRIBIENTE DE LA FACULTAD"
        debida = "se presentó al Rectorado, el Sr. Hugo Pardo Ruiz, alumno de esta Facultad, a tomar debida posesión del cargo"
        assert jurado_o_posesion(debida).nombre == "HUGO PARDO RUIZ"

    def test_la_diligencia_por_su_estructura_si_el_verbo_se_deformo(self):
        texto = (
            "se presentó al despacho de la Presidencia de la Fac. de Medicina el Sr. Dr.\nHugo A. Pardo R., "
            "con el fin propósito\nproximarse del cargo de Director\nad-honorem del Anfiteatro, para el cual fue nombrado.\n"
            "El Sr. Presidente le exigió el juramento legal al Dr.\nPardo R."
        )
        hallada = jurado_o_posesion(texto)
        assert hallada.nombre == "HUGO PARDO"
        assert hallada.titulo == "POSESION DEL CARGO DE DIRECTOR AD HONOREM DEL ANFITEATRO"

    def test_el_cargo_abreviado_y_con_comillas(self):
        prof = "el Sr Dr Hugo Pardo Ruiz con el fin de tomar posesión del cargo de Prof. interino del curso de Fisiología para q fue nombrado"
        assert jurado_o_posesion(prof).titulo == "POSESION DEL CARGO DE PROFESOR INTERINO DEL CURSO DE FISIOLOGIA"
        comillas = 'el señor Hugo Pardo, con el fin de tomar posesión del cargo de Practicante Externo del Hospital "Santa Clara", para'
        assert jurado_o_posesion(comillas).titulo == "POSESION DEL CARGO DE PRACTICANTE EXTERNO DEL HOSPITAL"

    def test_quien_recibe_la_posesion_no_es_quien_la_toma(self):
        # «al Sr. Decano, el Sr. …», «el Sr. Decano el Sr. …»: el Decano recibe.
        al_decano = (
            "En Cartagena, a los trece días del mes de abril de 1940 se presentó al despacho al señor Decano, "
            "el señor Hugo Pardo, en el fin de tomar posesión del cargo de Monitor del curso de Anatomía, para que fue"
        )
        assert jurado_o_posesion(al_decano).nombre == "HUGO PARDO"
        el_decano = "En Cartagena, a 1 de abril de 1946, presentó al Rectorado el Sr. Decano el Sr. Luis Pino Lara con el fin de tomar posesión del cargo de Profesor"
        assert jurado_o_posesion(el_decano).nombre == "LUIS PINO LARA"
        mal_leido = "se presentó al despacho del señor Picano el señor Tomas Lara I. con el fin de tomar posesión del cargo de Preparador"
        assert jurado_o_posesion(mal_leido).nombre == "TOMAS LARA"
        y_senor = "se presentó el despacho del señor Decano y señor Hugo Pardo Ruiz, con el fin de tomar posesión del cargo de Preparador"
        assert jurado_o_posesion(y_senor).nombre == "HUGO PARDO RUIZ"

    def test_el_sufijo_y_los_tratamientos_largos_no_son_del_nombre(self):
        jr = "se presentó al despacho de la Rectoría el señor Hugo de Pardo Jr., con el fin de tomar posesión del cargo de Bibliotecario"
        assert jurado_o_posesion(jr).nombre == "HUGO DE PARDO"
        sr = "se presentó al despacho del Sr. Decano, el Sr. Luis Pino Sr. con el fin de tomar posesión del cargo de Practicante"
        assert jurado_o_posesion(sr).nombre == "LUIS PINO"
        sita = "se presentó al despacho del Sr. Decano la Sita. María Lara, con el fin de tomar posesión del cargo de Profesora"
        assert jurado_o_posesion(sita).nombre == "MARIA LARA"
        obispo = (
            "se presentó al despacho del Sr. Decano, el Ilustrísimo y Reverendísimo Sr. Dr. Hugo Pardo Ruiz "
            "Obispo graduado de Teología, con el fin de tomar posesión del cargo de Profesor de Moral"
        )
        assert jurado_o_posesion(obispo).nombre == "HUGO PARDO RUIZ"
        presentose = "Presentóse al despacho del señor Decano, el señor Tomas Lara Pino, con el objeto de tomar posesión del cargo de Practicante"
        assert jurado_o_posesion(presentose).nombre == "TOMAS LARA PINO"

    def test_con_el_fin_como_lo_deja_el_lector(self):
        for frase in ("que el fin de", "en sumo de", "en petición de"):
            texto = f"se presentó al despacho del Sr. Decano el Sr. Hugo Pardo Ruiz {frase} tomar posesión del cargo de Preparador, para que"
            assert jurado_o_posesion(texto).nombre == "HUGO PARDO RUIZ", frase

    def test_el_nombre_del_juramento_si_el_primero_no_se_lee(self):
        texto = (
            "En Cartagena a los 15 días del mes de mayo de 1944 se presentó al despacho del Sr. Decano de la Facultad de "
            "Sr. Hugo Pardo con tres simple copias, precisión del cargo de Sustituto. El Sr. Decano en presencia del "
            "infrascrito Secretario recibió el juramento de rigor del Sr. Hugo Pardo Ruiz quien prometió bajo la gravedad"
        )
        assert jurado_o_posesion(texto).nombre == "HUGO PARDO RUIZ"
        # Un apellido solo no es la persona.
        solo = texto.replace("Sr. Hugo Pardo Ruiz quien", "Sr. Pardo, quien")
        assert jurado_o_posesion(solo).nombre is None

    def test_varios_tras_un_solo_senor(self):
        texto = (
            "se presentó al despacho del señor Decano, el señor Hugo Pardo, Luis M. Lara M. y Tomas Pino Ruiz, "
            "en el fin de tomar posesión de los cargos de Profesor titular del Hospital"
        )
        hallada = jurado_o_posesion(texto)
        assert hallada.nombre == "HUGO PARDO"
        assert hallada.otros == ("LUIS LARA", "TOMAS PINO RUIZ")

    def test_el_cargo_como_lo_escribe_el_libro(self):
        quien = "se presentó al despacho del Sr. Decano el Sr. Hugo Pardo Ruiz, con el fin de tomar posesión "
        casos = {
            "del cargo de Síndico de la Facultad, para que fue nombrado": "SINDICO DE LA FACULTAD",
            "del cargo de Primer Vice del Anfiteatro Anatómico para que fue nombrado": "PRIMER VICE DEL ANFITEATRO ANATOMICO",
            "del cargo de 1 Bibliotecario de la Facultad, para que fue nombrado": "BIBLIOTECARIO DE LA FACULTAD",
            "del cargo del Practicante Interno de la Clínica Infantil, para que fue": "PRACTICANTE INTERNO DE LA CLINICA INFANTIL",
            "del cargo a Profesor del curso de Higiene, pues que fue nombrado": "PROFESOR DEL CURSO DE HIGIENE",
            "al cargo de Practicante Externo, para que fue nombrado": "PRACTICANTE EXTERNO",
            "del cargo cargo de Bachiller Interno del Servicio de Pensionados para que": "BACHILLER INTERNO DEL SERVICIO DE PENSIONADOS",
            'del cargo de "Preparado de Farmacología", para que fue nombrado': "PREPARADO DE FARMACOLOGIA",
            "del empleo de Depositario de los Laboratorios, para el que fue nombrado": "DEPOSITARIO DE LOS LABORATORIOS",
            "del cargo de Profesor Interino [?] del curso de Medicina": "PROFESOR INTERINO",
        }
        for frase, cargo in casos.items():
            assert jurado_o_posesion(quien + frase).titulo == f"POSESION DEL CARGO DE {cargo}", frase
        # Lo que el lector deformó no es un cargo: la diligencia queda sin él.
        assert jurado_o_posesion(quien + "del cargo de Fidechante Intimo, para que fue").titulo == "DILIGENCIA DE POSESION"

    def test_el_mes_abreviado_a_mano(self):
        assert fecha_en_toda_la_hoja("EN CARTAGENA A LOS 11 DIAS DEL MES DE SEPTBRE DE 1936 SE PRESENTO")[0] == date(1936, 9, 11)

    def test_el_dia_y_el_mes_sin_el_anio(self):
        assert dia_y_mes_sin_anio("En Cartagena, a los veinte y ocho días del mes de Noviembre, se presentó") == (28, 11)
        assert dia_y_mes_sin_anio("a los veinti y ocho días del mes de Noviembre, se") == (28, 11)
        assert dia_y_mes_sin_anio("En Cartagena, a 5 de Junio. Se presentó") == (5, 6)

    def test_con_el_anio_no_es_una_fecha_sin_anio(self):
        assert dia_y_mes_sin_anio("a los veinte y ocho días del mes de Noviembre de 1946") is None
        assert dia_y_mes_sin_anio("a 5 de Junio de 1.946") is None
