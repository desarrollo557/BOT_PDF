"""El nombre del alumno, anclado en el papel y con forma de nombre (2026-12-07).

El operador revisó los libros de exámenes de Medicina de 1913-1946:

* UPD3859683: «13_PRIMER PREPARATORIO VARIOS ESTUDIANTES - ORGANOS DE LA
  FECUNDACION». El acta nombra a sus dos alumnos en la frase, «…de los alumnos
  de esta Facultad N. N. y N. N.», y debajo da las cuestiones del examen
  numeradas: «1ª Órganos de la fecundación». El bot tomaba las cuestiones por
  la lista de los alumnos. «Analiza antes de colocar un nombre, que sea real y
  que de verdad vaya anclado al papel.»
* UPD3859689 hoja 43 (1946): los dos alumnos van arriba, encabezando la hoja,
  y otra vez en sus calificaciones, «N. N. (Ausente)», «N. N. = No se
  presentó»; salía «EXAMEN SUPLETORIO VARIOS ESTUDIANTES - fecha - PAGINAS».
  «Teniendo el nombre anclado en el papel, ¿no lo viste?»
* UPD3859689 págs. 66-67 (1926): «…aprobados los alumnos siguientes: N. N., …,
  Bachilleres de la Universidad de Cartagena; N. N., Bachiller del Colegio…»;
  salía con la fecha. «¿No buscas los nombres?»
* «Patología» se parecía a «Odontología» y el libro de Medicina salía «DOCTOR
  EN ODONTOLOGIA».

Los nombres son inventados.
"""

from __future__ import annotations

from resolutions.application.acta_consejo import _alumnos_de_la_lectura
from resolutions.domain.acta_grado import (
    alumnos_de_las_calificaciones,
    antes_de_las_cuestiones,
    es_alumno_de_la_lista,
    es_nombre_de_persona,
    facultad_del_papel,
    parece_tema_y_no_nombre,
)
from resolutions.domain.nombres import alumnos_de_varios

PREPARATORIO_CON_SUS_CUESTIONES = (
    "1.914\n\nActa de primer examen preparatorio de Grado.\n\n"
    "En la ciudad de Cartagena, a los veinte\ny un días del mes de abril de 1.914 se constituyó\n"
    "en el salón respectivo el Jurado de examen prepara-\ntorio de grado compuesto de los profesores Doctores Pedro\n"
    "Mora R. - Luis Rivas - Ana Gil y Juan Rey, presidido por\nel último, con el fin de efectuar el primer examen\n"
    "preparatorio de Grado de los alumnos de esta Facultad\nAbelardo T. de la Vega y Ramón E. Pino.\n\n"
    "Declarado abierto el Jurado se dio a los\nalumnos examinando las siguientes cuestiones, previamen-\n"
    "te aprobadas por el Jurado:\n\nBotánica\n1ª Órganos de la fecundación.\n"
    "2ª Hoja, su origen y sus disposiciones relativas en el\ntallo.\n3ª Fruto - su desarrollo y estructura.\n"
    "4ª Inflorescencia.\n\nAnatomía 1ª\n1ª Vértebras en general.\n2ª Hueso frontal\n"
    "3ª Articulación de la rodilla.\n4ª Articulaciones de la pelvis.\n5ª Nomenclatura muscular.\n6ª Canal inguinal.\n"
)

SUPLETORIO_CON_SUS_CALIFICACIONES = (
    "Abelardo Torres de la Vega\nRamón Pino Díaz.\n\n"
    "En Cartagena, a dieciocho de Febrero de 1946, se constituyó en la Facultad de medicina, el Jurado Examinador\n"
    "designado por el Decano, con el fin de verificar el Examen Supletorio del Curso de Dibujo\n"
    "Anatómico. El Jurado examinador quedó así: los Profesores, Dr. Pedro Mora, Luis Rivas y el Secretario\n"
    "de la Facultad Dr. Juan Rey. Abierta la sesión por la Presidencia fueron examinados dos\n"
    "alumnos de la asignatura mencionada de acuerdo con disposiciones reglamentarias vigentes. El Jurado Ca-\n"
    "lificador en receso acordó para los examinandos los siguientes Calificaciones =\n\n"
    "Abelardo Torres de la Vega (Ausente)\nRamón Pino Díaz = No se presentó.\n"
    "Verificadas las calificaciones, se dio por terminada la sesión\n\nEl Presidente\nP. Mora\n"
)

REVISION_CON_LOS_APROBADOS = (
    "Después que el Consejo hubo revisado todos los\ntrabajos propuestos, procedió a la calificación general, lo\n"
    "cual dio el siguiente resultado:\n\nFueron declarados suficientemente preparados y por con-\n"
    "siguiente aprobados los alumnos siguientes:\n\n"
    "Abelardo Torres Vega, José Ramón Pino, Luis Mora\nRivas, Ana Gil y Tomás Rey\n"
    "Lara, Bachilleres de la Universidad de Cartagena; Pedro Ruiz\nSosa, Bachiller del Colegio Pinillos de Mompós; "
    "Juan\nPaz Mesa, Bachiller del Colegio San Pedro Claver de esta\nciudad, y Luis Cruz Peña, Bachiller del Colegio "
    "de la Esperanza de esta ciudad.\n\nY fueron declarados en suspenso o aplazados los postulantes…"
)


class TestLasCuestionesNoSonAlumnos:
    """Lo numerado tras «las siguientes cuestiones» son las cuestiones del examen."""

    def test_el_acta_de_dos_alumnos_lleva_los_de_su_frase(self):
        assert _alumnos_de_la_lectura(PREPARATORIO_CON_SUS_CUESTIONES, de_varios=True) == [
            "ABELARDO T DE LA VEGA",
            "RAMON E PINO",
        ]

    def test_el_texto_se_corta_donde_empiezan_las_cuestiones(self):
        antes = antes_de_las_cuestiones(PREPARATORIO_CON_SUS_CUESTIONES)
        assert "Ramón E. Pino" in antes
        assert "fecundación" not in antes
        for presenta in (
            "fueron distribuidas entre los alumnos los siguientes 6 temas: 1º …",
            "Las materias de examen fueron: 1º …",
            "le hicieron sobre las materias respectivas. 1º …",
            "distribuyéronse entre los alumnos los siguientes Cuestionarios: 1º …",
            "se dio a los alumnos las siguientes preguntas: 1º …",
        ):
            assert "1º" not in antes_de_las_cuestiones(presenta), presenta

    def test_sin_cuestiones_el_texto_queda_entero(self):
        texto = "…de los alumnos que finalizaron su Internado, señores:\n1- Tomás R. Lara 4,25\n2- Abel E. Pino 3,82\n"
        assert antes_de_las_cuestiones(texto) == texto


class TestUnTemaNoEsUnAlumno:
    """La cuestión o la asignatura del examen no tiene forma de nombre."""

    def test_las_cuestiones_y_las_asignaturas(self):
        for tema in (
            "ORGANOS DE LA FECUNDACION", "NOMENCLATURA MUSCULAR", "CLASIFICACION DE LAS GLANDULAS",
            "SECCIONES NERVIOSAS NEURITIS QUIRURGICA", "ORIGENES DE LA INFECCION", "PRESENTACION Y POSICION",
            "OPERACIONES FARMACEUTICAS", "QUIMICA GENERAL", "DIBUJO ANATOMICO", "TUBERCULOSIS PULMONAR",
        ):  # fmt: skip
            assert not es_alumno_de_la_lista(tema), tema

    def test_los_nombres_que_acaban_como_un_tema(self):
        for nombre in ("MARIA CONCEPCION LARA", "ASUNCION PINO VEGA", "ABELARDO TORRES DE LA VEGA", "RAMON PINO DIAZ"):
            assert es_alumno_de_la_lista(nombre), nombre
        assert not parece_tema_y_no_nombre("CONCEPCION")
        assert parece_tema_y_no_nombre("FECUNDACION")


class TestLasCalificacionesAncladas:
    """El acta que no nombra a sus alumnos en una frase los escribe arriba y en sus calificaciones."""

    def test_arriba_y_en_las_calificaciones(self):
        assert alumnos_de_las_calificaciones(SUPLETORIO_CON_SUS_CALIFICACIONES) == [
            "ABELARDO TORRES DE LA VEGA",
            "RAMON PINO DIAZ",
        ]
        assert _alumnos_de_la_lectura(SUPLETORIO_CON_SUS_CALIFICACIONES, de_varios=True) == [
            "ABELARDO TORRES DE LA VEGA",
            "RAMON PINO DIAZ",
        ]

    def test_el_bloque_de_calificaciones_los_ancla_sin_los_nombres_de_arriba(self):
        # «…acordó para los examinandos los siguientes Calificaciones =» dice
        # quiénes son, como la frase «de los alumnos N. N. y N. N.».
        sin_encabezado = SUPLETORIO_CON_SUS_CALIFICACIONES.split("\n\n", 1)[1]
        assert alumnos_de_las_calificaciones(sin_encabezado) == ["ABELARDO TORRES DE LA VEGA", "RAMON PINO DIAZ"]

    def test_un_renglon_suelto_no_vale(self):
        # Sin los nombres de arriba ni el bloque que lo abre, el renglón con su
        # nota es la única vez que el papel lo escribe: no basta.
        sueltos = "Abelardo Torres de la Vega (Ausente)\nRamón Pino Díaz = No se presentó.\n"
        assert alumnos_de_las_calificaciones(sueltos) == []

    def test_las_formas_de_la_nota(self):
        texto = (
            "a los alumnos Tomás Lara, Abel Pino y Ana Vega.\nEl Jurado acordó las siguientes calificaciones:\n"
            "Tomás Lara = (4) Cuatro\nAbel Pino = cuatro (4)\nAna Vega. tres (3)\n"
        )
        assert alumnos_de_las_calificaciones(texto) == ["TOMAS LARA", "ABEL PINO", "ANA VEGA"]

    def test_una_asignatura_calificada_no_es_un_alumno(self):
        texto = (
            "Tomás Lara Vega\n…del examen de Química General del alumno Tomás Lara Vega.\n"
            "Química General = cuatro (4)\nDibujo Anatómico = tres (3)\n"
        )
        assert alumnos_de_las_calificaciones(texto) == []


class TestLosAlumnosSiguientes:
    """«…aprobados los alumnos siguientes: A, B…», con de dónde viene cada uno."""

    def test_la_lista_entera_sin_de_donde_vienen(self):
        assert alumnos_de_varios(REVISION_CON_LOS_APROBADOS) == [
            "ABELARDO TORRES VEGA",
            "JOSE RAMON PINO",
            "LUIS MORA RIVAS",
            "ANA GIL",
            "TOMAS REY LARA",
            "PEDRO RUIZ SOSA",
            "JUAN PAZ MESA",
            "LUIS CRUZ PEÑA",
        ]

    def test_a_los_bachilleres_sigue_siendo_la_lista(self):
        assert alumnos_de_varios("…a los Bachilleres Tomás Lara y Abel Pino. Abierta la sesión…") == [
            "TOMAS LARA",
            "ABEL PINO",
        ]


class TestLosSenoresDelMemorial:
    """«…un memorial suscrito por los señores A y B…», y abajo «Dígase a los memorialistas B y A»."""

    MEMORIAL = (
        "Al abrirse la sesión fue presentado al\nTribunal un memorial suscrito por los señores Tomás\n"
        "de León J. y Luis E. Pino Vega, por\nel cual piden que se les considere el examen\n"
        "que presentaron el día 29 del mes próximo pasado.\n\n"
        '"Dígase a los memorialistas Luis E. Pino\nVega y Tomás de León J. que el Tribunal\n'
        "Examinador hizo todo lo posible por complacerlos.\n"
    )

    def test_los_senores_escritos_dos_veces(self):
        assert alumnos_de_varios(self.MEMORIAL) == ["TOMAS DE LEON J", "LUIS E PINO VEGA"]

    def test_los_senores_del_jurado_no_son_alumnos(self):
        for jurado in (
            "…se constituyó el jurado de examen compuesto de los señores Pedro Mora, Luis Rivas y Ana Gil, "
            "presidido por el primero. Pedro Mora, Luis Rivas.",
            "…el Jurado de examen con los Señores Doctores Pedro Mora, Luis Rivas y Ana Gil. Pedro Mora, Luis Rivas.",
        ):
            assert alumnos_de_varios(jurado) == [], jurado

    def test_los_senores_que_el_papel_no_vuelve_a_escribir_no_bastan(self):
        assert alumnos_de_varios("…firmada por los señores Pedro Mora y Luis Rivas, en presencia del Rector.") == []


class TestPatologiaNoEsOdontologia:
    def test_otra_ciencia_no_es_la_facultad(self):
        assert facultad_del_papel("…sobre las materias de Patología interna y Etiología general…") is None

    def test_la_odontologia_mal_leida_sigue_siendo_odontologia(self):
        assert facultad_del_papel("Universidad de Cartagena, Facultad de\nAntología. -") == "ODONTOLOGIA"
        assert facultad_del_papel("Facultad de Odor- tología") == "ODONTOLOGIA"


class TestLoQueDiceElActaNoEsUnNombre:
    """«… DECLARADO ABIERTO», «… CONTESTO», «[ilegible]»: lo que sigue al alumno en la frase."""

    def test_las_palabras_del_acta(self):
        for leido in ("TOMAS LARA DECLARADO ABIERTO", "ABEL PINO PRACTICADO", "RAMON VEGA CONTESTO", "OCTAVIO ILEGIBLE"):
            assert not es_nombre_de_persona(leido), leido
