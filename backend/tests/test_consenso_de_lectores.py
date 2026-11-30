"""El voto palabra por palabra entre lectores de familias distintas (2026-11-30). Textos inventados."""

from __future__ import annotations

from resolutions.domain.consenso_de_lectores import Lectura, Nivel, votar

OCR = "Resolución Número 2.\nNómbrase al Dr. Belisario Montes.\nDada a los tres días de Abril de 1924."
VISION = "Resolución Número 2.\nNómbrase al Dr. Belisario Mendoza.\nDada a los dos días de Abril de 1924."
HTR = "Resolucion Numer 2.\nNombrese al Dr Belisaro Montes.\nDada a los dos dias de Abril de1924."


def lecturas(*textos_y_familias):
    return [Lectura(lector=f, familia=f, texto=t) for t, f in textos_y_familias]


class TestElVoto:
    def test_gana_lo_que_dicen_mas_familias(self):
        votado = votar(lecturas((OCR, "ocr"), (VISION, "vision"), (HTR, "htr")))
        # La fecha: el OCR dijo «tres», la visión y el HTR «dos».
        assert "a los dos días" in votado.texto
        # El apellido: la visión lo cambió, el OCR y el HTR dicen Montes.
        assert "Belisario Montes" in votado.texto

    def test_la_base_pone_la_estructura_y_la_puntuacion(self):
        votado = votar(lecturas((OCR, "ocr"), (VISION, "vision"), (HTR, "htr")))
        assert votado.texto.splitlines()[0] == "Resolución Número 2."
        assert votado.texto.count("\n") == OCR.count("\n")

    def test_a_igual_apoyo_gana_la_base(self):
        votado = votar(lecturas(("Profesor Ledesma", "ocr"), ("Profesor Ledezma", "vision")))
        assert votado.texto == "Profesor Ledesma"

    def test_a_igual_apoyo_gana_la_mas_confiada(self):
        ocr = Lectura(lector="ocr", familia="ocr", texto="Profesor Ledezma", confianzas=(0.99, 0.40))
        htr = Lectura(lector="htr", familia="htr", texto="Profesor Ledesma", confianzas=(0.98, 0.95))
        assert votar([ocr, htr]).texto == "Profesor Ledesma"

    def test_la_misma_familia_no_cuenta_dos_veces(self):
        # Dos pasadas de la visión no le ganan al OCR y al HTR juntos.
        votado = votar(
            [
                Lectura(lector="ocr", familia="mistral-ocr", texto="Casimiro Pardo"),
                Lectura(lector="paleografo", familia="mistral-vision", texto="Casimiro Prado"),
                Lectura(lector="conciliador", familia="mistral-vision", texto="Casimiro Prado"),
                Lectura(lector="htr", familia="htr", texto="Casimiro Pardo"),
            ]
        )
        assert votado.texto == "Casimiro Pardo"

    def test_nunca_inventa_una_palabra(self):
        votado = votar(lecturas((OCR, "ocr"), (VISION, "vision"), (HTR, "htr")))
        leidas = {w for t in (OCR, VISION, HTR) for w in t.replace("\n", " ").replace(".", " ").split()}
        assert all(p.texto in leidas for p in votado.palabras)


class TestLaConfianza:
    def test_lo_que_dicen_todos_es_alta(self):
        votado = votar(lecturas((OCR, "ocr"), (VISION, "vision"), (HTR, "htr")))
        abril = next(p for p in votado.palabras if p.texto == "Abril")
        assert abril.nivel is Nivel.ALTA

    def test_lo_que_discrepa_y_gana_por_mayoria_es_media_y_dice_la_alternativa(self):
        votado = votar(lecturas((OCR, "ocr"), (VISION, "vision"), (HTR, "htr")))
        dos = next(p for p in votado.palabras if p.texto == "dos")
        assert dos.nivel is Nivel.MEDIA and dos.cambiada
        assert ("tres", ("ocr",)) in dos.alternativas

    def test_lo_que_lee_uno_solo_contra_otro_es_baja(self):
        votado = votar(lecturas(("Ledesma", "ocr"), ("Ledezma", "vision")))
        assert votado.palabras[0].nivel is Nivel.BAJA
        assert votado.dudosas == votado.palabras

    def test_las_posiciones_apuntan_al_texto_votado(self):
        votado = votar(lecturas((OCR, "ocr"), (VISION, "vision"), (HTR, "htr")))
        assert all(votado.texto[p.inicio : p.fin] == p.texto for p in votado.palabras)
