"""La memoria de lecturas del agente que aprende: un SQLite de sólo añadir, que nunca tumba a quien anota (2026-11-28)."""

from __future__ import annotations

import io
import threading

import pytest

from resolutions.adapters.memoria_de_lecturas import ANCHO_DEL_RECORTE, MemoriaDeLecturas
from resolutions.domain.aprendizaje import (
    CEDULA,
    CONSENSO,
    NOMBRE,
    OPERADOR_CONFIRMO,
    OPERADOR_CORRIGIO,
    Verdad,
    ejemplos_para,
    vigentes,
)


def _jpeg(ancho: int = 2400, alto: int = 300) -> bytes:
    image = pytest.importorskip("PIL.Image")
    salida = io.BytesIO()
    image.new("RGB", (ancho, alto), "white").save(salida, "JPEG")
    return salida.getvalue()


def test_anotar_y_leer_con_filtros(tmp_path):
    memoria = MemoriaDeLecturas(tmp_path / "datos" / "aprendizaje.sqlite3")
    # Sin archivo todavía, no hay nada y no se crea nada al leer.
    assert memoria.verdades() == [] and not memoria.ruta.exists()
    nombre = Verdad(
        campo=NOMBRE, valor="PEREZ GOMEZ ANA", fuente=OPERADOR_CORRIGIO, leido="PERES GOMEZ ANA",
        lecturas={"lectura 1": "PERES GOMEZ ANA", "ia": "PEREZ GOMEZ ANA"}, habilidad="actas-de-grado",
        libro="UPD1111111", pagina=3, fila="1", fecha="2026-11-28T10:00:00",
    )
    cedula = Verdad(campo=CEDULA, valor="49731465", fuente=OPERADOR_CONFIRMO, habilidad="historias", libro="UPD2222222", pagina=7, fila="2")
    assert memoria.anotar(nombre) and memoria.anotar(cedula)
    assert memoria.verdades() == [nombre, cedula]
    assert memoria.verdades(campo=CEDULA) == [cedula]
    assert memoria.verdades(libro="UPD1111111", habilidad="actas-de-grado") == [nombre]
    assert memoria.verdades(campo=NOMBRE, habilidad="historias") == []


def test_solo_se_anade_y_la_ultima_del_operador_manda(tmp_path):
    memoria = MemoriaDeLecturas(tmp_path / "aprendizaje.sqlite3")
    donde = {"campo": NOMBRE, "libro": "UPD1111111", "habilidad": "actas-de-grado", "pagina": 3, "fila": "1"}
    primera = Verdad(valor="PEREZ GOMEZ ANA", fuente=OPERADOR_CORRIGIO, fecha="2026-11-28T10:00:00", **donde)
    segunda = Verdad(valor="PERES GOMEZ ANA", fuente=OPERADOR_CORRIGIO, fecha="2026-11-28T11:00:00", **donde)
    consenso = Verdad(valor="PEREZ GOMES ANA", fuente=CONSENSO, fecha="2026-11-28T12:00:00", **donde)
    for verdad in (primera, segunda, consenso):
        assert memoria.anotar(verdad)
    # Las tres quedan; vale la última del operador.
    assert len(memoria.verdades()) == 3
    assert vigentes(memoria.verdades()) == [segunda]
    assert ejemplos_para(NOMBRE, "UPD1111111", None, memoria.verdades()) == [segunda]


def test_el_recorte_se_guarda_pequeno_y_una_vez(tmp_path):
    from PIL import Image

    memoria = MemoriaDeLecturas(tmp_path / "aprendizaje.sqlite3")
    recorte = _jpeg()
    verdad = Verdad(campo=NOMBRE, valor="PEREZ GOMEZ ANA", fuente=OPERADOR_CORRIGIO, pagina=1, fila="1")
    assert memoria.anotar(verdad, recorte) and memoria.anotar(verdad, recorte)
    primera, segunda = memoria.verdades()
    assert primera.huella_del_recorte and primera.huella_del_recorte == segunda.huella_del_recorte
    guardado = memoria.recorte(primera.huella_del_recorte)
    assert guardado is not None and Image.open(io.BytesIO(guardado)).width == ANCHO_DEL_RECORTE
    assert memoria.recorte("no-existe") is None
    # Lo que no es una imagen se guarda como vino.
    assert memoria.anotar(verdad, b"no es un jpeg")
    assert memoria.recorte(memoria.verdades()[-1].huella_del_recorte) == b"no es un jpeg"


def test_nunca_tumba_a_quien_anota(tmp_path, caplog):
    # La ruta es una carpeta: ni se abre ni se escribe, y nadie se entera más que el log.
    carpeta = tmp_path / "soy-una-carpeta"
    carpeta.mkdir()
    memoria = MemoriaDeLecturas(carpeta)
    verdad = Verdad(campo=NOMBRE, valor="PEREZ GOMEZ ANA", fuente=OPERADOR_CORRIGIO)
    assert memoria.anotar(verdad) is False
    assert memoria.verdades() == [] and memoria.recorte("x") is None
    assert "memoria de lecturas" in caplog.text


def test_varios_hilos_anotan_a_la_vez(tmp_path):
    memoria = MemoriaDeLecturas(tmp_path / "aprendizaje.sqlite3")

    def anotar(numero: int) -> None:
        for vuelta in range(5):
            memoria.anotar(Verdad(campo=CEDULA, valor=f"4973{numero}{vuelta:03d}", fuente=OPERADOR_CONFIRMO, fila=f"{numero}-{vuelta}"))

    hilos = [threading.Thread(target=anotar, args=(numero,)) for numero in range(4)]
    for hilo in hilos:
        hilo.start()
    for hilo in hilos:
        hilo.join(timeout=30)
    assert len(memoria.verdades(campo=CEDULA)) == 20
