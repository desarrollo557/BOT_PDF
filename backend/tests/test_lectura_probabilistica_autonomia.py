"""El bot se entrena con lo que decide, con frenos: ejemplos, modelos nuevos, autonomía por dato y muestra de control (2026-12-02).

Todos los nombres son inventados.
"""

from __future__ import annotations

from types import SimpleNamespace

from resolutions.adapters.muestras_para_aprender import MuestrasParaAprender
from resolutions.api.routers.datos import _aprender_de_la_revision, datos_por_revisar
from resolutions.application import aprendizaje_automatico as A
from resolutions.application import modelos_en_uso
from resolutions.application.certeza import (
    PARTE_DE_CONTROL,
    ejemplo_de_certeza,
    ejemplos_de_palabra,
    es_de_control,
    modo_del_campo,
    muestras_seguras,
)
from resolutions.application.modelos_en_uso import ModeloActivo
from resolutions.domain.certeza_de_campos import (
    CalibracionDeCampos,
    Campo,
    DecisionDeCampo,
    Estado,
)
from resolutions.domain.modelos_base import Ejemplo

RASGOS_JUNTAS = {"familia:ocr-documentos:nombre": 1.0, "familia:vision-chat:nombre": 1.0, "unanime": 1.0}
RASGOS_SOLA = {"familia:ocr-documentos:nombre": 1.0}

DECISION = {
    "valor": "TEODORO QUINTANA",
    "probabilidad": 0.97,
    "estado": "confirmado",
    "palabras": [
        [{"forma": "Teodoro", "rasgos": RASGOS_JUNTAS}],
        [{"forma": "Quintana", "rasgos": RASGOS_SOLA}, {"forma": "Quintano", "rasgos": RASGOS_SOLA}],
    ],
}


class TestLosEjemplos:
    def test_cada_forma_es_buena_o_mala_segun_el_valor_bueno(self):
        ejemplos = ejemplos_de_palabra(DECISION, "Teodoro Quintano", oro=True, peso=1.0, libro="UPD1", sitio="t:1")
        por_forma = {(e["sitio"], tuple(e["rasgos"])): e["etiqueta"] for e in ejemplos}
        assert len(ejemplos) == 3
        assert sum(e["etiqueta"] for e in ejemplos) == 2  # «Teodoro» y «Quintano»
        assert all(e["oro"] == 1 for e in ejemplos) and por_forma

    def test_un_sitio_que_no_dice_el_valor_no_ensena(self):
        assert ejemplos_de_palabra(DECISION, "Anselmo Berrocal", oro=True, peso=1.0, libro=None) == []

    def test_lo_que_el_bot_dijo_contra_lo_que_era(self):
        bien = ejemplo_de_certeza("nombre", DECISION, "Quintana Teodoro", libro="UPD1", fecha="2026-12-02")
        mal = ejemplo_de_certeza("nombre", DECISION, "Teodoro Quintano", libro="UPD1", fecha="2026-12-02")
        assert bien["acierto"] == 1 and mal["acierto"] == 0
        assert bien["probabilidad"] == 0.97
        assert ejemplo_de_certeza("re", DECISION, "x", libro=None, fecha="") is None

    def test_solo_lo_muy_seguro_vale_como_ejemplo_debil(self):
        def decision(p, estado):
            return DecisionDeCampo(
                Campo.NOMBRE, "TEODORO QUINTANA", p, p, estado, ("ocr",), (), "", None, "",
                palabras=((("Teodoro", RASGOS_JUNTAS),), (("Quintana", RASGOS_JUNTAS),)),
            )  # fmt: skip

        seguras = muestras_seguras({"nombre": decision(0.995, Estado.CONFIRMADO)}, libro="UPD1", fecha="", sitio="s")
        assert seguras and all(e["oro"] == 0 and e["peso"] < 1 for e in seguras)
        assert muestras_seguras({"nombre": decision(0.95, Estado.CONFIRMADO)}, libro="UPD1", fecha="", sitio="s") == []
        assert muestras_seguras({"nombre": decision(0.995, Estado.REVISION)}, libro="UPD1", fecha="", sitio="s") == []


class TestElAlmacen:
    def test_guarda_y_lee_las_palabras_y_las_certezas(self, tmp_path):
        almacen = MuestrasParaAprender(tmp_path / "muestras.sqlite3")
        almacen.anotar_palabras([{"sitio": "a#1", "rasgos": RASGOS_JUNTAS, "etiqueta": 1, "oro": True, "peso": 1.0, "libro": "UPD1"}])
        almacen.anotar_certezas([{"campo": "nombre", "probabilidad": 0.9, "estado": "confirmado", "acierto": True, "control": True}])
        (palabra,) = almacen.palabras()
        (certeza,) = almacen.certezas()
        assert palabra["rasgos"] == RASGOS_JUNTAS and palabra["oro"] is True
        assert certeza["acierto"] is True and certeza["control"] is True
        assert almacen.cuantas()["palabras"] == 1


class _Fuentes:
    def __init__(self, palabras=(), certezas=()):
        self._palabras, self._certezas = list(palabras), list(certezas)

    def ejemplos_de_palabra(self):
        return self._palabras

    def certezas(self):
        return self._certezas


class TestElModeloDePalabra:
    def test_lo_debil_practica_pero_nunca_mide(self):
        debiles = [
            {"sitio": f"d{i}", "rasgos": RASGOS_JUNTAS, "etiqueta": 1, "oro": False, "peso": 0.4, "libro": f"UPD9{i % 7}"}
            for i in range(200)
        ]
        datos = A.armar_palabra(_Fuentes(palabras=debiles), lambda: None)
        assert all(caso.oro for caso in datos.prueba)
        assert datos.debiles == 200 and datos.oro >= 800  # la semilla de oro viene con el bot

    def test_confirmar_mucho_y_equivocarse_no_gana_nunca(self):
        # Un «modelo» que da todo por seguro, en sitios donde la mitad de las veces se equivoca.
        casos = [
            Ejemplo(rasgos=RASGOS_JUNTAS, etiqueta="1" if i % 2 else "0", libro="UPD1", extra={"sitio": f"s{i}"})
            for i in range(100)
        ]

        from resolutions.domain.modelos_base import RegresionLogistica

        imprudente = RegresionLogistica(pesos={"unanime": 50.0}, sesgo=10.0)
        assert A.medir_palabra(imprudente, casos).metrica == 0.0

    def test_sin_datos_nuevos_no_se_adopta_nada_distinto(self):
        datos = A.armar_palabra(_Fuentes(), lambda: None)
        nuevo = A.entrenar_palabra(datos.practica, lambda: None)
        assert A.medir_palabra(nuevo, datos.prueba).metrica <= A.medir_palabra(None, datos.prueba).metrica + 0.01


def _certezas(n, *, errores=0, campo="nombre", p=0.97, libro=None):
    return [
        {"campo": campo, "probabilidad": p, "estado": "confirmado", "acierto": i >= errores, "control": i % 10 == 0,
         "libro": libro or f"UPD{i % 9}", "fecha": "2026-12-02"}
        for i in range(n)
    ]  # fmt: skip


class TestLaAutonomia:
    def test_sin_error_medido_y_con_casos_de_sobra_el_dato_gana_su_autonomia(self):
        datos = A.armar_certeza(_Fuentes(certezas=_certezas(2000)), lambda: None)
        calibracion = A.entrenar_certeza(datos.practica, lambda: None)
        assert "nombre" in calibracion.autonomos

    def test_con_errores_no_la_gana(self):
        datos = A.armar_certeza(_Fuentes(certezas=_certezas(2000, errores=100)), lambda: None)
        assert "nombre" not in A.entrenar_certeza(datos.practica, lambda: None).autonomos

    def test_con_pocos_casos_no_la_gana(self):
        # Con 0 errores, la cota de Wilson del 1 % pide unos 381 confirmados medidos.
        datos = A.armar_certeza(_Fuentes(certezas=_certezas(60)), lambda: None)
        assert A.entrenar_certeza(datos.practica, lambda: None).autonomos == ()

    def test_la_medida_es_la_cobertura_segura(self):
        datos = A.armar_certeza(_Fuentes(certezas=_certezas(2000)), lambda: None)
        medida = A.medir_certeza(None, datos.prueba)
        assert medida.metrica > 0.9
        malos = A.armar_certeza(_Fuentes(certezas=_certezas(2000, errores=200)), lambda: None)
        assert A.medir_certeza(None, malos.prueba).metrica == 0.0

    def test_el_modo_de_cada_dato(self):
        ganada = CalibracionDeCampos(autonomos=("nombre",))
        assert modo_del_campo("sombra", "nombre", ganada) == "activa"
        assert modo_del_campo("sombra", "fecha", ganada) == "sombra"
        assert modo_del_campo("apagada", "nombre", ganada) == "apagada"
        assert modo_del_campo("activa", "fecha", None) == "activa"
        assert CalibracionDeCampos.de_dict(ganada.como_dict()).autonomos == ("nombre",)

    def test_la_muestra_de_control_es_fija_y_pequena(self):
        claves = [f"LIBRO.pdf:{i}:nombre" for i in range(2000)]
        elegidas = [c for c in claves if es_de_control(c)]
        assert 0.5 * PARTE_DE_CONTROL < len(elegidas) / len(claves) < 2 * PARTE_DE_CONTROL
        assert elegidas == [c for c in claves if es_de_control(c)]


class TestLaRevisionEnsena:
    def test_lo_que_dice_el_operador_queda_para_aprender(self):
        guardado = {"certezas": [], "palabras": []}
        almacen = SimpleNamespace(
            anotar_certezas=lambda filas: guardado["certezas"].extend(filas),
            anotar_palabras=lambda filas: guardado["palabras"].extend(filas),
        )
        ctx = SimpleNamespace(muestras=almacen)
        job = SimpleNamespace(id="t1", filename="UPD3859999 LIBRO.pdf")
        _aprender_de_la_revision(ctx, job, {"campos": {"nombre": DECISION}}, 2, "nombre", "Teodoro Quintano")
        (certeza,) = guardado["certezas"]
        assert certeza["acierto"] == 0 and certeza["trabajo"] == "t1" and certeza["libro"] == "UPD3859999"
        assert guardado["palabras"] and all(p["oro"] == 1 for p in guardado["palabras"])

    def test_sin_certeza_no_anota_nada_ni_falla(self):
        _aprender_de_la_revision(SimpleNamespace(muestras=None), SimpleNamespace(id="x", filename="x"), None, 1, "nombre", "X")

    def _fila(self, campos: dict, **extra) -> dict:
        return {
            "archivo": "LIBRO.pdf", "acta": "ACTA No. 2", "fecha": "20-05-1953", "folio_inicial": 2, "folio_final": 2,
            "folios": 1, "resumen": "", "pagina_inicial": 3, "pagina_final": 4, "nombre": "ANSELMO BERROCAL",
            "tipo": "ACTA DE GRADO", "numero": "2", "certeza": {"modo": "sombra", "campos": campos}, **extra,
        }  # fmt: skip

    def test_la_muestra_de_control_va_a_la_revision(self):
        fila = self._fila({"nombre": {"valor": "ANSELMO BERROCAL", "probabilidad": 0.98, "estado": "confirmado", "control": True}})
        (dato,) = datos_por_revisar({"inventario_actas": [fila]})
        assert dato["campo"] == "nombre" and "Muestra de control" in dato["motivo"]

    def test_lo_que_decide_solo_y_no_confirmo_va_a_la_revision(self):
        fila = self._fila({"fecha": {"valor": "20-05-1953", "probabilidad": 0.4, "estado": "revision", "modo": "activa", "motivo": "x"}})
        assert [d["campo"] for d in datos_por_revisar({"inventario_actas": [fila]})] == ["fecha"]
        en_sombra = self._fila({"fecha": {"valor": "20-05-1953", "probabilidad": 0.4, "estado": "revision", "modo": "sombra"}})
        assert datos_por_revisar({"inventario_actas": [en_sombra]}) == []


class TestLaHabilidadAutonoma:
    def test_el_nombre_que_gano_su_autonomia_decide_solo(self):
        from test_lectura_probabilistica_integracion import (
            TestLaHabilidadEnSombra,
            _Libro,
            _pesos,
        )

        from resolutions.application.acta_consejo import GRADO, InventariarActa
        from resolutions.application.motor_de_lectura import MotorDeLectura

        ganada = CalibracionDeCampos(autonomos=("nombre",))
        modelos_en_uso.activar(
            lambda nombre: ModeloActivo(nombre, 1, ganada) if nombre == "certeza" else None, recoger=True
        )
        try:
            prueba = TestLaHabilidadEnSombra()
            filas = InventariarActa(
                perfil=GRADO,
                relector_de_pago=__import__("test_lectura_probabilistica_integracion")._IaConFamilias(
                    prueba.TEXTOS, prueba.PALEOGRAFO
                ),
                motor_de_lectura=MotorDeLectura(pesos=_pesos()),
                modo_certeza="sombra",
            ).execute(_Libro(4), document_name="LIBRO 1953.pdf").filas
            muestras = modelos_en_uso.entregar()
        finally:
            modelos_en_uso.desactivar()
        primera, segunda = filas
        assert primera.certeza["campos"]["nombre"]["modo"] == "activa"
        if not primera.certeza["campos"]["nombre"].get("control"):
            assert primera.nombre_seguro and primera.revision_del_nombre["estado"] == "confirmado"
        # La que no se confirmó va a la Revisión, con su porcentaje.
        assert segunda.revision_del_nombre["estado"] == "duda"
        assert "seguridad" in segunda.revision_del_nombre["motivo"]
        # Lo confirmado con muchísima seguridad queda para que aprenda el modelo de palabra.
        assert all(m["oro"] == 0 for m in muestras.get("palabra", []))
