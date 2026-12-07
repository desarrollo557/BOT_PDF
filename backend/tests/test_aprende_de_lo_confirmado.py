"""El bot aprende de lo que deja confirmado con dos fuentes, no sólo de lo que corrige el operador (2026-12-04).

El operador: «necesito que aprenda a buscar los nombres, las fechas, que
aprenda de todo lo posible». Los nombres que la IA, mirando la hoja, confirma
con el OCR o el padrón, y las fechas que el revisor corrige con prueba del
papel, quedan como verdades de consenso para que el entrenador practique. Los
nombres son inventados.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from resolutions.api.ejecucion import _anotar_lo_confirmado
from resolutions.application.aprendizaje_automatico import (
    ERROR_MAXIMO_DEL_CONSENSO,
    armar_nombres,
    armar_series,
    verdades_para_aprender,
)
from resolutions.application.revisor_de_fechas import (
    CORREGIDA,
    FechasRevisadas,
    anotar_en_el_informe,
)
from resolutions.domain.aprendizaje import (
    CONSENSO,
    FECHA,
    NOMBRE,
    OPERADOR_CONFIRMO,
    OPERADOR_CORRIGIO,
    PESO,
    Verdad,
    auditar_el_consenso,
    lee_el_mismo_nombre,
    verdades_de_lo_confirmado,
    vigentes,
)
from resolutions.domain.calibracion import wilson_inferior
from resolutions.domain.fechas_extremas import Correccion

NOMBRE_BUENO = "ROSALBA QUINTANA MEJIA"


def _fila(nombre=NOMBRE_BUENO, *, estado="confirmado", lecturas=("ROSALBA QUINTANA MEIIA", NOMBRE_BUENO),
          de_la_ia=NOMBRE_BUENO, padron=(), pagina=7, leido="ROSALBA QUINTANA MEIIA"):
    revision = {"estado": estado, "pagina_de_la_ficha": pagina, "leido": leido, "lecturas": list(lecturas)}
    if de_la_ia is not None:
        revision["de_la_ia"] = de_la_ia
    if padron:
        revision["padron"] = list(padron)
    return {"nombre": nombre, "pagina_inicial": pagina, "revision_del_nombre": revision}


def _de(filas, **kwargs):
    return verdades_de_lo_confirmado(filas, libro="UPD1234567", habilidad="Actas de grado", fecha="2026-12-04", **kwargs)


class TestElNombreConDosFuentes:
    def test_la_ia_y_una_lectura_del_ocr_lo_confirman(self):
        verdades = _de([{"nombre": "OTRA PERSONA"}, _fila()])
        assert len(verdades) == 1
        verdad = verdades[0]
        assert (verdad.campo, verdad.valor, verdad.fuente) == (NOMBRE, NOMBRE_BUENO, CONSENSO)
        # Lo leído distinto es lo que enseña.
        assert verdad.leido == "ROSALBA QUINTANA MEIIA"
        assert verdad.lecturas["lectura 1"] == "ROSALBA QUINTANA MEIIA" and verdad.lecturas["ia"] == NOMBRE_BUENO
        # Numerada como en la Revisión: la segunda fila, en la página de su ficha.
        assert (verdad.libro, verdad.pagina, verdad.fila) == ("UPD1234567", 7, "2")
        assert verdad.peso == PESO[CONSENSO] < PESO[OPERADOR_CORRIGIO]

    def test_la_ia_sola_no_basta(self):
        # Corrigió letras que ninguna lectura sostiene: una sola fuente.
        assert _de([_fila(lecturas=("ROSALBA QUINTANA MEIIA",))]) == []

    def test_el_voto_sin_la_mirada_de_la_ia_no_basta(self):
        assert _de([_fila(de_la_ia=None)]) == []

    def test_una_negativa_de_la_ia_no_confirma(self):
        assert _de([_fila(de_la_ia="NINGUNO")]) == []

    def test_lo_que_quedo_en_duda_no_ensena(self):
        assert _de([_fila(estado="duda")]) == []
        assert _de([_fila(estado="sin dato")]) == []

    def test_el_padron_vale_como_segunda_fuente(self):
        verdades = _de([_fila(lecturas=("ROSALBA QUINTANA MEIIA",), padron=(NOMBRE_BUENO,))])
        assert [verdad.valor for verdad in verdades] == [NOMBRE_BUENO]

    def test_la_ia_con_el_apellido_delante_dice_lo_mismo(self):
        verdades = _de([_fila(de_la_ia="QUINTANA MEJIA ROSALBA")])
        assert [verdad.valor for verdad in verdades] == [NOMBRE_BUENO]

    def test_lo_que_dice_despues_el_operador_la_deja_sin_efecto(self):
        consenso = _de([_fila()])[0]
        operador = Verdad(NOMBRE, "ROSALBA QUINTANA MEJIAS", OPERADOR_CORRIGIO, libro="UPD1234567", pagina=7, fila="1")
        assert vigentes([operador, consenso]) == [operador]
        assert vigentes([consenso, operador]) == [operador]


class TestLaFechaQueElRevisorCorrigio:
    @staticmethod
    def _informe(precision="dia"):
        revisadas = FechasRevisadas(
            CORREGIDA, date(1924, 5, 19), date(1924, 5, 19), precision,
            correcciones=(Correccion("fecha_inicial", date(1924, 5, 10), date(1924, 5, 19), "dos pruebas del papel"),),
        )
        informe: dict = {}
        anotar_en_el_informe(informe, "ACTA DE EXAMEN", 12, revisadas)
        return informe

    def test_el_informe_guarda_la_correccion_por_partes(self):
        detalle = self._informe()["revision_de_fechas"]["detalle"][0]
        assert detalle["correcciones"] == [
            {"campo": "fecha_inicial", "fila": "10/05/1924", "papel": "19/05/1924", "precision": "dia",
             "prueba": "dos pruebas del papel"},
        ]
        # La nota de siempre sigue ahí.
        assert "corregida" in detalle["nota"]

    def test_la_correccion_es_una_verdad_con_lo_que_decia_la_fila(self):
        filas = [{"nombre": "OTRA PERSONA", "pagina_inicial": 3}, {"nombre": "ALGUIEN MAS", "pagina_inicial": 12}]
        verdades = _de(filas, revision_de_fechas=self._informe()["revision_de_fechas"])
        assert [(v.campo, v.valor, v.leido, v.pagina, v.fila) for v in verdades] == [
            (FECHA, "19/05/1924", "10/05/1924", 12, "2"),
        ]

    def test_sin_el_dia_no_se_aprende(self):
        filas = [{"nombre": "ALGUIEN MAS", "pagina_inicial": 12}]
        assert _de(filas, revision_de_fechas=self._informe("mes")["revision_de_fechas"]) == []

    def test_si_no_se_sabe_de_que_fila_es_no_se_adivina(self):
        filas = [{"nombre": "UNO", "pagina_inicial": 12}, {"nombre": "OTRO", "pagina_inicial": 12}]
        assert _de(filas, revision_de_fechas=self._informe()["revision_de_fechas"]) == []

    def test_lo_que_va_a_revision_no_ensena(self):
        informe = {"revision_de_fechas": {"detalle": [{"pagina": 12, "estado": "a revisión", "nota": "fechas: …"}]}}
        assert _de([{"pagina_inicial": 12}], revision_de_fechas=informe["revision_de_fechas"]) == []


class _Fuentes:
    def __init__(self, verdades):
        self._verdades = verdades

    def verdades(self):
        return list(self._verdades)

    def personas(self):
        return []

    def vocabulario_base(self):
        return ["ROSALBA", "QUINTANA", "MEJIA"]

    def filas_del_inventario(self):
        return []


class TestElEntrenadorPracticaConElConsenso:
    def test_los_nombres_confirmados_dan_pares_para_practicar(self):
        verdades = [
            Verdad(NOMBRE, f"PERSONA{n} QUINTANA MEJIA", CONSENSO, leido=f"PERSONA{n} QUINTANA MEIIA",
                   libro=f"UPD{n:07d}", pagina=n, fila=str(n))
            for n in range(12)
        ]
        datos = armar_nombres(_Fuentes(verdades), lambda: None)
        assert datos.debiles > 0 and datos.oro == 0
        assert any(par.leido == "MEIIA" and par.confirmado == "MEJIA" for par in datos.practica[0].pares)
        # Lo del bot nunca examina: sin nada del operador no hay prueba.
        assert datos.prueba == []

    def test_las_fechas_corregidas_dan_pares_de_cifras(self):
        verdades = [Verdad(FECHA, "19/05/1924", CONSENSO, leido="10/05/1924", libro="UPD1234567", pagina=12, fila="2")]
        datos = armar_series(_Fuentes(verdades), lambda: None)
        assert datos.resumen["pares_de_cifras"] == 1


class TestAlTerminarCadaTrabajo:
    def test_lo_confirmado_va_a_la_memoria_de_lecturas(self):
        anotadas = []
        ctx = SimpleNamespace(memoria=SimpleNamespace(anotar=lambda verdad: anotadas.append(verdad) or True))
        job = SimpleNamespace(
            filename="CAJA 1/UPD1234567 LIBRO.pdf", report={"tipo": "actas-de-grado"}, tipo="auto", task="both",
        )
        _anotar_lo_confirmado(ctx, job, {"inventario_actas": [_fila()]})
        assert [(v.valor, v.libro, v.fila) for v in anotadas] == [(NOMBRE_BUENO, "UPD1234567", "1")]

    def test_sin_memoria_o_sin_informe_no_hace_nada(self):
        job = SimpleNamespace(filename="UPD1234567.pdf", report={}, tipo="auto", task="both")
        _anotar_lo_confirmado(SimpleNamespace(memoria=None), job, {"inventario_actas": [_fila()]})
        _anotar_lo_confirmado(SimpleNamespace(memoria=SimpleNamespace(anotar=None)), job, None)


class TestQueLoQueAprendeEsteBien:
    """El operador, 2026-12-04: «el bot debe asegurarse de que lo que está aprendiendo sí está bien»."""

    def test_una_lectura_de_otro_renglon_no_ensena(self):
        assert not lee_el_mismo_nombre("QUE LO ACREDITA COMO TAL", NOMBRE_BUENO)
        assert not lee_el_mismo_nombre("PRESIDENTE DEL CONSEJO", NOMBRE_BUENO)
        assert lee_el_mismo_nombre("ROSALBA QUINTANA MEIIA", NOMBRE_BUENO)
        assert lee_el_mismo_nombre("F MISMO ROSALBA QUINTANA MEJIA", NOMBRE_BUENO)
        verdad = _de([_fila(lecturas=("QUE LO ACREDITA COMO TAL", NOMBRE_BUENO), leido="QUE LO ACREDITA COMO TAL")])[0]
        assert verdad.leido is None and "QUE LO ACREDITA COMO TAL" not in verdad.lecturas.values()

    def test_la_ene_no_es_un_error_de_lectura(self):
        verdad = _de([_fila("ROSALBA MUÑOZ MEJIA", lecturas=("ROSALBA MUÑOZ MEIIA", "ROSALBA MUÑOZ MEJIA"),
                            de_la_ia="ROSALBA MUÑOZ MEJIA", leido="ROSALBA MUÑOZ MEIIA")])[0]
        assert verdad.valor == "ROSALBA MUNOZ MEJIA"
        # Las lecturas, escritas como el valor: el único par distinto es el de la letra mal leída.
        assert set(verdad.lecturas.values()) == {"ROSALBA MUNOZ MEIIA", "ROSALBA MUNOZ MEJIA"}

    def test_entre_dos_nombres_de_verdad_no_se_sabe_cual_es_el_bueno(self):
        verdades = [
            Verdad(NOMBRE, f"PERSONA{n} CARABALLO MEJIA", CONSENSO, leido=f"PERSONA{n} CABALLERO MEIIA",
                   libro=f"UPD{n:07d}", pagina=n, fila=str(n))
            for n in range(6)
        ] + [Verdad(NOMBRE, "TOMAS CABALLERO RIOS", CONSENSO, libro="UPD7654321", pagina=1, fila="1")]
        datos = armar_nombres(_Fuentes(verdades), lambda: None)
        pares = {(par.leido, par.confirmado) for par in datos.practica[0].pares}
        # «CABALLERO» es un apellido confirmado: el par no enseña; «MEIIA» no existe: sí.
        assert ("CABALLERO", "CARABALLO") not in pares and ("MEIIA", "MEJIA") in pares
        assert datos.resumen["pares_entre_dos_nombres"] > 0

    def test_lo_que_el_operador_corrigio_si_ensena_aunque_sea_otro_nombre(self):
        verdades = [
            Verdad(NOMBRE, f"PERSONA{n} CARABALLO MEJIA", OPERADOR_CORRIGIO, leido=f"PERSONA{n} CABALLERO MEJIA",
                   libro=f"UPD{n:07d}", pagina=n, fila=str(n))
            for n in range(12)
        ] + [Verdad(NOMBRE, "TOMAS CABALLERO RIOS", CONSENSO, libro="UPD7654321", pagina=1, fila="1")]
        datos = armar_nombres(_Fuentes(verdades), lambda: None)
        assert ("CABALLERO", "CARABALLO") in {(par.leido, par.confirmado) for par in datos.practica[0].pares}


class TestLaAuditoriaDelConsenso:
    @staticmethod
    def _par(n, *, acierta):
        consenso = Verdad(NOMBRE, f"PERSONA{n} QUINTANA MEJIA", CONSENSO, libro="UPD1234567", pagina=n, fila=str(n))
        dijo = consenso.valor if acierta else f"PERSONA{n} QUINTERO MEJIA"
        fuente = OPERADOR_CONFIRMO if acierta else OPERADOR_CORRIGIO
        return [consenso, Verdad(NOMBRE, dijo, fuente, libro="UPD1234567", pagina=n, fila=str(n))]

    def test_cuenta_lo_que_el_operador_miro_despues(self):
        verdades = [v for n in range(8) for v in self._par(n, acierta=n != 3)]
        verdades.append(Verdad(NOMBRE, "OTRA PERSONA SOLA", CONSENSO, libro="UPD1234567", pagina=99, fila="99"))
        assert auditar_el_consenso(verdades, (NOMBRE,)) == (8, 1)
        assert auditar_el_consenso(verdades, (FECHA,)) == (0, 0)

    def test_si_el_consenso_acierta_se_sigue_usando(self):
        verdades = [v for n in range(20) for v in self._par(n, acierta=True)]
        verdades.append(Verdad(NOMBRE, "OTRA PERSONA SOLA", CONSENSO, libro="UPD1234567", pagina=99, fila="99"))
        validas, auditoria = verdades_para_aprender(_Fuentes(verdades), (NOMBRE,))
        assert auditoria == {"consenso_comparado": 20, "consenso_errores": 0, "consenso_en_uso": True}
        assert any(v.fuente == CONSENSO for v in validas)

    def test_con_pruebas_de_que_se_equivoca_se_deja_de_usar(self):
        verdades = [v for n in range(10) for v in self._par(n, acierta=n >= 3)]
        verdades.append(Verdad(NOMBRE, "OTRA PERSONA SOLA", CONSENSO, libro="UPD1234567", pagina=99, fila="99"))
        assert wilson_inferior(3, 10) > ERROR_MAXIMO_DEL_CONSENSO
        validas, auditoria = verdades_para_aprender(_Fuentes(verdades), (NOMBRE,))
        assert auditoria["consenso_en_uso"] is False
        assert all(v.fuente != CONSENSO for v in validas) and len(validas) == 10

    def test_un_error_entre_muchos_aciertos_no_lo_apaga(self):
        verdades = [v for n in range(60) for v in self._par(n, acierta=n != 7)]
        assert verdades_para_aprender(_Fuentes(verdades), (NOMBRE,))[1]["consenso_en_uso"] is True

    def test_la_cota_inferior_de_wilson(self):
        assert wilson_inferior(0, 0) == 0.0
        assert round(wilson_inferior(1, 10), 3) == 0.018
        assert round(wilson_inferior(3, 10), 3) == 0.108
