"""El padrón por libro en las actas de grado (2026-11-28).

El operador eligió que el agente aprenda también del propio libro, como ya hacía
el libro de calificaciones con la lista de su promoción: la lista impresa de la
ceremonia, los graduados de sus actas colectivas y el alumno de cada acta ya
confirmada son candidatos del revisor de nombres. El mismo alumno aparece en
varias actas -- sus preparatorios, su grado --, y la que se leyó bien enseña a
la que no. Su propia lectura nunca es candidata de sí misma.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from resolutions.application.acta_consejo import (
    DE_LA_LISTA_DEL_LIBRO,
    DE_UN_ACTA_DEL_LIBRO,
    ROTULO_DE_GRADO,
    InventariarActa,
    en_el_libro,
    personas_del_libro,
)
from resolutions.application.revisor_de_nombres import (
    A_REVISION,
    CONFIRMADO,
    NombreRevisado,
    PorRevisar,
    revisar_los_nombres,
)
from resolutions.domain.historia_medicina import (
    NombreVotado,
    comparte_los_apellidos,
    mismo_estudiante,
)
from resolutions.domain.padron import IndiceDelPadron, Persona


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


# -- el mismo alumno con el nombre de pila ilegible (2026-12-04) -----------------------
#
# La cursiva de 1924 parte el nombre en dos renglones -- «Ma-/teo J. de la
# Barrionuevo» -- y las dos lecturas dicen otro nombre de pila y el apellido con
# una letra de menos. El mismo alumno, en sus otros preparatorios del libro, quedó
# confirmado. ``mismo_estudiante`` pide dos palabras y aquí sólo queda el
# apellido: la IA miraba sin candidatos y contestaba NINGUNO (UPD3859683 hoja
# 228; los nombres, inventados).

LEIDO = "ISFATEZ J DE LA BARRIONEVO"


def _del_libro(*nombres):
    return IndiceDelPadron(
        Persona(nombre, None, DE_UN_ACTA_DEL_LIBRO, en_el_libro(indice)) for indice, nombre in enumerate(nombres)
    )


def test_comparte_los_apellidos_aunque_el_nombre_de_pila_no_se_parezca():
    assert comparte_los_apellidos(LEIDO, "MATEO J DE LA BARRIONUEVO")
    # Lo que ``mismo_estudiante`` no ve: sólo el apellido se parece.
    assert not mismo_estudiante(LEIDO, "MATEO J DE LA BARRIONUEVO")
    assert not comparte_los_apellidos(LEIDO, "MATEO J DE LA HOZ")
    # Un apellido corto lo comparte media Universidad: no se busca por él.
    assert not comparte_los_apellidos("ISFATEZ GIL", "PEDRO GIL")
    assert not comparte_los_apellidos("ISFATEZ", "MATEO BARRIONUEVO")


def test_el_padron_da_los_que_traen_sus_apellidos_uno_por_estudiante():
    del_libro = _del_libro(
        "MATEO DE LA BARRIONUEVO", "MATEO J DE LA BARRIONUEVO", "PLACIDO DE LA BARRIONUEVO", "LUIS PEREZ CASTRO"
    )
    assert del_libro.parecidos(LEIDO) == []
    assert [persona.nombre for persona in del_libro.con_sus_apellidos(LEIDO)] == [
        "MATEO J DE LA BARRIONUEVO",
        "PLACIDO DE LA BARRIONUEVO",
    ]


def test_el_revisor_por_los_apellidos_ensena_los_candidatos_y_la_ia_elige_mirando():
    preguntas = []

    class Juez:
        def resumir(self, texto, imagen=None):
            preguntas.append(texto)
            return "MATEO J DE LA BARRIONUEVO"

    persona = PorRevisar(
        7, [LEIDO, "ISFATEZ DE LA BARRIONEVO"], imagen=lambda: b"7", pagina=228, origen=en_el_libro(7),
        votado=NombreVotado("ISFATEZ DE LA BARRIONEVO", LEIDO, ("ISFATEZ", "BARRIONEVO")),
    )
    del_libro = _del_libro("MATEO DE LA BARRIONUEVO", "PLACIDO DE LA BARRIONUEVO")
    sin_apellidos = revisar_los_nombres([persona], padron=del_libro, juez=Juez())
    assert sin_apellidos[7].candidatos == ()
    revisado = revisar_los_nombres([persona], padron=del_libro, juez=Juez(), por_los_apellidos=True)[7]
    assert revisado.candidatos == ("MATEO DE LA BARRIONUEVO", "PLACIDO DE LA BARRIONUEVO")
    assert "PLACIDO DE LA BARRIONUEVO" in preguntas[-1]
    assert revisado.nombre == "MATEO DE LA BARRIONUEVO" and revisado.por_la_ia


def _primera_vuelta(nombre, estado, *, por_la_ia=False, de_la_ia=None):
    return NombreRevisado(
        estado=estado, nombre=nombre, leido=nombre, por_la_ia=por_la_ia, preguntado_a_la_ia=por_la_ia, de_la_ia=de_la_ia
    )


def _la_segunda_vuelta(
    juez,
    de_la_dudosa="ISFATEZ DE LA BARRIONEVO",
    anios=None,
    otro="PLACIDO DE LA BARRIONUEVO",
    *,
    dudosa=None,
    del_libro=None,
    conocidas=frozenset({"PEDRO"}),
    de_pila_conocidos=None,
):
    """El libro: MATEO confirmado (0), la dudosa (1) y otro con sus apellidos (2); ``anios``, el de cada acta."""
    nombres = ["MATEO J DE LA BARRIONUEVO", de_la_dudosa, otro]
    personas = [
        PorRevisar(
            indice, [nombre], imagen=lambda: b"x", pagina=indice, origen=en_el_libro(indice),
            votado=NombreVotado(nombre, nombre, ()),
        )
        for indice, nombre in enumerate(nombres)
    ]
    revisados = {
        0: del_libro or _primera_vuelta(nombres[0], CONFIRMADO, por_la_ia=True),
        1: dudosa or _primera_vuelta(de_la_dudosa, A_REVISION),
        2: _primera_vuelta(otro, CONFIRMADO),
    }
    lecturas = [SimpleNamespace(acta=SimpleNamespace(fecha=date(anio, 5, 19) if anio else None)) for anio in anios or ()]
    yo = SimpleNamespace(_juez_del_nombre=juez, _control=None)
    return InventariarActa._el_mismo_alumno_en_el_libro(
        yo, personas, revisados, conocidas, None, lecturas, de_pila_conocidos=de_pila_conocidos
    )


def test_la_segunda_vuelta_corrige_la_dudosa_con_el_mismo_alumno_del_libro():
    class Juez:
        def resumir(self, texto, imagen=None):
            return "MATEO J DE LA BARRIONUEVO"

    mirados = _la_segunda_vuelta(Juez())
    assert list(mirados) == [1]
    assert mirados[1].nombre == "MATEO DE LA BARRIONUEVO" and mirados[1].por_la_ia
    assert mirados[1].motivo.startswith("el mismo alumno en otra acta del libro")


def test_la_segunda_vuelta_no_cambia_nada_si_la_ia_no_lo_ve():
    class Juez:
        def resumir(self, texto, imagen=None):
            return "NINGUNO"

    assert _la_segunda_vuelta(Juez()) == {}


def test_la_segunda_vuelta_no_pregunta_si_el_nombre_de_pila_se_leyo_como_un_nombre():
    preguntas = []

    class Juez:
        def resumir(self, texto, imagen=None):
            preguntas.append(texto)
            return "MATEO J DE LA BARRIONUEVO"

    # «PEDRO» es un nombre: quien trae esos apellidos es otro alumno, no el de la hoja.
    assert _la_segunda_vuelta(Juez(), de_la_dudosa="PEDRO DE LA BARRIONEVO") == {}
    assert preguntas == []


class _NoLoVe:
    def resumir(self, texto, imagen=None):
        return "J DE LA BARRIONEVO"


def test_si_la_ia_no_ve_el_nombre_de_pila_el_libro_elige_al_unico_alumno_de_esos_anios():
    # MATEO tiene actas en 1923, la dudosa es de 1924 y PLACIDO es de 1914: sólo MATEO es de esos años.
    mirados = _la_segunda_vuelta(_NoLoVe(), anios=[1923, 1924, 1914])
    assert mirados[1].nombre == "MATEO J DE LA BARRIONUEVO"
    # Va en el PDF, y la fila sigue en Revisión diciendo de dónde salió.
    assert mirados[1].estado == A_REVISION
    assert "un solo alumno con esos apellidos en esos años" in mirados[1].motivo


def test_con_dos_alumnos_de_esos_anios_el_libro_no_elige():
    # El otro también es de esos años: empate, nada.
    mirados = _la_segunda_vuelta(_NoLoVe(), anios=[1923, 1924, 1925])
    assert 1 not in mirados


def test_sin_la_fecha_del_acta_el_libro_no_elige():
    assert 1 not in _la_segunda_vuelta(_NoLoVe(), anios=[1923, None, 1914])


def test_lo_que_la_ia_miro_sin_leer_tambien_es_dudoso_aunque_el_voto_lo_confirmara():
    # Como la hoja 228 de UPD3859683: el voto lo dio por bueno y la IA contestó
    # «NINGUNO» -- una negativa no cuenta como pregunta, pero queda dicha --; la
    # duda se la ponía después la fila.
    mirada_sin_leer = _primera_vuelta("ISFATEZ DE LA BARRIONEVO", CONFIRMADO, de_la_ia="NINGUNO")
    mirados = _la_segunda_vuelta(_NoLoVe(), anios=[1923, 1924, 1914], dudosa=mirada_sin_leer)
    assert mirados[1].nombre == "MATEO J DE LA BARRIONUEVO" and mirados[1].estado == A_REVISION


def test_lo_que_la_ia_miro_sin_leer_no_es_referencia_del_libro():
    # El único del libro con esos apellidos es una hoja que la IA tampoco leyó:
    # no sirve para elegir.
    sin_leer = _primera_vuelta("MATEO J DE LA BARRIONUEVO", CONFIRMADO, de_la_ia="NO SE LEE")
    assert 1 not in _la_segunda_vuelta(_NoLoVe(), anios=[1923, 1924, 1914], del_libro=sin_leer)


def test_el_nombre_de_pila_no_se_da_por_conocido_por_lo_leido_en_el_propio_libro():
    # Lo leído en el libro entra en sus nombres conocidos: «ISFATEZ» se daba
    # por conocido a sí mismo y no se buscaba al alumno.
    del_libro = frozenset({"PEDRO", "ISFATEZ"})
    assert _la_segunda_vuelta(_NoLoVe(), anios=[1923, 1924, 1914], conocidas=del_libro) == {}
    mirados = _la_segunda_vuelta(
        _NoLoVe(), anios=[1923, 1924, 1914], conocidas=del_libro, de_pila_conocidos=frozenset({"PEDRO"})
    )
    assert mirados[1].nombre == "MATEO J DE LA BARRIONUEVO"


def test_lo_que_la_ia_lee_con_su_nombre_de_pila_no_lo_pisa_el_libro():
    class Juez:
        def resumir(self, texto, imagen=None):
            return "MATEO J DE LA BARRIONUEVO"

    # «MATEO» no está entre los nombres conocidos, y aun así es un nombre de pila.
    mirados = _la_segunda_vuelta(Juez(), anios=[1923, 1924, 1914])
    assert mirados[1].por_la_ia and mirados[1].motivo.startswith("el mismo alumno en otra acta del libro")
    assert mirados[1].estado != A_REVISION
