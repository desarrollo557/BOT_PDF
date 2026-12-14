"""El PDF del acta de grado: «ACTA DE GRADO NO. N NOMBRE - TITULO» (el operador, 2026-12-14).

«De ahora las actas de grado se llamarán acta de grado número y el nombre de
la persona; y cuando no tenga número, acta de grado y el nombre». El título,
al final; el asunto del FUID, el mismo texto que el PDF; la colectiva, con el
primero pegado a su número. Los nombres son inventados.
"""

from __future__ import annotations

from resolutions.adapters.fuid_actas_de_grado import fila_del_fuid
from resolutions.domain.acta_grado import (
    es_nombre_del_acta_de_grado,
    nombre_de_la_colectiva,
    nombre_del_acta_de_grado,
    nombre_interno_del_acta_de_grado,
    numero_impreso_del_acta,
)
from resolutions.domain.esqueleto_de_nombres import es_asunto_de_una_persona
from resolutions.domain.estandar_de_nombres import (
    FORMA_AJENA,
    SIN_ALUMNO,
    faltas_del_archivo,
    faltas_del_nombre,
)
from resolutions.domain.nombre_con_identificador import recortado
from resolutions.domain.revision_de_nombres import nombre_del_asunto

PERSONA = "ELVIRA SOTOMAYOR QUINTERO"


class TestElNombre:
    def test_con_su_numero(self):
        assert (
            nombre_del_acta_de_grado(f"{PERSONA} - DOCTORA EN MEDICINA", "2")
            == f"ACTA DE GRADO NO. 2 {PERSONA} - DOCTORA EN MEDICINA"
        )

    def test_sin_numero(self):
        assert nombre_del_acta_de_grado(f"{PERSONA} - ENFERMERA", "") == f"ACTA DE GRADO {PERSONA} - ENFERMERA"
        # Un número en ceros no es un número impreso.
        assert nombre_del_acta_de_grado(f"{PERSONA} - ENFERMERA", "000") == f"ACTA DE GRADO {PERSONA} - ENFERMERA"

    def test_sin_titulo_no_repite_acta_de_grado(self):
        assert nombre_del_acta_de_grado(f"{PERSONA} - ACTA DE GRADO", "7") == f"ACTA DE GRADO NO. 7 {PERSONA}"

    def test_la_anulada_lo_dice_al_final(self):
        assert (
            nombre_del_acta_de_grado(f"{PERSONA} - ODONTOLOGA - ANULADA", "5 ANULADA")
            == f"ACTA DE GRADO NO. 5 {PERSONA} - ODONTOLOGA - ANULADA"
        )

    def test_la_barra_del_numero_va_como_en_el_archivo(self):
        assert nombre_del_acta_de_grado(f"{PERSONA} - ENFERMERA", "01/05").startswith("ACTA DE GRADO NO. 01-05 ")

    def test_es_idempotente(self):
        una_vez = nombre_del_acta_de_grado(f"{PERSONA} - ENFERMERA", "3")
        assert nombre_del_acta_de_grado(una_vez, "3") == una_vez

    def test_lo_que_no_gradua_no_cambia(self):
        for nombre in (
            f"{PERSONA} - QUINTO PREPARATORIO",
            f"{PERSONA} - EXAMEN SUPLETORIO",
            f"{PERSONA} - POSESION No. 3 - PREPARADOR",
            f"{PERSONA} - DILIGENCIA DE POSESION",
            f"{PERSONA} - ACTA DE JURADO DE TESIS",
            f"{PERSONA} - CALIFICACIONES",
        ):
            assert nombre_del_acta_de_grado(nombre, "3") == nombre

    def test_sin_persona_legible_el_identificador_tal_cual(self):
        for nombre in ("ACTA No. 38 - DOCTOR EN ODONTOLOGIA - 20-05-1953", "ACTA DE GRADO - ODONTOLOGO - 1047 - 10-12-1993"):
            assert nombre_del_acta_de_grado(nombre, "38") == nombre

    def test_ida_y_vuelta(self):
        for interno, numero in (
            (f"{PERSONA} - DOCTORA EN MEDICINA", "2"),
            (f"{PERSONA} - ENFERMERA - ANULADA", ""),
            (f"{PERSONA} - ACTA DE GRADO", "9"),
        ):
            assert nombre_interno_del_acta_de_grado(nombre_del_acta_de_grado(interno, numero)) == interno

    def test_el_numero_impreso_del_encabezado_antes_que_el_suelto(self):
        assert numero_impreso_del_acta("ACTA DE GRADO No. 01 BIS", "1") == "01 BIS"
        assert numero_impreso_del_acta("N/A", "054") == "054"
        assert numero_impreso_del_acta("N/A", "N/A") == ""


class TestLaColectiva:
    ANTES = "ACTA DE GRADO COLECTIVA No. 3 RAMIRO VELEZ ARAUJO - TERESA OSPINO MEZA - ENFERMERA"

    def test_el_primero_pegado_a_su_numero(self):
        hecho = nombre_de_la_colectiva("ACTA DE GRADO COLECTIVA No. 3 - RAMIRO VELEZ ARAUJO - TERESA OSPINO MEZA - ENFERMERA")
        assert hecho == self.ANTES
        assert nombre_de_la_colectiva(hecho) == hecho
        assert nombre_interno_del_acta_de_grado(hecho).startswith("ACTA DE GRADO COLECTIVA No. 3 - RAMIRO VELEZ ARAUJO - ")

    def test_sin_alumno_legible_no_cambia(self):
        nombre = "ACTA DE GRADO COLECTIVA - 22-12-1966 - ENFERMERA"
        assert nombre_de_la_colectiva(nombre) == nombre
        assert nombre_interno_del_acta_de_grado(nombre) == nombre


class TestLosQueMidenLoEscrito:
    def test_el_estandar_no_la_tiene_por_ajena(self):
        nombre = f"03_ACTA DE GRADO NO. 2 {PERSONA} - DOCTORA EN MEDICINA.pdf"
        reglas = {falta.regla for falta in faltas_del_nombre(nombre, de_grado=True)}
        assert not reglas & {FORMA_AJENA, SIN_ALUMNO}
        assert not faltas_del_archivo(nombre, de_la_universidad=True)
        # La forma ajena de antes, con su guion, sigue siendo falta.
        ajena = {falta.regla for falta in faltas_del_nombre(f"ACTA DE GRADO - {PERSONA} - ENFERMERA", de_grado=True)}
        assert FORMA_AJENA in ajena

    def test_el_fuid_no_le_aplica_el_reglamento_y_la_auditoria_lee_la_persona(self):
        asunto = f"ACTA DE GRADO NO. 2 {PERSONA} - DOCTORA EN MEDICINA"
        assert es_asunto_de_una_persona(asunto)
        assert es_nombre_del_acta_de_grado(asunto)
        assert nombre_del_asunto(asunto) == PERSONA
        assert nombre_del_asunto(f"ACTA DE GRADO {PERSONA} - ENFERMERA - ANULADA") == PERSONA
        assert not es_asunto_de_una_persona("ACTA DE GRADO COLECTIVA No. 3 RAMIRO VELEZ ARAUJO - ENFERMERA")

    def test_el_recorte_saca_el_titulo_antes_que_la_persona_y_el_numero(self):
        largo = f"ACTA DE GRADO NO. 12 {PERSONA} - ESPECIALISTA EN GESTION DE LA CALIDAD Y AUDITORIA EN SALUD"
        assert recortado(largo, 50) == f"ACTA DE GRADO NO. 12 {PERSONA}"
        assert recortado(largo, 70).startswith(f"ACTA DE GRADO NO. 12 {PERSONA} - ESPECIALISTA")


class TestElFuid:
    BASE = {"carpeta": "00C000001", "archivo": "a.pdf", "tipo": "ACTA DE GRADO", "nombre": PERSONA, "titulo": "ENFERMERA"}

    def test_el_asunto_es_el_mismo_texto_que_el_pdf(self):
        fila = fila_del_fuid({**self.BASE, "acta": "ACTA DE GRADO No. 082-2005", "cedula": "1047"})
        assert fila.asunto == f"ACTA DE GRADO NO. 082-2005 {PERSONA} - ENFERMERA"
        assert (fila.consecutivo_inicial, fila.consecutivo_final) == ("082-2005", "1047")

    def test_con_su_pdf_el_asunto_es_su_pdf(self):
        pdf = f"ACTA DE GRADO NO. 4 {PERSONA} - ENFERMERA"
        fila = fila_del_fuid({**self.BASE, "acta": "ACTA DE GRADO No. 4", "resultado": f"Dividido en 07_{pdf}.pdf"})
        assert fila.asunto == pdf


class TestLaCorreccionDelNumero:
    def test_el_numero_corregido_en_revision_renombra_el_pdf(self):
        from resolutions.domain.aprendizaje import NUMERO, con_el_dato_cambiado

        pdf = f"ACTA DE GRADO NO. 01-05 {PERSONA} - ENFERMERA"
        assert con_el_dato_cambiado(pdf, NUMERO, "01/05", "01/06") == f"ACTA DE GRADO NO. 01-06 {PERSONA} - ENFERMERA"
        # Un trozo del número no es el número.
        assert con_el_dato_cambiado(pdf, NUMERO, "01", "02") is None
