"""El nombre de la historia, tal cual lo escribe el papel (el operador, 2026-11-28).

«Primero número consecutivo, después nombre y apellido tal cual salen en el
documento, en la misma posición de nombre y apellido.» De las historias,
preguntado, eligió «Tal cual el papel» aunque la carpeta quede mezclada. En
UPD3859724 (1982) la ficha dice «Betty Luz Zabaleta Muñoz» y salía «ZABOTA MUNOZ
BETTY LUZ»; dice «Arroyo Vitola Elsa» y salía «ARROYO VITOLO», sin ELSA.

El orden lo da el campo «Nombre del estudiante» (en Medicina, «Nombre del
alumno»); las otras apariciones -- el rótulo a máquina, el pie de las notas, los
padres -- sólo eligen la grafía. Todos los nombres de aquí son inventados.
"""

from __future__ import annotations

from types import SimpleNamespace

from resolutions.domain.doble_lectura import en_el_orden_de, votar_nombre
from resolutions.domain.historia_academica import (
    INSTRUCCIONES_DEL_ESTUDIANTE,
    Expediente,
    Ficha,
)
from resolutions.domain.revision_de_nombres import (
    SE_LEYO_DISTINTO,
    tal_cual_el_papel,
)


class TestElOrdenDelCampo:
    def test_los_nombres_primero_si_el_papel_los_escribe_primero(self):
        assert tal_cual_el_papel("PADILLA OSORIO LUZ MARINA", ["LUZ MARINA PADILLA OSORIO"]).nombre == (
            "LUZ MARINA PADILLA OSORIO"
        )

    def test_los_apellidos_primero_si_el_papel_los_escribe_primero(self):
        assert tal_cual_el_papel("PEDROZA SIERRA ROSALBA", ["PEDROZA SIERRA ROSALBA"]).nombre == "PEDROZA SIERRA ROSALBA"
        # Y el orden raro del papel, también: «Tomás Vergara Nelly».
        assert tal_cual_el_papel("VERGARA NELLY TOMAS", ["TOMAS VERGARA NELLY"]).nombre == "TOMAS VERGARA NELLY"

    def test_el_campo_pone_el_orden_y_el_voto_la_grafia(self):
        """El renglón leyó PADIYA; el voto, la IA y el padrón ya eligieron PADILLA: se queda PADILLA, en su sitio."""
        decidido = tal_cual_el_papel("PADILLA OSORIO LUZ MARINA", ["LUZ MARINA PADIYA OSORIO"])
        assert decidido.nombre == "LUZ MARINA PADILLA OSORIO"
        assert decidido.motivo is None

    def test_las_particulas_van_con_su_palabra(self):
        assert tal_cual_el_papel("DE LA HOZ PEREZ MARIA DEL CARMEN", ["MARIA DEL CARMEN DE LA HOZ PEREZ"]).nombre == (
            "MARIA DEL CARMEN DE LA HOZ PEREZ"
        )

    def test_gana_la_lectura_que_mas_casa_con_el_nombre(self):
        """El rótulo a máquina «CANTILLO MESA ROSA E» se cuela como lectura: manda la que casa entera."""
        decidido = tal_cual_el_papel(
            "CANTILLO MESA ROSA ELVIRA", ["CANTILLO MESA ROSA", "ROSA ELVIRA CANTILLO MESA"]
        )
        assert decidido.nombre == "ROSA ELVIRA CANTILLO MESA"

    def test_otra_persona_no_ordena_nada(self):
        decidido = tal_cual_el_papel("PADILLA OSORIO LUZ MARINA", ["JORGE ELIECER BARRIOS TORRES"])
        assert (decidido.nombre, decidido.motivo) == ("PADILLA OSORIO LUZ MARINA", None)

    def test_sin_lectura_del_campo_queda_como_estaba(self):
        assert tal_cual_el_papel("PADILLA OSORIO LUZ MARINA", [None, ""]).nombre == "PADILLA OSORIO LUZ MARINA"


class TestElNombreIncompleto:
    def test_se_completa_con_el_campo_y_va_a_revision(self):
        """«ARROYO VITOLO» donde el campo dice «Arroyo Vitola Elsa»: aquí, ARRIETA VILLADIEGO y NORMA."""
        decidido = tal_cual_el_papel("ARRIETA VILLADIEGO", ["ARRIETA VILLADIEGA NORMA"])
        assert decidido.nombre == "ARRIETA VILLADIEGO NORMA"
        assert decidido.completado_con == ("NORMA",)
        assert decidido.motivo.startswith(SE_LEYO_DISTINTO)
        assert "«ARRIETA VILLADIEGA NORMA»" in decidido.motivo and "NORMA" in decidido.motivo

    def test_la_palabra_que_falta_va_en_su_sitio(self):
        decidido = tal_cual_el_papel("OSORIO LUZ MARINA", ["LUZ MARINA PADILLA OSORIO"])
        assert decidido.nombre == "LUZ MARINA PADILLA OSORIO"
        assert decidido.completado_con == ("PADILLA",)

    def test_si_no_casan_todas_no_se_completa_pero_va_a_revision(self):
        decidido = tal_cual_el_papel("ARRIETA VILLADIEGO QUINTERO", ["ARRIETA VILLADIEGA NORMA ISABEL"])
        assert decidido.nombre == "ARRIETA VILLADIEGO QUINTERO"
        assert decidido.completado_con == ()
        assert decidido.motivo.startswith(SE_LEYO_DISTINTO)

    def test_no_se_inventan_palabras(self):
        """Sólo palabras del campo leído: un nombre completo no gana nada."""
        decidido = tal_cual_el_papel("LUZ MARINA PADILLA OSORIO", ["LUZ MARINA PADILLA OSORIO"])
        assert (decidido.nombre, decidido.motivo, decidido.completado_con) == ("LUZ MARINA PADILLA OSORIO", None, ())

    def test_lo_del_operador_solo_se_ordena(self):
        """Una persona miró el papel: lo que lee el OCR no le añade palabras ni lo devuelve a Revisión."""
        decidido = tal_cual_el_papel("VILLADIEGO ARRIETA", ["ARRIETA VILLADIEGA NORMA"], completar=False)
        assert (decidido.nombre, decidido.motivo) == ("ARRIETA VILLADIEGO", None)


class TestElOrdenDeOtraLectura:
    def test_la_palabra_mal_leida_ocupa_el_sitio_que_queda(self):
        assert en_el_orden_de("QXZW MESA ROSA ELVIRA", "ROSA ELVIRA CANTILLO MESA") == "ROSA ELVIRA QXZW MESA"

    def test_la_que_sobra_sigue_a_la_que_tenia_delante(self):
        assert en_el_orden_de("CANTILLO MESA ROSA ELVIRA", "ROSA CANTILLO MESA") == "ROSA ELVIRA CANTILLO MESA"

    def test_el_voto_conserva_el_orden_de_la_principal(self):
        """Con la principal fuera de la mayoría quedaba el orden de Observaciones, apellidos primero (hasta el 2026-11-28)."""
        nombre, duda = votar_nombre("LUZ MARINA PADIYA OSORIO", ["LUZ MARINA PADILLA OSORIO", "PADILLA OSORIO LUZ MARINA"])
        assert (nombre, duda) == ("LUZ MARINA PADILLA OSORIO", None)


def test_la_ia_pide_el_orden_del_papel():
    """El lector del estudiante ya no pide «los apellidos primero»: pide el orden de «Nombre del estudiante»."""
    assert "apellidos primero y luego" not in INSTRUCCIONES_DEL_ESTUDIANTE
    assert "mismo orden" in INSTRUCCIONES_DEL_ESTUDIANTE
    assert "nunca su orden" in INSTRUCCIONES_DEL_ESTUDIANTE


class _Fuente:
    def render(self, numero, *args, **kwargs):
        return f"pagina-{numero}".encode()


class TestEnLaHistoria:
    """El worker: el lector falso del estudiante contesta con los apellidos primero, y el papel manda."""

    def test_el_nombre_conciliado_se_entrega_en_el_orden_de_la_ficha(self):
        from resolutions.api.worker.historias import (
            _lecturas_del_campo,
            _leer_las_fichas_con_la_ia,
            _tal_cual_el_papel,
        )

        # Lo que el OCR de pago lee de cada página: la ficha (1 y 3) y sus notas (2 y 4).
        paginas = {
            b"pagina-1": "UNIVERSIDAD DE CARTAGENA ENFERMERIA Nombre del estudiante: Luz Marina Padiya Osorio "
            "Dirección Actual: Calle 5 Nombre de los Padres: Pedro Padilla",
            b"pagina-2": "ASIGNATURAS AÑO 82 Observaciones: Padilla Osorio Luz Marina",
            b"pagina-3": "UNIVERSIDAD DE CARTAGENA ENFERMERIA Nombre del estudiante: Arrieta Villadiega Norma "
            "Dirección Actual: Calle 9",
            # El pie de las notas, a mano: «Villadiego», que la IA tomó.
            b"pagina-4": "ASIGNATURAS AÑO 82 Observaciones: Arrieta Villadiego",
        }

        class _DePago:
            def read(self, imagen):
                return SimpleNamespace(text=paginas[imagen])

        class _Estudiante:
            """Como la IA de antes: los apellidos primero, y a ARRIETA le quitó NORMA."""

            def resumir(self, texto):
                return "PADILLA OSORIO LUZ MARINA" if "Luz Marina" in texto else "ARRIETA VILLADIEGO"

        taller = SimpleNamespace(lector_del_estudiante=lambda: _Estudiante(), control=SimpleNamespace(check=lambda: None))
        unidades = [
            Expediente(paginas=[1, 2], ficha=Ficha(), pagina_de_la_ficha=1),
            Expediente(paginas=[3, 4], ficha=Ficha(), pagina_de_la_ficha=3),
        ]
        textos_de_la_ficha: dict[int, str] = {}
        _leer_las_fichas_con_la_ia({}, taller, _Fuente(), _DePago(), unidades, textos_de_la_ficha, {}, "UPD1.pdf")
        assert [u.ficha.nombre for u in unidades] == ["PADILLA OSORIO LUZ MARINA", "ARRIETA VILLADIEGO"]

        detalle: dict[int, dict] = {}
        del_campo = _lecturas_del_campo(unidades, {}, ["", "", "", ""], textos_de_la_ficha, set(), de_medicina=False)
        _tal_cual_el_papel(unidades, del_campo, detalle)

        assert [u.ficha.nombre for u in unidades] == ["LUZ MARINA PADILLA OSORIO", "ARRIETA VILLADIEGO NORMA"]
        assert unidades[0].dudas == [] and 1 not in detalle
        # El incompleto, a Revisión: en su cola y como duda en la Revisión de nombres.
        assert unidades[1].dudas and unidades[1].dudas[0].startswith(SE_LEYO_DISTINTO)
        assert detalle[3]["estado"] == "duda"
        assert "ARRIETA VILLADIEGA NORMA" in detalle[3]["lecturas"]

    def test_el_renglon_ampliado_y_sin_la_ia_la_capa_de_la_ficha(self):
        from resolutions.api.worker.historias import (
            _lecturas_del_campo,
            _tal_cual_el_papel,
        )

        unidades = [Expediente(paginas=[1, 2], ficha=Ficha(nombre="CANTILLO MESA ROSA ELVIRA"), pagina_de_la_ficha=1)]
        # Con el renglón ampliado («Nombre del estudiante», ``_segunda_lectura``).
        _tal_cual_el_papel(unidades, {1: ["ROSA ELVIRA CANTILLO MESA"]})
        assert unidades[0].ficha.nombre == "ROSA ELVIRA CANTILLO MESA"
        # Sin la IA, lo que dice la capa de la ficha, que es de donde salió el nombre.
        unidades[0].ficha = Ficha(nombre="CANTILLO MESA ROSA ELVIRA")
        capa = "ENFERMERIA Nombre del estudiante ROSA ELVIRA CANTILLO MESA Dirección Actual"
        del_campo = _lecturas_del_campo(unidades, {}, [capa, ""], {}, {"ROSA", "ELVIRA", "CANTILLO", "MESA"}, de_medicina=False)
        assert del_campo == {1: ["ROSA ELVIRA CANTILLO MESA"]}

    def test_el_nombre_que_dio_el_operador_se_ordena_pero_no_se_completa(self):
        from resolutions.api.worker.historias import _del_operador, _tal_cual_el_papel
        from resolutions.domain.padron import (
            CORREGIDO_POR_EL_OPERADOR,
            IndiceDelPadron,
            Persona,
        )

        padron = IndiceDelPadron([Persona("VILLADIEGO ARRIETA", "33123456", CORREGIDO_POR_EL_OPERADOR)])
        unidades = [
            Expediente(paginas=[1, 2], ficha=Ficha(nombre="VILLADIEGO ARRIETA", cedula="33123456"), pagina_de_la_ficha=1),
            Expediente(paginas=[3, 4], ficha=Ficha(nombre="ARRIETA VILLADIEGO", cedula="33999999"), pagina_de_la_ficha=3),
        ]
        del_operador = _del_operador(unidades, padron)
        assert del_operador == {1}
        _tal_cual_el_papel(
            unidades, {1: ["ARRIETA VILLADIEGA NORMA"], 3: ["ARRIETA VILLADIEGA NORMA"]}, del_operador=del_operador
        )
        assert [u.ficha.nombre for u in unidades] == ["ARRIETA VILLADIEGO", "ARRIETA VILLADIEGO NORMA"]
        assert unidades[0].dudas == [] and unidades[1].dudas

    def test_en_medicina_manda_nombre_del_alumno_y_no_el_pie(self):
        """La ficha de Medicina escribe los nombres primero y el pie de las notas los apellidos primero."""
        from resolutions.api.worker.historias import (
            _lecturas_del_campo,
            _tal_cual_el_papel,
        )

        # El nombre votado sale del pie, a máquina: apellidos primero.
        unidades = [Expediente(paginas=[1, 2], ficha=Ficha(nombre="BARRIOS TORRES JORGE ELIECER"), pagina_de_la_ficha=1)]
        ficha_leida_por_la_ia = "REGISTRO DE MATRICULA\nNombre del alumno JORGE ELIECER BARRIOS TORRES\nNombre del padre"
        del_campo = _lecturas_del_campo(unidades, {}, ["", ""], {1: ficha_leida_por_la_ia}, set(), de_medicina=True)
        _tal_cual_el_papel(unidades, del_campo, de_medicina=True)
        assert unidades[0].ficha.nombre == "JORGE ELIECER BARRIOS TORRES"
        # Sin ninguna lectura de la ficha queda el del pie, como se leyó.
        unidades[0].ficha = Ficha(nombre="BARRIOS TORRES JORGE ELIECER")
        _tal_cual_el_papel(unidades, {1: []}, de_medicina=True)
        assert unidades[0].ficha.nombre == "BARRIOS TORRES JORGE ELIECER"
