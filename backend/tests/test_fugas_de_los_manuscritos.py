"""Las cinco fugas de precisión de los manuscritos, cerradas (el agente que aprende, fase 1, 2026-11-28).

1. Las dudas del nombre manuscrito llegan a la Revisión: el empate de las tres
   lecturas queda sin confirmar, no sólo en observaciones.
2. El juez del examen manuscrito mira del 0 al 40 % de la hoja y recibe las
   tres lecturas: la de arriba, la del texto y la ampliada.
3. El ordinal del preparatorio sale también del renglón de arriba ya pagado.
4. La fecha presente que no casa con el orden del libro se relee ampliada; se
   cambia sólo si la relectura lo confirma, y si no va a la Revisión.
5. Cada chat se anota en el consumo con su papel, y los tokens de chat tienen
   tope por trabajo: pasado el tope no se pregunta más y se avisa.

Los textos tienen la forma de lo que la IA transcribe de los libros de la caja
3362; los nombres son inventados. Ninguna prueba llama a un proveedor de pago:
la «IA» es un diccionario de imagen a texto.
"""

from __future__ import annotations

import json
import urllib.error
from datetime import date

import pytest

from resolutions.application.acta_consejo import (
    FECHA_FUERA_DEL_ORDEN,
    FRANJA_DEL_EXAMEN,
    GRADO,
    InventariarActa,
)
from resolutions.application.consumo import Consumo
from resolutions.application.ports import OcrResult, ResumenNoDisponible
from resolutions.domain.acta_grado import (
    casa_con_el_orden,
    dice_cual_preparatorio,
    fecha_fuera_del_orden,
    nombre_de_tres_lecturas,
    ordinal_del_renglon,
    voto_de_tres_lecturas,
)

#: Lo que trae la capa de un libro manuscrito: nada que leer.
BASURA = "•V- ) 'ñ (P i*!? ~ ,,"


def examen(arriba: str, del_alumno: str, cuando: str, *, cual: str = "segundo examen preparatorio", folio: int = 1) -> str:
    """Una hoja del libro de exámenes de 1926, como la transcribe la IA a página entera."""
    return (
        f"{arriba}\n\n{folio}\n\n{folio}/V\n\n"
        f"En la ciudad de Cartagena, {cuando}, se constituyó en la Sala de Conferencias del "
        "Hospital Santa Clara el Consejo Examinador designado por el Rectorado de la Facultad, con el fin "
        f"de practicar el {cual} de grado del alumno {del_alumno}.\n"
        "El Consejo, en sesión privada, acordó la calificación: Tres (3)."
    )


MARZO_20 = "a los veinte (20) días del mes de Marzo de mil novecientos veintiséis (1926)"
MARZO_22 = "a los veintidós (22) días del mes de Marzo de mil novecientos veintiséis (1926)"
MARZO_25 = "a los veinticinco (25) días del mes de Marzo de mil novecientos veintiséis (1926)"
MARZO_28 = "a los veintiocho (28) días del mes de Marzo de mil novecientos veintiséis (1926)"
#: El 21 de marzo que la IA leyó «agosto» a página entera.
AGOSTO_21 = "a los veintiún (21) días del mes de Agosto de mil novecientos veintiséis (1926)"
MARZO_21 = "En la ciudad de Cartagena, a los veintiún (21) días del mes de Marzo de mil novecientos veintiséis (1926)"

#: El libro: el nombre que se lee distinto en el renglón ampliado, el
#: preparatorio que sólo dice cuál en el renglón de arriba, y una fecha con el
#: mes mal leído entre actas de marzo.
LIBRO = [
    examen("Pedro Espiulla Torres\n(2º Preparatorio)", "Pedro Espiulla Torres", MARZO_20, folio=1),
    examen("Luis Carrasquilla Mora", "Luis Carasquilla Mora", MARZO_22, cual="examen preparatorio", folio=2),
    examen("Andrés Ripoll Vega\n(2º Preparatorio)", "Andrés Ripoll Vega", AGOSTO_21, folio=3),
    examen("Mario Benedetti Pardo\n(2º Preparatorio)", "Mario Benedetti Pardo", MARZO_25, folio=4),
    examen("Jorge Insignares Lora\n(2º Preparatorio)", "Jorge Insignares Lora", MARZO_28, folio=5),
    "Firmas del Consejo Examinador",
]

#: Lo que la IA lee en cada renglón ampliado: «P1@0-0.1» es la hoja 1, de 0 a
#: 0,1 de su alto (el renglón de arriba); «P3@0.05-0.25», los renglones de la fecha.
RENGLONES = {
    "P1@0-0.1": "Pedro Espinella Torres\n(2º Preparatorio)",
    "P2@0-0.1": "Luis Carrasquilla Mora\n(3er Preparatorio)",
    "P3@0.05-0.25": MARZO_21,
}


class Libro:
    """El PDF de mentira: cada página o franja rasterizada dice cuál es."""

    def __init__(self, paginas):
        self._paginas = paginas
        self.recortes: list[str] = []

    @property
    def page_count(self):
        return len(self._paginas)

    def text_of(self, numero):
        return BASURA

    def render(self, numero, band=None, dpi=200, formato=None):
        if band is None:
            return f"P{numero}".encode()
        recorte = f"P{numero}@{band.y0:g}-{band.y1:g}"
        self.recortes.append(recorte)
        return recorte.encode()

    def render_girada(self, numero, band, dpi):
        return f"P{numero}@{band.y0:g}-{band.y1:g}@girada".encode()

    def ink_of(self, numero, band):
        return (0.02, 0.0)


class IaDePago:
    """El OCR de pago de mentira: la página entera o el renglón que se le pide."""

    def __init__(self, paginas, renglones):
        self._paginas = paginas
        self._renglones = renglones
        self.leidas: list[str] = []

    def read(self, imagen):
        clave = imagen.decode()
        self.leidas.append(clave)
        if "@" not in clave:
            return OcrResult(text=self._paginas[int(clave[1:]) - 1])
        return OcrResult(text=self._renglones.get(clave, ""))


class Juez:
    """La IA que mira la franja del nombre: anota lo que ve y contesta lo que se le diga."""

    def __init__(self, respuesta=None):
        self.miradas: list[tuple[str, bytes]] = []
        self._respuesta = respuesta

    def resumir(self, texto, imagen=None):
        self.miradas.append((texto, imagen))
        return self._respuesta or texto.split("\n", 1)[0].removeprefix("- ")


def inventariar(juez=None, renglones=RENGLONES):
    libro = Libro(LIBRO)
    ia = IaDePago(LIBRO, renglones)
    outcome = InventariarActa(perfil=GRADO, relector_de_pago=ia, juez_del_nombre=juez).execute(
        libro, document_name="UPD3859999-EXAMENES PREPARATORIOS DE GRADO 1926.pdf", carpeta="UPD3859999"
    )
    examenes = {fila.pagina_inicial: fila for fila in outcome.filas if fila.tipo == "ACTA DE GRADO"}
    return outcome, examenes, libro, ia


# -- 1. las dudas del nombre manuscrito llegan a la Revisión ---------------------------


class TestLasDudasDelNombreVanALaRevision:
    def test_el_voto_dice_que_palabras_quedan_en_empate(self):
        voto = voto_de_tres_lecturas("PEDRO ESPIULLA TORRES", "PEDRO ESPIULLA TORRES", "PEDRO ESPINELLA TORRES")
        assert voto.nombre == "PEDRO ESPIULLA TORRES"
        assert voto.sin_confirmar == ("ESPIULLA",)
        assert voto.lecturas == ("PEDRO ESPIULLA TORRES", "PEDRO ESPIULLA TORRES", "PEDRO ESPINELLA TORRES")
        assert "ESPINELLA/ESPIULLA" in voto.duda
        # La lista de nombres conocidos desempata: no queda nada sin confirmar.
        conocida = voto_de_tres_lecturas(
            "PEDRO ESPIULLA TORRES", "PEDRO ESPIULLA TORRES", "PEDRO ESPINELLA TORRES", {"ESPINELLA"}
        )
        assert (conocida.nombre, conocida.sin_confirmar, conocida.duda) == ("PEDRO ESPINELLA TORRES", (), None)
        # El par de siempre sigue igual.
        assert nombre_de_tres_lecturas("PEDRO ESPIULLA TORRES", "PEDRO ESPIULLA TORRES", "PEDRO ESPINELLA TORRES") == (
            voto.nombre, voto.duda,
        )

    def test_el_empate_del_examen_va_a_la_revision_con_sus_tres_lecturas(self):
        outcome, examenes, _libro, _ia = inventariar()
        espiulla = examenes[1]
        assert espiulla.nombre == "PEDRO ESPIULLA TORRES"
        # Antes «confirmado»: el empate quedaba en observaciones y nadie lo miraba.
        assert espiulla.revision_del_nombre["estado"] == "duda"
        assert "PEDRO ESPINELLA TORRES" in espiulla.revision_del_nombre["lecturas"]
        assert "nombre por confirmar en el papel" in espiulla.observaciones
        assert outcome.nombres_revisados[1].estado == "a revisión"
        # El que las tres lecturas confirman no va.
        assert examenes[4].revision_del_nombre["estado"] == "confirmado"


# -- 2. el juez del examen mira del 0 al 40 % con las tres lecturas --------------------


class TestElJuezDelExamen:
    def test_mira_la_franja_de_arriba_con_las_tres_lecturas(self):
        juez = Juez(respuesta="PEDRO ESPINELLA TORRES")
        _outcome, examenes, _libro, _ia = inventariar(juez=juez)
        texto, imagen = next((texto, imagen) for texto, imagen in juez.miradas if "ESPIULLA" in texto)
        # Del 0 al 40 %: el nombre de arriba y «del alumno …»; antes, del 20 al 70 %.
        assert imagen == f"P1@{FRANJA_DEL_EXAMEN.y0:g}-{FRANJA_DEL_EXAMEN.y1:g}".encode() == b"P1@0-0.4"
        # Las tres lecturas, también la ampliada, que antes no veía.
        assert "PEDRO ESPIULLA TORRES" in texto and "PEDRO ESPINELLA TORRES" in texto
        # Elegir entre las lecturas mirando el papel decide el nombre.
        assert examenes[1].nombre == "PEDRO ESPINELLA TORRES"
        assert examenes[1].revision_del_nombre["estado"] == "corregido"

    def test_el_acta_a_maquina_sigue_con_la_franja_del_graduado(self):
        from resolutions.application.acta_consejo import FRANJA_DEL_GRADUADO

        assert (FRANJA_DEL_GRADUADO.y0, FRANJA_DEL_GRADUADO.y1) == (0.2, 0.7)


# -- 3. el ordinal del preparatorio, del renglón de arriba ya pagado -------------------


class TestElOrdinalDelRenglonDeArriba:
    def test_el_renglon_dice_cual_preparatorio(self):
        assert ordinal_del_renglon("Luis Carrasquilla Mora\n(3er Preparatorio)") == "TERCER EXAMEN PREPARATORIO DE GRADO"
        assert ordinal_del_renglon("Jesús Me Barrios S.\n(5º Preparatorio)") == "QUINTO EXAMEN PREPARATORIO DE GRADO"
        assert ordinal_del_renglon("Luis Carrasquilla Mora") is None
        assert ordinal_del_renglon(None) is None
        assert dice_cual_preparatorio("TERCER EXAMEN PREPARATORIO DE GRADO")
        assert not dice_cual_preparatorio("EXAMEN PREPARATORIO DE GRADO")
        assert not dice_cual_preparatorio("DOCTOR EN MEDICINA Y CIRUGIA")
        assert not dice_cual_preparatorio(None)

    def test_el_preparatorio_sin_ordinal_lo_toma_del_renglon_ya_pagado(self):
        _outcome, examenes, _libro, ia = inventariar()
        carrasquilla = examenes[2]
        assert carrasquilla.titulo == "TERCER EXAMEN PREPARATORIO DE GRADO"
        assert "el renglón de arriba, leído ampliado, dice «TERCER EXAMEN PREPARATORIO DE GRADO»" in carrasquilla.observaciones
        # No se pagó nada más: el renglón es el que se leyó para el nombre.
        assert ia.leidas.count("P2@0-0.1") == 1

    def test_sin_el_renglon_queda_por_leer(self):
        sin_ordinal = {**RENGLONES, "P2@0-0.1": "Luis Carrasquilla Mora"}
        _outcome, examenes, _libro, _ia = inventariar(renglones=sin_ordinal)
        assert not examenes[2].titulo
        # El que ya dice cuál no se toca.
        assert examenes[1].titulo == "SEGUNDO EXAMEN PREPARATORIO DE GRADO"


# -- 4. la fecha que no casa con el orden del libro ------------------------------------


class TestLaFechaFueraDelOrden:
    def test_que_es_no_casar_con_el_orden(self):
        anterior, siguiente = date(1926, 3, 20), date(1926, 3, 25)
        assert fecha_fuera_del_orden(date(1926, 8, 21), anterior, siguiente)
        assert fecha_fuera_del_orden(date(1926, 3, 2), anterior, siguiente)
        # El libro va casi en orden: unos días antes o después, no.
        assert not fecha_fuera_del_orden(date(1926, 3, 18), anterior, siguiente)
        assert not fecha_fuera_del_orden(date(1926, 3, 27), anterior, siguiente)
        # Sin las dos vecinas, o con ellas fuera de orden entre sí, no se dice nada.
        assert not fecha_fuera_del_orden(date(1926, 8, 21), None, siguiente)
        assert not fecha_fuera_del_orden(date(1926, 8, 21), siguiente, anterior)
        assert casa_con_el_orden(date(1926, 3, 21), anterior, siguiente)

    def test_la_relectura_que_casa_corrige_la_fecha(self):
        _outcome, examenes, libro, _ia = inventariar()
        ripoll = examenes[3]
        assert ripoll.fecha == "21-03-1926"
        assert "a página entera se leyó 21-08-1926" in ripoll.observaciones
        assert FECHA_FUERA_DEL_ORDEN not in ripoll.observaciones
        # Sólo se releyó la que no casaba: una página pagada.
        assert [recorte for recorte in libro.recortes if recorte.endswith("@0.05-0.25")] == ["P3@0.05-0.25"]
        # Las que casan, como se leyeron.
        assert [examenes[pagina].fecha for pagina in (1, 2, 4, 5)] == [
            "20-03-1926", "22-03-1926", "25-03-1926", "28-03-1926",
        ]

    def test_si_la_relectura_no_la_confirma_se_deja_y_va_a_la_revision(self):
        for releida, dice in (
            ("", "no la leyó"),
            ("En la ciudad de Cartagena, " + AGOSTO_21, "leyó la misma"),
            ("En la ciudad de Cartagena, a los veintiún (21) días del mes de Junio de mil novecientos veintiséis (1926)",
             "leyó 21-06-1926, que tampoco casa"),
        ):
            _outcome, examenes, _libro, _ia = inventariar(renglones={**RENGLONES, "P3@0.05-0.25": releida})
            ripoll = examenes[3]
            assert ripoll.fecha == "21-08-1926", releida
            assert FECHA_FUERA_DEL_ORDEN in ripoll.observaciones
            assert dice in ripoll.observaciones
            assert "revísela en el papel" in ripoll.observaciones


# -- 5. el consumo por papel y el tope de tokens de chat --------------------------------


class _RespuestaDelChat:
    def __init__(self, texto: str, entrada: int = 120, salida: int = 8):
        self._cuerpo = json.dumps(
            {"choices": [{"message": {"content": texto}}], "usage": {"prompt_tokens": entrada, "completion_tokens": salida}}
        ).encode()

    def read(self):
        return self._cuerpo

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


@pytest.fixture
def chat(monkeypatch):
    """El chat de Mistral de mentira: cuenta las peticiones que de verdad salen."""
    pedidas: list[object] = []

    def urlopen(peticion, timeout=None):
        pedidas.append(peticion)
        return _RespuestaDelChat("PEDRO ESPINELLA TORRES")

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    return pedidas


class TestElConsumoPorPapel:
    def test_cada_chat_se_anota_con_su_papel(self, chat):
        from resolutions.adapters.mistral_resumen import PROVEEDOR, MistralResumidor

        consumo = Consumo()
        MistralResumidor("llave", consumo=consumo, proveedor="mistral-juez-del-nombre").resumir("lecturas")
        MistralResumidor("llave", consumo=consumo).resumir("texto del acta")
        proveedores = consumo.as_dict()["proveedores"]
        assert proveedores["mistral-juez-del-nombre"]["tokens_entrada"] == 120
        assert proveedores[PROVEEDOR]["peticiones"] == 1 and PROVEEDOR == "mistral-resumen"

    def test_un_rechazo_y_un_fallo_tambien_van_a_su_papel(self, monkeypatch):
        from resolutions.adapters.mistral_resumen import MistralResumidor

        def urlopen(peticion, timeout=None):
            raise urllib.error.HTTPError(peticion.full_url, 503, "caido", {}, None)

        monkeypatch.setattr("urllib.request.urlopen", urlopen)
        consumo = Consumo()
        resumidor = MistralResumidor(
            "llave", consumo=consumo, esperar=lambda _s: None, proveedor="mistral-acta-de-grado"
        )
        with pytest.raises(ResumenNoDisponible):
            resumidor.resumir("texto")
        cuenta = consumo.as_dict()["proveedores"]["mistral-acta-de-grado"]
        assert (cuenta["rechazos"], cuenta["fallos"]) == (3, 1)

    def test_el_taller_monta_cada_chat_con_su_nombre(self, tmp_path):
        from resolutions.api.settings import Settings
        from resolutions.api.worker.taller import Taller

        settings = Settings.from_env().as_worker_payload()
        settings.update({"output_dir": str(tmp_path), "mistral_api_key": "llave-de-prueba"})
        taller = Taller.desde(
            {"job_id": "t", "source": str(tmp_path / "libro.pdf"), "settings": settings, "lectura": "mistral"}
        )
        papeles = {
            "resumidor": "mistral-resumen",
            "nombrador": "mistral-nombrador",
            "lector_del_estudiante": "mistral-lector-del-estudiante",
            "corrector_de_nombres": "mistral-corrector-de-nombres",
            "juez_del_nombre": "mistral-juez-del-nombre",
            "transcriptor_de_sellos": "mistral-transcriptor-de-sellos",
            "buscador_de_re": "mistral-buscador-de-re",
            "juez_de_candidatos_del_re": "mistral-juez-del-re",
            "juez_de_anexos": "mistral-juez-de-anexos",
            "lector_de_fechas_a_la_vista": "mistral-fechas-a-la-vista",
            "lector_del_acta_de_grado": "mistral-acta-de-grado",
            "lector_de_actas_colectivas": "mistral-acta-colectiva",
            "verificador_de_fichas": "mistral-verificador-de-fichas",
        }
        for metodo, proveedor in papeles.items():
            assert getattr(taller, metodo)()._proveedor == proveedor, metodo
        assert len(set(papeles.values())) == len(papeles)
        # Y los dos chats del lector de manuscritos (2026-11-30), cada uno con el suyo.
        lector = taller.lector_de_pago_de_manuscritos()
        suyos = {lector._paleografo._proveedor, lector._conciliador._proveedor}
        assert suyos == {"mistral-paleografo", "mistral-conciliador"}
        assert not suyos & set(papeles.values())


class TestElTopeDeTokensDeChat:
    def test_pasado_el_tope_no_se_pregunta_mas_y_se_cuenta(self, chat):
        from resolutions.adapters.mistral_resumen import MistralResumidor

        consumo = Consumo(tope_de_tokens_de_chat=100)
        juez = MistralResumidor("llave", consumo=consumo, proveedor="mistral-juez-del-nombre")
        assert juez.resumir("primera") == "PEDRO ESPINELLA TORRES"
        assert consumo.tope_de_tokens_alcanzado  # 128 tokens de 100
        with pytest.raises(ResumenNoDisponible, match="tope de 100 tokens de chat"):
            juez.resumir("segunda")
        # Otro papel del mismo trabajo, tampoco: el tope es del trabajo.
        with pytest.raises(ResumenNoDisponible):
            MistralResumidor("llave", consumo=consumo, proveedor="mistral-acta-de-grado").resumir("tercera")
        assert len(chat) == 1
        cuentas = consumo.as_dict()
        assert (cuentas["tope_de_tokens_de_chat"], cuentas["chats_sin_pedir"]) == (100, 2)
        assert "2 pregunta(s) a la IA no se hicieron" in consumo.aviso_del_tope_de_chat()

    def test_sin_tope_ni_aviso_es_lo_de_siempre(self, chat):
        from resolutions.adapters.mistral_resumen import MistralResumidor

        consumo = Consumo()
        for _ in range(3):
            MistralResumidor("llave", consumo=consumo).resumir("t")
        assert len(chat) == 3
        assert not consumo.tope_de_tokens_alcanzado
        assert consumo.aviso_del_tope_de_chat() is None
        assert consumo.as_dict()["chats_sin_pedir"] == 0

    def test_lo_guardado_en_la_cache_se_da_aunque_se_haya_pasado_el_tope(self, chat, monkeypatch):
        from resolutions.adapters import cache_de_lecturas
        from resolutions.adapters.mistral_resumen import MistralResumidor

        monkeypatch.setattr(cache_de_lecturas, "leer", lambda llave: "LO YA PAGADO")
        consumo = Consumo(tope_de_tokens_de_chat=0)
        assert MistralResumidor("llave", consumo=consumo).resumir("t") == "LO YA PAGADO"
        assert consumo.chats_sin_pedir == 0 and not chat

    def test_el_tope_se_configura_como_el_de_paginas(self, monkeypatch, tmp_path):
        from resolutions.api.settings import Settings
        from resolutions.api.worker.taller import Taller

        monkeypatch.setenv("RESOLUTIONS_TOPE_TOKENS_DE_CHAT", "5000")
        settings = Settings.from_env()
        assert settings.tope_tokens_de_chat == 5000
        payload = settings.as_worker_payload()
        assert payload["tope_tokens_de_chat"] == 5000
        payload["output_dir"] = str(tmp_path)
        taller = Taller.desde({"job_id": "t", "source": str(tmp_path / "l.pdf"), "settings": payload})
        assert taller.consumo.tope_de_tokens_de_chat == 5000
        # Ilegible es sin tope, no cero.
        monkeypatch.setenv("RESOLUTIONS_TOPE_TOKENS_DE_CHAT", "mucho")
        assert Settings.from_env().tope_tokens_de_chat is None

    def test_el_informe_del_trabajo_lo_avisa(self, monkeypatch, tmp_path):
        from resolutions.api import worker

        def despachar(payload):
            consumo = payload["consumo"]
            consumo.peticion("mistral-juez-del-nombre", tokens_entrada=900, tokens_salida=200)
            assert consumo.sin_cupo_de_chat("mistral-juez-del-nombre")
            return {}

        monkeypatch.setattr(worker, "_despachar", despachar)
        report = worker._process_document_job(
            {"job_id": "t", "settings": {"tope_tokens_de_chat": 1000}, "source": str(tmp_path / "l.pdf")}
        )
        assert report["consumo"]["chats_sin_pedir"] == 1
        assert any("tope de 1000 tokens de chat" in aviso for aviso in report["notices"])
