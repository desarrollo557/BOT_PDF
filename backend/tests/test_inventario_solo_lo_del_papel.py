"""El inventario sólo con lo del papel: D y E vacíos si el papel no los trae (el operador, 2026-12-10).

UPD3859688, actas de grado de 1958: el formulario «examen final de Grado» no
imprime número de acta y en «CONSECUTIVO Inicial» salía el folio deducido de la
esquina -- 0, 1, 2, 3, 3, 4 --. «¿Ves aquí algún número de acta? El inventario
debe estar muy limpio… si no están se dejan vacíos». Personas inventadas.
"""

from __future__ import annotations

from openpyxl import load_workbook

from resolutions.adapters.fuid_actas_de_grado import (
    escribir_fuid_de_actas_de_grado,
    fila_del_fuid,
)
from resolutions.domain.acta_grado import numero_del_examen


def _fila(**cambios):
    fila = {
        "archivo": "UPD3850001 ACTAS DE GRADO 1958-1961.pdf",
        "carpeta": "00C000001",
        "acta": "N/A",
        "nombre": "HUGO PARDO RUIZ",
        "titulo": "DOCTOR EN MEDICINA Y CIRUGIA",
        "cedula": "",
        "numero": "",
        "fecha": "25-03-1958",
        "folio_inicial": 3,
        "folio_final": 3,
        "pagina_inicial": 7,
        "pagina_final": 7,
        "tipo": "ACTA DE GRADO",
        "observaciones": "folios deducidos: la lectura de la esquina no cuadró",
    }
    fila.update(cambios)
    return fila


class TestElFormularioSinNumero:
    def test_el_examen_final_de_grado_no_lleva_el_folio_en_desde(self):
        hecha = fila_del_fuid(_fila(acta="ACTA DE EXAMEN FINAL DE GRADO"))
        assert hecha.asunto == "ACTA DE GRADO HUGO PARDO RUIZ - DOCTOR EN MEDICINA Y CIRUGIA"
        assert (hecha.consecutivo_inicial, hecha.consecutivo_final) == ("", "")
        assert hecha.fecha_inicial == hecha.fecha_final == "25/03/1958"

    def test_el_acta_de_grado_sin_numero_ni_cedula(self):
        hecha = fila_del_fuid(_fila())
        assert (hecha.consecutivo_inicial, hecha.consecutivo_final) == ("", "")

    def test_lo_impreso_si_va(self):
        hecha = fila_del_fuid(_fila(acta="ACTA DE GRADO No. 01/05", cedula="73100200"))
        assert (hecha.consecutivo_inicial, hecha.consecutivo_final) == ("01/05", "73100200")

    def test_en_el_excel_la_celda_dice_n_a_y_nunca_un_numero_deducido(self, tmp_path):
        # 2026-12-11: «no quiero campos blancos en el Excel»; lo que no está, «N/A».
        hoja = load_workbook(
            escribir_fuid_de_actas_de_grado([_fila(acta="ACTA DE EXAMEN FINAL DE GRADO")], tmp_path / "f.xlsx")
        ).active
        fila = next(numero for numero in range(1, hoja.max_row + 1) if hoja.cell(numero, 1).value == 1)
        assert hoja.cell(fila, 4).value == "N/A"
        assert hoja.cell(fila, 5).value == "N/A"


class TestLaPosesion:
    def test_desde_el_numero_de_la_diligencia_y_hasta_la_cedula(self):
        hecha = fila_del_fuid(
            _fila(
                acta="ACTA DE GRADO No. 81",
                numero="81",
                nombre="TOMAS LARA PINO",
                titulo="POSESION DEL CARGO DE PRACTICANTE INTERNO",
                cedula="156700",
                fecha="02-12-1947",
            )
        )
        assert (hecha.consecutivo_inicial, hecha.consecutivo_final) == ("81", "156700")
        assert hecha.fecha_inicial == "02/12/1947"

    def test_la_diligencia_sin_numero_ni_cedula_los_deja_vacios(self):
        hecha = fila_del_fuid(
            _fila(nombre="TOMAS LARA PINO", titulo="POSESION DEL CARGO DE PROFESOR", fecha="10-02-1921")
        )
        assert (hecha.consecutivo_inicial, hecha.consecutivo_final) == ("", "")


class TestElAnioNoEsElNumero:
    def test_el_anio_con_punto_del_titulo_del_ocr_no_es_el_acta(self):
        texto = "# - Año de 1.959.-\n\n# República de Colombia - Universidad de Cartagena\n\nEn la ciudad de Cartagena, a los nueve días"
        assert numero_del_examen(texto) is None

    def test_el_numero_impreso_junto_al_anio_se_conserva(self):
        assert numero_del_examen("Acta No. 12 - Año de 1.959\nEn la ciudad de Cartagena") == "12"


class TestElEstandarDeLaSalida:
    """La última puerta del FUID (``al_estandar``), auditando «prueba» el 2026-12-10."""

    def test_un_rotulo_no_es_un_consecutivo(self):
        from resolutions.adapters.fuid_de_la_entrega import _es_consecutivo

        for valido in ("002-1951", "01/05", "81", "05408120 A 05408124", "082-2005 BIS", "XII", "3260688", "052A"):
            assert _es_consecutivo(valido), valido
        for rotulo in ("EXAMEN SUPLETORIO", "ACTA FOLIO 5 - EXAMEN DE REVISION", "N/A", "RESOLUCION 5"):
            assert not _es_consecutivo(rotulo), rotulo

    def test_lo_que_no_se_sabe_va_na_y_nunca_en_blanco(self):
        from resolutions.adapters.fuid_de_la_entrega import al_estandar
        from resolutions.application.fuid import FuidRow

        fila = al_estandar(FuidRow(orden=1, asunto="RESOLUCION 002-1951 - Nombra", consecutivo_inicial="002-1951",
                                   consecutivo_final="EXAMEN SUPLETORIO", fecha_inicial="13/02/1951", fecha_final="13/02/1951"))
        assert (fila.codigo_trd, fila.caja, fila.tomo, fila.otro, fila.soporte, fila.frecuencia) == ("N/A",) * 6
        assert (fila.consecutivo_inicial, fila.consecutivo_final) == ("002-1951", "N/A")
        assert fila.notas == "N/A"
        assert fila.fecha_inicial == "13/02/1951"

    def test_el_examen_de_varios_se_llama_como_su_pdf_y_sin_rotulo_en_desde(self):
        hecha = fila_del_fuid(
            _fila(
                nombre="",
                titulo="EXAMEN DE REVISION",
                acta="ACTA DE EXAMEN DE GRADO",
                acta_colectiva="ACTA FOLIO 5 - EXAMEN DE REVISION",
                del_acta_entera=True,
                fecha="12-02-1926",
                resultado="Dividido en 59_EXAMEN DE REVISION VARIOS ESTUDIANTES - HUGO PARDO RUIZ.pdf",
            )
        )
        assert hecha.asunto == "EXAMEN DE REVISION VARIOS ESTUDIANTES - HUGO PARDO RUIZ"
        assert (hecha.consecutivo_inicial, hecha.consecutivo_final) == ("", "")

    def test_la_portada_sin_fecha_lleva_las_del_libro(self):
        from resolutions.adapters.fuid_de_la_entrega import filas_del_fuid

        filas = filas_del_fuid(
            [
                _fila(tipo="CEREMONIA DE GRADO", acta="PORTADA", fecha="N/A", pagina_inicial=1, pagina_final=1,
                      resultado="Dividido en 01_PORTADA - UPD0000001 LIBRO.pdf"),
                _fila(fecha="05-02-1927", pagina_inicial=2, pagina_final=2),
                _fila(fecha="01-03-1946", pagina_inicial=3, pagina_final=3),
            ]
        )
        assert [f.orden for f in filas] == [1, 2, 3]
        assert (filas[0].fecha_inicial, filas[0].fecha_final) == ("05/02/1927", "01/03/1946")
