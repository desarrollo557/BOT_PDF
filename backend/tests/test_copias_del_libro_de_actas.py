"""La misma hoja escaneada dos veces en un libro de actas: el segundo PDF lleva «- COPIA» (2026-12-15).

La auditoría de la carpeta 13 de Medicina encontró que 41 de los 115 PDF de
actas que se llamaban como otro eran la misma hoja escaneada otra vez. El
comparador de tinta (``adapters/hojas_iguales``) ya decidía eso en las
resoluciones; aquí se fija que el libro de actas lo usa y que el nombre con
«- COPIA» pasa la puerta del estándar. Todos los nombres son inventados.
"""

from __future__ import annotations

from resolutions.application.acta_consejo import COPIA, SesionDeActa, con_las_copias
from resolutions.domain.esqueleto_de_nombres import nombre_interno_de_la_posesion
from resolutions.domain.estandar_de_nombres import cumplimiento_de_la_entrega
from resolutions.domain.nombre_con_identificador import _posesion_recortada
from resolutions.domain.piezas_de_acta import SIN_SESION, PiezaDeActa


class _Hojas:
    """Las parejas de páginas que son la misma hoja; cuenta cuántas veces se le pregunta."""

    def __init__(self, *iguales: tuple[int, int]) -> None:
        self._iguales = {frozenset(par) for par in iguales}
        self.preguntas: list[tuple[int, int]] = []

    def misma_hoja(self, una: int, otra: int) -> bool:
        self.preguntas.append((una, otra))
        return frozenset((una, otra)) in self._iguales


def _sesion(orden: int, nombre: str, desde: int, hasta: int | None = None) -> SesionDeActa:
    return SesionDeActa(orden, nombre, (PiezaDeActa(SIN_SESION, desde, hasta or desde),))


def test_la_segunda_hoja_igual_lleva_copia_y_la_primera_queda_como_estaba() -> None:
    sesiones = [
        _sesion(1, "MANUEL PEREZ - CUARTO PREPARATORIO - 12-09-1950", 3),
        _sesion(2, "ANA GOMEZ - QUINTO PREPARATORIO - 14-09-1950", 4),
        _sesion(3, "MANUEL PEREZ - CUARTO PREPARATORIO - 12-09-1950", 5),
    ]

    nuevas = con_las_copias(sesiones, _Hojas((3, 5)))

    assert [s.nombre for s in nuevas] == [
        "MANUEL PEREZ - CUARTO PREPARATORIO - 12-09-1950",
        "ANA GOMEZ - QUINTO PREPARATORIO - 14-09-1950",
        f"MANUEL PEREZ - CUARTO PREPARATORIO - 12-09-1950 - {COPIA}",
    ]


def test_dos_hojas_distintas_con_el_mismo_nombre_quedan_igual() -> None:
    """Lo que no es la misma hoja no se toca: el repetido lo dice la puerta del estándar."""
    sesiones = [
        _sesion(1, "JUAN DIAZ - OPOSICION - 01-02-1940", 1),
        _sesion(2, "JUAN DIAZ - OPOSICION - 01-02-1940", 2),
    ]

    assert con_las_copias(sesiones, _Hojas()) == sesiones


def test_solo_se_comparan_los_que_se_llaman_igual() -> None:
    hojas = _Hojas()
    sesiones = [_sesion(1, "A PEREZ - ACTA - 01-01-1950", 1), _sesion(2, "B PEREZ - ACTA - 01-01-1950", 2)]

    con_las_copias(sesiones, hojas)

    assert hojas.preguntas == []


def test_la_tercera_copia_se_compara_con_el_original() -> None:
    sesiones = [_sesion(n, "LUIS ROJAS - TERCER PREPARATORIO - 10-10-1948", p) for n, p in ((1, 7), (2, 9), (3, 11))]

    nuevas = con_las_copias(sesiones, _Hojas((7, 9), (7, 11)))

    assert [s.nombre.endswith(f" - {COPIA}") for s in nuevas] == [False, True, True]


def test_la_hoja_compartida_con_la_sesion_anterior_no_es_una_copia() -> None:
    """Dos sesiones que empiezan en la misma página comparten la hoja: no son dos escaneos."""
    hojas = _Hojas((6, 6))
    sesiones = [
        _sesion(1, "ACTA DE GRADO COLECTIVA - DOCTOR EN MEDICINA", 6, 8),
        _sesion(2, "ACTA DE GRADO COLECTIVA - DOCTOR EN MEDICINA", 6, 9),
    ]

    assert con_las_copias(sesiones, hojas) == sesiones


def test_la_sesion_sin_piezas_no_se_compara() -> None:
    sesiones = [SesionDeActa(1, "X PEREZ - ACTA - 01-01-1950", ()), SesionDeActa(2, "X PEREZ - ACTA - 01-01-1950", ())]

    assert con_las_copias(sesiones, _Hojas()) == sesiones


def test_la_posesion_copia_vuelve_a_su_esqueleto_con_copia_detras() -> None:
    assert nombre_interno_de_la_posesion("POSESION PEDRO PEREZ CARGO PORTERO - COPIA") == (
        "PEDRO PEREZ - POSESION - PORTERO - COPIA"
    )
    assert nombre_interno_de_la_posesion("POSESION PEDRO PEREZ CARGO PORTERO ANULADA - 22-04-1997 - COPIA") == (
        "PEDRO PEREZ - POSESION - PORTERO - ANULADA - 22-04-1997 - COPIA"
    )
    assert nombre_interno_de_la_posesion("POSESION SIN DILIGENCIAR - COPIA").endswith(" - COPIA")


def test_el_recorte_de_la_posesion_no_pierde_la_copia() -> None:
    corto = _posesion_recortada(
        "POSESION PEDRO PEREZ CARGO PREPARADOR DE BACTERIOLOGIA DEL HOSPITAL - 22-04-1997 - COPIA", 60
    )

    assert corto == "POSESION PEDRO PEREZ CARGO PREPARADOR - 22-04-1997 - COPIA"


def test_la_copia_y_su_original_pasan_la_puerta_del_estandar() -> None:
    """El par original/copia ya no es un repetido, y la copia de cada forma cumple el estándar."""
    nombres = [
        "090_MANUEL PEREZ - CUARTO PREPARATORIO - 12-09-1950.pdf",
        "092_MANUEL PEREZ - CUARTO PREPARATORIO - 12-09-1950 - COPIA.pdf",
        "010_PEDRO GOMEZ - ACTA DE JURADO DE TESIS - NO. 94 - 11-11-1958.pdf",
        "011_PEDRO GOMEZ - ACTA DE JURADO DE TESIS - NO. 94 - 11-11-1958 - COPIA.pdf",
        "014_POSESION PEDRO PEREZ CARGO PORTERO.pdf",
        "015_POSESION PEDRO PEREZ CARGO PORTERO - COPIA.pdf",
        "016_ACTA DE GRADO NO. 2 JUAN GOMEZ - DOCTOR EN MEDICINA Y CIRUGIA.pdf",
        "017_ACTA DE GRADO NO. 2 JUAN GOMEZ - DOCTOR EN MEDICINA Y CIRUGIA - COPIA.pdf",
    ]

    informe = cumplimiento_de_la_entrega(nombres, de_la_universidad=True).as_dict()

    assert informe["faltas"] == {}
    assert informe["cumplen"] == len(nombres)
    # Sin «- COPIA», el mismo par sí es un repetido.
    sin_copia = [n.replace(" - COPIA", "") for n in nombres]
    assert cumplimiento_de_la_entrega(sin_copia, de_la_universidad=True).as_dict()["faltas"]
