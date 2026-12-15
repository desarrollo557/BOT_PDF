"""Lo que corrigió la auditoría de la carpeta 13 (Facultad de Medicina, 2026-12-15).

* Un libro de posesiones que no numera sus diligencias no tiene números que
  revisar: «POSESION SIN NUMERO» es lo que dice el papel.
* El acta sin número que su fecha distingue no es un nombre simple.
* El recorte por largo de ruta no se lleva «POSESION SIN NUMERO» ni deja a la
  persona sola.
* El cargo leído sin «posesión del cargo de» sigue siendo una posesión.
* Los folios del acta de consejo nunca pasan de las páginas de su PDF.

Nombres inventados: ninguno sale de un libro real.
"""

from __future__ import annotations

import pytest

from resolutions.adapters.fuid_actas_de_consejo import fila_del_fuid as fila_de_acta
from resolutions.adapters.fuid_actas_de_consejo import folios_del_acta
from resolutions.domain.acta_grado import asunto_del_acta_de_grado
from resolutions.domain.esqueleto_de_nombres import (
    empieza_por_un_oficio,
    es_nombre_de_posesion,
)
from resolutions.domain.estandar_de_nombres import (
    GENERICO,
    SIN_NUMERO_LEGIBLE,
    cumplimiento_de_la_entrega,
    faltas_del_archivo,
    libro_que_no_numera_sus_posesiones,
)
from resolutions.domain.nombre_con_identificador import recortado

_PERSONAS = [
    "ANA PEREZ GOMEZ",
    "BRUNO DIAZ MORA",
    "CARLA RUIZ PENA",
    "DAVID SOTO LARA",
    "ELENA VEGA CANO",
    "FELIPE RIOS LUNA",
    "GLORIA MESA PARDO",
    "HUGO LEON SALAS",
    "INES MOLINA ROJAS",
    "JORGE CRUZ OTERO",
    "KAREN NUNEZ VIDAL",
    "LUIS BRAVO CASTRO",
]


def _sin_numero(cuantas: int) -> list[str]:
    return [
        f"{n:03d}_{p} - POSESION SIN NUMERO - PRACTICANTE INTERNO.pdf"
        for n, p in enumerate(_PERSONAS[:cuantas], 1)
    ]


def _con_numero(cuantas: int) -> list[str]:
    return [
        f"{n:03d}_{p} - POSESION No. {n} - PRACTICANTE INTERNO.pdf"
        for n, p in enumerate(_PERSONAS[:cuantas], 1)
    ]


class TestElLibroQueNoNumeraSusPosesiones:
    def test_casi_ninguna_con_numero_es_un_libro_que_no_numera(self) -> None:
        assert libro_que_no_numera_sus_posesiones(_sin_numero(11) + _con_numero(1))

    def test_un_libro_que_numera_no(self) -> None:
        assert not libro_que_no_numera_sus_posesiones(_con_numero(8) + _sin_numero(4))

    def test_pocas_posesiones_no_juzgan_el_libro(self) -> None:
        assert not libro_que_no_numera_sus_posesiones(_sin_numero(5))

    def test_en_ese_libro_sin_numero_no_es_una_falta(self) -> None:
        cumplimiento = cumplimiento_de_la_entrega(_sin_numero(12), de_la_universidad=True)
        assert SIN_NUMERO_LEGIBLE not in cumplimiento.por_regla

    def test_en_un_libro_que_numera_si(self) -> None:
        cumplimiento = cumplimiento_de_la_entrega(
            _con_numero(10) + _sin_numero(2)[:1], de_la_universidad=True
        )
        assert cumplimiento.por_regla.get(SIN_NUMERO_LEGIBLE) == 1


def test_el_acta_sin_numero_que_su_fecha_distingue_no_es_simple() -> None:
    faltas = faltas_del_archivo(
        "014_ACTA - CONSEJO DIRECTIVO - 17-01-1950.pdf", de_la_universidad=True
    )
    assert GENERICO not in {falta.regla for falta in faltas}


class TestElRecorteDeUnaPosesion:
    NOMBRE = "MARIO LOPEZ ARIAS - POSESION SIN NUMERO - PRACTICANTE INTERNO DEL HOSPITAL SANTA CLARA"

    def test_se_recorta_el_cargo_por_palabras_enteras(self) -> None:
        corto = recortado(self.NOMBRE, 70)
        assert corto == "MARIO LOPEZ ARIAS - POSESION SIN NUMERO - PRACTICANTE INTERNO"
        assert es_nombre_de_posesion(corto)

    def test_sin_sitio_para_el_cargo_queda_la_posesion(self) -> None:
        corto = recortado(self.NOMBRE, 45)
        assert corto == "MARIO LOPEZ ARIAS - POSESION SIN NUMERO"

    def test_lo_que_cabe_no_se_toca(self) -> None:
        assert recortado(self.NOMBRE, 200) == self.NOMBRE


class TestElCargoSinSuPosesion:
    LIBRO = "UPD 3850000 DILIGENCIAS DE POSESION 1921-1936.pdf"

    @pytest.mark.parametrize(
        "cargo",
        ["PROFESOR DE ANATOMIA", "SUSTITUTO DE CLINICA MEDICA", "2O PROFESOR DE FISICA"],
    )
    def test_empieza_por_un_oficio(self, cargo: str) -> None:
        assert empieza_por_un_oficio(cargo)

    @pytest.mark.parametrize("titulo", ["DOCTOR EN MEDICINA", ""])
    def test_un_titulo_no_es_un_oficio(self, titulo: str) -> None:
        assert not empieza_por_un_oficio(titulo)

    def test_un_grado_en_un_libro_de_posesiones_no_se_toca(self) -> None:
        # «MEDICO» es un oficio, pero «MEDICO Y CIRUJANO» es el grado de la hoja.
        asunto = asunto_del_acta_de_grado(
            {
                "acta": "ACTA",
                "nombre": "MARIO LOPEZ ARIAS",
                "titulo": "MEDICO Y CIRUJANO",
                "archivo": self.LIBRO,
            }
        )
        assert "POSESION" not in asunto

    def test_en_un_libro_de_posesiones_es_una_posesion(self) -> None:
        asunto = asunto_del_acta_de_grado(
            {
                "acta": "ACTA",
                "nombre": "MARIO LOPEZ ARIAS",
                "titulo": "SUSTITUTO DE CLINICA MEDICA",
                "archivo": self.LIBRO,
            }
        )
        assert (
            asunto
            == "MARIO LOPEZ ARIAS - POSESION SIN NUMERO - SUSTITUTO DE CLINICA MEDICA"
        )

    def test_en_un_libro_de_grado_no_se_toca(self) -> None:
        asunto = asunto_del_acta_de_grado(
            {
                "acta": "ACTA",
                "nombre": "MARIO LOPEZ ARIAS",
                "titulo": "SUSTITUTO DE CLINICA MEDICA",
                "archivo": "UPD 3850000 ACTAS DE GRADO 1921-1936.pdf",
            }
        )
        assert "POSESION" not in asunto


class TestLosFoliosDelActaDeConsejo:
    def test_la_esquina_mal_leida_no_pasa_de_las_paginas(self) -> None:
        # «folios 6 a 15» en un PDF de 7 páginas.
        assert folios_del_acta(
            {"folios": 10, "pagina_inicial": 3, "pagina_final": 9}
        ) == (7, 7)

    def test_unas_hojas_posibles_se_conservan(self) -> None:
        assert folios_del_acta({"folios": 4, "pagina_inicial": 1, "pagina_final": 8}) == (
            4,
            8,
        )

    def test_menos_folios_que_paginas_se_conservan(self) -> None:
        # El PDF puede traer hojas sin folio: las páginas van en «Folios SIAR».
        assert folios_del_acta({"folios": 2, "pagina_inicial": 1, "pagina_final": 9}) == (
            2,
            9,
        )

    def test_sin_folios_leidos_las_paginas(self) -> None:
        assert folios_del_acta({"pagina_inicial": 5, "pagina_final": 6}) == (2, 2)

    def test_sin_paginas_lo_leido(self) -> None:
        assert folios_del_acta({"folios": 4, "pagina_inicial": 1}) == (4, 4)

    def test_la_fila_del_fuid(self) -> None:
        fila = fila_de_acta(
            {
                "acta": "ACTA ORDINARIA",
                "numero": "015",
                "fecha": "10-08-1950",
                "folios": 10,
                "carpeta": "13. MEDICINA\\00C003276\\UPD3850000",
                "archivo": "UPD 3850000 ACTAS DE CONSEJO 1950.pdf",
                "pagina_inicial": 3,
                "pagina_final": 9,
            }
        )
        assert (fila.folios, fila.folios_siar) == (7, 7)
