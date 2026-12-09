"""Leer con ayuda de pago: cuándo se pide, cuándo no, y qué pasa si falla.

Lo que se fija acá es que activar el motor de pago no cambie ninguna decisión
del sistema salvo una: cuánto se lee. El reparto del libro, las costuras y el
inventario siguen saliendo de lo mismo; lo único que cambia es que las páginas
escritas a mano dejan de volver vacías.

Y que la ayuda sea ayuda: si el proveedor se cae, se agota o no tiene llave, el
trabajo sale igual con lo que leyó Tesseract. Un motor de lectura que puede
tumbar una caja de cuatrocientas páginas no es una mejora, es una dependencia.
"""

import http.client
import json
import urllib.error
from types import SimpleNamespace

import pytest

from resolutions.adapters.mistral_ocr import MistralOcr, MistralOcrConfig
from resolutions.adapters.ocr_cascada import MINIMO_UTIL, OcrEnCascada
from resolutions.application.consumo import Consumo
from resolutions.application.lectura import LecturaChoice, available_readers
from resolutions.application.ports import OcrResult, ResumenNoDisponible


class OcrFalso:
    """Un motor que contesta lo que se le diga, y cuenta cuántas veces se le pidió."""

    def __init__(self, texto: str = "", falla: bool = False) -> None:
        self.texto = texto
        self.falla = falla
        self.llamadas = 0

    def read(self, image_png: bytes) -> OcrResult:
        self.llamadas += 1
        if self.falla:
            raise RuntimeError("el proveedor se cayó")
        return OcrResult(text=self.texto, mean_confidence=0.0)


class TestLaCascada:
    def test_lo_que_el_local_leyo_bien_no_se_vuelve_a_pagar(self):
        """Una banda de encabezado que Tesseract leyó entera no se escala.

        Es la mitad del argumento para tener cascada y no un motor único: en un
        expediente mecanografiado el remoto no aportaría nada y se cobraría por
        cada página igual.
        """
        local = OcrFalso("RESOLUCION NUMERO 00412 DE 2024")
        remoto = OcrFalso("no debería llamarse")

        resultado = OcrEnCascada(local, remoto).read(b"imagen")

        assert resultado.text == "RESOLUCION NUMERO 00412 DE 2024"
        assert remoto.llamadas == 0

    def test_una_esquina_que_el_local_no_supo_leer_se_escala(self):
        """`', "'` es lo que Tesseract devuelve de un folio manuscrito."""
        local = OcrFalso("', “'")
        remoto = OcrFalso("135 70/1")

        resultado = OcrEnCascada(local, remoto).read(b"imagen")

        assert resultado.text == "135 70/1"
        assert remoto.llamadas == 1

    def test_la_puntuacion_no_cuenta_como_lectura(self):
        """Medir la longitud a secas haría pasar por texto el ruido del escaneo."""
        local = OcrFalso("-" * (MINIMO_UTIL * 3))
        remoto = OcrFalso("200/V")

        assert OcrEnCascada(local, remoto).read(b"imagen").text == "200/V"

    def test_si_el_local_falla_se_escala_igual_pero_se_cuenta(self, caplog):
        """La lectura no cambia; lo que cambia es que se ve que se pagó por un fallo del equipo."""
        local = OcrFalso(falla=True)
        remoto = OcrFalso("RESOLUCION 00412")
        consumo = Consumo()

        with caplog.at_level("WARNING", logger="resolutions.adapters.ocr_cascada"):
            cascada = OcrEnCascada(local, remoto, consumo=consumo)
            assert cascada.read(b"imagen").text == "RESOLUCION 00412"
            cascada.read(b"imagen")

        assert remoto.llamadas == 2
        assert consumo.ocr_local_fallido == 2
        assert consumo.as_dict()["ocr_local_fallido"] == 2
        assert sum("OCR local falló" in r.message for r in caplog.records) == 2

    def test_si_tesseract_solo_se_paso_de_tiempo_se_reintenta_gratis(self, monkeypatch):
        """2026-10-29: con el equipo ahogado, cada página que superaba los 15 s se pagaba."""
        from resolutions.adapters import ocr_cascada
        from resolutions.adapters.tesseract_ocr import TesseractError

        monkeypatch.setattr(ocr_cascada, "ESPERA_ANTES_DE_REINTENTAR", 0)

        class Lento(OcrFalso):
            def read(self, image_png: bytes) -> OcrResult:
                self.llamadas += 1
                if self.llamadas == 1:
                    raise TesseractError("Tesseract superó 15 s")
                return OcrResult(text="RESOLUCION NUMERO 00412 DE 2024", mean_confidence=0.0)

        local, remoto = Lento(), OcrFalso("no debería pagarse")
        assert OcrEnCascada(local, remoto).read(b"imagen").text == "RESOLUCION NUMERO 00412 DE 2024"
        assert (local.llamadas, remoto.llamadas) == (2, 0)

        # Si se pasa de tiempo dos veces, se escala como siempre.
        class SiempreLento(OcrFalso):
            def read(self, image_png: bytes) -> OcrResult:
                self.llamadas += 1
                raise TesseractError("Tesseract superó 15 s")

        local, remoto = SiempreLento(), OcrFalso("RESOLUCION 00412")
        assert OcrEnCascada(local, remoto).read(b"imagen").text == "RESOLUCION 00412"
        assert (local.llamadas, remoto.llamadas) == (2, 1)

    def test_si_el_remoto_se_cae_queda_la_lectura_local(self):
        local = OcrFalso("algo poco")
        remoto = OcrFalso(falla=True)

        assert OcrEnCascada(local, remoto).read(b"imagen").text == "algo poco"

    def test_y_si_el_remoto_tampoco_lee_no_se_empeora_lo_que_habia(self):
        """Gastar una llamada no es motivo para quedarse con la peor de las dos."""
        local = OcrFalso("70/v")
        remoto = OcrFalso("")

        assert OcrEnCascada(local, remoto).read(b"imagen").text == "70/v"

    def test_si_el_local_se_cae_se_pregunta_igual(self):
        local = OcrFalso(falla=True)
        remoto = OcrFalso("200/V")

        assert OcrEnCascada(local, remoto).read(b"imagen").text == "200/V"


class TestElAdaptadorDeMistral:
    def test_sin_llave_devuelve_vacio_en_vez_de_fallar(self):
        """No tener llave es una respuesta, no una avería del documento."""
        assert MistralOcr(api_key="").read(b"imagen").text == ""

    def test_arma_la_peticion_que_el_proveedor_espera(self, monkeypatch):
        capturado = {}

        class RespuestaFalsa:
            def read(self):
                return json.dumps({"pages": [{"markdown": "135 70/1"}]}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def urlopen_falso(peticion, timeout=None):
            capturado["url"] = peticion.full_url
            capturado["auth"] = peticion.get_header("Authorization")
            capturado["cuerpo"] = json.loads(peticion.data)
            return RespuestaFalsa()

        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)
        monkeypatch.setattr("json.load", lambda conexion: json.loads(conexion.read()))

        resultado = MistralOcr(api_key="llave-de-prueba").read(b"imagen")

        assert resultado.text == "135 70/1"
        assert capturado["url"].endswith("/v1/ocr")
        assert capturado["auth"] == "Bearer llave-de-prueba"
        assert capturado["cuerpo"]["document"]["image_url"].startswith("data:image/png;base64,")

    def test_un_error_del_proveedor_deja_la_pagina_sin_texto(self, monkeypatch):
        """Y no levanta: una página ilegible no puede tumbar cuatrocientas."""
        import urllib.error

        def urlopen_falso(peticion, timeout=None):
            raise urllib.error.HTTPError(peticion.full_url, 500, "boom", {}, None)

        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)

        motor = MistralOcr(api_key="x", config=MistralOcrConfig(reintentos=1))
        assert motor.read(b"imagen").text == ""

    def test_un_rechazo_por_ritmo_se_reintenta(self, monkeypatch):
        """Un 429 es "más despacio", no "no se puede"."""
        import urllib.error

        intentos = {"n": 0}

        class RespuestaFalsa:
            def read(self):
                return json.dumps({"pages": [{"markdown": "200/V"}]}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def urlopen_falso(peticion, timeout=None):
            intentos["n"] += 1
            if intentos["n"] == 1:
                raise urllib.error.HTTPError(peticion.full_url, 429, "slow", {}, None)
            return RespuestaFalsa()

        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)
        monkeypatch.setattr("json.load", lambda conexion: json.loads(conexion.read()))
        monkeypatch.setattr("time.sleep", lambda _segundos: None)

        motor = MistralOcr(api_key="x", config=MistralOcrConfig(espera_inicial=0.0))
        assert motor.read(b"imagen").text == "200/V"
        assert intentos["n"] == 2


class TestLaEleccionDelOperador:
    def test_el_local_siempre_se_puede_pedir(self):
        assert LecturaChoice.LOCAL.is_available({})

    def test_el_de_pago_necesita_su_llave(self):
        assert not LecturaChoice.MISTRAL.is_available({})
        assert LecturaChoice.MISTRAL.is_available({"mistral_api_key": "x"})

    def test_por_omision_se_lee_como_siempre(self):
        """Quien no pida nada sigue trabajando igual que antes, y gratis."""
        assert LecturaChoice.parse(None) is LecturaChoice.LOCAL
        assert LecturaChoice.parse("") is LecturaChoice.LOCAL

    def test_un_motor_desconocido_no_se_adivina(self):
        with pytest.raises(ValueError):
            LecturaChoice.parse("el-que-sea")

    def test_la_pantalla_recibe_que_hay_y_que_no(self):
        assert available_readers({}) == {
            "local": True,
            "mistral": False,
            "mistral-nombres": False,
        }
        assert available_readers({"mistral_api_key": "x"}) == {
            "local": True,
            "mistral": True,
            "mistral-nombres": True,
        }


class TestUnCorteDeConexionNoEsUnaRespuesta:
    """Leyendo ocho páginas a la vez, el proveedor corta conexiones.

    Llegan `RemoteDisconnected` e `IncompleteRead` en mitad de una respuesta, y
    eso no es un "no": es una llamada que hay que repetir. Darlas por
    definitivas hacía que un libro entero se diera por leído en trece segundos,
    con sus 398 páginas vacías y sin una sola cédula -- cada corte volvía al
    instante, así que el trabajo terminaba a la velocidad de los fallos.
    """

    def test_una_conexion_cortada_se_repite(self, monkeypatch):
        import json as _json

        intentos = {"n": 0}

        class RespuestaFalsa:
            def read(self):
                return _json.dumps({"pages": [{"markdown": "7882907"}]}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def urlopen_falso(peticion, timeout=None):
            intentos["n"] += 1
            if intentos["n"] < 3:
                raise ConnectionResetError("el proveedor cerró la conexión")
            return RespuestaFalsa()

        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)
        monkeypatch.setattr("json.load", lambda conexion: _json.loads(conexion.read()))
        monkeypatch.setattr("time.sleep", lambda _s: None)

        motor = MistralOcr(api_key="x", config=MistralOcrConfig(espera_inicial=0.0))
        assert motor.read(b"imagen").text == "7882907"
        assert intentos["n"] == 3

    def test_un_proveedor_caido_se_reintenta_y_luego_se_deja(self, monkeypatch):
        """Y no para siempre: agotados los intentos, la página vuelve vacía."""
        intentos = {"n": 0}

        def urlopen_falso(peticion, timeout=None):
            intentos["n"] += 1
            raise ConnectionResetError("sigue cerrando")

        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)
        monkeypatch.setattr("time.sleep", lambda _s: None)

        motor = MistralOcr(
            api_key="x", config=MistralOcrConfig(reintentos=4, espera_inicial=0.0)
        )
        assert motor.read(b"imagen").text == ""
        assert intentos["n"] == 4

    def test_una_llave_mala_no_se_repite(self, monkeypatch):
        """Un 401 no mejora por insistir: se contesta a la primera."""
        import urllib.error

        intentos = {"n": 0}

        def urlopen_falso(peticion, timeout=None):
            intentos["n"] += 1
            raise urllib.error.HTTPError(peticion.full_url, 401, "no", {}, None)

        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)
        monkeypatch.setattr("time.sleep", lambda _s: None)

        assert MistralOcr(api_key="x").read(b"imagen").text == ""
        assert intentos["n"] == 1


class TestCuandoSeAcabaElCredito:
    """Un 402 es de la cuenta, no de la página.

    Pasó en mitad de un libro de 398 hojas: el proveedor empezó a contestar
    "API budget exhausted" y el sistema se lo preguntó cuatrocientas veces. El
    registro se llenó de líneas idénticas que tapaban cualquier otro problema, y
    cada página gastaba una ida y vuelta a la red para oír lo mismo.
    """

    def _urlopen_sin_credito(self, intentos):
        import urllib.error

        def urlopen_falso(peticion, timeout=None):
            intentos["n"] += 1
            raise urllib.error.HTTPError(
                peticion.full_url, 402, "budget", {}, None
            )

        return urlopen_falso

    def test_no_se_vuelve_a_preguntar(self, monkeypatch):
        intentos = {"n": 0}
        monkeypatch.setattr("urllib.request.urlopen", self._urlopen_sin_credito(intentos))
        monkeypatch.setattr("time.sleep", lambda _s: None)

        motor = MistralOcr(api_key="x")
        for _ in range(5):
            assert motor.read(b"imagen").text == ""

        assert intentos["n"] == 1
        assert motor.sin_presupuesto

    def test_y_el_trabajo_sigue_con_lo_que_lea_el_local(self, monkeypatch):
        """Quedarse sin crédito degrada la lectura; no tumba el documento."""
        intentos = {"n": 0}
        monkeypatch.setattr("urllib.request.urlopen", self._urlopen_sin_credito(intentos))
        monkeypatch.setattr("time.sleep", lambda _s: None)

        local = OcrFalso("RESOLUCION NUMERO 00412 DE 2024")
        cascada = OcrEnCascada(local=local, remoto=MistralOcr(api_key="x"))

        assert cascada.read(b"imagen").text == "RESOLUCION NUMERO 00412 DE 2024"


def _respuesta(paginas=1, markdown="135 70/1"):
    """Una respuesta del proveedor como la devuelve `urlopen`."""

    class RespuestaFalsa:
        def read(self):
            return json.dumps(
                {"pages": [{"markdown": markdown}], "usage_info": {"pages_processed": paginas}}
            ).encode()

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    return RespuestaFalsa()


class TestLosTropiezosDeCloudflareSeReintentan:
    """2026-12-09: «el OCR de Mistral respondió 520» vaciaba la tanda al primer intento.

    520-524 los pone Cloudflare, delante de la API, cuando el servidor de
    Mistral no contesta bien: pasan solos, como un 502.
    """

    @staticmethod
    def _primero_falla(codigo, respuesta):
        import urllib.error

        intentos = {"n": 0}

        def urlopen_falso(peticion, timeout=None):
            intentos["n"] += 1
            if intentos["n"] == 1:
                raise urllib.error.HTTPError(peticion.full_url, codigo, "cloudflare", {}, None)
            return respuesta

        return intentos, urlopen_falso

    @pytest.mark.parametrize("codigo", [520, 521, 522, 523, 524])
    def test_una_pagina_se_vuelve_a_pedir(self, monkeypatch, codigo):
        intentos, urlopen_falso = self._primero_falla(codigo, _respuesta(markdown="200/V"))
        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)
        monkeypatch.setattr("json.load", lambda conexion: json.loads(conexion.read()))
        monkeypatch.setattr("time.sleep", lambda _segundos: None)

        motor = MistralOcr(api_key="x", config=MistralOcrConfig(espera_inicial=0.0))
        assert motor.read(b"imagen").text == "200/V"
        assert intentos["n"] == 2

    def test_la_tanda_no_se_pierde_por_un_520(self, monkeypatch):
        class RespuestaDeLaTanda:
            def read(self):
                return json.dumps(
                    {
                        "pages": [{"index": 0, "markdown": "ACTA 1"}, {"index": 1, "markdown": "ACTA 2"}],
                        "usage_info": {"pages_processed": 2},
                    }
                ).encode()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        intentos, urlopen_falso = self._primero_falla(520, RespuestaDeLaTanda())
        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)
        monkeypatch.setattr("json.load", lambda conexion: json.loads(conexion.read()))
        monkeypatch.setattr("time.sleep", lambda _segundos: None)
        caras = [TestElSobreDeLaTanda.jpeg(300, 400), TestElSobreDeLaTanda.jpeg(300, 400)]

        motor = MistralOcr(api_key="x", config=MistralOcrConfig(espera_inicial=0.0))
        assert motor.read_many(caras) == ["ACTA 1", "ACTA 2"]
        assert intentos["n"] == 2

    def test_un_error_de_verdad_sigue_sin_reintentarse(self, monkeypatch):
        """Un 401 -- llave mala -- no mejora por repetirlo: una sola petición."""
        intentos, urlopen_falso = self._primero_falla(401, _respuesta())
        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)
        monkeypatch.setattr("time.sleep", lambda _segundos: None)

        motor = MistralOcr(api_key="x", config=MistralOcrConfig(espera_inicial=0.0))
        assert motor.read(b"imagen").text == ""
        assert intentos["n"] == 1

class TestElTopeDeGastoDelTrabajo:
    """Ni una p\u00e1gina m\u00e1s de las que el operador autoriz\u00f3.

    Existe porque una caja son cientos de p\u00e1ginas y el motor remoto cobra por
    cada una: hasta ahora la \u00fanica se\u00f1al de que un trabajo se hab\u00eda comido el
    cr\u00e9dito llegaba cuando el proveedor contestaba "sin presupuesto" en mitad
    del libro siguiente.
    """

    def motor(self, monkeypatch, tope, llamadas):
        def urlopen_falso(peticion, timeout=None):
            llamadas.append(peticion)
            return _respuesta()

        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)
        monkeypatch.setattr("json.load", lambda conexion: json.loads(conexion.read()))
        consumo = Consumo(tope_de_paginas=tope)
        return MistralOcr(api_key="llave", consumo=consumo), consumo

    def test_se_deja_de_pedir_al_alcanzarlo(self, monkeypatch):
        llamadas = []
        motor, consumo = self.motor(monkeypatch, tope=3, llamadas=llamadas)
        for _ in range(10):
            motor.read(b"imagen")
        assert len(llamadas) == 3
        assert consumo.as_dict()["paginas_facturadas"] == 3

    def test_sin_tope_no_se_limita_nada(self, monkeypatch):
        llamadas = []
        motor, _ = self.motor(monkeypatch, tope=None, llamadas=llamadas)
        for _ in range(5):
            motor.read(b"imagen")
        assert len(llamadas) == 5

    def test_pasado_el_tope_la_pagina_vuelve_sin_texto_y_no_falla(self, monkeypatch):
        """Alcanzar el tope no rompe el trabajo: el libro se sigue partiendo.

        El corte de un libro de diplomas sale de medir tinta y no necesita OCR,
        as\u00ed que pasado el tope los documentos salen igual, s\u00f3lo que nombrados
        por su folio o su orden en vez de por su c\u00e9dula.
        """
        motor, _ = self.motor(monkeypatch, tope=1, llamadas=[])
        motor.read(b"imagen")
        segunda = motor.read(b"imagen")
        assert segunda.text == ""
        assert segunda.mean_confidence == 0.0

    def test_el_tope_se_mira_antes_de_gastar(self, monkeypatch):
        """Un tope que se comprueba al volver ya pag\u00f3 la p\u00e1gina que sobraba."""
        llamadas = []
        motor, _ = self.motor(monkeypatch, tope=0, llamadas=llamadas)
        motor.read(b"imagen")
        assert llamadas == []


class TestLoQueViajaPesaLoMenosPosible:
    """Una p\u00e1gina a 300 dpi son 2,6 MB en PNG y 718 KB en JPEG.

    Con ocho lectores en vuelo esa diferencia es la que hay entre una
    conversaci\u00f3n normal con el proveedor y la r\u00e1faga de conexiones cortadas que
    este mismo adaptador tiene que reintentar. Se comprob\u00f3 sobre el caso dif\u00edcil
    -- la cara 3 del libro 7, manuscrita -- que la lectura no cambia.
    """

    def capturar(self, monkeypatch, imagen):
        capturado = {}

        def urlopen_falso(peticion, timeout=None):
            capturado["cuerpo"] = json.loads(peticion.data)
            return _respuesta()

        monkeypatch.setattr("urllib.request.urlopen", urlopen_falso)
        monkeypatch.setattr("json.load", lambda conexion: json.loads(conexion.read()))
        MistralOcr(api_key="llave").read(imagen)
        return capturado["cuerpo"]["document"]["image_url"]

    def escaneo(self):
        """Un PNG con grano, que es lo que produce un escáner de verdad.

        Con ruido y no con texto vectorial limpio: un PNG de texto nítido se
        comprime tan bien que la JPEG sale más pesada, y una prueba montada así
        fijaría lo contrario de lo que pasa con el papel.
        """
        import random

        import pymupdf

        random.seed(7)
        ancho, alto = 900, 1200
        pixeles = bytes(random.randrange(120, 210) for _ in range(ancho * alto))
        return pymupdf.Pixmap(
            pymupdf.csGRAY, ancho, alto, pixeles, False
        ).tobytes("png")

    def test_un_escaneo_viaja_comprimido(self, monkeypatch):
        url = self.capturar(monkeypatch, self.escaneo())
        assert url.startswith("data:image/jpeg;base64,")

    def test_y_pesa_menos_que_el_original(self, monkeypatch):
        import base64

        original = self.escaneo()
        url = self.capturar(monkeypatch, original)
        enviado = base64.b64decode(url.split(",", 1)[1])
        assert len(enviado) < len(original)

    def test_lo_que_no_mejora_comprimido_se_manda_como_estaba(self, monkeypatch):
        """El caso contrario, y cuesta una prueba descubrirlo.

        Sobre una imagen sintética de texto nítido -- lo que sale de rasterizar
        un PDF nativo -- el PNG gana por bastante: 931 KB contra 1,7 MB de JPEG.
        Comprimir a ciegas habría hecho más pesadas las páginas que ya iban
        ligeras, así que se manda la más pequeña de las dos.
        """
        import pymupdf

        documento = pymupdf.open()
        pagina = documento.new_page(width=1700, height=2200)
        for indice in range(120):
            pagina.insert_text(
                (40, 30 + indice * 18),
                "C.C. No. 7.882.907 Expedida en Arizona Bolivar  ALBERTO FERNANDEZ",
                fontsize=11,
            )
        nitida = pagina.get_pixmap(
            matrix=pymupdf.Matrix(3, 3), colorspace=pymupdf.csGRAY, alpha=False
        ).tobytes("png")
        documento.close()

        url = self.capturar(monkeypatch, nitida)
        assert url.startswith("data:image/png;base64,")

    def test_una_esquina_pequena_se_manda_tal_cual(self, monkeypatch):
        """Recomprimir unos kilobytes costar\u00eda m\u00e1s tiempo del que ahorrar\u00eda."""
        url = self.capturar(monkeypatch, b"\x89PNG" + b"\x00" * 100)
        assert url.startswith("data:image/png;base64,")

    def test_una_imagen_que_no_se_deja_recomprimir_se_manda_igual(self, monkeypatch):
        """Abaratar jam\u00e1s puede costar una lectura."""
        rota = b"\x89PNG" + b"basura" * 50000
        url = self.capturar(monkeypatch, rota)
        assert url.startswith("data:image/png;base64,")


class TestLaLecturaDeAhorro:
    """La tercera forma de leer: pagar por la franja del nombre, no por la hoja.

    El proveedor cobra por **página procesada**, así que diez franjas apiladas
    en una imagen son una página. Medido sobre el libro de posgrados 3858080 --
    manuscrito y sin cédulas en el papel --: dieciséis caras leídas por dos
    páginas facturadas, los dieciséis nombres correctos.

    Lo que se deja de leer de esas caras es el folio, la fecha y el título. En un
    libro manuscrito eso no cuesta nada -- salen ilegibles igual y el FUID los
    escribe N/A con esta opción y sin ella -- y es justamente donde el ahorro
    hace falta, porque son los libros que obligan a pagar cada cara.
    """

    def test_es_una_eleccion_mas_del_operador(self):
        assert LecturaChoice.parse("mistral-nombres") is LecturaChoice.MISTRAL_NOMBRES

    def test_se_llama_por_lo_que_hace_y_no_por_el_proveedor(self):
        assert LecturaChoice.MISTRAL_NOMBRES.label == "OCR + IA (ahorro)"

    def test_necesita_la_misma_llave_que_la_otra(self):
        assert not LecturaChoice.MISTRAL_NOMBRES.is_available({})
        assert LecturaChoice.MISTRAL_NOMBRES.is_available({"mistral_api_key": "x"})

    def test_y_la_pantalla_la_recibe_con_las_demas(self):
        disponibles = available_readers({"mistral_api_key": "x"})
        assert disponibles == {
            "local": True,
            "mistral": True,
            "mistral-nombres": True,
        }


class TestElSobreDeLaTanda:
    """Las caras de una tanda viajan juntas, y cada una tan ligera como sola.

    Medido sobre doce caras del libro 7 a 300 ppp: el sobre pesaba doce megas
    -- treinta y uno en el peor de los casos -- y tardaba dos segundos y medio
    en armarse, porque cada cara entraba como PNG decodificado. En JPEG e
    incrustado tal cual pesa cinco y se arma en cuatro centésimas.
    """

    @staticmethod
    def jpeg(ancho: int, alto: int) -> bytes:
        from io import BytesIO

        from PIL import Image

        salida = BytesIO()
        Image.new("L", (ancho, alto), 220).save(salida, "JPEG", quality=85)
        return salida.getvalue()

    def test_cada_jpeg_entra_tal_cual_sin_recomprimir(self):
        import pymupdf

        from resolutions.adapters.mistral_ocr import _encuadernadas

        caras = [self.jpeg(300, 400), self.jpeg(320, 410)]
        sobre = _encuadernadas(caras)

        with pymupdf.open("pdf", sobre) as documento:
            assert documento.page_count == 2
            for pagina, original in zip(documento, caras, strict=True):
                xref = pagina.get_images(full=True)[0][0]
                assert documento.xref_get_key(xref, "Filter") == ("name", "/DCTDecode")
                assert documento.extract_image(xref)["image"] == original

    def test_cada_pagina_mide_lo_que_mide_su_imagen(self):
        import pymupdf

        from resolutions.adapters.mistral_ocr import _encuadernadas

        with pymupdf.open("pdf", _encuadernadas([self.jpeg(300, 400)])) as documento:
            assert (round(documento[0].rect.width), round(documento[0].rect.height)) == (300, 400)

    def test_lo_que_no_es_una_imagen_no_arma_sobre(self):
        from resolutions.adapters.mistral_ocr import _encuadernadas

        assert _encuadernadas([b"esto no es una imagen"]) is None


class TestDetenerNoPagaMas:
    """2026-11-09: tras «Detener», Mistral siguió cobrando 8 páginas en 17 s.

    Cada habilidad pregunta al control entre página y página, pero lo que ya
    estaba en cola en sus hilos se seguía pidiendo. Ahora cada lector de pago
    pregunta antes de cada petición, también con el turno ya tomado.
    """

    def _control(self, estados):
        from resolutions.application.control import FlagRunControl

        return FlagRunControl(lambda: estados[0]).check

    def _nunca(self, monkeypatch):
        def urlopen_prohibido(peticion, timeout=None):
            raise AssertionError("se pidió a Mistral con el trabajo detenido")

        monkeypatch.setattr("urllib.request.urlopen", urlopen_prohibido)

    def test_el_ocr_no_pide_con_el_trabajo_detenido(self, monkeypatch):
        from resolutions.application.control import Cancelled

        self._nunca(monkeypatch)
        motor = MistralOcr(api_key="llave", antes_de_pedir=self._control(["cancelled"]))
        with pytest.raises(Cancelled):
            motor.read(b"\x89PNG imagen")
        with pytest.raises(Cancelled):
            motor.read_many([b"uno", b"dos"])

    def test_detenido_mientras_esperaba_turno_tampoco_paga(self, monkeypatch):
        """El turno común de la IA (8 a la vez): se detiene mientras se espera."""
        from contextlib import contextmanager

        from resolutions.application.control import Cancelled

        self._nunca(monkeypatch)
        estados = ["running"]

        @contextmanager
        def turno_lento():
            estados[0] = "cancelled"  # el operador pulsó «Detener» mientras esperaba
            yield

        motor = MistralOcr(api_key="llave", turnos=turno_lento(), antes_de_pedir=self._control(estados))
        with pytest.raises(Cancelled):
            motor.read(b"\x89PNG imagen")

    def test_el_juez_de_costuras_y_el_resumidor_tampoco(self, monkeypatch):
        from resolutions.adapters.mistral_resumen import MistralResumidor
        from resolutions.adapters.mistral_revisor import MistralJuezDeCosturas
        from resolutions.application.control import Cancelled

        self._nunca(monkeypatch)
        detenido = self._control(["cancelled"])
        with pytest.raises(Cancelled):
            MistralJuezDeCosturas(api_key="llave", antes_de_pedir=detenido).decidir(
                [{"pagina": 1, "texto": "a"}, {"pagina": 2, "texto": "b"}], [(1, 2)], "reglas"
            )
        with pytest.raises(Cancelled):
            MistralResumidor(api_key="llave", antes_de_pedir=detenido)._pedir(b"{}")

    def test_sin_control_lee_como_siempre(self, monkeypatch):
        respuesta = {"pages": [{"index": 0, "markdown": "hola"}], "usage_info": {"pages_processed": 1}}

        class Conexion:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return json.dumps(respuesta).encode()

        monkeypatch.setattr("urllib.request.urlopen", lambda peticion, timeout=None: Conexion())
        monkeypatch.setattr("json.load", lambda conexion: json.loads(conexion.read()))
        estados = ["running"]
        assert MistralOcr(api_key="llave", antes_de_pedir=self._control(estados)).read(b"\x89PNG").text == "hola"

    def test_el_taller_del_trabajo_le_da_su_control(self, monkeypatch, tmp_path):
        """El cableado de verdad: el lector que arma el taller pregunta al control del trabajo."""
        from resolutions.api.worker.taller import Taller
        from resolutions.application.control import Cancelled

        self._nunca(monkeypatch)
        taller = Taller.desde(
            {
                "job_id": "j1",
                "source": str(tmp_path / "a.pdf"),
                "lectura": "mistral",
                "controls": {"j1": "cancelled"},
                "settings": {"output_dir": str(tmp_path), "mistral_api_key": "llave"},
            }
        )
        lector = taller.lector_de_pago()
        assert lector is not None
        with pytest.raises(Cancelled):
            lector.read(b"\x89PNG imagen")


class _RespuestaDelChat:
    """Lo que `urlopen` devuelve: el cuerpo tal cual, sea JSON o no."""

    def __init__(self, cuerpo: bytes) -> None:
        self._cuerpo = cuerpo

    @classmethod
    def con(cls, texto: str) -> "_RespuestaDelChat":
        return cls(
            json.dumps(
                {
                    "choices": [{"message": {"content": texto}}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 8},
                }
            ).encode()
        )

    def read(self):
        return self._cuerpo

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class TestElChatRepiteLoQueSeCortoPorLaRed:
    """2026-11-26: «Mistral no respondió (timed out)» dejaba un sello sin transcribir.

    El OCR de pago ya repetía los cortes de conexión; el chat -- el sello, el
    nombre, el resumen del acta -- los daba por perdidos a la primera. Un corte
    no es un «no» del proveedor: se repite con las mismas esperas que un 429,
    sin contarlo como rechazo, y sólo agotados los intentos cuenta un fallo.

    Pero no todos cuestan lo mismo: lo que no se mandó (``URLError``) se repite
    hasta el tope, gratis; lo que se cortó con la petición ya enviada, que
    Mistral pudo cobrar, una sola vez y con un aviso que lo dice.
    """

    @staticmethod
    def _contestando(monkeypatch, *respuestas):
        """Un `urlopen` que da cada respuesta en orden y repite la última."""
        pedidas: list = []

        def urlopen(peticion, timeout=None):
            pedidas.append(peticion)
            siguiente = respuestas[min(len(pedidas), len(respuestas)) - 1]
            if isinstance(siguiente, BaseException):
                raise siguiente
            return siguiente

        monkeypatch.setattr("urllib.request.urlopen", urlopen)
        return pedidas

    @staticmethod
    def _cuenta(consumo: Consumo) -> dict:
        return consumo.as_dict()["proveedores"].get("mistral-resumen", {})

    @pytest.mark.parametrize(
        "corte",
        [
            urllib.error.URLError(TimeoutError("timed out")),
            TimeoutError("The read operation timed out"),
            http.client.RemoteDisconnected("Remote end closed connection without response"),
            http.client.IncompleteRead(b'{"choi'),
            ConnectionResetError("el proveedor cerró la conexión"),
        ],
        ids=["timed-out", "plazo-de-lectura", "remote-disconnected", "incomplete-read", "conexion-reiniciada"],
    )
    def test_un_corte_y_luego_la_respuesta(self, monkeypatch, caplog, corte):
        from resolutions.adapters.mistral_resumen import MistralResumidor

        pedidas = self._contestando(monkeypatch, corte, _RespuestaDelChat.con("Listo."))
        esperas: list[float] = []
        consumo = Consumo()

        with caplog.at_level("WARNING", logger="resolutions.adapters.mistral_resumen"):
            resumen = MistralResumidor("llave", consumo=consumo, esperar=esperas.append).resumir("t")

        assert resumen == "Listo."
        assert len(pedidas) == 2
        assert esperas == [2.0]
        assert self._cuenta(consumo)["fallos"] == 0
        assert self._cuenta(consumo)["rechazos"] == 0, "un corte no es un «más despacio»"
        # Sólo lo que llegó a mandarse avisa de que pudo cobrarse.
        cobros = [r for r in caplog.records if "pudo cobrarse" in r.getMessage()]
        assert len(cobros) == (0 if isinstance(corte, urllib.error.URLError) else 1)

    @pytest.mark.parametrize(
        "corte",
        [
            TimeoutError("The read operation timed out"),
            http.client.RemoteDisconnected("Remote end closed connection without response"),
            http.client.IncompleteRead(b'{"choi'),
        ],
        ids=["plazo-de-lectura", "remote-disconnected", "incomplete-read"],
    )
    def test_lo_ya_enviado_se_repite_una_sola_vez(self, monkeypatch, caplog, corte):
        """Mistral pudo cobrarla: dos peticiones como mucho, un fallo y un aviso que lo dice."""
        from resolutions.adapters.mistral_resumen import MistralResumidor
        from resolutions.application.ports import ResumenNoDisponible

        pedidas = self._contestando(monkeypatch, corte)
        esperas: list[float] = []
        consumo = Consumo()
        resumidor = MistralResumidor("llave", consumo=consumo, esperar=esperas.append)

        with (
            caplog.at_level("WARNING", logger="resolutions.adapters.mistral_resumen"),
            pytest.raises(ResumenNoDisponible, match="tras 2 intentos"),
        ):
            resumidor.resumir("t")
        assert len(pedidas) == 2
        assert esperas == [2.0]
        assert self._cuenta(consumo)["fallos"] == 1
        assert self._cuenta(consumo)["rechazos"] == 0
        [aviso] = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
        assert "pudo cobrarse" in aviso

    def test_lo_que_no_se_mando_no_gasta_la_unica_repeticion(self, monkeypatch):
        """Enviada, sin enviar y enviada otra vez: tres peticiones y ninguna más."""
        from resolutions.adapters.mistral_resumen import MistralResumidor
        from resolutions.application.ports import ResumenNoDisponible

        pedidas = self._contestando(
            monkeypatch,
            TimeoutError("The read operation timed out"),
            urllib.error.URLError(TimeoutError("timed out")),
            http.client.RemoteDisconnected("Remote end closed connection without response"),
            _RespuestaDelChat.con("no debería pedirse"),
        )
        esperas: list[float] = []
        consumo = Consumo()

        with pytest.raises(ResumenNoDisponible, match=r"\(RemoteDisconnected\) tras 3 intentos"):
            MistralResumidor("llave", consumo=consumo, esperar=esperas.append).resumir("t")
        assert len(pedidas) == 3
        assert esperas == [2.0, 5.0]
        assert self._cuenta(consumo)["fallos"] == 1

    def test_si_la_red_no_vuelve_queda_sin_resumen_y_un_solo_fallo(self, monkeypatch):
        from resolutions.adapters.mistral_resumen import MistralResumidor
        from resolutions.application.ports import ResumenNoDisponible

        pedidas = self._contestando(monkeypatch, urllib.error.URLError(TimeoutError("timed out")))
        esperas: list[float] = []
        consumo = Consumo()
        resumidor = MistralResumidor("llave", consumo=consumo, esperar=esperas.append)

        with pytest.raises(ResumenNoDisponible, match=r"no respondió \(timed out\) tras 4 intentos"):
            resumidor.resumir("t")
        assert len(pedidas) == 4
        assert esperas == [2.0, 5.0, 10.0]
        assert self._cuenta(consumo)["fallos"] == 1

    def test_un_cuerpo_que_no_es_json_no_se_repite(self, monkeypatch):
        from resolutions.adapters.mistral_resumen import MistralResumidor
        from resolutions.application.ports import ResumenNoDisponible

        pedidas = self._contestando(monkeypatch, _RespuestaDelChat(b"<html>502 Bad Gateway</html>"))
        esperas: list[float] = []
        consumo = Consumo()

        with pytest.raises(ResumenNoDisponible, match="JSONDecodeError"):
            MistralResumidor("llave", consumo=consumo, esperar=esperas.append).resumir("t")
        assert len(pedidas) == 1
        assert esperas == []
        assert self._cuenta(consumo)["fallos"] == 1

    def test_una_llave_rechazada_sigue_sin_repetirse(self, monkeypatch):
        from resolutions.adapters.mistral_resumen import MistralResumidor
        from resolutions.application.ports import ResumenNoDisponible

        rechazo = urllib.error.HTTPError("https://api.mistral.ai", 401, "Unauthorized", {}, None)
        pedidas = self._contestando(monkeypatch, rechazo)
        esperas: list[float] = []

        with pytest.raises(ResumenNoDisponible, match="rechazó la llave"):
            MistralResumidor("llave", esperar=esperas.append).resumir("t")
        assert len(pedidas) == 1
        assert esperas == []

    def test_detener_durante_la_espera_no_vuelve_a_pedir(self, monkeypatch):
        """«Detener» sale como ``Cancelled``: la rama de los cortes no se lo traga."""
        from resolutions.adapters.mistral_resumen import MistralResumidor
        from resolutions.application.control import Cancelled, FlagRunControl

        pedidas = self._contestando(
            monkeypatch, urllib.error.URLError(TimeoutError("timed out")), _RespuestaDelChat.con("Listo.")
        )
        estados = ["running"]

        def esperar(_segundos):
            estados[0] = "cancelled"  # el operador pulsó «Detener» mientras se esperaba

        resumidor = MistralResumidor(
            "llave", esperar=esperar, antes_de_pedir=FlagRunControl(lambda: estados[0]).check
        )
        with pytest.raises(Cancelled):
            resumidor.resumir("t")
        assert len(pedidas) == 1



class _Trozos:
    """Lo que `urlopen` devuelve en streaming: una línea tras otra; una excepción en la lista corta ahí."""

    def __init__(self, *lineas) -> None:
        self._lineas = lineas

    @classmethod
    def de(cls, *textos: str, final: str = "stop", uso: dict | None = None) -> "_Trozos":
        eventos = [
            "data: " + json.dumps({"choices": [{"index": 0, "delta": {"content": texto}, "finish_reason": None}]})
            for texto in textos
        ]
        cierre = {"choices": [{"index": 0, "delta": {"content": ""}, "finish_reason": final}]}
        cierre["usage"] = uso or {"prompt_tokens": 900, "completion_tokens": 40, "total_tokens": 940}
        eventos += ["data: " + json.dumps(cierre), "data: [DONE]"]
        lineas: list = []
        for evento in eventos:
            lineas += [(evento + "\n").encode(), b"\n"]
        return cls(*lineas)

    def __iter__(self):
        for linea in self._lineas:
            if isinstance(linea, BaseException):
                raise linea
            yield linea

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class TestElChatEnStreaming:
    """2026-12-09: el paleógrafo y el conciliador se cortaban a los 75 s aunque siguieran escribiendo.

    Con streaming el plazo es el silencio, no la respuesta entera: una lenta
    pero viva termina; una callada se corta como siempre.
    """

    @staticmethod
    def _resumidor(consumo=None, esperas=None, **config):
        from resolutions.adapters.mistral_resumen import (
            MistralResumenConfig,
            MistralResumidor,
        )

        return MistralResumidor(
            "llave",
            config=MistralResumenConfig(streaming=True, **config),
            consumo=consumo,
            esperar=(esperas.append if esperas is not None else (lambda _s: None)),
        )

    def test_la_respuesta_se_arma_de_los_trozos_y_se_cuenta(self, monkeypatch):
        pedidas = TestElChatRepiteLoQueSeCortoPorLaRed._contestando(
            monkeypatch, _Trozos.de("Por la cual ", "se nombra ", "a Pedro Ficticio.")
        )
        consumo = Consumo()

        texto = self._resumidor(consumo).resumir("t")

        assert texto == "Por la cual se nombra a Pedro Ficticio."
        assert json.loads(pedidas[0].data)["stream"] is True
        cuenta = consumo.as_dict()["proveedores"]["mistral-resumen"]
        # El uso llega en el último trozo y se cuenta igual que sin streaming.
        assert (cuenta["tokens_entrada"], cuenta["tokens_salida"], cuenta["fallos"]) == (900, 40, 0)

    def test_sin_streaming_no_se_pide(self, monkeypatch):
        from resolutions.adapters.mistral_resumen import MistralResumidor

        pedidas = TestElChatRepiteLoQueSeCortoPorLaRed._contestando(monkeypatch, _RespuestaDelChat.con("Listo."))
        assert MistralResumidor("llave").resumir("t") == "Listo."
        assert "stream" not in json.loads(pedidas[0].data)

    def test_el_plazo_del_socket_es_el_silencio(self, monkeypatch):
        """Se le pasa a `urlopen` el plazo de siempre: en streaming vale por cada trozo."""
        plazos: list = []

        def urlopen(peticion, timeout=None):
            plazos.append(timeout)
            return _Trozos.de("Listo.")

        monkeypatch.setattr("urllib.request.urlopen", urlopen)
        assert self._resumidor(timeout_seconds=75).resumir("t") == "Listo."
        assert plazos == [75]

    def test_un_silencio_a_media_respuesta_se_repite_una_vez(self, monkeypatch):
        cortada = _Trozos(*_Trozos.de("Por la cual ")._lineas[:2], TimeoutError("The read operation timed out"))
        pedidas = TestElChatRepiteLoQueSeCortoPorLaRed._contestando(monkeypatch, cortada, _Trozos.de("Entera."))
        esperas: list[float] = []

        assert self._resumidor(esperas=esperas).resumir("t") == "Entera."
        assert len(pedidas) == 2
        assert esperas == [2.0]

    def test_la_que_no_termina_nunca_se_corta_en_el_tope(self, monkeypatch):
        """Mientras escribe no se corta por silencio, pero tampoco para siempre."""
        from resolutions.adapters import mistral_resumen

        reloj = iter(range(0, 10_000, 100))
        monkeypatch.setattr(mistral_resumen.time, "monotonic", lambda: next(reloj))
        sin_fin = _Trozos.de(*["bla "] * 50)
        TestElChatRepiteLoQueSeCortoPorLaRed._contestando(monkeypatch, sin_fin)

        with pytest.raises(ResumenNoDisponible, match="TimeoutError|pasó de"):
            self._resumidor(tope_seconds=300).resumir("t")

    def test_cortada_por_el_tope_de_tokens_no_vale_en_preguntar(self, monkeypatch):
        TestElChatRepiteLoQueSeCortoPorLaRed._contestando(monkeypatch, _Trozos.de('{"a": ', final="length"))
        with pytest.raises(ResumenNoDisponible, match="tope de tokens"):
            self._resumidor().preguntar("t")

    def test_si_contesta_entero_en_vez_de_trozos_se_lee_igual(self, monkeypatch):
        cuerpo = json.dumps({"choices": [{"message": {"content": "Entera."}}]}).encode()
        TestElChatRepiteLoQueSeCortoPorLaRed._contestando(monkeypatch, _Trozos(cuerpo))
        assert self._resumidor().resumir("t") == "Entera."

    def test_el_lector_de_manuscritos_pide_en_streaming(self):
        from resolutions.adapters.lector_de_manuscritos import PLAZO_DE_UNA_CONSULTA
        from resolutions.api.worker.taller import Taller

        # Sólo lo que el método lee del taller: el consumo, los turnos y el control.
        taller = SimpleNamespace(consumo=None, turnos_de_ia=None, control=SimpleNamespace(check=lambda: None))
        lector = Taller.lector_de_manuscritos(taller, object(), "llave")
        for chat in (lector._paleografo, lector._conciliador):
            assert chat._config.streaming is True
            assert chat._config.timeout_seconds == PLAZO_DE_UNA_CONSULTA


class TestLaRepeticionTrasEnviarSeApaga:
    """El lector de manuscritos decide él si repetir lo que calló, con su disyuntor (2026-12-09)."""

    def test_sin_repeticion_un_silencio_es_un_solo_pedido(self, monkeypatch):
        from resolutions.adapters.mistral_resumen import (
            MistralResumenConfig,
            MistralResumidor,
        )

        pedidas = TestElChatRepiteLoQueSeCortoPorLaRed._contestando(
            monkeypatch, TimeoutError("timed out"), _RespuestaDelChat.con("Listo.")
        )
        chat = MistralResumidor("llave", config=MistralResumenConfig(repetir_tras_enviar=False), esperar=lambda _: None)
        with pytest.raises(ResumenNoDisponible) as error:
            chat.resumir("t")
        assert len(pedidas) == 1
        assert isinstance(error.value.__cause__, TimeoutError), "el lector necesita saber que fue silencio"

    def test_lo_que_no_se_mando_se_sigue_repitiendo(self, monkeypatch):
        """Un corte sin enviar es gratis: se repite igual."""
        from resolutions.adapters.mistral_resumen import (
            MistralResumenConfig,
            MistralResumidor,
        )

        pedidas = TestElChatRepiteLoQueSeCortoPorLaRed._contestando(
            monkeypatch, urllib.error.URLError(TimeoutError("timed out")), _RespuestaDelChat.con("Listo.")
        )
        chat = MistralResumidor("llave", config=MistralResumenConfig(repetir_tras_enviar=False), esperar=lambda _: None)
        assert chat.resumir("t") == "Listo." and len(pedidas) == 2
