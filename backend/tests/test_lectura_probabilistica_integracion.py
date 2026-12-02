"""La lectura probabilística dentro del bot: el motor, la certeza del acta y la habilidad en sombra (2026-12-02).

Todos los nombres son inventados.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date

from resolutions.api.worker.taller import MODELO_DE_PALABRA, _modelo_de_palabra
from resolutions.application.acta_consejo import (
    GRADO,
    InventariarActa,
    nombre_de_la_sesion,
)
from resolutions.application.certeza import certeza_del_acta
from resolutions.application.motor_de_lectura import MotorDeLectura
from resolutions.application.ports import OcrResult
from resolutions.domain.consenso_de_lectores import FAMILIA_OCR, FAMILIA_VISION, Lectura
from resolutions.domain.indice_probabilistico import PesosDelIndice
from resolutions.domain.modelos_base import RegresionLogistica


def _pesos() -> PesosDelIndice:
    datos = _modelo_de_palabra(None)
    return PesosDelIndice(modelo=RegresionLogistica.de_dict(datos["modelo"]))


def _resultado(ocr: str, vision: str) -> OcrResult:
    return OcrResult(
        text=ocr,
        lecturas=(Lectura("mistral-ocr", FAMILIA_OCR, ocr), Lectura("paleografo", FAMILIA_VISION, vision)),
    )


class HtrFalso:
    """El HTR de mentira: lee lo que se le dice y su imagen apoya la forma que se le diga."""

    def __init__(self, texto: str, apoya: str | None = None, falla: bool = False) -> None:
        self._texto, self._apoya, self._falla = texto, apoya, falla
        self.preguntas: list[list[str]] = []

    @property
    def disponible(self) -> bool:
        return True

    def leer_hoja(self, imagen: bytes):
        if self._falla:
            return None
        return self

    @property
    def texto(self) -> str:
        return self._texto

    @property
    def renglones(self) -> tuple[str, ...]:
        return tuple(self._texto.split("\n"))

    def posteriores(self, renglon: int, variantes):
        self.preguntas.append(list(variantes))
        return [0.9 if self._apoya and self._apoya in v else 0.1 for v in variantes]


class TestElModeloQueVieneConElBot:
    def test_el_modelo_de_palabra_esta_y_se_carga(self):
        assert MODELO_DE_PALABRA.is_file()
        datos = _modelo_de_palabra(None)
        assert datos["modelo"]["pesos"]["unanime"] > 1
        # Lo que dicen dos familias a la vez vale mucho más que lo que dice una.
        pesos = _pesos()
        juntas = pesos.probabilidad({"familia:ocr-documentos:nombre": 1, "familia:vision-chat:nombre": 1, "unanime": 1})
        sola = pesos.probabilidad({"familia:ocr-documentos:nombre": 1})
        assert juntas > 0.95 > sola

    def test_el_adoptado_manda_sobre_el_que_viene(self, tmp_path):
        (tmp_path / "modelo_de_palabra.json").write_text('{"modelo": {"pesos": {"x": 1}, "sesgo": 0}}', encoding="utf-8")
        assert _modelo_de_palabra(tmp_path)["modelo"]["pesos"] == {"x": 1}


class TestElMotor:
    def test_junta_las_familias_en_el_indice(self):
        leida = MotorDeLectura(pesos=_pesos()).leer(b"hoja", _resultado("del alumno Teodoro Quintana", "del alumno Teodoro Quintano"))
        sitio = leida.indice.posiciones[3]
        assert {h.forma for h in sitio.hipotesis} == {"Quintana", "Quintano"}
        assert leida.indice.posiciones[2].probabilidad > 0.95  # «Teodoro»: lo dicen las dos
        assert sitio.probabilidad < 0.8  # discrepan: a revisar

    def test_la_conciliada_no_vota(self):
        resultado = OcrResult(
            text="x",
            lecturas=(Lectura("mistral-ocr", FAMILIA_OCR, "Teodoro"), Lectura("conciliador", "", "Teodora")),
        )
        leida = MotorDeLectura().leer(b"hoja", resultado)
        assert [lectura.lector for lectura in leida.lecturas] == ["mistral-ocr"]

    def test_el_htr_vota_y_la_imagen_arbitra_solo_donde_discrepan(self):
        htr = HtrFalso("del alumno Teodoro Quintana", apoya="Quintana")
        # Con los pesos de partida, que sí conocen al HTR y al CTC: el modelo que
        # viene con el bot se entrenó sin ellos, que aún no entran (fase 0).
        leida = MotorDeLectura(htr=htr).leer(
            b"hoja", _resultado("del alumno Teodoro Quintana", "del alumno Teodoro Quintano")
        )
        assert len(htr.preguntas) == 1  # sólo el sitio en disputa
        assert leida.ctc[3]["QUINTANA"] > leida.ctc[3]["QUINTANO"]
        assert leida.indice.posiciones[3].mejor.forma == "Quintana"

    def test_un_htr_que_falla_no_tumba_la_hoja(self):
        leida = MotorDeLectura(htr=HtrFalso("", falla=True)).leer(b"hoja", _resultado("Teodoro", "Teodoro"))
        assert leida.htr is None and leida.indice.posiciones


class TestLaCertezaDelActa:
    def _contexto(self, ocr: str, vision: str):
        motor = MotorDeLectura(pesos=_pesos())
        leida = motor.leer(b"hoja", _resultado(ocr, vision))
        return {1: leida.indice}, {1: leida.lecturas}

    def test_lo_que_dicen_las_dos_familias_queda_confirmado(self):
        texto = "Acta No 12\nEn Cartagena a 20 de marzo de 1926 se practicó el examen del alumno Teodoro Quintana"
        indices, lecturas = self._contexto(texto, texto)
        decisiones = certeza_del_acta(
            nombre="TEODORO QUINTANA", fecha=date(1926, 3, 20), numero="12", examen=None,
            paginas=[1], indices=indices, lecturas=lecturas,
        )  # fmt: skip
        assert decisiones["nombre"].estado.value == "confirmado"
        assert set(decisiones["nombre"].fuentes) == {FAMILIA_OCR, FAMILIA_VISION}
        assert "Teodoro Quintana" in decisiones["nombre"].cita
        assert decisiones["fecha"].fuentes == (FAMILIA_OCR, FAMILIA_VISION)
        assert decisiones["numero"].fuentes == (FAMILIA_OCR, FAMILIA_VISION)

    def test_lo_que_discrepa_no_se_confirma(self):
        indices, lecturas = self._contexto(
            "examen del alumno Teodoro Quintana", "examen del alumno Teodoro Quintano"
        )
        decision = certeza_del_acta(
            nombre="TEODORO QUINTANA", fecha=None, numero=None, examen=None, paginas=[1], indices=indices, lecturas=lecturas
        )["nombre"]
        assert decision.estado.value != "confirmado"
        assert decision.fuentes == (FAMILIA_OCR,)

    def test_un_valor_que_ninguna_familia_lee_va_a_la_revision(self):
        indices, lecturas = self._contexto("examen del alumno Teodoro Quintana", "examen del alumno Teodoro Quintana")
        decision = certeza_del_acta(
            nombre="ANSELMO BERROCAL", fecha=None, numero=None, examen=None, paginas=[1], indices=indices, lecturas=lecturas
        )["nombre"]
        assert decision.estado.value == "revision"
        assert "ninguna familia" in decision.motivo

    def test_la_fecha_fuera_del_orden_del_libro_no_se_confirma(self):
        texto = "En Cartagena a 20 de marzo de 1926 se practicó el examen"
        indices, lecturas = self._contexto(texto, texto)
        decision = certeza_del_acta(
            nombre=None, fecha=date(1926, 3, 20), numero=None, examen=None, paginas=[1], indices=indices,
            lecturas=lecturas, fecha_casa_con_el_libro=False,
        )["fecha"]  # fmt: skip
        assert decision.estado.value != "confirmado"


# -- la habilidad entera, en sombra ---------------------------------------------------------------------

MEMBRETE = "República de Colombia - Departamento de Bolívar, Universidad de Cartagena, Facultad de\nOdontología. -\n"


def _examen(cabeza: str, alumno: str) -> str:
    return (
        f"{cabeza}\n{MEMBRETE}"
        "En la ciudad de Cartagena a los veinte días del mes de Mayo de mil novecientos cincuenta y tres (1953) se constituyó en el\n"
        "Paraninfo de la Universidad de Cartagena el Consejo Examinador integrado por los Profesores\n"
        f"con el fin de practicar el examen final de Grado del alumno {alumno} Este Consejo\n"
        "Examinador se constituyó en la siguiente forma: Dr. José D. Ordóñez, Decano de la Facultad.\n"
        "Por ministerio de la Ley le confirió el título de Doctor -"
    )


VUELTO = "8\nEl Decano de la Facultad.\nEl Presidente de Tesis.\nLos Examinadores.\nEl Secretario de la Facultad.\n"


class _Libro:
    def __init__(self, paginas: int) -> None:
        self.paginas = paginas

    @property
    def page_count(self) -> int:
        return self.paginas

    def text_of(self, numero: int) -> str:
        return "~~ ^^ ~~"

    def render(self, numero, band=None, dpi=200, formato=None, girar=False) -> bytes:
        return f"P{numero}".encode() if band is None else f"P{numero}@".encode()

    def ink_of(self, numero, band):
        return (0.02, 0.0)


class _IaConFamilias:
    """La IA de pago: el OCR y el paleógrafo leen cada hoja; donde se diga, discrepan."""

    def __init__(self, textos: dict[int, str], del_paleografo: dict[int, str]) -> None:
        self.textos, self.del_paleografo = textos, del_paleografo

    def read(self, imagen: bytes) -> OcrResult:
        clave = imagen.decode()
        if "@" in clave:
            return OcrResult(text="")
        numero = int(clave[1:])
        ocr = self.textos.get(numero, "")
        vision = self.del_paleografo.get(numero, ocr)
        return _resultado(ocr, vision)


class TestLaHabilidadEnSombra:
    TEXTOS = {
        1: _examen("1\n\n1\n\nActa No 1.", "Honor Teodoro Quintana Berrío."),
        2: VUELTO,
        3: _examen("3\n\n2/V\n\nActa No 2.", "Señor Anselmo Berrocal Pájaro."),
        4: VUELTO,
    }
    # El paleógrafo lee otro apellido en la segunda acta.
    PALEOGRAFO = {3: _examen("3\n\n2/V\n\nActa No 2.", "Señor Anselmo Berrocal Pajarito.")}

    def _inventariar(self, con_motor: bool):
        return InventariarActa(
            perfil=GRADO,
            relector_de_pago=_IaConFamilias(self.TEXTOS, self.PALEOGRAFO),
            motor_de_lectura=MotorDeLectura(pesos=_pesos()) if con_motor else None,
            modo_certeza="sombra" if con_motor else "apagada",
        ).execute(_Libro(4), document_name="LIBRO 1953.pdf")

    def test_en_sombra_no_cambia_nada_de_lo_que_se_entrega(self):
        sin, con = self._inventariar(False), self._inventariar(True)
        quitar = lambda fila: {k: v for k, v in asdict(fila).items() if k != "certeza"}  # noqa: E731
        assert [quitar(f) for f in sin.filas] == [quitar(f) for f in con.filas]
        assert [nombre_de_la_sesion(f) for f in sin.filas] == [nombre_de_la_sesion(f) for f in con.filas]
        assert all(f.certeza is None for f in sin.filas)

    def test_el_informe_lleva_los_parametros_de_cada_hoja(self):
        informe = InventariarActa(
            perfil=GRADO,
            relector_de_pago=_IaConFamilias(self.TEXTOS, self.PALEOGRAFO),
            motor_de_lectura=MotorDeLectura(pesos=_pesos()),
            modo_certeza="sombra",
        ).execute(_Libro(4), document_name="LIBRO 1953.pdf").as_dict()
        primera = informe["parametros_de_las_hojas"]["1"]
        assert any(p["parametro"] == "nombre" and "Teodoro Quintana" in p["valor"] for p in primera)
        assert all({"probabilidad", "cita", "familias"} <= set(p) for p in primera)

    def test_cada_dato_lleva_su_porcentaje(self):
        primera, segunda = self._inventariar(True).filas
        assert primera.certeza["modo"] == "sombra"
        nombre = primera.certeza["campos"]["nombre"]
        assert nombre["estado"] == "confirmado" and nombre["probabilidad"] > 0.9
        # El apellido que el OCR y el paleógrafo leen distinto no se confirma.
        dudoso = segunda.certeza["campos"]["nombre"]
        assert dudoso["estado"] != "confirmado"
        assert dudoso["probabilidad"] < nombre["probabilidad"]


class TestLaRevisionEnsenaLaSeguridad:
    def test_el_nombre_por_revisar_lleva_su_porcentaje_y_sus_alternativas(self):
        from resolutions.api.routers.datos import datos_por_revisar

        fila = {
            "archivo": "LIBRO 1953.pdf", "acta": "ACTA DE GRADO No. 2", "fecha": "20-05-1953",
            "folio_inicial": 2, "folio_final": 2, "folios": 1, "resumen": "", "pagina_inicial": 3, "pagina_final": 4,
            "nombre": "ANSELMO BERROCAL PAJARO", "tipo": "ACTA DE GRADO",
            "revision_del_nombre": {"estado": "duda", "leido": "ANSELMO BERROCAL PAJARO", "lecturas": []},
            "certeza": {"modo": "sombra", "campos": {"nombre": {
                "valor": "ANSELMO BERROCAL PAJARO", "probabilidad": 0.41, "estado": "revision",
                "alternativas": [{"valor": "ANSELMO BERROCAL PAJARITO", "probabilidad": 0.37}],
            }}},
        }  # fmt: skip
        (dato,) = [d for d in datos_por_revisar({"inventario_actas": [fila]}) if d["campo"] == "nombre"]
        assert dato["seguridad"] == 0.41
        assert dato["alternativas"] == [{"valor": "ANSELMO BERROCAL PAJARITO", "probabilidad": 0.37}]

    def test_un_informe_de_antes_no_trae_seguridad(self):
        from resolutions.api.routers.datos import _seguridad

        assert _seguridad({"nombre": "X"}, "nombre") == {}


# -- las resoluciones manuscritas -------------------------------------------------------------------------


class _Fuente:
    clave_de_lo_leido = "LIBRO DE RESOLUCIONES.pdf"
    nombre = "LIBRO DE RESOLUCIONES.pdf"
    page_count = 3


RESOLUCION = (
    "Resolución Número 12\nEl Consejo Directivo de la Facultad de Medicina\nResuelve: Nómbrase al Dr. Anselmo Berrocal\n"
    "Dada en Cartagena, a los veinte (20) días del mes de marzo de mil novecientos cuarenta (1940)."
)


class TestLasResoluciones:
    def _legajo(self):
        from resolutions.domain.grouping import GroupingResult, PageGroup
        from resolutions.domain.resolution_code import ResolutionCode

        return GroupingResult(
            groups=[PageGroup(code=ResolutionCode(value="012", raw="12"), page_numbers=[1, 2], fecha="1940-03-20")]
        )

    def _caso(self, motor):
        from resolutions.application.process_document import ProcessDocument

        caso = object.__new__(ProcessDocument)
        caso._motor_de_lectura, caso._modo_certeza, caso._parametros = motor, "sombra", {}
        return caso

    def test_lo_leido_guarda_y_olvida_lo_de_cada_familia(self):
        from resolutions.application import lo_leido

        lo_leido.recordar_lecturas(_Fuente, 1, _resultado("a", "b").lecturas)
        assert [lectura.familia for lectura in lo_leido.lecturas(_Fuente, 1)] == [FAMILIA_OCR, FAMILIA_VISION]
        lo_leido.olvidar(_Fuente)
        assert lo_leido.lecturas(_Fuente, 1) == ()

    def test_cada_resolucion_lleva_la_certeza_de_su_numero_y_su_fecha(self):
        from resolutions.application import lo_leido

        lo_leido.recordar_lecturas(_Fuente, 1, _resultado(RESOLUCION, RESOLUCION).lecturas)
        try:
            caso = self._caso(MotorDeLectura(pesos=_pesos()))
            (grupo,) = caso._certeza_del_legajo(self._legajo(), _Fuente).groups
        finally:
            lo_leido.olvidar(_Fuente)
        campos = grupo.certeza["campos"]
        assert campos["numero"]["fuentes"] == [FAMILIA_OCR, FAMILIA_VISION]
        assert campos["fecha"]["valor"] == "20-03-1940" and "(20)" in campos["fecha"]["cita"]
        assert any(p["parametro"] == "nombre" and p["valor"] == "Anselmo Berrocal" for p in caso._parametros[1])

    def test_sin_motor_el_legajo_queda_igual(self):
        legajo = self._legajo()
        assert self._caso(None)._certeza_del_legajo(legajo, _Fuente) is legajo
