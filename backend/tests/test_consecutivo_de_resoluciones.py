"""Las resoluciones de la UdeC van en consecutivo: la que rompe el orden va anexa a la anterior (2026-12-02)."""

from __future__ import annotations

from resolutions.application.process_document import anexadas_por_el_consecutivo
from resolutions.domain.grouping import GroupingResult, PageGroup
from resolutions.domain.resolution_code import ResolutionCode
from resolutions.domain.serie_del_legajo import anexas_por_el_consecutivo


class TestLaRegla:
    def test_la_que_salta_lejos_va_anexa_y_la_cuenta_sigue_desde_la_buena(self):
        # 20, 21, 22, 23, 98, 24: la 98 va anexa a la 23 y la 24 sigue a la 23.
        assert anexas_por_el_consecutivo([20, 21, 22, 23, 98, 24, 25]) == {4: 3}

    def test_hacia_atras_tambien_rompe_el_orden(self):
        assert anexas_por_el_consecutivo([20, 21, 22, 23, 98, 14, 24]) == {4: 3, 5: 3}

    def test_un_libro_que_no_va_en_consecutivo_no_se_toca(self):
        assert anexas_por_el_consecutivo([5, 40, 12, 98, 3]) == {}
        # Con tres seguidas todavía no: hacen falta más de 3.
        assert anexas_por_el_consecutivo([21, 22, 23, 98, 24]) == {}

    def test_el_salto_corto_no_rompe_el_orden(self):
        # Puede faltar una resolución en el libro: 23 → 25 abre su PDF.
        assert anexas_por_el_consecutivo([20, 21, 22, 23, 25, 26]) == {}

    def test_el_anio_nuevo_que_arranca_su_racha_es_una_serie_nueva(self):
        assert anexas_por_el_consecutivo([117, 118, 119, 120, 1, 2, 3, 4, 5]) == {}
        # Y el número bajo suelto, que no arranca nada, va anexo.
        assert anexas_por_el_consecutivo([117, 118, 119, 120, 1, 121, 122]) == {4: 3}

    def test_las_que_no_tienen_numero_no_cuentan(self):
        assert anexas_por_el_consecutivo([20, None, 21, 22, 23, None, 98, 24]) == {6: 4}


def _grupo(numero: str, paginas: list[int]) -> PageGroup:
    return PageGroup(code=ResolutionCode(value=numero, raw=numero), page_numbers=paginas)


class TestElLegajo:
    def test_las_hojas_de_la_anexa_van_al_pdf_de_la_anterior(self):
        legajo = GroupingResult(
            groups=[
                _grupo("020-1940", [1]),
                _grupo("021-1940", [2]),
                _grupo("022-1940", [3]),
                _grupo("023-1940", [4, 5]),
                _grupo("098-1940", [6]),
                _grupo("024-1940", [7, 8]),
            ]
        )
        anexado, motivos = anexadas_por_el_consecutivo(legajo)
        assert [g.code.value for g in anexado.groups] == ["020-1940", "021-1940", "022-1940", "023-1940", "024-1940"]
        assert anexado.groups[3].page_numbers == [4, 5, 6]
        assert "rompe el orden consecutivo" in motivos[6] and "023-1940" in motivos[6]
        # Ninguna hoja se pierde ni se repite.
        assert sorted(p for g in anexado.groups for p in g.page_numbers) == list(range(1, 9))

    def test_lo_que_no_son_numeros_de_resolucion_no_se_toca(self):
        legajo = GroupingResult(groups=[_grupo("PREVIAS-1", [1]), _grupo("RE1234567890123", [2])])
        assert anexadas_por_el_consecutivo(legajo) == (legajo, {})
