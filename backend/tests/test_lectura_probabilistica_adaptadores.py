"""Los adaptadores de la lectura probabilística: el OCR con confianza por palabra y la pregunta que se valida antes de guardarse (2026-12-02)."""

from __future__ import annotations

import json

import pytest

from resolutions.adapters import cache_de_lecturas
from resolutions.adapters.mistral_ocr import MistralOcr, MistralOcrConfig
from resolutions.adapters.mistral_resumen import MistralResumidor
from resolutions.application.ports import ResumenNoDisponible
from resolutions.domain.consenso_de_lectores import FAMILIA_OCR


@pytest.fixture
def cache(monkeypatch, tmp_path):
    monkeypatch.setenv("BOTPDF_CACHE_DE_LECTURAS", "1")
    monkeypatch.setenv("RESOLUTIONS_DATA_DIR", str(tmp_path))
    cache_de_lecturas._conexiones.clear()
    yield tmp_path
    for conexion in cache_de_lecturas._conexiones.values():
        conexion.close()
    cache_de_lecturas._conexiones.clear()


# -- el OCR con confianza por palabra ---------------------------------------------------------------


RESPUESTA_OCR = {
    "pages": [
        {
            "index": 0,
            "markdown": "  del alumno Teodoro Quintana",
            "confidence_scores": {
                "average_page_confidence_score": 0.8,
                "word_confidence_scores": [
                    {"text": "del", "confidence": 0.99, "start_index": 2},
                    {"text": " alumno", "confidence": 0.97, "start_index": 5},
                    {"text": " Teodoro", "confidence": 0.91, "start_index": 12},
                    {"text": " Quintana", "confidence": 0.42, "start_index": 20},
                ],
            },
        }
    ],
    "usage_info": {"pages_processed": 1},
}


class TestElOcrConConfianza:
    def _ocr(self, monkeypatch, cuerpos):
        def pedir(self, cuerpo):
            cuerpos.append(json.loads(cuerpo))
            return RESPUESTA_OCR

        monkeypatch.setattr(MistralOcr, "_pedir", pedir)
        monkeypatch.setattr("resolutions.adapters.mistral_ocr._aligerada", lambda imagen: imagen)
        return MistralOcr(api_key="llave-de-prueba", config=MistralOcrConfig(confianza_por_palabra=True))

    def test_cada_palabra_con_su_confianza(self, cache, monkeypatch):
        cuerpos: list[dict] = []
        resultado = self._ocr(monkeypatch, cuerpos).read(b"\x89PNG-hoja")
        assert cuerpos[0]["confidence_scores_granularity"] == "word"
        assert resultado.text == "del alumno Teodoro Quintana"
        # La confianza va en la lectura, nunca en la media: la ruta de resoluciones lee ese cero.
        assert resultado.mean_confidence == 0.0
        (lectura,) = resultado.lecturas
        assert lectura.familia == FAMILIA_OCR
        assert lectura.confianzas == (0.99, 0.97, 0.91, 0.42)

    def test_la_segunda_vez_sale_de_la_cache_con_su_confianza(self, cache, monkeypatch):
        cuerpos: list[dict] = []
        ocr = self._ocr(monkeypatch, cuerpos)
        ocr.read(b"\x89PNG-hoja")
        segunda = ocr.read(b"\x89PNG-hoja")
        assert len(cuerpos) == 1
        assert segunda.lecturas[0].confianzas[-1] == 0.42

    def test_sin_pedirla_todo_sigue_como_antes(self, cache, monkeypatch):
        cuerpos: list[dict] = []

        def pedir(self, cuerpo):
            cuerpos.append(json.loads(cuerpo))
            return RESPUESTA_OCR

        monkeypatch.setattr(MistralOcr, "_pedir", pedir)
        monkeypatch.setattr("resolutions.adapters.mistral_ocr._aligerada", lambda imagen: imagen)
        resultado = MistralOcr(api_key="llave-de-prueba").read(b"\x89PNG-otra")
        assert "confidence_scores_granularity" not in cuerpos[0]
        assert resultado.lecturas == ()


# -- la pregunta que se valida antes de guardarse --------------------------------------------------------


def _respuesta(contenido: str, fin: str = "stop") -> dict:
    return {"choices": [{"message": {"content": contenido}, "finish_reason": fin}], "usage": {}}


class TestPreguntar:
    def _resumidor(self, monkeypatch, respuestas, cuerpos):
        def pedir(self, cuerpo):
            cuerpos.append(json.loads(cuerpo))
            return respuestas.pop(0)

        monkeypatch.setattr(MistralResumidor, "_pedir", pedir)
        return MistralResumidor(api_key="llave-de-prueba", instrucciones="Lee la hoja.", encabezado="Hoja")

    def test_varias_imagenes_y_el_esquema_viajan_en_un_mensaje(self, cache, monkeypatch):
        cuerpos: list[dict] = []
        chat = self._resumidor(monkeypatch, [_respuesta('{"renglones": []}')], cuerpos)
        chat.preguntar("Hoja de un libro.", imagenes=[b"hoja", b"franja"], esquema={"type": "object"}, version="v1")
        contenido = cuerpos[0]["messages"][1]["content"]
        assert [parte["type"] for parte in contenido] == ["text", "image_url", "image_url"]
        assert cuerpos[0]["response_format"]["type"] == "json_schema"

    def test_lo_cortado_no_se_aprovecha_ni_se_guarda(self, cache, monkeypatch):
        cuerpos: list[dict] = []
        chat = self._resumidor(
            monkeypatch, [_respuesta('{"renglones": [', fin="length"), _respuesta('{"renglones": []}')], cuerpos
        )
        with pytest.raises(ResumenNoDisponible):
            chat.preguntar("Hoja.", imagenes=[b"hoja"])
        # La segunda vez se pregunta de nuevo: lo cortado no quedó en la caché.
        assert chat.preguntar("Hoja.", imagenes=[b"hoja"]) == '{"renglones": []}'
        assert len(cuerpos) == 2

    def test_lo_que_no_valida_no_se_guarda(self, cache, monkeypatch):
        cuerpos: list[dict] = []
        chat = self._resumidor(monkeypatch, [_respuesta("no es json"), _respuesta('{"ok": 1}')], cuerpos)

        def valida(texto: str) -> bool:
            try:
                json.loads(texto)
            except ValueError:
                return False
            return True

        with pytest.raises(ResumenNoDisponible):
            chat.preguntar("Hoja.", validar=valida)
        assert chat.preguntar("Hoja.", validar=valida) == '{"ok": 1}'
        assert chat.preguntar("Hoja.", validar=valida) == '{"ok": 1}'
        assert len(cuerpos) == 2  # la tercera salió de la caché

    def test_cada_muestra_es_otra_pregunta(self, cache, monkeypatch):
        cuerpos: list[dict] = []
        chat = self._resumidor(monkeypatch, [_respuesta("A"), _respuesta("B")], cuerpos)
        assert chat.preguntar("Cuál dice?", temperatura=0.7, muestra=0) == "A"
        assert chat.preguntar("Cuál dice?", temperatura=0.7, muestra=1) == "B"
        assert cuerpos[0]["temperature"] == 0.7
