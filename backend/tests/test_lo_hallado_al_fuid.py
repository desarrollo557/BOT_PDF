"""El agente que lleva al FUID lo que el buscador halló en las hojas (2026-12-10).

Los casos salen del libro de posesiones UPD3859676 (1946-1947), con nombres y
cédulas inventados: 34 actas con la fecha en N/A cuyo parámetro «fecha» sí
estaba en el informe, y tres fechas del buscador que estaban mal y no deben
llegar a la fila.
"""

from dataclasses import dataclass, field
from datetime import date

from src.resolutions.application.lo_hallado_al_fuid import (
    cedula_confirmada,
    fecha_confirmada,
    llevar_lo_hallado,
)
from src.resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa


@dataclass
class _Lectura:
    tramo: TramoDeActa
    acta: ActaDeConsejo
    razonado: list[str] = field(default_factory=list)
    fecha_parcial: str | None = None
    fecha_descartada: str | None = None


def _lectura(desde: int, hasta: int | None = None, *, fecha: date | None = None, cedula: str | None = None, ceremonia=False):
    return _Lectura(TramoDeActa(desde, hasta or desde, ceremonia=ceremonia), ActaDeConsejo(fecha=fecha, cedula=cedula))


def _fecha(valor: str, cita: str, probabilidad: float = 0.9985) -> dict:
    return {"parametro": "fecha", "valor": valor, "probabilidad": probabilidad, "rotulo": "CARTAGENA", "cita": cita}


def _cedula(valor: str, cita: str, probabilidad: float = 0.988) -> dict:
    return {"parametro": "cedula", "valor": valor, "probabilidad": probabilidad, "rotulo": "CC", "cita": cita}


#: Dos actas ya fechadas que dan los años del libro: 1946-1947.
def _vecinas():
    return [_lectura(90, fecha=date(1946, 5, 3)), _lectura(91, fecha=date(1947, 2, 28))]


class TestLaFecha:
    def test_la_fecha_hallada_y_confirmada_llega_a_la_fila(self):
        lectura = _lectura(2)
        cita = "En Cartagena, a 25 de Abril de 1946. Se presentó al Despacho de la Secretaría el señor Juan Pérez"
        hallado = llevar_lo_hallado([lectura, *_vecinas()], {2: [_fecha("25-04-1946", cita)]})
        assert lectura.acta.fecha == date(1946, 4, 25)
        assert len(hallado.llevados) == 1 and not hallado.en_duda
        assert "25-04-1946" in lectura.razonado[0] and "hoja 2" in lectura.razonado[0]

    def test_la_busca_en_todas_las_hojas_del_acta(self):
        lectura = _lectura(5, 7)
        llevar_lo_hallado([lectura, *_vecinas()], {7: [_fecha("29-04-1946", "En Cartagena, a 29 de Abril de 1946. Se")]})
        assert lectura.acta.fecha == date(1946, 4, 29)

    def test_la_del_anio_en_letras_tambien(self):
        lectura = _lectura(3)
        cita = "En Cartagena, a 15 de julio de mil novecientos cuarenta y seis se presentó al Despacho"
        llevar_lo_hallado([lectura, *_vecinas()], {3: [_fecha("15-07-1946", cita)]})
        assert lectura.acta.fecha == date(1946, 7, 15)

    def test_si_la_cita_dice_otro_dia_no_se_lleva(self):
        # El buscador leyó 20 en «veinte y tres».
        lectura = _lectura(4)
        cita = "En Cartagena, a los veinte y tres días del mes de Diciembre de 1946"
        hallado = llevar_lo_hallado([lectura, *_vecinas()], {4: [_fecha("20-12-1946", cita)]})
        assert lectura.acta.fecha is None
        assert hallado.en_duda and "revísela en el papel" in lectura.razonado[0]

    def test_la_cita_que_no_trae_la_fecha_no_la_confirma(self):
        lectura = _lectura(6)
        llevar_lo_hallado([lectura, *_vecinas()], {6: [_fecha("25-04-1946", '# "Universidad de Cartagena"')]})
        assert lectura.acta.fecha is None

    def test_un_anio_fuera_del_libro_no_se_lleva(self):
        # 1966 por 1946: la cita lo dice igual de mal, pero el libro es de 1946-1947.
        lectura = _lectura(8)
        hallado = llevar_lo_hallado(
            [lectura, *_vecinas()], {8: [_fecha("21-12-1966", "En Cartagena, a 21 de Diciembre de 1966. Se")]}
        )
        assert lectura.acta.fecha is None and hallado.en_duda

    def test_dos_fechas_distintas_en_el_acta_son_duda(self):
        lectura = _lectura(10, 11)
        parametros = {
            10: [_fecha("07-05-1946", "En Cartagena, a 7 de Mayo de 1946. Se presentó")],
            11: [_fecha("08-05-1946", "En Cartagena a 8 de Mayo de 1946. Se presentó")],
        }
        hallado = llevar_lo_hallado([lectura, *_vecinas()], parametros)
        assert lectura.acta.fecha is None and hallado.en_duda and not hallado.llevados

    def test_la_fecha_que_la_fila_ya_trae_no_se_toca(self):
        lectura = _lectura(12, fecha=date(1946, 5, 3))
        hallado = llevar_lo_hallado([lectura], {12: [_fecha("06-05-1946", "En Cartagena, a 6 de Mayo de 1946.")]})
        assert lectura.acta.fecha == date(1946, 5, 3)
        assert not hallado.llevados and not hallado.en_duda and not lectura.razonado

    def test_ni_la_descartada_ni_la_parcial(self):
        descartada = _lectura(13)
        descartada.fecha_descartada = "13-02-1940"
        parcial = _lectura(14)
        parcial.fecha_parcial = "02-1947"
        parametros = {
            13: [_fecha("13-02-1947", "En Cartagena a 13 de Febrero de 1947.")],
            14: [_fecha("12-02-1947", "En Cartagena a 12 de Febrero de 1947.")],
        }
        llevar_lo_hallado([descartada, parcial, *_vecinas()], parametros)
        assert descartada.acta.fecha is None and parcial.acta.fecha is None

    def test_las_hojas_de_la_ceremonia_no_llevan_fila(self):
        portada = _lectura(1, ceremonia=True)
        hallado = llevar_lo_hallado([portada, *_vecinas()], {1: [_fecha("25-04-1946", "En Cartagena, a 25 de Abril de 1946.")]})
        assert portada.acta.fecha is None and not hallado.llevados

    def test_sin_actas_fechadas_no_hay_rango_y_basta_la_confirmacion(self):
        lectura = _lectura(2)
        llevar_lo_hallado([lectura], {2: [_fecha("25-04-1946", "En Cartagena, a 25 de Abril de 1946.")]})
        assert lectura.acta.fecha == date(1946, 4, 25)

    def test_sin_parametros_no_hace_nada(self):
        lectura = _lectura(2)
        hallado = llevar_lo_hallado([lectura], {})
        assert lectura.acta.fecha is None and not hallado.llevados and not hallado.en_duda


class TestLaCedula:
    def test_la_cedula_segura_tras_cc_llega_a_la_fila(self):
        lectura = _lectura(20, fecha=date(1946, 11, 20))
        hallado = llevar_lo_hallado([lectura], {20: [_cedula("2091188", "presento c.c. #2091188 B/quilla por lo que se")]})
        assert lectura.acta.cedula == "2091188"
        assert hallado.llevados[0].campo == "cedula"

    def test_la_de_baja_probabilidad_no(self):
        lectura = _lectura(21, fecha=date(1946, 11, 20))
        llevar_lo_hallado([lectura], {21: [_cedula("8052124", "presentó cc. #8052124 de Cartagena", 0.2314)]})
        assert lectura.acta.cedula is None

    def test_la_que_la_cita_no_trae_tras_cc_no(self):
        assert cedula_confirmada(_cedula("2894122", "El señor 2894122 de Cartagena")) is None

    def test_la_que_la_fila_ya_trae_no_se_toca(self):
        lectura = _lectura(22, fecha=date(1946, 11, 20), cedula="2433504")
        llevar_lo_hallado([lectura], {22: [_cedula("2033504", "presentó c.c. #2033504 Cartagena")]})
        assert lectura.acta.cedula == "2433504"

    def test_dos_cedulas_distintas_son_duda(self):
        lectura = _lectura(23, 24, fecha=date(1946, 11, 20))
        parametros = {
            23: [_cedula("2660583", "presentó cc. #2660583 Cartagena")],
            24: [_cedula("2660425", "presentó cc. #2660425 Cartagena")],
        }
        hallado = llevar_lo_hallado([lectura], parametros)
        assert lectura.acta.cedula is None and hallado.en_duda


class TestLasDosLecturas:
    def test_fecha_confirmada_exige_la_misma_fecha(self):
        assert fecha_confirmada(_fecha("25-04-1946", "En Cartagena, a 25 de Abril de 1946.")) == date(1946, 4, 25)
        assert fecha_confirmada(_fecha("13-02-1940", "En Cartagena a trece (13) de Febreo de mil nove-")) is None
        assert fecha_confirmada(_fecha("no es fecha", "En Cartagena, a 25 de Abril de 1946.")) is None

    def test_el_resumen_para_el_informe(self):
        lectura = _lectura(2)
        hallado = llevar_lo_hallado([lectura], {2: [_fecha("25-04-1946", "En Cartagena, a 25 de Abril de 1946.")]})
        resumen = hallado.como_dict()
        assert resumen["llevados"] == 1 and resumen["en_duda"] == 0
        assert resumen["detalle"][0] | {"cita": ""} == {
            "sesion": 1,
            "campo": "fecha",
            "valor": "25-04-1946",
            "pagina": 2,
            "cita": "",
            "estado": "llevado",
        }
