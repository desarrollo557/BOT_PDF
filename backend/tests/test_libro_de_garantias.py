"""El libro de garantías en el disco: JSONL de sólo añadir, en binario.

Lo que fija: que lo anotado se lee en orden, que el búfer se vacía por cuenta
y por tiempo, que no escribe CRLF en Windows, que una línea a medias no tumba
la lectura y que el motor se rehace igual desde el disco.
"""

from __future__ import annotations

import threading

from resolutions.adapters import libro_de_garantias as modulo
from resolutions.adapters.libro_de_garantias import LibroDeGarantiasJsonl
from resolutions.application.motor_de_garantia import MotorDeGarantia
from resolutions.domain.garantia import Etapa, Hallazgo, Severidad


def test_anotar_y_leer_en_orden(tmp_path):
    libro = LibroDeGarantiasJsonl(tmp_path / "g" / "corrida.jsonl")
    for i in range(5):
        libro.anotar({"t": "descubierto", "pdf": f"{i}.pdf", "paginas": i})
    assert [e["pdf"] for e in libro.eventos()] == [f"{i}.pdf" for i in range(5)]


def test_el_bufer_espera_hasta_vaciar(tmp_path):
    ruta = tmp_path / "corrida.jsonl"
    libro = LibroDeGarantiasJsonl(ruta, eventos_por_vaciado=200, segundos_por_vaciado=3600)
    libro.anotar({"t": "descubierto", "pdf": "a.pdf"})
    assert not ruta.exists()
    libro.vaciar()
    assert ruta.read_bytes().count(b"\n") == 1


def test_se_vacia_cada_200_eventos(tmp_path):
    ruta = tmp_path / "corrida.jsonl"
    libro = LibroDeGarantiasJsonl(ruta, segundos_por_vaciado=3600)
    for i in range(199):
        libro.anotar({"t": "descubierto", "pdf": f"{i}"})
    assert not ruta.exists()
    libro.anotar({"t": "descubierto", "pdf": "199"})
    assert ruta.read_bytes().count(b"\n") == 200


def test_se_vacia_por_tiempo(tmp_path, monkeypatch):
    ruta = tmp_path / "corrida.jsonl"
    reloj = [1000.0]
    monkeypatch.setattr(modulo.time, "monotonic", lambda: reloj[0])
    libro = LibroDeGarantiasJsonl(ruta)
    libro.anotar({"t": "descubierto", "pdf": "a"})
    assert not ruta.exists()
    reloj[0] += 2.5
    libro.anotar({"t": "descubierto", "pdf": "b"})
    assert ruta.read_bytes().count(b"\n") == 2


def test_sin_crlf_y_con_tildes(tmp_path):
    ruta = tmp_path / "corrida.jsonl"
    libro = LibroDeGarantiasJsonl(ruta)
    libro.anotar({"t": "carpeta_sin_leer", "ruta": "MAGANGUÉ", "motivo": "acceso"})
    libro.vaciar()
    crudo = ruta.read_bytes()
    assert b"\r\n" not in crudo
    assert "MAGANGUÉ".encode() in crudo


def test_una_linea_a_medias_se_salta(tmp_path):
    ruta = tmp_path / "corrida.jsonl"
    libro = LibroDeGarantiasJsonl(ruta)
    libro.anotar({"t": "descubierto", "pdf": "a.pdf"})
    libro.vaciar()
    with ruta.open("ab") as archivo:
        archivo.write(b'{"t":"descubierto","pdf":"b.p')
    assert [e["pdf"] for e in libro.eventos()] == ["a.pdf"]


def test_sin_archivo_no_hay_eventos(tmp_path):
    assert LibroDeGarantiasJsonl(tmp_path / "nada.jsonl").eventos() == []


def test_reconstruir_el_motor_desde_el_disco(tmp_path):
    ruta = tmp_path / "corrida.jsonl"
    motor = MotorDeGarantia(LibroDeGarantiasJsonl(ruta))
    motor.descubierto("a.pdf", 3)
    motor.en_la_etapa("a.pdf", Etapa.TOMA)
    motor.en_la_etapa("a.pdf", Etapa.ENTREGA, [Hallazgo(Etapa.ENTREGA, Severidad.FRENA, "no llegó")])
    motor.descubierto("b.pdf", 2)
    motor.ya_entregado("b.pdf", 2)
    motor.vaciar()
    # Otro proceso, otro libro sobre el mismo archivo.
    rehecho = MotorDeGarantia.desde_el_libro(LibroDeGarantiasJsonl(ruta))
    assert rehecho.as_dict(terminada=True) == motor.as_dict(terminada=True)


def test_concurrencia_con_hilos(tmp_path):
    ruta = tmp_path / "corrida.jsonl"
    motor = MotorDeGarantia(LibroDeGarantiasJsonl(ruta))

    def trabajar(hilo: int) -> None:
        for i in range(300):
            pdf = f"{hilo}-{i}.pdf"
            motor.descubierto(pdf, 1)
            motor.en_la_etapa(pdf, Etapa.TOMA)
            motor.en_la_etapa(pdf, Etapa.CONSTANCIA)

    hilos = [threading.Thread(target=trabajar, args=(n,)) for n in range(6)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    motor.vaciar()
    assert ruta.read_bytes().count(b"\n") == 6 * 300 * 3
    rehecho = MotorDeGarantia.desde_el_libro(LibroDeGarantiasJsonl(ruta))
    assert rehecho.as_dict(terminada=True) == motor.as_dict(terminada=True)
    assert rehecho.as_dict()["cerrados"] == 1800
