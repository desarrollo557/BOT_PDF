"""La portada que no trae nada no va ni en el inventario ni en un PDF (el operador, 2026-12-11).

«PORTADA - UPD3859689 EXAMENES SUPLETORIOS…», «PORTADA - UPD3859677 LIBRO DE
POSESION 1947-1951»: «no tienen nada, ni estudiante, ni fecha, ni resolución…
son portadas: no irán ni en el inventario ni en el PDF, las omitirás». Antes
(2026-12-10, «una fila por PDF») llevaban su PDF y su fila.

Con datos inventados.
"""

from __future__ import annotations

from datetime import date

import pytest

from resolutions.application.acta_consejo import (
    ActaOutcome,
    FilaDeActa,
    SesionDeActa,
    _comprobar_que_cubre,
    _Lectura,
    _sin_las_portadas_vacias,
    es_portada_vacia,
)
from resolutions.application.auditoria_de_la_entrega import auditar_un_pdf
from resolutions.domain.acta_consejo import (
    ActaDeConsejo,
    ActasDelPdf,
    FoliosDelActa,
    TramoDeActa,
)
from resolutions.domain.acta_grado import ROTULO, ROTULO_DE_CEREMONIA
from resolutions.domain.conciliacion import Huella
from resolutions.domain.piezas_de_acta import ACTA, PiezaDeActa


def _hoja(desde: int, *, sesion: str | None = None, ceremonia: bool = True, **acta) -> _Lectura:
    rotulo = ROTULO_DE_CEREMONIA if ceremonia else ROTULO
    return _Lectura(
        tramo=TramoDeActa(desde, desde, ceremonia=ceremonia, hojas=1),
        acta=ActaDeConsejo(rotulo=rotulo, sesion=sesion, **acta),
        foliadas=[],
    )


class TestQueEsUnaPortadaVacia:
    @pytest.mark.parametrize(
        "lectura",
        [
            # La carátula «Libro de Actas de Grado» o el rótulo del lomo.
            _hoja(1, sesion="PORTADA"),
            # «ACTAS UNIVERSIDAD DE CARTAGENA» a mitad del libro.
            _hoja(57, sesion="PORTADA"),
            # El separador de una facultad.
            _hoja(40, sesion="PORTADA - FACULTAD DE MEDICINA"),
            # La primera hoja que no dice qué es: «Libro de posesión 1947-1951».
            _hoja(1),
        ],
    )
    def test_se_omite(self, lectura):
        assert es_portada_vacia(lectura)

    @pytest.mark.parametrize(
        "lectura",
        [
            # Con su fecha ya no está vacía: la portada de una ceremonia fechada.
            _hoja(1, sesion="PORTADA", fecha=date(1958, 3, 25)),
            _hoja(1, sesion="PORTADA", nombre="PEDRO PEREZ"),
            _hoja(1, sesion="PORTADA", numero="12"),
            _hoja(1, sesion="PORTADA", cedula="1234567"),
            # Una hoja sin cabecera a mitad del libro no es la portada.
            _hoja(40),
            # La lista de graduandos, la resolución: dicen qué son.
            _hoja(1, sesion="LISTA DE GRADUANDOS"),
            # Un acta.
            _hoja(1, ceremonia=False, nombre="PEDRO PEREZ"),
        ],
    )
    def test_se_queda(self, lectura):
        assert not es_portada_vacia(lectura)


class TestSinLasPortadas:
    def test_se_quitan_y_se_dice_por_que(self):
        portada = _hoja(1, sesion="PORTADA")
        acta = _hoja(2, ceremonia=False, nombre="PEDRO PEREZ")
        quedan, omitidas = _sin_las_portadas_vacias([portada, acta])

        assert quedan == [acta]
        assert omitidas == [
            {
                "hojas": [1],
                "motivo": "PORTADA (hoja 1): una portada sin estudiante, fecha ni número; "
                "no va en el inventario ni en un PDF",
            }
        ]

    def test_un_pdf_que_solo_es_su_portada_la_conserva(self):
        portada = _hoja(1, sesion="PORTADA")
        assert _sin_las_portadas_vacias([portada]) == ([portada], [])

    def test_sin_portadas_no_cambia_nada(self):
        lecturas = [_hoja(1, ceremonia=False, nombre="A B"), _hoja(2, ceremonia=False, nombre="C D")]
        assert _sin_las_portadas_vacias(lecturas) == (lecturas, [])


class TestLaComprobacion:
    SESIONES = [
        SesionDeActa(1, "PEDRO PEREZ - ACTA DE GRADO", (PiezaDeActa(ACTA, 2, 2),)),
        SesionDeActa(2, "JUAN GOMEZ - ACTA DE GRADO", (PiezaDeActa(ACTA, 3, 3),)),
    ]

    def test_la_hoja_omitida_no_es_una_hoja_perdida(self):
        _comprobar_que_cubre(self.SESIONES, 3, omitidas=[1])

    def test_sin_declararla_sigue_parando(self):
        with pytest.raises(ValueError, match="no cubre el PDF entero"):
            _comprobar_que_cubre(self.SESIONES, 3)

    def test_una_hoja_omitida_no_puede_ir_tambien_en_un_pdf(self):
        with pytest.raises(ValueError, match="omitidas que también van en un PDF"):
            _comprobar_que_cubre(self.SESIONES, 3, omitidas=[1, 2])


def _fila() -> FilaDeActa:
    return FilaDeActa(
        archivo="UPD0000001 LIBRO.pdf",
        acta="PEDRO PEREZ - ACTA DE GRADO",
        fecha="N/A",
        folio_inicial="N/A",
        folio_final="N/A",
        folios=1,
        resumen="N/A",
        observaciones="",
        sesion=1,
    )


class TestElInforme:
    def test_lleva_las_hojas_omitidas_para_la_constancia(self):
        omitidas = [{"hojas": [1], "motivo": "PORTADA (hoja 1): …"}]
        resultado = ActaOutcome(
            document="UPD0000001 LIBRO.pdf",
            page_count=3,
            filas=[_fila()],
            acta=ActaDeConsejo(rotulo=ROTULO),
            folios=FoliosDelActa(),
            reparto=ActasDelPdf(tramos=()),
            hojas_omitidas=omitidas,
        )
        assert resultado.as_dict()["hojas_omitidas"] == omitidas

    def test_sin_omitidas_no_lo_lleva(self):
        resultado = ActaOutcome(
            document="UPD0000001 LIBRO.pdf",
            page_count=1,
            filas=[_fila()],
            acta=ActaDeConsejo(rotulo=ROTULO),
            folios=FoliosDelActa(),
            reparto=ActasDelPdf(tramos=()),
        )
        assert "hojas_omitidas" not in resultado.as_dict()


class TestLaAuditoriaDeCierre:
    PORTADA, A, B = (Huella(texto=letra * 8) for letra in "pab")
    TEXTOS = {1: "Libro de posesion", 2: "Diligencia de Posesion No. 1", 3: "Diligencia de Posesion No. 2"}

    def test_la_portada_omitida_no_es_una_hoja_faltante(self):
        resultado = auditar_un_pdf(
            "UPD0000001 LIBRO.pdf",
            [self.PORTADA, self.A, self.B],
            self.TEXTOS,
            {"01.pdf": [self.A], "02.pdf": [self.B]},
            omitidas=[1],
        )
        assert not any("no están en ningún PDF" in hallazgo for hallazgo in resultado.hallazgos)

    def test_sin_declararla_si_lo_es(self):
        resultado = auditar_un_pdf(
            "UPD0000001 LIBRO.pdf",
            [self.PORTADA, self.A, self.B],
            self.TEXTOS,
            {"01.pdf": [self.A], "02.pdf": [self.B]},
        )
        assert any("no están en ningún PDF entregado: 1" in hallazgo for hallazgo in resultado.hallazgos)


class TestLaConstancia:
    def test_guarda_las_omitidas_y_lee_las_viejas_sin_ellas(self, tmp_path):
        import json

        from resolutions.api.constancia import Constancia, leer

        ruta = tmp_path / "constancia.json"
        omitidas = [{"hojas": [1], "motivo": "PORTADA (hoja 1): …"}]
        ruta.write_text(json.dumps(Constancia("a.pdf", 1, 1, omitidas=omitidas).as_dict()), encoding="utf-8")
        assert leer(ruta).omitidas == omitidas

        vieja = Constancia("a.pdf", 1, 1).as_dict()
        del vieja["omitidas"]
        ruta.write_text(json.dumps(vieja), encoding="utf-8")
        assert leer(ruta).omitidas == []
