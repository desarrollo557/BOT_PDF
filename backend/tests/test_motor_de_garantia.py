"""El motor de la garantía: decide si un PDF sigue y lleva el cuadre en vivo.

Lo que fija: que FRENA deje el PDF fallido y sin seguir, que el original sólo
se disponga de un PDF cerrado y con huella, que un auditor que revienta no
tumbe nada, y que el motor rehecho desde su libro sea el mismo.
"""

from __future__ import annotations

import threading

from resolutions.application.motor_de_garantia import (
    LibroEnMemoria,
    MotorDeGarantia,
    Veredicto,
)
from resolutions.domain.garantia import (
    ORIGINAL_SIN_HUELLA,
    Estado,
    Etapa,
    Hallazgo,
    Severidad,
    auditar_la_toma,
)

FRENA = Hallazgo(Etapa.ENTREGA, Severidad.FRENA, "no llegó al destino: a.pdf")


def motor() -> MotorDeGarantia:
    return MotorDeGarantia(LibroEnMemoria())


def hasta_cerrado(m: MotorDeGarantia, pdf: str, paginas: int = 4) -> None:
    m.descubierto(pdf, paginas)
    for etapa in (Etapa.TOMA, Etapa.PROCESO, Etapa.ENTREGA, Etapa.CONSTANCIA):
        assert m.en_la_etapa(pdf, etapa).puede_seguir


class TestElCamino:
    def test_de_punta_a_punta(self):
        m = motor()
        hasta_cerrado(m, "UPD1.pdf")
        assert m.estado("UPD1.pdf") is Estado.CERRADO
        assert m.puede_disponer_el_original("UPD1.pdf")
        assert m.en_la_etapa("UPD1.pdf", Etapa.ORIGINAL).puede_seguir
        datos = m.as_dict(terminada=True)
        assert datos["cerrados"] == 1 and datos["paginas_entregadas"] == 4
        assert datos["dictamen"] == "completa" and datos["cuadra"]

    def test_frena_deja_el_pdf_fallido(self):
        m = motor()
        m.descubierto("a.pdf", 2)
        m.en_la_etapa("a.pdf", Etapa.TOMA)
        veredicto = m.en_la_etapa("a.pdf", Etapa.ENTREGA, [FRENA])
        assert veredicto == Veredicto(False, (FRENA,))
        assert m.estado("a.pdf") is Estado.FALLIDO
        assert not m.puede_disponer_el_original("a.pdf")
        datos = m.as_dict(terminada=True)
        assert datos["fallidos"] == 1 and datos["hallazgos"]["entrega"] == 1
        assert datos["dictamen"] == "con faltantes"

    def test_retiene(self):
        m = motor()
        m.descubierto("libro.pdf", 900)
        veredicto = m.en_la_etapa("libro.pdf", Etapa.PROCESO, [Hallazgo(Etapa.PROCESO, Severidad.RETIENE, "sin dividir")])
        assert not veredicto.puede_seguir
        datos = m.as_dict(terminada=True)
        assert datos["retenidos"] == 1 and datos["paginas_retenidas"] == 900
        assert datos["dictamen"] == "con retenidos"

    def test_anota_y_sigue(self):
        m = motor()
        m.descubierto("a.pdf")
        veredicto = m.en_la_etapa("a.pdf", Etapa.PROCESO, [Hallazgo(Etapa.ESCRITURA, Severidad.ANOTA, "hoja ajena")])
        assert veredicto.puede_seguir
        assert m.estado("a.pdf") is Estado.PROCESADO

    def test_no_se_dispone_el_original_de_un_pdf_sin_cerrar(self):
        m = motor()
        m.descubierto("a.pdf")
        m.en_la_etapa("a.pdf", Etapa.TOMA)
        m.en_la_etapa("a.pdf", Etapa.PROCESO)
        assert not m.puede_disponer_el_original("a.pdf")
        veredicto = m.en_la_etapa("a.pdf", Etapa.ORIGINAL)
        assert not veredicto.puede_seguir
        assert "transición inválida" in veredicto.hallazgos[-1].motivo
        assert m.estado("a.pdf") is Estado.PROCESADO

    def test_huella_vacia_deja_el_original_quieto(self):
        m = motor()
        m.descubierto("a.pdf", 1)
        veredicto = m.en_la_etapa("a.pdf", Etapa.TOMA, auditar_la_toma(10, 10, (0, 0)))
        assert veredicto.puede_seguir
        for etapa in (Etapa.PROCESO, Etapa.ENTREGA, Etapa.CONSTANCIA):
            m.en_la_etapa("a.pdf", etapa)
        assert m.estado("a.pdf") is Estado.CERRADO
        assert not m.puede_disponer_el_original("a.pdf")
        assert m.as_dict()["ultimos_hallazgos"][0]["motivo"] == ORIGINAL_SIN_HUELLA

    def test_un_pdf_no_descubierto_se_cuenta_igual(self):
        m = motor()
        m.en_la_etapa("suelto.pdf", Etapa.TOMA, paginas=3)
        datos = m.as_dict()
        assert datos["descubiertos"] == 1 and datos["en_curso"] == 1 and datos["paginas_del_origen"] == 3

    def test_las_paginas_que_se_saben_despues(self):
        m = motor()
        m.descubierto("a.pdf")
        m.en_la_etapa("a.pdf", Etapa.TOMA, paginas=7)
        m.en_la_etapa("a.pdf", Etapa.CONSTANCIA)
        datos = m.as_dict()
        assert datos["paginas_del_origen"] == 7 and datos["paginas_entregadas"] == 7

    def test_redescubrir_no_cuenta_dos_veces_y_reintenta_lo_fallido(self):
        m = motor()
        m.descubierto("a.pdf", 1)
        m.descubierto("a.pdf", 1)
        assert m.as_dict()["descubiertos"] == 1
        m.en_la_etapa("a.pdf", Etapa.TOMA, [Hallazgo(Etapa.TOMA, Severidad.FRENA, "otros bytes")])
        m.descubierto("a.pdf", 1)
        assert m.estado("a.pdf") is Estado.DESCUBIERTO
        assert m.as_dict()["pendientes"] == 1 and m.as_dict()["cuadra"]

    def test_ya_entregado_cuenta_como_cerrado(self):
        m = motor()
        m.descubierto("a.pdf", 5)
        m.ya_entregado("a.pdf", 5)
        m.ya_entregado("b.pdf", 2)
        datos = m.as_dict(terminada=True)
        assert datos["cerrados"] == 2 and datos["ya_entregados"] == 2
        assert datos["descubiertos"] == 2 and datos["dictamen"] == "completa"

    def test_anotar_no_mueve(self):
        m = motor()
        hasta_cerrado(m, "a.pdf")
        m.anotar("a.pdf", Hallazgo(Etapa.ORIGINAL, Severidad.ANOTA, "sin huella"))
        assert m.estado("a.pdf") is Estado.CERRADO
        assert m.as_dict()["hallazgos"]["original"] == 1
        assert MotorDeGarantia.desde_el_libro(m.libro).as_dict() == m.as_dict()

    def test_carpeta_sin_leer_cuenta_una_vez(self):
        m = motor()
        m.carpeta_sin_leer("x", "a")
        m.carpeta_sin_leer("x", "b")
        assert m.as_dict()["carpetas_sin_leer"] == 1

    def test_lo_entregado_por_otro_cierra_un_fallido(self):
        m = motor()
        m.descubierto("a.pdf", 1)
        m.en_la_etapa("a.pdf", Etapa.TOMA, [FRENA])
        m.ya_entregado("a.pdf", 1)
        assert m.estado("a.pdf") is Estado.CERRADO and m.as_dict()["fallidos"] == 0

    def test_un_retenido_sigue_su_camino_sin_salir_de_retenido(self):
        m = motor()
        m.descubierto("libro.pdf", 9)
        m.en_la_etapa("libro.pdf", Etapa.TOMA)
        retiene = m.en_la_etapa("libro.pdf", Etapa.PROCESO, [Hallazgo(Etapa.PROCESO, Severidad.RETIENE, "sin dividir")])
        assert not retiene.puede_seguir
        assert m.en_la_etapa("libro.pdf", Etapa.ENTREGA).puede_seguir
        assert m.en_la_etapa("libro.pdf", Etapa.CONSTANCIA).puede_seguir
        assert m.estado("libro.pdf") is Estado.RETENIDO
        assert not m.puede_disponer_el_original("libro.pdf")
        assert not m.en_la_etapa("libro.pdf", Etapa.ENTREGA, [FRENA]).puede_seguir
        assert m.estado("libro.pdf") is Estado.FALLIDO

    def test_carpeta_sin_leer(self):
        m = motor()
        m.carpeta_sin_leer("\\\\servidor\\caja\\03", "acceso denegado")
        datos = m.as_dict(terminada=True)
        assert datos["carpetas_sin_leer"] == 1 and datos["dictamen"] == "con faltantes"


class TestUnAuditorQueRevienta:
    def test_se_anota_y_la_corrida_sigue(self):
        m = motor()
        m.descubierto("a.pdf")

        def auditor():
            raise RuntimeError("se cayó")

        veredicto = m.auditar("a.pdf", Etapa.TOMA, auditor)
        assert veredicto.puede_seguir
        assert veredicto.hallazgos[0].severidad is Severidad.ANOTA
        assert "RuntimeError" in veredicto.hallazgos[0].motivo
        assert m.estado("a.pdf") is Estado.TOMADO

    def test_lo_que_dice_el_auditor_cuenta(self):
        m = motor()
        m.descubierto("a.pdf")
        assert not m.auditar("a.pdf", Etapa.TOMA, lambda: auditar_la_toma(10, 9, (1, 1))).puede_seguir


class TestDesdeElLibro:
    def test_rehecho_es_el_mismo(self):
        libro = LibroEnMemoria()
        m = MotorDeGarantia(libro)
        hasta_cerrado(m, "a.pdf", 3)
        m.descubierto("b.pdf", 2)
        m.en_la_etapa("b.pdf", Etapa.TOMA, [FRENA])
        m.descubierto("c.pdf")
        m.en_la_etapa("c.pdf", Etapa.TOMA, auditar_la_toma(1, 1, None))
        m.ya_entregado("d.pdf", 8)
        m.carpeta_sin_leer("x", "y")
        rehecho = MotorDeGarantia.desde_el_libro(libro)
        assert rehecho.as_dict(terminada=True) == m.as_dict(terminada=True)
        assert rehecho.estado("b.pdf") is Estado.FALLIDO
        assert rehecho._intocables == {"c.pdf"}


class TestConcurrencia:
    def test_muchos_hilos_cuadran(self):
        m = motor()

        def trabajar(hilo: int) -> None:
            for i in range(500):
                pdf = f"{hilo}-{i}.pdf"
                m.descubierto(pdf, 1)
                m.en_la_etapa(pdf, Etapa.TOMA)
                m.en_la_etapa(pdf, Etapa.CONSTANCIA)

        hilos = [threading.Thread(target=trabajar, args=(n,)) for n in range(8)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        datos = m.as_dict(terminada=True)
        assert datos["descubiertos"] == 4000 and datos["cerrados"] == 4000 and datos["cuadra"]
