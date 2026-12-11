"""Ninguna fecha fuera de los años del libro, y la lista de alumnos que el acta trae en otra hoja.

El operador, 2026-12-11, al revisar «prueba - PROCESADO»: «todos los registros
cumplen con el estándar?». Dos faltas de los libros de actas:

* El libro de posesiones 1947-1951 dio 48 fechas fuera de sus años: el «7»
  escrito a mano en «194_» leído «4», el «1» de 1951 leído «7». El año se
  busca dentro del libro, con las vecinas; si no hay uno solo, «N/A».
* El acta de los exámenes de revisión de 1926 abre con las cuestiones y nombra
  a sus alumnos en la segunda hoja: salía «EXAMEN DE REVISION VARIOS
  ESTUDIANTES - fecha», sin ninguno.

Datos inventados.
"""

from __future__ import annotations

from datetime import date

from resolutions.domain.serie_del_legajo import anio_dentro_del_libro

LIBRO = (1947, 1951)


class TestElAnioDentroDelLibro:
    def test_el_anio_mal_leido_toma_el_de_sus_vecinas(self):
        """«03-06-1944» entre diligencias del 03-06-1947: el 7 leído 4."""
        assert anio_dentro_del_libro(date(1944, 6, 3), date(1947, 6, 3), date(1947, 6, 3), LIBRO) == date(1947, 6, 3)

    def test_el_de_1957_entre_las_de_junio_de_1951(self):
        assert anio_dentro_del_libro(date(1957, 6, 15), date(1951, 6, 10), date(1951, 6, 20), LIBRO) == date(1951, 6, 15)

    def test_con_una_sola_vecina_vale_si_un_solo_anio_casa(self):
        """La última diligencia del libro: sólo la anterior la acota."""
        assert anio_dentro_del_libro(date(1957, 6, 15), date(1951, 5, 30), None, LIBRO) == date(1951, 6, 15)

    def test_dos_anios_posibles_y_una_sola_cifra_distinta_decide(self):
        """Entre el 01-1949 y el 12-1950, el 15-06 cabe en 1949 y en 1950, y los dos cambian una sola cifra de «1940».

        Ninguno se distingue: queda sin fecha."""
        assert anio_dentro_del_libro(date(1940, 6, 15), date(1949, 1, 10), date(1950, 12, 1), LIBRO) is None

    def test_la_cifra_distinta_elige_entre_dos(self):
        """Entre el 01-1948 y el 12-1949: 1948 y 1949 caben; de «1958», sólo 1948 cambia una cifra."""
        assert anio_dentro_del_libro(date(1958, 6, 15), date(1948, 1, 10), date(1949, 12, 1), LIBRO) == date(1948, 6, 15)

    def test_ningun_anio_casa_con_las_vecinas(self):
        """El 15-01 entre el 01-06 y el 30-06 de 1951: con ningún año del libro cae entre ellas."""
        assert anio_dentro_del_libro(date(1957, 1, 15), date(1951, 6, 1), date(1951, 6, 30), LIBRO) is None

    def test_al_final_del_libro_decide_el_anio_del_lugar(self):
        """Sin vecina siguiente, 1947 y 1951 cambian una cifra de «1957»: las de alrededor son de 1951."""
        assert anio_dentro_del_libro(
            date(1957, 6, 18), date(1947, 6, 20), None, LIBRO, del_lugar=[1947, 1951, 1951, 1951, 1951]
        ) == date(1951, 6, 18)
        assert anio_dentro_del_libro(date(1957, 6, 18), date(1947, 6, 20), None, LIBRO) is None

    def test_las_vecinas_fuera_de_orden_no_acotan(self):
        """El «20-06-1947» mal leído tras el 21-06-1951: las vecinas no acotan, decide el lugar."""
        assert anio_dentro_del_libro(
            date(1957, 6, 28), date(1951, 6, 21), date(1947, 6, 20), LIBRO, del_lugar=[1951, 1951, 1951, 1947]
        ) == date(1951, 6, 28)

    def test_sin_vecinas_no_se_decide(self):
        assert anio_dentro_del_libro(date(1944, 6, 3), None, None, LIBRO) is None

    def test_la_fecha_dentro_del_libro_no_se_toca(self):
        assert anio_dentro_del_libro(date(1948, 6, 3), date(1947, 6, 3), date(1949, 6, 3), LIBRO) is None


def _lectura(pagina: int, fecha: date | None, *, ceremonia: bool = False):
    from resolutions.application.acta_consejo import _Lectura
    from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa

    return _Lectura(
        tramo=TramoDeActa(pagina, pagina, ceremonia=ceremonia),
        acta=ActaDeConsejo(rotulo="ACTA DE GRADO", titulo="DILIGENCIA DE POSESION", fecha=fecha),
        foliadas=[pagina],
    )


class TestLaPuertaDelLibro:
    LIBRO = "UPD0000001 LIBRO DE POSESION 1947-1951.pdf"

    def _puerta(self, lecturas, libro=LIBRO):
        from resolutions.application.acta_consejo import InventariarActa

        InventariarActa._fechas_dentro_del_libro(lecturas, libro)

    def test_corrige_el_anio_y_lo_dice(self):
        lecturas = [_lectura(2, date(1947, 6, 3)), _lectura(3, date(1944, 6, 3)), _lectura(4, date(1947, 6, 5))]
        self._puerta(lecturas)
        assert lecturas[1].acta.fecha == date(1947, 6, 3)
        assert any("fuera de los años del libro (1947-1951)" in nota for nota in lecturas[1].razonado)
        assert lecturas[0].razonado == [] and lecturas[2].razonado == []

    def test_una_racha_fuera_del_libro_toma_las_vecinas_de_dentro(self):
        """Veinte diligencias seguidas en 1957: las vecinas son las de dentro, a los dos lados de la racha."""
        lecturas = [
            _lectura(2, date(1951, 6, 1)),
            _lectura(3, date(1957, 6, 8)),
            _lectura(4, date(1957, 6, 12)),
            _lectura(5, date(1951, 6, 20)),
        ]
        self._puerta(lecturas)
        assert [lectura.acta.fecha for lectura in lecturas] == [
            date(1951, 6, 1), date(1951, 6, 8), date(1951, 6, 12), date(1951, 6, 20),
        ]  # fmt: skip

    def test_sin_un_anio_seguro_queda_en_n_a(self):
        lecturas = [_lectura(2, date(1951, 6, 1)), _lectura(3, date(1957, 1, 15)), _lectura(4, date(1951, 6, 30))]
        self._puerta(lecturas)
        assert lecturas[1].acta.fecha is None
        assert any("queda en N/A" in nota for nota in lecturas[1].razonado)

    def test_la_portada_no_cuenta(self):
        portada = _lectura(1, date(1940, 1, 1), ceremonia=True)
        self._puerta([portada, _lectura(2, date(1947, 6, 3))])
        assert portada.acta.fecha == date(1940, 1, 1)

    def test_el_libro_sin_anios_en_su_nombre_no_se_toca(self):
        lecturas = [_lectura(2, date(1947, 6, 3)), _lectura(3, date(1944, 6, 3)), _lectura(4, date(1947, 6, 5))]
        self._puerta(lecturas, "UPD0000002 EXAMENES SUPLETORIOS.pdf")
        assert lecturas[1].acta.fecha == date(1944, 6, 3)


#: La primera hoja del acta de los exámenes de revisión: las cuestiones, sin alumnos.
_PRIMERA_HOJA = (
    "Año escolar de 1926\n"
    "En la ciudad de Cartagena, a los once días del mes de febrero de 1926, se constituyó en el Salón de "
    "Exámenes de la Facultad el Consejo de Examinadores, con el objeto de practicar los exámenes de revisión "
    "de que trata el Art. 135 del Reglamento.\n"
    "Física Experimental\n"
    "I- Qué es estado radiante de un cuerpo?\n"
    "II- Qué son los rayos de Röntgen?\n"
)
#: La segunda: más cuestiones y la lista de los alumnos.
_SEGUNDA_HOJA = (
    "Como no todos los aspirantes concurrieron oportunamente, el Consejo propuso el siguiente cuestionario.\n"
    "Química General\n"
    "I- Propiedades químicas del potasio?\n"
    "El personal de alumnos inscritos en primer año para la prueba de admisión es el siguiente:\n"
    "1º Tomas Lara Pino, de 18 años de edad, natural de Arenal, Departamento de Bolívar.\n"
    "2º Ana Vega Ruiz, de 24 años de edad, natural de Bogotá, Departamento de Cundinamarca.\n"
    "3º Pedro Gil Mora, de 20 años de edad, natural de Tolú.\n"
)


class TestLaListaEnOtraHoja:
    def _acta(self, segunda: str):
        from resolutions.application.acta_consejo import (
            PESO_DE_LA_IA,
            _las_de_varios_alumnos,
            _Lectura,
        )
        from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa

        lectura = _Lectura(
            tramo=TramoDeActa(62, 63),
            acta=ActaDeConsejo(rotulo="ACTA DE GRADO", titulo="EXAMEN DE REVISION", examen="REVISION"),
            foliadas=[62, 63],
            textos=[(_PRIMERA_HOJA, PESO_DE_LA_IA)],
        )
        paginas = [""] * 61 + [_PRIMERA_HOJA, segunda]
        _las_de_varios_alumnos([lectura], paginas)
        return lectura

    def test_el_primer_alumno_sale_de_la_segunda_hoja(self):
        lectura = self._acta(_SEGUNDA_HOJA)
        assert lectura.varios_alumnos[:2] == ("TOMAS LARA PINO", "ANA VEGA RUIZ")
        assert lectura.colectiva

    def test_sin_lista_en_ninguna_hoja_sigue_sin_nombrarlos(self):
        from resolutions.application.acta_consejo import SIN_NOMBRARLOS

        lectura = self._acta("El Consejo acordó las cuestiones. Química General I- Propiedades del potasio?")
        assert lectura.varios_alumnos == (SIN_NOMBRARLOS,)
        assert not lectura.colectiva
