"""El orden de la carpeta es el orden del FUID, y al revés (el operador, 2026-12-10).

UPD3859771: diez PDF que ya eran un acta de consejo cada uno, numerados por el
cliente «1N°…» a «10N°…», salían todos «01_ACTA DE CONSEJO…» y la carpeta,
ordenada por el nombre, quedaba en otro orden que su FUID. Los nombres de las
actas son de ejemplo.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from resolutions.api.folders import FolderRunner
from resolutions.application.acta_consejo import (
    inventario_de_la_carpeta,
    orden_que_no_casa,
    puesto_en_su_carpeta,
)

_DEL_CLIENTE = [f"{n}N°{numero:03d}-ACTA.pdf" for n, numero in zip(range(1, 11), (22, 20, 19, 18, 16, 15, 10, 9, 8, 3), strict=True)]


def _suelta(archivo: str, pdf: str, carpeta: str = "00C1/UPD1") -> dict:
    return {
        "carpeta": carpeta,
        "archivo": archivo,
        "pagina_inicial": 1,
        "resultado": f"Ya era un acta; se entrega como {pdf}",
    }


class TestElPuesto:
    def test_el_puesto_va_en_el_orden_natural_y_no_en_el_de_las_letras(self):
        assert puesto_en_su_carpeta("1N°022-ACTA.pdf", _DEL_CLIENTE) == 1
        assert puesto_en_su_carpeta("2N°020-ACTA.pdf", _DEL_CLIENTE) == 2
        assert puesto_en_su_carpeta("10N°003-ACTA.pdf", _DEL_CLIENTE) == 10

    def test_sin_hermanos_conocidos_es_el_primero(self):
        assert puesto_en_su_carpeta("UPD1.pdf", set()) == 1


class TestLaSueltaTomaSuPuesto:
    def _entregar(self, origen: str, hermanos: list[str]) -> tuple[dict, list[dict]]:
        carpeta = Path("/fuente/00C1/UPD1")
        run = SimpleNamespace(pdfs_de_la_carpeta={str(carpeta): set(hermanos)})
        report = {"nombre_del_pdf": "01_ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 003 - 21-02-2012.pdf"}
        filas = [_suelta(origen, report["nombre_del_pdf"])]
        report["inventario_actas"] = filas
        job = SimpleNamespace(report=report)
        nuevas = FolderRunner._con_su_puesto_en_la_carpeta(None, run, job, carpeta / origen, filas)
        return report, nuevas

    def test_la_decima_del_cliente_se_entrega_como_la_decima(self):
        report, filas = self._entregar("10N°003-ACTA.pdf", _DEL_CLIENTE)
        nuevo = "10_ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 003 - 21-02-2012.pdf"
        assert report["nombre_del_pdf"] == nuevo
        assert filas[0]["resultado"].endswith(f"se entrega como {nuevo}")
        assert report["inventario_actas"] == filas

    def test_la_primera_sigue_como_01(self):
        report, filas = self._entregar("1N°022-ACTA.pdf", _DEL_CLIENTE)
        assert report["nombre_del_pdf"].startswith("01_")


class TestElOrdenQueNoCasa:
    def test_las_sueltas_numeradas_por_su_puesto_casan_con_el_fuid(self):
        filas = [_suelta(archivo, f"{puesto:02d}_ACTA {puesto}.pdf") for puesto, archivo in enumerate(_DEL_CLIENTE, 1)]
        assert orden_que_no_casa(inventario_de_la_carpeta(filas)) == []

    def test_todas_01_no_casan(self):
        # Lo que se entregó el 2026-11-28: diez «01_» en la misma carpeta.
        filas = [_suelta(archivo, f"01_ACTA {numero}.pdf") for numero, archivo in enumerate(_DEL_CLIENTE)]
        fallas = orden_que_no_casa(inventario_de_la_carpeta(filas))
        assert len(fallas) == 9
        assert "01_ACTA 1.pdf" in fallas[0] and "01_ACTA 0.pdf" in fallas[0]

    def test_el_puesto_que_baja_no_casa(self):
        filas = [_suelta("1N°.pdf", "02_B.pdf"), _suelta("2N°.pdf", "01_A.pdf")]
        assert len(orden_que_no_casa(filas)) == 1

    def test_las_actas_de_un_libro_se_miden_en_su_carpeta(self):
        # Dos libros divididos, cada uno con su «01_»: cada libro es su carpeta.
        filas = [
            {"carpeta": "UPD1", "archivo": "libro A.pdf", "resultado": "Dividido en 01_X.pdf"},
            {"carpeta": "UPD1", "archivo": "libro A.pdf", "resultado": "Dividido en 02_Y.pdf"},
            {"carpeta": "UPD1", "archivo": "libro B.pdf", "resultado": "Dividido en 01_Z.pdf"},
        ]
        assert orden_que_no_casa(filas) == []

    def test_el_acta_colectiva_repite_su_pdf_en_filas_seguidas(self):
        filas = [
            {"carpeta": "UPD1", "archivo": "libro.pdf", "resultado": "Dividido en 01_X.pdf"},
            {"carpeta": "UPD1", "archivo": "libro.pdf", "resultado": "Dividido en 01_X.pdf"},
            {"carpeta": "UPD1", "archivo": "libro.pdf", "resultado": "Dividido en 02_Y.pdf"},
        ]
        assert orden_que_no_casa(filas) == []

    def test_lo_solo_inventariado_no_se_mide(self):
        assert orden_que_no_casa([{"carpeta": "UPD1", "archivo": "a.pdf", "resultado": "Inventariada"}]) == []
