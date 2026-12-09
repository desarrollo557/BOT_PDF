"""Dividir un libro de actas de consejo: un PDF por sesión y sus piezas anotadas.

Con páginas de mentira: lo que se prueba son las reglas, no un libro concreto.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from resolutions.application.acta_consejo import (
    InventariarActa,
    dividir_actas,
    nombre_de_la_sesion,
)
from resolutions.application.ports import AssemblyResult
from resolutions.domain.piezas_de_acta import (
    ACTA,
    ANEXO,
    ASISTENCIA,
    CITACION,
    FORMATO_DE_NOTAS,
    MICROCURRICULO,
    OFICIO,
    PORTADA,
    RESOLUCION,
    piezas_de_la_sesion,
    resumen_de_piezas,
    tipo_de_pagina,
)


def _entregar_y_cerrar(runner, run, trabajo, origen):
    """Entrega un PDF y cierra su constancia, como la corrida: sus filas del FUID
    son de la corrida sólo cuando queda cerrado (la garantía de la entrega, F6)."""
    entrega = runner._deliver(run, trabajo, origen)
    if not entrega.fallos:
        runner._sumar_lo_cerrado(run, origen)
        runner._escribir_los_pendientes(run)
    return entrega

MEMBRETE = (
    "FACULTAD DE ODONTOLOGÍA\nDEPARTAMENTO ACADEMICO\nDirección: Campus de Zaragocilla\n"
    "UNIVERSIDAD DE CARTAGENA\nFUNDADA EN 1827\nNIT 890 480123 -5\n"
)


def portada(numero: str, fecha: str) -> str:
    return f"No. {numero} - {fecha}"


def citacion(sesion: str, fecha: str) -> str:
    return (
        MEMBRETE
        + f"SESION {sesion}\nFECHA: {fecha}\nLUGAR: Oficina Decanatura\nHORA. 07:00 a.m.\n"
        "CONSEJO ORDEN DEL DÍA\n1. LLAMADO A LISTA Y VERIFICACIÓN DEL QUORUM\n"
    )


def asistencia(fecha: str) -> str:
    return (
        "CÓDIGO: FO-DA-002\nVERSIÓN: 00\nREGISTRO DE ASISTENCIA CONSEJO DE FACULTAD\n"
        f"FECHA: {fecha}\nNOMBRE\nCARGO\nFIRMA\n"
    )


def acta(sesion: str, numero: str, fecha: str) -> str:
    return (
        MEMBRETE
        + f"ACTA {sesion} No. {numero}\n{fecha}\nCONSEJO DE FACULTAD\n"
        "ORDEN DEL DÍA\n1. LLAMADO A LISTA Y VERIFICACIÓN DEL QUORUM\n"
        "2. ASUNTOS ACADÉMICOS\nSe revisan los microcurrículos y la convocatoria docente.\n"
    )


def acta_sigue(numero: str, anio: str) -> str:
    return (
        MEMBRETE
        + f"Acta No. {numero}-{anio}\nConsejo de Facultad\n"
        "3. SOLICITUD CONVOCATORIA DE DOCENTE DE CATEDRA\nEl Jefe del Departamento solicita…\n"
    )


def oficio(fecha: str) -> str:
    return (
        f"DECANATURA\nCartagena de Indias, {fecha}\nDoctora\nARLETH HERNANDEZ\n"
        "Asunto: corrección de nota\nCordial saludo.\nAtentamente,\n"
    )


FORMATO = (
    "CENTRO DE ADMISIONES REGISTRO Y\nCONTROL ACADÉMICO\nCÓDIGO:\nFO-DO/AD-005\n"
    "Corrección de Notas\nDocente/Tutor:\n"
)


class TestQueAbreCadaHoja:
    def test_la_portada_separadora(self):
        assert tipo_de_pagina(portada("017", "16 DE AGOSTO DE 2012")) == PORTADA

    def test_la_citacion_y_la_asistencia(self):
        assert tipo_de_pagina(citacion("EXTRAORDINARIA", "JUEVES 16 DE AGOSTO DE 2012")) == CITACION
        assert tipo_de_pagina(asistencia("16 DE AGOSTO DE 2012")) == ASISTENCIA

    def test_el_acta_abre_y_su_encabezado_corrido_la_sigue(self):
        assert tipo_de_pagina(acta("EXTRAORDINARIA", "017", "Jueves 16 de agosto de 2012")) == ACTA
        assert tipo_de_pagina(acta_sigue("017", "2012")) not in (ACTA, MICROCURRICULO, None)

    def test_una_palabra_suelta_en_el_cuerpo_no_abre_nada(self):
        # El acta habla de microcurrículos y de una convocatoria: sigue siendo acta.
        hoja = MEMBRETE + "La señora Decana comenta que los microcurrículos\nse revisen.\n"
        assert tipo_de_pagina(hoja) is None

    def test_un_oficio_y_el_formato_de_notas(self):
        assert tipo_de_pagina(oficio("23 de enero de 2012")) == OFICIO
        assert tipo_de_pagina(FORMATO) == FORMATO_DE_NOTAS

    def test_una_resolucion(self):
        hoja = MEMBRETE + "RESOLUCION No. 019\nPor la cual se fija el Calendario Académico\n"
        assert tipo_de_pagina(hoja) == RESOLUCION


class TestLasPiezasDeUnaSesion:
    def test_cada_hoja_en_una_sola_pieza_y_en_el_orden_del_pdf(self):
        hojas = [
            portada("017", "16 DE AGOSTO DE 2012"),
            citacion("EXTRAORDINARIA", "JUEVES 16 DE AGOSTO DE 2012"),
            asistencia("16 DE AGOSTO DE 2012"),
            acta("EXTRAORDINARIA", "017", "Jueves 16 de agosto de 2012"),
            acta_sigue("017", "2012"),
            "",  # un manuscrito sin texto: sigue el acta
            oficio("14 de agosto de 2012"),
            FORMATO,  # el soporte del oficio va con él
            oficio("15 de agosto de 2012"),  # otra carta: otra pieza
        ]

        piezas = piezas_de_la_sesion(hojas, desde=42)

        assert [(p.tipo, p.desde, p.hasta) for p in piezas] == [
            (PORTADA, 42, 42),
            (CITACION, 43, 43),
            (ASISTENCIA, 44, 44),
            (ACTA, 45, 47),
            (OFICIO, 48, 49),
            (OFICIO, 50, 50),
        ]

    def test_el_orden_de_las_piezas_no_es_fijo(self):
        # La citación y la asistencia pueden ir detrás del acta.
        hojas = [
            acta("EXTRAORDINARIA", "005", "13 de marzo de 2012"),
            citacion("EXTRAORDINARIA", "MARTES 13 DE MARZO DE 2012"),
            asistencia("13 DE MARZO DE 2012"),
        ]

        assert [p.tipo for p in piezas_de_la_sesion(hojas)] == [ACTA, CITACION, ASISTENCIA]

    def test_dos_asistencias_seguidas_son_una(self):
        hojas = [asistencia("23 DE MARZO"), asistencia("23 DE MARZO")]

        assert [(p.tipo, p.desde, p.hasta) for p in piezas_de_la_sesion(hojas)] == [
            (ASISTENCIA, 1, 2)
        ]

    def test_lo_que_no_se_reconoce_al_principio_es_un_anexo(self):
        assert piezas_de_la_sesion(["texto sin nada que lo abra"])[0].tipo == ANEXO

    def test_se_anotan_en_una_linea_para_el_inventario(self):
        hojas = [portada("017", "16 DE AGOSTO DE 2012"), citacion("ORDINARIA", "2 DE FEBRERO")]

        assert resumen_de_piezas(piezas_de_la_sesion(hojas, 42)) == "Portada p. 42 · Citación p. 43"


class _Fuente:
    def __init__(self, paginas):
        self._paginas = paginas

    @property
    def page_count(self):
        return len(self._paginas)

    def text_of(self, numero):
        return self._paginas[numero - 1]

    def render(self, numero, band=None, dpi=200):
        return b""


class _Escritor:
    """Anota lo que se le pide escribir, sin escribir nada."""

    def __init__(self):
        self.pedidos = []

    def write(self, source, result, destination):
        self.pedidos.append((destination, result))
        salidas = [destination / f"{g.code.value}_{g.kind}.pdf" for g in result.groups]
        return AssemblyResult(outputs=salidas)


def _libro():
    """Dos sesiones, cada una con su portada delante."""
    return [
        portada("002", "02 DE FEBRERO DE 2012"),
        citacion("ORDINARIA", "JUEVES 02 DE FEBRERO DE 2012"),
        acta("ORDINARIA", "002", "Jueves 02 de febrero de 2012"),
        oficio("1 de febrero de 2012"),
        portada("017", "16 DE AGOSTO DE 2012"),
        citacion("EXTRAORDINARIA", "JUEVES 16 DE AGOSTO DE 2012"),
        acta("EXTRAORDINARIA", "017", "Jueves 16 de agosto de 2012"),
    ]


class TestDividirUnLibro:
    def test_un_pdf_por_sesion_con_todo_lo_suyo(self, tmp_path):
        outcome = InventariarActa().execute(_Fuente(_libro()), document_name="libro.pdf")
        escritor = _Escritor()

        division = dividir_actas(
            outcome, assembler=escritor, source=Path("libro.pdf"),
            destino=tmp_path / "libro", raiz=tmp_path,
        )

        (destino, reparto), = escritor.pedidos
        assert destino == tmp_path / "libro"
        assert [(g.code.value, g.page_numbers) for g in reparto.groups] == [
            ("01", [1, 2, 3, 4]),
            ("02", [5, 6, 7]),
        ]
        # Con lo que dice su fila del FUID: el comienzo del asunto, el número y
        # la fecha, con espacios (el operador, 2026-11-13).
        assert [g.kind for g in reparto.groups] == [
            "ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 002 - 02-02-2012",
            "ACTA DE CONSEJO DE FACULTAD - EXTRAORDINARIA - 017 - 16-08-2012",
        ]
        assert all(g.nombre_literal for g in reparto.groups)
        assert division.salidas[0].startswith("libro/01_")

    def test_la_fila_lleva_sus_piezas_con_paginas(self):
        outcome = InventariarActa().execute(_Fuente(_libro()), document_name="libro.pdf")

        assert outcome.filas[1].piezas == "Portada p. 5 · Citación p. 6 · Acta p. 7"
        assert outcome.as_dict()["sesiones"][1]["desde"] == 5

    def test_el_nombre_no_lleva_lo_que_windows_no_admite(self):
        from resolutions.application.acta_consejo import FilaDeActa

        fila = FilaDeActa(
            archivo="a.pdf", acta="N/A", fecha="N/A", folio_inicial="N/A",
            folio_final="N/A", folios=1, resumen="N/A",
        )
        # Lo que no se leyó no entra: ni el «N/A», que lleva una barra. Y sin
        # número ni fecha, sus páginas: nunca un nombre simple (2026-11-28).
        assert nombre_de_la_sesion(fila) == "ACTA DE CONSEJO DE FACULTAD - PAGINAS 1-1"
        con_barra = FilaDeActa(
            archivo="a.pdf", acta="ACTA ORDINARIA No. 0/22", fecha="17-12-2012", folio_inicial=1,
            folio_final=4, folios=4, resumen="N/A", numero="0/22",
        )
        assert nombre_de_la_sesion(con_barra) == "ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 0-22 - 17-12-2012"


class TestElPdfSeLlamaComoSuFila:
    """El operador, 2026-11-13: buscaba en la carpeta los PDF por lo que dice el FUID y no salían."""

    def test_el_pdf_empieza_como_el_asunto_y_lleva_el_numero_y_la_fecha_de_la_fila(self):
        from dataclasses import asdict

        from resolutions.adapters.fuid_actas_de_consejo import fila_del_fuid

        outcome = InventariarActa().execute(_Fuente(_libro()), document_name="libro.pdf")

        for sesion, fila in zip(outcome.sesiones, outcome.filas, strict=True):
            del_fuid = fila_del_fuid(asdict(fila))
            serie = del_fuid.asunto.split(" - ")[0:2]
            assert sesion.nombre == " - ".join(
                [*serie, del_fuid.consecutivo_inicial, del_fuid.fecha_inicial.replace("/", "-")]
            )
            assert sesion.literal

    def test_el_consejo_academico_y_el_superior_se_nombran_por_su_consejo(self):
        from resolutions.application.acta_consejo import FilaDeActa

        def fila(acta: str) -> FilaDeActa:
            return FilaDeActa(
                archivo="a.pdf", acta=acta, fecha="05-05-2015", folio_inicial=1, folio_final=2,
                folios=2, resumen="N/A", numero="005",
            )

        assert nombre_de_la_sesion(fila("ACTA DE CONSEJO ACADÉMICO EXTRAORDINARIA No. 005")) == (
            "ACTA DE CONSEJO ACADEMICO - EXTRAORDINARIA - 005 - 05-05-2015"
        )
        assert nombre_de_la_sesion(fila("CONSEJO SUPERIOR - ACTA No. 005")) == (
            "ACTA DE CONSEJO SUPERIOR - 005 - 05-05-2015"
        )

    def test_el_acta_suelta_se_entrega_con_el_nombre_de_su_fila(self, tmp_path):
        from dataclasses import asdict

        from resolutions.adapters.fuid_de_la_entrega import archivo_de
        from resolutions.api.worker.inventario import _nombre_del_acta_suelta
        from resolutions.application.acta_consejo import (
            SE_ENTREGA_COMO,
            YA_ERA_UN_ACTA,
            nombre_del_acta_suelta,
            resultado_de_cada_acta,
        )

        sola = [
            MEMBRETE + "ACTA ORDINARIA No. 022\nLunes 17 de diciembre de 2012\nSe reunió el Consejo."
        ]
        outcome = InventariarActa().execute(_Fuente(sola), document_name="1N°22-17 DE DICIEMBRE DE 2012.pdf")

        assert nombre_del_acta_suelta(outcome) == "ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012"
        nombre = _nombre_del_acta_suelta(outcome, tmp_path)
        assert nombre == "01_ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012.pdf"
        filas = resultado_de_cada_acta(outcome.filas, None, pidio_dividir=True, entregada_como=nombre)
        assert filas[0].resultado == f"{YA_ERA_UN_ACTA}; {SE_ENTREGA_COMO} {nombre}"
        # La fila del FUID sabe en qué PDF quedó.
        assert archivo_de(asdict(filas[0])) == nombre

    def test_el_acta_de_examen_suelta_sigue_con_el_nombre_del_cliente(self):
        from types import SimpleNamespace

        from resolutions.application.acta_consejo import (
            SesionDeActa,
            nombre_del_acta_suelta,
        )
        from resolutions.domain.piezas_de_acta import PiezaDeActa

        pieza = (PiezaDeActa(ACTA, 1, 2),)
        examen = SimpleNamespace(sesiones=[SesionDeActa(1, "ACTA-DE-EXAMEN", pieza, literal=False)])
        assert nombre_del_acta_suelta(examen) is None
        libro = SimpleNamespace(
            sesiones=[SesionDeActa(1, "A", pieza, literal=True), SesionDeActa(2, "B", pieza, literal=True)]
        )
        assert nombre_del_acta_suelta(libro) is None

    def test_sin_numero_ni_fecha_sigue_con_el_nombre_del_cliente(self):
        """«ACTA DE CONSEJO DE FACULTAD» sola dice menos que el nombre del cliente (la revisión, 2026-11-13)."""
        from types import SimpleNamespace

        from resolutions.application.acta_consejo import (
            FilaDeActa,
            SesionDeActa,
            nombre_del_acta_suelta,
        )
        from resolutions.domain.piezas_de_acta import PiezaDeActa

        def suelta(numero: str, fecha: str) -> SimpleNamespace:
            fila = FilaDeActa(
                archivo="a.pdf", acta="ACTA ORDINARIA", fecha=fecha, folio_inicial=1, folio_final=2,
                folios=2, resumen="N/A", numero=numero,
            )
            sesion = SesionDeActa(1, nombre_de_la_sesion(fila), (PiezaDeActa(ACTA, 1, 2),), literal=True)
            return SimpleNamespace(sesiones=[sesion], filas=[fila])

        assert nombre_del_acta_suelta(suelta("", "N/A")) is None
        assert nombre_del_acta_suelta(suelta("N/A", "N/A")) is None
        assert nombre_del_acta_suelta(suelta("022", "N/A")) == "ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022"
        # El día de su sesión la distingue: sin páginas de relleno (2026-12-09).
        assert nombre_del_acta_suelta(suelta("", "17-12-2012")) == (
            "ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 17-12-2012"
        )


class TestLaEntregaEnCarpeta:
    @pytest.fixture
    def corrida(self, tmp_path):
        from dataclasses import replace

        from resolutions.api.folders import FolderRun, FolderRunner
        from resolutions.api.jobs import JobRegistry
        from resolutions.api.settings import Settings

        pytest.importorskip("openpyxl")
        settings = replace(Settings(), output_dir=tmp_path / "outputs")
        (tmp_path / "UPD").mkdir()
        (tmp_path / "destino").mkdir()
        runner = FolderRunner(JobRegistry(), settings, run_job=None)
        run = FolderRun(id="r1", source=tmp_path / "UPD", destination=tmp_path / "destino")
        return runner, run, settings

    def test_los_pdf_de_sesion_llegan_al_destino_con_el_excel(self, corrida):
        from resolutions.api.jobs import Job

        runner, run, settings = corrida
        producido = settings.output_dir / "j1" / "libro"
        producido.mkdir(parents=True)
        for nombre in ("01_ACTA-ORDINARIA-NO-002.pdf", "02_ACTA-EXTRAORDINARIA-NO-017.pdf"):
            (producido / nombre).write_bytes(b"%PDF")
        job = Job(id="j1", filename="libro.pdf", source=run.source / "libro.pdf", owns_source=False)
        job.report = {
            "inventario_actas": [
                {"archivo": "libro.pdf", "acta": "ACTA ORDINARIA No. 002", "fecha": "02-02-2012",
                 "folio_inicial": "N/A", "folio_final": "N/A", "folios": 4, "resumen": "N/A",
                 "observaciones": "", "pagina_inicial": 1, "pagina_final": 4},
            ],
            "outputs": ["libro/01_ACTA-ORDINARIA-NO-002.pdf", "libro/02_ACTA-EXTRAORDINARIA-NO-017.pdf"],
        }

        _entregar_y_cerrar(runner, run, job, run.source / "libro.pdf")

        entregados = sorted(p.relative_to(run.destination).as_posix() for p in run.destination.rglob("*.*") if ".bot-" not in p.as_posix())
        # Espejo de la fuente: la carpeta elegida delante, el libro dividido
        # dentro y junto a él el FUID de la carpeta, su único Excel (2026-11-11).
        assert entregados == [
            "UPD/UPD__FUID.xlsx",
            "UPD/libro/01_ACTA-ORDINARIA-NO-002.pdf",
            "UPD/libro/02_ACTA-EXTRAORDINARIA-NO-017.pdf",
        ]

    def test_un_acta_que_ya_estaba_dividida_se_copia_tal_cual(self, corrida):
        from resolutions.api.jobs import Job

        runner, run, _settings = corrida
        run.task = "both"
        sub = run.source / "UPD2"
        sub.mkdir()
        (sub / "acta.pdf").write_bytes(b"%PDF suelta")
        job = Job(id="j2", filename="UPD2/acta.pdf", source=sub / "acta.pdf", owns_source=False)
        job.report = {
            "inventario_actas": [
                {"archivo": "acta.pdf", "acta": "ACTA ORDINARIA No. 003", "fecha": "01-03-2012",
                 "folio_inicial": 1, "folio_final": 4, "folios": 4, "resumen": "N/A",
                 "observaciones": "", "pagina_inicial": 1, "pagina_final": 4},
            ],
        }

        _entregar_y_cerrar(runner, run, job, sub / "acta.pdf")

        entregados = sorted(p.relative_to(run.destination).as_posix() for p in run.destination.rglob("*.*") if ".bot-" not in p.as_posix())
        assert entregados == [
            "UPD/UPD2/UPD2__FUID.xlsx",
            "UPD/UPD2/acta.pdf",
        ]

    def test_el_acta_suelta_llega_con_el_nombre_de_su_fila(self, corrida):
        """Con el nombre que le dio el trabajo y no con el del cliente (2026-11-13)."""
        from resolutions.api.jobs import Job

        runner, run, _settings = corrida
        run.task = "both"
        sub = run.source / "UPD2"
        sub.mkdir()
        (sub / "1N°22-17 DE DICIEMBRE DE 2012.pdf").write_bytes(b"%PDF suelta")
        nombre = "01_ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012.pdf"
        job = Job(
            id="j3", filename="UPD2/1N°22-17 DE DICIEMBRE DE 2012.pdf",
            source=sub / "1N°22-17 DE DICIEMBRE DE 2012.pdf", owns_source=False,
        )
        job.report = {
            "inventario_actas": [
                {"archivo": "1N°22-17 DE DICIEMBRE DE 2012.pdf", "acta": "ACTA ORDINARIA No. 022",
                 "fecha": "17-12-2012", "folio_inicial": 1, "folio_final": 4, "folios": 4, "resumen": "N/A",
                 "observaciones": "", "pagina_inicial": 1, "pagina_final": 4, "numero": "022"},
            ],
            "nombre_del_pdf": nombre,
        }

        _entregar_y_cerrar(runner, run, job, sub / "1N°22-17 DE DICIEMBRE DE 2012.pdf")

        entregados = sorted(p.relative_to(run.destination).as_posix() for p in run.destination.rglob("*.*") if ".bot-" not in p.as_posix())
        assert entregados == sorted(["UPD/UPD2/UPD2__FUID.xlsx", f"UPD/UPD2/{nombre}"])
        assert (run.destination / "UPD" / "UPD2" / nombre).read_bytes() == b"%PDF suelta"

    @staticmethod
    def _suelta(run, sub, archivo: str, nombre: str, contenido: bytes, id_: str):
        from resolutions.api.jobs import Job
        from resolutions.application.acta_consejo import SE_ENTREGA_COMO, YA_ERA_UN_ACTA

        (sub / archivo).write_bytes(contenido)
        job = Job(id=id_, filename=f"{sub.name}/{archivo}", source=sub / archivo, owns_source=False)
        job.report = {
            "inventario_actas": [
                {"archivo": archivo, "acta": "ACTA ORDINARIA No. 022", "fecha": "17-12-2012",
                 "folio_inicial": 1, "folio_final": 4, "folios": 4, "resumen": "N/A",
                 "observaciones": "", "pagina_inicial": 1, "pagina_final": 4, "numero": "022",
                 "resultado": f"{YA_ERA_UN_ACTA}; {SE_ENTREGA_COMO} {nombre}"},
            ],
            "nombre_del_pdf": nombre,
        }
        return job

    def test_dos_sueltas_con_el_mismo_nombre_no_se_pisan(self, corrida):
        """La misma acta escaneada dos veces: la segunda pisaba a la primera (la revisión, 2026-11-13)."""
        from resolutions.application.acta_consejo import YA_ERA_UN_ACTA

        runner, run, _settings = corrida
        run.task = "both"
        sub = run.source / "UPD2"
        sub.mkdir()
        nombre = "01_ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012.pdf"
        primera = self._suelta(run, sub, "1N°22.pdf", nombre, b"%PDF primera", "j4")
        segunda = self._suelta(run, sub, "2N°22 copia.pdf", nombre, b"%PDF segunda", "j5")

        _entregar_y_cerrar(runner, run, primera, sub / "1N°22.pdf")
        _entregar_y_cerrar(runner, run, segunda, sub / "2N°22 copia.pdf")

        espejo = run.destination / "UPD" / "UPD2"
        assert (espejo / nombre).read_bytes() == b"%PDF primera"
        # La segunda, con su nombre de origen, que en su carpeta es único.
        assert (espejo / "2N°22 copia.pdf").read_bytes() == b"%PDF segunda"
        assert "nombre_del_pdf" not in segunda.report
        assert segunda.report["inventario_actas"][0]["resultado"] == YA_ERA_UN_ACTA
        assert any("2N°22 copia.pdf" in aviso and "1N°22.pdf" in aviso for aviso in run.avisos)
        # Volver a entregar la primera no la aparta de su nombre: es suyo.
        _entregar_y_cerrar(runner, run, self._suelta(run, sub, "1N°22.pdf", nombre, b"%PDF primera", "j6"), sub / "1N°22.pdf")
        assert (espejo / nombre).read_bytes() == b"%PDF primera"

    def test_un_archivo_que_ya_estaba_y_nadie_reclama_no_se_pisa(self, corrida):
        runner, run, _settings = corrida
        run.task = "both"
        sub = run.source / "UPD2"
        sub.mkdir()
        nombre = "01_ACTA DE CONSEJO DE FACULTAD - ORDINARIA - 022 - 17-12-2012.pdf"
        espejo = run.destination / "UPD" / "UPD2"
        espejo.mkdir(parents=True)
        (espejo / nombre).write_bytes(b"%PDF puesto a mano")

        _entregar_y_cerrar(runner, run, self._suelta(run, sub, "1N°22.pdf", nombre, b"%PDF nueva", "j7"), sub / "1N°22.pdf")

        assert (espejo / nombre).read_bytes() == b"%PDF puesto a mano"
        assert (espejo / "1N°22.pdf").read_bytes() == b"%PDF nueva"


class TestLosFoliosDeUnLibro:
    """Un libro se folia seguido: cada frontera entre actas se lee dos veces."""

    def test_la_mitad_buena_de_una_lectura_la_confirma_la_vecina(self):
        from resolutions.domain.acta_consejo import folios_del_libro

        # La primera esquina leyó bien el final (110) y mal el principio (40);
        # la segunda empieza en 111, que confirma ese 110.
        cadena = folios_del_libro([([40, 110], 10), ([111, 120], 10), ([121, 125], 5)])

        assert [(f.inicial, f.final) for f in cadena] == [(101, 110), (111, 120), (121, 125)]
        assert [f.leido for f in cadena] == [False, True, True]

    def test_lo_que_no_se_leyo_se_cuenta_desde_la_frontera_segura(self):
        from resolutions.domain.acta_consejo import folios_del_libro

        cadena = folios_del_libro([([1, 10], 10), ([11, 20], 10), ([], 4), ([25, 30], 6)])

        assert [(f.inicial, f.final) for f in cadena] == [(1, 10), (11, 20), (21, 24), (25, 30)]

    def test_entre_dos_lecturas_se_cree_la_que_cuadra_con_las_hojas(self):
        from resolutions.domain.acta_consejo import folios_del_libro

        # La frontera entre la segunda y la tercera se leyó 60 y 58: con 49 y 9
        # hojas desde las fronteras seguras, la buena es la 58.
        cadena = folios_del_libro([([1, 9], 9), ([10, 59], 49), ([58, 66], 9), ([67, 70], 4)])

        assert (cadena[1].final, cadena[2].inicial) == (57, 58)

    def test_sin_dos_lecturas_que_se_confirmen_no_se_inventa_nada(self):
        from resolutions.domain.acta_consejo import folios_del_libro

        assert folios_del_libro([([], 10), ([], 8)]) is None
        assert folios_del_libro([([1, 10], 10)]) is None


class TestElInventarioDeUnLibroDividido:
    def test_una_fila_por_pdf_de_sesion(self):
        from resolutions.application.inventory import rows_of

        informe = {
            "task": "inventory_file",
            "dividido": True,
            "tipo_documental": "ACTA DE CONSEJO",
            "inventario_actas": [
                {"acta": "ACTA ORDINARIA No. 002", "fecha": "02-02-2012", "numero": "002"},
                {"acta": "ACTA EXTRAORDINARIA No. 017", "fecha": "16-08-2012", "numero": "017"},
            ],
            "sesiones": [
                {"orden": 1, "nombre": "ACTA ORDINARIA No. 002 - 02-02-2012", "desde": 1, "hasta": 4},
                {"orden": 2, "nombre": "ACTA EXTRAORDINARIA No. 017 - 16-08-2012", "desde": 5, "hasta": 7},
            ],
            "outputs": ["libro/01_ACTA-ORDINARIA-NO-002.pdf", "libro/02_ACTA-EXTRAORDINARIA-NO-017.pdf"],
        }

        filas = rows_of(informe)

        assert [(f["code"], f["file_name"], f["first_page"], f["last_page"]) for f in filas] == [
            ("002", "libro/01_ACTA-ORDINARIA-NO-002.pdf", 1, 4),
            ("017", "libro/02_ACTA-EXTRAORDINARIA-NO-017.pdf", 5, 7),
        ]
        assert filas[1]["fecha"] == "16-08-2012"

    def test_sin_dividir_sigue_siendo_una_fila(self):
        from resolutions.application.inventory import rows_of

        informe = {"task": "inventory_file", "inventario": "a__inventario.xlsx", "page_count": 7}

        assert len(rows_of(informe)) == 1


class TestLaPortadaNoSeFolia:
    def test_no_cuenta_como_hoja_foliada(self):
        # Sin medir tinta todas las hojas cuentan como foliadas, menos la
        # portada separadora: una mota en su esquina no la vuelve folio.
        outcome = InventariarActa().execute(_Fuente(_libro()), document_name="libro.pdf")

        assert [fila.folios for fila in outcome.filas] == [3, 2]


def test_la_tarjeta_lista_los_pdf_y_el_excel_del_trabajo(client):
    from resolutions.api import main

    carpeta = main.contexto.settings.output_dir / "trabajo1" / "libro"
    carpeta.mkdir(parents=True)
    for nombre in ("10_ACTA-C.pdf", "02_ACTA-B.pdf", "01_ACTA-A.pdf"):
        (carpeta / nombre).write_bytes(b"%PDF-1.4")
    (carpeta.parent / "libro__inventario.xlsx").write_bytes(b"xlsx")

    respuesta = client.get("/api/jobs/trabajo1/archivos").json()

    assert [a["ruta"] for a in respuesta["archivos"]] == [
        "libro/01_ACTA-A.pdf",
        "libro/02_ACTA-B.pdf",
        "libro/10_ACTA-C.pdf",
    ]
    assert respuesta["inventario"] == "libro__inventario.xlsx"
    assert client.get("/api/jobs/no-existe/archivos").status_code == 404


class TestQueActasSeParten:
    """Un libro se parte por cada acta del consejo, y por nada más."""

    def test_el_membrete_corrido_con_otro_numero_no_parte_el_acta(self):
        from resolutions.domain.acta_consejo import actas_del_pdf

        # La segunda hoja del acta 04 lleva el orden del día y la fecha, y un
        # membrete copiado de otra plantilla: «Acta No. 20-2010». Es una errata,
        # no un acta nueva.
        libro = [
            acta("EXTRAORDINARIA", "05", "Martes 1 de marzo de 2011"),
            acta("EXTRAORDINARIA", "04", "Martes 15 de febrero de 2011"),
            MEMBRETE + "Acta No. 20-2010\nConsejo de Facultad\nORDEN DEL DÍA\nFECHA: 15 de febrero\n",
            acta("EXTRAORDINARIA", "03", "Martes 1 de febrero de 2011"),
        ]

        assert [(t.desde, t.hasta) for t in actas_del_pdf(libro).tramos] == [(1, 1), (2, 3), (4, 4)]

    def test_el_acta_de_otro_organo_es_un_anexo(self):
        from resolutions.domain.acta_consejo import actas_del_pdf

        libro = [
            acta("ORDINARIA", "009", "Lunes 2 de marzo de 2009"),
            "PROCESO DE REACREDITACIÓN\nACTA No 01\nFECHA: 24 de febrero de 2009\nHORA: 12:30\nLUGAR: Decanatura\n",
            "REUNIÓN DEPARTAMENTO DE MEDICINA ORAL\nACTA No. 02-2009\nDÍA: 11 de marzo\nLUGAR: Salón D\nHORA: 10:30\n",
            acta("ORDINARIA", "008", "Lunes 16 de febrero de 2009"),
        ]

        assert [(t.desde, t.hasta) for t in actas_del_pdf(libro).tramos] == [(1, 3), (4, 4)]


class TestLosLibrosViejos:
    """Los libros de 2000-2006: OCR pobre y el membrete corrido con la fecha."""

    @staticmethod
    def _apertura(numero, fecha):
        return (
            f"CONSEJO DE FACULTAD\nACTA No. {numero}\nFECHA:\nHORA:\nLUGAR:\n{fecha}\n"
            "08:00 HORAS\nDECANATURA\nASISTENTES: Dr. FRANKLIN BUSTILLO\n"
        )

    def test_una_hoja_del_acta_anterior_que_cita_la_fecha_no_se_la_lleva_la_siguiente(self):
        from resolutions.domain.acta_consejo import actas_del_pdf

        libro = [
            self._apertura("04", "15 DE JUNIO 2001"),
            "Consejo de Facultad\nActa No. 04-15-06-01\n3\nDa lectura al comunicado con fecha 9 de mayo/01",
            self._apertura("03", "9 DE MAYO 2001"),
        ]

        assert [(t.desde, t.hasta) for t in actas_del_pdf(libro).tramos] == [(1, 2), (3, 3)]

    def test_un_numero_leido_con_letras_lo_confirma_el_membrete_de_la_hoja_siguiente(self):
        from resolutions.domain.acta_consejo import actas_del_pdf, leer_acta

        libro = [
            self._apertura("09", "13 DE DICIEMBRE DE 2001"),
            self._apertura("OS", "2/ DE NOViEMBRE DE 2001"),
            "Consejo de Facultad\nActa No. 08-27-11-01\n2\nde actualizar las cargas académicas",
        ]

        tramos = actas_del_pdf(libro).tramos
        assert [(t.desde, t.hasta) for t in tramos] == [(1, 1), (2, 3)]
        acta = leer_acta(libro[1:])
        # El número y la fecha, del membrete corrido: «08-27-11-01».
        assert (acta.numero, acta.fecha.isoformat()) == ("08", "2001-11-27")

    @pytest.mark.parametrize(
        ("escrito", "esperada"),
        [
            ("12 DE SEPTIEMBRE DE 20Ü1", "2001-09-12"),
            ("15 DE NOVlEyBRE DEL 2000", "2000-11-15"),
            ("07 DF, DiCIFMBRF DF 2007", "2007-12-07"),
            ("26 DE JUNIO DE 200-3", "2003-06-26"),
        ],
    )
    def test_las_fechas_que_desfigura_el_ocr(self, escrito, esperada):
        from resolutions.domain.acta_consejo import leer_acta

        acta = leer_acta([self._apertura("06", escrito)])

        assert acta.fecha.isoformat() == esperada


class TestElDuenoDeCadaNombreSeLeeUnaVez:
    """H5 (2026-12-09): las constancias del espejo, una vez por versión de su carpeta, no por cada acta."""

    @staticmethod
    def _constancia(espejo, origen: str, archivo: str) -> None:
        import time

        from resolutions.api import constancia as constancias

        carpeta = espejo / constancias.CARPETA_DE_ACTAS
        carpeta.mkdir(parents=True, exist_ok=True)
        ruta = carpeta / f"{origen.replace('/', '_')}.json"
        constancias.escribir(
            ruta,
            constancias.Constancia(
                origen=origen, tamano=1, modificado_ns=1, estado=constancias.EstadoDeEntrega.COMPLETA,
                archivos=[{"ruta": archivo, "bytes": 1}],
            ),
            carpeta_existe=True,
        )
        time.sleep(0.02)

    def test_se_lee_una_vez_y_otra_vez_si_cambia(self, tmp_path, monkeypatch):
        from resolutions.api import constancia as constancias
        from resolutions.api.folders import FolderRunner

        espejo = tmp_path / "espejo"
        for i in range(3):
            self._constancia(espejo, f"UPD1/acta{i}.pdf", f"0{i}_ACTA {i}.pdf")
        leidas = []
        original = constancias.leer
        monkeypatch.setattr(constancias, "leer", lambda ruta: leidas.append(ruta) or original(ruta))
        memoria: dict = {}
        assert FolderRunner._dueno_del_nombre(espejo, "01_acta 1.pdf", "UPD1/otra.pdf", memoria) == "UPD1/acta1.pdf"
        assert FolderRunner._dueno_del_nombre(espejo, "02_ACTA 2.pdf", "UPD1/acta2.pdf", memoria) is None
        assert len(leidas) == 3
        self._constancia(espejo, "UPD1/acta9.pdf", "09_ACTA 9.pdf")
        assert FolderRunner._dueno_del_nombre(espejo, "09_ACTA 9.pdf", "UPD1/otra.pdf", memoria) == "UPD1/acta9.pdf"
        assert len(leidas) == 3 + 4
