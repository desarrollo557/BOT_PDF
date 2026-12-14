"""Los libros de actas uniformes: exámenes, personas, resoluciones y actas de consejo (el operador, 2026-12-14).

Nombres inventados: ninguno sale de un libro real.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pytest

from resolutions.application.acta_consejo import (
    FilaDeActa,
    InventariarActa,
    _Lectura,
    _sin_personas_pegadas,
    tipo_del_documento_de_varios,
)
from resolutions.application.lo_hallado_al_fuid import llevar_lo_hallado
from resolutions.application.resolution_fuid import PORTADA, nombre_de_las_previas
from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa
from resolutions.domain.acta_grado import (
    con_la_fecha_al_final,
    especialidad_del_examen,
    nombre_del_acta_de_grado,
    tipo_y_materia_del_examen,
    titulos_del_examen,
)
from resolutions.domain.orden_de_las_fechas import fechas_que_rompen_el_orden
from resolutions.domain.serie_del_legajo import codigos_con_su_anio


class TestLaRevalidacionNoEsUnActaDeGrado:
    """1: el examen de revalidación no lleva «ACTA DE GRADO» delante."""

    def test_la_revalidacion_queda_como_examen(self):
        nombre = "PEDRO PEREZ - EXAMEN DE REVALIDACION - 11-10-1943"
        assert nombre_del_acta_de_grado(nombre) == nombre

    def test_el_acta_de_grado_sigue_con_su_forma(self):
        assert nombre_del_acta_de_grado("PEDRO PEREZ - DOCTOR EN MEDICINA", "2") == (
            "ACTA DE GRADO NO. 2 PEDRO PEREZ - DOCTOR EN MEDICINA"
        )


class TestUnaFormaPorPersonaEnTodoElLibro:
    """2: la misma persona mal leída, con una sola forma también en los libros de exámenes."""

    @staticmethod
    def _examen(nombre: str, desde: int, *, colectiva: bool = False) -> _Lectura:
        lectura = _Lectura(
            tramo=TramoDeActa(desde, desde),
            acta=ActaDeConsejo(rotulo="ACTA DE GRADO", titulo="EXAMEN SUPLETORIO", nombre=nombre),
            foliadas=[desde],
        )
        lectura.colectiva = colectiva
        return lectura

    def test_el_examen_mal_leido_toma_la_forma_conocida(self):
        lecturas = [self._examen("JOSE RUIZ", 1), self._examen("TOSE RUIZ", 2), self._examen("ANA VEGA", 3)]
        InventariarActa()._personas_del_libro(lecturas)
        assert [lectura.acta.nombre for lectura in lecturas] == ["JOSE RUIZ", "JOSE RUIZ", "ANA VEGA"]
        assert any("varias formas" in duda for duda in lecturas[1].acta.dudas)

    def test_el_acta_de_varios_no_entra(self):
        lecturas = [self._examen("JOSE RUIZ", 1), self._examen("TOSE RUIZ", 2, colectiva=True)]
        InventariarActa()._personas_del_libro(lecturas)
        assert lecturas[1].acta.nombre == "TOSE RUIZ"


class TestElExamenConSuForma:
    """3: el examen con su nombre oficial, su materia aparte y la fecha al final."""

    @pytest.mark.parametrize(
        ("leido", "tipo", "materia"),
        [
            ("EXAMEN SUPLETORIO DE FISIOLOGIA HUMANA", "EXAMEN SUPLETORIO", "FISIOLOGIA HUMANA"),
            ("HABILITACION EN EL CURSO DE HIGIENE", "EXAMEN DE HABILITACION", "HIGIENE"),
            ("EXAMEN DE REVALIDACION", "EXAMEN DE REVALIDACION", None),
        ],
    )
    def test_tipo_y_materia(self, leido: str, tipo: str, materia: str | None):
        assert tipo_y_materia_del_examen(leido) == (tipo, materia)

    @pytest.mark.parametrize("leido", ["EXAMEN ANUAL DE ANATOMIA", "QUINTO PREPARATORIO", "DOCTOR EN MEDICINA", "QUIMICA GENERAL"])
    def test_lo_que_no_es_uno_de_estos_examenes(self, leido: str):
        assert tipo_y_materia_del_examen(leido) is None

    def test_la_materia_va_en_su_bloque(self):
        assert especialidad_del_examen("HABILITACION EN EL CURSO DE HIGIENE") == "EXAMEN DE HABILITACION - HIGIENE"
        assert especialidad_del_examen("QUINTO PREPARATORIO") == "QUINTO PREPARATORIO"
        assert especialidad_del_examen("DOCTOR EN ODONTOLOGIA") == "DOCTOR EN ODONTOLOGIA"

    def test_el_ocr_lee_el_examen_y_la_ia_su_materia(self):
        del_ocr, de_la_ia, nota = titulos_del_examen("EXAMEN SUPLETORIO", "QUÍMICA GENERAL")
        assert del_ocr == de_la_ia == "EXAMEN SUPLETORIO DE QUIMICA GENERAL"
        assert nota and "su materia" in nota

    def test_un_examen_contra_un_titulo_de_grado_se_disputa(self):
        assert titulos_del_examen("EXAMEN DE HABILITACION", "DOCTOR EN MEDICINA Y CIRUGIA") == (
            "EXAMEN DE HABILITACION",
            "DOCTOR EN MEDICINA Y CIRUGIA",
            None,
        )

    def test_el_tipo_del_examen_de_varios_sin_su_materia(self):
        base = {"folio_inicial": 1, "folio_final": 1, "folios": 1, "resumen": "N/A", "tipo": "ACTA DE GRADO",
                "pagina_inicial": 1, "pagina_final": 1, "fecha": "N/A"}
        libro = "UPD0000007 EXAMENES SUPLETORIOS, REVISION, HABILITACION.pdf"
        con_materia = FilaDeActa(archivo=libro, acta="ACTA DE EXAMEN DE GRADO", titulo="EXAMEN SUPLETORIO DE FISIOLOGIA", **base)
        assert tipo_del_documento_de_varios(con_materia) == "EXAMEN SUPLETORIO"
        solo_materia = FilaDeActa(archivo=libro, acta="ACTA DE EXAMEN DE GRADO", titulo="QUIMICA GENERAL", **base)
        assert tipo_del_documento_de_varios(solo_materia) == "EXAMEN SUPLETORIO"

    @pytest.mark.parametrize(
        ("nombre", "queda"),
        [
            ("EXAMEN SUPLETORIO - 05-02-1946 - MEDICINA LEGAL", "EXAMEN SUPLETORIO - MEDICINA LEGAL - 05-02-1946"),
            ("PEDRO PEREZ - EXAMEN SUPLETORIO - 05-02-1946 - HIGIENE - ANULADA",
             "PEDRO PEREZ - EXAMEN SUPLETORIO - HIGIENE - 05-02-1946 - ANULADA"),
            # Sin alumno, la fecha está en el lugar de quién: no se mueve.
            ("ACTA DE GRADO COLECTIVA - 22-12-1966 - DOCTOR EN MEDICINA", "ACTA DE GRADO COLECTIVA - 22-12-1966 - DOCTOR EN MEDICINA"),
            ("PEDRO PEREZ - EXAMEN DE REVALIDACION - BIOLOGIA GENERAL - 28-02-1946",
             "PEDRO PEREZ - EXAMEN DE REVALIDACION - BIOLOGIA GENERAL - 28-02-1946"),
        ],
    )
    def test_la_fecha_al_final(self, nombre: str, queda: str):
        assert con_la_fecha_al_final(nombre) == queda

    def test_dos_alumnos_juntos_se_parten_y_van_a_revision(self):
        lectura = _Lectura(tramo=TramoDeActa(1, 1), acta=ActaDeConsejo(rotulo="ACTA DE GRADO"), foliadas=[1])
        assert _sin_personas_pegadas(lectura, ["HUGO SALAS PEDRO GOMEZ", "ANA VEGA"]) == ["HUGO SALAS", "PEDRO GOMEZ", "ANA VEGA"]
        assert any("dos personas juntas" in duda for duda in lectura.acta.dudas)

    def test_una_persona_de_cuatro_palabras_no_se_parte(self):
        lectura = _Lectura(tramo=TramoDeActa(1, 1), acta=ActaDeConsejo(rotulo="ACTA DE GRADO"), foliadas=[1])
        assert _sin_personas_pegadas(lectura, ["JOSE MARIA PEREZ GOMEZ"]) == ["JOSE MARIA PEREZ GOMEZ"]
        assert not lectura.acta.dudas


class TestLasResolucionesConSuAnio:
    """4: el número sin año toma el de la serie; las hojas previas, su título o «PORTADA»."""

    def test_el_numero_sin_anio_toma_el_de_la_serie(self):
        codigos = ["002-1962", "004-1962", "0005", "0006", "0005 BIS", "002-1963", "017-1963", "0019", "020-1963"]
        cambios = codigos_con_su_anio(codigos, [None] * len(codigos))
        assert [(i, codigo) for i, codigo, _nota in cambios] == [
            (2, "005-1962"),
            (3, "006-1962"),
            (4, "005 BIS-1962"),
            (7, "019-1963"),
        ]
        assert "revíselo en el papel" in cambios[0][2]

    def test_el_legajo_que_numera_sin_anio_no_se_toca(self):
        assert codigos_con_su_anio(["00072", "00073", "00073 BIS", "00074"], [2023, 2023, None, 2023]) == []

    def test_el_que_ya_existe_no_se_repite(self):
        cambios = codigos_con_su_anio(["004-1962", "005-1962", "0005", "006-1962"], [None, None, None, None])
        assert cambios == []

    @pytest.mark.parametrize(
        ("titulo", "nombre"),
        [("Solicitud de examen", "SOLICITUD DE EXAMEN"), (None, PORTADA), ("UNIVERSIDAD DE CARTAGENA", PORTADA), ("", PORTADA)],
    )
    def test_las_hojas_previas(self, titulo: str | None, nombre: str):
        assert nombre_de_las_previas(titulo) == nombre


class TestLasFechasEnElOrdenDelLibro:
    """5: la fecha de consejo que rompe el orden del libro, por la única que cabe con una cifra cambiada."""

    def test_el_anio_con_una_cifra_cambiada(self):
        fechas = [date(1933, 9, 20), date(1933, 9, 28), date(1936, 2, 16), date(1934, 4, 13), date(1934, 10, 16)]
        cambios = fechas_que_rompen_el_orden(fechas)
        assert [(i, nueva) for i, nueva, _nota in cambios] == [(2, date(1934, 2, 16))]

    def test_el_mes_con_una_cifra_cambiada(self):
        cambios = fechas_que_rompen_el_orden([date(1933, 1, 3), date(1933, 6, 5), date(1933, 1, 6), date(1933, 1, 10)])
        assert [(i, nueva) for i, nueva, _nota in cambios] == [(1, date(1933, 1, 5))]

    def test_la_de_solo_mes_y_anio(self):
        fechas = [date(1934, 4, 13), None, date(1934, 10, 16)]
        cambios = fechas_que_rompen_el_orden(fechas, [None, (9, 1936), None])
        assert [(i, nueva) for i, nueva, _nota in cambios] == [(1, (9, 1934))]

    def test_sin_una_sola_que_quepa_no_se_cambia_y_va_a_revision(self):
        cambios = fechas_que_rompen_el_orden([date(1932, 2, 10), date(1928, 11, 28), date(1932, 3, 10)])
        assert [(i, nueva) for i, nueva, _nota in cambios] == [(1, None)]
        assert "revísela en el papel" in cambios[0][2]

    def test_con_las_vecinas_fuera_de_orden_no_se_juzga(self):
        assert fechas_que_rompen_el_orden([date(1936, 2, 16), date(1934, 4, 13), date(1934, 10, 16)]) == []

    def test_lo_que_va_casi_en_orden_se_respeta(self):
        assert fechas_que_rompen_el_orden([date(1940, 3, 1), date(1940, 3, 12), date(1940, 3, 10)]) == []

    def test_el_paso_del_libro_de_consejo(self):
        def acta(desde: int, fecha: date | None, parcial: str | None = None) -> _Lectura:
            lectura = _Lectura(tramo=TramoDeActa(desde, desde), acta=ActaDeConsejo(rotulo="ACTA", fecha=fecha), foliadas=[desde])
            lectura.fecha_parcial = parcial
            return lectura

        lecturas = [acta(1, date(1934, 4, 13)), acta(2, None, "09-1936"), acta(3, date(1934, 10, 16)), acta(4, date(1934, 11, 2))]
        InventariarActa._fechas_del_orden_del_libro(lecturas)
        assert lecturas[1].fecha_parcial == "09-1934"
        assert any("fuera del orden del libro" in duda for duda in lecturas[1].acta.dudas)


@dataclass
class _LecturaDelHallado:
    tramo: TramoDeActa
    acta: ActaDeConsejo
    razonado: list[str] = field(default_factory=list)
    fecha_parcial: str | None = None
    fecha_descartada: str | None = None
    textos: list = field(default_factory=list)


class TestLaFechaHalladaPorElOrden:
    """5: de lo que halló el buscador sin confirmar, la única que cabe entre las vecinas."""

    @staticmethod
    def _hallado(valor: str) -> dict:
        return {"parametro": "fecha", "valor": valor, "probabilidad": 0.99, "rotulo": "CARTAGENA", "cita": "a los ... días"}

    def _libro(self, *valores: str):
        lecturas = [
            _LecturaDelHallado(TramoDeActa(1, 1), ActaDeConsejo(fecha=date(1937, 1, 15))),
            _LecturaDelHallado(TramoDeActa(2, 2), ActaDeConsejo()),
            _LecturaDelHallado(TramoDeActa(3, 3), ActaDeConsejo(fecha=date(1937, 2, 5))),
        ]
        llevar_lo_hallado(lecturas, {2: [self._hallado(valor) for valor in valores]})
        return lecturas[1]

    def test_la_unica_que_cabe_se_lleva_y_va_a_revision(self):
        lectura = self._libro("22-01-1937", "22-01-1957")
        assert lectura.acta.fecha == date(1937, 1, 22)
        assert any("cabe entre las actas vecinas" in duda for duda in lectura.acta.dudas)

    def test_si_caben_dos_no_se_lleva_ninguna(self):
        assert self._libro("21-01-1937", "22-01-1937").acta.fecha is None
