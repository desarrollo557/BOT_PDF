"""Ningún documento de la Universidad con un nombre simple (el operador, 2026-11-28).

«No quiero que exista un documento guardado con un nombre simple, como DIPLOMA,
o como CERTIFICADO DE CEREMONIA; que lleve obligatoriamente los parámetros en
el nombre», y «la regla al nombrar un documento: que sea verídica y no un
nombre genérico». La regla vive en ``domain/nombre_con_identificador.py``; aquí,
la regla y cada habilidad de la Universidad con su caso sin datos, con datos
dudosos y con datos buenos. Todos los nombres y cédulas son inventados.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from resolutions.domain.nombre_con_identificador import (
    con_identificador,
    es_nombre_simple,
    raiz_del_nombre,
    recortado,
    sin_identificador,
)

# -- la regla ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "nombre",
    [
        "DIPLOMA",
        "07_DIPLOMA.pdf",
        "001_DIPLOMA.pdf",
        "CERTIFICADO",
        "CERTIFICADO DE CEREMONIA",
        "CEREMONIA DE GRADO",
        "CEREMONIA DE GRADO - 18-11-1980",
        "RESOLUCION",
        "ACTA DE GRADO",
        "ACTA-DE-EXAMEN-FINAL-DE-GRADO",
        "REPUBLICA DE COLOMBIA",
        "REPUBLICA-DE-COLOMBIA-DOCTOR-EN-MEDICINA-Y-CIRUGIA",
        "REPUBLICA-DE-COLOMBIA-DEPARTAMENTO-DE-BOLIVOS",
        "DAD-DE-CARTAGENA-FACULTAD-ODONTOLOGIA",
        "CONSTANCIA",
        "LISTA DE ALUMNOS",
        "PORTADA",
        "CALIFICACIONES",
        "NOMINA",
        "NOMINA-03-07-1984",
        "INDICE",
        "HISTORIA ACADEMICA",
        "SIN-FICHA-DE-ESTUDIANTE",
        "DOCUMENTO",
        "ACTS NO",
        "ACTA-SUMERA-DOCTOR-EN-MEDICINA-Y-CIRUGIA",
        "PAGINAS PREVIAS",
        "CEREMONIA DE GRADO-P3.pdf",
        # Una palabra sola no dice de quién es.
        "MARTHA - ENFERMERA",
    ],
)
def test_es_simple_lo_que_no_distingue_al_documento(nombre):
    assert es_nombre_simple(nombre)


@pytest.mark.parametrize(
    "nombre",
    [
        "MARIA PEREZ - ENFERMERA",
        "03_MARIA PEREZ GOMEZ - ODONTOLOGO.pdf",
        "PEREZ MORALES ANDREA C - ODONTOLOGIA",
        "RITA PARDO MARRUGO - ENFERMERA",
        "RAMON-VIANA-DOCTOR-EN-MEDICINA-Y-CIRUGIA",
        "NOMINAS - CASTELLAR MEZA TULIO",
        "ACTA NO. 38 - DOCTOR EN ODONTOLOGIA - 20-05-1953",
        "ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 0-22 - 17-12-2012",
        "CEREMONIA DE GRADO - ACTAS 1234 A 1290 - 18-11-1980",
        "RESOLUCION 007-1998 - FIJAR LA FECHA DEL EXAMEN",
        "LISTA DE ALUMNOS - PAGINAS 3-4",
        "7882907_DIPLOMA.pdf",
        "ACTA No. 1984",
    ],
)
def test_no_es_simple_lo_que_lleva_persona_numero_cedula_o_paginas(nombre):
    assert not es_nombre_simple(nombre)


def test_un_apellido_que_tambien_es_del_papel_sigue_siendo_un_nombre():
    # PAZ es también «PAZ Y SALVO», y BOLIVAR el membrete: en el borde de un nombre, son su apellido.
    assert not es_nombre_simple("PAZ GOMEZ - ENFERMERA")
    assert not es_nombre_simple("JABIES PAZ - ODONTOLOGO")
    assert not es_nombre_simple("JUAN BOLIVAR - ODONTOLOGO")
    assert not es_nombre_simple("MARIA PAZ GOMEZ - ENFERMERA", conocidas={"MARIA", "PAZ", "GOMEZ"})
    # Pero no lo cortado, ni el título mal leído dentro del nombre (1985-1987 TOMO I).
    assert es_nombre_simple("ALVARO AL - ODONTOLOGO")
    assert es_nombre_simple("BEATRIZ DEL ODONTOUDGO - ODONTOLOGO")
    assert es_nombre_simple("MEDICO QUERERICA")


def test_la_raiz_no_lleva_el_orden_la_extension_ni_la_pagina_del_choque():
    assert raiz_del_nombre("07_CEREMONIA DE GRADO-P3.pdf") == "CEREMONIA DE GRADO"
    assert raiz_del_nombre("UPD/001_DIPLOMA.pdf") == "DIPLOMA"


class TestConIdentificador:
    def test_sin_ningun_dato_queda_como_estaba(self):
        assert con_identificador("CEREMONIA DE GRADO") == "CEREMONIA DE GRADO"

    def test_con_datos_dudosos_sus_paginas(self):
        # Lo que la habilidad marcó como N/A, una persona que no es un nombre,
        # una cédula sin sus cifras y una fecha sin año no entran: las páginas sí.
        assert (
            con_identificador(
                "CEREMONIA DE GRADO", persona="NOTA NO", numero="N/A", cedula="000", fecha="18 de", paginas=(3, 4)
            )
            == "CEREMONIA DE GRADO - PAGINAS 3-4"
        )

    def test_con_datos_buenos_en_su_orden(self):
        assert (
            con_identificador(
                "ACTA DE GRADO", persona="Ana María Pérez", numero="38", cedula="45.111.222", fecha="20/05/1953", paginas=(7, 8)
            )
            == "ACTA DE GRADO - ANA MARIA PEREZ - No. 38 - 45111222 - 20-05-1953"
        )
        assert con_identificador("DIPLOMA", folios=336, paginas=(5, 5)) == "DIPLOMA - FOLIO 336"

    def test_la_fecha_sola_no_basta_y_lleva_sus_paginas(self):
        assert con_identificador("CEREMONIA DE GRADO", fecha="18-11-1980", paginas=(3, 4)) == (
            "CEREMONIA DE GRADO - 18-11-1980 - PAGINAS 3-4"
        )

    def test_lo_que_el_nombre_ya_dice_no_se_repite(self):
        assert con_identificador("CEREMONIA DE GRADO - 18-11-1980", fecha="18-11-1980", paginas=(3, 4)) == (
            "CEREMONIA DE GRADO - 18-11-1980 - PAGINAS 3-4"
        )
        # Las páginas no las dice una fecha que lleve sus cifras.
        assert con_identificador("CEREMONIA DE GRADO", fecha="18-11-1980", paginas=(11, 18)) == (
            "CEREMONIA DE GRADO - 18-11-1980 - PAGINAS 11-18"
        )
        assert con_identificador("ODONTOLOGO", fecha="12-12-1990", paginas=(12, 12)) == (
            "ODONTOLOGO - 12-12-1990 - PAGINAS 12-12"
        )
        # Ni una segunda fecha: el día 01 de «01-12-1994» lo completó la fila, no el papel.
        assert con_identificador("LISTA DE EGRESADOS - PROMOCION 12-1994", fecha="01-12-1994", paginas=(56, 57)) == (
            "LISTA DE EGRESADOS - PROMOCION 12-1994 - PAGINAS 56-57"
        )

    def test_un_nombre_que_ya_distingue_no_se_toca(self):
        assert con_identificador("MARIA PEREZ - ENFERMERA", cedula="45111222", paginas=(1, 2)) == "MARIA PEREZ - ENFERMERA"

    def test_la_pagina_cero_no_es_una_pagina(self):
        assert con_identificador("PORTADA", paginas=(0, 0)) == "PORTADA"

    def test_se_quitan_los_parametros_para_leer_lo_que_dice_el_papel(self):
        assert sin_identificador("NOMINA - 03-07-1984 - PAGINAS 5-9") == "NOMINA"
        assert sin_identificador("NOMINAS - MARTHA - PAGINAS 3-4") == "NOMINAS - MARTHA"
        assert sin_identificador("NOMINAS - CASTELLAR MEZA TULIO") == "NOMINAS - CASTELLAR MEZA TULIO"

    def test_al_recortar_nunca_se_pierde_lo_que_lo_identifica(self):
        assert recortado("SOLICITUD DE EXAMEN - PAGINAS 1-1", 26) == "SOLICITUD - PAGINAS 1-1"
        assert recortado("CORTO", 26) == "CORTO"

    def test_el_recorte_nunca_deja_a_medias_a_una_persona(self):
        # UPD3859683 (2026-12-09): «… - EXAMEN PREPARATORIO - TOMAS».
        nombre = "SEGUNDO PREPARATORIO VARIOS ESTUDIANTES - EXAMEN PREPARATORIO - TOMAS LARA PINO"
        assert recortado(nombre, 66) == "SEGUNDO PREPARATORIO VARIOS ESTUDIANTES - TOMAS LARA PINO"
        assert recortado(nombre, 45) == "SEGUNDO PREPARATORIO VARIOS ESTUDIANTES"
        con_fecha = "SEGUNDO PREPARATORIO VARIOS ESTUDIANTES - EXAMEN PREPARATORIO - TOMAS LARA PINO - 06-06-1914"
        assert recortado(con_fecha, 70) == "SEGUNDO PREPARATORIO VARIOS ESTUDIANTES - TOMAS LARA PINO - 06-06-1914"

    def test_sin_cola_el_recorte_no_acaba_en_un_conector(self):
        # Carpeta 13 de Medicina (2026-12-09): «… JEFE DE TRABAJOS PRACTICOS DE».
        nombre = "TOMAS PEREZ LINDO - POSESION DEL CARGO DE JEFE DE TRABAJOS PRACTICOS DE BACTERIOLOGIA"
        cabe = len("TOMAS PEREZ LINDO - POSESION DEL CARGO DE JEFE DE TRABAJOS PRACTICOS DE BACT")
        assert recortado(nombre, cabe) == "TOMAS PEREZ LINDO - POSESION DEL CARGO DE JEFE DE TRABAJOS PRACTICOS"
        cabe = len("TOMAS PEREZ LINDO - POSESION DEL CARGO DE PROFESOR INTERINO DE LA CAT")
        assert recortado(
            "TOMAS PEREZ LINDO - POSESION DEL CARGO DE PROFESOR INTERINO DE LA CATEDRA DE ANATOMIA", cabe
        ) == "TOMAS PEREZ LINDO - POSESION DEL CARGO DE PROFESOR INTERINO"


# -- las actas de consejo y lo que no es un graduado ---------------------------------


class TestActas:
    def test_el_acta_de_consejo_sin_numero_lleva_sus_paginas(self):
        from resolutions.application.acta_consejo import nombre_del_acta_de_consejo

        # Sin datos: sus páginas.
        assert nombre_del_acta_de_consejo("N/A", "", "N/A", (5, 9)) == "ACTA DE CONSEJO DE FACULTAD - PAGINAS 5-9"
        # Con el día de su sesión, leído del papel: lo distingue (2026-12-09).
        assert nombre_del_acta_de_consejo("ACTA ORDINARIA", "N/A", "17-12-2012", (5, 9)) == (
            "ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 17-12-2012"
        )
        # El mes y el año solos, no: los comparten varias sesiones.
        assert nombre_del_acta_de_consejo("ACTA", "N/A", "09-1925", (6, 6)) == (
            "ACTA DE CONSEJO DE FACULTAD - 09-1925 - PAGINAS 6-6"
        )
        # El acta del libro de oposiciones, con su día.
        assert nombre_del_acta_de_consejo(
            "ACTA", "N/A", "21-05-1926", (1, 3), libro="UPD1 ACTAS DE CALIFICACION DE OPOSICION 1926-1947"
        ) == "ACTA - CALIFICACION DE OPOSICION - 21-05-1926"
        # Bueno: su número basta.
        assert nombre_del_acta_de_consejo("ACTA ORDINARIA", "022", "17-12-2012", (5, 9)) == (
            "ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012"
        )

    def test_el_asunto_sin_resumen_es_el_nombre_de_su_pdf(self):
        from resolutions.adapters.fuid_actas_de_consejo import asunto_con_resumen

        fila = {"acta": "ACTA EXTRAORDINARIA", "numero": "", "fecha": "N/A", "pagina_inicial": 3, "pagina_final": 4}
        assert asunto_con_resumen(fila) == "ACTA DE CONSEJO DE FACULTAD - EXTRAORDINARIA - PAGINAS 3-4"
        assert asunto_con_resumen({**fila, "resumen": "El Consejo aprobó el calendario."}) == (
            "ACTA DE CONSEJO DE FACULTAD - EXTRAORDINARIA - El Consejo aprobó el calendario."
        )

    def test_el_acta_individual_anulada_dice_en_el_fuid_lo_mismo_que_su_pdf(self):
        from resolutions.adapters.fuid_actas_de_grado import fila_del_fuid
        from resolutions.domain.acta_grado import asunto_del_acta_de_grado

        fila = {
            "tipo": "ACTA DE GRADO", "acta": "ACTA DE GRADO No. 5 ANULADA", "nombre": "PEDRO PEREZ GOMEZ",
            "titulo": "ODONTOLOGO", "numero": "5", "cedula": "73111222", "fecha": "06-11-1984",
            "archivo": "LIBRO.pdf", "carpeta": "UPD0000001", "pagina_inicial": 7, "pagina_final": 7,
        }
        assert asunto_del_acta_de_grado(fila) == "PEDRO PEREZ GOMEZ - ODONTOLOGO - ANULADA"
        hecha = fila_del_fuid(fila)
        assert hecha.asunto == "ACTA DE GRADO NO. 5 PEDRO PEREZ GOMEZ - ODONTOLOGO - ANULADA"
        assert (hecha.consecutivo_inicial, hecha.consecutivo_final) == ("5", "73111222")

    def test_la_portada_con_su_libro_no_lleva_paginas(self):
        from resolutions.domain.acta_grado import nombre_de_lo_que_no_es_un_graduado

        base = {"archivo": "ACTAS DE GRADO 1990-1994.pdf", "pagina_inicial": 1, "pagina_final": 2}
        # El libro la distingue (el operador, 2026-12-07: «anclado al papel y lógico»).
        assert nombre_de_lo_que_no_es_un_graduado({**base, "acta": "PORTADA", "fecha": "18-11-1990"}) == (
            "PORTADA - ACTAS DE GRADO 1990-1994 - 18-11-1990"
        )
        # La resolución sin número leído, con sus páginas; con número, como siempre.
        assert nombre_de_lo_que_no_es_un_graduado({**base, "acta": "RESOLUCION", "fecha": "N/A"}) == (
            "RESOLUCION - PAGINAS 1-2"
        )
        assert nombre_de_lo_que_no_es_un_graduado({**base, "acta": "RESOLUCION 052 - OTORGAR", "fecha": "N/A"}) == (
            "RESOLUCION 052 - OTORGAR"
        )


# -- historias académicas y calificaciones -------------------------------------------


class TestHistorias:
    def test_lo_de_antes_de_la_primera_ficha_lleva_sus_paginas(self):
        from resolutions.api.worker.historias import _nombre_del_pdf

        assert _nombre_del_pdf(1, None, paginas=(1, 2)) == "01_SIN FICHA DE ESTUDIANTE - PAGINAS 1-2.pdf"

    def test_un_nombre_que_no_es_de_una_persona_lleva_sus_paginas(self):
        from resolutions.api.worker.historias import _nombre_del_pdf
        from resolutions.domain.historia_academica import Ficha

        # Dudoso: el rótulo de la ficha leído como nombre lleva sus páginas.
        assert _nombre_del_pdf(3, Ficha(nombre="HISTORIA ACADEMICA"), paginas=(7, 9), especialidad="ENFERMERIA") == (
            "03_HISTORIA ACADEMICA - ENFERMERIA - PAGINAS 7-9.pdf"
        )
        # Bueno: «NN_NOMBRE - ESPECIALIDAD», el nombre tal cual y sin la cédula.
        assert _nombre_del_pdf(
            4, Ficha(nombre="LUISA FERNANDA OSPINO", cedula="45111222"), paginas=(10, 12), especialidad="ENFERMERIA"
        ) == "04_LUISA FERNANDA OSPINO - ENFERMERIA.pdf"
        # Sin nombre: sus páginas en su lugar.
        assert _nombre_del_pdf(2, Ficha(), paginas=(3, 4), especialidad="MEDICINA") == "02_PAGINAS 3-4 - MEDICINA.pdf"

    def test_la_auditoria_de_los_datos_reconoce_los_nombres_nuevos(self):
        from resolutions.application.fuid import FuidRow
        from resolutions.application.integridad_de_los_datos import (
            _SIN_NOMBRE,
            DatosEsperados,
            historia_del_fuid,
        )
        from resolutions.domain.datos_esperados import plano

        # Lo de antes de la primera ficha y la historia sin nombre siguen siendo
        # «sin datos» y «sin nombre», con espacios y con guiones.
        sin_datos = DatosEsperados(campos=(), de_la_fila=lambda f: None, del_fuid=lambda f: None, revisar=lambda d: []).sin_datos
        assert sin_datos("UPD1/01_SIN FICHA DE ESTUDIANTE - PAGINAS 1-2.pdf") and sin_datos("01_SIN-FICHA-DE-ESTUDIANTE.pdf")
        assert _SIN_NOMBRE.match(plano("PAGINAS 3-4 - MEDICINA")) and _SIN_NOMBRE.match(plano("NOMBRE POR REVISAR - MEDICINA"))

        def fila(asunto):
            return FuidRow(
                orden=1, asunto=asunto, codigo_trd="", consecutivo_inicial="N/A", consecutivo_final="N/A",
                fecha_inicial="N/A", fecha_final="N/A", caja="", carpeta="", tomo="", otro="", folios=1,
                folios_siar=1, soporte="", frecuencia="", notas="",
            )

        # El programa no es una hoja suelta, ni las páginas un nombre.
        sin_nombre = historia_del_fuid(fila("PAGINAS 3-4 - MEDICINA"))
        assert sin_nombre.nombre is None and not sin_nombre.hoja_suelta
        con_nombre = historia_del_fuid(fila("LUISA FERNANDA OSPINO - ENFERMERIA"))
        assert con_nombre.nombre == "LUISA FERNANDA OSPINO" and not con_nombre.hoja_suelta
        assert historia_del_fuid(fila("LUISA FERNANDA OSPINO - RECIBO DE CAJA")).hoja_suelta

    @staticmethod
    def _unidad(**cambios):
        from resolutions.domain import calificaciones as cal
        from resolutions.domain.historia_academica import Ficha

        datos = {
            "paginas": [5, 6],
            "tipo": cal.CALIFICACIONES,
            "titulo": None,
            "alumnos": [],
            "ficha": Ficha(),
            "plantilla": cal.CONSTANCIA,
            "anio_inicial": 1990,
            "anio_final": 1994,
            "de_la_lista": None,
            "nombre_de_la_lista": False,
            "no_cuadra": False,
            "inicial_del_codigo": False,
            "final_de_la_lista": False,
            "notas": [],
            "dudas": [],
        }
        return SimpleNamespace(**{**datos, **cambios})

    @staticmethod
    def _fila(unidad, estados=None):
        from resolutions.api.worker.historias import _fila_de_calificaciones

        asegurador = SimpleNamespace(estados={5: estados or {}}, notas={})
        return _fila_de_calificaciones(unidad, "LIBRO.pdf", "UPD0000001", asegurador, {}, {})

    def test_la_lista_sin_titulo_que_la_distinga_lleva_su_fecha_y_sus_paginas(self):
        from resolutions.domain import calificaciones as cal

        sin_titulo = self._unidad(tipo=cal.LISTA_DE_ALUMNOS)
        assert self._fila(sin_titulo)["asunto"] == "LISTA DE ALUMNOS DE ODONTOLOGIA - PAGINAS 5-6"
        con_fecha = self._unidad(tipo=cal.LISTA_DE_ALUMNOS, titulo=cal.TituloDeLaLista("PROMOCION", fecha="20/12/1996"))
        assert self._fila(con_fecha)["asunto"] == "PROMOCION - 20-12-1996 - PAGINAS 5-6"
        buena = self._unidad(tipo=cal.LISTA_DE_ALUMNOS, titulo=cal.TituloDeLaLista("LISTA DE ALUMNOS X SEMESTRE - 2 PERIODO 1995"))
        assert self._fila(buena)["asunto"] == "LISTA DE ALUMNOS X SEMESTRE - 2 PERIODO 1995"

    def test_el_alumno_de_una_palabra_lleva_su_cedula_si_no_es_dudosa(self):
        from resolutions.domain.historia_academica import SIN_VERIFICAR, Ficha

        una_palabra = self._unidad(ficha=Ficha(nombre="MARTHA", cedula="45111222"))
        assert self._fila(una_palabra)["asunto"] == "MARTHA - ODONTOLOGIA - 45111222"
        # La cédula que el agente no pudo verificar es dudosa: sus páginas.
        assert self._fila(una_palabra, {"cedula": SIN_VERIFICAR})["asunto"] == "MARTHA - ODONTOLOGIA - PAGINAS 5-6"
        bueno = self._unidad(ficha=Ficha(nombre="PEREZ MORALES ANDREA C", cedula="45111222"))
        assert self._fila(bueno)["asunto"] == "PEREZ MORALES ANDREA C - ODONTOLOGIA"


# -- nóminas y certificados ----------------------------------------------------------


class TestNominas:
    def test_el_indice_y_el_paquete_llevan_sus_paginas_en_el_pdf_y_en_el_asunto(self):
        from resolutions.api.worker.nominas import nombre_del_pdf
        from resolutions.domain import nomina as n

        indice = n.Documento(clase=n.DEL_INDICE, plantilla=n.INDICE, paginas=[1, 2])
        assert nombre_del_pdf(1, indice) == "01_INDICE - PAGINAS 1-2.pdf"
        assert n.asunto(indice) == "INDICE - PAGINAS 1-2"
        listado = n.Documento(clase=n.PAQUETE, plantilla=n.LISTADO, paginas=[5, 9], fechas=[(3, 7, 1984)])
        assert nombre_del_pdf(5, listado) == "05_NOMINA - 03-07-1984 - PAGINAS 5-9.pdf"
        assert n.asunto(listado) == "NOMINA - 03-07-1984 - PAGINAS 5-9"

    def test_la_persona_sin_nombre_ni_cedula_y_la_buena(self):
        from resolutions.domain import nomina as n

        sin_datos = n.Documento(clase=n.PERSONA, plantilla=n.TARJETA, paginas=[12])
        assert n.asunto(sin_datos) == "PAGINAS 12-12 - NOMINAS"
        con_cedula = n.Documento(clase=n.PERSONA, plantilla=n.TARJETA, paginas=[12], lecturas=[n.DatosDeLaHoja(None, "9111222")])
        # La cédula va en su columna del FUID, no en el nombre.
        assert n.asunto(con_cedula) == "PAGINAS 12-12 - NOMINAS"
        buena = n.Documento(clase=n.PERSONA, plantilla=n.TARJETA, paginas=[2], lecturas=[n.DatosDeLaHoja("LOPEZ ROA CARLOS", "9111222")])
        assert n.asunto(buena) == "LOPEZ ROA CARLOS - NOMINAS"

    def test_el_certificado_sin_nombre_lleva_su_numero(self):
        from resolutions.api.worker.nominas import nombre_del_pdf
        from resolutions.domain import nomina as n

        # El PDF es su asunto con el orden delante: los dos dicen lo mismo.
        sin_nombre = n.Documento(clase=n.PERSONA, plantilla=n.CERTIFICADO, paginas=[3, 4], numero=123)
        assert n.asunto(sin_nombre) == "PAGINAS 3-4 - CERTIFICADO DE TIEMPO DE SERVICIO - No. 123"
        assert nombre_del_pdf(2, sin_nombre) == "02_PAGINAS 3-4 - CERTIFICADO DE TIEMPO DE SERVICIO - NO. 123.pdf"
        sin_nada = n.Documento(clase=n.PERSONA, plantilla=n.CERTIFICADO, paginas=[3, 4])
        assert n.asunto(sin_nada) == "PAGINAS 3-4 - CERTIFICADO DE TIEMPO DE SERVICIO"
        # La hoja manuscrita sin nombre, con el tipo de su libro.
        hoja = n.Documento(clase=n.PERSONA, plantilla=n.HOJA, paginas=[9])
        assert n.asunto(hoja, tipo_de_hoja="LIBRO DE ANOTACIONES") == "PAGINAS 9-9 - LIBRO DE ANOTACIONES"
        assert nombre_del_pdf(4, hoja, tipo_de_hoja="LIBRO DE ANOTACIONES") == "04_PAGINAS 9-9 - LIBRO DE ANOTACIONES.pdf"
        # Con nombre: «NOMBRE - CERTIFICADO DE TIEMPO DE SERVICIO», en el orden del papel.
        bueno = n.Documento(clase=n.PERSONA, plantilla=n.CERTIFICADO, paginas=[3], lecturas=[n.DatosDeLaHoja("TULIO CASTELLAR MEZA")])
        assert nombre_del_pdf(5, bueno) == "05_TULIO CASTELLAR MEZA - CERTIFICADO DE TIEMPO DE SERVICIO.pdf"


# -- libros de diplomas --------------------------------------------------------------


class TestDiplomas:
    @staticmethod
    def _registro(pagina, **datos):
        from resolutions.domain.diploma import DiplomaRecord

        return DiplomaRecord(page_number=pagina, **datos)

    def test_el_diploma_sin_cedula_nombre_ni_folio_lleva_su_fecha_y_sus_paginas(self):
        from resolutions.application.diploma_split import group_by_record

        # Sin datos: sus páginas, nunca el consecutivo «001», que no está en el papel.
        sin_datos = group_by_record([self._registro(7)]).groups[0]
        assert sin_datos.code.value == "PAGINAS-7-7"
        # Dudoso: sólo la carrera, «ODONTOLOGO», es simple: con la fecha leída delante.
        con_fecha = group_by_record([self._registro(7, graduation_date="12/12/1990", degree="ODONTOLOGO")]).groups[0]
        assert con_fecha.code.value == "12-12-1990-PAGINAS-7-7"
        assert con_fecha.title == "ODONTOLOGO"
        # Un nombre de una palabra, que no nombra el código: sus páginas igual.
        una_palabra = group_by_record([self._registro(7, name="ANA", degree="ODONTOLOGO")]).groups[0]
        assert una_palabra.code.value == "PAGINAS-7-7"
        # Con cédula creíble, la cédula basta: como siempre.
        bueno = group_by_record([self._registro(7, identity_number="45111222")]).groups[0]
        assert bueno.code.value == "45111222"

    def test_el_pdf_del_diploma_es_su_asunto_con_la_cedula(self):
        from resolutions.adapters.pymupdf_assembler import nombre_por_su_asunto
        from resolutions.application.diploma_fuid import filas_del_libro

        # «NN_NOMBRE - ESPECIALIDAD - CEDULA», sin la palabra DIPLOMA (el operador, 2026-11-28).
        (fila,) = filas_del_libro(
            [self._registro(7, name="ALBERTO FERNANDEZ", degree="odontologo", identity_number="7882907")],
            nombre_del_archivo="LIBRO 8.pdf",
        )
        assert fila.asunto == "ALBERTO FERNANDEZ - ODONTOLOGO - 7882907"
        assert nombre_por_su_asunto(7, fila.asunto, 200) == "07_ALBERTO FERNANDEZ - ODONTOLOGO - 7882907.pdf"

    def test_el_asunto_del_fuid_lleva_los_mismos_datos(self):
        from resolutions.application.diploma_fuid import filas_del_libro

        (sin_datos,) = filas_del_libro([self._registro(7)], nombre_del_archivo="LIBRO 8.pdf")
        assert sin_datos.asunto == "DIPLOMA - PAGINAS 7-7"
        # Dudoso: una cédula de cifras de menos no entra.
        (dudoso,) = filas_del_libro(
            [self._registro(7, identity_number="30761", degree="ESPECIALISTA EN GERENCIA EN SALUD")],
            nombre_del_archivo="LIBRO 8.pdf",
        )
        assert dudoso.asunto == "ESPECIALISTA EN GERENCIA EN SALUD - PAGINAS 7-7"
        (bueno,) = filas_del_libro(
            [self._registro(7, name="ANGELA MARIA RUIZ SOTO", degree="ODONTOLOGO")], nombre_del_archivo="LIBRO 8.pdf"
        )
        assert bueno.asunto == "ANGELA MARIA RUIZ SOTO - ODONTOLOGO"


# -- resoluciones ----------------------------------------------------------------------


class TestResoluciones:
    def test_las_hojas_previas_van_con_su_titulo_sin_paginas(self):
        # Nada de PAGINAS en el nombre (2026-12-11); sin título, «PORTADA» (2026-12-14).
        from resolutions.application.resolution_fuid import asunto
        from resolutions.domain.grouping import PageGroup
        from resolutions.domain.resolution_code import ResolutionCode

        previas = PageGroup(code=ResolutionCode.parse("PREVIAS-1"), page_numbers=[1, 2], title="CONSTANCIA")
        assert asunto(previas) == "CONSTANCIA"
        sin_titulo = PageGroup(code=ResolutionCode.parse("PREVIAS-1"), page_numbers=[1, 2])
        assert asunto(sin_titulo, nombre_del_archivo="UPD1 RESOLUCION N 1 AL 24.pdf") == "PORTADA"
        membrete = PageGroup(code=ResolutionCode.parse("PREVIAS-1"), page_numbers=[1], title="UNIVERSIDAD DE CARTAGENA")
        assert asunto(membrete) == "PORTADA"
        resolucion = PageGroup(code=ResolutionCode.parse("007-1998"), page_numbers=[3, 4])
        assert asunto(resolucion) == "RESOLUCION 007-1998"


# -- la red: el escritor, el FUID y la auditoría -------------------------------------


class TestLaRed:
    def test_el_escritor_ya_no_le_pone_sus_paginas_a_lo_que_se_escapo(self):
        # Desde el 2026-12-11 (el operador: «nada de PAGINAS en el nombre»): lo
        # simple queda como es, lo dice el registro y lo marca el estándar.
        from resolutions.adapters.pymupdf_assembler import sin_nombre_simple

        assert sin_nombre_simple("CEREMONIA DE GRADO", [9, 7, 8]) == "CEREMONIA DE GRADO"
        assert sin_nombre_simple("MARIA PEREZ - ENFERMERA", [7, 8]) == "MARIA PEREZ - ENFERMERA"

    def test_el_fuid_le_pone_al_asunto_el_nombre_de_su_pdf_o_sus_paginas(self):
        from resolutions.adapters.fuid_de_la_entrega import fila_del_fuid
        from resolutions.adapters.fuid_historias import CALIFICACIONES
        from resolutions.domain.historia_academica import HISTORIA_ACADEMICA

        base = {"carpeta": "UPD0000001", "archivo": "LIBRO.pdf", "pagina_inicial": 3, "pagina_final": 4}
        # Su PDF sí distingue: el asunto es ése.
        con_pdf = fila_del_fuid({**base, "tipo": CALIFICACIONES, "archivo_generado": "02_CALIFICACIONES - PAGINAS 3-4.pdf"})
        assert con_pdf.asunto == "CALIFICACIONES - PAGINAS 3-4"
        # Sin PDF que distinga: tampoco sus páginas (2026-12-11), como su PDF.
        sin_pdf = fila_del_fuid({**base, "tipo": CALIFICACIONES})
        assert "PAGINAS" not in sin_pdf.asunto
        # La historia académica conserva su N/A: la auditoría de los datos lo lee como «sin nombre».
        historia = fila_del_fuid({**base, "tipo": HISTORIA_ACADEMICA})
        assert historia.asunto == "N/A"

    def test_la_auditoria_cuenta_los_pdf_con_nombre_simple(self):
        from resolutions.application.integridad_de_los_datos import pdf_con_nombre_simple
        from resolutions.application.perfiles_de_revision import es_de_la_universidad

        pdfs = ["UPD/01_CEREMONIA DE GRADO.pdf", "UPD/02_MARIA PEREZ - ENFERMERA.pdf", "UPD/03_INDICE-PAGINAS-1-2.pdf"]
        assert pdf_con_nombre_simple(pdfs) == ["UPD/01_CEREMONIA DE GRADO.pdf"]
        assert es_de_la_universidad("Actas de grado") and es_de_la_universidad("Nóminas")
        assert not es_de_la_universidad("Caja de correspondencia") and not es_de_la_universidad("Kingspan")
