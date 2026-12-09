"""La garantía de la entrega en el dominio: estados, contratos y cuadre.

Lo que fija: que una transición hacia atrás no pase en silencio, que cada
contrato frene lo no íntegro (y sólo eso), y que el cuadre cuadre con un millón
de movimientos sin tardar más de unos segundos.
"""

from __future__ import annotations

import time

import pytest

from resolutions.domain.garantia import (
    ORIGINAL_SIN_HUELLA,
    TRANSICIONES,
    Cuadre,
    Estado,
    Etapa,
    Hallazgo,
    Severidad,
    auditar_el_proceso,
    auditar_la_entrega,
    auditar_la_toma,
    frena,
    puede_disponer_el_original,
    retiene,
    transicion,
)


class TestTransiciones:
    def test_el_camino_feliz_pasa(self):
        camino = [
            Estado.DESCUBIERTO,
            Estado.TOMADO,
            Estado.PROCESADO,
            Estado.ENTREGADO,
            Estado.CERRADO,
            Estado.ORIGINAL_DISPUESTO,
        ]
        for desde, hacia in zip(camino, camino[1:], strict=False):
            assert transicion(desde, hacia) is None

    def test_quedarse_en_el_mismo_estado_vale(self):
        for estado in Estado:
            assert transicion(estado, estado) is None

    def test_lo_cerrado_no_vuelve_a_fallar(self):
        hallazgo = transicion(Estado.CERRADO, Estado.FALLIDO)
        assert isinstance(hallazgo, Hallazgo)
        assert hallazgo.severidad is Severidad.ANOTA
        assert "cerrado" in hallazgo.motivo and "fallido" in hallazgo.motivo

    def test_el_original_dispuesto_es_final(self):
        assert TRANSICIONES[Estado.ORIGINAL_DISPUESTO] == frozenset()
        for estado in Estado:
            if estado is not Estado.ORIGINAL_DISPUESTO:
                assert transicion(Estado.ORIGINAL_DISPUESTO, estado) is not None

    def test_fallido_y_retenido_vuelven_a_empezar(self):
        assert transicion(Estado.FALLIDO, Estado.DESCUBIERTO) is None
        assert transicion(Estado.RETENIDO, Estado.DESCUBIERTO) is None
        assert transicion(Estado.RETENIDO, Estado.CERRADO) is not None

    def test_no_se_dispone_un_original_sin_cerrar(self):
        assert transicion(Estado.ENTREGADO, Estado.ORIGINAL_DISPUESTO) is not None
        assert transicion(Estado.FALLIDO, Estado.ORIGINAL_DISPUESTO) is not None

    def test_la_tabla_cubre_todos_los_estados(self):
        assert set(TRANSICIONES) == set(Estado)


class TestLaToma:
    def test_copia_identica_con_huella_no_dice_nada(self):
        assert auditar_la_toma(1000, 1000, (3, 1234)) == []

    def test_otros_bytes_frenan(self):
        hallazgos = auditar_la_toma(1000, 999, (3, 1234))
        assert frena(hallazgos)
        assert hallazgos[0].etapa is Etapa.TOMA

    def test_sin_copia_frena(self):
        assert frena(auditar_la_toma(1000, None, (3, 1234)))

    def test_sin_tamano_del_origen_no_hay_con_que_comparar(self):
        assert not frena(auditar_la_toma(None, 1000, (3, 1234)))

    @pytest.mark.parametrize("huella", [(0, 0), None])
    def test_huella_vacia_anota_y_protege_el_original(self, huella):
        hallazgos = auditar_la_toma(1000, 1000, huella)
        assert not frena(hallazgos)
        assert [h.severidad for h in hallazgos] == [Severidad.ANOTA]
        assert hallazgos[0].motivo == ORIGINAL_SIN_HUELLA
        assert not puede_disponer_el_original(hallazgos)

    def test_con_huella_el_original_se_puede_disponer(self):
        assert puede_disponer_el_original(auditar_la_toma(10, 10, (1, 2)))


class TestElProceso:
    def test_informe_limpio_no_dice_nada(self):
        assert auditar_el_proceso({"comprobacion_de_la_entrega": {"problemas": []}}) == []
        assert auditar_el_proceso(None) == []

    def test_libro_sin_dividir_retiene(self):
        hallazgos = auditar_el_proceso({"division_error": "MemoryError"})
        assert retiene(hallazgos) and not frena(hallazgos)

    @pytest.mark.parametrize("tipo", ["no_abre", "hojas", "fuera", "doble"])
    def test_lo_no_integro_frena(self, tipo):
        informe = {"comprobacion_de_la_entrega": {"problemas": [{"archivo": "a.pdf", "tipo": tipo, "texto": "x"}]}}
        assert frena(auditar_el_proceso(informe))

    def test_una_hoja_que_no_casa_solo_anota(self):
        informe = {
            "comprobacion_de_la_entrega": {
                "problemas": [{"archivo": "a.pdf", "tipo": "ajena", "texto": "la hoja 2 de a.pdf no es la hoja 5 del original"}]
            }
        }
        hallazgos = auditar_el_proceso(informe)
        assert [h.severidad for h in hallazgos] == [Severidad.ANOTA]

    @pytest.mark.parametrize(
        ("texto", "frena_"),
        [
            ("a.pdf no se dejó abrir después de escribirlo", True),
            ("a.pdf tiene 3 hojas y debía tener 4 (1-4)", True),
            ("hojas del original en ningún PDF: 7", True),
            ("hojas del original en más de un PDF: 2", True),
            ("la hoja 1 de a.pdf no es la hoja 3 del original", False),
        ],
    )
    def test_un_informe_sin_tipo_se_lee_por_el_texto(self, texto, frena_):
        informe = {"comprobacion_de_la_entrega": {"problemas": [{"archivo": "a.pdf", "texto": texto}]}}
        assert frena(auditar_el_proceso(informe)) is frena_

    def test_la_comprobacion_real_lleva_el_tipo(self, tmp_path):
        from resolutions.domain.conciliacion import Huella, comprobar_lo_escrito

        origen = [Huella(texto="uno"), Huella(texto="dos")]
        problemas = comprobar_lo_escrito(origen, {"a.pdf": None, "b.pdf": [Huella(texto="uno")]}, {"a.pdf": [1], "b.pdf": [1, 2]})
        assert [p["tipo"] for p in problemas] == ["no_abre", "hojas"]
        # El texto para el operador no cambió.
        assert problemas[0]["texto"] == "a.pdf no se dejó abrir después de escribirlo"


class TestSalidasDeclaradas:
    def test_cuenta_los_pdf(self):
        from resolutions.domain.garantia import salidas_declaradas

        assert salidas_declaradas({"outputs": ["a.pdf", "CAJA/b.PDF", "00.INDICE.xlsx"]}) == 2
        assert salidas_declaradas({"outputs": 3}) == 3
        assert salidas_declaradas({}) == 0
        assert salidas_declaradas(None) == 0
        assert salidas_declaradas({"outputs": [{"file_name": "a.pdf"}]}) == 1


class TestLaEntrega:
    def test_todo_llego(self):
        assert auditar_la_entrega(2, {"a.pdf": 10, "b.pdf": 20}, {"a.pdf": (10, True), "b.pdf": (20, None)}) == []

    def test_f1_nada_entregado_con_salidas_declaradas_frena(self):
        hallazgos = auditar_la_entrega(3, {}, {})
        assert frena(hallazgos)
        assert "declaró salidas" in hallazgos[0].motivo

    def test_sin_salidas_declaradas_nada_que_entregar_vale(self):
        assert auditar_la_entrega(0, {}, {}) == []

    def test_falta_un_archivo(self):
        assert frena(auditar_la_entrega(2, {"a.pdf": 10, "b.pdf": 20}, {"a.pdf": (10, True)}))

    def test_otros_bytes(self):
        assert frena(auditar_la_entrega(1, {"a.pdf": 10}, {"a.pdf": (9, None)}))

    def test_copia_no_exacta(self):
        assert frena(auditar_la_entrega(1, {"a.pdf": 10}, {"a.pdf": (10, False)}))


class TestCuadre:
    def test_un_pdf_de_punta_a_punta(self):
        cuadre = Cuadre()
        cuadre.mover(None, Estado.DESCUBIERTO, 10)
        assert cuadre.pendientes == 1 and cuadre.paginas_del_origen == 10
        cuadre.mover(Estado.DESCUBIERTO, Estado.TOMADO, 10)
        cuadre.mover(Estado.TOMADO, Estado.PROCESADO, 10)
        assert cuadre.en_curso == 1 and cuadre.pendientes == 0
        cuadre.mover(Estado.PROCESADO, Estado.CERRADO, 10)
        cuadre.mover(Estado.CERRADO, Estado.ORIGINAL_DISPUESTO, 10)
        assert cuadre.cerrados == 1 and cuadre.en_curso == 0
        assert cuadre.paginas_entregadas == 10
        assert cuadre.cuadra
        assert cuadre.dictamen(terminada=True) == "completa"

    def test_retenidos_y_sus_paginas(self):
        cuadre = Cuadre()
        cuadre.mover(None, Estado.DESCUBIERTO, 5)
        cuadre.mover(Estado.DESCUBIERTO, Estado.RETENIDO, 5)
        assert cuadre.paginas_retenidas == 5
        assert cuadre.dictamen(terminada=True) == "con retenidos"
        cuadre.mover(Estado.RETENIDO, Estado.DESCUBIERTO, 5)
        assert cuadre.paginas_retenidas == 0 and cuadre.pendientes == 1

    def test_dictamen(self):
        cuadre = Cuadre()
        cuadre.mover(None, Estado.DESCUBIERTO, 1)
        assert cuadre.dictamen() == "en curso"
        assert cuadre.dictamen(terminada=True) == "con faltantes"
        cuadre.mover(Estado.DESCUBIERTO, Estado.CERRADO, 1)
        assert cuadre.dictamen(terminada=True) == "completa"
        cuadre.carpeta_sin_leer()
        assert cuadre.dictamen(terminada=True) == "con faltantes"

    def test_un_fallido_es_faltante(self):
        cuadre = Cuadre()
        cuadre.mover(None, Estado.DESCUBIERTO, 1)
        cuadre.mover(Estado.DESCUBIERTO, Estado.FALLIDO, 1)
        assert cuadre.dictamen(terminada=True) == "con faltantes"

    def test_el_contrato_exacto(self):
        cuadre = Cuadre()
        cuadre.mover(None, Estado.DESCUBIERTO, 3)
        cuadre.sumar_hallazgo("a.pdf", Hallazgo(Etapa.ENTREGA, Severidad.FRENA, "no llegó"))
        datos = cuadre.as_dict()
        assert set(datos) == {
            "descubiertos",
            "pendientes",
            "en_curso",
            "cerrados",
            "fallidos",
            "retenidos",
            "ya_entregados",
            "paginas_del_origen",
            "paginas_entregadas",
            "paginas_retenidas",
            "carpetas_sin_leer",
            "hallazgos",
            "ultimos_hallazgos",
            "dictamen",
            "cuadra",
        }
        assert set(datos["hallazgos"]) == {"toma", "proceso", "escritura", "entrega", "constancia", "original", "fuid"}
        assert datos["hallazgos"]["entrega"] == 1
        assert datos["ultimos_hallazgos"] == [{"pdf": "a.pdf", "etapa": "entrega", "severidad": "frena", "motivo": "no llegó"}]
        assert datos["dictamen"] == "en curso"
        assert datos["cuadra"] is True

    def test_solo_los_50_ultimos_hallazgos(self):
        cuadre = Cuadre()
        for i in range(120):
            cuadre.sumar_hallazgo(f"{i}.pdf", Hallazgo(Etapa.TOMA, Severidad.ANOTA, "x"))
        ultimos = cuadre.as_dict()["ultimos_hallazgos"]
        assert len(ultimos) == 50
        assert ultimos[-1]["pdf"] == "119.pdf"
        assert cuadre.hallazgos["toma"] == 120

    def test_un_millon_de_movimientos_en_pocos_segundos(self):
        cuadre = Cuadre()
        camino = (Estado.DESCUBIERTO, Estado.TOMADO, Estado.PROCESADO, Estado.ENTREGADO, Estado.CERRADO)
        inicio = time.perf_counter()
        movimientos = 0
        while movimientos < 1_000_000:
            desde = None
            for hacia in camino:
                cuadre.mover(desde, hacia, 2)
                desde = hacia
                movimientos += 1
        segundos = time.perf_counter() - inicio
        assert cuadre.cuadra
        assert cuadre.cerrados == 200_000 and cuadre.paginas_entregadas == 400_000
        assert segundos < 5, f"un millón de movimientos tardó {segundos:.1f} s"
