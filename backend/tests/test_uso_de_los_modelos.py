"""El uso de los modelos en el proceso: deja rastro y no impone (2026-11-28).

Cada habilidad pide el modelo adoptado por su nombre (``application/modelos_en_uso``).
Aquí se le da uno de juguete y se mira que:

* el corrector de nombres sólo cambia lo que otra lectura del mismo papel sostiene;
* el juez local de costuras decide sólo seguro, nunca contra una regla del operador;
* el modelo del formato avisa «FORMATO NUEVO» sin desviar nada;
* la holgura del orden de las fechas es la del libro;
* todo lo que decide un modelo lo dice: «decidido por el modelo X vN con confianza 0,93».
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

import pytest

from resolutions.application import modelos_en_uso
from resolutions.application.modelos_en_uso import ModeloActivo
from resolutions.application.revisor_de_cortes import Patrones, revisar_los_cortes
from resolutions.application.revisor_de_nombres import PorRevisar, revisar_los_nombres
from resolutions.domain.grouping import GroupingResult, PageGroup
from resolutions.domain.historia_medicina import NombreVotado
from resolutions.domain.modelo_de_costuras import CORTE, UNION, Dictamen
from resolutions.domain.modelo_de_formato import Reconocido
from resolutions.domain.modelo_de_nombres import ModeloDeNombres, ParLeidoConfirmado
from resolutions.domain.resolution_code import ResolutionCode
from resolutions.domain.revision_de_nombres import A_REVISION


@pytest.fixture(autouse=True)
def _sin_modelos_al_salir():
    yield
    modelos_en_uso.desactivar()


def _con(**modelos):
    """Enciende los modelos de juguete de este «trabajo», con la bolsa de muestras."""
    activos = {nombre: ModeloActivo(nombre, version, modelo) for nombre, (version, modelo) in modelos.items()}
    modelos_en_uso.activar(activos.get)


# -- nombres -------------------------------------------------------------------------------------------


def _corrector() -> ModeloDeNombres:
    pares = [ParLeidoConfirmado("EUQENIA", "EUGENIA", 1.0, "UPD1"), ParLeidoConfirmado("PEREZ", "PEREZ", 1.0, "UPD1")]
    modelo = ModeloDeNombres.entrenar(pares, {"EUGENIA": 3, "PEREZ": 4, "GOMEZ": 4})
    modelo.umbral = 0.5
    return modelo


def _persona(*lecturas: str) -> PorRevisar:
    votado = NombreVotado("EUQENIA PEREZ GOMEZ", "EUQENIA PEREZ GOMEZ", ("EUQENIA",))
    return PorRevisar(clave=1, lecturas=lecturas, votado=votado, pagina=4)


class TestElCorrectorDeNombresEnElProceso:
    def test_corrige_lo_que_otra_lectura_sostiene_y_lo_dice(self):
        _con(nombres=(3, _corrector()))
        [revisado] = revisar_los_nombres(
            [_persona("EUQENIA PEREZ GOMEZ", "EUGENIA PERES GOMEZ")], documento="UPD1/LIBRO.pdf"
        ).values()
        assert revisado.nombre == "EUGENIA PEREZ GOMEZ"
        assert revisado.por_el_modelo.startswith("decidido por el modelo nombres v3 con confianza 0,")
        assert "«EUQENIA» → «EUGENIA»" in revisado.por_el_modelo
        assert not revisado.por_la_ia
        assert revisado.detalle["por_el_modelo"] == revisado.por_el_modelo
        assert modelos_en_uso.usos()["nombres"] == {"version": 3, "consultas": 1, "decisiones": 1}

    def test_no_impone_lo_que_ningun_lector_vio(self):
        _con(nombres=(3, _corrector()))
        [revisado] = revisar_los_nombres(
            [_persona("EUQENIA PEREZ GOMEZ", "EUQENIA PERES GOMEZ")], documento="UPD1/LIBRO.pdf"
        ).values()
        # Ninguna lectura trae EUGENIA: queda lo votado, a la Revisión como siempre.
        assert revisado.nombre == "EUQENIA PEREZ GOMEZ"
        assert revisado.por_el_modelo is None
        assert revisado.estado == A_REVISION

    def test_sin_modelo_todo_sigue_igual(self):
        modelos_en_uso.desactivar()
        [revisado] = revisar_los_nombres(
            [_persona("EUQENIA PEREZ GOMEZ", "EUGENIA PERES GOMEZ")], documento="UPD1/LIBRO.pdf"
        ).values()
        assert revisado.nombre == "EUQENIA PEREZ GOMEZ" and revisado.por_el_modelo is None


# -- costuras --------------------------------------------------------------------------------------------


@dataclass
class _JuezLocal:
    """Un modelo de costuras de juguete: dice lo mismo, con la confianza que se le dé."""

    decision: str
    confianza: float

    def dictamen(self, rasgos):
        return Dictamen(self.decision, self.confianza, self.confianza >= 0.95)


#: Dos hojas cortadas por las reglas con la frase que sigue de una a otra: fuera
#: del margen (una prueba débil), sin ser un error seguro.
TEXTOS = {
    1: "CONTRATO DE TRANSACCION\nEl cliente se compromete a pagar la",
    2: "suma acordada en las cuotas mensuales del acuerdo\nfirmas de las partes",
}


def _dos_documentos() -> GroupingResult:
    return GroupingResult(
        groups=[
            PageGroup(code=ResolutionCode("01"), page_numbers=[1]),
            PageGroup(code=ResolutionCode("02"), page_numbers=[2]),
        ]
    )


class TestElJuezLocalDeCosturas:
    def test_decide_seguro_sin_la_ia_y_deja_rastro(self):
        _con(costuras=(2, _JuezLocal(UNION, 0.99)))
        revision = revisar_los_cortes(_dos_documentos(), TEXTOS, Patrones())
        assert [g.page_numbers for g in revision.grupos.groups] == [[1, 2]]
        [movimiento] = revision.movimientos
        assert movimiento.por == "el modelo de costuras v2"
        assert "decidido por el modelo costuras v2 con confianza 0,99" in movimiento.motivo
        assert revision.por_el_modelo == 1 and revision.as_dict()["decididas_por_el_modelo"] == 1
        assert revision.fuera[0]["resultado"] == "corregida por el modelo"
        # Y la costura queda apuntada para aprender, con lo que quedó al final.
        [costura] = modelos_en_uso.entregar()["costura"]
        assert (costura["inicial"], costura["final"], costura["decidido_por"]) == (CORTE, UNION, "modelo")

    def test_sin_confianza_sigue_lo_de_hoy(self):
        _con(costuras=(2, _JuezLocal(UNION, 0.7)))
        revision = revisar_los_cortes(_dos_documentos(), TEXTOS, Patrones())
        assert [g.page_numbers for g in revision.grupos.groups] == [[1], [2]]
        assert revision.por_el_modelo == 0 and revision.en_revision

    def test_nunca_contra_una_regla_del_operador(self):
        _con(costuras=(2, _JuezLocal(CORTE, 0.99)))
        # La hoja 2 abre documento por una regla y quedó dentro de otro: lo decide la regla, no el modelo.
        unidos = GroupingResult(groups=[PageGroup(code=ResolutionCode("01"), page_numbers=[1, 2])])
        revision = revisar_los_cortes(unidos, TEXTOS, Patrones(abren=frozenset({2}), fijas=frozenset({2})))
        assert revision.por_el_modelo == 0
        assert [g.page_numbers for g in revision.grupos.groups] == [[1, 2]]


# -- formato ---------------------------------------------------------------------------------------------


@dataclass
class _Formato:
    nuevo: bool

    def del_pdf(self, textos):
        return Reconocido("Caja de correspondencia", 0.42, 0.3, self.nuevo, len(textos), -9.5)


class TestElFormatoNuevo:
    def test_avisa_con_sus_titulos_y_su_rastro_sin_desviar(self):
        from resolutions.api.worker import _mirar_el_formato

        informe: dict = {"notices": []}
        activo = ModeloActivo("formato", 4, _Formato(nuevo=True))
        textos = ["RECIBO DE CAJA No 1\nCIUDAD Y FECHA\nvalor", "RECIBO DE CAJA No 2\nCIUDAD Y FECHA\nvalor"]
        _mirar_el_formato(informe, activo, textos, [1, 5])
        assert informe["formato_nuevo"]["titulos"][:2] == ["RECIBO DE CAJA NO", "CIUDAD Y FECHA"]
        [aviso] = informe["notices"]
        assert aviso.startswith("FORMATO NUEVO") and "decidido por el modelo formato v4 con confianza 0,42" in aviso
        assert informe["formato_del_modelo"]["nuevo"] is True

    def test_lo_conocido_no_avisa(self):
        from resolutions.api.worker import _mirar_el_formato

        informe: dict = {"notices": []}
        _mirar_el_formato(informe, ModeloActivo("formato", 4, _Formato(nuevo=False)), ["ACTA No 1\nalgo"], [1])
        assert informe["notices"] == [] and "formato_nuevo" not in informe


# -- fechas ---------------------------------------------------------------------------------------------------


class TestLaHolguraDelLibro:
    def test_la_del_modelo_con_su_rastro_o_la_de_siempre(self):
        from resolutions.application.acta_consejo import _holgura_del_libro
        from resolutions.domain.acta_grado import HOLGURA_DEL_ORDEN_DEL_LIBRO
        from resolutions.domain.modelo_de_series import ModeloDeSeries

        modelos_en_uso.desactivar()
        assert _holgura_del_libro("UPD1234567-ACTAS.pdf") == (HOLGURA_DEL_ORDEN_DEL_LIBRO, None)
        _con(series=(2, ModeloDeSeries(holgura_global=10, holguras={"UPD1234567": 12})))
        holgura, rastro = _holgura_del_libro("CAJA 1/UPD1234567-ACTAS.pdf")
        assert holgura == timedelta(days=12)
        assert rastro == "la holgura de 12 día(s) que aprendió el modelo series v2"
        assert _holgura_del_libro("OTRO LIBRO.pdf")[0] == timedelta(days=10)

    def test_nunca_por_debajo_de_la_de_siempre(self):
        """Una holgura menor relee más fechas, y con «OCR + IA» eso se paga: el modelo no la baja (2026-11-28)."""
        from resolutions.application.acta_consejo import _holgura_del_libro
        from resolutions.domain.acta_grado import HOLGURA_DEL_ORDEN_DEL_LIBRO
        from resolutions.domain.modelo_de_series import ModeloDeSeries

        _con(series=(2, ModeloDeSeries(holgura_global=1, holguras={"UPD1234567": 3})))
        assert _holgura_del_libro("CAJA 1/UPD1234567-ACTAS.pdf") == (HOLGURA_DEL_ORDEN_DEL_LIBRO, None)
        assert _holgura_del_libro("OTRO LIBRO.pdf") == (HOLGURA_DEL_ORDEN_DEL_LIBRO, None)
