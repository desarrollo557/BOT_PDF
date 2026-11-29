"""El entrenador del aprendizaje automático: campeón y retador, almacén, tope de tiempo, fallos y cancelación (2026-11-28).

Con un lector falso de datos y modelos de juguete: cada prueba tarda milisegundos.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

import pytest

from resolutions.adapters.almacen_de_modelos import AlmacenDeModelos
from resolutions.application.aprendizaje_automatico import (
    Datos,
    Especificacion,
    Medicion,
    armar_nombres,
)
from resolutions.application.entrenador import (
    ADOPTADO,
    CORTADO,
    FALLO,
    RECHAZADO,
    RETROCEDIDO,
    Entrenador,
    EntrenamientoCortado,
    Plazo,
    lanzar_en_segundo_plano,
)
from resolutions.domain.aprendizaje import (
    NOMBRE,
    OPERADOR_CONFIRMO,
    OPERADOR_CORRIGIO,
    Verdad,
)
from resolutions.domain.modelos_adopcion import (
    MARGEN_DE_ADOPCION,
    MINIMO_DE_CASOS,
    Medida,
    decidir_el_retroceso,
    decidir_la_adopcion,
)
from resolutions.domain.padron import Persona

# -- campeón y retador ----------------------------------------------------------------------------


class TestCampeonYRetador:
    def test_sin_campeon_entra_solo_si_gana_a_la_regla_con_margen(self):
        assert decidir_la_adopcion(Medida(0.80, 40), None, Medida(0.70, 40)).si
        # Gana por menos del margen: no entra.
        assert not decidir_la_adopcion(Medida(0.705, 40), None, Medida(0.70, 40)).si
        assert decidir_la_adopcion(Medida(0.70 + MARGEN_DE_ADOPCION, 40), None, Medida(0.70, 40)).si

    def test_hace_falta_el_minimo_de_casos(self):
        veredicto = decidir_la_adopcion(Medida(0.99, MINIMO_DE_CASOS - 1), None, Medida(0.10, 29))
        assert not veredicto.si and "hacen falta 30" in veredicto.motivo

    def test_contra_el_campeon_se_mide_sobre_la_misma_prueba(self):
        assert not decidir_la_adopcion(Medida(0.85, 50), Medida(0.85, 50), Medida(0.10, 50)).si
        assert decidir_la_adopcion(Medida(0.90, 50), Medida(0.85, 50), Medida(0.10, 50)).si

    def test_retrocede_si_cae_en_vivo_con_casos(self):
        assert decidir_el_retroceso(Medida(0.80, 40), al_adoptar=0.90).si
        assert not decidir_el_retroceso(Medida(0.89, 40), al_adoptar=0.90).si
        assert not decidir_el_retroceso(Medida(0.10, 5), al_adoptar=0.90).si


# -- el almacén ---------------------------------------------------------------------------------------


class TestElAlmacen:
    def test_versiones_activa_retroceso_e_historial(self, tmp_path):
        almacen = AlmacenDeModelos(tmp_path / "modelos")
        assert almacen.activo("nombres") is None and almacen.versiones("nombres") == []
        v1 = almacen.guardar_version("nombres", {"parametros": {"umbral": 0.9}})
        v2 = almacen.guardar_version("nombres", {"parametros": {"umbral": 0.8}})
        assert (v1, v2) == (1, 2)
        almacen.activar("nombres", v1, {"desde": "2026-11-28T10:00:00", "metrica": 0.8})
        almacen.activar("nombres", v2, {"desde": "2026-11-28T11:00:00", "metrica": 0.9})
        assert almacen.activo("nombres")["version"] == 2
        assert almacen.retroceder("nombres") == 1
        assert almacen.activo("nombres")["parametros"] == {"umbral": 0.9}
        # Sin anterior, sin modelo: la regla.
        assert almacen.retroceder("nombres") is None and almacen.activo("nombres") is None
        almacen.anotar({"modelo": "nombres", "evento": ADOPTADO})
        almacen.anotar({"modelo": "formato", "evento": RECHAZADO})
        assert [e["evento"] for e in almacen.historial("nombres")] == [ADOPTADO]

    def test_poda_las_viejas_pero_no_la_cadena_activa(self, tmp_path):
        almacen = AlmacenDeModelos(tmp_path / "modelos")
        primera = almacen.guardar_version("formato", {"parametros": {}})
        almacen.activar("formato", primera, {"metrica": 0.5})
        for _ in range(14):
            almacen.guardar_version("formato", {"parametros": {}})
        versiones = almacen.versiones("formato")
        assert primera in versiones and len(versiones) == 11

    def test_el_cargador_construye_el_modelo_y_nunca_lanza(self, tmp_path):
        from resolutions.domain.modelo_de_series import ModeloDeSeries

        almacen = AlmacenDeModelos(tmp_path / "modelos")
        version = almacen.guardar_version("series", {"parametros": ModeloDeSeries(holgura_global=3).como_dict()})
        almacen.activar("series", version, {"metrica": 0.7})
        cargar = almacen.cargador()
        activo = cargar("series")
        assert activo.version == 1 and activo.modelo.holgura(None) == 3
        assert cargar("costuras") is None
        (tmp_path / "modelos" / "series" / "v1.json").write_text("{roto", encoding="utf-8")
        assert cargar("series") is None


# -- el entrenador, con modelos de juguete -------------------------------------------------------------


@dataclass
class _Caso:
    acierta_el_modelo: bool
    acierta_la_regla: bool
    fecha: str = "2026-11-28T00:00:00"


@dataclass
class _Juguete:
    #: La parte de la prueba que acierta.
    tino: float = 1.0
    pausa: threading.Event | None = None


def _medir(modelo, casos):
    if modelo is None:
        aciertos = [c.acierta_la_regla for c in casos]
    else:
        aciertos = [c.acierta_el_modelo if modelo.tino >= 0.5 else not c.acierta_el_modelo for c in casos]
    return Medicion(sum(aciertos) / len(aciertos) if aciertos else 0.0, len(aciertos))


def _especificacion(nombre="juguete", *, casos=None, tino=1.0, armar=None, entrenar=None) -> Especificacion:
    casos = casos if casos is not None else [_Caso(True, i % 2 == 0) for i in range(40)]

    def armar_por_omision(_fuentes, comprobar):
        comprobar()
        return Datos(practica=[1, 2, 3], prueba=list(casos), oro=len(casos), debiles=3)

    return Especificacion(
        nombre=nombre,
        titulo="Juguete",
        metrica="acierto",
        armar=armar or armar_por_omision,
        entrenar=entrenar or (lambda practica, comprobar: _Juguete(tino)),
        medir=_medir,
        como_dict=lambda m: {"tino": m.tino},
        de_dict=lambda d: _Juguete(float(d.get("tino", 1.0))),
        fecha_de=lambda caso: caso.fecha,
    )


@dataclass
class _FuentesVacias:
    verdades_: list = field(default_factory=list)
    personas_: list = field(default_factory=list)

    def verdades(self):
        return list(self.verdades_)

    def personas(self):
        return list(self.personas_)

    def vocabulario_base(self):
        return ["MARIA", "PEREZ", "GOMEZ", "EUGENIA"]

    def muestras_de_formato(self):
        return []

    def muestras_de_costuras(self):
        return []

    def filas_del_inventario(self):
        return []


class TestElEntrenador:
    def test_adopta_lo_que_mejora_y_rechaza_lo_que_no(self, tmp_path):
        almacen = AlmacenDeModelos(tmp_path / "modelos")
        resumen = Entrenador(almacen, _FuentesVacias(), [_especificacion()]).entrenar_todo("corrida-1")
        assert resumen["modelos"]["juguete"]["estado"] == ADOPTADO
        assert almacen.activo("juguete")["version"] == 1
        # Otra vez, igual de bueno: no mejora con margen al campeón, que se queda.
        resumen = Entrenador(almacen, _FuentesVacias(), [_especificacion()]).entrenar_todo("corrida-2")
        assert resumen["modelos"]["juguete"]["estado"] == RECHAZADO
        assert almacen.activo("juguete")["version"] == 1
        eventos = [e["evento"] for e in almacen.historial("juguete")]
        assert eventos == [ADOPTADO, RECHAZADO]
        assert almacen.entrenamientos(5)[-1]["corrida"] == "corrida-2"

    def test_retrocede_solo_si_el_campeon_cae_en_vivo(self, tmp_path):
        almacen = AlmacenDeModelos(tmp_path / "modelos")
        version = almacen.guardar_version("juguete", {"parametros": {"tino": 0.0}})
        almacen.activar("juguete", version, {"desde": "2026-11-27T00:00:00", "metrica": 0.95})
        # Lo nuevo -- después de adoptarlo -- el campeón lo yerra todo.
        casos = [_Caso(True, False, "2026-11-28T00:00:00") for _ in range(40)]
        resumen = Entrenador(almacen, _FuentesVacias(), [_especificacion(casos=casos)]).entrenar_todo("c")
        assert resumen["modelos"]["juguete"]["retroceso"]["de"] == 1
        assert RETROCEDIDO in [e["evento"] for e in almacen.historial("juguete")]
        # Y el retador, que sí acierta, entra contra la regla.
        assert resumen["modelos"]["juguete"]["estado"] == ADOPTADO

    def test_un_fallo_no_tumba_a_los_demas(self, tmp_path):
        almacen = AlmacenDeModelos(tmp_path / "modelos")

        def revienta(_practica, _comprobar):
            raise RuntimeError("se rompió")

        especificaciones = [_especificacion("roto", entrenar=revienta), _especificacion("sano")]
        resumen = Entrenador(almacen, _FuentesVacias(), especificaciones).entrenar_todo("c")
        assert resumen["modelos"]["roto"]["estado"] == FALLO
        assert "se rompió" in resumen["modelos"]["roto"]["motivo"]
        assert resumen["modelos"]["sano"]["estado"] == ADOPTADO

    def test_el_tiempo_tope_corta_al_modelo_lento(self, tmp_path):
        reloj = iter(range(0, 10_000, 100))

        def lento(_fuentes, comprobar):
            for _ in range(50):
                comprobar()
            return Datos([1], [], 0, 0)

        entrenador = Entrenador(
            AlmacenDeModelos(tmp_path / "modelos"),
            _FuentesVacias(),
            [_especificacion("lento", armar=lento), _especificacion("rapido")],
            segundos_por_modelo=250,
            reloj=lambda: next(reloj),
        )
        resumen = entrenador.entrenar_todo("c")
        assert resumen["modelos"]["lento"]["estado"] == CORTADO
        assert "tiempo tope" in resumen["modelos"]["lento"]["motivo"]

    def test_se_puede_cancelar(self, tmp_path):
        empezo, soltar = threading.Event(), threading.Event()

        def espera(_fuentes, comprobar):
            empezo.set()
            while True:
                comprobar()
                soltar.wait(0.01)

        entrenador = Entrenador(
            AlmacenDeModelos(tmp_path / "modelos"), _FuentesVacias(), [_especificacion("espera", armar=espera), _especificacion("otro")]
        )
        lanzamiento = lanzar_en_segundo_plano(entrenador, "c")
        assert empezo.wait(5)
        lanzamiento.cancelar.set()
        lanzamiento.hilo.join(5)
        assert not lanzamiento.en_curso
        assert lanzamiento.resumen["modelos"]["espera"]["estado"] == CORTADO
        assert lanzamiento.resumen["modelos"]["otro"]["estado"] == CORTADO

    def test_el_plazo_lanza_al_cancelar(self):
        plazo = Plazo(60).empezar()
        plazo.comprobar()
        plazo.cancelar.set()
        with pytest.raises(EntrenamientoCortado):
            plazo.comprobar()


# -- el armado de datos: práctica y prueba por libro, sin fuga ---------------------------------------------


class TestElArmadoDeLosDatos:
    def test_nombres_partidos_por_libro_y_sin_la_respuesta_en_el_vocabulario(self):
        verdades = [
            Verdad(NOMBRE, f"PERSONA{n} GOMEZ PEREZ", OPERADOR_CORRIGIO if n % 2 else OPERADOR_CONFIRMO,
                   leido=f"PERSONA{n} GOMES PERES", libro=f"UPD{n % 6}", pagina=n, fila=str(n))
            for n in range(24)
        ]
        personas = [Persona(nombre="EUGENIA MARIA ZUBIRIA", documento="UPD5/LIBRO.pdf", leido="EUQENIA MARIA ZUBIRIA")]
        datos = armar_nombres(_FuentesVacias(verdades, personas), lambda: None)
        libros_de_prueba = {caso.libro for caso in datos.prueba}
        assert libros_de_prueba
        # Ningún par de práctica sale de un libro de prueba.
        practica = datos.practica[0]
        assert not {par.libro for par in practica.pares} & libros_de_prueba
        assert datos.oro >= len({v.libro for v in verdades})
