"""El agente del estándar: cada nombre cumple el estándar, o se arregla con la verdad, o se dice por qué no (2026-12-07).

Los casos son los de la entrega de un libro de actas de grado de 1961-1975 que
el operador abrió el 2026-12-07 («mira el desorden de los nombres, no hay un
estándar»), con nombres inventados: la colectiva sin título, el título con la
frase pegada o cortado por el largo, la nota en letras como alumno, el rótulo
delante del alumno, «CEREMONIA DE GRADO» al frente y el libro de oposiciones
con ciento nueve PDF que se llamaban igual.
"""

from __future__ import annotations

from resolutions.adapters.fuid_actas_de_grado import asunto_en_su_colectiva
from resolutions.application.agente_del_estandar import asegurar_la_entrega
from resolutions.domain.estandar_de_nombres import (
    ALUMNO_NO_CREIBLE,
    FORMA_AJENA,
    GENERICO,
    PROHIBIDO,
    REPETIDO,
    SIN_ALUMNO,
    SIN_TITULO,
    TITULO_CON_RESTOS,
    TITULO_INCOMPLETO,
    cumplimiento_del_libro,
    faltas_del_nombre,
    titulos_del_libro,
)
from resolutions.domain.nombre_con_identificador import es_nombre_simple, recortado

TITULO = "DOCTOR EN MEDICINA Y CIRUGIA"
DEL_LIBRO = [TITULO]


def _reglas(nombre: str, *, de_grado: bool = True) -> set[str]:
    return {falta.regla for falta in faltas_del_nombre(nombre, de_grado=de_grado, del_libro=DEL_LIBRO)}


class TestLoQueCumple:
    def test_un_alumno_con_su_titulo(self) -> None:
        assert _reglas(f"TOMAS LARA PINO - {TITULO}") == set()

    def test_la_colectiva_con_dos_alumnos_y_su_titulo(self) -> None:
        assert _reglas(f"ACTA DE GRADO COLECTIVA NO. 3 - LARA PINO TOMAS - VEGA RUIZ ANA - {TITULO}") == set()

    def test_el_apellido_con_su_particula_delante_es_un_alumno(self) -> None:
        # La lista escribe los apellidos primero: «DEL PORTILLO …» es un nombre.
        assert _reglas(f"ACTA DE GRADO COLECTIVA - DEL PINO GOMEZ JAIME - {TITULO}") == set()

    def test_el_examen_de_varios_con_su_primer_alumno(self) -> None:
        assert _reglas("EXAMEN SUPLETORIO VARIOS ESTUDIANTES - TOMAS LARA PINO") == set()


class TestLoQueNoCumple:
    def test_la_colectiva_sin_su_titulo(self) -> None:
        assert _reglas("ACTA DE GRADO COLECTIVA - LARA PINO TOMAS - VEGA RUIZ ANA") == {SIN_TITULO}

    def test_el_titulo_con_la_frase_pegada(self) -> None:
        assert _reglas(f"TOMAS LARA PINO - {TITULO}, SEGUN LO DISPUESTO EN EL ACUERDO NO") == {TITULO_CON_RESTOS}
        assert _reglas(f"TOMAS LARA PINO - {TITULO} LOS") == {TITULO_CON_RESTOS}

    def test_el_titulo_cortado_por_el_largo(self) -> None:
        assert _reglas("ACTA DE GRADO COLECTIVA - LARA PINO TOMAS - DOCTOR EN MEDICINA") == {TITULO_INCOMPLETO}

    def test_la_nota_en_letras_no_es_un_alumno(self) -> None:
        nombre = f"ACTA DE GRADO COLECTIVA - LARA PINO TOMAS - TOMAS TRES SESENTA Y OCHO - {TITULO}"
        assert _reglas(nombre) == {ALUMNO_NO_CREIBLE}

    def test_un_trozo_del_membrete_no_es_un_alumno(self) -> None:
        assert ALUMNO_NO_CREIBLE in _reglas(f"ACTA DE GRADO COLECTIVA - TOMAS LARA PINO - COLOMBICA Y DE LA UN - {TITULO}")

    def test_el_rotulo_delante_del_alumno(self) -> None:
        assert _reglas("ACTA DE GRADO - LARA PINO TOMAS") == {FORMA_AJENA}
        assert _reglas("COPIA DE ACTA DE GRADO - LARA PINO TOMAS") == {FORMA_AJENA}

    def test_el_acta_sin_alumno_va_por_su_identificador_y_se_cuenta(self) -> None:
        assert _reglas(f"ACTA NO. 4 - {TITULO} - 17-01-1977 - PAGINAS 129-129") == {SIN_ALUMNO}

    def test_lo_que_no_es_un_acta_de_grado_no_lleva_alumno(self) -> None:
        assert _reglas("RESOLUCION 052-1972 - POR LA CUAL SE CONCEDE UN GRADO", de_grado=False) == set()


class TestElLibroDeOposiciones:
    def test_su_tipo_no_es_una_persona(self) -> None:
        # «CALIFICACION DE OPOSICION» se leía «N de N», una persona: el nombre no
        # era simple y no llevaba nada que lo distinguiera.
        assert es_nombre_simple("ACTA - CALIFICACION DE OPOSICION")

    def test_ningun_pdf_se_llama_como_otro(self) -> None:
        nombres = ["ACTA - CALIFICACION DE OPOSICION"] * 3
        asegurada = asegurar_la_entrega(
            nombres, paginas=[(4, 7), (8, 9), (10, 11)], de_grado=[False] * 3, documento="LIBRO DE OPOSICIONES"
        )
        assert asegurada.nombres == (
            "ACTA - CALIFICACION DE OPOSICION - PAGINAS 4-7",
            "ACTA - CALIFICACION DE OPOSICION - PAGINAS 8-9",
            "ACTA - CALIFICACION DE OPOSICION - PAGINAS 10-11",
        )
        assert asegurada.cumplimiento.cumplen == 3
        assert len(asegurada.cambios) == 3

    def test_dos_nombres_iguales_con_su_fecha_se_distinguen_por_sus_paginas(self) -> None:
        nombres = [f"TOMAS LARA PINO - {TITULO}", f"TOMAS LARA PINO - {TITULO}"]
        asegurada = asegurar_la_entrega(nombres, paginas=[(3, 3), (40, 41)], de_grado=[True, True], titulos=[TITULO] * 2)
        assert asegurada.nombres == (f"TOMAS LARA PINO - {TITULO} - PAGINAS 3-3", f"TOMAS LARA PINO - {TITULO} - PAGINAS 40-41")


class TestLoQueMideElAgente:
    def test_cuenta_los_que_cumplen_y_por_que_no_los_demas(self) -> None:
        nombres = [
            f"TOMAS LARA PINO - {TITULO}",
            f"ANA VEGA RUIZ - {TITULO}",
            "ACTA DE GRADO COLECTIVA - LARA PINO TOMAS - VEGA RUIZ ANA",
            f"ACTA DE GRADO - {TITULO} - 08-03-1977 - PAGINAS 130-130",
        ]
        medido = cumplimiento_del_libro(nombres, de_grado=[True] * 4, titulos=[TITULO, TITULO])
        assert (medido.total, medido.cumplen) == (4, 2)
        assert medido.por_regla == {SIN_TITULO: 1, SIN_ALUMNO: 1}
        assert medido.porcentaje == 50.0

    def test_el_titulo_cortado_no_es_un_titulo_del_libro(self) -> None:
        titulos = [TITULO] * 5 + ["DOCTOR EN MEDICINA"] * 3
        assert titulos_del_libro(titulos) == [TITULO]

    def test_lo_generico_lleva_sus_paginas(self) -> None:
        asegurada = asegurar_la_entrega(["CEREMONIA DE GRADO"], paginas=[(131, 131)], de_grado=[False])
        assert asegurada.nombres == ("CEREMONIA DE GRADO - PAGINAS 131-131",)
        assert GENERICO not in asegurada.cumplimiento.por_regla


class TestLaColectivaQueNoCabe:
    def test_deja_al_segundo_alumno_antes_que_su_titulo(self) -> None:
        nombre = f"ACTA DE GRADO COLECTIVA - TOMAS FRANCISCO LARA PINO - VEGA RUIZ ANA MARIA LUISA - {TITULO}"
        assert recortado(nombre, len(nombre) - 5) == f"ACTA DE GRADO COLECTIVA - TOMAS FRANCISCO LARA PINO - {TITULO}"

    def test_la_que_cabe_no_se_toca(self) -> None:
        nombre = f"ACTA DE GRADO COLECTIVA - LARA PINO TOMAS - VEGA RUIZ ANA - {TITULO}"
        assert recortado(nombre, 200) == nombre


class TestLaFilaDeLaColectiva:
    def test_lleva_su_alumno_su_titulo_y_de_que_acta_es(self) -> None:
        """El nombre primero, como en las actas de uno (2026-11-28); la colectiva, agregada detrás (2026-12-07)."""
        assert asunto_en_su_colectiva(f"LARA PINO TOMAS - {TITULO}") == f"LARA PINO TOMAS - {TITULO} - ACTA DE GRADO COLECTIVA"

    def test_no_se_agrega_dos_veces(self) -> None:
        asunto = f"LARA PINO TOMAS - {TITULO} - ACTA DE GRADO COLECTIVA"
        assert asunto_en_su_colectiva(asunto) == asunto

    def test_sin_alumno_leido_queda_el_identificador_del_acta(self) -> None:
        asunto = f"ACTA NO. 3 - {TITULO} - 18-12-1974"
        assert asunto_en_su_colectiva(asunto) == asunto


class TestLaPuertaDeTodasLasHabilidades:
    """La entrega de cualquier habilidad, medida antes de entregar (el operador, 2026-12-07). Nombres inventados."""

    def test_lo_que_vale_para_todas(self) -> None:
        from resolutions.domain.estandar_de_nombres import (
            MINUSCULAS,
            PROHIBIDO,
            faltas_del_archivo,
        )

        def reglas(archivo: str, universidad: bool = False) -> set[str]:
            return {f.regla for f in faltas_del_archivo(archivo, de_la_universidad=universidad)}

        assert reglas("01_DERECHO-DE-PETICION.pdf") == set()
        assert reglas("03_RECLAMO-RE2310202405234.pdf") == set()
        assert reglas("2026-05_DOCUMENTO.pdf") == {PROHIBIDO}
        assert reglas("05_ANEXO.pdf") == {PROHIBIDO}
        assert reglas("07_CEREMONIA DE GRADO-P3.pdf", True) == {PROHIBIDO}
        assert reglas("01_derecho-de-peticion.pdf") == {MINUSCULAS}
        assert reglas("DSS 1747.pdf") == set()

    def test_la_universidad_ademas_sin_nombre_simple(self) -> None:
        from resolutions.domain.estandar_de_nombres import faltas_del_archivo

        assert [f.regla for f in faltas_del_archivo("04_ACTA.pdf", de_la_universidad=True)] == [GENERICO]
        assert faltas_del_archivo("04_ACTA.pdf", de_la_universidad=False) == []
        assert faltas_del_archivo("02_LARA PINO TOMAS - ENFERMERIA.pdf", de_la_universidad=True) == []

    def test_el_informe_lo_dice_y_lo_manda_a_revision(self) -> None:
        from resolutions.application.agente_del_estandar import revisar_la_entrega

        informe = {"outputs": ["L/01_ACTA - X.pdf", "L/02_ACTA - X-P2.pdf", "L/03_LARA PINO TOMAS - ENFERMERIA.pdf", "L.xlsx"]}
        cumplimiento = revisar_la_entrega(informe, habilidad="Actas de grado", de_la_universidad=True)
        assert (cumplimiento.total, cumplimiento.cumplen) == (3, 1)
        assert informe["estandar_de_la_entrega"]["por_regla"] == {GENERICO: 2, REPETIDO: 2}
        assert len(informe["review_queue"]) == 2
        assert "1 de 3 PDF" in informe["notices"][0]

    def test_sin_pdf_no_mide_nada(self) -> None:
        from resolutions.application.agente_del_estandar import revisar_la_entrega

        informe = {"outputs": ["inventario.xlsx"]}
        assert revisar_la_entrega(informe, habilidad="Kingspan", de_la_universidad=False) is None
        assert "estandar_de_la_entrega" not in informe


class TestLaCeremoniaConLoQueLaIdentifica:
    """«Nunca CEREMONIA DE GRADO… solos» (2026-11-28): con su fecha y sus páginas es un nombre del estándar."""

    def test_sola_o_con_su_fecha_no(self) -> None:
        assert _reglas("CEREMONIA DE GRADO") == {PROHIBIDO}
        assert PROHIBIDO in _reglas("CEREMONIA DE GRADO - 18-11-1980")

    def test_con_sus_paginas_si(self) -> None:
        assert PROHIBIDO not in _reglas("CEREMONIA DE GRADO - 18-11-1980 - PAGINAS 33-33")

    def test_el_documento_de_identidad_es_un_tipo_del_catalogo(self) -> None:
        from resolutions.domain.estandar_de_nombres import faltas_del_archivo

        assert faltas_del_archivo("1128047041_LARA PINO_DOCUMENTO-DE-IDENTIDAD.pdf", de_la_universidad=False) == []
        assert PROHIBIDO not in _reglas("DOCUMENTO DE IDENTIDAD - LARA PINO TOMAS")


class TestTodasLasHabilidades:
    """El punto 4 del operador, 2026-12-07: «aplícalo para todo UdeC, para todo Afinia, para todas las habilidades»."""

    def test_la_auditoria_de_cierre_lo_cuenta_en_todas(self) -> None:
        from types import SimpleNamespace

        from resolutions.api.auditoria import Vigencia, _fuera_del_estandar

        def entrega(habilidad: str, *pdfs: str):
            return SimpleNamespace(
                vigencia=Vigencia.VIGENTE, relativa=f"{habilidad}.pdf", constancia=SimpleNamespace(habilidad=habilidad),
                pdf_entregados=list(pdfs),
            )

        fuera = _fuera_del_estandar([
            entrega("Caja de correspondencia", "C/01_DERECHO-DE-PETICION.pdf", "C/02_DOCUMENTO.pdf"),
            entrega("Nóminas", "N/01_LARA PINO TOMAS - NOMINAS.pdf", "N/02_ACTA.pdf"),
            entrega("Kingspan", "K/DSS 1747.pdf"),
        ])
        assert [(f["habilidad"], f["archivo"]) for f in fuera] == [
            ("Caja de correspondencia", "02_DOCUMENTO.pdf"),
            ("Nóminas", "02_ACTA.pdf"),
        ]
        assert all(f["motivo"] for f in fuera)

    def test_un_apellido_que_tambien_es_del_papel_es_de_una_persona(self) -> None:
        from resolutions.domain.estandar_de_nombres import faltas_del_archivo

        assert faltas_del_archivo("03_PAZ BOLIVAR - NOMINAS.pdf", de_la_universidad=True, conocidas={"PAZ", "BOLIVAR"}) == []

    def test_las_matriculas_son_de_la_universidad(self) -> None:
        from resolutions.application.perfiles_de_revision import es_de_la_universidad

        assert es_de_la_universidad("Legajo de matrículas")

    def test_el_nombre_sin_tipo_tambien_en_mayusculas(self) -> None:
        from resolutions.domain.naming import output_filename
        from resolutions.domain.resolution_code import ResolutionCode

        codigo = ResolutionCode.parse("1128047041")
        assert output_filename(codigo, "Tomás Lara - Medicina", prefix=None, mayusculas=True) == (
            "1128047041__TOMAS-LARA-MEDICINA.pdf"
        )
        # Sin pedirlas, como siempre.
        assert output_filename(codigo, "Tomás Lara", prefix=None) == "1128047041__tomas-lara.pdf"


class TestNingunNombreRepetidoEnLaEntrega:
    """Lo medido en «PRUEBAS_UDC» (2026-12-07): la misma estudiante en dos historias, la misma resolución dos veces."""

    def test_la_historia_repetida_lleva_sus_paginas(self) -> None:
        from resolutions.application.agente_del_estandar import unicos_por_sus_paginas

        nombres = ["LARA PINO ANA - ENFERMERIA", "VEGA RUIZ TOMAS - ENFERMERIA", "LARA PINO ANA - ENFERMERIA"]
        assert unicos_por_sus_paginas(nombres, [(1, 2), (3, 4), (5, 6)]) == [
            "LARA PINO ANA - ENFERMERIA - PAGINAS 1-2",
            "VEGA RUIZ TOMAS - ENFERMERIA",
            "LARA PINO ANA - ENFERMERIA - PAGINAS 5-6",
        ]

    def test_el_escritor_no_repite_un_asunto(self) -> None:
        from resolutions.adapters.pymupdf_assembler import _sin_repetir

        usados = {"RESOLUCION 005-1925"}
        assert _sin_repetir("RESOLUCION 005-1925", [74, 75], usados) == "RESOLUCION 005-1925 - PAGINAS 74-75"
        assert _sin_repetir("RESOLUCION 006-1925", [76], usados) == "RESOLUCION 006-1925"

    def test_el_alumno_que_no_es_una_persona_se_quita(self) -> None:
        # UPD3859683 hojas 30 y 36 (2026-12-09): «… - DE VILLAMAR», «… - QUINTERO».
        from resolutions.domain.estandar_de_nombres import sin_alumnos_no_creibles

        assert sin_alumnos_no_creibles(
            "SEGUNDO PREPARATORIO VARIOS ESTUDIANTES - EXAMEN PREPARATORIO - DE VILLAMAR",
            del_papel=["06-06-1914"],
            paginas=(30, 30),
        ) == "SEGUNDO PREPARATORIO VARIOS ESTUDIANTES - 06-06-1914"
        assert sin_alumnos_no_creibles(
            "CUARTO PREPARATORIO VARIOS ESTUDIANTES - QUINTERO", paginas=(36, 36)
        ) == "CUARTO PREPARATORIO VARIOS ESTUDIANTES - PAGINAS 36-36"
        bueno = "CUARTO PREPARATORIO VARIOS ESTUDIANTES - TOMAS LARA PINO"
        assert sin_alumnos_no_creibles(bueno, del_papel=["04-09-1914"]) == bueno
        assert sin_alumnos_no_creibles("TOMAS LARA PINO - DOCTOR EN MEDICINA") == "TOMAS LARA PINO - DOCTOR EN MEDICINA"

    def test_el_agente_no_deja_pasar_un_alumno_que_no_es_una_persona(self) -> None:
        from resolutions.application.agente_del_estandar import asegurar_la_entrega

        entrega = asegurar_la_entrega(
            ["SEGUNDO PREPARATORIO VARIOS ESTUDIANTES - DE VILLAMAR"],
            paginas=[(30, 30)],
            de_grado=[True],
            documento="UPD1 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf",
            del_papel=[["06-06-1914"]],
        )
        assert "VILLAMAR" not in entrega.nombres[0]
        assert "06-06-1914" in entrega.nombres[0]

    def test_el_alumno_de_varios_es_una_persona_entera_y_una_sola(self) -> None:
        from resolutions.application.acta_consejo import _alumno_que_nombra

        assert _alumno_que_nombra("DE VILLAMAR") is None
        assert _alumno_que_nombra("QUINTERO") is None
        assert _alumno_que_nombra("TOMAS R LARA") == "TOMAS R LARA"

    def test_el_acta_de_consejo_con_el_dia_de_su_sesion_no_lleva_paginas(self) -> None:
        # UPD3859693 y UPD3859695 (2026-12-09): 274 PDF «… - fecha - PAGINAS n-n».
        from resolutions.domain.estandar_de_nombres import lo_distingue_su_papel

        assert lo_distingue_su_papel("ACTA DE CONSEJO DE FACULTAD - 18-09-1925")
        assert lo_distingue_su_papel("ACTA - CALIFICACION DE OPOSICION - 21-05-1926")
        assert not lo_distingue_su_papel("ACTA DE CONSEJO DE FACULTAD - 09-1925")
        assert not lo_distingue_su_papel("ACTA DE CONSEJO DE FACULTAD")
        assert not lo_distingue_su_papel("CEREMONIA DE GRADO - 18-11-1980")

    def test_dos_que_el_recorte_deja_iguales_se_distinguen(self) -> None:
        # UPD3859675 (2026-12-09): distintos por su cátedra, iguales recortados.
        from resolutions.adapters.pymupdf_assembler import (
            _sin_chocar_al_recortar,
            nombre_por_su_asunto,
        )

        anatomia = "TOMAS PEREZ LINDO - POSESION DEL CARGO DE PROFESOR INTERINO DE LA CATEDRA DE ANATOMIA"
        fisiologia = "TOMAS PEREZ LINDO - POSESION DEL CARGO DE PROFESOR INTERINO DE LA CATEDRA DE FISIOLOGIA"
        recortados: set[str] = set()
        primero = _sin_chocar_al_recortar(
            nombre_por_su_asunto(141, anatomia, 70), 141, anatomia, [141], 70, recortados
        )
        segundo = _sin_chocar_al_recortar(
            nombre_por_su_asunto(212, fisiologia, 70), 212, fisiologia, [212], 70, recortados
        )
        assert primero == "141_TOMAS PEREZ LINDO - POSESION DEL CARGO DE PROFESOR INTERINO.pdf"
        assert segundo.startswith("212_") and segundo.endswith(" - PAGINAS 212-212.pdf")
        assert primero.removeprefix("141_") != segundo.removeprefix("212_")
        # Lo que no choca, tal cual.
        otro = "ANA RUIZ - DILIGENCIA DE POSESION"
        assert _sin_chocar_al_recortar(f"300_{otro}.pdf", 300, otro, [300], 70, recortados) == f"300_{otro}.pdf"


class TestAncladoAlPapelYLogico:
    """El operador, 2026-12-07, con la carpeta 13 de Medicina: «todo debería estar anclado al papel y ser lógico».

    «15_DILIGENCIA DE POSESION NO. 5 - PAGINAS 25-25» y «13_POSESION DEL CARGO
    DE PROFESOR - 22-09-1936 - PAGINAS 15-15» no son nombres: las páginas sólo
    entran cuando el papel no da nada más. Nombres inventados.
    """

    LIBRO = "UPD1 POSESIONES DE CARGOS 1921-1936.pdf"

    def test_la_formula_del_juramento_no_es_una_persona(self) -> None:
        for nombre in ("BLANCO Y DECLARO", "CABALLERO CUMPLIR BIEN", "ROJO Y LE DIO"):
            assert ALUMNO_NO_CREIBLE in _reglas(f"ACTA DE GRADO COLECTIVA - {nombre} - {TITULO}"), nombre

    def test_al_reescribir_va_la_fecha_del_papel_y_no_las_paginas(self) -> None:
        asegurada = asegurar_la_entrega(
            ["BLANCO Y DECLARO - POSESION DEL CARGO DE PRACTICANTE", "ACTA DE GRADO - 18-08-1932"],
            paginas=[(5, 5), (11, 11)],
            de_grado=[True, True],
            documento=self.LIBRO,
            del_papel=[["15-03-1921"], []],
        )
        assert asegurada.nombres == (
            "POSESION DEL CARGO DE PRACTICANTE - 15-03-1921",
            "DILIGENCIA DE POSESION - 18-08-1932",
        )

    def test_la_posesion_sin_persona_con_su_fecha_no_lleva_paginas(self) -> None:
        asegurada = asegurar_la_entrega(
            ["POSESION DEL CARGO DE PROFESOR DEL CURSO DE HISTOLOGIA - 22-09-1936"],
            paginas=[(15, 15)],
            de_grado=[True],
            documento=self.LIBRO,
        )
        assert asegurada.nombres == ("POSESION DEL CARGO DE PROFESOR DEL CURSO DE HISTOLOGIA - 22-09-1936",)

    def test_la_ultima_red_no_le_pone_paginas_a_la_posesion_con_su_fecha(self) -> None:
        # UPD3859678, 2026-12-07: el agente dejaba «DILIGENCIA DE POSESION -
        # 02-05-1910» y el escritor del PDF le añadía «- PAGINAS 1-2»; con el
        # largo de la ruta, «SIN DILIGENCIAR» se quedaba en «SIN».
        from resolutions.adapters.pymupdf_assembler import sin_nombre_simple
        from resolutions.application.integridad_de_los_datos import pdf_con_nombre_simple

        for nombre in (
            "DILIGENCIA DE POSESION - 02-05-1910",
            "DILIGENCIA DE POSESION - 21-06-1951 - SIN DILIGENCIAR",
            "POSESION DEL CARGO DE PRACTICANTE EXTERNO - 22-06-1951",
            "ACTA DE JURADO DE TESIS - 06-10-1939",
        ):
            assert sin_nombre_simple(nombre, [1, 2]) == nombre
            assert pdf_con_nombre_simple([f"UPD/01_{nombre}.pdf"]) == []
        # La ceremonia con su fecha sigue sin distinguirse: la comparten cientos de diplomas.
        assert sin_nombre_simple("CEREMONIA DE GRADO - 18-11-1980", [3, 4]) == "CEREMONIA DE GRADO - 18-11-1980 - PAGINAS 3-4"
        # Sin nada del papel, las páginas: el último recurso.
        assert sin_nombre_simple("DILIGENCIA DE POSESION", [84]) == "DILIGENCIA DE POSESION - PAGINAS 84-84"

    def test_el_examen_de_varios_no_es_una_persona(self) -> None:
        # UPD3859683, 2026-12-07: «QUINTO PREPARATORIO VARIOS ESTUDIANTES» se
        # tomaba por una persona, el agente le metía «EXAMEN PREPARATORIO»
        # detrás y el recorte por la ruta dejaba «… - SOFIA».
        libro = "UPD1 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf"
        for nombre in ("QUINTO PREPARATORIO VARIOS ESTUDIANTES - ANA RUIZ PAZ", "PRIMER PREPARATORIO - 21-06-1915"):
            asegurada = asegurar_la_entrega([nombre], paginas=[(10, 10)], de_grado=[True], documento=libro)
            assert asegurada.nombres == (nombre,)

    def test_en_un_libro_de_examenes_lo_leido_como_grado_es_su_examen(self) -> None:
        # Las hojas 80, 99, 100 y 102 de UPD3859683: un jurado, un alumno y sus
        # materias que el lector dio por «ACTA DE GRADO»; no el nombre del libro.
        asegurada = asegurar_la_entrega(
            ["ACTA DE GRADO - 21-10-1917", "FARMACEUTICO - 10-10-1917"],
            paginas=[(80, 81), (100, 100)],
            de_grado=[True, True],
            documento="UPD1 ACTAS DE EXAMENES PREPARATORIOS DE GRADO 1913-1928.pdf",
        )
        assert asegurada.nombres == ("EXAMEN PREPARATORIO - 21-10-1917", "EXAMEN PREPARATORIO - 10-10-1917")

    def test_la_diligencia_sin_diligenciar_cumple(self) -> None:
        nombre = "DILIGENCIA DE POSESION NO. 5 - MIEMBRO DEL JURADO PARA LOS EXAMENES DE ADMISION - SIN DILIGENCIAR"
        assert faltas_del_nombre(nombre, de_grado=True, tipo="DILIGENCIA DE POSESION") == []

    def test_el_titulo_con_la_frase_pegada_se_limpia(self) -> None:
        asegurada = asegurar_la_entrega(
            ["PEDRO PEREZ ROA - DOCTOR EN MEDICINA Y CIRUGIA, PRESENTARON LOS", f"ANA DIAZ LUNA - {TITULO}", f"LUIS GIL MORA - {TITULO}"],
            paginas=[(1, 1), (2, 2), (3, 3)],
            de_grado=[True, True, True],
            titulos=[TITULO, TITULO, TITULO],
        )
        assert asegurada.nombres[0] == f"PEDRO PEREZ ROA - {TITULO}"

    def test_la_misma_persona_en_dos_actas_se_distingue_por_su_fecha(self) -> None:
        nombre = "ALBA RIOS TENA - ACTA DE JURADO DE TESIS"
        asegurada = asegurar_la_entrega(
            [nombre, nombre],
            paginas=[(83, 83), (185, 185)],
            de_grado=[True, True],
            documento="UPD1 LIBRO DE ACTA DE JUECES DE TESIS 1946-1953.pdf",
            del_papel=[["12-03-1950"], ["20-08-1953"]],
        )
        assert asegurada.nombres == (f"{nombre} - 12-03-1950", f"{nombre} - 20-08-1953")
        # Con la misma fecha, sólo entonces sus páginas.
        misma = asegurar_la_entrega(
            [nombre, nombre], paginas=[(83, 83), (84, 84)], de_grado=[True, True], del_papel=[["12-03-1950"], ["12-03-1950"]]
        )
        assert misma.nombres == (f"{nombre} - 12-03-1950 - PAGINAS 83-83", f"{nombre} - 12-03-1950 - PAGINAS 84-84")


class TestElReglamento:
    """El reglamento único de nombres (2026-12-09): cada regla mide lo que dice, con su ejemplo."""

    def test_cada_regla_con_su_ejemplo(self) -> None:
        from resolutions.domain.estandar_de_nombres import REGLAMENTO, faltas_del_archivo

        for regla in REGLAMENTO:
            if regla.falla:
                medidas = {f.regla for f in faltas_del_archivo(f"01_{regla.falla}.pdf", de_la_universidad=True)}
                assert regla.regla in medidas, (regla.regla, regla.falla, medidas)
            if regla.cumple:
                medidas = {f.regla for f in faltas_del_archivo(f"01_{regla.cumple}.pdf", de_la_universidad=True)}
                assert regla.regla not in medidas, (regla.regla, regla.cumple, medidas)

    def test_ninguna_regla_fuera_del_catalogo(self) -> None:
        from resolutions.domain import estandar_de_nombres as estandar

        constantes = {
            valor
            for nombre, valor in vars(estandar).items()
            if nombre.isupper() and isinstance(valor, str) and valor.islower() and not nombre.startswith("_")
        }
        assert constantes <= {regla.regla for regla in estandar.REGLAMENTO}

    def test_la_puerta_comun_mide_lo_que_se_ve_entre_los_pdf(self) -> None:
        from resolutions.domain.estandar_de_nombres import (
            FECHA_FUERA_DEL_LIBRO,
            PAGINAS_DE_RELLENO,
            TITULO_INCOMPLETO,
            cumplimiento_de_la_entrega,
        )

        entrega = [
            "01_TOMAS LARA PINO - DOCTOR EN MEDICINA Y CIRUGIA.pdf",
            "02_RAFAEL PINO LARA - DOCTOR EN MEDICINA Y CIRUGIA.pdf",
            "03_JUAN VEGA SOTO - DOCTOR EN MEDICINA.pdf",
            "04_DILIGENCIA DE POSESION - 02-05-1915 - PAGINAS 7-7.pdf",
            "05_PRIMER PREPARATORIO - 21-06-1890.pdf",
        ]
        medido = cumplimiento_de_la_entrega(entrega, de_la_universidad=True, anios=(1913, 1923))
        assert medido.por_regla.get(TITULO_INCOMPLETO) == 1
        assert medido.por_regla.get(PAGINAS_DE_RELLENO) == 1
        assert medido.por_regla.get(FECHA_FUERA_DEL_LIBRO) == 1

    def test_la_persona_sola_y_el_corte_se_arreglan_en_el_libro(self) -> None:
        from resolutions.application.agente_del_estandar import asegurar_la_entrega

        entrega = asegurar_la_entrega(
            ["TOMAS LARA PINO", "RAFAEL PINO LARA - DOCTOR EN MEDICINA Y"],
            paginas=[(1, 2), (3, 4)],
            de_grado=[True, True],
            documento="UPD1 EXAMENES PREPARATORIOS DE GRADO 1913-1923.pdf",
        )
        assert entrega.nombres[0] == "TOMAS LARA PINO - EXAMEN PREPARATORIO"
        assert not entrega.nombres[1].endswith(" Y")
