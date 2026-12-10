"""Pruebas de caracterización de la E/S de la corrida (api/corrida/archivos.py).

Fija el comportamiento actual de cada función con tmp_path (disco local).
No cambia nada: sólo observa y documenta lo que el código HACE HOY.
"""

from __future__ import annotations

import errno
import os

import pytest

from resolutions.api.corrida import archivos as disco


class TestUniquePath:
    """unique_path: nombre libre; con el nombre tomado da «x (2).pdf», luego «x (3).pdf»; nunca devuelve una ruta existente."""

    def test_nombre_libre_devuelve_ruta_directa(self, tmp_path):
        destino = tmp_path / "archivo.pdf"
        assert disco.unique_path(tmp_path, "archivo.pdf") == destino
        assert not destino.exists()

    def test_nombre_tomado_da_siguiente_indice(self, tmp_path):
        (tmp_path / "archivo.pdf").write_bytes(b"contenido 1")
        r = disco.unique_path(tmp_path, "archivo.pdf")
        assert r.name == "archivo (2).pdf"
        assert r.parent == tmp_path

    def test_varios_tomados_incrementa_indice(self, tmp_path):
        (tmp_path / "archivo.pdf").write_bytes(b"1")
        (tmp_path / "archivo (2).pdf").write_bytes(b"2")
        r = disco.unique_path(tmp_path, "archivo.pdf")
        assert r.name == "archivo (3).pdf"

    def test_limite_1000_usa_uuid(self, tmp_path):
        for i in range(1, 1000):
            nombre = "archivo.pdf" if i == 1 else f"archivo ({i}).pdf"
            (tmp_path / nombre).write_bytes(b"x")
        r = disco.unique_path(tmp_path, "archivo.pdf")
        # Debe usar UUID cuando se agotan los índices: formato "archivo (uuid).pdf"
        assert r.name.startswith("archivo (")
        assert r.name.endswith(").pdf")
        # El UUID son 8 hex entre paréntesis
        # r.name = "archivo (XXXXXXXX).pdf" -> UUID está en [9:-4]
        uuid_con_paren = r.name[9:-4]  # incluye el paréntesis de cierre
        assert len(uuid_con_paren) == 9  # 8 hex + ")"
        uuid = uuid_con_paren[:-1]
        assert len(uuid) == 8
        assert all(c in "0123456789abcdef" for c in uuid)


class TestListado:
    """_listado: carpeta inexistente → {}; con archivos y subcarpetas devuelve nombre → DirEntry; estricto=True en inexistente → devuelve {} (solo OSError no FileNotFoundError sube)."""

    def test_carpeta_inexistente_devuelve_vacio(self, tmp_path):
        resultado = disco._listado(tmp_path / "no_existe")
        assert resultado == {}

    def test_carpeta_con_archivos_y_subcarpetas(self, tmp_path):
        (tmp_path / "a.txt").write_text("a")
        (tmp_path / "b.pdf").write_bytes(b"%PDF")
        (tmp_path / "sub").mkdir()
        (tmp_path / "sub" / "c.txt").write_text("c")

        resultado = disco._listado(tmp_path)

        assert set(resultado.keys()) == {"a.txt", "b.pdf", "sub"}
        # DirEntry con is_file/is_dir correctos
        assert resultado["a.txt"].is_file() and not resultado["a.txt"].is_dir()
        assert resultado["b.pdf"].is_file() and not resultado["b.pdf"].is_dir()
        assert resultado["sub"].is_dir() and not resultado["sub"].is_file()

    def test_estricto_true_en_inexistente_devuelve_vacio(self, tmp_path):
        # FileNotFoundError se traga y devuelve {}; solo otros OSError suben con estricto=True
        resultado = disco._listado(tmp_path / "no_existe", estricto=True)
        assert resultado == {}

    def test_estricto_false_en_inexistente_devuelve_vacio(self, tmp_path):
        resultado = disco._listado(tmp_path / "no_existe", estricto=False)
        assert resultado == {}

    def test_error_os_no_fileNotFound_sube_si_estricto(self, tmp_path, monkeypatch):
        # Simular PermissionError
        def fallar(*_a, **_k):
            raise PermissionError("acceso denegado")

        monkeypatch.setattr(os, "scandir", fallar)
        with pytest.raises(PermissionError):
            disco._listado(tmp_path, estricto=True)

    def test_error_os_no_fileNotFound_devuelve_vacio_si_no_estricto(self, tmp_path, monkeypatch):
        def fallar(*_a, **_k):
            raise PermissionError("acceso denegado")

        monkeypatch.setattr(os, "scandir", fallar)
        resultado = disco._listado(tmp_path, estricto=False)
        assert resultado == {}


class TestParcialDe:
    """_parcial_de: el «.part» queda en la misma carpeta que el destino; dos llamadas seguidas dan nombres distintos."""

    def test_part_en_misma_carpeta(self, tmp_path):
        destino = tmp_path / "archivo.pdf"
        parcial = disco._parcial_de(destino)
        assert parcial.parent == destino.parent
        assert parcial.name.endswith(".part")

    def test_dos_llamadas_dan_nombres_distintos(self, tmp_path):
        destino = tmp_path / "archivo.pdf"
        p1 = disco._parcial_de(destino)
        p2 = disco._parcial_de(destino)
        # La marca UUID debe ser distinta
        assert p1 != p2
        assert p1.name.endswith(".part")
        assert p2.name.endswith(".part")

    def test_nombre_tiene_formato_nombre_marca_part(self, tmp_path):
        destino = tmp_path / "archivo.pdf"
        parcial = disco._parcial_de(destino)
        # formato: archivo.pdf.<8 hex>.part → 4 partes al split por "."
        partes = parcial.name.split(".")
        assert partes[0] == "archivo"
        assert partes[1] == "pdf"
        assert len(partes[2]) == 8
        assert all(c in "0123456789abcdef" for c in partes[2])
        assert partes[3] == "part"

    def test_ruta_larga_en_windows_usa_nombre_corto(self, tmp_path, monkeypatch):
        monkeypatch.setattr(os, "name", "nt", raising=False)
        # Nombre que hace que la ruta pase de 259 caracteres
        nombre_largo = "a" * 250
        destino = tmp_path / f"{nombre_largo}.pdf"
        parcial = disco._parcial_de(destino)
        # Debe usar formato .<marca>.part
        assert parcial.name.startswith(".")
        assert parcial.name.endswith(".part")
        # Y la ruta total no pasa de LARGO_DE_RUTA_EN_WINDOWS (259)
        assert len(str(parcial)) <= disco.LARGO_DE_RUTA_EN_WINDOWS


class TestPorLoLargoYConstantes:
    """_por_lo_largo y las constantes LARGO_DE_RUTA_EN_WINDOWS (259) / LARGO_DE_CARPETA_EN_WINDOWS (247)."""

    def test_constantes_tienen_valores_esperados(self):
        assert disco.LARGO_DE_RUTA_EN_WINDOWS == 259
        assert disco.LARGO_DE_CARPETA_EN_WINDOWS == 247

    def test_por_lo_largo_devuelve_none_si_no_es_windows(self, tmp_path, monkeypatch):
        monkeypatch.setattr(os, "name", "posix", raising=False)
        error = OSError("algo")
        assert disco._por_lo_largo(error, tmp_path / "a.pdf") is None

    def test_por_lo_largo_devuelve_none_si_no_es_oserror(self, tmp_path):
        error = ValueError("algo")
        assert disco._por_lo_largo(error, tmp_path / "a.pdf") is None

    def test_por_lo_largo_devuelve_none_si_es_permissionerror(self, tmp_path):
        error = PermissionError("acceso denegado")
        assert disco._por_lo_largo(error, tmp_path / "a.pdf") is None

    def test_por_lo_largo_winerror_206_devuelve_mensaje(self, tmp_path, monkeypatch):
        # El mensaje es de Windows: también en la CI de Linux.
        monkeypatch.setattr(os, "name", "nt", raising=False)
        error = OSError("nombre demasiado largo")
        error.winerror = 206
        error.filename = str(tmp_path / "a.pdf")
        msg = disco._por_lo_largo(error, tmp_path / "a.pdf")
        assert msg is not None
        assert "259" in msg
        assert "rutas largas activadas" in msg

    def test_por_lo_largo_enametoolong_devuelve_mensaje(self, tmp_path, monkeypatch):
        # El mensaje es de Windows: también en la CI de Linux.
        monkeypatch.setattr(os, "name", "nt", raising=False)
        error = OSError("nombre demasiado largo")
        error.errno = errno.ENAMETOOLONG
        error.filename = str(tmp_path / "a.pdf")
        msg = disco._por_lo_largo(error, tmp_path / "a.pdf")
        assert msg is not None

    def test_por_lo_largo_filenotfound_si_ruta_cabe_devuelve_none(self, tmp_path, monkeypatch):
        # El mensaje es de Windows: también en la CI de Linux.
        monkeypatch.setattr(os, "name", "nt", raising=False)
        error = FileNotFoundError("no existe")
        error.filename = str(tmp_path / "a.pdf")
        # La ruta cabe en el límite
        msg = disco._por_lo_largo(error, tmp_path / "a.pdf")
        assert msg is None

    def test_por_lo_largo_filenotfound_si_ruta_no_cabe_devuelve_mensaje(self, tmp_path, monkeypatch):
        # El mensaje es de Windows: también en la CI de Linux.
        monkeypatch.setattr(os, "name", "nt", raising=False)
        error = FileNotFoundError("no existe")
        ruta_larga = tmp_path / ("a" * 260)
        error.filename = str(ruta_larga)
        msg = disco._por_lo_largo(error, ruta_larga)
        assert msg is not None


class TestCopiarYCopiarDirecto:
    """_copiar y _copiar_directo: copian los mismos bytes; _copiar_directo con nombre ya tomado (siguiente libre o FileExistsError) y con encima_de; ningún «.part» queda al terminar bien."""

    def test_copiar_copia_bytes_iguales(self, tmp_path):
        origen = tmp_path / "origen.pdf"
        origen.write_bytes(b"%PDF-1.4 contenido de prueba")
        destino_dir = tmp_path / "destino"
        destino_dir.mkdir()
        destino = destino_dir / "copia.pdf"

        disco._copiar(origen, destino)

        assert destino.read_bytes() == b"%PDF-1.4 contenido de prueba"
        # No queda .part
        assert not list(tmp_path.rglob("*.part"))

    def test_copiar_con_medir_recibe_tamano_y_tiempos(self, tmp_path):
        origen = tmp_path / "origen.pdf"
        origen.write_bytes(b"%PDF-1.4 " + b"x" * 1000)
        destino_dir = tmp_path / "destino"
        destino_dir.mkdir()
        destino = destino_dir / "copia.pdf"
        mediciones = []

        def medir(tamano, inicio, fin):
            mediciones.append((tamano, inicio, fin))

        disco._copiar(origen, destino, medir)

        assert len(mediciones) == 1
        tamano, ini, fin = mediciones[0]
        assert tamano == origen.stat().st_size
        assert fin >= ini

    def test_copiar_directo_copia_bytes_iguales(self, tmp_path):
        origen = tmp_path / "origen.pdf"
        origen.write_bytes(b"%PDF-1.4 directo")
        carpeta = tmp_path / "destino"
        carpeta.mkdir()

        ruta, tamano = disco._copiar_directo(origen, carpeta, "copia.pdf")

        assert ruta.read_bytes() == b"%PDF-1.4 directo"
        assert tamano == len(b"%PDF-1.4 directo")
        assert ruta == carpeta / "copia.pdf"

    def test_copiar_directo_nombre_tomado_usa_unique_path(self, tmp_path):
        origen = tmp_path / "origen.pdf"
        origen.write_bytes(b"1")
        carpeta = tmp_path / "destino"
        carpeta.mkdir()
        (carpeta / "copia.pdf").write_bytes(b"existente")

        ruta, _ = disco._copiar_directo(origen, carpeta, "copia.pdf")

        assert ruta.name == "copia (2).pdf"
        assert ruta.read_bytes() == b"1"

    def test_copiar_directo_encima_de_reescribe_archivo(self, tmp_path):
        origen = tmp_path / "origen.pdf"
        origen.write_bytes(b"nuevo contenido")
        carpeta = tmp_path / "destino"
        carpeta.mkdir()
        existente = carpeta / "copia.pdf"
        existente.write_bytes(b"viejo")

        ruta, tamano = disco._copiar_directo(origen, carpeta, "copia.pdf", encima_de=existente)

        assert ruta == existente
        assert ruta.read_bytes() == b"nuevo contenido"
        assert tamano == len(b"nuevo contenido")

    def test_copiar_directo_sin_archivos_part_al_terminar(self, tmp_path):
        origen = tmp_path / "origen.pdf"
        origen.write_bytes(b"%PDF-1.4")
        carpeta = tmp_path / "destino"
        carpeta.mkdir()

        disco._copiar_directo(origen, carpeta, "copia.pdf")

        assert not list(tmp_path.rglob("*.part"))

    def test_copiar_directo_tres_intentos_encuentra_nombre_libre(self, tmp_path):
        """Con 3 archivos existentes, _copiar_directo reintenta y encuentra el siguiente libre (copia (4).pdf)."""
        origen = tmp_path / "origen.pdf"
        origen.write_bytes(b"x")
        carpeta = tmp_path / "destino"
        carpeta.mkdir()
        # Llenar con 3 archivos: copia.pdf, copia (2).pdf, copia (3).pdf
        for i in range(1, 4):
            nombre = "copia.pdf" if i == 1 else f"copia ({i}).pdf"
            (carpeta / nombre).write_bytes(b"x")

        # El 1er intento falla, unique_path da "copia (4).pdf", 2º intento lo usa y sale bien
        ruta, _ = disco._copiar_directo(origen, carpeta, "copia.pdf")
        assert ruta.name == "copia (4).pdf"
        assert ruta.read_bytes() == b"x"


class TestMover:
    """_mover: mueve; si el destino existe, lo reemplaza (os.replace)."""

    def test_mover_mueve_archivo(self, tmp_path):
        origen = tmp_path / "origen.pdf"
        origen.write_bytes(b"contenido")
        destino = tmp_path / "destino.pdf"

        disco._mover(origen, destino)

        assert not origen.exists()
        assert destino.read_bytes() == b"contenido"

    def test_mover_si_destino_existe_lo_reemplaza(self, tmp_path):
        origen = tmp_path / "origen.pdf"
        origen.write_bytes(b"nuevo")
        destino = tmp_path / "destino.pdf"
        destino.write_bytes(b"viejo")

        # os.replace reemplaza el destino
        disco._mover(origen, destino)

        assert not origen.exists()
        assert destino.read_bytes() == b"nuevo"


class TestReintentarSiEstaEnUso:
    """_reintentar_si_esta_en_uso y _en_uso_al_escribir: con monkeypatch ESPERAS_SI_ESTA_EN_USO=(0.0, 0.0), una escritura que falla dos veces con PermissionError y luego sale, sale; una que siempre falla, sube el error tras agotar los intentos (cuenta los intentos)."""

    def test_falla_dos_veces_luego_sale(self, tmp_path, monkeypatch):
        monkeypatch.setattr(disco, "ESPERAS_SI_ESTA_EN_USO", (0.0, 0.0))
        intentos = []

        def escribir():
            intentos.append(1)
            if len(intentos) <= 2:
                raise PermissionError(errno.EACCES, "archivo en uso", "test.pdf")

        disco._reintentar_si_esta_en_uso(escribir)
        assert len(intentos) == 3  # 2 fallos + 1 éxito

    def test_siempre_falla_sube_error_y_agota_intentos(self, tmp_path, monkeypatch):
        monkeypatch.setattr(disco, "ESPERAS_SI_ESTA_EN_USO", (0.0, 0.0))
        intentos = []

        def escribir():
            intentos.append(1)
            raise PermissionError(errno.EACCES, "archivo en uso", "test.pdf")

        with pytest.raises(PermissionError):
            disco._reintentar_si_esta_en_uso(escribir)
        # 2 esperas + 1 intento final = 3 intentos
        assert len(intentos) == 3

    def test_error_no_es_en_uso_sube_inmediato(self, tmp_path, monkeypatch):
        monkeypatch.setattr(disco, "ESPERAS_SI_ESTA_EN_USO", (0.0, 0.0))
        intentos = []

        def escribir():
            intentos.append(1)
            raise OSError("otro error")

        with pytest.raises(OSError, match="otro error"):
            disco._reintentar_si_esta_en_uso(escribir)
        assert len(intentos) == 1


class TestEsperarAQueTermineDeCopiarse:
    """_esperar_a_que_termine_de_copiarse: con SEGUNDOS_DE_CALMA a 0 devuelve la huella de un archivo quieto."""

    def test_archivo_quieto_devuelve_huella(self, tmp_path, monkeypatch):
        monkeypatch.setattr(disco, "SEGUNDOS_DE_CALMA", 0.0)
        archivo = tmp_path / "archivo.pdf"
        archivo.write_bytes(b"%PDF-1.4 contenido")

        huella = disco._esperar_a_que_termine_de_copiarse(archivo)

        assert huella is not None
        tamano, mtime = huella
        assert tamano == len(b"%PDF-1.4 contenido")
        assert isinstance(mtime, int)

    def test_archivo_inexistente_devuelve_none(self, tmp_path, monkeypatch):
        monkeypatch.setattr(disco, "SEGUNDOS_DE_CALMA", 0.0)
        huella = disco._esperar_a_que_termine_de_copiarse(tmp_path / "no_existe.pdf")
        assert huella is None

    def test_archivo_en_red_devuelve_none(self, tmp_path, monkeypatch):
        monkeypatch.setattr(disco.red_smb, "por_smb", lambda _r: True)
        huella = disco._esperar_a_que_termine_de_copiarse(tmp_path / "archivo.pdf")
        assert huella is None