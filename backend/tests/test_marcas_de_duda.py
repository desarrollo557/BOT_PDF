"""Las marcas de duda de los lectores de manuscritos (2026-11-30). Textos inventados."""

from __future__ import annotations

from resolutions.domain.marcas_de_duda import Duda, leer_marcas


class TestLasMarcas:
    def test_la_palabra_dudosa_queda_con_su_mejor_lectura(self):
        marcado = leer_marcas("Nómbrase al Dr. Ledesma [?] profesor")
        assert marcado.limpio == "Nómbrase al Dr. Ledesma profesor"
        (marca,) = marcado.marcas
        assert marca.duda is Duda.PROBABLE and marca.texto == "Ledesma"
        assert marcado.limpio[marca.inicio : marca.fin] == "Ledesma"

    def test_lo_ilegible_no_deja_texto_pero_si_su_lugar(self):
        marcado = leer_marcas("a los [ilegible] días")
        assert marcado.limpio == "a los  días"
        assert marcado.marcas[0].duda is Duda.ILEGIBLE and marcado.marcas[0].texto == ""

    def test_la_lectura_probable_del_documento_de_requisitos(self):
        marcado = leer_marcas("firma [lectura probable: Casimiro Pardo]")
        assert marcado.limpio == "firma Casimiro Pardo"
        assert marcado.marcas[0].texto == "Casimiro Pardo"

    def test_la_nota_al_margen_queda_como_texto(self):
        marcado = leer_marcas("Resuelve: [margen: anulada] Nómbrase")
        assert marcado.marcas == ()
        assert marcado.margenes == ("anulada",)
        assert "[margen: anulada]" in marcado.limpio

    def test_sin_marcas_el_texto_queda_igual(self):
        assert leer_marcas("Dada en Cartagena").limpio == "Dada en Cartagena"
