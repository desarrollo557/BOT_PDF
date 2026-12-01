"""La división del bot contra el inventario del cliente, arbitrada en el papel (2026-12-01).

El operador trajo el inventario oficial de la carpeta 13 de Medicina (INVE.xls,
FUID FO-GD-008, 1.677 filas para 11 libros) y pidió comparar y decidir, en cada
diferencia, quién falla: el inventario lo hicieron personas y el bot corta solo.
Cada clase fija una diferencia que el papel resolvió en contra del bot:

* el formulario impreso del acta de grado (1946-1975) cuya capa de texto viene
  revuelta abría acta sólo si la frase salía en orden: 24 actas de UPD3859684
  iban pegadas a la de delante (el inventario trae 196, una por hoja);
* los encabezados de las actas manuscritas del Consejo Directivo de 1960-1963,
  «Acta N.º 25» y «Octa 0º 29», no se veían, y «se reunieron» no contaba como
  apertura narrada;
* el «N° 11-23» del nombre del libro se tomaba por las actas que trae, y el
  libro, que reinicia la numeración cada año, salía en 20 PDF de 88 actas;
* el mismo libro abre cada acta con su fecha debajo, «Acta f 22 / (De Agosto
  14/61)», y el «Nº» leído «f» o «A» la escondía;
* las actas narradas sin número, «En la ciudad de Cartagena, a los…» (exámenes
  de 1913-1928 en UPD3859683; Consejo Examinador de 1926-1947 en UPD3859695,
  que salía en un solo PDF de 200 páginas);
* el número de las resoluciones manuscritas de 1939-1946 (UPD3859716), «N.º
  363», «8º 151º:», «Nº 173=.», «#156.»: 55 PDF llevaban de 2 a 5 resoluciones.

El papel también le quitó la razón al inventario en otras: actas que no lista
(UPD3859700 págs. 58-60; UPD3859702 trae unas 400 y lista 161), hojas de
continuación anotadas como documento propio (UPD3859712 págs. 16, 31 y 46) y
fechas o números mal copiados. Ésas no se fijan aquí: el bot ya acertaba.

Los nombres y los textos son inventados: ningún dato real va al repositorio.
"""

from __future__ import annotations

import pytest

from resolutions.domain.acta_consejo import (
    ActasDelPdf,
    TramoDeActa,
    abre_con_la_ciudad,
    actas_del_pdf,
    encabezados_de_acta,
    leer_acta,
    sin_actas_ajenas_al_nombre,
)
from resolutions.domain.acta_grado import (
    GRADUADO,
    SIGUE,
    abre_el_formulario,
    clase_de_hoja,
)
from resolutions.domain.extraction import extract_candidates
from resolutions.domain.hoja_compartida import encabezados_de_la_hoja

#: Lo que la capa del escáner deja del formulario: bloques revueltos, letras
#: cambiadas («QONSEJO»), el nombre del alumno, manuscrito, ilegible.
FORMULARIO_REVUELTO = (
    "Republica de Colombia - Universidad de Cartagena Facultad de Medicina y Ciencias Naturales "
    "N DA' CIUDAD DE CARTAGENA, A LOS DE 19-^^/SE CONSTITUYO EN EL PARANINFO DE LA UNIVERSIDAD "
    "DE CARTAGENA, EL QONSEJO EXAMINADOR I^IEPRADO POR LOS PROFESORES ____ QUIEN LA PRESIDE, "
    "Y EL DR. SECRETARIO DE LA FACULTAD ... JURAMENTO DE RIGOR"
)

#: El vuelto de un acta de dos hojas: el cierre, sin el párrafo que abre.
VUELTO_DEL_ACTA = (
    "en nombre de la Republica de Colombia y por autoridad de la Ley, le confirio el titulo de "
    "Doctor en Medicina y Cirugia y le entrego el Diploma que lo acredita como tal. Hecho lo "
    "cual se dio por terminada la sesion y en constancia se firma. El Decano. El Secretario."
)

#: La constancia que copia un acta: dice las mismas frases, pero no es un acta.
CONSTANCIA_QUE_COPIA = (
    "EL SUSCRITO SECRETARIO HACE CONSTAR que en el libro de actas se encuentra la siguiente: "
    "En la ciudad de Cartagena, a los diez dias, se constituyo en el Paraninfo el Consejo "
    "Examinador integrado por los profesores quien la preside ..."
)


class TestElFormularioDelActaDeGrado:
    def test_el_formulario_revuelto_abre_acta(self) -> None:
        assert clase_de_hoja(FORMULARIO_REVUELTO) == GRADUADO

    def test_el_vuelto_sigue_a_su_acta(self) -> None:
        assert clase_de_hoja(VUELTO_DEL_ACTA) == SIGUE

    def test_la_constancia_que_copia_un_acta_no_abre_el_formulario(self) -> None:
        assert not abre_el_formulario(CONSTANCIA_QUE_COPIA.upper())

    def test_con_dos_frases_no_basta(self) -> None:
        assert not abre_el_formulario("SE CONSTITUYO EN EL PARANINFO DE LA UNIVERSIDAD")


def _acta(numero: str, cabecera: str = "# Acta {n} -") -> str:
    return (
        cabecera.format(n=numero)
        + "\n(De Octubre 18/60)\n\nA las 8:10 p.m. del 18 de Octubre de 1960 se reunieron en el "
        "Decanato de la Facultad de Medicina los siguientes miembros del Consejo Directivo: ..."
    )


class TestLosEncabezadosManuscritos:
    def test_el_punto_antes_del_ordinal(self) -> None:
        (encabezado,) = encabezados_de_acta([_acta("N.º 25")])
        assert encabezado.valor == 25
        assert encabezado.fuerte  # «se reunieron … Consejo» es la apertura narrada

    def test_octa_con_el_rotulo_mal_leido(self) -> None:
        (encabezado,) = encabezados_de_acta([_acta("0º 29", cabecera="# Octa {n} -")])
        assert encabezado.valor == 29

    def test_octavo_no_es_un_acta(self) -> None:
        assert encabezados_de_acta(["Octavo 3 de la lista de profesores"]) == []

    def test_octa_sin_rotulo_no_es_un_acta(self) -> None:
        assert encabezados_de_acta(["Octa 12 de los presentes"]) == []


def _libro(*numeros: str) -> tuple[ActasDelPdf, list[str]]:
    paginas = [_acta(f"N° {numero}") for numero in numeros]
    tramos = tuple(TramoDeActa(i, i) for i in range(1, len(paginas) + 1))
    return ActasDelPdf(tramos=tramos), paginas


class TestElNombreDelLibroQueNoDescribeSusActas:
    def test_la_numeracion_que_reinicia_cada_anio_no_se_poda(self) -> None:
        # 23 a 31 de un año y desde la 1 el siguiente: el «11-23» del nombre no son sus actas.
        reparto, paginas = _libro("23", "24", "25", "26", "1", "2", "3", "11", "12")
        assert sin_actas_ajenas_al_nombre(reparto, paginas, set(range(11, 24))) == reparto

    def test_un_numero_del_nombre_en_dos_actas_no_se_poda(self) -> None:
        reparto, paginas = _libro("11", "12", "13", "11", "12", "4")
        assert sin_actas_ajenas_al_nombre(reparto, paginas, set(range(11, 14))) == reparto

    def test_el_nombre_que_si_las_describe_sigue_uniendo_los_anexos(self) -> None:
        # «ACTAS 7 Y 8» con el acta 40 de otra dependencia delante de la 8.
        reparto, paginas = _libro("7", "40", "8")
        podado = sin_actas_ajenas_al_nombre(reparto, paginas, {7, 8})
        assert [(t.desde, t.hasta) for t in podado.tramos] == [(1, 2), (3, 3)]


class TestElEncabezadoConSuFecha:
    """«Acta Nº 22 / (De Agosto 14/61)», con el «Nº» leído «f», «A» o el «Acta» leído «Nota»."""

    @pytest.mark.parametrize("cabecera", ["# Acta f 22", "# Acta A 22 -", "Nota N° 22-"])
    def test_abre_con_la_fecha_debajo(self, cabecera: str) -> None:
        texto = cabecera + "\n(De Agosto 14/61)\nEn la ciudad de Cartagena a las 12:00 horas del dia 14 ..."
        (encabezado,) = encabezados_de_acta([texto])
        assert (encabezado.valor, encabezado.fuerte) == (22, True)

    def test_sin_la_fecha_debajo_no_es_un_encabezado(self) -> None:
        assert encabezados_de_acta(["Acta f 22\nse leyo y fue aprobada por los presentes"]) == []


ABRE_LA_CIUDAD = (
    "12/V 1914 Con la Ciudad de Cartagena a los diez dias del mundo Octubre de 1914, se consti- "
    "tuyo en el salon respectivo el Jurado de examen compuesto de los Profesores ..."
)
SIGUE_LA_ANTERIOR = (
    "Practicado este se levanto el jurado quedando los alumnos bajo la vigilancia del bedel. "
    "Para constancia firman la presente los que en ella han intervenido."
)


class TestLasActasNarradasSinNumero:
    def test_la_hoja_que_abre_con_la_ciudad(self) -> None:
        assert abre_con_la_ciudad(ABRE_LA_CIUDAD.upper())
        assert abre_con_la_ciudad("# CONCURSO PARA INTERNOS\nEN CARTAGENA, A LOS VEINTE DIAS DEL MES DE MAYO SE REUNIO EL CONSEJO")
        assert not abre_con_la_ciudad(SIGUE_LA_ANTERIOR.upper())

    def test_el_libro_sin_numeros_se_reparte_por_sus_aperturas(self) -> None:
        paginas = [ABRE_LA_CIUDAD, SIGUE_LA_ANTERIOR, ABRE_LA_CIUDAD, ABRE_LA_CIUDAD, SIGUE_LA_ANTERIOR]
        reparto = actas_del_pdf(paginas)
        assert [(t.desde, t.hasta) for t in reparto.tramos] == [(1, 2), (3, 3), (4, 5)]

    def test_una_sola_apertura_no_reparte(self) -> None:
        reparto = actas_del_pdf([ABRE_LA_CIUDAD, SIGUE_LA_ANTERIOR, SIGUE_LA_ANTERIOR])
        assert [(t.desde, t.hasta) for t in reparto.tramos] == [(1, 3)]

    def test_el_examen_de_letra_antigua_abre_acta(self) -> None:
        assert clase_de_hoja(ABRE_LA_CIUDAD) == GRADUADO
        assert clase_de_hoja(SIGUE_LA_ANTERIOR) == SIGUE


class TestElNumeroDeLaResolucionManuscrita:
    """Así lee el OCR la mano del Decano de Medicina de 1939-1946."""

    @pytest.mark.parametrize(
        ("cabecera", "numero"),
        [
            ("# Resolución N.º 363.", "363"),
            ("Resolucion N.° 366", "366"),
            ("# Resolución N° 150:", "150"),
            ("Resolución Nº 173=.", "173"),
            ("# Resolución 8º 151º:", "151"),
            ("# Resolución #156.", "156"),
        ],
    )
    def test_el_numero(self, cabecera: str, numero: str) -> None:
        candidatos = extract_candidates(cabecera + "\n(Por la cual se aprueban unas cuentas)\nEl Decano ...")
        assert candidatos and candidatos[0].code.value == numero

    @pytest.mark.parametrize(("cabecera", "numero"), [("# Resolución N.º 363.", 363), ("# Resolución #156.", 156)])
    def test_el_encabezado_de_la_hoja(self, cabecera: str, numero: int) -> None:
        assert [n for n, _ in encabezados_de_la_hoja(cabecera + "\nPor la cual ...")] == [numero]

    def test_una_palabra_tras_la_particula_no_es_un_numero(self) -> None:
        assert extract_candidates("Resolución 8º de la Rectoría\nPor la cual ...") == []


CIERRA = "... y en constancia se firma.\nComuniquese y cumplase.\nEl Decano.\nEl Secretario."
ABRE_RESOLUCION = "1141V\n# Resolucion #156.\nPor la cual se nombra una comision\nEl Decano de la Facultad ..."
SIGUE_SIN_CERRAR = "Considerando: que el alumno solicito la matricula en el curso de\nanatomia y que el consejo"
ABRE_ACTA = "# Octa 1st (De Febro 22/61)\nEn la ciudad de Cartagena a los 22 dias del mes de febrero se reunieron"


class TestLasPuntasDelDocumento:
    """La primera hoja abre, la última cierra: donde una cierra y la siguiente abre, empieza otro (2026-12-01)."""

    def test_el_cierre_y_la_apertura(self) -> None:
        from resolutions.domain.puntas_del_documento import (
            abre_un_acta,
            abre_una_resolucion,
            cierra_su_documento,
        )

        assert cierra_su_documento(CIERRA)
        assert not cierra_su_documento(SIGUE_SIN_CERRAR)
        assert abre_una_resolucion(ABRE_RESOLUCION)
        assert not abre_una_resolucion("que segun la Resolucion No. 45 de la Rectoria se dispuso")
        assert abre_un_acta(ABRE_ACTA)
        assert not abre_un_acta("1. Lectura y aprobacion del Acta de la sesion anterior")

    def test_se_parte_donde_una_cierra_y_la_otra_abre(self) -> None:
        from resolutions.domain.puntas_del_documento import (
            abre_una_resolucion,
            tramos_por_las_puntas,
        )

        textos = {1: ABRE_RESOLUCION + "\n" + CIERRA, 2: ABRE_RESOLUCION + "\n" + CIERRA, 3: SIGUE_SIN_CERRAR}
        tramos = tramos_por_las_puntas([1, 2, 3], textos.__getitem__, abre_una_resolucion)
        assert tramos == [[1], [2, 3]]

    def test_la_que_vuelve_detras_de_un_cierre_es_otra(self) -> None:
        from resolutions.domain.puntas_del_documento import (
            abre_una_resolucion,
            tramos_por_las_puntas,
        )

        textos = {1: ABRE_RESOLUCION, 2: CIERRA, 3: ABRE_RESOLUCION + "\n" + CIERRA, 4: ABRE_RESOLUCION}
        assert tramos_por_las_puntas([1, 2, 4], textos.__getitem__, abre_una_resolucion) == [[1, 2], [4]]

    def test_la_que_vuelve_sin_cierre_delante_se_queda(self) -> None:
        from resolutions.domain.puntas_del_documento import (
            abre_una_resolucion,
            tramos_por_las_puntas,
        )

        textos = {1: ABRE_RESOLUCION, 2: SIGUE_SIN_CERRAR, 3: SIGUE_SIN_CERRAR, 4: ABRE_RESOLUCION}
        assert tramos_por_las_puntas([1, 2, 4], textos.__getitem__, abre_una_resolucion) == [[1, 2, 4]]

    def test_la_copia_que_va_dentro_no_se_parte(self) -> None:
        from resolutions.domain.puntas_del_documento import (
            abre_una_resolucion,
            tramos_por_las_puntas,
        )

        textos = {1: ABRE_RESOLUCION + "\n" + CIERRA, 2: ABRE_RESOLUCION}
        assert tramos_por_las_puntas([1, 2], textos.__getitem__, abre_una_resolucion, no_abren={2}) == [[1, 2]]

    def test_el_acta_pegada_se_separa_y_el_anexo_de_otro_organo_no(self) -> None:
        from resolutions.application.acta_consejo import _partido_por_las_puntas

        acta = "# Acta N° 5 = (De Marzo 3/61)\nEn la ciudad de Cartagena se reunio el Consejo Directivo ...\n" + CIERRA
        de_un_comite = "ACTA No. 7 COMITE DE CURRICULO\nse reunio el comite ... \n" + CIERRA
        paginas = [acta, ABRE_ACTA + "\n" + CIERRA, de_un_comite]
        reparto = _partido_por_las_puntas(ActasDelPdf(tramos=(TramoDeActa(1, 3),)), paginas)
        assert [(t.desde, t.hasta) for t in reparto.tramos] == [(1, 1), (2, 3)]


class TestElComiteDeEducacionMedica:
    """UPD3859703 (1970-1972): la capa del escáner lee el «Nº» como letra o cifra, y las firmas van sin artículo (2026-12-01)."""

    @pytest.mark.parametrize(
        ("renglon", "numero"),
        [
            ("ACTA Nfl 1", 1),
            ("ACTA NS 2", 2),
            ("ACTA NB3", 3),
            ("ACTA N 9 4", 4),
            ("ACTANe 5", 5),
            ("ACTA N9 6", 6),
            ("ACTAN2 7", 7),
            ("ACTA N2 15", 15),
            ("ACTA N216", 16),
            ("JICTA N220", 20),
        ],
    )
    def test_el_ordinal_mal_leido(self, renglon: str, numero: int) -> None:
        texto = renglon + "\nACTA DEL COMITE DE EDUCACION - FACULTAD DE MEDICINA\nFecha: Diciembre 11/70\nHora: 2:30 p.m."
        (encabezado,) = encabezados_de_acta([texto])
        assert encabezado.valor == numero

    def test_un_numero_posible_pegado_no_se_toca(self) -> None:
        (encabezado,) = encabezados_de_acta(["ACTA N29\nFecha: Mayo 3/71\nHora: 2 p.m."])
        assert encabezado.valor == 29

    def test_el_cierre_sin_articulo_y_la_sesion_que_se_levanta(self) -> None:
        from resolutions.domain.puntas_del_documento import cierra_su_documento

        assert cierra_su_documento("... Siendo las 5 p.m. se levanta la sesion. Boris R., Presidente; Antonio S., Secretario")
        assert cierra_su_documento("Siendo las 4 p.m. se levanta la sesion")

    def test_las_manchas_del_escaneo_no_esconden_el_encabezado(self) -> None:
        from resolutions.domain.puntas_del_documento import abre_un_acta

        assert abre_un_acta("WM\nMM\n'<^-\n';I-.\nR\"-:\nACTA NS 2\nACTA DEL COMITE DE EDUCACION")

    def test_la_tabla_de_apertura_abre_aunque_el_encabezado_no_se_lea(self) -> None:
        from resolutions.domain.puntas_del_documento import abre_un_acta

        assert abre_un_acta("ACTA I'I2\nACTA DEL CONSEJO DIRECTIVO\nFECHA: SEPTIEMBRE 2 DE 1.971\nHORA: 10 A.M.")

    def test_la_portada_de_la_seccion_va_con_el_acta_de_detras(self) -> None:
        from resolutions.domain.puntas_del_documento import (
            abre_un_acta,
            tramos_por_las_puntas,
        )

        textos = {
            1: "ACTA No. 7\nFecha: Noviembre 30/71\nHora: 2 p.m.\n... se levanta la sesion. Presidente; Secretario",
            2: "ACTAS\nCONSEJO DIRECTIVO FACULTAD DE MEDICINA",
            3: "ACTA I'I2\nFECHA: SEPTIEMBRE 2 DE 1.971\nHORA: 10 A.M.\n...",
        }
        assert tramos_por_las_puntas([1, 2, 3], textos.__getitem__, abre_un_acta) == [[1], [2, 3]]


class TestElOrganoYLaFechaQueEscribeElActa:
    """El libro del Comité trae también actas del Consejo Directivo: cada una con el suyo y su fecha (2026-12-01)."""

    LIBRO = "UPD0000003 ACTAS DE COMITÉ EDUCACION MEDICA 1970-1972.pdf"

    @pytest.mark.parametrize(
        "renglon",
        ["ACTA DEL C®SEJO DIRECTIVO EXTRAORDINARIO DE U FACULTAD", "ACTA. lEL Genojo DIRECTIVO DE lA FACULTAD", "ACTA i)EL CCKSEJO DIRECTIVO"],
    )
    def test_el_consejo_directivo_escrito(self, renglon: str) -> None:
        from resolutions.domain.acta_consejo import organo_escrito

        assert organo_escrito(f"ACTA No. 16\n{renglon}\nFecha: Septiembre 14 de 1.971") == "CONSEJO DIRECTIVO"

    def test_el_nombre_lleva_el_organo_del_acta_y_el_comite_el_del_libro(self) -> None:
        from resolutions.application.acta_consejo import nombre_del_acta_de_consejo

        assert nombre_del_acta_de_consejo("ACTA No. 16", "16", "14-09-1971", (21, 29), libro=self.LIBRO, organo="CONSEJO DIRECTIVO") == (
            "ACTA No. 16 - CONSEJO DIRECTIVO - 14-09-1971"
        )
        assert nombre_del_acta_de_consejo("ACTA No. 1", "1", "26-11-1970", (2, 4), libro=self.LIBRO, organo="COMITE") == (
            "ACTA No. 1 - COMITE DE EDUCACION MEDICA - 26-11-1970"
        )

    def test_en_un_libro_sin_organo_propio_nada_cambia(self) -> None:
        from resolutions.domain.acta_consejo import organo_de_la_fila

        assert organo_de_la_fila("CONSEJO DIRECTIVO", "1ACTAS DE CONSEJO N°22 Y 23 2016.pdf") is None

    @pytest.mark.parametrize(
        ("texto", "esperada"),
        [
            ("ACTA No. 1\nFecha: Noviembre 26/70\nHora: 2:30 p.m.", "1970-11-26"),
            ("ACTA No. 4\nFecha: Enero 22 de 1.971\nHora: 2:30 P.M.", "1971-01-22"),
            ("# Acta N.º 25 -\n(De Octubre 18/60)\nA las 8:10 p.m. se reunieron", "1960-10-18"),
        ],
    )
    def test_la_fecha_de_mes_y_anio_corto_o_con_punto(self, texto: str, esperada: str) -> None:
        assert str(leer_acta([texto]).fecha) == esperada

    def test_la_sesion_extraordinaria_del_directivo(self) -> None:
        texto = "ACTA No. 16\nACTA DEL C®SEJO DIRECTIVO EXTRAORDINARIO DE U FACULTAD\nFecha: Septiembre 14 de 1.971"
        assert leer_acta([texto]).sesion == "EXTRAORDINARIA"


class TestLaHojaCompartidaQueAbreLaSiguiente:
    """UPD3859705: cada hoja era una resolución entera y el agrupador la metía también en la anterior (2026-12-01).

    Partirlas por las puntas dejaba esos trozos como PDF sueltos: 150 PDF de 128 hojas.
    """

    @staticmethod
    def _grupo(codigo, paginas, compartidas=(), contadas=()):
        from resolutions.domain.grouping import PageGroup
        from resolutions.domain.resolution_code import ResolutionCode

        return PageGroup(
            code=ResolutionCode(value=codigo, raw=codigo),
            page_numbers=list(paginas),
            compartidas=tuple(compartidas),
            contadas_en_otra=tuple(contadas),
        )

    def test_la_hoja_va_solo_con_la_que_abre_en_ella(self) -> None:
        from resolutions.application.process_document import _partido_por_las_puntas
        from resolutions.domain.grouping import GroupingResult

        hoja = "# RESOLUCION NUMERO {n}.\n(20 DE OCTUBRE DE 1927)\nPOR LA CUAL ...\nComuniquese y cumplase. El Presidente. El Secretario."
        textos = {1: hoja.format(n=65), 2: hoja.format(n=66), 3: hoja.format(n=67)}
        grupos = [
            self._grupo("065", [1, 2], [2]),
            self._grupo("066", [2, 3], [2, 3], [2]),
            self._grupo("067", [3], [3], [3]),
        ]
        resultado, partidas = _partido_por_las_puntas(GroupingResult(groups=grupos, quarantine=[], repairs=[]), textos, set())
        assert [(g.code.value, g.page_numbers, g.contadas_en_otra) for g in resultado.groups] == [
            ("065", [1], ()),
            ("066", [2], ()),
            ("067", [3], ()),
        ]
        assert partidas == {}


class TestElNombreAlLadoDeAlumno:
    """El formulario de Medicina de 1946-1975: el nombre a mano va al lado de «Alumno» (el operador, 2026-12-01)."""

    @pytest.mark.parametrize(
        ("texto", "nombre"),
        [
            ("con el fin de practicar el examen final de Grado del Alumno Julio Perez Gomez\nPresidio el acto el senor Decano", "JULIO PEREZ GOMEZ"),
            ("examen preparatorio de grado del Alumno\nMaria Luisa Torres de Leon\nEl Jurado Examinador quedo integrado", "MARIA LUISA TORRES DE LEON"),
            ("Alumno Pedro Rivas Mendoza", "PEDRO RIVAS MENDOZA"),
        ],
    )
    def test_la_zona_del_nombre(self, texto: str, nombre: str) -> None:
        from resolutions.domain.nombres import zona_del_nombre

        assert zona_del_nombre(texto) == nombre

    def test_el_alumno_del_cuerpo_no_es_un_nombre(self) -> None:
        from resolutions.domain.nombres import zona_del_nombre

        assert zona_del_nombre("examinaron al alumno en la mencionada Tesis de acuerdo con las disposiciones reglamentarias") is None

    @staticmethod
    def _trozo(texto, x0, y0, x1, y1):
        from resolutions.domain.formulario import Trozo

        return Trozo(texto, x0, y0, x1, y1, "Times")

    def test_la_franja_va_del_rotulo_al_borde_en_su_renglon(self) -> None:
        from resolutions.application.acta_consejo import _banda_del_nombre

        trozos = [self._trozo("Alumno__", 296, 388, 341, 399), self._trozo("alumno", 228, 545, 260, 556)]
        banda = _banda_del_nombre(trozos, 658, 954)
        assert banda is not None and banda.x0 > 0.4 and banda.x1 == 1.0
        assert banda.y0 < 388 / 954 < 399 / 954 < banda.y1 < 545 / 954

    def test_el_rotulo_al_final_del_renglon_lleva_el_de_abajo(self) -> None:
        from resolutions.application.acta_consejo import _banda_del_nombre

        banda = _banda_del_nombre([self._trozo("Alumno", 520, 250, 560, 262)], 655, 957)
        assert banda is not None and banda.x0 == 0.0 and banda.y1 > (262 + 30) / 957


class TestElEncabezadoDeLaCopiaDeActa:
    """«COPIA DE ACTA DE GRADO - Promoción 1973» se llamaba «LISTA DE ALUMNOS» por su lista de graduados (2026-12-01)."""

    @pytest.mark.parametrize(
        ("cabeza", "titulo"),
        [
            ("COPIA DE ACTA DE GRADO - PROMOCION - 1.973.- GRADUACION - ENERO 25/74.- CEREMONIA", "COPIA DE ACTA DE GRADO - PROMOCION 1973 - GRADUACION 25-01-1974"),
            ("COPIA DE ACTA DE GR/VDO - PROMOCION' - /'; . ' GRADUACION ENE RO*1.25/74 CEREMONIA", "COPIA DE ACTA DE GRADO - GRADUACION 25-01-1974"),
            ("ACTA DO GRADO,- PROMOCION - 1.974 - PAG. NE 2", "ACTA DE GRADO - PROMOCION 1974"),
        ],
    )
    def test_el_titulo(self, cabeza: str, titulo: str) -> None:
        from resolutions.domain.acta_grado import acta_de_la_promocion

        assert acta_de_la_promocion(cabeza) == titulo

    def test_la_lista_de_un_semestre_sigue_igual(self) -> None:
        from resolutions.domain.acta_grado import acta_de_la_promocion

        assert acta_de_la_promocion("LISTA DE ALUMNOS IX SEMESTRE DE ODONTOLOGIA 1 PERIODO 1984") is None


class TestElNombreTrasElAlumnoEnLaFrase:
    """Un acta de un solo alumno: el nombre que sigue a «alumno» en la frase (2026-12-01). La colectiva, no."""

    @pytest.mark.parametrize(
        ("texto", "nombre"),
        [
            ("la nota final de Grado del alumno:JUAN B. PEREZ GOMEZ, quien finalizo su Internado", "JUAN B PEREZ GOMEZ"),
            ("el 2o preparatorio de grado del alumno Antonio Rivas B. Las materias de examen fueron", "ANTONIO RIVAS B"),
            ("el primer preparatorio de Grado del alumno Victor Medina\nLas materias de examen fueron", "VICTOR MEDINA"),
            ("del alumno Pedro Jose de la Hoz y Mora, quien", "PEDRO JOSE DE LA HOZ Y MORA"),
        ],
    )
    def test_el_nombre(self, texto: str, nombre: str) -> None:
        from resolutions.domain.nombres import zona_del_nombre

        assert zona_del_nombre(texto) == nombre

    def test_la_colectiva_no_da_nombre(self) -> None:
        from resolutions.domain.nombres import zona_del_nombre

        assert zona_del_nombre("la nota final de grado de los alumnos que finalizaron su Internado Rotatorio") is None
        assert zona_del_nombre("en su orden examinaron al alumno en la mencionada Tesis de acuerdo") is None

    def test_el_titulo_con_su_fecha_no_lleva_otra(self) -> None:
        from resolutions.domain.acta_grado import nombre_de_lo_que_no_es_un_graduado

        fila = {
            "acta": "COPIA DE ACTA DE GRADO - GRADUACION 25-01-1974",
            "fecha": "21-05-1974",
            "pagina_inicial": 113,
            "pagina_final": 114,
            "archivo": "UPD0000004 ACTAS DE GRADO 1961-1975.pdf",
        }
        assert "21-05-1974" not in nombre_de_lo_que_no_es_un_graduado(fila)


class TestElNombreTrasElTratamiento:
    """Sin «alumno»: «… que presentará el Sr. NOMBRE. Las materias…» es el nombre (el operador, 2026-12-01)."""

    def test_el_senor_que_presenta_el_examen(self) -> None:
        from resolutions.domain.nombres import zona_del_nombre

        texto = "el cuarto preparatorio de Grado que presentara el Sr. Pedro Ma Lopez de Rivas\nLas materias de examen fueron"
        assert zona_del_nombre(texto) == "PEDRO MA LOPEZ DE RIVAS"

    def test_el_senor_decano_no_es_un_nombre(self) -> None:
        from resolutions.domain.nombres import zona_del_nombre

        assert zona_del_nombre("Presidio el acto el senor Decano y estuvieron presentes") is None
        assert zona_del_nombre("fue llamado a examen el Sr. Rivas y este contesto por el tiempo reglamentario") is None


class TestLaIaConfirmaConElApellidoDelante:
    """La IA que mira el renglón contesta a veces «APELLIDO NOMBRE» o con una inicial de más: lo confirma igual.

    UPD3859689 pág. 10 (2026-12-01): se leyó el nombre del alumno, arriba y en
    «del alumno…», y la IA dijo lo mismo con el apellido delante; el PDF salía
    «EXAMEN SUPLETORIO - fecha - PAGINAS 10-10». Nombres inventados.
    """

    def test_las_mismas_palabras_en_otro_orden_confirman(self) -> None:
        from resolutions.domain.historia_medicina import NombreVotado
        from resolutions.domain.revision_de_nombres import (
            decidir_el_nombre,
            dice_lo_mismo,
        )

        assert dice_lo_mismo("VILLAR TEODORO", "TEODORO VILLAR")
        decision = decidir_el_nombre(
            NombreVotado("TEODORO VILLAR", "TEODORO VILLAR", ()), ["TEODORO VILLAR"], mirada="VILLAR TEODORO"
        )
        # Confirmado por la IA, y en el orden del papel.
        assert decision.por_la_ia and decision.nombre == "TEODORO VILLAR"

    def test_la_inicial_de_mas_confirma(self) -> None:
        from resolutions.domain.historia_medicina import NombreVotado
        from resolutions.domain.revision_de_nombres import (
            decidir_el_nombre,
            dice_lo_mismo,
        )

        assert dice_lo_mismo("ANSELMO RIVAS T", "ANSELMO RIVAS")
        votado = NombreVotado("ANSELMO RIVAS", "ANSELMO RIVAS", ("ANSELMO",))
        decision = decidir_el_nombre(votado, ["ANSELMO RIVAS", "ANSELMO RIBAS"], mirada="ANSELMO RIVAS T")
        assert decision.por_la_ia and decision.estado != "a revisión"

    def test_otra_persona_no_confirma(self) -> None:
        from resolutions.domain.revision_de_nombres import dice_lo_mismo

        assert not dice_lo_mismo("TEODORO VILLAR MOYA", "TEODORO VILLAR")
        assert not dice_lo_mismo("ANSELMO RIVAS", "ANSELMO RIOS")
        assert not dice_lo_mismo("T", "T")

    def test_el_nombre_mirado_nombra_el_pdf_del_examen(self) -> None:
        from resolutions.domain.acta_grado import nombre_a_la_perfeccion

        assert nombre_a_la_perfeccion("TEODORO VILLAR", manuscrito=True, mirado=True)
