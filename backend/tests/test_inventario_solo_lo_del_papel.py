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
        assert hecha.asunto == "HUGO PARDO RUIZ - DOCTOR EN MEDICINA Y CIRUGIA"
        assert (hecha.consecutivo_inicial, hecha.consecutivo_final) == ("", "")
        assert hecha.fecha_inicial == hecha.fecha_final == "25/03/1958"

    def test_el_acta_de_grado_sin_numero_ni_cedula(self):
        hecha = fila_del_fuid(_fila())
        assert (hecha.consecutivo_inicial, hecha.consecutivo_final) == ("", "")

    def test_lo_impreso_si_va(self):
        hecha = fila_del_fuid(_fila(acta="ACTA DE GRADO No. 01/05", cedula="73100200"))
        assert (hecha.consecutivo_inicial, hecha.consecutivo_final) == ("01/05", "73100200")

    def test_en_el_excel_la_celda_queda_vacia_y_no_dice_n_a(self, tmp_path):
        hoja = load_workbook(
            escribir_fuid_de_actas_de_grado([_fila(acta="ACTA DE EXAMEN FINAL DE GRADO")], tmp_path / "f.xlsx")
        ).active
        fila = next(numero for numero in range(1, hoja.max_row + 1) if hoja.cell(numero, 1).value == 1)
        assert hoja.cell(fila, 4).value in (None, "")
        assert hoja.cell(fila, 5).value in (None, "")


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
