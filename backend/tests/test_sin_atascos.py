"""Ningún texto del papel puede dejar al bot pensando sin fin (2026-11-27).

El operador: «que no se trabe… un sistema que cubra todos los escenarios». La
auditoría de atascos midió dos expresiones regulares que retrocedían sin fin con
textos que el OCR sí produce, y que congelaban el proceso entero -- sin latido,
sin atender la orden de parar -- hasta que el vigilante lo daba por atascado:

* los puntos suspensivos de un resumen de la IA con una racha de puntos (las
  líneas de un formulario): 48 puntos, 40 s; 60, cerca de una hora;
* el «Ciudad. 15 de julio de 2021» de la cabeza de una carta con una racha de
  letras pegadas (el OCR de un código de barras): 80 letras, 12 s; 300, más de
  una hora.

Con cuantificadores posesivos, lo mismo de siempre y al instante.

El análisis de cuellos de botella del 2026-12-04 encontró tres más, en las actas:

* el graduado en blanco, «a ……… portador», con la racha de puntos sin «PORTA»
  detrás (el OCR leyó «P0RTADOR»): 22 puntos, 0,2 s, y el triple cada dos más;
* el estudiante en blanco con 3000 puntos: 1,4 s;
* «En la ciudad de» de la ficha de la hoja con una racha de puntos guía tras la
  ciudad: 607 letras, 5,3 s, en cada renglón de la cabeza.
"""

from __future__ import annotations

import time
from datetime import date

import pytest

from resolutions.domain.acta_consejo import sin_cortes
from resolutions.domain.acta_grado import (
    _ESTUDIANTE_EN_BLANCO,
    _graduado_en_blanco,
    acta_sin_terminar,
)
from resolutions.domain.fecha_por_estructura import _del_encabezado_de_la_cabeza
from resolutions.domain.ficha_de_la_hoja import apertura_en

#: Holgado para un equipo cargado: lo que se midió antes tardaba de segundos a horas.
TOPE = 1.0


def _cronometrar(funcion, *args, **kwargs):
    inicio = time.perf_counter()
    resultado = funcion(*args, **kwargs)
    return resultado, time.perf_counter() - inicio


class TestLosSuspensivos:
    @pytest.mark.parametrize("puntos", [48, 200, 5000])
    def test_una_racha_de_puntos_no_atasca(self, puntos):
        texto = "Se aprobó el acta de la sesión anterior " + "." * puntos
        resultado, tardo = _cronometrar(sin_cortes, texto)
        assert tardo < TOPE
        assert resultado == "Se aprobó el acta de la sesión anterior."

    @pytest.mark.parametrize(
        ("texto", "esperado"),
        [
            ("Se aprobó el acta…", "Se aprobó el acta."),
            ("Se aprobó el acta...", "Se aprobó el acta."),
            ("Se aprobó el acta . . .", "Se aprobó el acta."),
            ("Se aprobó el acta.", "Se aprobó el acta."),
            ("Se aprobó el acta", "Se aprobó el acta"),
        ],
    )
    def test_dice_lo_mismo_de_siempre(self, texto, esperado):
        assert sin_cortes(texto) == esperado


class TestLaCabezaDeLaCarta:
    @pytest.mark.parametrize("letras", [80, 350])
    def test_una_racha_de_letras_pegadas_no_atasca(self, letras):
        texto = "I" + "Il" * (letras // 2) + " documento sin fecha"
        _, tardo = _cronometrar(_del_encabezado_de_la_cabeza, texto, date(2026, 11, 27))
        assert tardo < TOPE

    def test_la_ciudad_con_punto_y_la_fecha_siguen_valiendo(self):
        texto = "Santa Rosa del Sur – Bolívar. Julio 15 de 2021 Señores ELECTRICARIBE"
        assert _del_encabezado_de_la_cabeza(texto, date(2026, 11, 27)) == date(2021, 7, 15)


class TestElFormularioEnBlanco:
    """El acta de grado con el graduado en blanco: «a ……… portador»."""

    @pytest.mark.parametrize("puntos", [40, 200, 5000])
    def test_una_racha_de_puntos_sin_portador_no_atasca(self, puntos):
        texto = "EL TITULO DE ESPECIALISTA A " + "." * puntos + " P0RTADOR DE LA CEDULA"
        resultado, tardo = _cronometrar(_graduado_en_blanco, texto)
        assert tardo < TOPE
        assert resultado is False

    def test_el_acta_entera_tampoco(self):
        texto = "AL ESTUDIANTE " + "." * 5000 + " P0RTADOR\nA " + "-" * 5000 + " P0RTADOR"
        _, tardo = _cronometrar(acta_sin_terminar, texto)
        assert tardo < TOPE

    @pytest.mark.parametrize(
        "texto",
        [
            "EN SALUD OCUPACIONAL A - - - - PORTADOR",
            "A ......... PORTADOR(A)",
            "A ___ ___ PORTADOR",
            "A " + "." * 40 + " PORTADOR",
        ],
    )
    def test_el_graduado_en_blanco_se_sigue_viendo(self, texto):
        assert _graduado_en_blanco(texto) is True

    @pytest.mark.parametrize(
        "texto",
        [
            "EL TITULO DE ESPECIALISTA A JUAN PEREZ PORTADOR",
            "A .. PORTADOR",  # dos rayas no son un renglón en blanco
            "A ...." + " " * 7 + "PORTADOR",  # siete signos tras la última raya: caben cinco
            "MARIA . . . PORTADOR",
        ],
    )
    def test_lo_que_no_es_un_graduado_en_blanco_sigue_sin_serlo(self, texto):
        assert _graduado_en_blanco(texto) is False

    def test_el_estudiante_en_blanco(self):
        assert _ESTUDIANTE_EN_BLANCO.search("AL ESTUDIANTE _______, PORTADOR")
        assert _ESTUDIANTE_EN_BLANCO.search("AL ESTUDIANTE X X X PORTADOR")
        _, tardo = _cronometrar(_ESTUDIANTE_EN_BLANCO.search, "AL ESTUDIANTE " + "." * 5000 + " X")
        assert tardo < TOPE


class TestLaCiudadDeLaApertura:
    @pytest.mark.parametrize("pares", [300, 3000])
    def test_una_racha_de_puntos_guia_tras_la_ciudad_no_atasca(self, pares):
        _, tardo = _cronometrar(apertura_en, "CIUDAD " + ".-" * pares)
        assert tardo < TOPE

    @pytest.mark.parametrize(
        "texto",
        [
            "SN LA CIUCLARL DE CARTAJENA, A LOE 15 DIAS",
            "JTTIN 1Q CIUDAD DE CARTAGENA, A LOS 27 DIAS",
            "EN IBOIADA L DO CARTAGENA, A LOO 14 DIAS",
            "EN LA CIUDAD . CARTAGENA, A LOS 3 DIAS",
        ],
    )
    def test_la_apertura_se_sigue_viendo(self, texto):
        assert apertura_en(texto) is not None
