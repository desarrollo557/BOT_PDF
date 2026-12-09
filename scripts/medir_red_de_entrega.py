#!/usr/bin/env python3
"""Medir el coste de la entrega en la red real.

Uso:
    python scripts/medir_red_de_entrega.py --origen <carpeta con PDF> --destino <carpeta local o UNC> [--cuantos 20] [--json salida.json] [--conservar]

El operador lo ejecutará a mano contra una carpeta de red para saber cuánto cuesta
la "lectura de vuelta" de cada PDF entregado antes de llevarlo a producción.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from statistics import median

# Añadir backend/src al path para importar resolutions
BACKEND_SRC = Path(__file__).resolve().parent.parent / "backend" / "src"
sys.path.insert(0, str(BACKEND_SRC))

from resolutions.api.corrida import archivos as disco  # noqa: E402
from resolutions.application.entrega import copia_exacta  # noqa: E402


def _calcular_sha256(ruta: Path) -> str:
    """SHA-256 de un archivo completo."""
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def _listar_pdfs(origen: Path, cuantos: int) -> list[Path]:
    """Primeros N PDF del origen (orden alfabético, solo primer nivel)."""
    pdfs = sorted(origen.glob("*.pdf"), key=lambda p: p.name.lower())
    return pdfs[:cuantos]


def _crear_carpeta_medicion(destino: Path) -> Path:
    """Crea carpeta _MEDICION_BOT_<timestamp>; aborta si ya existe."""
    from datetime import datetime
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    carpeta = destino / f"_MEDICION_BOT_{timestamp}"
    if carpeta.exists():
        raise FileExistsError(f"La carpeta de medición ya existe: {carpeta}")
    carpeta.mkdir(parents=True)
    return carpeta


def _medir_pdf(
    origen_pdf: Path,
    carpeta_medicion: Path,
    nombre_base: str,
) -> dict:
    """Mide un PDF: copia, lectura de vuelta (punta), lectura completa, stat, scandir."""
    resultados = {
        "archivo": nombre_base,
        "tamano_mb": round(origen_pdf.stat().st_size / (1024 * 1024), 2),
        "copia_segundos": 0.0,
        "copia_mb_s": 0.0,
        "lectura_punta_segundos": 0.0,
        "lectura_completa_segundos": 0.0,
        "stat_segundos": 0.0,
        "scandir_segundos": 0.0,
    }

    copia = carpeta_medicion / nombre_base

    # a) Copia con disco._copiar y medición de velocidad
    def medir_copia(tamano: int, inicio: float, fin: float) -> None:
        resultados["copia_segundos"] = fin - inicio
        if resultados["copia_segundos"] > 0:
            resultados["copia_mb_s"] = round((tamano / (1024 * 1024)) / resultados["copia_segundos"], 2)

    t0 = time.perf_counter()
    disco._copiar(origen_pdf, copia, medir_copia)
    resultados["copia_segundos"] = time.perf_counter() - t0 if resultados["copia_segundos"] == 0 else resultados["copia_segundos"]

    # b) Lectura de vuelta como la del bot: copia_exacta (tamaño + primer y último MiB)
    t0 = time.perf_counter()
    _ = copia_exacta(origen_pdf, copia)
    resultados["lectura_punta_segundos"] = time.perf_counter() - t0

    # c) Lectura de vuelta completa: SHA-256 de la copia entera
    t0 = time.perf_counter()
    _ = _calcular_sha256(copia)
    resultados["lectura_completa_segundos"] = time.perf_counter() - t0

    # d) os.stat de la copia
    t0 = time.perf_counter()
    _ = copia.stat()
    resultados["stat_segundos"] = time.perf_counter() - t0

    # e) os.scandir de la carpeta de medición
    t0 = time.perf_counter()
    list(carpeta_medicion.iterdir())
    resultados["scandir_segundos"] = time.perf_counter() - t0

    return resultados


def _imprimir_informe(resultados: list[dict], resumen: dict, json_salida: Path | None) -> None:
    """Imprime en consola y opcionalmente guarda JSON."""
    print("\n=== MEDICIÓN DE ENTREGA EN RED ===")
    print(f"Archivos medidos: {len(resultados)}")
    print()

    # Tabla por archivo
    print(f"{'Archivo':<40} {'MB':>8} {'Copia(s)':>10} {'MB/s':>8} {'Punta(s)':>10} {'Completa(s)':>12} {'stat(s)':>10} {'scandir(s)':>10}")
    print("-" * 120)
    for r in resultados:
        print(f"{r['archivo'][:38]:<40} {r['tamano_mb']:>8.2f} {r['copia_segundos']:>10.3f} {r['copia_mb_s']:>8.2f} {r['lectura_punta_segundos']:>10.3f} {r['lectura_completa_segundos']:>12.3f} {r['stat_segundos']:>10.4f} {r['scandir_segundos']:>10.4f}")

    print()
    print("--- RESUMEN ---")
    print(f"Mediana copia:          {resumen['mediana_copia_seg']:.3f} s  ({resumen['mb_s_medio']:.2f} MB/s)")
    print(f"P90 copia:              {resumen['p90_copia_seg']:.3f} s")
    print(f"MB/s copia medio:       {resumen['mb_s_medio']:.2f}")
    print(f"Mediana lectura punta:  {resumen['mediana_punta_seg']:.3f} s")
    print(f"Mediana lectura completa: {resumen['mediana_completa_seg']:.3f} s")
    print(f"Lectura punta / copia:  {resumen['pct_punta']:.1f} %")
    print(f"Lectura completa / copia: {resumen['pct_completa']:.1f} %")

    if json_salida:
        datos = {"por_archivo": resultados, "resumen": resumen}
        json_salida.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nJSON guardado en: {json_salida}")


def _percentil(valores: list[float], p: float) -> float:
    if not valores:
        return 0.0
    valores_ord = sorted(valores)
    k = (len(valores_ord) - 1) * p
    f = int(k)
    c = min(f + 1, len(valores_ord) - 1)
    if f == c:
        return valores_ord[f]
    return valores_ord[f] + (valores_ord[c] - valores_ord[f]) * (k - f)


def medir(origen: Path, destino: Path, cuantos: int, conservar: bool) -> dict:
    """Función principal testeable: mide y devuelve dict con resultados y resumen."""
    if not origen.is_dir():
        raise NotADirectoryError(f"El origen no es una carpeta: {origen}")

    # El origen SOLO se lee
    pdfs = _listar_pdfs(origen, cuantos)
    if not pdfs:
        raise ValueError("No se encontraron PDF en el origen")

    carpeta_medicion = _crear_carpeta_medicion(destino)

    try:
        resultados: list[dict] = []
        for pdf in pdfs:
            print(f"Midiendo: {pdf.name}...")
            r = _medir_pdf(pdf, carpeta_medicion, pdf.name)
            resultados.append(r)

        # Resumen estadístico
        copias = [r["copia_segundos"] for r in resultados]
        mb_s = [r["copia_mb_s"] for r in resultados if r["copia_mb_s"] > 0]
        puntas = [r["lectura_punta_segundos"] for r in resultados]
        completas = [r["lectura_completa_segundos"] for r in resultados]

        total_copia = sum(copias)
        total_punta = sum(puntas)
        total_completa = sum(completas)

        resumen = {
            "mediana_copia_seg": median(copias) if copias else 0.0,
            "p90_copia_seg": _percentil(copias, 0.9) if copias else 0.0,
            "mb_s_medio": sum(mb_s) / len(mb_s) if mb_s else 0.0,
            "mediana_punta_seg": median(puntas) if puntas else 0.0,
            "mediana_completa_seg": median(completas) if completas else 0.0,
            "pct_punta": (total_punta / total_copia * 100) if total_copia > 0 else 0.0,
            "pct_completa": (total_completa / total_copia * 100) if total_copia > 0 else 0.0,
        }

        return {"por_archivo": resultados, "resumen": resumen}

    finally:
        if not conservar:
            # Borrar SOLO lo creado: cada archivo copiado y la carpeta
            for r in resultados:
                copia = carpeta_medicion / r["archivo"]
                try:
                    if copia.exists() and carpeta_medicion in copia.parents:
                        copia.unlink()
                except OSError as e:
                    print(f"Advertencia: no se pudo borrar {copia}: {e}", file=sys.stderr)
            try:
                if carpeta_medicion.exists() and all(not f.exists() for f in carpeta_medicion.iterdir()):
                    carpeta_medicion.rmdir()
            except OSError as e:
                print(f"Advertencia: no se pudo borrar carpeta {carpeta_medicion}: {e}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Medir el coste de la entrega en la red real",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Ejemplos:\n"
            "  python scripts/medir_red_de_entrega.py --origen C:\\PDFs --destino \\\\servidor\\recurso\\carpeta\n"
            "  python scripts/medir_red_de_entrega.py --origen ./pdfs --destino ./medicion --cuantos 5 --json out.json\n"
        ),
    )
    parser.add_argument("--origen", required=True, help="Carpeta con PDF (solo se lee)")
    parser.add_argument("--destino", required=True, help="Carpeta local o UNC (\\\\servidor\\recurso\\...)")
    parser.add_argument("--cuantos", type=int, default=20, help="Cuántos PDF medir (primer nivel, orden alfabético)")
    parser.add_argument("--json", type=Path, help="Guardar informe completo en JSON")
    parser.add_argument("--conservar", action="store_true", help="No borrar las copias ni la carpeta de medición al terminar")

    args = parser.parse_args(argv)

    try:
        datos = medir(Path(args.origen), Path(args.destino), args.cuantos, args.conservar)
        _imprimir_informe(datos["por_archivo"], datos["resumen"], args.json)
        return 0
    except FileExistsError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    except (NotADirectoryError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001 - el operador ve el error y no un traceback
        print(f"Error inesperado: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())