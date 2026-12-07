"""Un cliente que se va a mitad del «accept» no deja al servicio sordo (2026-12-07).

En Windows, con el ``ProactorEventLoop``, un ``accept`` que falla con
«WinError 64» hacía que asyncio cerrara el socket que escucha: el puerto 8000
quedó sin ``LISTEN`` y la pantalla, sin servicio, hasta reiniciar. Esto fija:

* que sin el arreglo pasa eso -- si un día Python lo corrige, esta prueba lo
  dirá y el arreglo se podrá quitar --;
* que con ``aguantar_los_accept`` el servidor sigue aceptando conexiones;
* que el aviso de ese fallo baja a DEBUG y que cualquier otro sigue igual.

Con sockets de verdad en 127.0.0.1 y un puerto libre; el «WinError 64» se
simula en el primer ``accept``.
"""

from __future__ import annotations

import asyncio
import logging
import sys

import pytest

from resolutions.api.conexiones_que_aguantan import aguantar_los_accept, es_del_cliente

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="el ProactorEventLoop sólo existe en Windows")


def _cliente_que_se_fue() -> OSError:
    return OSError(22, "El nombre de red especificado ya no está disponible", None, 64)


def _primer_accept_falla(loop: asyncio.AbstractEventLoop) -> None:
    """El primer ``accept`` del proactor falla como cuando el cliente cortó."""
    proactor = loop._proactor
    real = proactor.accept
    veces = 0

    def accept(listener):
        nonlocal veces
        veces += 1
        if veces == 1:
            fallido = loop.create_future()
            fallido.set_exception(_cliente_que_se_fue())
            return fallido
        return real(listener)

    proactor.accept = accept


async def _servidor_y_un_cliente() -> bool:
    """Si, tras el fallo del primer ``accept``, un cliente nuevo todavía es atendido."""

    async def eco(lector: asyncio.StreamReader, escritor: asyncio.StreamWriter) -> None:
        escritor.write(await lector.readline())
        await escritor.drain()
        escritor.close()

    servidor = await asyncio.start_server(eco, "127.0.0.1", 0)
    puerto = servidor.sockets[0].getsockname()[1]
    await asyncio.sleep(0.05)
    try:
        lector, escritor = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", puerto), 2)
        escritor.write(b"hola\n")
        await escritor.drain()
        respuesta = await asyncio.wait_for(lector.readline(), 2)
        escritor.close()
        return respuesta == b"hola\n"
    except (OSError, TimeoutError):
        return False
    finally:
        servidor.close()


def _correr(con_el_arreglo: bool) -> bool:
    loop = asyncio.ProactorEventLoop()
    loop.set_exception_handler(lambda loop, contexto: None)
    try:
        _primer_accept_falla(loop)
        if con_el_arreglo:
            assert aguantar_los_accept(loop)
        return loop.run_until_complete(_servidor_y_un_cliente())
    finally:
        loop.close()


class TestElAcceptQueAguanta:
    def test_sin_el_arreglo_el_servidor_queda_sordo(self):
        assert _correr(con_el_arreglo=False) is False

    def test_con_el_arreglo_sigue_aceptando(self):
        assert _correr(con_el_arreglo=True) is True

    def test_se_envuelve_una_sola_vez(self):
        loop = asyncio.ProactorEventLoop()
        try:
            assert aguantar_los_accept(loop) is True
            assert aguantar_los_accept(loop) is False
        finally:
            loop.close()

    def test_otro_bucle_no_se_toca(self):
        loop = asyncio.SelectorEventLoop()
        try:
            assert aguantar_los_accept(loop) is False
        finally:
            loop.close()


class TestElAviso:
    def test_los_errores_del_cliente(self):
        assert es_del_cliente(_cliente_que_se_fue())
        assert es_del_cliente(OSError(22, "reset", None, 10054))
        assert not es_del_cliente(OSError(22, "otro", None, 5))
        assert not es_del_cliente(ValueError("nada"))
        assert not es_del_cliente(None)

    def test_el_del_cliente_baja_a_debug_y_los_demas_siguen(self, caplog):
        loop = asyncio.ProactorEventLoop()
        vistos: list[dict] = []
        loop.set_exception_handler(lambda loop, contexto: vistos.append(contexto))
        try:
            aguantar_los_accept(loop)
            with caplog.at_level(logging.DEBUG, logger="resolutions.api.conexiones_que_aguantan"):
                loop.call_exception_handler(
                    {"message": "Task exception was never retrieved", "exception": _cliente_que_se_fue()}
                )
            otro = {"message": "otro fallo", "exception": RuntimeError("de verdad")}
            loop.call_exception_handler(otro)
        finally:
            loop.close()
        assert vistos == [otro]
        assert any("never retrieved" in registro.getMessage() for registro in caplog.records)
