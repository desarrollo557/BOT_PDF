"""El agente que lleva al FUID lo que el buscador halló en las hojas (2026-12-10).

Los casos salen del libro de posesiones UPD3859676 (1946-1947), con nombres y
cédulas inventados: 34 actas con la fecha en N/A cuyo parámetro «fecha» sí
estaba en el informe, y tres fechas del buscador que estaban mal y no deben
llegar a la fila.
"""

from dataclasses import dataclass, field
from datetime import date

from resolutions.application.lo_hallado_al_fuid import (
    cedula_confirmada,
    el_anio_de_la_punta,
    el_anio_de_las_vecinas,
    el_nombre_de_la_vecina,
    fecha_confirmada,
    llevar_lo_hallado,
    que_no_falte_nada,
)
from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa


@dataclass
class _Lectura:
    tramo: TramoDeActa
    acta: ActaDeConsejo
    razonado: list[str] = field(default_factory=list)
    fecha_parcial: str | None = None
    fecha_descartada: str | None = None
    textos: list = field(default_factory=list)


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


def _con_nombre(desde: int, nombre: str | None, fecha: date | None, texto: str = "") -> _Lectura:
    lectura = _Lectura(TramoDeActa(desde, desde), ActaDeConsejo(fecha=fecha, nombre=nombre))
    lectura.textos = [(texto, 1.0)] if texto else []
    return lectura


class TestElNombreDeLaVecina:
    """El borrador de la diligencia lleva el nombre de la vecina del mismo día (UPD3859676 hoja 24)."""

    def test_el_borrador_con_el_apellido_de_la_vecina(self):
        borrador = _con_nombre(24, None, date(1946, 5, 13), "Se presentó el señor W. H. A. Nava rrete = con el fin")
        vecina = _con_nombre(25, "CARLOS NAVARRETE", date(1946, 5, 13))
        hallado = el_nombre_de_la_vecina([borrador, vecina])
        assert borrador.acta.nombre == "CARLOS NAVARRETE"
        assert hallado.llevados[0].campo == "nombre" and "vecina" in borrador.razonado[0]

    def test_otro_dia_no(self):
        borrador = _con_nombre(24, None, date(1946, 5, 14), "el señor W. Navarrete con el fin")
        el_nombre_de_la_vecina([borrador, _con_nombre(25, "CARLOS NAVARRETE", date(1946, 5, 13))])
        assert borrador.acta.nombre is None

    def test_sin_el_apellido_en_la_hoja_no(self):
        borrador = _con_nombre(24, None, date(1946, 5, 13), "el señor W. H. A. con el fin")
        el_nombre_de_la_vecina([borrador, _con_nombre(25, "CARLOS NAVARRETE", date(1946, 5, 13))])
        assert borrador.acta.nombre is None

    def test_dos_vecinas_que_casan_son_duda(self):
        borrador = _con_nombre(24, None, date(1946, 5, 13), "los señores Navarrete y Restrepo")
        antes = _con_nombre(23, "LUIS RESTREPO", date(1946, 5, 13))
        despues = _con_nombre(25, "CARLOS NAVARRETE", date(1946, 5, 13))
        el_nombre_de_la_vecina([antes, borrador, despues])
        assert borrador.acta.nombre is None

    def test_sin_fecha_no(self):
        borrador = _con_nombre(24, None, None, "el señor Navarrete")
        el_nombre_de_la_vecina([borrador, _con_nombre(25, "CARLOS NAVARRETE", None)])
        assert borrador.acta.nombre is None


_DILIGENCIA = (
    "Diligencia de Posesión No. 12\nEn Cartagena, a 22 de Abril de 1947. Se presentó al Despacho de la "
    "Secretaría el Señor Ernesto Pardo Ruiz, con el fin de tomar posesión del cargo de Preparador"
)


def _diligencia(*textos: str) -> _Lectura:
    lectura = _Lectura(TramoDeActa(4, 4), ActaDeConsejo(titulo="DILIGENCIA DE POSESION"))
    lectura.textos = [(texto, 1.0) for texto in textos]
    return lectura


class TestQueNoFalteNada:
    """Ningún dato vacío sin buscarlo en la hoja entera, en cada lectura (el operador, 2026-12-10)."""

    def test_dos_lecturas_iguales_llevan_cada_dato_a_la_fila(self):
        lectura = _diligencia(_DILIGENCIA, _DILIGENCIA.replace("Señor", "Sr."))
        hallado = que_no_falte_nada([lectura])
        assert lectura.acta.fecha == date(1947, 4, 22)
        assert lectura.acta.nombre == "ERNESTO PARDO RUIZ"
        assert lectura.acta.numero == "12"
        assert {llevado.campo for llevado in hallado.llevados} == {"fecha", "nombre", "numero"}
        assert any("la dicen 2 de las 2 lecturas" in linea for linea in lectura.razonado)

    def test_una_sola_lectura_no_basta_y_se_dice_lo_leido(self):
        lectura = _diligencia(_DILIGENCIA, "hoja con manchas sin texto útil")
        hallado = que_no_falte_nada([lectura])
        assert lectura.acta.fecha is None
        assert any(llevado.campo == "fecha" for llevado in hallado.en_duda)
        assert any("«22-04-1947»" in linea and "revíselo en el papel" in linea for linea in lectura.razonado)

    def test_lo_que_ninguna_lectura_trae_dice_que_no_esta_en_el_papel(self):
        lectura = _diligencia(_DILIGENCIA, _DILIGENCIA)
        que_no_falte_nada([lectura])
        assert any(
            linea.startswith("la cédula: no está en el papel") and "en sus 2 lecturas" in linea
            for linea in lectura.razonado
        )

    def test_con_una_sola_lectura_no_se_afirma_que_no_esta(self):
        lectura = _diligencia(_DILIGENCIA)
        hallado = que_no_falte_nada([lectura])
        assert not any("no está en el papel" in linea for linea in lectura.razonado)
        assert any(llevado.campo == "cedula" for llevado in hallado.en_duda)
        assert any("revíselo en el papel" in linea for linea in lectura.razonado)

    def test_no_toca_lo_que_ya_tiene_ni_la_ceremonia(self):
        lectura = _diligencia(_DILIGENCIA, _DILIGENCIA)
        lectura.acta = ActaDeConsejo(titulo="DILIGENCIA DE POSESION", fecha=date(1947, 4, 23), nombre="OTRO", numero="7", cedula="1")
        ceremonia = _Lectura(TramoDeActa(1, 1, ceremonia=True), ActaDeConsejo())
        ceremonia.textos = [(_DILIGENCIA, 1.0), (_DILIGENCIA, 1.0)]
        hallado = que_no_falte_nada([lectura, ceremonia])
        assert lectura.acta.fecha == date(1947, 4, 23) and lectura.acta.nombre == "OTRO"
        assert ceremonia.acta.fecha is None
        assert not hallado.llevados and not hallado.en_duda

    def test_en_un_acta_de_grado_sólo_busca_la_fecha(self):
        lectura = _Lectura(TramoDeActa(4, 4), ActaDeConsejo(titulo="MEDICO Y CIRUJANO"))
        lectura.textos = [(_DILIGENCIA, 1.0), (_DILIGENCIA, 1.0)]
        que_no_falte_nada([lectura])
        assert lectura.acta.fecha == date(1947, 4, 22)
        assert lectura.acta.nombre is None


class TestElAnioDeLasVecinas:
    """«a los veinte y ocho días del mes de Noviembre»: el año, de las actas de al lado (2026-12-10)."""

    _SIN_ANIO = "En Cartagena, a los veinte y ocho días del mes de Noviembre, se presentó al Despacho"

    def _libro(self, antes: date, despues: date) -> list[_Lectura]:
        hoja = _Lectura(TramoDeActa(50, 50), ActaDeConsejo(titulo="DILIGENCIA DE POSESION"))
        hoja.textos = [(self._SIN_ANIO, 1.0), (self._SIN_ANIO, 1.0)]
        return [_lectura(49, fecha=antes), hoja, _lectura(51, fecha=despues)]

    def test_las_dos_vecinas_del_mismo_anio_lo_dan(self):
        libro = self._libro(date(1946, 11, 23), date(1946, 11, 25))
        hallado = el_anio_de_las_vecinas(libro)
        assert libro[1].acta.fecha == date(1946, 11, 28)
        assert hallado.llevados[0].campo == "fecha"
        assert "el año 1946 es el de las actas vecinas" in libro[1].razonado[-1]

    def test_con_el_cambio_de_anio_vale_el_unico_que_cae_entre_las_dos(self):
        libro = self._libro(date(1946, 11, 20), date(1947, 1, 10))
        el_anio_de_las_vecinas(libro)
        assert libro[1].acta.fecha == date(1946, 11, 28)

    def test_si_no_cae_entre_las_dos_queda_en_duda(self):
        libro = self._libro(date(1946, 12, 20), date(1947, 1, 10))
        hallado = el_anio_de_las_vecinas(libro)
        assert libro[1].acta.fecha is None
        assert hallado.en_duda and "revíselo en el papel" in libro[1].razonado[-1]

    def test_sin_vecina_fechada_a_un_lado_no_se_inventa(self):
        libro = self._libro(date(1946, 11, 23), date(1946, 11, 25))
        libro[2].acta = ActaDeConsejo()
        el_anio_de_las_vecinas(libro)
        assert libro[1].acta.fecha is None

    def test_dos_lecturas_que_no_casan_no_dan_fecha(self):
        libro = self._libro(date(1946, 11, 23), date(1946, 11, 25))
        libro[1].textos = [(self._SIN_ANIO, 1.0), ("a los veinte y siete días del mes de Noviembre, se", 1.0)]
        el_anio_de_las_vecinas(libro)
        assert libro[1].acta.fecha is None


class TestElAnioDeLaPunta:
    """La primera o la última acta con el año mal leído: «mayo de 1910» en un libro de 1950 (UPD3859678)."""

    def _libro(self, primera: date, *siguientes: date) -> list[_Lectura]:
        return [_lectura(1, fecha=primera), *(_lectura(i, fecha=f) for i, f in enumerate(siguientes, start=3))]

    def test_la_primera_toma_el_anio_de_las_tres_siguientes(self):
        libro = self._libro(date(1910, 5, 2), date(1950, 6, 3), date(1950, 5, 3), date(1950, 6, 13))
        hallado = el_anio_de_la_punta(libro)
        assert libro[0].acta.fecha == date(1950, 5, 2)
        assert hallado.llevados[0].campo == "fecha"
        assert "se leyó 02-05-1910" in libro[0].razonado[-1]

    def test_la_ultima_tambien(self):
        libro = self._libro(date(1950, 5, 2), date(1950, 6, 3), date(1950, 6, 13), date(1910, 7, 1))
        el_anio_de_la_punta(libro)
        assert libro[-1].acta.fecha == date(1950, 7, 1)

    def test_a_un_anio_puede_ser_de_verdad(self):
        libro = self._libro(date(1949, 12, 2), date(1950, 1, 3), date(1950, 2, 3), date(1950, 3, 13))
        el_anio_de_la_punta(libro)
        assert libro[0].acta.fecha == date(1949, 12, 2)

    def test_con_mas_de_una_cifra_distinta_no_se_corrige(self):
        libro = self._libro(date(1876, 5, 2), date(1950, 6, 3), date(1950, 5, 3), date(1950, 6, 13))
        el_anio_de_la_punta(libro)
        assert libro[0].acta.fecha == date(1876, 5, 2)

    def test_si_las_siguientes_no_dicen_un_solo_anio_no_se_corrige(self):
        libro = self._libro(date(1910, 5, 2), date(1950, 6, 3), date(1951, 5, 3), date(1950, 6, 13))
        el_anio_de_la_punta(libro)
        assert libro[0].acta.fecha == date(1910, 5, 2)
