"""El operador manda en todas las habilidades (2026-11-28).

Hasta hoy, el nombre que el operador corrigió o confirmó para una cédula sólo
se tomaba en las historias (``_nombres_del_operador``), y sólo si lo leído se le
parecía. Desde la fase 1 del agente que aprende, el revisor de nombres común lo
toma en todas: la persona del operador se reconoce por su cédula aunque lo
leído no se le parezca, no se le pregunta a la IA por ella, y si no se le
parece en nada queda a la vista de la Revisión. El padrón guarda también lo
leído, sin dejar de leer sus líneas de antes.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from resolutions.adapters.padron_jsonl import PadronEnArchivo
from resolutions.application.revisor_de_nombres import PorRevisar, revisar_los_nombres
from resolutions.domain.padron import (
    ACTA_DE_GRADO,
    CONFIRMADO_POR_EL_OPERADOR,
    CORREGIDO_POR_EL_OPERADOR,
    IndiceDelPadron,
    Persona,
)
from resolutions.domain.revision_de_nombres import (
    CONFIRMADO,
    CORREGIDO,
    ESTADO_DE_LA_FILA,
    POR_MIRAR,
)


class Juez:
    """La IA que mira el renglón: anota a quién se le preguntó y contesta lo primero que se le dio."""

    def __init__(self):
        self.preguntas: list[str] = []

    def resumir(self, texto, imagen=None):
        self.preguntas.append(texto)
        return texto.split("\n", 1)[0].removeprefix("- ")


def test_la_persona_del_operador_se_reconoce_por_su_cedula():
    padron = IndiceDelPadron([
        Persona("MENDOZA MORENO CARMEN SOFIA", "22793650", CORREGIDO_POR_EL_OPERADOR),
        Persona("MENDOZA MORENO CARMEN SOFIA", "22793650", CONFIRMADO_POR_EL_OPERADOR, leido="MENDOZA MORENO REARMEN SIGRIA"),
        Persona("ARIZA TORRES LASTENIA", "30768934", ACTA_DE_GRADO),
    ])
    # Aunque lo leído no se le parezca: «por_la_cedula» exige el mismo estudiante, «del_operador» no.
    assert padron.por_la_cedula("REARMEN SIGRIA GOMEZ PATO", "22793650") is None
    persona = padron.del_operador("22.793.650")
    assert persona is not None and persona.fuente == CONFIRMADO_POR_EL_OPERADOR
    # Lo que el bot leyó en otro documento no manda por la cédula.
    assert padron.del_operador("30768934") is None and padron.del_operador(None) is None


def test_en_cualquier_habilidad_manda_lo_del_operador_sin_preguntarle_a_la_ia():
    padron = IndiceDelPadron([
        Persona("MENDOZA MORENO CARMEN SOFIA", "22793650", CORREGIDO_POR_EL_OPERADOR),
        Persona("GOMEZ RODRIGUEZ VALIA ESTHER", "49731465", CORREGIDO_POR_EL_OPERADOR),
    ])
    juez = Juez()
    relecturas = []
    personas = [
        # Leído con otras letras: el mismo estudiante.
        PorRevisar("a", ["MENDOZA MORENO REARMEN SIGRIA", "MENDOSA MORENO KARMAN SIGIA"], cedula="22793650", imagen=lambda: b"a"),
        # Leído tan mal que no se le parece: manda igual, a la vista de la Revisión.
        PorRevisar("b", ["ACUNA MEZA PEDRO"], cedula="49731465", imagen=lambda: b"b"),
        # Sin nada del operador: como siempre.
        PorRevisar("c", ["RUIZ DIAZ PEDRO"], cedula="73111222", imagen=lambda: b"c"),
    ]
    revisados = revisar_los_nombres(
        personas, padron=padron, juez=juez, releer=lambda claves: relecturas.extend(claves) or {},
    )
    assert (revisados["a"].estado, revisados["a"].nombre) == (CONFIRMADO, "MENDOZA MORENO CARMEN SOFIA")
    assert "el operador" in revisados["a"].motivo
    assert (revisados["b"].estado, revisados["b"].nombre) == (CORREGIDO, "GOMEZ RODRIGUEZ VALIA ESTHER")
    assert "no se le parece" in revisados["b"].motivo
    assert ESTADO_DE_LA_FILA[revisados["b"].estado] in POR_MIRAR
    assert ESTADO_DE_LA_FILA[revisados["a"].estado] not in POR_MIRAR
    # A la IA sólo se le preguntó por la que el operador no había mirado, y no se releyó a nadie del operador.
    assert len(juez.preguntas) == 1 and juez.preguntas[0].startswith("- RUIZ DIAZ PEDRO")
    assert "a" not in relecturas and "b" not in relecturas
    assert revisados["c"].nombre == "RUIZ DIAZ PEDRO"


def test_la_capa_comun_de_los_workers_lo_hace_igual():
    """Nóminas, certificados, historias: todos pasan por ``asegurar_los_nombres``."""
    from resolutions.api.worker.nombres_asegurados import asegurar_los_nombres

    padron = IndiceDelPadron([Persona("CASTELLAR MEZA TULIO", "9064111", CORREGIDO_POR_EL_OPERADOR)])
    informe: dict = {}
    revisados = asegurar_los_nombres(
        informe,
        [PorRevisar(7, ["CASTELLAR MESA TULIO", "CASTELAR MESA TULIO"], cedula="9064111", pagina=7)],
        taller=SimpleNamespace(settings={}, control=None),
        documento="NOMINAS 1972.pdf",
        padron=padron,
        de_pago=False,
    )
    assert revisados[7].nombre == "CASTELLAR MEZA TULIO" and revisados[7].estado == CONFIRMADO
    # No va a la cola: lo miró una persona.
    assert not informe.get("review_queue")


def test_el_padron_guarda_lo_leido_y_lee_sus_lineas_de_antes(tmp_path):
    ruta = tmp_path / "padron.jsonl"
    # Una línea de antes, sin «leido».
    ruta.write_text(json.dumps({"nombre": "CAMPO TORREGROZA ETILVIA LEONOR", "cedula": "49731465", "fuente": ACTA_DE_GRADO}) + "\n", encoding="utf-8")
    padron = PadronEnArchivo(ruta)
    corregida = Persona("PEREZ GOMEZ ANA", "45466499", CORREGIDO_POR_EL_OPERADOR, "LIBRO.pdf", "2026-11-28", leido="PERES GOMEZ ANA")
    assert padron.anotar([corregida]) == 1
    vieja, nueva = padron.personas()
    assert vieja.leido is None and vieja.nombre == "CAMPO TORREGROZA ETILVIA LEONOR"
    assert nueva == corregida
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    assert "leido" not in json.loads(lineas[0]) and json.loads(lineas[1])["leido"] == "PERES GOMEZ ANA"
    # Sin lo leído, la línea no lo lleva: el archivo de siempre.
    assert "leido" not in Persona("RUIZ DIAZ PEDRO", "73111222", ACTA_DE_GRADO).como_dict()
