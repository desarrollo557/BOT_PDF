"""El lector de manuscritos (2026-11-30).

El operador, sobre la carpeta «13. ACTA 15 FACULTAD MEDICINA 3270-3276» (ocho de
sus once libros escritos a mano): «necesito que el agente de leer manuscritos
sea muy minucioso… que quede lo más perfecto posible la habilidad de leer
manuscritos, de cualquier tipo de documento».

Lo primero que se fija aquí es la fuga de antes de leer: Tesseract saca basura
de sobra de una hoja escrita a mano y la cascada la tomaba por lectura, así que
nunca se le preguntaba al lector de pago. Los textos tienen la forma de lo que
Tesseract y la capa del escáner dieron en esas hojas; ninguno es de una persona.
"""

from __future__ import annotations

import pytest

from resolutions.adapters.ocr_cascada import OcrEnCascada
from resolutions.application.ports import OcrResult
from resolutions.domain.lectura_de_manuscritos import (
    es_capa_de_manuscrito,
    es_lectura_de_manuscrito,
    parte_con_forma_de_palabra,
)

#: Lo que Tesseract leyó de una resolución manuscrita de 1939 (confianza 0,4).
BASURA_DE_TESSERACT = "m mmm I mF- >;r -1 A ’e¡’:^¿^-K i 'P' 5^ •,* M ■,Sí 'w- \\ • 4 ^ te ^ fT- y6* />i Ot^ i*^¿ a^yt.,^£^ J^^!¿C<Í"
#: Lo que leyó de una hoja impresa (confianza 0,9).
IMPRESO = (
    "En la ciudad de Cartagena a los quince días del mes de abril de 2005, se llevo a cabo la graduación "
    "colectiva en ceremonia pública por solicitud del Decano de la Facultad de Ciencias e Ingeniería"
)


class MotorFalso:
    def __init__(self, texto: str, confianza: float = 0.0) -> None:
        self.texto, self.confianza, self.llamadas = texto, confianza, 0

    def read(self, image_png: bytes) -> OcrResult:
        self.llamadas += 1
        return OcrResult(text=self.texto, mean_confidence=self.confianza)


class TestLaBasuraDeLaLetraAMano:
    def test_la_forma_de_las_palabras(self):
        assert parte_con_forma_de_palabra(IMPRESO) > 0.8
        assert parte_con_forma_de_palabra(BASURA_DE_TESSERACT) < 0.3
        assert parte_con_forma_de_palabra("") == 0.0

    def test_la_lectura_de_tesseract_de_una_hoja_manuscrita(self):
        assert es_lectura_de_manuscrito(BASURA_DE_TESSERACT, 0.4)
        assert not es_lectura_de_manuscrito(IMPRESO, 0.9)

    def test_el_sello_a_medio_leer_de_una_hoja_impresa_no_es_manuscrito(self):
        # La confianza baja por el sello, pero las palabras siguen siendo palabras.
        assert not es_lectura_de_manuscrito(IMPRESO, 0.55)

    def test_una_lectura_corta_solo_por_su_confianza(self):
        assert es_lectura_de_manuscrito("y6* Ot^ fT-", 0.4)
        assert not es_lectura_de_manuscrito("RESOLUCION NUMERO 00412", 0.0)
        assert not es_lectura_de_manuscrito("RESOLUCION NUMERO 00412", 0.8)

    def test_la_capa_del_escaner_sin_confianza(self):
        assert es_capa_de_manuscrito(BASURA_DE_TESSERACT)
        assert not es_capa_de_manuscrito(IMPRESO)
        assert not es_capa_de_manuscrito("")


class TestLaCascadaLeConsultaAlLectorDePago:
    def test_la_basura_de_una_hoja_manuscrita_se_escala(self):
        local = MotorFalso(BASURA_DE_TESSERACT, 0.4)
        remoto = MotorFalso("Resolución Nº 341 Por la cual se hacen unos nombramientos")
        assert OcrEnCascada(local, remoto).read(b"hoja").text.startswith("Resolución Nº 341")
        assert remoto.llamadas == 1

    def test_lo_impreso_que_tesseract_leyo_no_se_paga(self):
        local = MotorFalso(IMPRESO, 0.9)
        remoto = MotorFalso("no debería llamarse")
        assert OcrEnCascada(local, remoto).read(b"hoja").text == IMPRESO
        assert remoto.llamadas == 0

    def test_la_basura_no_gana_a_la_lectura_de_pago_por_tener_mas_signos(self):
        local = MotorFalso(BASURA_DE_TESSERACT * 3, 0.4)
        remoto = MotorFalso("Resolución Nº 342")
        assert OcrEnCascada(local, remoto).read(b"hoja").text == "Resolución Nº 342"


def _imagen(ancho: int, alto: int) -> bytes:
    import io

    from PIL import Image

    salida = io.BytesIO()
    Image.new("L", (ancho, alto), 255).save(salida, "PNG")
    return salida.getvalue()


class ChatFalso:
    def __init__(self, respuesta: str = "", falla: bool = False) -> None:
        self.respuesta, self.falla, self.pedidos = respuesta, falla, []

    def resumir(self, texto: str, imagen: bytes | None = None) -> str:
        self.pedidos.append((texto, imagen))
        if self.falla:
            raise RuntimeError("el chat no contestó")
        return self.respuesta


class TestLasTresLecturasDeLaHoja:
    """El OCR acierta los nombres y rompe palabras; la visión al revés; el conciliador mira la imagen."""

    HOJA = _imagen(1200, 1700)
    FRANJA = _imagen(1200, 300)

    def lector(self, ocr: str, visual: str, conciliada: str = "", falla: bool = False):
        from resolutions.adapters.lector_de_manuscritos import LectorDeManuscritos

        self.paleografo = ChatFalso(visual)
        self.conciliador = ChatFalso(conciliada, falla=falla)
        self.ocr = MotorFalso(ocr)
        return LectorDeManuscritos(self.ocr, self.paleografo, self.conciliador)

    def test_la_hoja_entera_se_concilia_mirando_la_imagen(self):
        lector = self.lector(
            "Resolución 9: 5 nombra al Dr. N. Barrenechea", "Resolución Nº 5 nombra al Dr. N. Berrocal",
            "Resolución Nº 5 nombra al Dr. N. Barrenechea",
        )
        assert lector.read(self.HOJA).text == "Resolución Nº 5 nombra al Dr. N. Barrenechea"
        texto, imagen = self.conciliador.pedidos[0]
        assert "Lector A (OCR)" in texto and "Barrenechea" in texto and "Berrocal" in texto
        assert imagen and imagen[:2] == b"\xff\xd8"  # la hoja realzada, en JPEG

    def test_una_franja_o_una_esquina_solo_con_el_ocr(self):
        lector = self.lector("135 70/1", "no debería preguntarse")
        assert lector.read(self.FRANJA).text == "135 70/1"
        assert self.paleografo.pedidos == [] and self.conciliador.pedidos == []

    def test_la_franja_de_un_formulario_de_oficio_solo_con_el_ocr(self):
        """En oficio la franja del graduado es más alta que ancha; ``read_franja`` no la toma por hoja (2026-12-01)."""
        lector = self.lector("se constituyo ... del Alumno Juan Perez Gomez", "no debería preguntarse")
        assert lector.read_franja(self.HOJA).text == "se constituyo ... del Alumno Juan Perez Gomez"
        assert self.paleografo.pedidos == [] and self.conciliador.pedidos == []
        assert self.ocr.llamadas == 1

    def test_si_las_dos_lecturas_coinciden_no_se_paga_la_conciliacion(self):
        lector = self.lector("Acta Nº 1. En Cartagena, a los 21 días", "Acta Nº 1 En Cartagena a los 21 días")
        assert lector.read(self.HOJA).text == "Acta Nº 1. En Cartagena, a los 21 días"
        assert self.conciliador.pedidos == []

    def test_si_el_conciliador_falla_queda_el_ocr_y_si_el_ocr_no_leyo_queda_la_vision(self):
        assert self.lector("lo del OCR", "lo de la visión", falla=True).read(self.HOJA).text == "lo del OCR"
        assert self.lector("", "lo de la visión").read(self.HOJA).text == "lo de la visión"


#: Lo que deja el escáner sobre una hoja escrita a mano: ninguna palabra.
CAPA_DE_MANUSCRITO = "sv;\n:■-'\n♦\n^1(1 -i\n*\n/\n1\nr\nye ^,í^íí^y-\n^ X . y^-,/ ^/.y\nV\n»■\nW’ -\ny\ny/í’\ní^ fT- y6* />i Ot^ m mmm I mF- >;r"


class TestLaHojaManuscritaSinEsperas:
    """La hoja que la capa ya dice manuscrita: la franja y la hoja a la vez, sin Tesseract (2026-11-30)."""

    ENCABEZADO = "2/V\nResolución Número 2."
    CUERPO = (
        "El Presidente de la Facultad, Resuelve:\nNómbrase al Dr. Belisario Montes.\n"
        "Dada en Cartagena a los dos días de Abril de 1924.\n\n\n\n\n\nResolución Número 3.\nConcédese la licencia."
    )

    def test_la_franja_y_la_hoja_a_la_vez_por_el_lector_de_pago(self):
        import threading

        from fakes import FakePage, FakePageSource

        from resolutions.application.pipeline import PageAnalyzer

        pedidas = threading.Barrier(2, timeout=5)

        class CascadaQueCuenta:
            def __init__(self) -> None:
                self.en_casa = self.de_pago = 0

            def read(self, image_png: bytes) -> OcrResult:
                self.en_casa += 1
                return OcrResult(text="basura", mean_confidence=0.4)

            def read_remote(self, image_png: bytes) -> OcrResult:
                self.de_pago += 1
                # Las dos lecturas tienen que estar en vuelo a la vez.
                pedidas.wait()
                return OcrResult(text=image_png.decode(), mean_confidence=0.0)

        fuente = FakePageSource([FakePage(text=CAPA_DE_MANUSCRITO, header=self.ENCABEZADO, body=self.CUERPO)])
        ocr = CascadaQueCuenta()
        analisis = PageAnalyzer(ocr).analyse(fuente, 1)
        assert (ocr.de_pago, ocr.en_casa) == (2, 0)
        assert fuente.band_renders == 1 and fuente.full_renders == 1
        # El número, el de la franja; la 3, que abre más abajo, comparte la hoja.
        assert [c.code.value for c in analisis.candidates] == ["002"]
        assert analisis.encabezados == (2, 3)
        assert "Dada en Cartagena" in analisis.text

    def test_con_solo_ocr_la_lee_el_de_casa(self):
        from fakes import FakeOcr, FakePage, FakePageSource

        from resolutions.application.pipeline import PageAnalyzer

        fuente = FakePageSource([FakePage(text=CAPA_DE_MANUSCRITO, header=self.ENCABEZADO, body=self.CUERPO)])
        ocr = FakeOcr()
        analisis = PageAnalyzer(ocr).analyse(fuente, 1)
        assert ocr.calls == 2 and [c.code.value for c in analisis.candidates] == ["002"]


class TestLaVelocidad:
    """El OCR y el paleógrafo se piden a la vez, y un lote de hojas también (2026-11-30)."""

    def test_el_ocr_y_el_paleografo_a_la_vez(self):
        import threading

        from resolutions.adapters.lector_de_manuscritos import LectorDeManuscritos

        empezo_el_paleografo = threading.Event()

        class OcrQueEspera:
            def read(self, image_png: bytes) -> OcrResult:
                # Si se pidieran en fila, el paleógrafo no habría empezado nunca.
                assert empezo_el_paleografo.wait(timeout=5), "el paleógrafo esperó al OCR"
                return OcrResult(text="Acta Nº 1. En Cartagena", mean_confidence=0.0)

        class PaleografoQueAvisa(ChatFalso):
            def resumir(self, texto: str, imagen: bytes | None = None) -> str:
                empezo_el_paleografo.set()
                return super().resumir(texto, imagen)

        lector = LectorDeManuscritos(OcrQueEspera(), PaleografoQueAvisa("Acta Nº 1 En Cartagena"), ChatFalso())
        assert lector.read(TestLasTresLecturasDeLaHoja.HOJA).text == "Acta Nº 1. En Cartagena"

    def test_un_lote_de_hojas_sale_en_su_orden(self):
        from resolutions.adapters.lector_de_manuscritos import LectorDeManuscritos

        class OcrPorHoja:
            def read(self, image_png: bytes) -> OcrResult:
                return OcrResult(text=f"hoja de {len(image_png)} bytes", mean_confidence=0.0)

        lector = LectorDeManuscritos(OcrPorHoja(), ChatFalso(), ChatFalso())
        franjas = [_imagen(1200, alto) for alto in (100, 200, 300, 400, 500)]
        assert lector.read_many(franjas) == [f"hoja de {len(f)} bytes" for f in franjas]


class TestCualquierLibroManuscrito:
    """El libro escrito a mano que su capa no delata se reconoce por sus primeras hojas (2026-12-04).

    Un libro sin capa de texto se leía en fila hoja por hoja: Tesseract en la
    franja, el de pago, Tesseract en la hoja entera y el lector de manuscritos.
    Pasadas unas hojas manuscritas, las demás van directo al lector de pago.
    """

    ENCABEZADO = "Resolución Número 7."
    CUERPO = "El Decano de la Facultad, Resuelve:\nConcédese la licencia.\nDada en Cartagena a los dos días de Mayo de 1941."

    class CascadaFalsa:
        """``read`` es la cascada: Tesseract no puede y la lee el de pago, con confianza cero."""

        def __init__(self, confianza_de_la_franja: float = 0.0, texto_impreso: str | None = None) -> None:
            self.en_cascada = self.de_pago = 0
            self._confianza = confianza_de_la_franja
            self._impreso = texto_impreso

        def read(self, image_png: bytes) -> OcrResult:
            self.en_cascada += 1
            if self._impreso is not None:
                return OcrResult(text=self._impreso, mean_confidence=0.9)
            return OcrResult(text=image_png.decode(), mean_confidence=self._confianza)

        def read_remote(self, image_png: bytes) -> OcrResult:
            self.de_pago += 1
            return OcrResult(text=image_png.decode(), mean_confidence=0.0)

    def _libro(self, hojas: int):
        from fakes import FakePage, FakePageSource

        return FakePageSource([FakePage(text="", header=self.ENCABEZADO, body=self.CUERPO) for _ in range(hojas)])

    def test_la_regla_del_libro(self):
        from resolutions.domain.lectura_de_manuscritos import es_un_libro_manuscrito

        assert not es_un_libro_manuscrito(2, 0)
        assert es_un_libro_manuscrito(3, 0)
        # Un libro mezclado sigue probando primero con el OCR de casa.
        assert not es_un_libro_manuscrito(3, 1)
        assert es_un_libro_manuscrito(8, 2)

    def test_sin_capa_las_primeras_hojas_lo_revelan_y_las_demas_van_directo(self):
        from resolutions.application.pipeline import PageAnalyzer

        fuente, ocr = self._libro(5), self.CascadaFalsa()
        analizador = PageAnalyzer(ocr)
        primeras = [analizador.analyse(fuente, n) for n in (1, 2, 3)]
        # Las tres primeras, por el camino largo: la franja y la hoja por la cascada.
        assert (ocr.en_cascada, ocr.de_pago) == (6, 0)
        demas = [analizador.analyse(fuente, n) for n in (4, 5)]
        # Las demás, directo al lector de pago: la franja y la hoja, sin Tesseract.
        assert (ocr.en_cascada, ocr.de_pago) == (6, 4)
        # La misma lectura por los dos caminos: el número de la cabeza, la fecha del pie.
        for analisis in primeras + demas:
            assert [c.code.value for c in analisis.candidates] == ["007"]
            assert "Dada en Cartagena" in analisis.text
        # Sin capa no hay capa mal decodificada que contar.
        assert not any(a.mis_decoded for a in demas)

    def test_un_libro_impreso_sin_capa_no_cambia(self):
        from resolutions.application.pipeline import PageAnalyzer

        fuente = self._libro(5)
        ocr = self.CascadaFalsa(texto_impreso="RESOLUCIÓN No. 007 DE 1999\nEl Decano de la Facultad de Medicina")
        analizador = PageAnalyzer(ocr)
        for n in range(1, 6):
            analizador.analyse(fuente, n)
        assert ocr.de_pago == 0

    def test_lo_aprendido_de_un_libro_no_pasa_al_siguiente(self):
        from resolutions.application.pipeline import PageAnalyzer

        ocr = self.CascadaFalsa()
        analizador = PageAnalyzer(ocr)
        uno, otro = self._libro(3), self._libro(1)
        for n in (1, 2, 3):
            analizador.analyse(uno, n)
        analizador.analyse(otro, 1)
        assert ocr.de_pago == 0

    def test_el_pipeline_olvida_el_libro_al_terminar(self):
        from resolutions.application.pipeline import (
            ClassificationPipeline,
            PipelineConfig,
        )

        ocr = self.CascadaFalsa()
        pipeline = ClassificationPipeline(ocr, config=PipelineConfig(max_workers=1, verify_declarations=False))
        pipeline.classify(self._libro(5))
        assert ocr.de_pago == 4
        assert pipeline._analyzer._libro is None


class TestElPlazoDeLasConsultas:
    """El paleógrafo y el conciliador esperan 75 s, no 120, y la respuesta lenta queda medida (2026-12-04)."""

    def test_el_plazo_del_paleografo_y_del_conciliador(self, tmp_path):
        from resolutions.adapters.lector_de_manuscritos import PLAZO_DE_UNA_CONSULTA
        from resolutions.api.worker.taller import Taller

        taller = Taller.desde(
            {"job_id": "t", "source": str(tmp_path / "l.pdf"), "settings": {"output_dir": str(tmp_path)}}
        )
        lector = taller.lector_de_manuscritos(object(), "llave")
        assert lector._paleografo._config.timeout_seconds == PLAZO_DE_UNA_CONSULTA
        assert lector._conciliador._config.timeout_seconds == PLAZO_DE_UNA_CONSULTA
        assert 60 < PLAZO_DE_UNA_CONSULTA < 120

    def test_la_respuesta_lenta_queda_en_el_registro(self, monkeypatch, caplog):
        import io
        import json
        import logging

        from resolutions.adapters import mistral_resumen
        from resolutions.adapters.mistral_resumen import MistralResumidor

        class Respuesta(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        cuerpo = {"choices": [{"message": {"content": "Resolución Número 7"}, "finish_reason": "stop"}]}
        monkeypatch.setattr("urllib.request.urlopen", lambda *_, **__: Respuesta(json.dumps(cuerpo).encode()))
        lector = MistralResumidor("llave", proveedor="mistral-paleografo")

        monkeypatch.setattr(mistral_resumen, "SEGUNDOS_DE_UNA_RESPUESTA_LENTA", 3600)
        with caplog.at_level(logging.INFO, logger=mistral_resumen.__name__):
            lector.resumir("hoja")
        assert "contestó en" not in caplog.text

        monkeypatch.setattr(mistral_resumen, "SEGUNDOS_DE_UNA_RESPUESTA_LENTA", -1)
        with caplog.at_level(logging.INFO, logger=mistral_resumen.__name__):
            lector.resumir("hoja")
        assert "mistral-paleografo contestó en" in caplog.text


class ChatQueCalla:
    """Un chat que acepta la consulta y no devuelve nada: el plazo de silencio, como el 9-dic."""

    def __init__(self, respuestas=()) -> None:
        self.respuestas, self.pedidos = list(respuestas), 0

    def resumir(self, texto: str, imagen: bytes | None = None) -> str:
        from resolutions.application.ports import ResumenNoDisponible

        self.pedidos += 1
        siguiente = self.respuestas.pop(0) if self.respuestas else None
        if siguiente is None:
            try:
                raise TimeoutError("timed out")
            except TimeoutError as error:
                raise ResumenNoDisponible("Mistral no respondió (TimeoutError) tras 1 intento") from error
        if isinstance(siguiente, BaseException):
            raise siguiente
        return siguiente


class TestElDisyuntor:
    """Con Mistral callado no se espera en vano: se deja de preguntarle un rato (2026-12-09).

    El 9-dic, con un libro solo, 8 de 9 consultas del paleógrafo y del
    conciliador agotaron el plazo, se repitieron, lo volvieron a agotar y la
    hoja salió con la lectura del OCR que ya tenía: 0,05 hojas por segundo.
    """

    HOJA = _imagen(1200, 1700)

    @staticmethod
    def _disyuntor(**kw):
        from resolutions.adapters.lector_de_manuscritos import Disyuntor

        reloj = [1000.0]
        return Disyuntor(reloj=lambda: reloj[0], **kw), reloj

    def test_se_abre_cuando_la_mayoria_de_las_ultimas_callo(self):
        disyuntor, _ = self._disyuntor(ventana=8, calladas_para_abrir=6, pausa=180)
        for contesto in (True, True, False, False, False, False, False):
            disyuntor.anotar(contesto)
            assert disyuntor.deja_pasar(), "con menos de 8 consultas no se juzga"
        disyuntor.anotar(False)
        assert not disyuntor.deja_pasar()

    def test_la_mitad_que_contesta_no_lo_abre(self):
        """Con cinco libros, la mitad callaba y la otra mitad traía su lectura: eso vale la pena."""
        disyuntor, _ = self._disyuntor(ventana=8, calladas_para_abrir=6)
        for contesto in (True, False) * 8:
            disyuntor.anotar(contesto)
        assert disyuntor.deja_pasar()

    def test_pasada_la_pausa_vuelve_a_probar_desde_cero(self, caplog):
        disyuntor, reloj = self._disyuntor(ventana=4, calladas_para_abrir=3, pausa=180)
        for _ in range(4):
            disyuntor.anotar(False)
        assert not disyuntor.deja_pasar() and not disyuntor.deja_pasar()
        reloj[0] += 181
        with caplog.at_level("WARNING", logger="resolutions.adapters.lector_de_manuscritos"):
            assert disyuntor.deja_pasar()
        assert "2 consultas no se hicieron" in caplog.text
        disyuntor.anotar(False)
        assert disyuntor.deja_pasar(), "lo de antes de la pausa no cuenta"

    def test_con_el_disyuntor_abierto_la_hoja_sale_con_el_ocr_sin_preguntar(self):
        from resolutions.adapters.lector_de_manuscritos import LectorDeManuscritos

        disyuntor, _ = self._disyuntor(ventana=2, calladas_para_abrir=2)
        disyuntor.anotar(False)
        disyuntor.anotar(False)
        paleografo, conciliador = ChatFalso("otra lectura"), ChatFalso("conciliada")
        lector = LectorDeManuscritos(MotorFalso("lo del OCR"), paleografo, conciliador, disyuntor=disyuntor)
        assert lector.read(self.HOJA).text == "lo del OCR"
        assert paleografo.pedidos == [] and conciliador.pedidos == []

    def test_lo_que_calla_se_repite_si_las_demas_contestan(self):
        from resolutions.adapters.lector_de_manuscritos import LectorDeManuscritos

        disyuntor, _ = self._disyuntor()
        for _ in range(6):
            disyuntor.anotar(True)
        paleografo = ChatQueCalla([None, "Acta Nº 1 En Cartagena a los 21 días"])
        lector = LectorDeManuscritos(MotorFalso("Acta Nº 1. En Cartagena, a los 21 días"), paleografo, ChatFalso(), disyuntor=disyuntor)
        lector.read(self.HOJA)
        assert paleografo.pedidos == 2

    def test_lo_que_calla_no_se_repite_si_las_demas_tambien_callan(self, caplog):
        from resolutions.adapters.lector_de_manuscritos import LectorDeManuscritos

        disyuntor, _ = self._disyuntor()
        for _ in range(4):
            disyuntor.anotar(False)
        paleografo = ChatQueCalla([None, "no debería pedirse"])
        lector = LectorDeManuscritos(MotorFalso("lo del OCR"), paleografo, ChatFalso(), disyuntor=disyuntor)
        with caplog.at_level("WARNING", logger="resolutions.adapters.lector_de_manuscritos"):
            assert lector.read(self.HOJA).text == "lo del OCR"
        assert paleografo.pedidos == 1
        assert "se queda la lectura que había" in caplog.text

    def test_un_fallo_que_no_es_silencio_no_cuenta(self):
        """Una respuesta cortada por el tope de tokens sí contestó: no dice nada de la saturación."""
        from resolutions.adapters.lector_de_manuscritos import LectorDeManuscritos
        from resolutions.application.ports import ResumenNoDisponible

        disyuntor, _ = self._disyuntor(ventana=2, calladas_para_abrir=1)
        paleografo = ChatQueCalla([ResumenNoDisponible("la respuesta de Mistral se cortó por el tope de tokens")])
        lector = LectorDeManuscritos(MotorFalso("lo del OCR"), paleografo, ChatFalso(), disyuntor=disyuntor)
        assert lector.read(self.HOJA).text == "lo del OCR"
        assert paleografo.pedidos == 1 and disyuntor.deja_pasar()

    @pytest.mark.parametrize("codigo, callo", [(429, True), (503, True), (524, True), (400, False), (401, False)])
    def test_que_cuenta_como_silencio(self, codigo, callo):
        import urllib.error

        from resolutions.adapters.lector_de_manuscritos import callo as es_silencio
        from resolutions.application.ports import ResumenNoDisponible

        try:
            raise urllib.error.HTTPError("u", codigo, "x", {}, None)
        except urllib.error.HTTPError as http:
            try:
                raise ResumenNoDisponible("no") from http
            except ResumenNoDisponible as error:
                assert es_silencio(error) is callo
        assert es_silencio(ConnectionResetError()) and es_silencio(urllib.error.URLError("timed out"))

    def test_detener_no_se_traga_como_un_fallo(self):
        """El operador pulsa «Detener»: la hoja no sigue al conciliador ni a la siguiente consulta."""
        from resolutions.adapters.lector_de_manuscritos import LectorDeManuscritos
        from resolutions.application.control import Cancelled

        paleografo = ChatQueCalla([Cancelled("detenido")])
        conciliador = ChatFalso("conciliada")
        lector = LectorDeManuscritos(MotorFalso("lo del OCR"), paleografo, conciliador, disyuntor=self._disyuntor()[0])
        with pytest.raises(Cancelled):
            lector.read(self.HOJA)
        assert conciliador.pedidos == []

    def test_el_taller_comparte_el_disyuntor_y_apaga_la_repeticion_del_chat(self):
        from types import SimpleNamespace

        from resolutions.adapters.lector_de_manuscritos import DISYUNTOR_DEL_CHAT
        from resolutions.api.worker.taller import Taller

        taller = SimpleNamespace(consumo=None, turnos_de_ia=None, control=SimpleNamespace(check=lambda: None))
        uno = Taller.lector_de_manuscritos(taller, object(), "llave")
        otro = Taller.lector_de_manuscritos(taller, object(), "llave")
        assert uno._disyuntor is otro._disyuntor is DISYUNTOR_DEL_CHAT
        assert uno._paleografo._config.repetir_tras_enviar is False
        assert uno._conciliador._config.repetir_tras_enviar is False
