"""El HTR local: kraken con PP-OCRv6, gratis y en el equipo, y la verificación contra los píxeles (2026-12-02).

La tercera familia de lectores de manuscritos (``consenso_de_lectores.FAMILIA_HTR``).
Medido en 32 hojas de la carpeta 13 (2026-11-30): solo acierta poco -- 50-55 %
en el número --, pero lee letra por letra, sin modelo de lenguaje, y no cambia
un apellido raro por uno común. Por eso:

* como **tercer votante** desempata justo donde el OCR y la visión discrepan
  (los nombres subieron de 74 a 81 % con él);
* y, sobre todo, su **matriz CTC** -- la probabilidad de cada carácter en cada
  columna del renglón -- deja **puntuar cualquier candidata** contra la imagen
  (``HojaDelHtr.posteriores``): la verificación que confirma o desmiente lo que
  dijo un modelo de lenguaje.

kraken, torch y numpy son opcionales: sin ellos ``disponible`` es falso y la
hoja se lee con las otras familias, como antes. Un fallo del HTR nunca tumba la
hoja: deja la hoja sin esta familia y se anota.

Las cuentas del CTC son las de ``domain/ctc.py`` -- la referencia en Python
puro --, aquí vectorizadas con numpy: un renglón de 800 columnas se puntúa en
milisegundos.
"""

from __future__ import annotations

import io
import logging
import os
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ..domain.ctc import codificar
from ..domain.ctc import posteriores as repartir

logger = logging.getLogger(__name__)

#: Dónde se buscan los modelos: el de la imagen y los adoptados por el bot.
DIRECTORIO_DE_MODELOS = Path(os.environ.get("RESOLUTIONS_MODELOS_HTR", "/data/modelos/htr"))
#: El modelo general: PP-OCRv6 small (zenodo 10.5281/zenodo.21788405), que vota
#: igual que el medium y lee la hoja en 26 s frente a 61 s (medido 2026-11-30).
MODELO_GENERAL = "ppocrv6-small.safetensors"


def _numpy():
    import numpy

    return numpy


def ctc_logp(matriz, etiquetas: Sequence[int], blanco: int = 0) -> float:
    """log P(etiquetas | matriz) con numpy: la misma cuenta que ``domain.ctc.puntuar``."""
    np = _numpy()
    if not etiquetas:
        return float(matriz[:, blanco].sum())
    ext = [blanco]
    for etiqueta in etiquetas:
        ext += [etiqueta, blanco]
    ext = np.array(ext)
    estados = len(ext)
    emision = matriz[:, ext].astype(np.float64)
    permite = np.zeros(estados, bool)
    permite[2:] = (ext[2:] != blanco) & (ext[2:] != ext[:-2])
    alfa = np.full(estados, -np.inf)
    alfa[0] = emision[0, 0]
    alfa[1] = emision[0, 1]
    menos = np.array([-np.inf])
    for t in range(1, matriz.shape[0]):
        uno = np.concatenate((menos, alfa[:-1]))
        dos = np.concatenate((menos, menos, alfa[:-2]))
        dos[~permite] = -np.inf
        alfa = np.logaddexp(np.logaddexp(alfa, uno), dos) + emision[t]
    return float(np.logaddexp(alfa[-1], alfa[-2]))


def ctc_logp_dentro(matriz, etiquetas: Sequence[int], blanco: int = 0) -> float:
    """log P de que el texto esté en algún sitio del renglón: la de ``domain.ctc.puntuar_dentro``."""
    np = _numpy()
    if not etiquetas:
        return 0.0
    ext = [blanco]
    for etiqueta in etiquetas:
        ext += [etiqueta, blanco]
    ext = np.array(ext)
    estados = len(ext)
    emision = matriz[:, ext].astype(np.float64)
    permite = np.zeros(estados, bool)
    permite[2:] = (ext[2:] != blanco) & (ext[2:] != ext[:-2])
    alfa = np.full(estados, -np.inf)
    alfa[0] = emision[0, 0]
    alfa[1] = emision[0, 1]
    total = np.logaddexp(alfa[-1], alfa[-2])
    menos = np.array([-np.inf])
    for t in range(1, matriz.shape[0]):
        uno = np.concatenate((menos, alfa[:-1]))
        dos = np.concatenate((menos, menos, alfa[:-2]))
        dos[~permite] = -np.inf
        suma = np.logaddexp(np.logaddexp(alfa, uno), dos)
        suma[:2] = np.logaddexp(suma[:2], 0.0)
        alfa = suma + emision[t]
        total = np.logaddexp(total, np.logaddexp(alfa[-1], alfa[-2]))
    return float(total)


@dataclass(frozen=True)
class HojaDelHtr:
    """Lo que el HTR leyó de una hoja: el texto de cada renglón, su caja y su matriz CTC."""

    renglones: tuple[str, ...]
    #: (x0, y0, x1, y1) de cada renglón, en fracciones de la hoja.
    cajas: tuple[tuple[float, float, float, float], ...]
    #: La matriz de cada renglón (columnas × clases, en log), o None si no se leyó.
    matrices: tuple[object | None, ...]
    #: carácter -> clase del modelo; el blanco es la 0.
    alfabeto: dict[str, int]

    @property
    def texto(self) -> str:
        return "\n".join(self.renglones)

    def posteriores(self, renglon: int, variantes: Sequence[str]) -> list[float] | None:
        """Lo que la imagen del renglón apoya cada variante del renglón entero, repartido entre ellas.

        ``None`` si el renglón no tiene matriz o ninguna variante se puede escribir
        con las letras del modelo. Una variante que no se puede escribir recibe 0.
        """
        if not 0 <= renglon < len(self.matrices) or self.matrices[renglon] is None:
            return None
        matriz = self.matrices[renglon]
        puntos: list[float] = []
        validas = 0
        for variante in variantes:
            etiquetas = codificar(variante, self.alfabeto)
            if etiquetas is None:
                puntos.append(float("-inf"))
                continue
            validas += 1
            puntos.append(ctc_logp(matriz, etiquetas))
        return repartir(puntos) if validas >= 2 else None

    def dentro(self, renglon: int, palabras: Sequence[str]) -> list[float] | None:
        """Lo que la imagen del renglón apoya cada palabra, en cualquier sitio del renglón (rodeada de espacios)."""
        if not 0 <= renglon < len(self.matrices) or self.matrices[renglon] is None:
            return None
        puntos = []
        for palabra in palabras:
            etiquetas = codificar(f" {palabra} ", self.alfabeto) or codificar(palabra, self.alfabeto)
            puntos.append(ctc_logp_dentro(self.matrices[renglon], etiquetas) if etiquetas else float("-inf"))
        return repartir(puntos)


class HtrLocal:
    """kraken con PP-OCRv6: segmenta la hoja en renglones (blla) y los lee, guardando su matriz CTC."""

    def __init__(self, modelo: Path | None = None, *, dispositivo: str | None = None, hilos: int | None = None) -> None:
        self._ruta = modelo or (DIRECTORIO_DE_MODELOS / MODELO_GENERAL)
        self._dispositivo = dispositivo or os.environ.get("RESOLUTIONS_GPU_HTR", "cpu")
        self._hilos = hilos
        self._modelo = None
        self._cerrojo = threading.Lock()
        self._fallo: str | None = None

    @property
    def disponible(self) -> bool:
        if self._fallo:
            return False
        try:
            import kraken  # noqa: F401
        except ImportError:
            return False
        return Path(self._ruta).is_file()

    def _cargar(self):
        if self._modelo is None:
            from kraken.tasks import RecognitionTaskModel

            if self._hilos:
                import torch

                torch.set_num_threads(self._hilos)
            self._modelo = RecognitionTaskModel.load_model(str(self._ruta))
        return self._modelo

    def leer_hoja(self, imagen: bytes) -> HojaDelHtr | None:
        """La hoja leída renglón por renglón, o ``None`` si el HTR no está o falló (se anota, no se levanta)."""
        if not self.disponible:
            return None
        try:
            with self._cerrojo:  # un modelo de torch, una hoja a la vez
                return self._leer(imagen)
        except Exception as error:  # noqa: BLE001 - un fallo del HTR deja la hoja con las otras familias
            logger.warning("el HTR local no pudo leer la hoja: %s", error, exc_info=True)
            return None

    def _leer(self, imagen: bytes) -> HojaDelHtr:
        np = _numpy()
        from kraken import blla
        from kraken.configs import RecognitionInferenceConfig
        from PIL import Image

        modelo = self._cargar()
        im = Image.open(io.BytesIO(imagen)).convert("L")
        ancho, alto = im.size
        segmentacion = blla.segment(im, device=self._dispositivo)
        alfabeto = {c: int(e[0]) for c, e in modelo.net.codec.c2l.items() if len(e) == 1}
        renglones, cajas, matrices = [], [], []
        config = RecognitionInferenceConfig(return_logits=True)
        for registro in modelo.predict(im, segmentacion, config):
            renglones.append(registro.prediction or "")
            puntos = list(getattr(registro.line, "boundary", None) or getattr(registro.line, "baseline", None) or [])
            if puntos:
                xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
                cajas.append((min(xs) / ancho, min(ys) / alto, max(xs) / ancho, max(ys) / alto))
            else:
                cajas.append((0.0, 0.0, 1.0, 1.0))
            if registro.logits is not None and registro.prediction:
                probs = registro.logits.float().cpu().numpy()  # clases × columnas
                matrices.append(np.log(np.clip(probs.T, 1e-7, 1.0)).astype(np.float32))
            else:
                matrices.append(None)
        return HojaDelHtr(renglones=tuple(renglones), cajas=tuple(cajas), matrices=tuple(matrices), alfabeto=alfabeto)
