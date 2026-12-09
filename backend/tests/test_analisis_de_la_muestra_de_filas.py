"""El análisis de la entrega con la muestra de filas del inventario (2026-11-09).

Una corrida que sólo inventaría no entrega PDF cortados sino filas, y la
auditoría de cierre revisa 100 filas al azar contra sus páginas del original.
El Excel lo tiene que decir así: «Muestra auditada (filas del inventario)», la
hoja con las columnas de una fila -- sin PDF entregados, costuras ni «dentro del
margen», que en una fila no existen --, lo que se preguntó a la IA y lo que
costó, y una muestra vacía dicha en palabras, nunca como «< 0 % de error». El
caso de PDF queda como estaba.
"""

from __future__ import annotations

import openpyxl
import pytest

from resolutions.adapters.analisis_de_la_entrega import (
    PROCESADO,
    SIN_MUESTRA,
    FilaDelAnalisis,
    escribir_analisis,
    por_que_no_hay_muestra,
)
from resolutions.domain.auditoria import (
    BIEN,
    ERROR,
    NO_AUDITADO,
    PdfAuditado,
    margen_de_error,
)

FILA = "00C003284/UPD3859771/1N°22.pdf · págs. 1-22 · acta 022"


def _muestra_de_filas(resultados: list[PdfAuditado], **extra) -> dict:
    """El dict que deja ``auditar_las_filas`` en ``run.auditoria["muestra"]``."""
    revisados = sum(r.estado != NO_AUDITADO for r in resultados)
    errores = sum(r.estado == ERROR for r in resultados)
    margen = margen_de_error(errores, revisados, aceptable=0.05).as_dict()
    return {
        "unidad": "filas",
        "semilla": 7,
        "candidatos": 40,
        "revisados": revisados,
        "bien": sum(r.estado == BIEN for r in resultados),
        "errores": errores,
        "dudosos": 0,
        "no_auditados": sum(r.estado == NO_AUDITADO for r in resultados),
        "ampliada": False,
        "margen": margen,
        "por_habilidad": [
            {
                "clave": "actas_consejo",
                "habilidad": "Actas de consejo",
                "revisados": revisados,
                "bien": sum(r.estado == BIEN for r in resultados),
                "errores": errores,
                "dudosos": 0,
                "no_auditados": sum(r.estado == NO_AUDITADO for r in resultados),
                "margen": margen,
            }
        ],
        "preguntadas_a_la_ia": sum(r.preguntadas_a_la_ia for r in resultados),
        "pdfs": [r.as_dict() for r in resultados],
        **extra,
    }


def _leer(tmp_path, muestra: dict) -> tuple[dict, list[str], list[tuple], list[str]]:
    """El resumen como {concepto: cantidad}, la cabecera y las filas de «Muestra auditada», y las hojas."""
    escribir_analisis(
        tmp_path,
        [FilaDelAnalisis("00C003284", "1N°22.pdf", "Procesar", "nuevo", PROCESADO, documentos=1, paginas=22)],
        origen="X:/origen",
        fecha="2026-11-09 10:00",
        muestra=muestra,
    )
    libro = openpyxl.load_workbook(tmp_path / "00.ANALISIS DE LA ENTREGA.xlsx", read_only=True)
    try:
        resumen = {fila[0]: fila[1] for fila in libro["Resumen"].iter_rows(values_only=True)}
        filas = list(libro["Muestra auditada"].iter_rows(values_only=True))
        hojas = list(libro.sheetnames)
    finally:
        libro.close()
    return resumen, list(filas[0]), filas[1:], hojas


class TestLaMuestraDeFilas:
    def test_el_resumen_dice_filas_y_lo_que_costo_la_ia(self, tmp_path):
        muestra = _muestra_de_filas(
            [
                PdfAuditado(FILA, BIEN, paginas=22, preguntadas_a_la_ia=2, habilidad="actas_consejo"),
                PdfAuditado(
                    "00C003284/UPD3859771/1N°23.pdf · págs. 1-9 · acta 023",
                    ERROR,
                    ("la fecha 12/03/1998 no está en el acta",),
                    paginas=9,
                    habilidad="actas_consejo",
                ),
            ],
            con_ia=True,
            consumo_ia={"peticiones": 1, "tokens_entrada": 900, "tokens_salida": 120, "tokens": 1020},
        )
        resumen, cabecera, filas, _ = _leer(tmp_path, muestra)

        assert resumen["Muestra auditada (filas del inventario)"] == 2
        assert "Muestra auditada (PDF)" not in resumen
        assert (resumen["Muestra · bien"], resumen["Muestra · con error"]) == (1, 1)
        assert resumen["Margen de error de la corrida"] == muestra["margen"]["texto"]
        assert resumen["IA de la auditoría · datos que contestó"] == 2
        assert resumen["IA de la auditoría · tokens"] == 1020
        assert resumen["Margen · Actas de consejo"].startswith(muestra["margen"]["texto"])

        # Las columnas de una fila: nada de PDF entregados, costuras ni margen.
        assert cabecera == ["Fila", "Habilidad", "Resultado", "Páginas", "Preguntadas a la IA", "Hallazgos"]
        assert filas[0] == (FILA, "actas_consejo", BIEN, 22, 2, None)
        assert filas[1][2:] == (ERROR, 9, 0, "la fecha 12/03/1998 no está en el acta")

    def test_las_fechas_y_los_nombres_de_la_muestra_se_dicen(self, tmp_path):
        # 2026-11-17: lo que dijeron de la muestra el auditor de fechas y el de nombres.
        muestra = _muestra_de_filas(
            [PdfAuditado(FILA, BIEN, paginas=22, habilidad="historias")],
            fechas={"documentos": 3, "revisados": 3, "confirmadas": 2, "con error": 0, "en duda": 1, "sin fechas": 0},
            nombres={"documentos": 3, "revisados": 2, "confirmados": 2, "con error": 0, "en duda": 0, "sin nombre": 1},
        )
        resumen, *_ = _leer(tmp_path, muestra)
        assert resumen["Muestra · fechas"] == "2 confirmadas · 0 con error · 1 en duda"
        assert resumen["Muestra · nombres"] == "2 confirmados · 0 con error · 0 en duda"
        # Sin nombres que revisar, no se dice nada de ellos.
        otra = _muestra_de_filas([PdfAuditado(FILA, BIEN, paginas=22)], nombres={"documentos": 1, "revisados": 0})
        resumen, *_ = _leer(tmp_path / "otra", otra)
        assert "Muestra · nombres" not in resumen

    def test_los_re_de_la_muestra_de_correspondencia_se_dicen(self, tmp_path):
        # 2026-11-18: cuántos PDF tienen su RE confirmado en sus hojas, escrito a mano o les falta.
        muestra = _muestra_de_filas(
            [PdfAuditado(FILA, BIEN, paginas=1)],
            radicados={"documentos": 6, "re confirmados": 3, "re a mano": 2, "sin re": 1},
        )
        resumen, *_ = _leer(tmp_path, muestra)
        assert resumen["Muestra · RE de cada PDF"] == "3 confirmados en sus hojas · 2 escritos a mano · 1 sin el RE que piden"

    def test_la_ia_que_no_respondio_se_dice(self, tmp_path):
        """Una llave mala o una caída: el Excel no puede decir que la IA revisó (la revisión, 2026-11-09)."""
        muestra = _muestra_de_filas(
            [PdfAuditado(FILA, BIEN, paginas=22, habilidad="actas_consejo")],
            con_ia=True,
            consumo_ia={"peticiones": 0, "tokens_entrada": 0, "tokens_salida": 0, "tokens": 0, "fallos": 3},
        )
        resumen, _, _, _ = _leer(tmp_path, muestra)
        assert resumen["IA de la auditoría · datos que contestó"] == 0
        assert resumen["IA de la auditoría · filas sin respuesta"] == 3

    def test_sin_ia_lo_dice_y_no_da_tokens(self, tmp_path):
        muestra = _muestra_de_filas(
            [PdfAuditado(FILA, BIEN, paginas=22, habilidad="actas_consejo")], con_ia=False
        )
        resumen, _, _, _ = _leer(tmp_path, muestra)

        assert "IA de la auditoría: no (la corrida se hizo sin IA)" in resumen
        assert "IA de la auditoría · tokens" not in resumen
        assert "IA de la auditoría · datos que contestó" not in resumen

    def test_una_muestra_vacia_se_dice_en_palabras(self, tmp_path):
        muestra = _muestra_de_filas([], con_ia=False, candidatos=0)
        resumen, cabecera, filas, _ = _leer(tmp_path, muestra)

        assert resumen["Muestra auditada (filas del inventario)"] == 0
        assert resumen["Muestra · por qué está vacía"] == por_que_no_hay_muestra(muestra)
        assert "no dejó filas del inventario que auditar" in resumen["Muestra · por qué está vacía"]
        # Ni «< 0 %», ni cuentas en cero que parezcan una corrida perfecta.
        assert resumen["Margen de error de la corrida"] == "Sin muestra: no hay margen de error que dar"
        assert "Muestra · bien" not in resumen
        assert not any("menos del 0" in str(valor) for valor in resumen.values())
        # La hoja no se queda con la cabecera sola.
        assert len(cabecera) == 6
        [vacia] = filas
        assert vacia[2] == SIN_MUESTRA and "Sin muestra no hay margen" in vacia[-1]

    def test_si_ninguna_elegida_se_pudo_auditar_lo_explica(self, tmp_path):
        muestra = _muestra_de_filas(
            [PdfAuditado(FILA, NO_AUDITADO, ("no se pudo abrir su PDF: permiso denegado",), habilidad="actas_consejo")],
            con_ia=False,
        )
        resumen, _, filas, _ = _leer(tmp_path, muestra)

        assert "la fila elegida no se pudo auditar" in resumen["Muestra · por qué está vacía"]
        dos = _muestra_de_filas(
            [PdfAuditado(f"{FILA} ({n})", NO_AUDITADO, ("la corrida se detuvo",)) for n in range(2)]
        )
        assert "las 2 filas elegidas no se pudieron auditar" in por_que_no_hay_muestra(dos)
        # El motivo de cada una sigue en la hoja.
        assert filas[0][2] == NO_AUDITADO and "permiso denegado" in filas[0][-1]
        assert resumen["Margen · Actas de consejo"].startswith("No se revisó ninguna fila.")


class TestElCasoDePdfNoCambia:
    def test_columnas_y_resumen_de_siempre(self, tmp_path):
        muestra = _muestra_de_filas(
            [PdfAuditado("00C003284/UPD1.pdf", BIEN, paginas=4, archivos=2, costuras=1, habilidad="correspondencia")]
        )
        del muestra["unidad"]
        del muestra["preguntadas_a_la_ia"]
        resumen, cabecera, filas, hojas = _leer(tmp_path, muestra)

        assert resumen["Muestra auditada (PDF)"] == 1
        assert "Muestra auditada (filas del inventario)" not in resumen
        assert not any(str(concepto).startswith("IA de la auditoría") for concepto in resumen)
        assert cabecera == [
            "PDF", "Habilidad", "Resultado", "Páginas", "PDF entregados",
            "Costuras", "Dentro del margen", "Preguntadas a la IA", "Hallazgos",
        ]
        assert filas == [("00C003284/UPD1.pdf", "correspondencia", BIEN, 4, 2, 1, 0, 0, None)]
        assert "Margen por habilidad" in hojas

    @pytest.mark.parametrize("unidad", ["pdf", None])
    def test_una_muestra_de_pdf_vacia_tambien_se_explica(self, tmp_path, unidad):
        muestra = _muestra_de_filas([], candidatos=0)
        muestra["unidad"] = unidad
        resumen, cabecera, filas, _ = _leer(tmp_path, muestra)

        assert resumen["Muestra auditada (PDF)"] == 0
        assert "no dejó PDF entregados que auditar" in resumen["Muestra · por qué está vacía"]
        assert len(cabecera) == 9
        [vacia] = filas
        assert vacia[0] == "Ninguno" and vacia[2] == SIN_MUESTRA


class TestTablaSinMaxRow:
    """El cambio a contador local no altera el Excel: valores y rellenos idénticos."""

    def test_valores_y_rellenos_todas_las_hojas(self, tmp_path):
        """Genera un análisis con varias filas y verifica cada celda."""
        filas = [
            FilaDelAnalisis("001", "a.pdf", "Procesar", "nuevo", PROCESADO, documentos=2, paginas=10),
            FilaDelAnalisis("001", "b.pdf", "Revisar", "ya", "Ya estaba entregado", documentos=1, paginas=5),
            FilaDelAnalisis("002", "c.pdf", "Procesar", "fallo", "Falló", documentos=0, paginas=0),
            FilaDelAnalisis("002", "d.pdf", "Procesar", "nuevo", "Procesado", documentos=3, paginas=15),
            FilaDelAnalisis("003", "e.pdf", "Revisar", "pendiente", "Pendiente", documentos=1, paginas=3),
        ]
        escribir_analisis(
            tmp_path,
            filas,
            origen="X:/origen",
            fecha="2026-11-09 10:00",
            avisos=["Aviso 1", "Aviso 2"],
        )

        libro = openpyxl.load_workbook(tmp_path / "00.ANALISIS DE LA ENTREGA.xlsx")
        try:
            # Resumen: verificar conceptos y cantidades (fila 1 es cabecera "Concepto"/"Cantidad")
            resumen = libro["Resumen"]
            assert resumen.cell(1, 1).value == "Concepto"  # cabecera de tabla()
            assert resumen.cell(2, 1).value == "Origen"
            assert resumen.cell(2, 2).value == "X:/origen"
            # Buscar "PDF vistos" en la columna Concepto
            pdf_vistos_row = None
            for r in range(1, resumen.max_row + 1):
                if resumen.cell(r, 1).value == "PDF vistos":
                    pdf_vistos_row = r
                    break
            assert pdf_vistos_row is not None
            assert resumen.cell(pdf_vistos_row, 2).value == 5
            # Cabecera en negrita y con relleno (openpyxl devuelve con prefijo 00)
            assert resumen.cell(1, 1).font.bold is True
            assert resumen.cell(1, 1).fill.fgColor.rgb.endswith("DDE6F0")

            # Por carpeta: 3 carpetas, colores en columna Estado (col 2)
            por_carpeta = libro["Por carpeta"]
            assert por_carpeta.max_row == 4  # cabecera + 3 carpetas
            for fila in range(2, 5):
                celda_estado = por_carpeta.cell(fila, 2)
                # openpyxl puede devolver con prefijo 00 o FF
                rgb = celda_estado.fill.fgColor.rgb
                assert rgb.endswith("C6EFCE") or rgb.endswith("F8CBAD") or rgb.endswith("FFF2CC")

            # Por PDF: 5 filas, colores en columna Resultado (col 5)
            por_pdf = libro["Por PDF"]
            assert por_pdf.max_row == 6  # cabecera + 5 PDF
            for fila in range(2, 7):
                celda_resultado = por_pdf.cell(fila, 5)
                rgb = celda_resultado.fill.fgColor.rgb
                assert rgb.endswith("C6EFCE") or rgb.endswith("F8CBAD") or rgb.endswith("FFF2CC") or rgb.endswith("E2EFDA")

            # Incidencias: 2 avisos
            incidencias = libro["Incidencias"]
            assert incidencias.max_row == 3  # cabecera + 2 avisos

            # Sin hoja "Muestra auditada" ni "Margen por habilidad" (no se pasó muestra)
            assert "Muestra auditada" not in libro.sheetnames
            assert "Margen por habilidad" not in libro.sheetnames
        finally:
            libro.close()

    def test_con_muestra_valores_y_rellenos(self, tmp_path):
        """Con muestra de filas: todas las hojas incluyendo Muestra auditada y Margen por habilidad."""
        from resolutions.domain.auditoria import (
            BIEN,
            ERROR,
            PdfAuditado,
            margen_de_error,
        )

        def _muestra(**extra) -> dict:
            revisados = 2
            errores = 1
            margen = margen_de_error(errores, revisados, aceptable=0.05).as_dict()
            return {
                "unidad": "filas",
                "semilla": 7,
                "candidatos": 10,
                "revisados": revisados,
                "bien": 1,
                "errores": errores,
                "dudosos": 0,
                "no_auditados": 0,
                "ampliada": False,
                "margen": margen,
                "por_habilidad": [
                    {
                        "clave": "actas",
                        "habilidad": "Actas",
                        "revisados": revisados,
                        "bien": 1,
                        "errores": errores,
                        "dudosos": 0,
                        "no_auditados": 0,
                        "margen": margen,
                    }
                ],
                "preguntadas_a_la_ia": 3,
                "pdfs": [
                    PdfAuditado("001/fila1", BIEN, paginas=5, habilidad="actas").as_dict(),
                    PdfAuditado("001/fila2", ERROR, ("error fecha",), paginas=3, habilidad="actas").as_dict(),
                ],
                **extra,
            }

        filas = [
            FilaDelAnalisis("001", "a.pdf", "Procesar", "nuevo", PROCESADO, documentos=1, paginas=10),
        ]
        escribir_analisis(tmp_path, filas, origen="X:/origen", fecha="2026-11-09 10:00", muestra=_muestra())

        libro = openpyxl.load_workbook(tmp_path / "00.ANALISIS DE LA ENTREGA.xlsx")
        try:
            # Muestra auditada: 2 filas de datos + cabecera
            muestra_hoja = libro["Muestra auditada"]
            assert muestra_hoja.max_row == 3
            # Cabecera correcta
            assert [c.value for c in muestra_hoja[1]] == [
                "Fila", "Habilidad", "Resultado", "Páginas", "Preguntadas a la IA", "Hallazgos"
            ]
            # Colores en columna Resultado (col 3) - openpyxl puede devolver 00 o FF de prefijo
            rgb_bien = muestra_hoja.cell(2, 3).fill.fgColor.rgb
            rgb_error = muestra_hoja.cell(3, 3).fill.fgColor.rgb
            assert rgb_bien.endswith("C6EFCE")  # BIEN
            assert rgb_error.endswith("F8CBAD")  # ERROR

            # Margen por habilidad: 1 fila de datos + cabecera
            margen_hoja = libro["Margen por habilidad"]
            assert margen_hoja.max_row == 2
            assert margen_hoja.cell(1, 1).value == "Habilidad"
            assert margen_hoja.cell(2, 1).value == "Actas"
            # Colores en columna Dictamen (col 9)
            rgb_dictamen = margen_hoja.cell(2, 9).fill.fgColor.rgb
            assert rgb_dictamen.endswith("C6EFCE") or rgb_dictamen.endswith("F8CBAD") or rgb_dictamen.endswith("FFF2CC")
        finally:
            libro.close()


class TestGarantiaPorEtapa:
    """La hoja 'Garantía por etapa' se crea solo si se pasa el dict garantia."""

    def test_con_garantia_crea_tres_hojas(self, tmp_path):
        garantia = {
            "descubiertos": 1240,
            "cerrados": 1234,
            "en_curso": 3,
            "fallidos": 2,
            "retenidos": 1,
            "ya_entregados": 10,
            "paginas_del_origen": 25000,
            "paginas_entregadas": 24800,
            "paginas_retenidas": 200,
            "carpetas_sin_leer": 5,
            "hallazgos": {"toma": 2, "proceso": 5, "escritura": 1, "entrega": 0, "constancia": 0, "original": 0, "fuid": 0},
            "ultimos_hallazgos": [
                {"pdf": "001/doc1.pdf", "etapa": "toma", "severidad": "frena", "motivo": "no se pudo leer"},
                {"pdf": "002/doc2.pdf", "etapa": "proceso", "severidad": "retiene", "motivo": "fecha inválida"},
            ],
            "dictamen": "completa",
            "cuadra": True,
        }
        filas = [FilaDelAnalisis("001", "a.pdf", "Procesar", "nuevo", PROCESADO, documentos=1, paginas=10)]
        escribir_analisis(tmp_path, filas, origen="X:/origen", fecha="2026-11-09 10:00", garantia=garantia)

        libro = openpyxl.load_workbook(tmp_path / "00.ANALISIS DE LA ENTREGA.xlsx")
        try:
            hojas = set(libro.sheetnames)
            assert "Garantía por etapa" in hojas
            assert "Hallazgos por etapa" in hojas
            assert "Últimos hallazgos" in hojas

            # Hoja "Garantía por etapa": totales (13 datos + 1 cabecera = 14)
            g = libro["Garantía por etapa"]
            assert g.max_row == 14  # cabecera + 13 totales (con «Pendientes» y «En curso»)
            # Verificar algunos valores (saltar cabecera min_row=2)
            datos = {c[0]: c[1] for c in g.iter_rows(min_row=2, values_only=True)}
            assert datos["PDF descubiertos"] == 1240
            assert datos["Cerrados (entregados con constancia)"] == 1234
            assert datos["Dictamen"] == "completa"
            assert datos["¿Cuadra?"] == "Sí"
            assert "Pendientes" in datos and "En curso" in datos

            # Hoja "Hallazgos por etapa" (7 datos + 1 cabecera = 8)
            h = libro["Hallazgos por etapa"]
            assert h.max_row == 8
            hallazgos_datos = {c[0]: c[1] for c in h.iter_rows(min_row=2, values_only=True)}
            assert hallazgos_datos["toma"] == 2
            assert hallazgos_datos["proceso"] == 5

            # Hoja "Últimos hallazgos" (2 datos + 1 cabecera = 3)
            u = libro["Últimos hallazgos"]
            assert u.max_row == 3
            assert u.cell(2, 1).value == "001/doc1.pdf"
            assert u.cell(2, 2).value == "toma"
            assert u.cell(2, 3).value == "frena"
            assert u.cell(3, 1).value == "002/doc2.pdf"
        finally:
            libro.close()

    def test_sin_garantia_no_crea_hojas(self, tmp_path):
        filas = [FilaDelAnalisis("001", "a.pdf", "Procesar", "nuevo", PROCESADO, documentos=1, paginas=10)]
        escribir_analisis(tmp_path, filas, origen="X:/origen", fecha="2026-11-09 10:00", garantia=None)

        libro = openpyxl.load_workbook(tmp_path / "00.ANALISIS DE LA ENTREGA.xlsx")
        try:
            hojas = set(libro.sheetnames)
            assert "Garantía por etapa" not in hojas
            assert "Hallazgos por etapa" not in hojas
            assert "Últimos hallazgos" not in hojas
        finally:
            libro.close()

    def test_garantia_sin_hallazgos_no_crea_esas_hojas(self, tmp_path):
        garantia = {
            "descubiertos": 100,
            "cerrados": 95,
            "ya_entregados": 5,
            "fallidos": 0,
            "retenidos": 0,
            "paginas_del_origen": 1000,
            "paginas_entregadas": 950,
            "paginas_retenidas": 0,
            "carpetas_sin_leer": 0,
            "hallazgos": {},
            "ultimos_hallazgos": [],
            "dictamen": "completa",
            "cuadra": True,
        }
        filas = [FilaDelAnalisis("001", "a.pdf", "Procesar", "nuevo", PROCESADO, documentos=1, paginas=10)]
        escribir_analisis(tmp_path, filas, origen="X:/origen", fecha="2026-11-09 10:00", garantia=garantia)

        libro = openpyxl.load_workbook(tmp_path / "00.ANALISIS DE LA ENTREGA.xlsx")
        try:
            hojas = set(libro.sheetnames)
            assert "Garantía por etapa" in hojas
            assert "Hallazgos por etapa" not in hojas
            assert "Últimos hallazgos" not in hojas
        finally:
            libro.close()
