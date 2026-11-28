"""El padrón por libro en las actas de grado (2026-11-28).

El operador eligió que el agente aprenda también del propio libro, como ya hacía
el libro de calificaciones con la lista de su promoción: la lista impresa de la
ceremonia, los graduados de sus actas colectivas y el alumno de cada acta ya
confirmada son candidatos del revisor de nombres. El mismo alumno aparece en
varias actas -- sus preparatorios, su grado --, y la que se leyó bien enseña a
la que no. Su propia lectura nunca es candidata de sí misma.
"""

from __future__ import annotations

from types import SimpleNamespace

from resolutions.application.acta_consejo import (
    DE_LA_LISTA_DEL_LIBRO,
    DE_UN_ACTA_DEL_LIBRO,
    ROTULO_DE_GRADO,
    en_el_libro,
    personas_del_libro,
)
from resolutions.application.revisor_de_nombres import PorRevisar, revisar_los_nombres
from resolutions.domain.historia_medicina import NombreVotado
from resolutions.domain.padron import IndiceDelPadron


def _lectura(nombre=None, *, cedula=None, dudoso=False, ceremonia=False, desde=1, hasta=1, colectiva=False, graduados=(), rotulo=ROTULO_DE_GRADO):
    return SimpleNamespace(
        tramo=SimpleNamespace(ceremonia=ceremonia, desde=desde, hasta=hasta),
        acta=SimpleNamespace(rotulo=rotulo, nombre=nombre, cedula=cedula),
        nombre_dudoso=dudoso,
        colectiva=colectiva,
        graduados=list(graduados),
    )


def _graduado(orden, nombre, cedula=None):
    return SimpleNamespace(orden=orden, nombre=nombre, cedula=cedula)


LECTURAS = [
    _lectura(ceremonia=True, desde=1, hasta=1),
    _lectura("ESPRIELLA DE LA HOZ JUAN", cedula="45.466.499"),
    _lectura("ESPIULLA DE LA HOZ JUAN", dudoso=True),
    _lectura(colectiva=True, graduados=[_graduado(1, "VARELA ESCUDERO NURY", "33100200"), _graduado(2, None)]),
    _lectura("ACTA DE CONSEJO DE FACULTAD", rotulo="ACTA DE CONSEJO"),
]
PAGINAS = ["LISTADO DE GRADUANDOS\nMENDOZA MORENO CARMEN SOFIA\nnota a mano en minusculas\nMSCSDSS XXXXXXX\n"]


def test_las_personas_del_libro():
    personas = personas_del_libro(LECTURAS, PAGINAS)
    vistos = [(p.nombre, p.cedula, p.fuente, p.documento) for p in personas]
    assert ("MENDOZA MORENO CARMEN SOFIA", None, DE_LA_LISTA_DEL_LIBRO, en_el_libro("lista")) in vistos
    assert ("ESPRIELLA DE LA HOZ JUAN", "45466499", DE_UN_ACTA_DEL_LIBRO, en_el_libro(1)) in vistos
    assert ("VARELA ESCUDERO NURY", "33100200", DE_UN_ACTA_DEL_LIBRO, en_el_libro((3, 1))) in vistos
    # La dudosa no enseña; el renglón que no es un nombre, tampoco; ni el acta de consejo.
    nombres = [p.nombre for p in personas]
    assert "ESPIULLA DE LA HOZ JUAN" not in nombres and "MSCSDSS XXXXXXX" not in nombres
    assert "ACTA DE CONSEJO DE FACULTAD" not in nombres
    # Nada es del operador: sólo candidatos.
    assert not any(p.del_operador for p in personas)
    assert personas_del_libro(LECTURAS) == [p for p in personas if p.fuente == DE_UN_ACTA_DEL_LIBRO]


def test_el_acta_bien_leida_es_candidata_de_la_dudosa_y_no_de_si_misma():
    padron = IndiceDelPadron(personas_del_libro(LECTURAS, PAGINAS))
    preguntas = []

    class Juez:
        def resumir(self, texto, imagen=None):
            preguntas.append(texto)
            return "ESPRIELLA DE LA HOZ JUAN"

    personas = [
        PorRevisar(
            1, ["ESPRIELLA DE LA HOZ JUAN"], imagen=lambda: b"1", pagina=2, origen=en_el_libro(1),
            votado=NombreVotado("ESPRIELLA DE LA HOZ JUAN", "ESPRIELLA DE LA HOZ JUAN", ()),
        ),
        PorRevisar(
            2, ["ESPIULLA DE LA HOZ JUAN", "ESPINELLA DE LA HOZ JUAN"], imagen=lambda: b"2", pagina=3, origen=en_el_libro(2),
            votado=NombreVotado("ESPIULLA DE LA HOZ JUAN", "ESPIULLA DE LA HOZ JUAN", ("ESPIULLA",)),
        ),
    ]
    revisados = revisar_los_nombres(personas, padron=padron, juez=Juez())
    # La dudosa ve como candidata la del acta bien leída del mismo libro, y la IA la elige mirando la hoja.
    assert revisados[2].candidatos == ("ESPRIELLA DE LA HOZ JUAN",)
    assert revisados[2].nombre == "ESPRIELLA DE LA HOZ JUAN"
    # La bien leída no se ve a sí misma como candidata.
    assert revisados[1].candidatos == ()
    assert any(DE_UN_ACTA_DEL_LIBRO in pregunta for pregunta in preguntas)
