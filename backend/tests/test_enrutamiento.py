"""A qué camino va un PDF según lo que digan sus páginas.

El caso que obliga a que esto exista es real y costoso: una caja de
correspondencia de 125 páginas subida con «Dividir en documentos» salió como un
solo documento de la 37 a la 125, con 37 hojas en revisión. El agrupador por
código había encontrado un número suelto a media caja y lo había hecho mandar
hasta el final, porque es lo único que sabe hacer. Ninguna de sus páginas decía
ser una resolución.
"""

import pytest

from resolutions.api import worker
from resolutions.application.task import TaskKind
from resolutions.domain.doctype import DocumentType


@pytest.fixture
def rutas(monkeypatch):
    """Sustituye los tres destinos por marcadores, para ver a cuál se va."""
    visitados = []
    for nombre in ("_split_job", "_record_split_job", "_segment_job"):
        def marcar(payload, task, _n=nombre, **kwargs):
            visitados.append((_n, task))
            return {"ruta": _n}
        monkeypatch.setattr(worker, nombre, marcar)
    monkeypatch.setattr(worker, "_anunciar", lambda *a, **k: None)
    return visitados


def payload(task: TaskKind) -> dict:
    return {"job_id": "t", "source": "x.pdf", "filename": "x.pdf",
            "task": str(task), "settings": {"ocr_language": "spa"}}


def reconoce(monkeypatch, tipo):
    monkeypatch.setattr(worker, "_recognise", lambda _p: tipo)


class TestLoQueElPapelDiceSerMandaSobreLaAccion:
    def test_una_caja_sin_tipo_reconocible_se_separa_por_continuidad(
        self, rutas, monkeypatch
    ):
        """El desvío. Sin él, esto habría ido al agrupador por código."""
        reconoce(monkeypatch, DocumentType.DESCONOCIDO)
        worker.process_document_job(payload(TaskKind.SPLIT))
        assert rutas == [("_segment_job", TaskKind.SEGMENT)]

    def test_un_legajo_de_resoluciones_sigue_yendo_al_agrupador(
        self, rutas, monkeypatch
    ):
        reconoce(monkeypatch, DocumentType.RESOLUCION)
        worker.process_document_job(payload(TaskKind.SPLIT))
        assert rutas[0][0] == "_split_job"

    def test_un_libro_de_diplomas_sigue_yendo_al_suyo(self, rutas, monkeypatch):
        reconoce(monkeypatch, DocumentType.DIPLOMA)
        worker.process_document_job(payload(TaskKind.SPLIT))
        assert rutas[0][0] == "_record_split_job"

    def test_un_legajo_de_matriculas_se_parte_por_estudiante(self, rutas, monkeypatch):
        """El desvío que faltaba.

        `matricula_split.group_by_student` estaba escrito y probado, y este
        enrutador sólo nombraba a los diplomas: un legajo de matrículas subido
        con «dividir» se iba al agrupador por código de resolución, que busca en
        sus páginas un número que ninguna lleva. Salía un solo documento con el
        legajo entero, o uno por cada número suelto que el OCR creyera ver.
        """
        reconoce(monkeypatch, DocumentType.MATRICULA)
        worker.process_document_job(payload(TaskKind.SPLIT))
        assert rutas[0][0] == "_record_split_job"

    def test_y_tambien_cuando_se_pidio_inventariar_a_la_vez(self, rutas, monkeypatch):
        """Las dos salidas de una sola lectura, igual que en los diplomas."""
        reconoce(monkeypatch, DocumentType.MATRICULA)
        worker.process_document_job(payload(TaskKind.BOTH))
        assert rutas[0] == ("_record_split_job", TaskKind.BOTH)

    def test_separar_por_documento_no_pasa_por_el_reconocedor(
        self, rutas, monkeypatch
    ):
        """Y no debe: reconocer cuesta doce pasadas de OCR que este camino no usa.

        Se cuentan las llamadas en vez de reventar en ellas: la versión que
        lanzaba un `AssertionError` pasaba en verde aunque el aviso de la ruta
        sí reconocía, porque el aviso se traga cualquier excepción -- y así se
        coló el OCR de doce hojas en cada PDF de correspondencia (2026-12-04).
        """
        llamadas = []
        monkeypatch.setattr(worker, "_recognise", lambda _p: llamadas.append(1))
        worker.process_document_job(payload(TaskKind.SEGMENT))
        assert rutas == [("_segment_job", TaskKind.SEGMENT)]
        assert llamadas == []

    def test_el_aviso_de_separar_sale_del_patron_gratis(self, monkeypatch):
        """Lo que la capa de texto ya dice basta para avisar, sin OCR."""
        from types import SimpleNamespace

        recibidos = []
        monkeypatch.setattr(worker, "_anunciar", lambda *a, **k: None)
        monkeypatch.setattr(worker, "_segment_job", lambda _p, _t, avisos: recibidos.append(avisos) or {})
        monkeypatch.setattr(
            worker,
            "_reconocimiento_gratis",
            lambda _p: SimpleNamespace(tipo=DocumentType.RESOLUCION, por="contenido", motivo="marcadores"),
        )
        llamadas = []
        monkeypatch.setattr(worker, "_recognise", lambda _p: llamadas.append(1))
        worker.process_document_job(payload(TaskKind.SEGMENT))
        assert llamadas == []
        assert len(recibidos) == 1 and len(recibidos[0]) == 1
        assert "resoluciones" in recibidos[0][0]


class TestLoQueElDesvioNoSeLleva:
    def test_dividir_e_inventariar_no_se_desvia(self, rutas, monkeypatch):
        """Separar por continuidad no levanta FUID.

        Desviarlo dejaría al operador sin el inventario que pidió y sin que
        nadie se lo dijera, que es peor que darle un reparto discutible.
        """
        reconoce(monkeypatch, DocumentType.DESCONOCIDO)
        worker.process_document_job(payload(TaskKind.BOTH))
        assert rutas[0][0] == "_split_job"

    def test_una_averia_del_reconocedor_no_cambia_de_ruta_a_nadie(
        self, rutas, monkeypatch, tmp_path
    ):
        """Cae al camino de siempre, que es el comportamiento conservador.

        Cubre la avería de la lectura -- Tesseract ausente, una muestra que no se
        puede sacar. Abrir el PDF queda fuera de esa protección: un archivo que
        PyMuPDF no puede abrir sigue reventando el trabajo, aquí y en las demás
        rutas, y arreglarlo es otra conversación.
        """
        import pymupdf

        from resolutions.application import inventory_document

        vacio = tmp_path / "x.pdf"
        documento = pymupdf.open()
        documento.new_page()
        documento.save(vacio)
        documento.close()

        class Averiado:
            def __init__(self, *_a, **_k):
                pass

            def identify(self, _source):
                raise RuntimeError("tesseract no está")

        monkeypatch.setattr(inventory_document, "InventoryDocument", Averiado)
        datos = payload(TaskKind.SPLIT)
        datos["source"] = str(vacio)
        worker.process_document_job(datos)
        assert rutas[0][0] == "_split_job"


class TestElAvisoDeQueLaAccionNoPega:
    """Avisa y deja seguir. La elección de la acción es del operador.

    Un legajo de resoluciones separado por continuidad devuelve el doble de
    unidades y media caja en revisión, porque lo único que distingue una
    resolución de la siguiente es el número impreso que esa ruta no lee. Medido
    sobre "RESOLUCIONES 00072-00094.pdf": 29 resoluciones y cero revisiones por
    su camino, contra 63 documentos y 112 páginas a revisar por el otro.
    """

    def test_avisa_cuando_el_papel_dice_ser_otra_cosa(self, monkeypatch):
        monkeypatch.setattr(worker, "_anunciar", lambda *a, **k: None)
        avisos = worker._aviso_de_ruta(payload(TaskKind.SEGMENT), DocumentType.RESOLUCION)
        assert len(avisos) == 1
        assert "resoluciones" in avisos[0]
        assert "Dividir en documentos" in avisos[0]

    def test_no_avisa_de_una_caja_revuelta(self, monkeypatch):
        monkeypatch.setattr(worker, "_anunciar", lambda *a, **k: None)
        avisos = worker._aviso_de_ruta(payload(TaskKind.SEGMENT), DocumentType.DESCONOCIDO)
        assert avisos == []

    def test_una_averia_del_reconocedor_no_inventa_un_aviso(self, monkeypatch):
        """`None` es "no pude", y de eso no se avisa a nadie."""
        monkeypatch.setattr(worker, "_anunciar", lambda *a, **k: None)
        assert worker._aviso_de_ruta(payload(TaskKind.SEGMENT), None) == []

    def test_el_desvio_no_vuelve_a_reconocer(self, monkeypatch, rutas):
        """Ya se preguntó una vez; doce pasadas de OCR no se pagan dos veces."""
        llamadas = []
        def contar(_p):
            llamadas.append(1)
            return DocumentType.DESCONOCIDO
        monkeypatch.setattr(worker, "_recognise", contar)
        worker.process_document_job(payload(TaskKind.SPLIT))
        assert len(llamadas) == 1

    def test_el_aviso_llega_al_informe_y_no_solo_al_progreso(self, tmp_path):
        """El progreso se ve mientras corre; el informe se lee después.

        Se corre la ruta de verdad sobre una caja de una hoja: lo que el
        despachador reunió como aviso tiene que salir en el informe tal cual.
        """
        pymupdf = pytest.importorskip("pymupdf")
        from resolutions.api.settings import Settings

        documento = pymupdf.open()
        documento.new_page().insert_text((72, 72), "NOTIFICACION POR AVISO")
        caja = tmp_path / "caja.pdf"
        documento.save(caja)
        documento.close()

        informe = worker._segment_job(
            {
                "job_id": "t",
                "source": str(caja),
                "filename": "caja.pdf",
                "task": str(TaskKind.SEGMENT),
                "settings": Settings(output_dir=tmp_path / "salida").as_worker_payload(),
            },
            TaskKind.SEGMENT,
            avisos=["las páginas dicen ser un legajo de resoluciones"],
        )
        assert informe["notices"] == ["las páginas dicen ser un legajo de resoluciones"]

    def test_si_se_pide_por_tramite_se_usa_la_agrupacion_por_tramite(self, monkeypatch, tmp_path):
        """La opción elegida debe cambiar el agrupador, no sólo el nombre."""
        from datetime import date

        import pymupdf

        import resolutions.application.agrupacion as agrupacion_mod
        from resolutions.api.settings import Settings
        from resolutions.application.agrupacion import PaginasLeidas, PorTramite

        documento = pymupdf.open()
        pagina = documento.new_page()
        pagina.insert_text((72, 72), "N° PQR: RE4310202207352")
        caja = tmp_path / "caja.pdf"
        documento.save(caja)
        documento.close()

        llamadas = []

        def fake_agrupar_por_tramite(grupos, leidas, anexos, retenidas=None, sellos=None, continuan=()):
            llamadas.append((grupos, leidas, anexos))
            return PorTramite(
                grupos=grupos,
                anexos={},
                paginas=sum(len(g.page_numbers) for g in grupos.groups),
                en_revision=[],
                agrupo=True,
            )

        monkeypatch.setattr(agrupacion_mod, "agrupar_por_mes", lambda *a, **k: pytest.fail("se usó mes en vez de trámite"))
        monkeypatch.setattr(agrupacion_mod, "agrupar_por_tramite", fake_agrupar_por_tramite)
        monkeypatch.setattr(
            agrupacion_mod,
            "leer_paginas",
            lambda *a, **k: PaginasLeidas(
                fechas={1: date(2022, 8, 18)},
                tipos={1: "RECLAMO"},
                asuntos={1: "RECLAMO"},
                con_ocr=0,
                textos={1: "N° PQR: RE4310202207352"},
            ),
        )
        monkeypatch.setattr(worker, "_anunciar", lambda *a, **k: None)
        monkeypatch.setattr(worker, "_escribir_planilla", lambda *a, **k: None)

        informe = worker._segment_job(
            {
                "job_id": "t",
                "source": str(caja),
                "filename": "caja.pdf",
                "task": str(TaskKind.SEGMENT),
                "agrupar": "tramite",
                "settings": Settings(output_dir=tmp_path / "salida").as_worker_payload(),
            },
            TaskKind.SEGMENT,
        )

        assert llamadas
        assert informe["agrupar"] == "tramite"


class TestLoQueYaSeSabeDelDocumentoViajaConElTrabajo:
    """La lectura no vuelve a muestrear lo que el despachador ya decidió.

    Reconocer cuesta una muestra de doce páginas -- doce pasadas de OCR en un
    escaneo -- y ocurría dos veces por trabajo: una aquí, para elegir la ruta, y
    otra dentro de la lectura, que no sabía que ya se había hecho.
    """

    @pytest.fixture
    def recibido(self, monkeypatch):
        llegado = {}

        def marcar(payload, task, tipo=None):
            llegado["tipo"] = tipo
            return {"ruta": "_record_split_job"}

        monkeypatch.setattr(worker, "_record_split_job", marcar)
        monkeypatch.setattr(worker, "_anunciar", lambda *a, **k: None)
        return llegado

    def test_el_tipo_declarado_por_el_operador_llega_a_la_lectura(self, recibido):
        worker.process_document_job({**payload(TaskKind.SPLIT), "tipo": "diploma"})
        assert recibido["tipo"] is DocumentType.DIPLOMA

    def test_y_tambien_el_reconocido_por_la_muestra(self, recibido, monkeypatch):
        reconoce(monkeypatch, DocumentType.MATRICULA)
        worker.process_document_job(payload(TaskKind.SPLIT))
        assert recibido["tipo"] is DocumentType.MATRICULA
