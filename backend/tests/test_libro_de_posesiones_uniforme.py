"""El libro de posesiones uniforme: cargo, persona, número y prefijo (el operador, 2026-12-14).

Nombres inventados: ninguno sale de un libro real.
"""

from __future__ import annotations

import pytest

from resolutions.domain.esqueleto_de_nombres import (
    cargo_corto,
    cargo_uniforme,
    es_nombre_de_posesion,
    nombre_de_la_posesion,
)
from resolutions.domain.libro_de_posesiones import (
    misma_persona_mal_leida,
    numero_parecido,
    numeros_que_rompen_la_serie,
    numeros_repetidos,
    una_forma_por_persona,
)
from resolutions.domain.naming import es_del_orden, orden_con_su_ancho


class TestElCargoUniforme:
    """A: lo que dice el papel no cambia; cambia cómo se escribe."""

    @pytest.mark.parametrize(
        ("leido", "uniforme"),
        [
            ("DIRECTOR DE ANAT", "DIRECTOR DE ANATOMIA"),
            ("PRACTICANTE AL HOSPITAL SANTA CLARA", "PRACTICANTE DEL HOSPITAL SANTA CLARA"),
            ("PRACTICANTE DE HOSPITAL", "PRACTICANTE DEL HOSPITAL"),
            ("PREPARADOR EN FARMACOLOGIA", "PREPARADOR DE FARMACOLOGIA"),
            ("PREPARADOR ANATOMIA", "PREPARADOR DE ANATOMIA"),
            ("PRACTICANTE DE EXTERNO", "PRACTICANTE EXTERNO"),
            ("PREPARADOR DE CARDIOTOLOGIA", "PREPARADOR DE CARDIOLOGIA"),
            ("PRACTICANTE INTERNO DEL PROP", "PRACTICANTE INTERNO DE PROPEDEUTICA"),
        ],
    )
    def test_una_sola_forma(self, leido: str, uniforme: str) -> None:
        assert cargo_uniforme(leido) == uniforme

    @pytest.mark.parametrize(
        "cargo",
        [
            "AYUDANTE DE LABORATORIO",
            "AYUDANTE DEL LABORATORIO",
            "PREPARADOR DE HEMATOLOGIA",
            "PRACTICANTE INTERNO",
            "INTERNO",
            "PRACTICANTE",
        ],
    )
    def test_lo_que_ya_es_uniforme_no_se_toca(self, cargo: str) -> None:
        assert cargo_uniforme(cargo) == cargo

    def test_el_oficio_no_se_cambia(self) -> None:
        # «INTERNO» y «PRACTICANTE INTERNO» son lo que dice cada hoja.
        assert cargo_uniforme("INTERNO") != cargo_uniforme("PRACTICANTE INTERNO")

    def test_es_idempotente(self) -> None:
        for leido in ("DIRECTOR DE ANAT", "PRACTICANTE AL HOSPITAL SANTA CLARA", "PREPARADOR EN FARMACOLOGIA"):
            una_vez = cargo_uniforme(leido)
            assert cargo_uniforme(una_vez) == una_vez

    def test_el_cargo_corto_sale_uniforme(self) -> None:
        assert cargo_corto("PREPARADOR EN FARMACOLOGIA") == "PREPARADOR DE FARMACOLOGIA"

    def test_sin_cargo(self) -> None:
        assert cargo_uniforme(None) is None
        assert cargo_uniforme("") == ""


class TestLaPersonaConUnaSolaForma:
    """B: la misma persona mal leída en el libro queda con la forma de más respaldo."""

    def test_una_palabra_a_una_letra_es_la_misma_persona(self) -> None:
        assert misma_persona_mal_leida("ALFEDRO PINZUELA", "ALFREDO PINZUELA")

    def test_con_otro_numero_de_palabras_no(self) -> None:
        assert not misma_persona_mal_leida("ADALBERTO CUESTAS", "ADALBERTO CUESTAS VILORIA")

    def test_con_la_palabra_corta_no(self) -> None:
        assert not misma_persona_mal_leida("EVARISTO PAZ", "EVARISTO PAEZ")

    def test_con_dos_palabras_distintas_no(self) -> None:
        assert not misma_persona_mal_leida("ALFEDRO PINZUELA", "ALFREDO PINZOLA")

    def test_dos_nombres_conocidos_son_dos_personas(self) -> None:
        assert not misma_persona_mal_leida("RAFAEL MORENO", "RAFAEL MOLINA", {"RAFAEL", "MORENO", "MOLINA"})

    def test_gana_la_de_palabras_conocidas(self) -> None:
        cambios = una_forma_por_persona(
            [("ALFEDRO PINZUELA", None, False), ("ALFREDO PINZUELA", None, False), ("OTRO TARMEDO", None, False)],
            {"ALFREDO"},
        )
        assert [(i, forma) for i, forma, _nota in cambios] == [(0, "ALFREDO PINZUELA")]
        assert "revíselo en el papel" in cambios[0][2]

    def test_gana_la_confirmada_por_quien_miro_la_hoja(self) -> None:
        cambios = una_forma_por_persona(
            [("CORNELIO TARMEDO", None, True), ("CORNELIO TALMEDO", None, False)],
            {"CORNELIO"},
        )
        assert [(i, forma) for i, forma, _nota in cambios] == [(1, "CORNELIO TARMEDO")]

    def test_las_hojas_solas_no_deciden(self) -> None:
        registros = [
            ("TELMO CLAVE TORDECILLA", None, False),
            ("TELMO CLAVE TORDECILLA", None, False),
            ("TELMO OLAVE TORDECILLA", None, False),
        ]
        assert una_forma_por_persona(registros, {"TELMO"}) == []

    def test_con_cedulas_distintas_son_dos_personas(self) -> None:
        registros = [("ALFEDRO PINZUELA", "1234567", False), ("ALFREDO PINZUELA", "7654321", False)]
        assert una_forma_por_persona(registros, {"ALFREDO"}) == []

    def test_con_la_misma_cedula_si_se_juntan(self) -> None:
        registros = [("ALFEDRO PINZUELA", "1234567", False), ("ALFREDO PINZUELA", "1.234.567", False)]
        assert [i for i, _forma, _nota in una_forma_por_persona(registros, {"ALFREDO"})] == [0]


class TestElNumeroDeLaSerie:
    """C: el número mal leído toma el de su serie; los repetidos se avisan."""

    @pytest.mark.parametrize(
        ("leido", "de_la_serie", "parecido"),
        [
            ("1", "5", True),
            ("937", "237", True),
            ("23", "103", True),
            ("48", "78", True),
            ("547", "577", True),
            ("12", "15", True),
            ("450", "238", False),
            ("15", "15", False),
            ("", "15", False),
        ],
    )
    def test_numero_parecido(self, leido: str, de_la_serie: str, parecido: bool) -> None:
        assert numero_parecido(leido, de_la_serie) is parecido

    def test_repara_el_que_rompe_la_serie(self) -> None:
        cambios = numeros_que_rompen_la_serie(["235", "236", "937", "238", "239"])
        assert [(i, n) for i, n, _nota in cambios] == [(2, "237")]
        assert "«937»" in cambios[0][2] and "237" in cambios[0][2]

    def test_salta_la_vecina_sin_numero(self) -> None:
        cambios = numeros_que_rompen_la_serie(["101", None, "23", "104"])
        assert [(i, n) for i, n, _nota in cambios] == [(2, "103")]

    def test_las_puntas_del_libro_no_se_tocan(self) -> None:
        assert numeros_que_rompen_la_serie(["9", "2", "3", "4", "1"]) == []

    def test_otra_serie_seguida_no_se_toca(self) -> None:
        # 450, 451, 452 entre 238 y 241: sus vecinas no cuadran con ellas.
        assert numeros_que_rompen_la_serie(["237", "238", "450", "451", "452", "241", "242"]) == []

    def test_lo_que_no_se_parece_no_se_cambia(self) -> None:
        assert numeros_que_rompen_la_serie(["10", "11", "88", "13", "14"]) == []

    def test_una_reparacion_no_arrastra_a_la_siguiente(self) -> None:
        cambios = numeros_que_rompen_la_serie(["10", "11", "72", "73", "14", "15"])
        assert cambios == []

    def test_los_repetidos_llevan_su_nota(self) -> None:
        notas = numeros_repetidos(["303", "304", "308", "308", None])
        assert [i for i, _nota in notas] == [2, 3]
        assert "diligencia 4" in notas[0][1] and "diligencia 3" in notas[1][1]


class TestLaPosesionSinNumero:
    """D: sin número en el papel, «POSESION SIN NUMERO»; nunca se salta."""

    def test_con_numero(self) -> None:
        assert nombre_de_la_posesion("PEDRO PEREZ", "INTERNO", numero="5") == "PEDRO PEREZ - POSESION No. 5 - INTERNO"

    def test_sin_numero(self) -> None:
        nombre = nombre_de_la_posesion("PEDRO PEREZ", "INTERNO")
        assert nombre == "PEDRO PEREZ - POSESION SIN NUMERO - INTERNO"
        assert es_nombre_de_posesion(nombre)


class TestElPrefijoConSuAncho:
    """D: «005_» cuando el libro trae cien PDF o más, para que se ordenen solos."""

    @pytest.mark.parametrize(
        ("orden", "total", "prefijo"),
        [(5, 30, "05"), (5, 430, "005"), (100, 430, "100"), (9, 99, "09"), (9, 100, "009"), (120, 50, "120")],
    )
    def test_orden_con_su_ancho(self, orden: int, total: int, prefijo: str) -> None:
        assert orden_con_su_ancho(orden, total) == prefijo

    def test_se_encuentra_el_pdf_con_cualquier_ancho(self) -> None:
        assert es_del_orden("05_PEDRO PEREZ - POSESION No. 5 - INTERNO.pdf", 5)
        assert es_del_orden("005_PEDRO PEREZ - POSESION No. 5 - INTERNO.pdf", 5)
        assert not es_del_orden("050_PEDRO PEREZ.pdf", 5)
        assert not es_del_orden("15_PEDRO PEREZ.pdf", 5)
