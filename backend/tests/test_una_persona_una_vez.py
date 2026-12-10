"""Una persona, una vez: ni el nombre repetido ni el alumno con su padre y el oficio (2026-12-09).

De los PDF ya entregados de la Universidad, 79 llevaban el nombre dos veces
y otros tantos el del alumno pegado al renglón de su padre con su oficio. Los
nombres de estas pruebas son inventados.
"""

from __future__ import annotations

from resolutions.domain.datos_esperados import DatosDeUnaHistoria, revisar_una_historia
from resolutions.domain.estandar_de_nombres import (
    MAS_DE_UNA_PERSONA,
    faltas_de_la_forma,
    faltas_del_archivo,
)
from resolutions.domain.historia_medicina import nombre_del_renglon
from resolutions.domain.nombres import mas_de_una_persona, una_vez


class TestLaPiezaComun:
    def test_el_nombre_repetido_se_dice_una_vez(self) -> None:
        assert una_vez("LARA PINO TOMAS LARA PINO TOMAS") == "LARA PINO TOMAS"

    def test_repetido_en_otro_orden_queda_la_primera_vez(self) -> None:
        assert una_vez("TOMAS LARA PINO LARA PINO TOMAS") == "TOMAS LARA PINO"

    def test_dos_apellidos_iguales_no_son_una_repeticion(self) -> None:
        assert una_vez("PORTO PORTO") == "PORTO PORTO"
        assert una_vez("TOMAS RAFAEL PINO PINO") == "TOMAS RAFAEL PINO PINO"

    def test_el_apellido_con_la_frase_pegada_se_quita(self) -> None:
        # «Pinedo- con el objeto» dejó «PINEDOCON PINEDO» (2026-12-10).
        assert una_vez("TOMAS LARA PINOCON PINO") == "TOMAS LARA PINO"

    def test_un_apellido_que_termina_igual_no_se_toca(self) -> None:
        assert una_vez("HUGO BARRIOS FALCON") == "HUGO BARRIOS FALCON"
        assert una_vez("ANA CALDERON RUIZ") == "ANA CALDERON RUIZ"

    def test_el_alumno_con_su_padre_y_el_oficio_es_mas_de_una_persona(self) -> None:
        assert mas_de_una_persona("LARA PINO TOMAS RAFAEL LARA CONTADOR")

    def test_cinco_palabras_propias_son_una_persona(self) -> None:
        assert not mas_de_una_persona("ANA MARIA DEL CARMEN LARA PINO")
        # Repetida, una vez: no cuenta dos veces sus palabras.
        assert not mas_de_una_persona("ANA MARIA LARA PINO ANA MARIA LARA PINO")


class TestEnElOrigen:
    def test_el_renglon_repetido_da_el_nombre_una_vez(self) -> None:
        assert nombre_del_renglon("Nombre del alumno LARA PINO TOMAS LARA PINO TOMAS") == "LARA PINO TOMAS"

    def test_el_renglon_con_el_padre_no_da_nombre(self) -> None:
        # No se adivina dónde acaba el alumno: se lee otra vez o va a Revisión.
        assert nombre_del_renglon("Nombre del alumno LARA PINO TOMAS RAFAEL LARA CONTADOR") is None

    def test_la_imagen_del_markdown_no_es_un_nombre(self) -> None:
        assert nombre_del_renglon("Nombre del alumno ![img-0.jpeg](img-0.jpeg)") is None

    def test_la_ficha_academica_repetida_da_el_nombre_una_vez(self) -> None:
        from resolutions.domain.historia_academica import leer_ficha

        ficha = leer_ficha("ESTUDIANTE Lara Pino Tomas Lara Pino Tomas SEXO M CEDULA No. 12345678")
        assert ficha.nombre == "LARA PINO TOMAS"


class TestElAgenteDeDatos:
    @staticmethod
    def _historia(nombre: str) -> DatosDeUnaHistoria:
        return DatosDeUnaHistoria(
            nombre=nombre,
            identificacion="12345678",
            tipo_de_identificacion="cédula",
            codigo="549310044",
            anio_inicial=1993,
            anio_final=1996,
        )

    def test_mas_de_una_persona_va_a_revision(self) -> None:
        [hallazgo] = revisar_una_historia(self._historia("LARA PINO TOMAS RAFAEL LARA CONTADOR"), este_anio=2026)
        assert hallazgo.gravedad == "error" and "más de una persona" in hallazgo.texto

    def test_una_persona_pasa(self) -> None:
        assert revisar_una_historia(self._historia("LARA PINO TOMAS"), este_anio=2026) == []


class TestElReglamento:
    def test_el_repetido_se_mide_en_cualquier_ruta(self) -> None:
        # En el PDF de la Universidad y en la forma de todo nombre o asunto, la del FUID.
        archivo = "01_LARA PINO TOMAS LARA PINO TOMAS - MEDICINA.pdf"
        assert MAS_DE_UNA_PERSONA in {f.regla for f in faltas_del_archivo(archivo, de_la_universidad=True)}
        assert MAS_DE_UNA_PERSONA in {f.regla for f in faltas_de_la_forma("LARA PINO TOMAS LARA PINO TOMAS - MATRICULA")}

    def test_el_padre_y_el_oficio_se_miden_en_la_universidad(self) -> None:
        medidas = {f.regla for f in faltas_del_archivo("01_LARA PINO TOMAS RAFAEL LARA CONTADOR - MEDICINA.pdf", de_la_universidad=True)}
        assert MAS_DE_UNA_PERSONA in medidas

    def test_un_titulo_no_es_el_lugar_de_una_persona(self) -> None:
        archivo = "01_MEDICO CIRUJANO - LARA PINO TOMAS.pdf"
        assert MAS_DE_UNA_PERSONA not in {f.regla for f in faltas_del_archivo(archivo, de_la_universidad=True)}

    def test_la_cabeza_de_un_documento_no_es_una_persona(self) -> None:
        nombre = "01_POSESION DEL CARGO DE MIEMBRO SUPLENTE DEL CONSEJO DIRECTIVO DE LA ESCUELA.pdf"
        assert MAS_DE_UNA_PERSONA not in {f.regla for f in faltas_del_archivo(nombre, de_la_universidad=True)}

    def test_el_agente_dice_una_vez_a_la_persona(self) -> None:
        from resolutions.application.agente_del_estandar import asegurar_la_entrega

        entrega = asegurar_la_entrega(
            ["TOMAS LARA PINO TOMAS LARA PINO - DOCTOR EN MEDICINA Y CIRUGIA"],
            paginas=[(1, 2)],
            de_grado=[True],
            documento="UPD1 ACTAS DE GRADO 1913-1923.pdf",
        )
        assert entrega.nombres[0] == "TOMAS LARA PINO - DOCTOR EN MEDICINA Y CIRUGIA"

    def test_el_fuid_dice_una_vez_a_la_persona(self) -> None:
        from resolutions.adapters.fuid_de_la_entrega import fila_del_fuid

        fila = {
            "tipo": "MATRICULA",
            "asunto": "TOMAS LARA PINO TOMAS LARA PINO - MATRICULA",
            "archivo_generado": "03_TOMAS LARA PINO TOMAS LARA PINO - MATRICULA.pdf",
            "archivo": "UPD1 MATRICULAS.pdf",
        }
        assert fila_del_fuid(fila).asunto == "TOMAS LARA PINO - MATRICULA"
