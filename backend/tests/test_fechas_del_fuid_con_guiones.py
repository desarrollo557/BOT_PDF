"""Las fechas extremas del FUID con guiones, «DD-MM-AAAA», como dice su cabecera (el operador, 2026-12-15).

Por dentro las filas siguen con barras; el formato se pone al escribir el Excel
y se quita al leer uno ya escrito, para que los FUID de antes y los de ahora se
lean igual.
"""

from __future__ import annotations

from resolutions.adapters.fuid_inventory import fecha_del_formato, fecha_interna


class TestLaFechaDelFormato:
    def test_la_fecha_entera_va_con_guiones(self) -> None:
        assert fecha_del_formato("22/04/1947") == "22-04-1947"

    def test_lo_que_no_es_una_fecha_entera_no_cambia(self) -> None:
        for valor in ("N/A", "1947", "", None, 15, "PAGINAS 1/2"):
            assert fecha_del_formato(valor) == valor


class TestLaFechaLeida:
    def test_el_fuid_nuevo_vuelve_a_las_barras(self) -> None:
        assert fecha_interna("22-04-1947") == "22/04/1947"

    def test_el_fuid_de_antes_se_lee_igual(self) -> None:
        assert fecha_interna("22/04/1947") == "22/04/1947"
        assert fecha_interna("N/A") == "N/A"

    def test_ida_y_vuelta(self) -> None:
        assert fecha_interna(fecha_del_formato("01/12/2026")) == "01/12/2026"
