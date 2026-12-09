"""Las rutas de la corrida de carpeta: dónde cae cada PDF en el destino, su constancia y su índice.

Salió de ``api/folders.py`` el 2026-12-09 sin cambiar nada (la partición por
etapas): ``FolderRunner`` la hereda, y quien la usaba desde ``folders`` sigue igual.
"""

from __future__ import annotations

from pathlib import Path

from .. import constancia as constancias
from ..jobs import Job
from .carpetas_de_la_corrida import SUFIJO_DE_LA_CORRIDA
from .modelo import FolderRun


class RutasDeLaCorrida:
    """Rutas relativas, carpetas espejo y nombres de la constancia y del índice: sin E/S de red."""

    def _ruta_de_la_constancia(self, run: FolderRun, path: Path, *, actas: bool) -> Path:
        """Dónde va la constancia de un PDF: en su carpeta, o la de sus actas en el espejo."""
        if actas:
            return self._espejo(run, path) / constancias.CARPETA_DE_ACTAS / f"{path.name}.json"
        return self._output_dir(run, path) / self._nombre_de_la_constancia(run, path)

    @staticmethod
    def _clave_del_indice(run: FolderRun, origin: Path, carpeta: Path) -> str:
        """El nombre de la hoja de su índice en el libro general: el UPD."""
        return origin.stem if RutasDeLaCorrida._plana(run) else carpeta.name

    @staticmethod
    def _relative(run: FolderRun, path: Path) -> Path:
        """La ruta del PDF vista desde la carpeta de origen.

        Es lo que se enseña y lo que se replica en el destino: con cien carpetas
        hay cien archivos que se llaman igual, y "documento.pdf" a secas no dice
        de cuál de ellas salió.
        """
        try:
            return path.relative_to(run.source)
        except ValueError:
            return Path(path.name)

    @staticmethod
    def _relativa_al_destino(run: FolderRun, carpeta: Path) -> str:
        try:
            return str(carpeta.relative_to(run.destination))
        except ValueError:
            return str(carpeta)

    @staticmethod
    def _destino_relativo(run: FolderRun, job: Job) -> str:
        """Dónde quedó lo de un PDF, desde la raíz del destino: «108C000033/UPD2326299»."""
        try:
            return str(RutasDeLaCorrida._output_dir(run, Path(job.source)).relative_to(run.destination))
        except ValueError:
            return str(job.destination or "")

    @staticmethod
    def _plana(run: FolderRun) -> bool:
        """Si la entrega va directa en la carpeta de la caja, sin subcarpeta por PDF.

        Lo pidió el operador el 2026-10-21 para la caja de correspondencia:
        «DESTINO\\210847» con lo de cada UPD dentro, no «DESTINO\\210847\\UPD…».
        De 30 003 cajas de MAGANGUE, 6 266 traen dos o tres UPD, así que todo lo
        de un PDF lleva su UPD delante (`_prefijo`) y nunca pisa lo de otro.
        Las demás habilidades siguen con su carpeta por PDF.
        """
        return str(run.task) == "segment"

    @staticmethod
    def _prefijo(run: FolderRun, origin: Path) -> str:
        """Lo que va delante de cada archivo de un PDF en una entrega plana: «UPD2998726_»."""
        return f"{origin.stem}_" if RutasDeLaCorrida._plana(run) else ""

    @staticmethod
    def _nombre_de_la_constancia(run: FolderRun, origin: Path) -> str:
        """La constancia de un PDF: una por PDF también en la carpeta compartida de su caja."""
        if RutasDeLaCorrida._plana(run):
            return f"{Path(constancias.NOMBRE).stem}-{origin.stem}.json"
        return constancias.NOMBRE

    @staticmethod
    def _nombre_del_indice(run: FolderRun, origin: Path, nombre: str) -> str:
        """«00.INDICE ELECTRONICO UPD2998726.xlsx» en una entrega plana; tal cual si no."""
        if RutasDeLaCorrida._plana(run):
            hoja = Path(nombre)
            return f"{hoja.stem} {origin.stem}{hoja.suffix}"
        return nombre

    @staticmethod
    def _output_dir(run: FolderRun, origin: Path, job: Job | None = None) -> Path:
        """Dónde caen los PDF que salen de un documento de origen.

        Una carpeta por documento, dentro de la carpeta de la que salió:

            DESTINO / 108C000094 / 5825181 / 01_DERECHO-DE-PETICION.pdf

        Los dos niveles hacen falta y por motivos distintos. El de la carpeta,
        porque el archivo se entrega en cajas y cincuenta cajas no caben en un
        montón. El del documento, porque dentro de una caja hay doscientos PDF y
        **todos** producen un "01_...": aplanarlos serían ciento noventa y
        nueve "(2)", "(3)", "(4)" hasta el tope de mil, y a partir de ahí
        archivos que se pierden sin decirlo.

        El segundo nivel se llama **como el PDF de origen** -- «UPD2320047» --,
        siempre. Se llamó con el NIC cuando el expediente lo traía, y el
        operador lo corrigió el 2026-10-13: el destino salía mezclado -- unas
        carpetas «UPD…» y otras «1012408» -- y la caja se busca por su UPD, que
        es también el nombre del expediente en su Índice Electrónico.

        Con el destino de la corrida («<elegida> - PROCESADO») es el espejo de
        la fuente con una carpeta por libro, el árbol que eligió el operador el
        2026-11-27 viendo los dos («lo deje como está en la fuente, pero
        dividido»): la misma ruta que ``_espejo`` más el nombre del PDF, igual
        que dejan sus libros las actas y las historias (``document_folder``).
        Lo fija ``test_entrega_espejo_por_libro.py``.
        """
        relativa = RutasDeLaCorrida._relative(run, origin)
        if RutasDeLaCorrida._plana(run):
            # La caja de correspondencia, plana: la carpeta de la caja.
            return run.destination / relativa.parent
        return run.destination / relativa.parent / relativa.stem

    @staticmethod
    def _raiz(run: FolderRun) -> str:
        """El nombre de la carpeta elegida como fuente, que abre el espejo en el destino."""
        return run.source.name or "RAIZ"

    @staticmethod
    def _en_destino(run: FolderRun, carpeta: str) -> Path:
        """Dónde está en el disco la carpeta ``carpeta`` -- «14. ENFERMERIA…\\CAJA 00C003277» -- de la corrida.

        Si el destino ya es la carpeta de la corrida, «14. ENFERMERIA 3277-3283 P
        - PROCESADO», el nombre de la elegida no se repite dentro de ella: el
        operador pidió el 2026-10-30, para todo el software, «DESTINO\\<carpeta>
        - PROCESADO\\<caja>\\<UPD>» y nada más (ver ``destino_de_la_corrida``).
        Igual si es una entrega anterior de la misma carpeta con otro nombre,
        «MAGANGUE PROCESADO» (``FolderRun.en_su_carpeta``).
        """
        raiz = RutasDeLaCorrida._raiz(run)
        partes = RutasDeLaCorrida._partes(carpeta)
        if RutasDeLaCorrida._quita_la_raiz(run) and partes and partes[0] == raiz:
            return run.destination.joinpath(*partes[1:])
        return run.destination.joinpath(*partes)

    @staticmethod
    def _partes(carpeta: str) -> tuple[str, ...]:
        """Las carpetas de ``carpeta``, venga con la barra de Windows o con la de Linux.

        Una entrega empezada en Windows y seguida en Docker (Linux) trae sus
        carpetas como «MAGANGUE\\7720382». En Linux la barra invertida no
        separa: salía una carpeta con la barra en el nombre, y la clave de
        ``_carpeta_canonica`` con la elegida dos veces (la suite en Linux,
        como la CI, 2026-11-10). En Windows las dos barras ya separaban.
        """
        return Path(carpeta.replace("\\", "/")).parts

    @staticmethod
    def _quita_la_raiz(run: FolderRun) -> bool:
        """Si el destino ya es la carpeta de la corrida y el nombre de la elegida no se repite dentro."""
        return run.en_su_carpeta or run.destination.name == f"{RutasDeLaCorrida._raiz(run)}{SUFIJO_DE_LA_CORRIDA}"

    @staticmethod
    def _carpeta_canonica(run: FolderRun, carpeta: str) -> str:
        """La clave de una carpeta del destino, la misma la anote quien la anote.

        Las actas la anotan desde la elegida -- «18-RESOLUCIONES INTERNAS Y ACTAS
        3303\\00C003303» -- y las filas que trae hechas otra habilidad, desde el
        destino -- «00C003303» --. Si el destino es la carpeta de la corrida, las
        dos son la misma carpeta en el disco (``_en_destino``) y, con dos claves,
        se escribían dos FUID en el mismo archivo: el segundo pisaba al primero,
        y a la 3303 le faltaban sus 10 actas de consejo en el suyo (2026-11-05).
        Con la elegida delante, una sola clave y un solo FUID con todas.
        """
        if not carpeta or not RutasDeLaCorrida._quita_la_raiz(run):
            return carpeta
        raiz = RutasDeLaCorrida._raiz(run)
        partes = RutasDeLaCorrida._partes(carpeta)
        if partes and partes[0] == raiz:
            # Con la barra del sistema: «3303\\00C003303» escrita en Windows y
            # «3303/00C003303» calculada en Linux son una sola clave, un solo FUID.
            return str(Path(*partes))
        return str(Path(raiz, *partes))

    def _carpeta_de(self, run: FolderRun, origin: Path) -> str:
        """La carpeta de un PDF vista desde la raíz: «00C003284\\UPD3859772»."""
        return str(Path(self._raiz(run)) / self._relative(run, origin).parent)

    def _espejo(self, run: FolderRun, origin: Path) -> Path:
        """Dónde va en el destino lo de este PDF: la misma ruta que tiene en la fuente.

        ``FUENTE\\00C003284\\UPD3859772\\libro.pdf`` deja lo suyo en
        ``DESTINO\\00C003284\\UPD3859772\\``: el destino es un espejo de la
        fuente, con la carpeta elegida delante y el trabajo hecho dentro.
        """
        return self._en_destino(run, self._carpeta_de(run, origin))
