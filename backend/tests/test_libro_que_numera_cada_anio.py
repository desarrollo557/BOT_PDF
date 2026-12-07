"""El libro de consejo que numera sus sesiones desde 1 cada año, escrito a mano.

Es la forma de UPD3859712 (Consejo Directivo de Medicina, 1960-1963): cada
acta abre con «Acta Nº X» y su fecha entre paréntesis, la numeración vuelve a
1 cada enero, y el «#» del secretario se lee como cifra o como letra. Los
números son los del libro, comprobados en el papel; los textos, inventados.
"""

from __future__ import annotations

import io
import json

from PIL import Image

from resolutions.adapters.marcas_de_la_esquina import LectorDeAnuladasConVision
from resolutions.application.acta_consejo import (
    FilaDeActa,
    _anio_por_las_vecinas,
    _con_el_numero_de_la_serie,
    _con_las_anuladas,
    _numero_por_la_serie_del_anio,
    nombre_de_la_sesion,
)
from resolutions.application.control import NullRunControl
from resolutions.domain.acta_consejo import encabezados_de_acta
from resolutions.domain.acta_grado import (
    numeros_de_la_serie,
    numeros_por_series_anuales,
    sospechosas_de_anuladas,
)
from resolutions.domain.ficha_de_la_hoja import anulada_de_la_respuesta


def _corregidos(numeros: list[str | None], anios: list[int | None]) -> dict[int, str]:
    return {
        i: c
        for i, c in enumerate(numeros_por_series_anuales(numeros, anios))
        if c is not None
    }


class TestLaSerieDeCadaAnio:
    def test_el_siete_que_parece_un_cuatro(self) -> None:
        # 1960: la 27 se lee «24», entre la 26 y la 28.
        numeros = ["23", "24", "25", "26", "24", "28", "29", "30", "31"]
        assert _corregidos(numeros, [1960] * 9) == {4: "27"}

    def test_el_numeral_leido_como_cifra(self) -> None:
        # 1962: «Acta # 4» leída «44», «# 6» leída «46» y la 7 leída «4».
        numeros = ["2", "3", "44", "5", "46", "4", "8", "9", None, "11"]
        assert _corregidos(numeros, [1962] * 10) == {2: "4", 4: "6", 5: "7", 8: "10"}

    def test_cada_enero_empieza_otra_serie(self) -> None:
        # De la 31 de 1961 a la 1 de 1962: no se toca nada por bajar.
        numeros = ["29", "30", "31", "1", "2", "3"]
        assert _corregidos(numeros, [1961, 1961, 1961, 1962, 1962, 1962]) == {}

    def test_la_que_no_cabe_justa_se_queda(self) -> None:
        # Entre la 8 y la 9 no cabe la «6» de en medio: se deja como se leyó.
        numeros = ["5", "6", "7", "8", "6", "9", "10"]
        assert _corregidos(numeros, [1961] * 7) == {}

    def test_otra_del_hueco_confirma_la_que_no_se_parece(self) -> None:
        # 1963: «Acta # 4.» leída «11»; la 5 confirma que el hueco cabe justo.
        numeros = ["1", "2", "3", "11", "5", None, "7", "8"]
        assert _corregidos(numeros, [1963] * 8) == {3: "4", 5: "6"}

    def test_el_examen_sigue_pidiendo_que_se_parezca(self) -> None:
        # Sin ``hueco_de_una`` (los exámenes de grado), la «11» no es la 4.
        assert numeros_de_la_serie(["1", "2", "3", "11", "5", "6"]) == [None] * 6
        assert (
            numeros_de_la_serie(["1", "2", "3", "11", "5", "6"], hueco_de_una=True)[3]
            == "4"
        )


class TestLaFilaConSuSerie:
    def test_el_numero_se_corrige_y_se_anota(self) -> None:
        filas = [
            {"numero": numero, "fecha": f"{dia:02d}-03-1961", "observaciones": ""}
            for dia, numero in enumerate(["15", "16", "14", "18", "19"], start=1)
        ]
        _numero_por_la_serie_del_anio(filas)
        assert filas[2]["numero"] == "17"
        assert "se leyó «14» y es el 17 de la serie de su año" in str(
            filas[2]["observaciones"]
        )

    def test_la_que_no_se_leyo_toma_su_numero_con_los_ceros_del_libro(self) -> None:
        filas = [
            {"numero": numero, "fecha": "", "observaciones": ""}
            for numero in ["021", "022", "023", "", "025"]
        ]
        _numero_por_la_serie_del_anio(filas)
        assert filas[3]["numero"] == "024"
        assert "no se leyó y es el 024" in str(filas[3]["observaciones"])


class TestElAnioPorLasVecinas:
    def test_el_uno_leido_ocho(self) -> None:
        fechas = [
            "12-01-1961",
            "12-01-1961",
            "23-01-1961",
            "30-01-1968",
            "04-02-1961",
            "13-02-1961",
        ]
        filas = [{"fecha": fecha, "observaciones": ""} for fecha in fechas]
        _anio_por_las_vecinas(filas)
        assert filas[3]["fecha"] == "30-01-1961"
        assert "se leyó 30-01-1968" in str(filas[3]["observaciones"])
        assert [fila["fecha"] for i, fila in enumerate(filas) if i != 3] == [
            f for i, f in enumerate(fechas) if i != 3
        ]

    def test_la_que_no_cae_entre_sus_vecinas_se_queda(self) -> None:
        # El 30-06 no cabe entre el 23-01 y el 04-02 con ningún año vecino.
        fechas = [
            "12-01-1961",
            "12-01-1961",
            "23-01-1961",
            "30-06-1968",
            "04-02-1961",
            "13-02-1961",
        ]
        filas = [{"fecha": fecha, "observaciones": ""} for fecha in fechas]
        _anio_por_las_vecinas(filas)
        assert filas[3]["fecha"] == "30-06-1968"


class TestElRotuloDelAnioAbreLaSesion:
    _APERTURA = (
        "En la ciudad de Cartagena a los 9 días del\n"
        "mes de Enero de 1. 962 se reunieron en el Deca-\n"
        "nato de la Facultad, los siguientes miembros del Consejo Di-\n"
        "rectivo:\n"
        "Dr. Tomas Lara Rey, Decano, quien lo preside.\n"
    )

    def test_el_anio_sin_acta_numero_uno(self) -> None:
        hoja = "184\n\n# Año de 1. 962 -\n\n" + self._APERTURA
        [encabezado] = encabezados_de_acta([hoja])
        assert (encabezado.numero, encabezado.fuerte) == ("1", True)

    def test_con_su_acta_manda_el_encabezado(self) -> None:
        hoja = "# Año de 1963\n\n# Acta f 1\n(De Enero 14/63)\n\n" + self._APERTURA
        assert [e.numero for e in encabezados_de_acta([hoja])] == ["1"]

    def test_el_anio_citado_en_el_cuerpo_no_abre(self) -> None:
        hoja = "las cuentas del año de 1962 fueron aprobadas y\n" + self._APERTURA
        assert encabezados_de_acta([hoja]) == []

    def test_sin_la_apertura_narrada_no_abre(self) -> None:
        hoja = "# Año de 1962\n\nLista de los profesores del Departamento.\n"
        assert encabezados_de_acta([hoja]) == []


#: 1961 en UPD3859712: la 7 y la 8 anuladas a mano (págs. 74 y 78) y reescritas
#: (82 y 86). El OCR leyó la 7 reescrita como «6».
_PAGINAS_DE_1961 = [53, 58, 61, 65, 68, 72, 74, 78, 82, 86, 91, 99]
_LEIDOS_DE_1961 = ["1", "2", "3", "4", "5", "6", "7", "8", "6", "8", "9", "10"]


def _filas_de_1961() -> list[FilaDeActa]:
    return [
        FilaDeActa(
            archivo="LIBRO DE ACTAS DEL CONSEJO DIRECTIVO 1961.pdf",
            acta=f"ACTA No. {numero}",
            fecha=f"{indice + 1:02d}-03-1961",
            folio_inicial="",
            folio_final="",
            folios=1,
            resumen="",
            pagina_inicial=pagina,
            pagina_final=pagina + 3,
            numero=numero,
            organo="CONSEJO DIRECTIVO",
        )
        for indice, (pagina, numero) in enumerate(
            zip(_PAGINAS_DE_1961, _LEIDOS_DE_1961, strict=True)
        )
    ]


class _LectorFalso:
    """Ve anuladas las hojas que se le digan, y anota cuáles le enseñaron."""

    def __init__(self, anuladas: set[int]) -> None:
        self.anuladas = anuladas
        self.miradas: list[int] = []

    def armar_la_hoja(self, source: object, pagina: int) -> bytes:
        return f"P{pagina}".encode()

    def esta_anulada(self, imagen: bytes, pagina: int) -> bool:
        self.miradas.append(pagina)
        return pagina in self.anuladas


class TestLasAnuladasAMano:
    def test_sospechosas_las_que_repiten_numero_y_la_anterior(self) -> None:
        sospechosas = sospechosas_de_anuladas(
            _LEIDOS_DE_1961, [1961] * len(_LEIDOS_DE_1961)
        )
        assert [_PAGINAS_DE_1961[i] for i in sospechosas] == [68, 72, 74, 78, 82, 86]

    def test_un_libro_sin_repetidos_no_se_mira(self) -> None:
        assert sospechosas_de_anuladas(["1", "2", "3", "4"], [1961] * 4) == []
        # La 27 leída «24» se corrige por la serie antes: no repite.
        assert (
            sospechosas_de_anuladas(["23", "24", "25", "26", "24", "28"], [1960] * 6)
            == []
        )

    def test_se_miran_solo_las_sospechosas_y_se_marcan(self) -> None:
        lector = _LectorFalso({74, 78})
        filas = _con_las_anuladas(None, _filas_de_1961(), lector, NullRunControl())
        assert sorted(lector.miradas) == [68, 72, 74, 78, 82, 86]
        assert [fila.pagina_inicial for fila in filas if fila.anulada] == [74, 78]
        assert "acta anulada: la hoja 74" in filas[6].observaciones

    def test_la_serie_no_cuenta_las_anuladas(self) -> None:
        filas = _con_el_numero_de_la_serie(
            _con_las_anuladas(
                None, _filas_de_1961(), _LectorFalso({74, 78}), NullRunControl()
            )
        )
        assert [fila.numero for fila in filas] == [
            "1",
            "2",
            "3",
            "4",
            "5",
            "6",
            "7",
            "8",
            "7",
            "8",
            "9",
            "10",
        ]
        assert (
            nombre_de_la_sesion(filas[6])
            == "ACTA No. 7 - CONSEJO DIRECTIVO - 07-03-1961 - ANULADA"
        )
        assert (
            nombre_de_la_sesion(filas[8]) == "ACTA No. 7 - CONSEJO DIRECTIVO - 09-03-1961"
        )

    def test_si_la_ia_no_contesta_se_queda_como_estaba(self) -> None:
        class _Caido(_LectorFalso):
            def esta_anulada(self, imagen: bytes, pagina: int) -> bool:
                raise RuntimeError("sin red")

        filas = _con_las_anuladas(None, _filas_de_1961(), _Caido(set()), NullRunControl())
        assert not any(fila.anulada for fila in filas)

    def test_la_respuesta_de_la_ia(self) -> None:
        assert (
            anulada_de_la_respuesta(
                '{"etiqueta": 74, "anulada": true, "palabra": "Anulada"}', 74
            )
            is True
        )
        assert (
            anulada_de_la_respuesta(
                '{"etiqueta": 72, "anulada": false, "palabra": null}', 72
            )
            is False
        )
        assert (
            anulada_de_la_respuesta(
                '{"etiqueta": 75, "anulada": true, "palabra": null}', 74
            )
            is None
        )
        assert anulada_de_la_respuesta('{"anulada": "sí"}', 74) is True
        assert anulada_de_la_respuesta("no sé", 74) is None


class TestElLectorDeAnuladasConVision:
    def test_ensena_la_hoja_entera_con_su_etiqueta_y_lee_la_respuesta(self) -> None:
        class _Hoja:
            def render(self, pagina: int, banda: object, dpi: int) -> bytes:
                assert (banda.x0, banda.y0, banda.x1, banda.y1) == (0.0, 0.0, 1.0, 1.0)
                salida = io.BytesIO()
                Image.new("L", (300, 400), 255).save(salida, "PNG")
                return salida.getvalue()

        class _Chat:
            def preguntar(self, texto: str, **opciones: object) -> str:
                self.texto, self.opciones = texto, opciones
                return json.dumps({"etiqueta": 74, "anulada": True, "palabra": "Anulada"})

        chat = _Chat()
        lector = LectorDeAnuladasConVision(chat)
        imagen = lector.armar_la_hoja(_Hoja(), 74)
        assert imagen and Image.open(io.BytesIO(imagen)).size == (300, 470)
        assert lector.esta_anulada(imagen, 74) is True
        assert chat.texto == "P74"
