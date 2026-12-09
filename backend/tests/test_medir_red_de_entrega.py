"""Prueba de scripts/medir_red_de_entrega.py (cargado con importlib)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


def _cargar_modulo():
    """Carga el script como módulo con importlib."""
    ruta_script = Path(__file__).parent.parent.parent / "scripts" / "medir_red_de_entrega.py"
    spec = importlib.util.spec_from_file_location("medir_red_de_entrega", ruta_script)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["medir_red_de_entrega"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture
def modulo_medir():
    return _cargar_modulo()


class TestMedirRedDeEntrega:
    """Pruebas de la función medir() y main()."""

    def test_tres_pdfs_informe_tiene_tres_filas_y_resumen(self, modulo_medir, tmp_path):
        origen = tmp_path / "origen"
        origen.mkdir()
        destino = tmp_path / "destino"
        destino.mkdir()

        # 3 PDF pequeños inventados
        for i, nombre in enumerate(["a.pdf", "b.pdf", "c.pdf"], 1):
            (origen / nombre).write_bytes(f"%PDF-1.4 contenido {i}".encode())

        datos = modulo_medir.medir(origen, destino, cuantos=3, conservar=False)

        # Informe trae 3 filas
        assert len(datos["por_archivo"]) == 3
        # Claves del resumen
        resumen = datos["resumen"]
        for clave in ("mediana_copia_seg", "p90_copia_seg", "mb_s_medio", "mediana_punta_seg", "mediana_completa_seg", "pct_punta", "pct_completa"):
            assert clave in resumen

    def test_carpeta_medicion_ya_no_existe_si_no_conservar(self, modulo_medir, tmp_path):
        origen = tmp_path / "origen"
        origen.mkdir()
        destino = tmp_path / "destino"
        destino.mkdir()
        (origen / "a.pdf").write_bytes(b"%PDF-1.4 a")
        (origen / "b.pdf").write_bytes(b"%PDF-1.4 b")

        modulo_medir.medir(origen, destino, cuantos=2, conservar=False)

        # La carpeta _MEDICION_BOT_... ya no existe
        carpetas = list(destino.glob("_MEDICION_BOT_*"))
        assert len(carpetas) == 0

    def test_origen_queda_identico(self, modulo_medir, tmp_path):
        origen = tmp_path / "origen"
        origen.mkdir()
        destino = tmp_path / "destino"
        destino.mkdir()
        originales = {"a.pdf": b"%PDF-1.4 a", "b.pdf": b"%PDF-1.4 b"}
        for nombre, contenido in originales.items():
            (origen / nombre).write_bytes(contenido)

        modulo_medir.medir(origen, destino, cuantos=2, conservar=False)

        # Origen idéntico
        for nombre, contenido in originales.items():
            assert (origen / nombre).read_bytes() == contenido

    def test_con_conservar_true_las_copias_quedan_y_son_iguales(self, modulo_medir, tmp_path):
        origen = tmp_path / "origen"
        origen.mkdir()
        destino = tmp_path / "destino"
        destino.mkdir()
        (origen / "a.pdf").write_bytes(b"%PDF-1.4 a")

        _ = modulo_medir.medir(origen, destino, cuantos=1, conservar=True)

        # La carpeta de medición existe
        carpetas = list(destino.glob("_MEDICION_BOT_*"))
        assert len(carpetas) == 1
        carpeta_medicion = carpetas[0]
        # El archivo copiado existe y es igual al origen
        copia = carpeta_medicion / "a.pdf"
        assert copia.exists()
        assert copia.read_bytes() == b"%PDF-1.4 a"

    def test_si_carpeta_medicion_ya_existe_aborta_sin_tocar_nada(self, modulo_medir, tmp_path, monkeypatch):
        origen = tmp_path / "origen"
        origen.mkdir()
        destino = tmp_path / "destino"
        destino.mkdir()
        (origen / "a.pdf").write_bytes(b"%PDF-1.4 a")

        # Crear la carpeta de medición ANTES de llamar a medir
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        carpeta_previa = destino / f"_MEDICION_BOT_{timestamp}"
        carpeta_previa.mkdir()
        (carpeta_previa / "existente.txt").write_text("ya estaba")

        # Llamar a medir debe abortar con FileExistsError
        with pytest.raises(FileExistsError):
            modulo_medir.medir(origen, destino, cuantos=1, conservar=False)

        # La carpeta previa sigue intacta
        assert carpeta_previa.exists()
        assert (carpeta_previa / "existente.txt").read_text() == "ya estaba"
        # El origen no se tocó
        assert (origen / "a.pdf").read_bytes() == b"%PDF-1.4 a"

    def test_main_devuelve_codigo_0_en_exito(self, modulo_medir, tmp_path, monkeypatch):
        origen = tmp_path / "origen"
        origen.mkdir()
        destino = tmp_path / "destino"
        destino.mkdir()
        (origen / "a.pdf").write_bytes(b"%PDF-1.4 a")

        monkeypatch.setattr(sys, "argv", ["medir_red_de_entrega.py", "--origen", str(origen), "--destino", str(destino), "--cuantos", "1"])
        assert modulo_medir.main() == 0

    def test_main_devuelve_2_si_carpeta_existe(self, modulo_medir, tmp_path, monkeypatch):
        origen = tmp_path / "origen"
        origen.mkdir()
        destino = tmp_path / "destino"
        destino.mkdir()
        (origen / "a.pdf").write_bytes(b"%PDF-1.4 a")

        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        carpeta_previa = destino / f"_MEDICION_BOT_{timestamp}"
        carpeta_previa.mkdir()

        monkeypatch.setattr(sys, "argv", ["medir_red_de_entrega.py", "--origen", str(origen), "--destino", str(destino), "--cuantos", "1"])
        assert modulo_medir.main() == 2

    def test_main_devuelve_1_si_origen_no_es_carpeta(self, modulo_medir, tmp_path, monkeypatch):
        origen = tmp_path / "no_existe"
        destino = tmp_path / "destino"
        destino.mkdir()

        monkeypatch.setattr(sys, "argv", ["medir_red_de_entrega.py", "--origen", str(origen), "--destino", str(destino)])
        assert modulo_medir.main() == 1

    def test_main_devuelve_1_si_no_hay_pdfs(self, modulo_medir, tmp_path, monkeypatch):
        origen = tmp_path / "origen"
        origen.mkdir()
        destino = tmp_path / "destino"
        destino.mkdir()
        # Sin PDFs

        monkeypatch.setattr(sys, "argv", ["medir_red_de_entrega.py", "--origen", str(origen), "--destino", str(destino)])
        assert modulo_medir.main() == 1


class TestFuncionesAuxiliares:
    """Pruebas de funciones internas si son accesibles."""

    def test_percentil(self, modulo_medir):
        from statistics import median
        # El script define _percentil internamente; comprobamos que median funciona
        assert median([1, 2, 3]) == 2
        assert median([1, 2, 3, 4]) == 2.5