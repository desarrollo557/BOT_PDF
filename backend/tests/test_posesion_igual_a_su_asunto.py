"""El PDF de la posesión se llama como su asunto del FUID: «POSESION NOMBRE CARGO …» (el operador, 2026-12-15).

«La estructura de los nombres de posesiones será POSESION + NOMBRE + CARGO»;
«en el FUID y en el nombre del PDF… entre más uniforme mejor», el PDF con su
«NNN_» delante y el asunto sin él. El número de la diligencia va en «desde», la
cédula en «hasta» y la fecha en sus columnas; sólo el nombre que se repite en
el libro lleva su fecha detrás.

Las personas y cédulas de estas pruebas son inventadas: ningún dato real va a git.
"""

from __future__ import annotations

from types import SimpleNamespace

from resolutions.application.acta_consejo import (
    SesionDeActa,
    _con_el_formato_de_la_posesion,
)
from resolutions.domain.esqueleto_de_nombres import (
    es_asunto_de_una_persona,
    es_pdf_de_posesion,
    nombre_del_pdf_de_la_posesion,
    nombre_interno_de_la_posesion,
)
from resolutions.domain.estandar_de_nombres import (
    GENERICO,
    REPETIDO,
    SIN_ALUMNO,
    SIN_TITULO,
    cumplimiento_de_la_entrega,
    es_nombre_de_posesion,
    faltas_del_archivo,
)
from resolutions.domain.nombre_con_identificador import recortado


class TestElNombreDelPdf:
    def test_es_el_asunto_sin_numero_ni_fecha(self) -> None:
        nombre = "PEDRO PEREZ - POSESION No. 5 - PREPARADOR DE BACTERIOLOGIA"
        assert nombre_del_pdf_de_la_posesion(nombre) == "POSESION PEDRO PEREZ CARGO PREPARADOR DE BACTERIOLOGIA"
        assert nombre_del_pdf_de_la_posesion("PEDRO PEREZ - POSESION SIN NUMERO - PORTERO") == (
            "POSESION PEDRO PEREZ CARGO PORTERO"
        )

    def test_la_fecha_va_detras_si_se_da(self) -> None:
        nombre = "PEDRO PEREZ - POSESION SIN NUMERO - PORTERO - ANULADA"
        assert nombre_del_pdf_de_la_posesion(nombre, fecha="22-04-1947") == (
            "POSESION PEDRO PEREZ CARGO PORTERO ANULADA - 22-04-1947"
        )

    def test_lo_que_el_agente_anadio_no_pasa_salvo_la_fecha(self) -> None:
        assert nombre_del_pdf_de_la_posesion("PEDRO PEREZ - POSESION - PROFESOR - FOLIO 9") == (
            "POSESION PEDRO PEREZ CARGO PROFESOR"
        )
        assert nombre_del_pdf_de_la_posesion("PEDRO PEREZ - POSESION - PROFESOR - 04-08-1921") == (
            "POSESION PEDRO PEREZ CARGO PROFESOR - 04-08-1921"
        )

    def test_sin_cargo_legible_no_repite_cargo(self) -> None:
        assert nombre_del_pdf_de_la_posesion("NOMBRE ILEGIBLE - POSESION SIN NUMERO - CARGO ILEGIBLE") == (
            "POSESION NOMBRE ILEGIBLE CARGO ILEGIBLE"
        )

    def test_lo_que_no_es_una_posesion_no_cambia(self) -> None:
        assert nombre_del_pdf_de_la_posesion("PEDRO PEREZ - DOCTOR EN MEDICINA") == "PEDRO PEREZ - DOCTOR EN MEDICINA"


class TestLaFormaInterna:
    def test_vuelve_al_esqueleto_para_medirse(self) -> None:
        assert nombre_interno_de_la_posesion("POSESION PEDRO PEREZ CARGO PORTERO ANULADA - 22-04-1947") == (
            "PEDRO PEREZ - POSESION - PORTERO - ANULADA - 22-04-1947"
        )
        assert nombre_interno_de_la_posesion("POSESION NOMBRE ILEGIBLE CARGO ILEGIBLE") == (
            "NOMBRE ILEGIBLE - POSESION - CARGO ILEGIBLE"
        )
        assert nombre_interno_de_la_posesion("POSESION SIN DILIGENCIAR") == "SIN DILIGENCIAR - POSESION - SIN DILIGENCIAR"

    def test_se_reconoce_con_su_orden_y_su_extension(self) -> None:
        assert es_pdf_de_posesion("POSESION PEDRO PEREZ CARGO PORTERO")
        assert es_nombre_de_posesion("005_POSESION PEDRO PEREZ CARGO PORTERO - 22-04-1947.pdf")
        assert es_asunto_de_una_persona("POSESION PEDRO PEREZ CARGO PORTERO - 22-04-1947")
        assert not es_pdf_de_posesion("RESOLUCION 038-1946")
        # El título leído no es la forma de entrega: «DEL» no es una persona.
        assert not es_pdf_de_posesion("POSESION DEL CARGO DE PROFESOR DE ANATOMIA - 1234567 - 15-05-1947")


class TestElEstandarLaMide:
    def test_la_forma_nueva_cumple(self) -> None:
        assert faltas_del_archivo("001_POSESION PEDRO PEREZ CARGO PREPARADOR DE QUIMICA.pdf", de_la_universidad=True) == []

    def test_lo_que_no_se_leyo_sigue_yendo_a_revision(self) -> None:
        reglas = {f.regla for f in faltas_del_archivo("001_POSESION NOMBRE ILEGIBLE CARGO ILEGIBLE.pdf", de_la_universidad=True)}
        # Y sin persona ni número en el nombre, nada lo distingue: genérico.
        assert reglas == {SIN_ALUMNO, SIN_TITULO, GENERICO}

    def test_un_libro_entero_con_la_forma_nueva(self) -> None:
        archivos = [f"{i:03d}_POSESION JUAN GOMEZ {apellido} CARGO PROFESOR.pdf" for i, apellido in enumerate("ABCDEFGHIJKL", 1)]
        cumplimiento = cumplimiento_de_la_entrega(archivos, de_la_universidad=True)
        assert cumplimiento.cumplen == len(archivos)

    def test_el_repetido_sin_fecha_se_dice(self) -> None:
        archivos = ["001_POSESION PEDRO PEREZ CARGO PORTERO.pdf", "002_POSESION PEDRO PEREZ CARGO PORTERO.pdf"]
        assert REPETIDO in cumplimiento_de_la_entrega(archivos, de_la_universidad=True).por_regla


class TestElRecorte:
    def test_se_acorta_la_cola_del_cargo_y_se_conserva_la_fecha(self) -> None:
        texto = "POSESION PEDRO PEREZ CARGO PROFESOR TITULAR DE PATOLOGIA EXTERNA - 22-04-1947"
        assert recortado(texto, 50) == "POSESION PEDRO PEREZ CARGO PROFESOR - 22-04-1947"

    def test_la_anulada_lo_conserva(self) -> None:
        assert recortado("POSESION PEDRO PEREZ CARGO PROFESOR TITULAR DE PATOLOGIA ANULADA", 45) == (
            "POSESION PEDRO PEREZ CARGO PROFESOR ANULADA"
        )


def _sesion(orden: int, nombre: str) -> SesionDeActa:
    return SesionDeActa(orden, nombre, ())


def _fila(sesion: int, fecha: str) -> SimpleNamespace:
    return SimpleNamespace(sesion=sesion, fecha=fecha)


class TestElLibro:
    def test_cada_posesion_con_su_forma_de_entrega(self) -> None:
        sesiones = [
            _sesion(1, "PORTADA - UPD0000001 LIBRO DE POSESION 1947-1951"),
            _sesion(2, "PEDRO PEREZ - POSESION No. 1 - PORTERO"),
            _sesion(3, "JUAN GOMEZ - POSESION No. 2 - PROFESOR DE QUIMICA"),
        ]
        filas = [_fila(1, "N/A"), _fila(2, "22-04-1947"), _fila(3, "23-04-1947")]
        nombres = [s.nombre for s in _con_el_formato_de_la_posesion(sesiones, filas)]
        assert nombres == [
            "PORTADA - UPD0000001 LIBRO DE POSESION 1947-1951",
            "POSESION PEDRO PEREZ CARGO PORTERO",
            "POSESION JUAN GOMEZ CARGO PROFESOR DE QUIMICA",
        ]

    def test_el_nombre_repetido_lleva_su_fecha_en_los_dos(self) -> None:
        sesiones = [
            _sesion(1, "PEDRO PEREZ - POSESION No. 1 - PORTERO"),
            _sesion(2, "JUAN GOMEZ - POSESION No. 2 - PROFESOR"),
            _sesion(3, "PEDRO PEREZ - POSESION No. 9 - PORTERO"),
        ]
        filas = [_fila(1, "22-04-1947"), _fila(2, "23-04-1947"), _fila(3, "02-03-1950")]
        nombres = [s.nombre for s in _con_el_formato_de_la_posesion(sesiones, filas)]
        assert nombres == [
            "POSESION PEDRO PEREZ CARGO PORTERO - 22-04-1947",
            "POSESION JUAN GOMEZ CARGO PROFESOR",
            "POSESION PEDRO PEREZ CARGO PORTERO - 02-03-1950",
        ]

    def test_sin_fecha_leida_no_se_inventa(self) -> None:
        sesiones = [_sesion(1, "PEDRO PEREZ - POSESION - PORTERO"), _sesion(2, "PEDRO PEREZ - POSESION - PORTERO")]
        nombres = [s.nombre for s in _con_el_formato_de_la_posesion(sesiones, [_fila(1, "N/A"), _fila(2, "N/A")])]
        assert nombres == ["POSESION PEDRO PEREZ CARGO PORTERO", "POSESION PEDRO PEREZ CARGO PORTERO"]


class TestElFuid:
    def test_el_asunto_es_el_pdf_sin_su_orden(self) -> None:
        from resolutions.adapters.fuid_actas_de_grado import fila_del_fuid

        fila = {
            "archivo": "UPD0000001 POSESIONES DE CARGOS 1947-1951.pdf",
            "carpeta": "00C000001",
            "acta": "DILIGENCIA DE POSESION",
            "nombre": "PEDRO PEREZ",
            "titulo": "POSESION DEL CARGO DE PORTERO",
            "numero": "1",
            "cedula": "1234567",
            "fecha": "22-04-1947",
            "pagina_inicial": 3,
            "pagina_final": 3,
            "archivo_generado": "003_POSESION PEDRO PEREZ CARGO PORTERO - 22-04-1947.pdf",
        }
        en_el_fuid = fila_del_fuid(fila)
        assert en_el_fuid.asunto == "POSESION PEDRO PEREZ CARGO PORTERO - 22-04-1947"
        assert (en_el_fuid.consecutivo_inicial, en_el_fuid.consecutivo_final) == ("1", "1234567")
        assert en_el_fuid.fecha_inicial == en_el_fuid.fecha_final == "22/04/1947"
