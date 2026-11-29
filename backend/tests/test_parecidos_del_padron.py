"""La búsqueda de parecidos en el padrón dice por dónde va, y es más rápida sin cambiar nada (2026-11-28).

En el libro colectivo UPD3859802 el revisor de nombres buscaba a cada uno de sus
2281 graduados entre las personas parecidas del padrón: unos dos minutos sin un
solo aviso, y la salud del trabajo pasaba a «parece bloqueado». Ahora avisa con
el ``avance`` de siempre, y la comparación de palabras salta lo imposible por el
largo y recuerda cada pareja: con un padrón sintético de 3700 personas, de 657 s
a 51 s, con el mismo resultado persona por persona. Nombres inventados.
"""

from __future__ import annotations

from difflib import SequenceMatcher

import pytest

from resolutions.application.revisor_de_nombres import PorRevisar, revisar_los_nombres
from resolutions.domain import historia_medicina as hm
from resolutions.domain.padron import IndiceDelPadron, Persona
from resolutions.domain.text_distance import damerau_levenshtein


def _padron(cuantas: int) -> IndiceDelPadron:
    nombres = ["MARIA", "LUZ", "ROSA", "CARMEN", "ELVIRA", "NORMA"]
    apellidos = ["PADILLA", "OSORIO", "CANTILLO", "MESA", "ARRIETA", "VILLADIEGO", "BARRIOS", "TORRES"]
    return IndiceDelPadron(
        Persona(
            f"{apellidos[i % 8]} {apellidos[(i // 8) % 8]} {nombres[i % 6]} {nombres[(i // 6) % 6]}",
            cedula=str(30_000_000 + i),
            fuente="acta de grado",
        )
        for i in range(cuantas)
    )


class TestDicePorDondeVa:
    def test_avisa_mientras_busca_y_termina_en_el_total(self):
        personas = [PorRevisar(n, ["PADILLA OSORIO LUZ MARINA"]) for n in range(30)]
        avisos = []
        revisar_los_nombres(personas, padron=_padron(60), avance=lambda que, hechos, total: avisos.append((que, hechos, total)))

        del_padron = [aviso for aviso in avisos if aviso[0] == "buscando parecidos en el padrón de"]
        assert del_padron, "dice por dónde va la búsqueda en el padrón"
        assert del_padron[0][1] == 1 and del_padron[-1] == ("buscando parecidos en el padrón de", 30, 30)
        assert all(total == 30 for _, _, total in del_padron)

    def test_como_mucho_un_aviso_cada_pocos_segundos(self, monkeypatch):
        reloj = [100.0]
        monkeypatch.setattr("resolutions.application.revisor_de_nombres.time.monotonic", lambda: reloj[0])
        avisos = []
        personas = [PorRevisar(n, ["PADILLA OSORIO LUZ MARINA"]) for n in range(10)]
        revisar_los_nombres(personas, padron=_padron(20), avance=lambda *aviso: avisos.append(aviso))
        # Sin que pase el tiempo: el primero y el último, nada más.
        assert [hechos for _, hechos, _ in avisos] == [1, 10]

    def test_al_avisar_atiende_la_cancelacion(self):
        from resolutions.application.control import Cancelled

        class _Control:
            def __init__(self):
                self.veces = 0

            def check(self):
                self.veces += 1
                raise Cancelled("el operador canceló el trabajo")

        control = _Control()
        with pytest.raises(Cancelled):
            revisar_los_nombres([PorRevisar(1, ["PADILLA OSORIO LUZ MARINA"])], padron=_padron(10), control=control)
        assert control.veces == 1


#: Parejas de palabras de todos los largos: iguales, mal leídas, de largos muy distintos.
_PAREJAS = [
    (una, otra)
    for una in ("MARIA", "MARIAA", "MARINA", "PADILLA", "PADIYA", "VILLADIEGO", "VILLADIEGA", "LUZ", "ROSA", "VELESEUZ")
    for otra in ("MARIA", "MARINA", "MARIANA", "PADILLA", "VILLADIEGO", "LUZ", "LUIS", "ROSALBA", "VELASQUEZ", "OSORIO")
]


@pytest.mark.parametrize(("una", "otra"), _PAREJAS)
def test_la_comparacion_rapida_dice_lo_mismo_que_la_de_antes(una, otra):
    """La cota del largo y la memoria de parejas no cambian ni una respuesta."""
    antes_parecidas = una == otra or SequenceMatcher(None, una, otra).ratio() >= hm.PARECIDO_DE_PALABRA
    antes_a_medias = 1 - damerau_levenshtein(una, otra) / max(len(una), len(otra)) >= hm.PARECIDO_A_MEDIAS
    assert hm._parecidas(una, otra) == antes_parecidas
    assert hm._a_medias(una, otra) == antes_a_medias


def test_cada_pareja_de_palabras_se_compara_una_vez():
    """MARIAA contra MARIA cientos de veces en un libro: la comparación cara, una sola."""
    hm._parecido.cache_clear()
    padron = IndiceDelPadron(
        Persona(f"GARCIA PEREZ MARIA {apellido}", cedula=str(40_000_000 + i), fuente="acta de grado")
        for i, apellido in enumerate(["OSORIO", "MESA", "TORRES", "BARRIOS", "PADILLA"] * 40)
    )
    padron.parecidos("GARSIA PERES MARIAA OSORIO", 3)
    calculadas = hm._parecido.cache_info().misses
    padron.parecidos("GARSIA PERES MARIAA OSORIO", 3)
    assert hm._parecido.cache_info().misses == calculadas, "la segunda vez no compara nada"
    # Cuatro palabras leídas contra las siete del padrón, como mucho una vez cada pareja.
    assert calculadas <= 4 * 7
