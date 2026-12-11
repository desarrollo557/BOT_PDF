"""El número de la diligencia que ningún segundo lector confirmó, por la serie del libro (2026-12-11).

El operador, con la «Diligencia de Posesión No. 82» y la «No. 61» del libro de
posesiones, impresas en el papel y «N/A» en el FUID: las diligencias van
seguidas, así que la serie del libro es otra fuente para el número. Queda sólo
si algún lector leyó ese mismo número: la serie sola no pone un número que nadie
vio, y un lector solo tampoco basta (``decidir_la_cifra``).

Con datos inventados.
"""

from __future__ import annotations

from resolutions.application.acta_consejo import InventariarActa, _Lectura
from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa
from resolutions.domain.diligencia_en_el_papel import (
    DILIGENCIA_DE_POSESION,
    decidir_la_cifra,
    numeros_por_la_serie,
)


class TestLaSerie:
    def test_el_hueco_entre_81_y_83_es_82_si_un_lector_lo_leyo(self):
        resueltos = numeros_por_la_serie(["80", "81", None, "83"], [(), (), ("82", "821"), ()])
        assert [(i, n) for i, n, _ in resueltos] == [(2, "82")]
        assert "la serie del libro lo confirma (la 81 antes y la 83 después)" in resueltos[0][2]
        assert "«821»" in resueltos[0][2]

    def test_la_disputa_de_una_cifra_la_resuelve_la_serie(self):
        # El OCR y la IA «61», la IA de cerca «62»: en disputa, quedaba N/A.
        resueltos = numeros_por_la_serie(["60", None, "62"], [(), ("61", "62"), ()])
        assert [(i, n) for i, n, _ in resueltos] == [(1, "61")]

    def test_sin_ningun_lector_que_lo_diga_no_se_pone(self):
        # La serie sola no pone un número que nadie vio en el papel.
        assert numeros_por_la_serie(["81", None, "83"], [(), ("28",), ()]) == []
        assert numeros_por_la_serie(["81", None, "83"], [(), (), ()]) == []

    def test_si_la_serie_no_cuadra_no_decide(self):
        # Entre 81 y 85 caben tres, no una: la serie se rompió (una hoja que
        # falta, un número mal leído) y no dice cuál es éste.
        assert numeros_por_la_serie(["81", None, "85"], [(), ("82",), ()]) == []

    def test_varias_seguidas_sin_numero(self):
        resueltos = numeros_por_la_serie(["60", None, None, "63"], [(), ("61",), ("62", "82"), ()])
        assert [(i, n) for i, n, _ in resueltos] == [(1, "61"), (2, "62")]

    def test_al_principio_y_al_final_del_libro_con_una_vecina(self):
        assert [(i, n) for i, n, _ in numeros_por_la_serie([None, "2", "3"], [("1",), (), ()])] == [(0, "1")]
        assert [(i, n) for i, n, _ in numeros_por_la_serie(["7", "8", None], [(), (), ("9",)])] == [(2, "9")]

    def test_los_ceros_delante_no_cuentan(self):
        assert [(i, n) for i, n, _ in numeros_por_la_serie(["8", None, "10"], [(), ("09",), ()])] == [(1, "9")]

    def test_lo_que_ya_tiene_numero_no_se_toca(self):
        assert numeros_por_la_serie(["80", "81", "82"], [(), (), ("99",)]) == []


class TestLoLeidoDeCadaLector:
    def test_la_decision_sin_evidencia_dice_que_leyo_cada_uno(self):
        decision = decidir_la_cifra("el número", "821", "82", [], otra=None, sin_ceros=True)
        assert decision.valor is None
        assert decision.leidos == ("82", "821")

    def test_la_decision_con_evidencia_tambien(self):
        decision = decidir_la_cifra("el número", "82", "82", [], otra=None, sin_ceros=True)
        assert decision.valor == "82"
        assert decision.leidos == ("82",)


def _diligencia(desde: int, numero: str | None, leidos: tuple[str, ...] = ()) -> _Lectura:
    lectura = _Lectura(
        tramo=TramoDeActa(desde, desde, hojas=1),
        acta=ActaDeConsejo(titulo=DILIGENCIA_DE_POSESION, numero=numero, nombre="PEDRO PEREZ"),
        foliadas=[],
    )
    lectura.numeros_leidos = leidos
    return lectura


class TestElLibro:
    def test_la_diligencia_sin_numero_toma_el_de_la_serie_y_lo_dice(self):
        lecturas = [_diligencia(1, "81"), _diligencia(2, None, ("82",)), _diligencia(3, "83")]
        InventariarActa._numeros_de_la_serie(lecturas)

        assert lecturas[1].acta.numero == "82"
        assert any("la serie del libro lo confirma" in nota for nota in lecturas[1].razonado)

    def test_lo_que_no_es_una_diligencia_no_cuenta(self):
        portada = _Lectura(tramo=TramoDeActa(1, 1, ceremonia=True), acta=ActaDeConsejo(), foliadas=[])
        lecturas = [portada, _diligencia(2, "81"), _diligencia(3, None, ("82",)), _diligencia(4, "83")]
        InventariarActa._numeros_de_la_serie(lecturas)

        assert lecturas[2].acta.numero == "82"
