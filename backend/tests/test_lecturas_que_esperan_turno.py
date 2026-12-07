"""Lo que espera un turno -- de Tesseract o de la IA -- va varias hojas a la vez.

El planificador le da a cada documento sus hilos cuando empieza y no los
cambia: el 2026-12-04 ocho libros empezaron juntos y cada uno se quedó con uno.
Una hora después el libro manuscrito leía de a una hoja, esperando a la IA, con
la máquina casi libre, y el de exámenes releía 401 hojas con un solo Tesseract
para llenar un número que no está en el papel. Esto fija:

* que lo que espera un turno -- que ya pone el tope de la máquina -- va varias
  hojas a la vez aunque el reparto le diera un hilo;
* que no se rasterizan todas las hojas antes de leer la primera;
* que la relectura gratis que no llena nada se deja cuando la IA va a leer
  todas las hojas igual, y que con «Solo OCR» no se deja.

Ningún proveedor real: lectores de mentira que cuentan cuántas lecturas hay en
vuelo. Ningún dato real.
"""

from __future__ import annotations

import threading
import time
from dataclasses import replace

from fakes import FakePage, FakePageSource

from resolutions.api.jobs import JobProgress
from resolutions.application.acta_consejo import (
    HOJAS_PARA_MEDIR_LA_RELECTURA,
    InventariarActa,
    _Lectura,
    no_rinde,
)
from resolutions.application.control import (
    HILOS_QUE_ESPERAN_TURNO,
    hilos_que_esperan_turno,
)
from resolutions.application.pipeline import ClassificationPipeline, PipelineConfig
from resolutions.application.ports import OcrResult
from resolutions.application.progress import Stage
from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa

#: Lo que el reparto le dio a cada libro el 2026-12-04 a las 11:00.
UN_HILO = 1
A_LA_VEZ = hilos_que_esperan_turno(UN_HILO)


class EnVuelo:
    """Un lector que tarda un poco y anota cuántas lecturas tuvo en vuelo a la vez."""

    def __init__(self, texto: str = "hoja sin nada que llenar", espera: float = 0.02) -> None:
        self._cerrojo = threading.Lock()
        self._texto = texto
        self._espera = espera
        self.ahora = 0
        self.maximo = 0
        self.leidas = 0

    def _leyendo(self, resultado: OcrResult) -> OcrResult:
        with self._cerrojo:
            self.ahora += 1
            self.maximo = max(self.maximo, self.ahora)
        try:
            time.sleep(self._espera)
            return resultado
        finally:
            with self._cerrojo:
                self.ahora -= 1
                self.leidas += 1

    def read(self, imagen: bytes) -> OcrResult:
        return self._leyendo(OcrResult(text=self._texto))


class Progreso:
    """Cuántas lecturas ya recogió el que espera, según lo que va avisando."""

    def __init__(self) -> None:
        self.recogidas = 0

    def emit(self, evento) -> None:
        if evento.stage == Stage.VERIFYING and evento.done is not None:
            self.recogidas = evento.done


class LibroQueCuenta:
    """Un libro de mentira que anota cuántas hojas llegó a tener rasterizadas sin recoger."""

    def __init__(self, hojas: int, progreso: Progreso) -> None:
        self.page_count = hojas
        self._progreso = progreso
        self.rasterizadas = 0
        self.maximo_sin_recoger = 0

    def text_of(self, numero: int) -> str:
        return ""

    def render(self, numero: int, band=None, dpi: int = 200) -> bytes:
        self.rasterizadas += 1
        self.maximo_sin_recoger = max(
            self.maximo_sin_recoger, self.rasterizadas - self._progreso.recogidas
        )
        return b"hoja"


def _actas(cuantas: int) -> list[_Lectura]:
    """Actas de una hoja a las que les falta todo: número, fecha, nombre."""
    return [
        _Lectura(tramo=TramoDeActa(desde=n, hasta=n), acta=ActaDeConsejo(pagina=1), foliadas=[])
        for n in range(1, cuantas + 1)
    ]


def _sin_llenar(acta: ActaDeConsejo, _texto: str) -> ActaDeConsejo:
    return acta


def _con_el_numero(acta: ActaDeConsejo, _texto: str) -> ActaDeConsejo:
    return replace(acta, numero="7")


#: Lo más que puede leer una relectura que se deja: las hojas de la medida y
#: las que ya estaban en vuelo cuando se supo.
TOPE_DE_LA_QUE_SE_DEJA = HOJAS_PARA_MEDIR_LA_RELECTURA + 2 * A_LA_VEZ + 1


class TestLosHilosQueEsperanTurno:
    def test_aunque_el_reparto_diera_uno_van_varios(self):
        assert hilos_que_esperan_turno(UN_HILO) == HILOS_QUE_ESPERAN_TURNO > 1
        assert hilos_que_esperan_turno(0) == HILOS_QUE_ESPERAN_TURNO

    def test_si_el_reparto_dio_mas_se_queda_con_los_suyos(self):
        assert hilos_que_esperan_turno(HILOS_QUE_ESPERAN_TURNO + 2) == HILOS_QUE_ESPERAN_TURNO + 2

    def test_la_relectura_no_rinde_tras_las_hojas_de_medida_sin_un_dato(self):
        assert not no_rinde(HOJAS_PARA_MEDIR_LA_RELECTURA - 1, 0)
        assert no_rinde(HOJAS_PARA_MEDIR_LA_RELECTURA, 0)
        # Con un solo dato llenado, ya rinde: se sigue hasta el final.
        assert not no_rinde(4 * HOJAS_PARA_MEDIR_LA_RELECTURA, 1)


class TestElLibroManuscritoConLaIA:
    def test_varias_hojas_a_la_vez_y_nunca_todas_rasterizadas(self):
        ia, progreso = EnVuelo(texto="hoja leída por la IA"), Progreso()
        libro = LibroQueCuenta(40, progreso)
        leer = InventariarActa(relector_de_pago=ia, workers=UN_HILO, progress=progreso)

        leidas = leer._leer_el_libro_con_la_ia(libro, libro.page_count)

        assert sorted(leidas) == list(range(1, 41))
        assert set(leidas.values()) == {"hoja leída por la IA"}
        assert 1 < ia.maximo <= A_LA_VEZ
        assert libro.maximo_sin_recoger <= 2 * A_LA_VEZ + 1

    def test_solo_las_hojas_pedidas(self):
        ia, progreso = EnVuelo(), Progreso()
        leer = InventariarActa(relector_de_pago=ia, workers=UN_HILO, progress=progreso)
        leidas = leer._leer_el_libro_con_la_ia(LibroQueCuenta(40, progreso), 40, solo=[3, 9, 27])
        assert sorted(leidas) == [3, 9, 27]
        assert ia.leidas == 3


class Eventos:
    """Todos los avisos del trabajo, en orden, como los recibe el servidor."""

    def __init__(self) -> None:
        self.todos: list = []

    def emit(self, evento) -> None:
        self.todos.append(evento)


class TestLasPaginasEnVivoDelLibroManuscrito:
    """2026-12-07: «leyendo con la IA el libro manuscrito · 91 de 289» con la cinta gris entera."""

    def test_la_primera_lectura_pinta_cada_hoja_leida(self):
        eventos = Eventos()
        leer = InventariarActa(relector_de_pago=EnVuelo(espera=0.001), workers=UN_HILO, progress=eventos)
        progreso = JobProgress()
        progreso.apply({"stage": "opened", "page_count": 12})

        leer._leer_el_libro_con_la_ia(LibroQueCuenta(12, Progreso()), 12, es_la_primera_lectura=True)
        for evento in eventos.todos:
            progreso.apply(evento.as_dict())

        assert progreso.as_dict()["ribbon"] == "v" * 12
        assert progreso.pages_done == 12
        assert progreso.stage == "analysing"

    def test_la_relectura_repinta_sin_salir_de_lo_que_falta(self):
        eventos = Eventos()
        leer = InventariarActa(relector_de_pago=EnVuelo(espera=0.001), workers=UN_HILO, progress=eventos)
        progreso = JobProgress()
        progreso.apply({"stage": "opened", "page_count": 12})
        for numero in range(1, 13):
            progreso.apply({"stage": "page", "page_number": numero, "provenance": "text_layer"})

        leer._leer_el_libro_con_la_ia(LibroQueCuenta(12, Progreso()), 12, solo=[2, 5])
        for evento in eventos.todos:
            progreso.apply(evento.as_dict())

        assert progreso.as_dict()["ribbon"] == "tvttvttttttt"
        assert progreso.pages_done == 12
        assert progreso.stage == "verifying"
        assert (progreso.stage_done, progreso.stage_total) == (2, 2)


class TestLaComprobacionConLaIA:
    def test_varias_actas_a_la_vez_y_nunca_todas_rasterizadas(self):
        ia, progreso = EnVuelo(texto="hoja leída por la IA"), Progreso()
        libro = LibroQueCuenta(40, progreso)
        actas = _actas(40)
        leer = InventariarActa(relector_de_pago=ia, workers=UN_HILO, progress=progreso)

        leer._verificar_con_la_ia(libro, actas)

        assert all(acta.texto_de_la_ia == "hoja leída por la IA" for acta in actas)
        assert 1 < ia.maximo <= A_LA_VEZ
        assert libro.maximo_sin_recoger <= 2 * A_LA_VEZ + 1


class TestLaRelecturaQueNoRinde:
    """UPD3859702: 401 hojas releídas dos veces con Tesseract sin llenar un dato."""

    def test_tesseract_que_no_llena_nada_se_deja_si_la_ia_lo_va_a_leer_todo(self):
        tesseract, progreso = EnVuelo(espera=0.001), Progreso()
        leer = InventariarActa(
            ocr=tesseract, relector_de_pago=EnVuelo(), workers=UN_HILO, progress=progreso
        )
        leer._releer_con_el_motor(LibroQueCuenta(100, progreso), tesseract, _actas(100), _sin_llenar)
        assert HOJAS_PARA_MEDIR_LA_RELECTURA <= tesseract.leidas <= TOPE_DE_LA_QUE_SE_DEJA

    def test_con_solo_ocr_no_se_deja(self):
        # Sin la IA, la relectura gratis es la única segunda lectura que hay.
        tesseract, progreso = EnVuelo(espera=0.001), Progreso()
        leer = InventariarActa(ocr=tesseract, workers=UN_HILO, progress=progreso)
        leer._releer_con_el_motor(LibroQueCuenta(100, progreso), tesseract, _actas(100), _sin_llenar)
        assert tesseract.leidas == 100

    def test_la_que_llena_sigue_hasta_el_final(self):
        tesseract, progreso = EnVuelo(espera=0.001), Progreso()
        leer = InventariarActa(
            ocr=tesseract, relector_de_pago=EnVuelo(), workers=UN_HILO, progress=progreso
        )
        actas = _actas(100)
        leer._releer_con_el_motor(LibroQueCuenta(100, progreso), tesseract, actas, _con_el_numero)
        assert tesseract.leidas == 100
        assert all(acta.acta.numero == "7" for acta in actas)

    def test_la_de_pago_nunca_se_deja(self):
        ia, progreso = EnVuelo(espera=0.001), Progreso()
        leer = InventariarActa(relector_de_pago=ia, workers=UN_HILO, progress=progreso)
        actas = _actas(100)
        leer._releer_con_el_motor(LibroQueCuenta(100, progreso), ia, actas, _sin_llenar)
        assert ia.leidas == 100
        assert all(acta.texto_de_la_ia for acta in actas)

    def test_la_tinta_realzada_que_no_llena_nada_se_deja_si_la_ia_lo_va_a_leer_todo(self):
        tinta, progreso = EnVuelo(espera=0.001), Progreso()
        leer = InventariarActa(relector_de_pago=EnVuelo(), workers=UN_HILO, progress=progreso)
        leer._releer_con(tinta, LibroQueCuenta(100, progreso), _actas(100))
        assert HOJAS_PARA_MEDIR_LA_RELECTURA <= tinta.leidas <= TOPE_DE_LA_QUE_SE_DEJA

    def test_la_tinta_realzada_con_solo_ocr_no_se_deja(self):
        tinta, progreso = EnVuelo(espera=0.001), Progreso()
        leer = InventariarActa(workers=UN_HILO, progress=progreso)
        leer._releer_con(tinta, LibroQueCuenta(100, progreso), _actas(100))
        assert tinta.leidas == 100


class CascadaQueCuenta(EnVuelo):
    """``read`` es la cascada: Tesseract no puede con la letra a mano y la lee el de pago, con confianza cero."""

    def __init__(self, impreso: str | None = None) -> None:
        super().__init__()
        self._impreso = impreso

    def read(self, imagen: bytes) -> OcrResult:
        if self._impreso is not None:
            return self._leyendo(OcrResult(text=self._impreso, mean_confidence=0.9))
        return self._leyendo(OcrResult(text=imagen.decode(), mean_confidence=0.0))

    def read_remote(self, imagen: bytes) -> OcrResult:
        return self._leyendo(OcrResult(text=imagen.decode(), mean_confidence=0.0))


def _legajo(hojas: int) -> FakePageSource:
    """Un legajo de resoluciones escritas a mano, sin capa de texto."""
    return FakePageSource(
        [
            FakePage(
                text="",
                header=f"Resolución Número {n}.",
                body="El Decano de la Facultad, Resuelve:\nConcédese la licencia.\n"
                "Dada en Cartagena a los dos días de Mayo de 1941.",
            )
            for n in range(1, hojas + 1)
        ]
    )


class TestElLegajoEscritoAMano:
    """UPD3859716: 400 hojas a mano leídas de a una, 14 s cada una, con un hilo del reparto."""

    def test_en_cuanto_se_sabe_que_va_a_mano_lee_varias_hojas_a_la_vez(self):
        ocr = CascadaQueCuenta()
        pipeline = ClassificationPipeline(
            ocr, config=PipelineConfig(max_workers=UN_HILO, verify_declarations=False)
        )
        analisis = pipeline._analyse_all(_legajo(24))
        # En orden, aunque se leyeran varias a la vez.
        assert [a.page_number for a in analisis] == list(range(1, 25))
        # Cada hoja a mano son dos lecturas a la vez (la franja y la hoja): más
        # de dos en vuelo es más de una hoja a la vez.
        assert 2 < ocr.maximo <= 2 * A_LA_VEZ
        assert pipeline._analyzer._libro is None

    def test_el_impreso_se_queda_con_los_hilos_del_reparto(self):
        ocr = CascadaQueCuenta(impreso="RESOLUCIÓN No. 007 DE 1999\nEl Decano de la Facultad")
        pipeline = ClassificationPipeline(
            ocr, config=PipelineConfig(max_workers=UN_HILO, verify_declarations=False)
        )
        analisis = pipeline._analyse_all(_legajo(12))
        assert [a.page_number for a in analisis] == list(range(1, 13))
        assert ocr.maximo == 1
