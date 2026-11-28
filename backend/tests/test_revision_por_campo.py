"""La Revisión por campo: cada dato dudoso se confirma o se corrige, y queda en la memoria (2026-11-28).

El operador eligió qué le enseña al agente que aprende: «nombres, cédulas,
fechas y números de acta, folios y RE». La pantalla pide los datos dudosos de
un trabajo, enseña su recorte, y lo que el operador dice mueve todo junto --
la fila, el PDF, el FUID -- y deja la verdad en la memoria de lecturas.
"""

from __future__ import annotations

from pathlib import Path

import pytest

DUDA_DE_LA_CEDULA = "la cédula se leyó distinto: revísela"
DUDA_DE_LA_FECHA = "la fecha se leyó en los renglones ampliados del acta (a página entera no se entendía): revísela en el papel"
DUDA_DEL_NUMERO = "el número del acta no se leyó con certeza: revíselo"


def _pdf(ruta: Path, paginas: int = 1) -> None:
    pymupdf = pytest.importorskip("pymupdf")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as documento:
        for _ in range(paginas):
            documento.new_page().insert_text((72, 90), "ACTA DE GRADO No. 01/05 - Perez Gomez Ana")
        documento.save(ruta)


def _libro_de_actas() -> dict:
    """Un libro de actas de grado con un nombre, una cédula, una fecha, un folio y un número por mirar."""
    return {
        "tipo": "acta",
        "inventario": "LIBRO__inventario.xlsx",
        "outputs": [
            "LIBRO/01_PEREZ GOMEZ ANA - ODONTOLOGO.pdf",
            "LIBRO/02_RUIZ DIAZ PEDRO - ODONTOLOGO.pdf",
            "LIBRO/03_ACTA DE CONSEJO 12.pdf",
        ],
        "review_queue": [
            {"page": 1, "reason": DUDA_DE_LA_CEDULA},
            {"page": 3, "reason": DUDA_DEL_NUMERO},
            {"page": 1, "reason": "revisor de nombres, LIBRO.pdf: el nombre se leyó distinto en cada zona: «A» / «B»"},
        ],
        "inventario_actas": [
            {
                "tipo": "ACTA DE GRADO", "acta": "ACTA DE GRADO No. 01/05", "numero": "01/05",
                "nombre": "PEREZ GOMEZ ANA", "titulo": "ODONTOLOGO", "cedula": "45466499", "fecha": "08-03-2005",
                "folio_inicial": 12, "folio_final": 12, "folios": 1, "pagina_inicial": 1, "pagina_final": 1,
                "archivo": "LIBRO.pdf", "archivo_generado": "01_PEREZ GOMEZ ANA - ODONTOLOGO.pdf",
                "observaciones": DUDA_DE_LA_FECHA,
                "revision_del_nombre": {
                    "estado": "duda", "pagina_de_la_ficha": 1, "leido": "PERES GOMEZ ANA",
                    "lecturas": ["PERES GOMEZ ANA", "PEREZ GOMEZ ANA"], "padron": ["PEREZ GOMEZ ANA MARIA"],
                },
            },
            {
                "tipo": "ACTA DE GRADO", "acta": "ACTA DE GRADO No. 02/05", "numero": "02/05",
                "nombre": "RUIZ DIAZ PEDRO", "titulo": "ODONTOLOGO", "cedula": "73111222", "fecha": "09-03-2005",
                "folio_inicial": 13, "folio_final": 13, "folios": 1, "pagina_inicial": 2, "pagina_final": 2,
                "archivo": "LIBRO.pdf", "archivo_generado": "02_RUIZ DIAZ PEDRO - ODONTOLOGO.pdf",
                "observaciones": "el folio de la esquina no se leyó: revíselo en el papel",
            },
            {
                "tipo": "ACTA DE CONSEJO", "acta": "ACTA DE CONSEJO DE FACULTAD No. 12", "numero": 12,
                "fecha": "10-03-2005", "pagina_inicial": 3, "pagina_final": 3, "archivo": "LIBRO.pdf",
                "archivo_generado": "03_ACTA DE CONSEJO 12.pdf",
            },
        ],
    }


@pytest.fixture
def libro(client, tmp_path):
    pytest.importorskip("openpyxl")
    from resolutions.adapters.fuid_de_la_entrega import escribir_fuid
    from resolutions.api import main

    job = main.contexto.registry.create("CAJA 1/UPD3859802.pdf", tmp_path / "ya-no-esta.pdf")
    carpeta = main.contexto.settings.output_dir / job.id
    informe = _libro_de_actas()
    for salida in informe["outputs"]:
        _pdf(carpeta / salida)
    escribir_fuid(informe["inventario_actas"], carpeta / informe["inventario"])
    main.contexto.registry.mark_done(job, informe)
    return job


def _datos(client, job) -> dict:
    respuesta = client.get(f"/api/jobs/{job.id}/datos-por-revisar")
    assert respuesta.status_code == 200, respuesta.text
    return {(dato["n"], dato["campo"]): dato for dato in respuesta.json()["datos"]}


def _celdas_del_fuid(ruta: Path) -> str:
    openpyxl = pytest.importorskip("openpyxl")
    hoja = openpyxl.load_workbook(ruta).active
    return " ".join(str(celda.value) for fila in hoja.iter_rows() for celda in fila if celda.value is not None)


# -- lo que está por revisar -----------------------------------------------------------


def test_los_datos_por_revisar_salen_de_lo_que_ya_anota_el_trabajo(client, libro):
    datos = _datos(client, libro)
    assert sorted(datos) == [(1, "cedula"), (1, "fecha"), (1, "nombre"), (2, "folio"), (3, "numero")]
    nombre = datos[(1, "nombre")]
    # Lo que quedó en la fila, y lo leído antes con las demás lecturas.
    assert nombre["leido"] == "PEREZ GOMEZ ANA" and nombre["candidatos"] == ["PEREZ GOMEZ ANA MARIA"]
    assert {"motor": "lectura 1", "texto": "PERES GOMEZ ANA"} in nombre["lecturas"]
    assert "se leyó distinto" in nombre["motivo"] and nombre["archivo"] == "01_PEREZ GOMEZ ANA - ODONTOLOGO.pdf"
    assert set(nombre) == {"n", "campo", "pagina", "leido", "lecturas", "ia", "candidatos", "motivo", "archivo"}
    assert (datos[(1, "cedula")]["leido"], datos[(1, "cedula")]["motivo"]) == ("45466499", DUDA_DE_LA_CEDULA)
    assert (datos[(1, "fecha")]["leido"], datos[(1, "fecha")]["motivo"]) == ("08/03/2005", DUDA_DE_LA_FECHA)
    assert datos[(2, "folio")]["leido"] == "13" and datos[(3, "numero")]["leido"] == "12"
    assert all(dato["pagina"] == dato["n"] for dato in datos.values())
    assert client.get("/api/jobs/nada/datos-por-revisar").status_code == 404


def test_la_fecha_del_manuscrito_que_no_casa_es_una_duda(client, libro):
    """La que el área de los manuscritos deja en la fila cuando no casa con el orden del libro (2026-11-28)."""
    from resolutions.api import main
    from resolutions.application.acta_consejo import FECHA_FUERA_DEL_ORDEN

    segunda = main.contexto.registry.get(libro.id).report["inventario_actas"][1]
    segunda["observaciones"] = f"{FECHA_FUERA_DEL_ORDEN}: se leyó 09-03-2005 entre el 01-03 y el 02-03"
    datos = _datos(client, libro)
    assert datos[(2, "fecha")]["motivo"].startswith(FECHA_FUERA_DEL_ORDEN)
    assert datos[(2, "fecha")]["leido"] == "09/03/2005"


def test_el_recorte_de_cada_dato(client, libro):
    for n, campo in ((1, "nombre"), (1, "cedula"), (1, "fecha"), (2, "folio"), (3, "numero")):
        respuesta = client.get(f"/api/jobs/{libro.id}/datos/{n}/{campo}/recorte.jpg")
        assert respuesta.status_code == 200, (campo, respuesta.text)
        assert respuesta.content[:2] == b"\xff\xd8"
    assert client.get(f"/api/jobs/{libro.id}/datos/1/edad/recorte.jpg").status_code == 404
    assert client.get(f"/api/jobs/{libro.id}/datos/99/fecha/recorte.jpg").status_code == 404
    # El acta de consejo no es de ninguna persona: no tiene nombre que recortar.
    assert client.get(f"/api/jobs/{libro.id}/datos/3/nombre/recorte.jpg").status_code == 404


# -- corregir y confirmar ----------------------------------------------------------------


def test_corregir_la_fecha_mueve_la_fila_y_el_fuid_y_la_aprende(client, libro, administrador):
    from resolutions.api import main
    from resolutions.domain.aprendizaje import FECHA, OPERADOR_CORRIGIO

    url = f"/api/jobs/{libro.id}/datos/1/fecha"
    assert client.put(url, json={"valor": "03/03/2005"}).status_code == 401
    assert client.put(url, json={"valor": "31/02/2005"}, headers=administrador).status_code == 422
    respuesta = client.put(url, json={"valor": "3-3-2005", "confirmar": False}, headers=administrador)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["valor"] == "03/03/2005" and respuesta.json()["estado"] == "corregido por el operador"

    fila = main.contexto.registry.get(libro.id).report["inventario_actas"][0]
    # La fila guarda la fecha como la lee su FUID, con guiones.
    assert fila["fecha"] == "03-03-2005"
    assert fila["revision_de_los_datos"]["fecha"]["estado"] == "corregido por el operador"
    assert "fecha corregido por el operador; se leyó «08/03/2005»" in fila["observaciones"]
    celdas = _celdas_del_fuid(main.contexto.settings.output_dir / libro.id / "LIBRO__inventario.xlsx")
    assert "03/03/2005" in celdas and "08/03/2005" not in celdas
    # Ya no está por revisar, y lo demás sigue.
    assert sorted(_datos(client, libro)) == [(1, "cedula"), (1, "nombre"), (2, "folio"), (3, "numero")]
    # La verdad, en la memoria, con lo que se había leído y su recorte.
    (verdad,) = main.contexto.memoria.verdades(campo=FECHA)
    assert (verdad.valor, verdad.leido, verdad.fuente) == ("03/03/2005", "08/03/2005", OPERADOR_CORRIGIO)
    assert (verdad.libro, verdad.habilidad, verdad.pagina, verdad.fila) == ("UPD3859802", "actas-de-grado", 1, "1")
    assert verdad.huella_del_recorte and main.contexto.memoria.recorte(verdad.huella_del_recorte)


def test_confirmar_la_cedula_la_saca_de_la_cola(client, libro, administrador):
    from resolutions.api import main
    from resolutions.domain.aprendizaje import CEDULA, OPERADOR_CONFIRMO

    respuesta = client.put(f"/api/jobs/{libro.id}/datos/1/cedula", json={"valor": "", "confirmar": True}, headers=administrador)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["estado"] == "confirmado por el operador" and respuesta.json()["avisos"] == []
    informe = main.contexto.registry.get(libro.id).report
    assert DUDA_DE_LA_CEDULA not in [entrada["reason"] for entrada in informe["review_queue"]]
    # La duda del nombre de esa misma hoja sigue en la cola.
    assert any("revisor de nombres" in entrada["reason"] for entrada in informe["review_queue"])
    (verdad,) = main.contexto.memoria.verdades(campo=CEDULA)
    assert (verdad.valor, verdad.leido, verdad.fuente) == ("45466499", None, OPERADOR_CONFIRMO)
    # Con el nombre aún por mirar, la cédula no va al padrón: no puede mandar por ella.
    assert main.contexto.padron.personas() == []
    assert (1, "cedula") not in _datos(client, libro)


def test_el_folio_y_el_numero_del_acta(client, libro, administrador):
    from resolutions.api import main

    assert client.put(f"/api/jobs/{libro.id}/datos/2/folio", json={"valor": "14-13"}, headers=administrador).status_code == 422
    respuesta = client.put(f"/api/jobs/{libro.id}/datos/2/folio", json={"valor": "13-14"}, headers=administrador)
    assert respuesta.status_code == 200, respuesta.text
    respuesta = client.put(f"/api/jobs/{libro.id}/datos/3/numero", json={"valor": "13"}, headers=administrador)
    assert respuesta.status_code == 200, respuesta.text
    _, segunda, consejo = main.contexto.registry.get(libro.id).report["inventario_actas"]
    assert (segunda["folio_inicial"], segunda["folio_final"]) == (13, 14)
    # El número va en el encabezado del acta, que es lo que lee su FUID, y en su número suelto.
    assert (consejo["acta"], consejo["numero"]) == ("ACTA DE CONSEJO DE FACULTAD No. 13", 13)
    assert DUDA_DEL_NUMERO not in [e["reason"] for e in main.contexto.registry.get(libro.id).report["review_queue"]]
    assert {campo for (_, campo) in _datos(client, libro)} == {"nombre", "cedula", "fecha"}


def test_el_nombre_por_campo_va_al_padron_y_a_la_memoria(client, libro, administrador):
    from resolutions.api import main
    from resolutions.domain.aprendizaje import NOMBRE

    respuesta = client.put(f"/api/jobs/{libro.id}/datos/1/nombre", json={"valor": "perez gomez ana maria"}, headers=administrador)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["archivo"] == "01_PEREZ GOMEZ ANA MARIA - ODONTOLOGO.pdf"
    assert (main.contexto.settings.output_dir / libro.id / "LIBRO" / "01_PEREZ GOMEZ ANA MARIA - ODONTOLOGO.pdf").is_file()
    (persona,) = main.contexto.padron.personas()
    assert (persona.nombre, persona.cedula, persona.leido) == ("PEREZ GOMEZ ANA MARIA", "45466499", "PEREZ GOMEZ ANA")
    (verdad,) = main.contexto.memoria.verdades(campo=NOMBRE)
    assert (verdad.valor, verdad.leido) == ("PEREZ GOMEZ ANA MARIA", "PEREZ GOMEZ ANA")
    assert verdad.lecturas == {"lectura 1": "PERES GOMEZ ANA", "lectura 2": "PEREZ GOMEZ ANA"}


def test_corregir_la_cedula_de_una_historia_renombra_su_pdf(client, administrador, tmp_path):
    from resolutions.api import main

    job = main.contexto.registry.create("UPD1.pdf", tmp_path / "ya-no-esta.pdf")
    viejo = "01_CAMPO-TORREGROZA-ETILVIA-LEONOR-49731465.pdf"
    _pdf(main.contexto.settings.output_dir / job.id / "UPD1" / viejo)
    main.contexto.registry.mark_done(job, {
        "tipo": "historia-academica",
        "outputs": [f"UPD1/{viejo}"],
        "integridad_de_los_datos": {"hallazgos": [
            {"documento": viejo, "pagina": 23, "campo": "identificacion", "gravedad": "duda", "texto": "la cédula no cuadra con el código"},
            {"documento": viejo, "pagina": 23, "campo": "codigo", "gravedad": "duda", "texto": "el código no es de su año"},
        ]},
        "inventario_actas": [{
            "tipo": "HISTORIA ACADEMICA", "nombre": "CAMPO TORREGROZA ETILVIA LEONOR", "cedula": "49731465",
            "folios": 2, "pagina_inicial": 23, "pagina_final": 24, "archivo": "UPD1.pdf", "archivo_generado": viejo,
            "observaciones": "",
        }],
    })
    datos = _datos(client, job)
    assert list(datos) == [(1, "cedula")] and datos[(1, "cedula")]["motivo"] == "la cédula no cuadra con el código"
    respuesta = client.put(f"/api/jobs/{job.id}/datos/1/cedula", json={"valor": "49.731.466"}, headers=administrador)
    assert respuesta.status_code == 200, respuesta.text
    nuevo = "01_CAMPO-TORREGROZA-ETILVIA-LEONOR-49731466.pdf"
    assert respuesta.json()["archivo"] == nuevo
    assert (main.contexto.settings.output_dir / job.id / "UPD1" / nuevo).is_file()
    informe = main.contexto.registry.get(job.id).report
    assert informe["inventario_actas"][0]["cedula"] == "49731466" and informe["outputs"] == [f"UPD1/{nuevo}"]
    # El nombre no estaba por mirar: la cédula del operador va al padrón con él.
    (persona,) = main.contexto.padron.personas()
    assert (persona.nombre, persona.cedula, persona.fuente) == ("CAMPO TORREGROZA ETILVIA LEONOR", "49731466", "corregido por el operador")
    assert _datos(client, job) == {}


# -- los endpoints viejos también enseñan -----------------------------------------------------


def test_el_endpoint_viejo_del_nombre_deja_su_verdad(client, libro, administrador):
    from resolutions.api import main

    respuesta = client.put(f"/api/jobs/{libro.id}/nombres/1", json={"nombre": "PEREZ GOMEZ ANA"}, headers=administrador)
    assert respuesta.status_code == 200, respuesta.text
    assert set(respuesta.json()) == {"nombre", "archivo_generado", "estado", "avisos"}
    assert respuesta.json()["estado"] == "confirmado por el operador"
    (verdad,) = main.contexto.memoria.verdades()
    assert (verdad.campo, verdad.valor, verdad.leido, verdad.fuente) == ("nombre", "PEREZ GOMEZ ANA", None, "confirmado por el operador")


RE = "RE8673202103319"


@pytest.fixture
def correspondencia(client, tmp_path):
    from resolutions.api import main

    job = main.contexto.registry.create("UPD1.pdf", tmp_path / "ya-no-esta.pdf")
    _pdf(main.contexto.settings.output_dir / job.id / "UPD1" / "01_DERECHO-DE-PETICION.pdf", paginas=2)
    main.contexto.registry.mark_done(job, {
        "groups": [{"code": "01", "type": "DERECHO DE PETICION", "pages": [1, 2]}],
        "outputs": ["UPD1/01_DERECHO-DE-PETICION.pdf"],
        "inventory": {"items": [{"file_name": "UPD1/01_DERECHO-DE-PETICION.pdf", "page_numbers": [1, 2]}]},
        "review_queue": [{"page": 1, "reason": f"RE por confirmar, el nombre va sin él hasta que se confirme en la Revisión: {RE} (…)"}],
        "evidencia": {"re": {"1": {
            "estado": "requiere validación", "valor_original": "RE86732021033A", "lectores": ["tesseract"],
            "candidatos": [{"valor": RE, "motivo": "una sola lectura de letra a mano"}],
        }}},
    })
    return job


def test_el_re_por_campo_y_por_el_endpoint_viejo(client, correspondencia, administrador):
    from resolutions.api import main
    from resolutions.domain.aprendizaje import OPERADOR_CONFIRMO, OPERADOR_CORRIGIO

    datos = _datos(client, correspondencia)
    assert list(datos) == [(1, "re")]
    dato = datos[(1, "re")]
    assert (dato["leido"], dato["candidatos"], dato["pagina"]) == (None, [RE], 1)
    assert dato["lecturas"] == [{"motor": "tesseract", "texto": "RE86732021033A"}]
    assert client.get(f"/api/jobs/{correspondencia.id}/datos/1/re/recorte.jpg").content[:2] == b"\xff\xd8"
    assert client.put(f"/api/jobs/{correspondencia.id}/datos/1/re", json={"valor": "RE86"}, headers=administrador).status_code == 422

    # El candidato, confirmado.
    respuesta = client.put(f"/api/jobs/{correspondencia.id}/datos/1/re", json={"valor": RE, "confirmar": True}, headers=administrador)
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json()["estado"] == "confirmado por el operador"
    assert respuesta.json()["archivo"] == f"UPD1/01_DERECHO-DE-PETICION-{RE}.pdf"
    assert _datos(client, correspondencia) == {}
    # Y luego corregido por la Revisión del RE de siempre: también deja su verdad.
    otro = "RE8673202103320"
    respuesta = client.put(f"/api/jobs/{correspondencia.id}/re/1", json={"re": otro}, headers=administrador)
    assert respuesta.status_code == 200, respuesta.text
    primera, segunda = main.contexto.memoria.verdades(campo="re")
    assert (primera.valor, primera.fuente, primera.leido) == (RE, OPERADOR_CONFIRMO, None)
    assert (segunda.valor, segunda.fuente, segunda.leido) == (otro, OPERADOR_CORRIGIO, RE)
    assert primera.lecturas["tesseract"] == "RE86732021033A" and primera.huella_del_recorte


def test_el_servicio_dice_que_sabe_revisar_por_campo(client):
    salud = client.get("/api/health").json()
    assert salud["api_revision"] == 29 and "datos-por-revisar" in salud["features"]


def test_la_constancia_del_destino_recibe_el_dato_sin_perder_el_nombre():
    """Sin la corrida, el dato corregido va a la fila de la constancia; cómo se revisó el nombre se queda."""
    from types import SimpleNamespace

    from resolutions.api.correccion_en_el_destino import _en_la_constancia

    revision = {"estado": "confirmado por el operador"}
    fila = {"pagina_inicial": 1, "nombre": "PEREZ GOMEZ ANA", "archivo_generado": "01_A.pdf", "fecha": "08-03-2005", "revision_del_nombre": revision}
    constancia = SimpleNamespace(archivos=[], actas=[fila])
    viejo = {"nombre": "PEREZ GOMEZ ANA", "archivo": "01_A.pdf", "salida": "LIBRO/01_A.pdf"}
    nuevo = {**viejo, "revision_del_nombre": revision, "datos": {"fecha": "03-03-2005"}}
    assert _en_la_constancia(constancia, 1, viejo, nuevo)
    assert fila["fecha"] == "03-03-2005" and fila["revision_del_nombre"] == revision
