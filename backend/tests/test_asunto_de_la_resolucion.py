"""El asunto de la resolución en el FUID con la ortografía de siempre, y el resumen de lo que resuelve (2026-12-02).

El operador: «en el inventario hay resoluciones manuscritas que están en
mayúsculas y tienen poco texto… que esté todo el inventario estandarizado… las
de manuscritos: sacar el resuelve y un resumen, pero manteniendo el estándar
ortográfico». Como el resumen de las actas del mismo FUID: el rótulo en
mayúsculas y lo demás como se escribe. Los nombres son inventados; el
resumidor es falso: ninguna prueba llama a un proveedor.
"""

from __future__ import annotations

from resolutions.application.resolution_fuid import (
    asunto,
    filas_de_resoluciones,
    resumenes_del_resuelve,
)
from resolutions.domain.asunto_de_la_resolucion import (
    en_ortografia_normal,
    resumen_valido,
    seccion_del_resuelve,
)
from resolutions.domain.grouping import PageGroup
from resolutions.domain.resolution_code import ResolutionCode

_MANUSCRITA = (
    "Resolución No. 004\n"
    "El Presidente de la Facultad de Medicina\nResuelve:\n"
    "Art. 1º Concédese al profesor Dr. Andres R. Lopez Mora la licencia que solicita, y nómbrase en su reem-\n"
    "plazo, en interinidad, al Dr. Pedro Ruiz Vela.\nComuníquese y cúmplase.\n"
    "Dada en Cartagena a los diez (10) días del mes de Mayo de 1924."
)


def _grupo(numero: str = "004-1924", paginas: tuple[int, ...] = (1,)) -> PageGroup:
    return PageGroup(code=ResolutionCode.parse(numero), page_numbers=list(paginas), fecha="1924-05-10")


class TestLaOrtografiaDeSiempre:
    def test_lo_que_viene_en_mayusculas_va_en_minuscula_con_sus_nombres(self):
        leido = (
            "CONCEDE LA LICENCIA SOLICITADA, AL DR. ANDRES LOPEZ MORA, Y NÓMBRESE AL SR. PEDRO A. RUIZ V., PROFESOR "
            "DEL CURSO DE ANATOMÍA 1º, POR EL TIEMPO QUE DURE LA LICENCIA"
        )
        assert en_ortografia_normal(leido) == (
            "Concede la licencia solicitada, al Dr. Andres Lopez Mora, y nómbrese al Sr. Pedro A. Ruiz V., profesor "
            "del curso de anatomía 1º, por el tiempo que dure la licencia"
        )
        # «de la Cruz» sigue el nombre porque Cruz es un apellido conocido (la lista de nombres del bot).
        conocidas = {"PEDRO", "CRUZ"}
        assert en_ortografia_normal("NOMBRAR AL SEÑOR PEDRO DE LA CRUZ COMO PORTERO DE LA UNIVERSIDAD DE CARTAGENA", conocidas) == (
            "Nombrar al señor Pedro de la Cruz como portero de la Universidad de Cartagena"
        )
        assert "de la Facultad de Ciencias Sociales y Educación" in en_ortografia_normal(
            "CONFORMAR EL COMITÉ DE LA FACULTAD DE CIENCIAS SOCIALES Y EDUCACIÓN, INTEGRADO POR"
        )

    def test_sin_cortes_de_renglon_ni_formula_de_cierre_ni_puntos_suspensivos(self):
        leido = "Lamentase la muerte del Dr. Andres Lopez, pérdida irreparable para el De- partamento de Bolívar"
        assert en_ortografia_normal(leido).endswith("para el Departamento de Bolívar")
        cerrada = "Nómbrase al Dr. Pedro Ruiz Vela. Comuníquese y cúmplase. Dada en Cartagena a los 10 días"
        assert en_ortografia_normal(cerrada) == "Nómbrase al Dr. Pedro Ruiz Vela."
        assert "…" not in en_ortografia_normal("Fijar las fechas de los exámenes, así: " + "primero, " * 120)

    def test_lo_que_ya_viene_bien_escrito_no_se_toca(self):
        assert en_ortografia_normal("fijar la fecha del examen") == "Fijar la fecha del examen"
        assert en_ortografia_normal(None) is None and en_ortografia_normal("  ") is None


class TestElResumenDeLaIA:
    def test_la_seccion_va_del_resuelve_a_la_formula_de_cierre(self):
        seccion = seccion_del_resuelve([_MANUSCRITA])
        assert seccion.startswith("Art. 1º Concédese") and "reemplazo" in seccion
        assert "Comuníquese" not in seccion and "Dada en" not in seccion

    def test_vale_si_esta_en_su_ortografia_y_anclado_al_papel(self):
        bueno = "Concede licencia al Dr. Andres R. Lopez Mora y nombra en su reemplazo al Dr. Pedro Ruiz Vela."
        assert resumen_valido(bueno, [_MANUSCRITA]) == bueno

    def test_no_vale_un_nombre_que_el_papel_no_dice_ni_las_mayusculas_ni_una_disculpa(self):
        assert resumen_valido("Concede licencia al Dr. Ramon Gil Soto y nombra al Dr. Luis Paz Rey.", [_MANUSCRITA]) is None
        assert resumen_valido("CONCEDE LICENCIA AL DR. ANDRES LOPEZ MORA", [_MANUSCRITA]) is None
        assert resumen_valido("No puedo resumir este texto.", [_MANUSCRITA]) is None
        assert resumen_valido("Concede licencia al Dr. Andres Lopez Mora y…", [_MANUSCRITA]) is None


class TestElAsuntoDelFuid:
    def test_el_rotulo_en_mayusculas_y_lo_que_resuelve_como_se_escribe(self):
        assert asunto(_grupo(), "Fijar la fecha del examen") == "RESOLUCION 004-1924 - Fijar la fecha del examen"

    def test_sin_resumen_el_articulo_primero_en_su_ortografia(self):
        [fila] = filas_de_resoluciones([_grupo()], nombre_del_archivo="UPD0000007 RESOLUCIONES 1924.pdf", texto_de=lambda _n: _MANUSCRITA)
        assert fila.asunto.startswith("RESOLUCION 004-1924 - Concédese al profesor Dr. Andres R. Lopez Mora")
        assert "reemplazo" in fila.asunto and "Dada en" not in fila.asunto and "…" not in fila.asunto

    def test_con_el_resumen_de_la_ia(self):
        grupo = _grupo()
        resumen = "Concede licencia al Dr. Andres R. Lopez Mora y nombra en su reemplazo al Dr. Pedro Ruiz Vela."
        resumenes = resumenes_del_resuelve([grupo], lambda _n: _MANUSCRITA, lambda _seccion: resumen)
        [fila] = filas_de_resoluciones(
            [grupo], nombre_del_archivo="UPD0000007 RESOLUCIONES 1924.pdf", texto_de=lambda _n: _MANUSCRITA, resumenes=resumenes
        )
        assert fila.asunto == f"RESOLUCION 004-1924 - {resumen}"

    def test_el_resumen_que_no_vale_o_falla_deja_el_articulo_primero(self):
        grupo = _grupo()

        def falla(_seccion: str) -> str:
            raise RuntimeError("sin red")

        assert resumenes_del_resuelve([grupo], lambda _n: _MANUSCRITA, falla) == {}
        inventado = resumenes_del_resuelve([grupo], lambda _n: _MANUSCRITA, lambda _s: "Nombra al Dr. Ramon Gil Soto y al Sr. Luis Paz Rey.")
        assert inventado == {}

    def test_solo_las_que_se_piden(self):
        leidas: list[str] = []

        def resumir(seccion: str) -> str:
            leidas.append(seccion)
            return "Concede licencia al Dr. Andres R. Lopez Mora."

        assert resumenes_del_resuelve([_grupo()], lambda _n: _MANUSCRITA, resumir, cuales=lambda _g: False) == {}
        assert leidas == []
