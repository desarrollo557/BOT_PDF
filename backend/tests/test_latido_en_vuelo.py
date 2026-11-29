"""La petición en vuelo late, y la salud del trabajo no da por bloqueado al que espera (2026-11-28).

Vigilando «14. ACTA 16 ENFERMERIA 3277-3283» con «OCR + IA»: una consulta de
chat a Mistral tarda de 7 a 60 s, el latido llegaba sólo al volver la respuesta
y la pantalla decía «el proceso parece bloqueado» a los 20 s. Ahora la espera
late (``latido.en_vuelo``) y los umbrales son 45 s y 120 s.

Sin esperas largas: el intervalo se inyecta en centésimas de segundo.
"""

from __future__ import annotations

import json
import threading
import time

import pytest

from resolutions.application import latido
from resolutions.application.control import Cancelled

#: Lo más que espera una prueba a que pase lo que tiene que pasar.
PACIENCIA = 2.0
RAPIDO = 0.01


@pytest.fixture(autouse=True)
def _sin_latido_de_otra_prueba():
    latido.desactivar()
    yield
    latido.desactivar()


def _hilos_del_latido() -> list[threading.Thread]:
    return [hilo for hilo in threading.enumerate() if hilo.name == "latido-en-vuelo" and hilo.is_alive()]


class _Contador:
    """Cuenta los latidos y avisa cuando llegan a ``cuantos``."""

    def __init__(self, cuantos: int = 3) -> None:
        self.latidos = 0
        self._cuantos = cuantos
        self.llegaron = threading.Event()
        self._cerrojo = threading.Lock()

    def __call__(self) -> None:
        with self._cerrojo:
            self.latidos += 1
            if self.latidos >= self._cuantos:
                self.llegaron.set()


class TestLaEsperaLate:
    def test_late_mientras_la_peticion_esta_en_el_aire_y_se_apaga_al_volver(self):
        contador = _Contador(3)
        with latido.en_vuelo(intervalo=RAPIDO, pulsar=contador):
            assert contador.llegaron.wait(PACIENCIA), "late mientras espera la respuesta"
        assert _hilos_del_latido() == []
        despues = contador.latidos
        time.sleep(RAPIDO * 5)
        assert contador.latidos == despues, "vuelta la respuesta, no late más"

    def test_con_la_excepcion_tambien_se_apaga(self):
        contador = _Contador(2)
        with pytest.raises(TimeoutError), latido.en_vuelo(intervalo=RAPIDO, pulsar=contador):
            assert contador.llegaron.wait(PACIENCIA)
            raise TimeoutError("Mistral no respondió")
        assert _hilos_del_latido() == []

    def test_cancelado_no_deja_hilos_colgando(self):
        with pytest.raises(Cancelled), latido.en_vuelo(intervalo=RAPIDO, pulsar=lambda: None):
            raise Cancelled("el operador canceló el trabajo")
        assert _hilos_del_latido() == []

    def test_un_trabajo_cancelado_deja_de_latir_aunque_la_peticion_siga(self):
        """El control del trabajo dice «cancelado»: el hilo deja de latir y no levanta nada él."""
        contador = _Contador(2)
        consultas = []

        def sigue() -> None:
            consultas.append(1)
            if contador.latidos >= 2:
                raise Cancelled("el operador canceló el trabajo")

        with latido.en_vuelo(intervalo=RAPIDO, sigue=sigue, pulsar=contador):
            assert contador.llegaron.wait(PACIENCIA)
            limite = time.monotonic() + PACIENCIA
            while _hilos_del_latido() and time.monotonic() < limite:
                time.sleep(RAPIDO)
            assert _hilos_del_latido() == [], "cancelado, el hilo sale solo"
        assert contador.latidos == 2

    def test_pasado_su_tiempo_limite_la_peticion_colgada_ya_no_late(self):
        contador = _Contador(1)
        with latido.en_vuelo(tope=RAPIDO * 3, intervalo=RAPIDO, pulsar=contador):
            limite = time.monotonic() + PACIENCIA
            while _hilos_del_latido() and time.monotonic() < limite:
                time.sleep(RAPIDO)
            assert _hilos_del_latido() == [], "una petición colgada calla, y el vigilante la ve"
        assert 1 <= contador.latidos <= 4

    def test_sin_trabajo_encendido_no_abre_ningun_hilo(self):
        with latido.en_vuelo(intervalo=RAPIDO):
            assert _hilos_del_latido() == []

    def test_cada_latido_pasa_por_el_pulso_del_trabajo(self, monkeypatch):
        """Sin ``pulsar``, cada latido es ``pulso()``: el aviso del trabajo, con su ``INTERVALO``."""
        monkeypatch.setattr(latido, "INTERVALO", 0.0)
        contador = _Contador(2)
        latido.activar(contador)
        with latido.en_vuelo(intervalo=RAPIDO):
            assert contador.llegaron.wait(PACIENCIA)
        assert _hilos_del_latido() == []


class _Respuesta:
    def __init__(self, cuerpo: dict) -> None:
        self._cuerpo = json.dumps(cuerpo).encode()

    def read(self, *_):
        return self._cuerpo

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class TestLosAdaptadoresLaten:
    """Cada adaptador late mientras su petición no vuelve: el «urlopen» falso espera a ver latidos."""

    @pytest.fixture
    def latidos(self, monkeypatch):
        monkeypatch.setattr(latido, "INTERVALO", 0.0)
        monkeypatch.setattr(latido, "INTERVALO_EN_VUELO", RAPIDO)
        contador = _Contador(3)
        latido.activar(contador)
        return contador

    def test_la_consulta_de_chat_a_mistral(self, monkeypatch, latidos):
        from resolutions.adapters.mistral_resumen import MistralResumidor

        def urlopen_lento(peticion, timeout=None):
            assert latidos.llegaron.wait(PACIENCIA), "late mientras Mistral piensa"
            return _Respuesta({"choices": [{"message": {"content": "PEREZ GOMEZ ANA"}, "finish_reason": "stop"}]})

        monkeypatch.setattr("urllib.request.urlopen", urlopen_lento)
        consultas = []
        lector = MistralResumidor("llave", antes_de_pedir=lambda: consultas.append(1))

        assert lector.resumir("Nombre del estudiante: Ana Pérez Gómez") == "PEREZ GOMEZ ANA"
        assert latidos.latidos >= 3
        assert consultas, "el control del trabajo se sigue consultando"
        assert _hilos_del_latido() == []

    def test_la_lectura_del_ocr_de_mistral(self, monkeypatch, latidos):
        from resolutions.adapters.mistral_ocr import MistralOcr

        def urlopen_lento(peticion, timeout=None):
            assert latidos.llegaron.wait(PACIENCIA)
            return _Respuesta({"pages": [{"markdown": "Nombre del estudiante"}], "usage_info": {"pages_processed": 1}})

        monkeypatch.setattr("urllib.request.urlopen", urlopen_lento)

        assert MistralOcr(api_key="llave").read(b"imagen").text == "Nombre del estudiante"
        assert _hilos_del_latido() == []

    def test_la_llamada_a_claude(self, latidos):
        from types import SimpleNamespace

        from resolutions.adapters.claude_vision import ClaudeVisionOracle
        from resolutions.application.ports import Crop

        class _Mensajes:
            def create(self, **_):
                assert latidos.llegaron.wait(PACIENCIA)
                return SimpleNamespace(content=[SimpleNamespace(type="text", text='{"1": "0412/2024"}')], usage=None)

        oraculo = ClaudeVisionOracle(client=SimpleNamespace(messages=_Mensajes()))

        assert oraculo.read_codes([Crop(page_number=7, image_png=b"png")]) == {7: "0412/2024"}
        assert _hilos_del_latido() == []

    def test_una_peticion_que_falla_no_deja_el_latido_encendido(self, monkeypatch, latidos):
        from resolutions.adapters.mistral_resumen import (
            MistralResumenConfig,
            MistralResumidor,
        )
        from resolutions.application.ports import ResumenNoDisponible

        def urlopen_roto(peticion, timeout=None):
            raise ConnectionResetError("la red se cortó")

        monkeypatch.setattr("urllib.request.urlopen", urlopen_roto)
        lector = MistralResumidor("llave", MistralResumenConfig(reintentos=1, esperas=(0.0,)), esperar=lambda _s: None)

        with pytest.raises(ResumenNoDisponible):
            lector.resumir("Nombre del estudiante: Ana Pérez Gómez")
        assert _hilos_del_latido() == []


class TestLaSaludDelTrabajo:
    """«Lento» desde 45 s y «bloqueado» desde 120 s; antes 8 y 20."""

    def _callado(self, segundos: float):
        from resolutions.api.jobs import JobProgress

        progreso = JobProgress()
        progreso.apply({"stage": "identifying", "detail": "leyendo con la IA la ficha y las notas de cada estudiante"})
        progreso.last_event_monotonic = time.monotonic() - segundos
        return progreso.as_dict()

    def test_una_consulta_de_chat_de_un_minuto_no_es_un_bloqueo(self):
        from resolutions.api.jobs import SEGUNDOS_PARA_BLOQUEADO, SEGUNDOS_PARA_LENTO

        assert (SEGUNDOS_PARA_LENTO, SEGUNDOS_PARA_BLOQUEADO) == (45, 120)
        assert self._callado(25)["health"] == "ok"
        lento = self._callado(60)
        assert lento["health"] == "slow"
        assert "va lento" in lento["warnings"][0]

    def test_dos_minutos_callado_si_parece_bloqueado(self):
        estado = self._callado(125)
        assert estado["health"] == "stalled"
        assert "parece bloqueado" in estado["warnings"][0]
