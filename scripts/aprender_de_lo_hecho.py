"""Enseña a los modelos lo que el bot ya dejó confirmado en trabajos anteriores.

    python scripts/aprender_de_lo_hecho.py              # lo anota
    python scripts/aprender_de_lo_hecho.py --seco       # sólo cuenta
    python scripts/aprender_de_lo_hecho.py --datos D:/otra/data

Desde el 2026-12-04 el servicio anota, al terminar cada trabajo, los nombres que
la IA confirmó mirando la hoja junto con el OCR o el padrón, y las fechas que el
revisor corrigió con prueba del papel (``verdades_de_lo_confirmado``). Lo
procesado antes de ese día no dejó nada: esto lo recupera de los trabajos que
quedaron guardados para la Revisión (``<datos>/nombres-por-revisar/*.json``),
que llevan sus filas con la revisión de cada nombre.

Sólo añade verdades de consenso a ``<datos>/aprendizaje.sqlite3``: no toca
ningún PDF, ningún FUID ni lo que dijo el operador, y no paga nada. Lo que ya
estaba anotado no se repite, así que se puede pasar dos veces. El entrenador lo
usa al cerrar la próxima corrida.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "backend" / "src"))

from resolutions.adapters.memoria_de_lecturas import MemoriaDeLecturas
from resolutions.api.routers.nombres import HABILIDAD_DEL_INFORME, filas_de_personas
from resolutions.domain.aprendizaje import libro_de, verdades_de_lo_confirmado


def main() -> int:
    argumentos = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    argumentos.add_argument("--datos", type=Path, default=RAIZ / "backend" / "data")
    argumentos.add_argument("--seco", action="store_true", help="sólo cuenta lo que anotaría")
    leidos = argumentos.parse_args()
    guardados = sorted((leidos.datos / "nombres-por-revisar").glob("*.json"))
    if not guardados:
        print(f"No hay trabajos guardados en {leidos.datos / 'nombres-por-revisar'}")
        return 0
    memoria = MemoriaDeLecturas(leidos.datos / "aprendizaje.sqlite3")
    ya = {(verdad.donde, verdad.valor, verdad.fuente) for verdad in memoria.verdades()}
    total = 0
    for ruta in guardados:
        try:
            guardado = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"  {ruta.name}: no se pudo leer")
            continue
        informe = guardado.get("informe") if isinstance(guardado, dict) else None
        if not isinstance(informe, dict):
            continue
        documento = str(guardado.get("documento") or "")
        tipo = str(informe.get("tipo") or "")
        verdades = [
            verdad
            for verdad in verdades_de_lo_confirmado(
                filas_de_personas(informe),
                libro=libro_de(documento),
                habilidad=HABILIDAD_DEL_INFORME.get(tipo) or tipo or None,
                fecha=str(guardado.get("guardado") or datetime.now(UTC).isoformat(timespec="seconds")),
                revision_de_fechas=informe.get("revision_de_fechas") if isinstance(informe.get("revision_de_fechas"), dict) else None,
            )
            if (verdad.donde, verdad.valor, verdad.fuente) not in ya
        ]
        if not verdades:
            continue
        if not leidos.seco:
            verdades = [verdad for verdad in verdades if memoria.anotar(verdad)]
        ya.update((verdad.donde, verdad.valor, verdad.fuente) for verdad in verdades)
        total += len(verdades)
        print(f"  {documento or ruta.stem}: {len(verdades)} dato(s)")
    accion = "anotaría" if leidos.seco else "anotó"
    print(f"Se {accion} {total} dato(s) confirmados con dos fuentes en {memoria.ruta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
