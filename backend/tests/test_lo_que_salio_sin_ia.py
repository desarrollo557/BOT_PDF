"""Lo que dejó ver la corrida con «Solo OCR» de 2026-12-10 (nombres inventados).

Tres cosas que el inventario no puede tener:

- un PDF con el formulario mal leído por nombre del alumno: «PRE CAZACSAEFF»;
- un PDF de cuarentena sin su fila en el FUID;
- un libro entregado entero cuyo asunto no es el de su PDF.
"""

from __future__ import annotations

import pytest

from resolutions.adapters.fuid_de_la_entrega import filas_del_fuid
from resolutions.api.worker.resoluciones import (
    HOJAS_SIN_RESOLUCION,
    NOTA_DE_LA_CUARENTENA,
    fila_de_la_cuarentena,
)
from resolutions.application.acta_consejo import con_alguna_palabra_conocida
from resolutions.application.fuid import Ubicacion


class TestElNombreQueNoEsDeNadie:
    @pytest.mark.parametrize(
        "leido",
        [
            "PRE CAZACSAEFF",
            "AEE LEL",
            "PRESIDGPTE DE IESIA DE JOS SEÑORES",
            "MENSIONADA TDE ACUERDO",
            "HELA PRACTICAR",
            "ZAJ JEIF IFI",
            # El formulario de la posesión: «con el objeto de tomar posesión».
            "CONEL OBJETO DE TOMAR",
            "SUELDO MENSUAL",
            "COMPARECIO ANTE",
        ],
    )
    def test_el_formulario_mal_leido_no_nombra_el_pdf(self, leido):
        assert not con_alguna_palabra_conocida(leido)

    @pytest.mark.parametrize(
        "leido",
        [
            "MARIA FERNANDA RUIZ",
            "CARLOS QUINTERO",
            # Mal leído, pero un nombre: ANTONO es ANTONIO.
            "ANTONO BELTRAN",
            "SUILLERMO QUIROZ",
            # Un apellido raro con un nombre de pila común.
            "PEDRO ZWALSKY",
        ],
    )
    def test_un_nombre_de_verdad_si(self, leido):
        assert con_alguna_palabra_conocida(leido)


class TestLaCuarentenaLlevaSuFila:
    NOMBRE = "UPD3800001 RESOLUCIONES 1951-1963.pdf"

    def test_sin_hojas_en_cuarentena_no_hay_fila(self):
        assert fila_de_la_cuarentena([], nombre_del_archivo=self.NOMBRE, todo_el_libro=False, ubicacion=Ubicacion(), orden=1) is None

    def test_el_libro_entero_en_cuarentena_es_un_pdf_entero(self):
        fila = fila_de_la_cuarentena(
            list(range(1, 193)), nombre_del_archivo=self.NOMBRE, todo_el_libro=True, ubicacion=Ubicacion(), orden=1
        )
        assert fila.asunto == "RESOLUCIONES 1951-1963"
        assert (fila.fecha_inicial, fila.fecha_final) == ("01/01/1951", "31/12/1963")
        assert (fila.consecutivo_inicial, fila.consecutivo_final) == ("", "")
        assert fila.folios == 192
        # La UPD como las demás filas de resoluciones del mismo PDF.
        assert fila.carpeta == Ubicacion().carpeta_de(self.NOMBRE)
        assert NOTA_DE_LA_CUARENTENA in fila.notas

    def test_una_parte_en_cuarentena_lo_dice_y_no_deduce_fechas(self):
        fila = fila_de_la_cuarentena(
            [7, 8], nombre_del_archivo=self.NOMBRE, todo_el_libro=False, ubicacion=Ubicacion(), orden=12
        )
        assert fila.orden == 12
        assert fila.asunto == f"RESOLUCIONES 1951-1963 - {HOJAS_SIN_RESOLUCION}"
        assert (fila.fecha_inicial, fila.fecha_final) == ("N/A", "N/A")
        assert fila.folios == 2
        assert "7, 8" in fila.notas


class TestElLibroSinLeer:
    def _fila(self, **cambios):
        return {
            "archivo": "UPD3800002 ACTAS CONSEJO DIRECTIVO 1925-1945.pdf",
            "acta": "N/A",
            "fecha": "N/A",
            "numero": "",
            "folios": 294,
            "carpeta": "prueba",
            "pagina_inicial": 1,
            "pagina_final": 296,
            "resultado": "Ya era un acta: inventariada sin dividir",
            "tipo": "ACTA DE CONSEJO",
            "sesion": 1,
            **cambios,
        }

    def test_va_con_el_asunto_y_los_anios_de_su_pdf(self):
        (fila,) = filas_del_fuid([self._fila()])
        assert fila.asunto == "ACTAS CONSEJO DIRECTIVO 1925-1945"
        assert (fila.fecha_inicial, fila.fecha_final) == ("01/01/1925", "31/12/1945")
        assert (fila.consecutivo_inicial, fila.consecutivo_final) == ("N/A", "N/A")  # Ninguna celda en blanco: lo que no se sabe, «N/A» (el operador, 2026-12-11).
        assert fila.carpeta == "UPD3800002"

    def test_el_acta_que_si_se_leyo_no_cambia(self):
        (fila,) = filas_del_fuid([self._fila(acta="ACTA No. 15", numero="15", fecha="10-08-1930")])
        assert not fila.asunto.startswith("ACTAS CONSEJO DIRECTIVO 1925-1945")
