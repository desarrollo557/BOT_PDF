"""Lo que se importa de ``folders`` sigue existiendo mientras se parte en ``api/corrida/``.

``folders.py`` se parte por etapas (2026-12-09) y reexporta cada nombre que
saca: el código, los routers y las pruebas lo siguen pidiendo a ``folders``.
Esta prueba lee con ``ast`` todo ``backend/src`` y ``backend/tests`` y comprueba
que cada nombre que se importa de ``folders`` -- o de ``corrida.archivos`` --,
que se lee como ``folders.X`` o que se parchea con ``setattr(folders, "X", …)``
existe en el módulo. Un nombre que se movió sin reexportar falla aquí, con el
archivo y la línea que lo pide, y no a mitad de una corrida.

Recorrer cero archivos daría verde sin mirar nada: por eso se exige un mínimo
de archivos y de referencias encontradas.
"""

from __future__ import annotations

import ast
import importlib
import warnings
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "backend" / "src"
TESTS = REPO / "backend" / "tests"

FOLDERS = "resolutions.api.folders"
ARCHIVOS = "resolutions.api.corrida.archivos"


def _paquete_de(archivo: Path) -> str:
    """El paquete desde el que se resuelven los imports relativos del archivo."""
    try:
        partes = archivo.relative_to(SRC).with_suffix("").parts
    except ValueError:
        return ""
    return ".".join(partes[:-1])


def _absoluto(nodo: ast.ImportFrom, paquete: str) -> str:
    """El módulo de un ``from … import`` con sus puntos resueltos."""
    if not nodo.level:
        return nodo.module or ""
    base = paquete.split(".") if paquete else []
    if nodo.level > 1:
        base = base[: len(base) - (nodo.level - 1)]
    return ".".join([*base, *([nodo.module] if nodo.module else [])])


def referencias(codigo: str, paquete: str, objetivo: str) -> list[tuple[str, int]]:
    """Cada nombre que este código pide al módulo ``objetivo``, con su línea."""
    with warnings.catch_warnings():
        # Un «\S» suelto en un docstring ajeno no es asunto de esta prueba.
        warnings.simplefilter("ignore", SyntaxWarning)
        arbol = ast.parse(codigo)
    alias: set[str] = set()
    encontradas: list[tuple[str, int]] = []
    padre, _, hoja = objetivo.rpartition(".")
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.ImportFrom):
            modulo = _absoluto(nodo, paquete)
            for nombre in nodo.names:
                if modulo == objetivo and nombre.name != "*":
                    encontradas.append((nombre.name, nodo.lineno))
                elif modulo == padre and nombre.name == hoja:
                    alias.add(nombre.asname or nombre.name)
        elif isinstance(nodo, ast.Import):
            for nombre in nodo.names:
                if nombre.name == objetivo and nombre.asname:
                    alias.add(nombre.asname)
    if not alias:
        return encontradas
    for nodo in ast.walk(arbol):
        if (
            isinstance(nodo, ast.Attribute)
            and isinstance(nodo.value, ast.Name)
            and nodo.value.id in alias
        ):
            encontradas.append((nodo.attr, nodo.lineno))
        elif (
            isinstance(nodo, ast.Call)
            and isinstance(nodo.func, ast.Attribute)
            and nodo.func.attr in {"setattr", "delattr"}
            and len(nodo.args) >= 2
            and isinstance(nodo.args[0], ast.Name)
            and nodo.args[0].id in alias
            and isinstance(nodo.args[1], ast.Constant)
            and isinstance(nodo.args[1].value, str)
        ):
            encontradas.append((nodo.args[1].value, nodo.lineno))
    return encontradas


def _archivos() -> list[Path]:
    return sorted(
        p
        for raiz in (SRC, TESTS)
        for p in raiz.rglob("*.py")
        if "__pycache__" not in p.parts
    )


def _faltantes(objetivo: str) -> tuple[list[str], int]:
    modulo = importlib.import_module(objetivo)
    propio = Path(modulo.__file__).resolve()
    faltan: list[str] = []
    vistas = 0
    for archivo in _archivos():
        if archivo.resolve() == propio:
            continue
        for nombre, linea in referencias(
            archivo.read_text(encoding="utf-8"), _paquete_de(archivo), objetivo
        ):
            vistas += 1
            if not hasattr(modulo, nombre):
                faltan.append(f"{nombre}  ({archivo.relative_to(REPO)}:{linea})")
    return faltan, vistas


def test_se_recorre_el_codigo_de_verdad():
    """Sin esto, una ruta mal puesta recorre cero archivos y todo sale en verde."""
    assert len(_archivos()) > 200


@pytest.mark.parametrize(("objetivo", "minimo"), [(FOLDERS, 100), (ARCHIVOS, 10)])
def test_cada_nombre_que_se_pide_existe(objetivo: str, minimo: int):
    faltan, vistas = _faltantes(objetivo)
    assert vistas >= minimo, f"sólo {vistas} referencias a {objetivo}: ¿se recorre bien?"
    assert not faltan, f"se piden a {objetivo} y no existen:\n  " + "\n  ".join(faltan)


class TestLasReferenciasSeEncuentran:
    """El lector de ``ast`` ve cada forma en que se pide un nombre."""

    def test_from_absoluto_y_relativo(self):
        assert referencias("from resolutions.api.folders import A, _b", "x", FOLDERS) == [
            ("A", 1),
            ("_b", 1),
        ]
        assert referencias("from .folders import C", "resolutions.api", FOLDERS) == [("C", 1)]
        assert referencias("from ..folders import D", "resolutions.api.routers", FOLDERS) == [
            ("D", 1)
        ]
        assert referencias("from .folders import C", "resolutions.otro", FOLDERS) == []

    def test_atributo_y_parche_sobre_el_alias(self):
        codigo = (
            "from resolutions.api import folders\n"
            "folders.ESPERA\n"
            "monkeypatch.setattr(folders, 'COPIA', None)\n"
        )
        nombres = {n for n, _ in referencias(codigo, "", FOLDERS)}
        assert {"ESPERA", "COPIA"} <= nombres

    def test_alias_con_otro_nombre(self):
        codigo = "from resolutions.api.corrida import archivos as disco\ndisco._copiar\n"
        assert referencias(codigo, "", ARCHIVOS) == [("_copiar", 2)]

    def test_una_variable_que_se_llama_igual_no_cuenta(self):
        assert referencias("folders = []\nfolders.append(1)\n", "", FOLDERS) == []

    def test_un_nombre_que_falta_se_ve(self, monkeypatch):
        import resolutions.api.folders as folders

        monkeypatch.delattr(folders, "FolderRunner")
        faltan, _ = _faltantes(FOLDERS)
        assert any(f.startswith("FolderRunner") for f in faltan)
