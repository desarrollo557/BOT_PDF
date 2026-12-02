"""La lectura probabilística de los manuscritos: familias, calibración, CTC, canal ruidoso, lenguaje propio, índice, certeza y el lector de la hoja (2026-12-02).

Todos los nombres son inventados.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date

import pytest

from resolutions.domain.calibracion import (
    Platt,
    beta_inferior,
    brier,
    ece,
    isotonica,
    umbral_para,
    wilson_superior,
)
from resolutions.domain.certeza_de_campos import (
    CalibracionDeCampos,
    Campo,
    Estado,
    Evidencia,
    decidir_campo,
    mismo_valor,
)
from resolutions.domain.confusiones import ModeloDeConfusiones, aprender, candidatas
from resolutions.domain.consenso_de_lectores import (
    FAMILIA_HTR,
    FAMILIA_LOCAL,
    FAMILIA_OCR,
    FAMILIA_VISION,
    Lectura,
    familia_de,
)
from resolutions.domain.ctc import (
    codificar,
    n_mejores,
    posteriores,
    puntuar,
    puntuar_dentro,
)
from resolutions.domain.indice_probabilistico import Clase, indexar
from resolutions.domain.lector_de_la_hoja import (
    INSTRUCCIONES_DEL_LECTOR_DE_LA_HOJA,
    contexto_del_libro,
    leer_la_respuesta,
    validar_hoja,
)
from resolutions.domain.lenguaje_propio import ModeloDeLenguaje

# -- las familias ------------------------------------------------------------------------------------


class TestLasFamilias:
    def test_cada_lector_con_su_familia(self):
        assert familia_de("mistral-ocr") == FAMILIA_OCR
        # El renglón ampliado que lee el mismo OCR no es una familia nueva.
        assert familia_de("mistral-ocr-renglon") == FAMILIA_OCR
        assert familia_de("paleografo") == FAMILIA_VISION
        assert familia_de("lector-de-la-hoja") == FAMILIA_VISION
        assert familia_de("juez-del-nombre") == FAMILIA_VISION
        assert familia_de("kraken-ppocr-small") == FAMILIA_HTR
        assert familia_de("tesseract") == FAMILIA_LOCAL

    def test_el_conciliador_no_vota(self):
        assert familia_de("conciliador") is None
        assert familia_de("conciliada") is None

    def test_un_lector_desconocido_es_su_propia_familia(self):
        assert familia_de("otro-lector") == "otro-lector"


# -- la calibración ----------------------------------------------------------------------------------


class TestLaCalibracion:
    def test_cero_errores_en_cien_no_es_cero_por_ciento(self):
        assert 0.03 < wilson_superior(0, 100) < 0.04
        assert wilson_superior(0, 0) == 1.0
        assert wilson_superior(0, 1000) < wilson_superior(0, 100)

    def test_con_pocos_casos_la_certeza_no_vale_como_certeza(self):
        assert beta_inferior(1.0, 0) < 0.8
        assert beta_inferior(0.99, 2000) > 0.97
        assert beta_inferior(0.99, 10) < beta_inferior(0.99, 1000)

    def test_platt_es_creciente_y_queda_entre_cero_y_uno(self):
        puntos = [-3, -2, -1, -0.5, 0, 0.5, 1, 2, 3, 4]
        aciertos = [False, False, False, True, False, True, True, True, True, True]
        platt = Platt.ajustar(puntos, aciertos)
        ps = [platt.probabilidad(x) for x in puntos]
        assert all(0 < p < 1 for p in ps)
        assert ps == sorted(ps)
        assert Platt.de_dict(platt.como_dict()).casos == 10

    def test_la_isotonica_nunca_baja(self):
        tramos = isotonica(
            [0.1, 0.2, 0.3, 0.4, 0.5, 0.6], [False, True, False, True, True, True]
        )
        valores = [tramos.probabilidad(x) for x in (0.05, 0.2, 0.35, 0.55, 0.9)]
        assert valores == sorted(valores)

    def test_lo_dicho_contra_lo_que_paso(self):
        assert ece([1.0, 1.0, 0.0, 0.0], [True, True, False, False]) == 0.0
        assert brier([0.5, 0.5], [True, False]) == 0.25
        assert ece([0.9] * 10, [True] * 5 + [False] * 5) > 0.3

    def test_el_umbral_mas_bajo_que_cumple_el_error(self):
        ps = [0.99] * 300 + [0.7] * 100
        aciertos = [True] * 300 + [True] * 50 + [False] * 50
        umbral = umbral_para(ps, aciertos, objetivo=0.02)
        assert umbral == 0.99
        assert umbral_para([0.9] * 10, [False] * 10, objetivo=0.01) is None


# -- el CTC: verificar contra los píxeles ------------------------------------------------------------------


ALFABETO = ["<b>", "A", "B", "C", " "]
CLASES = {letra: i for i, letra in enumerate(ALFABETO) if i}


def _matriz(columnas: list[dict[str, float]]) -> list[list[float]]:
    """Una matriz CTC sintética: cada columna, la probabilidad de cada clase (el resto, repartido)."""
    filas = []
    for columna in columnas:
        resto = 1.0 - sum(columna.values())
        otras = [c for c in ALFABETO if c not in columna]
        fila = [
            math.log(max(1e-6, columna.get(c, resto / max(1, len(otras)))))
            for c in ALFABETO
        ]
        filas.append(fila)
    return filas


AB = _matriz([{"A": 0.9}, {"<b>": 0.9}, {"B": 0.8, "C": 0.15}, {"<b>": 0.9}])


class TestElCtc:
    def test_la_imagen_prefiere_lo_que_dice(self):
        assert puntuar(AB, codificar("AB", CLASES)) > puntuar(AB, codificar("AC", CLASES))
        ps = posteriores([puntuar(AB, codificar(t, CLASES)) for t in ("AB", "AC", "CC")])
        assert abs(sum(ps) - 1) < 1e-9
        assert ps[0] > 0.8

    def test_una_palabra_dentro_del_renglon(self):
        renglon = _matriz(
            [{"C": 0.9}, {" ": 0.9}, {"A": 0.9}, {"B": 0.9}, {" ": 0.9}, {"C": 0.9}]
        )
        assert puntuar_dentro(renglon, codificar(" AB ", CLASES)) > puntuar_dentro(
            renglon, codificar(" BA ", CLASES)
        )

    def test_las_n_mejores_y_el_lenguaje_no_manda(self):
        mejores = n_mejores(AB, ALFABETO, n=3)
        assert mejores[0][0] == "AB"

        # Un lenguaje que adora la C no le gana a la imagen.
        def adora_la_c(_prefijo: str, letra: str) -> float:
            return 0.0 if letra == "C" else math.log(0.01)

        assert (
            n_mejores(AB, ALFABETO, n=3, lenguaje=adora_la_c, peso_del_lenguaje=0.3)[0][0]
            == "AB"
        )

    def test_codificar_prueba_sin_tilde_y_sabe_cuando_no_puede(self):
        assert codificar("Áb", CLASES) == [1, 2]
        assert codificar("AZ", CLASES) is None

    def test_codificar_descompone_la_tilde_si_el_modelo_la_tiene_aparte(self):
        # El modelo de PP-OCRv6 escribe los acentos descompuestos (NFD): la letra y la tilde aparte.
        con_tilde = {**CLASES, "́": 5}
        assert codificar("Á", con_tilde) == [1, 5]
        assert codificar("Á", CLASES) == [1]


# -- el canal ruidoso ---------------------------------------------------------------------------------


class TestElCanalRuidoso:
    def test_da_con_lo_escrito_por_la_confusion_aprendida(self):
        modelo = aprender(
            [("VILLANNERA", "VILLANUEVA"), ("MANNEL", "MANUEL"), ("SAMNEL", "SAMUEL")]
        )
        assert modelo.p_letra("N", "U") > modelo.p_letra("X", "U")
        lista = candidatas("Villannera", ["VILLANUEVA", "VILLAREAL", "VILLALBA"], modelo)
        assert lista[0][0] == "VILLANUEVA"
        assert abs(sum(p for _, p in lista) - 1) < 1e-6

    def test_lo_leido_siempre_queda_como_candidata(self):
        lista = candidatas("Quintanilla", ["QUINTANA"], ModeloDeConfusiones())
        assert any(forma == "Quintanilla" for forma, _ in lista)

    def test_lo_lejano_no_es_candidata(self):
        assert all(forma != "ZAPATA" for forma, _ in candidatas("VILLANUEVA", ["ZAPATA"]))

    def test_va_y_vuelve_en_json(self):
        modelo = aprender([("MANNEL", "MANUEL")])
        assert ModeloDeConfusiones.de_dict(modelo.como_dict()) == modelo


# -- el lenguaje propio -------------------------------------------------------------------------------


FORMULAS = [
    "En Cartagena a los veinte dias del mes de marzo se reunieron para practicar el primer examen preparatorio del alumno",
    "practicar el segundo examen preparatorio del alumno",
    "se procedio a practicar el examen preparatorio",
] * 5


class TestElLenguajePropio:
    def test_sabe_como_se_escribe_en_estos_libros(self):
        modelo = ModeloDeLenguaje.entrenar(FORMULAS)
        assert modelo.log_p("examen preparatorio") > modelo.log_p("examen prepzratorio")
        assert modelo.log_p_siguiente("PREPARATORI", "O") > modelo.log_p_siguiente(
            "PREPARATORI", "X"
        )

    def test_da_probabilidad_a_lo_nunca_visto(self):
        modelo = ModeloDeLenguaje.entrenar(FORMULAS)
        assert modelo.log_p("Zirandolfo") > -math.inf

    def test_reparte_bien_y_va_y_vuelve(self):
        modelo = ModeloDeLenguaje.entrenar(FORMULAS)
        total = sum(
            modelo.p_siguiente("PREP", letra)
            for letra in "ABCDEFGHIJKLMNÑOPQRSTUVWXYZ0123456789 "
        )
        assert total <= 1.0 + 1e-9
        assert ModeloDeLenguaje.de_dict(modelo.como_dict()).log_p(
            "examen"
        ) == pytest.approx(modelo.log_p("examen"))


# -- el índice probabilístico ---------------------------------------------------------------------------


def _ocr(texto: str, confianzas: tuple = ()) -> Lectura:
    return Lectura("mistral-ocr", FAMILIA_OCR, texto, confianzas)


def _vision(texto: str) -> Lectura:
    return Lectura("lector-de-la-hoja", FAMILIA_VISION, texto)


def _htr(texto: str) -> Lectura:
    return Lectura("kraken-ppocr", FAMILIA_HTR, texto)


class TestElIndice:
    def test_cada_sitio_con_sus_lecturas_y_su_probabilidad(self):
        indice = indexar(
            [
                _ocr("del alumno Teodoro Quintana"),
                _vision("del alumno Teodoro Quintano"),
                _htr("del alumno Teodoro Quintana"),
            ]
        )
        sitio = indice.posiciones[3]
        assert sitio.clase is Clase.NOMBRE
        assert sitio.mejor.forma == "Quintana"
        assert {h.forma for h in sitio.hipotesis} == {"Quintana", "Quintano"}
        assert sitio.p_ninguna > 0
        assert indice.texto_mas_probable() == "del alumno Teodoro Quintana"
        assert indice.relevancia("QUINTANA") > 0.6
        assert indice.relevancia_de_frase(["del", "alumno"]) > 0.6

    def test_una_sola_lectura_nunca_es_certeza(self):
        indice = indexar([_ocr("Teodoro")])
        assert indice.posiciones[0].probabilidad < 1.0

    def test_la_misma_familia_no_cuenta_dos_veces(self):
        indice = indexar(
            [
                _ocr("Quintano"),
                Lectura("mistral-ocr-renglon", FAMILIA_OCR, "Quintano"),
                _vision("Quintana"),
                _htr("Quintana"),
            ]
        )
        assert indice.posiciones[0].mejor.forma == "Quintana"

    def test_la_marca_de_duda_baja_la_probabilidad(self):
        limpia = (
            indexar([_vision("Quintana"), _ocr("Quintana")]).posiciones[0].probabilidad
        )
        marcada = (
            indexar([_vision("Quintana [?]"), _ocr("Quintana")])
            .posiciones[0]
            .probabilidad
        )
        assert marcada < limpia

    def test_las_alternativas_del_lector_entran_como_hipotesis(self):
        indice = indexar(
            [_vision("Quintano")],
            alternativas=[("lector-de-la-hoja", "Quintano", ["Quintana"])],
        )
        formas = {h.forma: h for h in indice.posiciones[0].hipotesis}
        assert formas["Quintana"].alternativa
        assert formas["Quintana"].p < formas["Quintano"].p

    def test_la_imagen_reparte_la_probabilidad(self):
        lecturas = [_ocr("Quintano"), _vision("Quintana")]
        sin = indexar(lecturas).posiciones[0]
        con = indexar(lecturas, ctc={0: {"QUINTANA": 0.95, "QUINTANO": 0.05}}).posiciones[
            0
        ]
        assert con.mejor.forma == "Quintana"
        assert con.p_de("QUINTANA") > sin.p_de("QUINTANA")

    def test_el_lexico_desempata_pero_no_inventa(self):
        indice = indexar(
            [_ocr("Quintano"), _vision("Quintana")], lexico=frozenset({"QUINTERO"})
        )
        assert all(h.forma != "QUINTERO" for h in indice.posiciones[0].hipotesis)


# -- la certeza de cada dato ---------------------------------------------------------------------------------


def _ev(valor, lector, familia, **kw) -> Evidencia:
    return Evidencia(
        campo=kw.pop("campo", Campo.NOMBRE),
        valor=valor,
        lector=lector,
        familia=familia,
        **kw,
    )


class TestLaCerteza:
    def test_dos_familias_y_la_imagen_confirman(self):
        decision = decidir_campo(
            Campo.NOMBRE,
            [
                _ev(
                    "Teodoro Quintana",
                    "mistral-ocr",
                    FAMILIA_OCR,
                    ctc=0.9,
                    cita="del alumno Teodoro Quintana",
                    renglon=3,
                ),
                _ev("QUINTANA TEODORO", "lector-de-la-hoja", FAMILIA_VISION),
            ],
        )
        assert decision.estado is Estado.CONFIRMADO
        assert decision.valor == "Teodoro Quintana"
        assert decision.cita == "del alumno Teodoro Quintana" and decision.renglon == 3
        assert decision.p > 0.9

    def test_sin_la_imagen_dos_lectores_de_nombres_no_bastan(self):
        decision = decidir_campo(
            Campo.NOMBRE,
            [
                _ev("Teodoro Quintana", "mistral-ocr", FAMILIA_OCR),
                _ev("Teodoro Quintana", "lector-de-la-hoja", FAMILIA_VISION),
            ],
        )
        assert decision.estado is Estado.SEGUNDA_MIRADA

    def test_una_sola_familia_nunca_confirma(self):
        decision = decidir_campo(
            Campo.NOMBRE,
            [
                _ev("Teodoro Quintana", "mistral-ocr", FAMILIA_OCR, ctc=0.99),
                _ev("Teodoro Quintana", "mistral-ocr-renglon", FAMILIA_OCR),
            ],
        )
        assert decision.estado is not Estado.CONFIRMADO
        assert "sólo lo leyó" in decision.motivo

    def test_la_imagen_que_contradice_impide_confirmar(self):
        decision = decidir_campo(
            Campo.NOMBRE,
            [
                _ev("Teodoro Quintano", "mistral-ocr", FAMILIA_OCR, ctc=0.1),
                _ev("Teodoro Quintano", "lector-de-la-hoja", FAMILIA_VISION, ctc=0.1),
            ],
        )
        assert decision.estado is Estado.REVISION
        assert "la imagen apoya otra" in decision.motivo

    def test_la_estructura_que_contradice_impide_confirmar(self):
        decision = decidir_campo(
            Campo.FECHA,
            [
                _ev(
                    date(1926, 8, 21),
                    "mistral-ocr",
                    FAMILIA_OCR,
                    campo=Campo.FECHA,
                    ctc=0.95,
                    estructura=False,
                ),
                _ev(
                    date(1926, 8, 21),
                    "lector-de-la-hoja",
                    FAMILIA_VISION,
                    campo=Campo.FECHA,
                    estructura=False,
                ),
            ],
        )
        assert decision.estado is not Estado.CONFIRMADO
        assert "orden o la serie" in decision.motivo

    def test_el_conciliador_no_suma_familia(self):
        decision = decidir_campo(
            Campo.NUMERO,
            [
                _ev("12", "conciliador", None, campo=Campo.NUMERO, ctc=0.95),
                _ev("12", "mistral-ocr", FAMILIA_OCR, campo=Campo.NUMERO),
            ],
        )
        assert decision.fuentes == (FAMILIA_OCR,)
        assert decision.estado is not Estado.CONFIRMADO

    def test_lo_del_operador_confirma(self):
        decision = decidir_campo(
            Campo.NOMBRE,
            [
                _ev("Teodoro Quintano", "mistral-ocr", FAMILIA_OCR),
                _ev("Teodoro Quintana", "padron", None, del_operador=True),
            ],
        )
        assert (
            decision.estado is Estado.CONFIRMADO and decision.valor == "Teodoro Quintana"
        )

    def test_las_alternativas_y_el_dato_que_nadie_leyo(self):
        decision = decidir_campo(
            Campo.NUMERO,
            [
                _ev("012", "mistral-ocr", FAMILIA_OCR, campo=Campo.NUMERO),
                _ev("13", "lector-de-la-hoja", FAMILIA_VISION, campo=Campo.NUMERO),
            ],
        )
        assert len(decision.alternativas) == 1
        assert decision.como_dict()["estado"] in {"revision", "segunda mirada"}
        assert decidir_campo(Campo.CEDULA, []).estado is Estado.SIN_DATO

    def test_mismo_valor_por_dato(self):
        assert mismo_valor(Campo.NUMERO, "012", "12")
        assert mismo_valor(Campo.CEDULA, "45.466.499", "45466499")
        assert mismo_valor(Campo.NOMBRE, "Teodoro Quintana M.", "QUINTANA TEODORO")
        assert not mismo_valor(Campo.NOMBRE, "Teodoro Quintana", "Teodoro Quintano")

    def test_la_calibracion_va_y_vuelve(self):
        calibracion = CalibracionDeCampos(
            umbral={"nombre": 0.9}, platt={"nombre": Platt(a=1.2, b=-0.1, casos=50)}
        )
        assert (
            CalibracionDeCampos.de_dict(calibracion.como_dict()).umbral_de(Campo.NOMBRE)
            == 0.9
        )


# -- el lector de la hoja de pie a cabeza -------------------------------------------------------------------


RESPUESTA = {
    "tipo": "acta de examen preparatorio",
    "renglones": [
        {"n": 1, "region": "encabezado", "texto": "Folio 12", "dudas": []},
        {
            "n": 2,
            "region": "cuerpo",
            "texto": "En Cartagena a los veinte dias del mes de Marzo de mil novecientos veinte y seis",
            "dudas": [],
        },
        {
            "n": 3,
            "region": "cuerpo",
            "texto": "se practicó el primer examen preparatorio del alumno Sr. Teodoro Quintana",
            "dudas": [{"palabra": "Quintana", "alternativas": ["Quintano", "Quintanar"]}],
        },
        {"n": 4, "region": "firmas", "texto": "El Presidente, Rodrigo Ballestas", "dudas": []},
    ],
    "campos": {
        "numero": None,
        "folio": {"valor": "12", "cita": "Folio 12", "renglon": 1},
        "cedula": None,
        "lugar": {"valor": "Cartagena", "cita": "En Cartagena", "renglon": 2},
        "organo": None,
        "fecha": {
            "literal": "veinte dias del mes de Marzo de mil novecientos veinte y seis",
            "dia": 20, "mes": 3, "anio": 1926,
            "cita": "a los veinte dias del mes de Marzo de mil novecientos veinte y seis",
            "renglon": 2,
        },
        "alumnos": [
            {"nombre": "Teodoro Quintana", "cita": "del alumno Sr. Teodoro Quintana", "renglon": 3},
            {"nombre": "Anselmo Berrocal", "cita": "del alumno Anselmo Berrocal", "renglon": 3},
        ],
        "examen": {"clase": "primer preparatorio", "materia_o_titulo": None, "cita": "el primer examen preparatorio", "renglon": 3},
        "personas": [{"nombre": "Rodrigo Ballestas", "rol": "presidente", "cita": "El Presidente, Rodrigo Ballestas", "renglon": 4}],
    },
}  # fmt: skip


class TestElLectorDeLaHoja:
    def test_lee_la_respuesta_entera(self):
        hoja = leer_la_respuesta("```json\n" + json.dumps(RESPUESTA) + "\n```")
        assert hoja is not None
        assert len(hoja.renglones) == 4 and hoja.renglones[3].region == "firmas"
        assert [d.valor for d in hoja.de("alumno")] == [
            "Teodoro Quintana",
            "Anselmo Berrocal",
        ]
        assert hoja.de("fecha")[0].extra["anio"] == 1926
        assert hoja.de("persona")[0].extra["rol"] == "presidente"
        assert hoja.alternativas("lector-de-la-hoja") == [
            ("lector-de-la-hoja", "Quintana", ("Quintano", "Quintanar"))
        ]

    def test_un_json_cortado_no_se_aprovecha(self):
        texto = json.dumps(RESPUESTA)
        assert leer_la_respuesta(texto[: len(texto) // 2]) is None
        assert leer_la_respuesta("") is None
        assert leer_la_respuesta('{"tipo": "x"}') is None

    def test_lo_que_no_esta_en_el_papel_se_descarta(self):
        hoja = validar_hoja(leer_la_respuesta(json.dumps(RESPUESTA)))
        alumnos = [d.valor for d in hoja.de("alumno")]
        # El segundo alumno no está en la hoja: su cita no aparece en ningún renglón.
        assert alumnos == ["Teodoro Quintana"]
        assert any("Anselmo Berrocal" in razon for razon in hoja.descartados)
        assert hoja.de("folio")[0].valor == "12"

    def test_el_valor_tiene_que_estar_en_su_cita(self):
        respuesta = json.loads(json.dumps(RESPUESTA))
        respuesta["campos"]["alumnos"] = [
            {
                "nombre": "Teodoro Quintero",
                "cita": "del alumno Sr. Teodoro Quintana",
                "renglon": 3,
            }
        ]
        hoja = validar_hoja(leer_la_respuesta(json.dumps(respuesta)))
        assert hoja.de("alumno") == ()

    def test_las_instrucciones_y_el_contexto(self):
        assert "NUNCA el presidente" in INSTRUCCIONES_DEL_LECTOR_DE_LA_HOJA
        assert "NUNCA lo inventes" in INSTRUCCIONES_DEL_LECTOR_DE_LA_HOJA
        # Sin años de referencia: «de 1880 a 2000» hacía leer 1888 donde dice 1958 (medido el 2026-12-02).
        assert not re.search(r"1[89]\d\d", INSTRUCCIONES_DEL_LECTOR_DE_LA_HOJA)
        assert "CIFRA POR CIFRA" in INSTRUCCIONES_DEL_LECTOR_DE_LA_HOJA
        contexto = contexto_del_libro(
            tipo="exámenes preparatorios",
            anios=(1913, 1928),
            nombres=["Teodoro Quintana"],
        )
        assert "1913 a 1928" in contexto and "SOLO si lo ves" in contexto


# -- el buscador de parámetros, sin importar el tipo de documento -------------------------------------------


def _buscar(texto: str, otro: str | None = None):
    from resolutions.domain.buscador_de_parametros import buscar_parametros

    return {(str(h.parametro), h.valor): h for h in buscar_parametros(indexar([_ocr(texto), _vision(otro or texto)]))}


class TestElBuscadorDeParametros:
    def test_el_nombre_tras_su_rotulo(self):
        hallados = _buscar("se practicó el examen del alumno Teodoro Quintana Berrío ante el jurado")
        assert ("nombre", "Teodoro Quintana Berrío") in hallados

    def test_el_nombre_para_en_la_coma_y_en_el_cargo(self):
        hallados = _buscar("Nómbrase al Dr. Anselmo Berrocal, Catedrático Externo, y al Señor Rufino Pájaro Practicante")
        assert ("nombre", "Anselmo Berrocal") in hallados
        assert ("nombre", "Rufino Pájaro") in hallados

    def test_el_rotulo_mal_leido_se_encuentra_igual(self):
        assert ("nombre", "Teodoro Quintana") in _buscar("el examen del alunno Teodoro Quintana fue aprobado")

    def test_las_cifras_la_fecha_en_letras_y_el_numero(self):
        hallados = _buscar(
            "Resolución Número 12\nDada en Cartagena a los veinte días del mes de marzo de mil novecientos veinte y seis\n"
            "portador de la cédula No 45 466 499 de Cartagena"
        )
        assert ("numero", "12") in hallados
        assert ("cedula", "45466499") in hallados
        assert ("fecha", "20-03-1926") in hallados

    def test_lo_que_los_lectores_leen_distinto_baja_y_trae_su_alternativa(self):
        igual = _buscar("del alumno Teodoro Quintana")[("nombre", "Teodoro Quintana")]
        hallados = _buscar("del alumno Teodoro Quintana", "del alumno Teodoro Quintano")
        distinto = next(h for (parametro, _), h in hallados.items() if parametro == "nombre")
        assert distinto.probabilidad < igual.probabilidad
        assert distinto.alternativas and {distinto.valor, distinto.alternativas[0][0]} == {
            "Teodoro Quintana",
            "Teodoro Quintano",
        }
        assert set(igual.familias) == {FAMILIA_OCR, FAMILIA_VISION}


# -- las fechas: el papel y el orden del libro -------------------------------------------------------------


class TestLaFechaDelPapel:
    def test_la_letra_y_la_cifra_que_coinciden(self):
        from resolutions.domain.fecha_del_papel import fechas_del_papel

        (fecha,) = fechas_del_papel(
            "Dada en Cartagena, a los veinte y un (21) días del mes de julio de mil no-\nvecientos cuarenta (1940)."
        )
        assert fecha.fecha == date(1940, 7, 21) and fecha.coherente is True
        assert "veinte y un (21)" in fecha.cita

    def test_la_letra_y_la_cifra_que_no_coinciden_dan_dos_candidatas(self):
        from resolutions.domain.fecha_del_papel import fechas_del_papel

        (fecha,) = fechas_del_papel("a los veinte (21) días del mes de febrero de mil novecientos cuarenta (1940)")
        assert fecha.coherente is False
        assert set(fecha.candidatas) == {date(1940, 2, 20), date(1940, 2, 21)}

    def test_las_formas_de_siempre(self):
        from resolutions.domain.fecha_del_papel import fechas_del_papel

        assert [f.fecha for f in fechas_del_papel("Dado en Cartagena, a 6 de diciembre de 1958.")] == [date(1958, 12, 6)]
        assert [f.fecha for f in fechas_del_papel("a 1º de abril de 1940")] == [date(1940, 4, 1)]
        assert [f.fecha for f in fechas_del_papel("los treinta (30) días del mes de Mayo del año de 1.940")] == [date(1940, 5, 30)]
        assert fechas_del_papel("Dado en Cartagena, a 6 de diciembre de 1958.")[0].coherente is None


class TestElOrdenDelLibro:
    LEIDAS = [
        date(1955, 12, 6), date(1939, 12, 7), date(1940, 1, 31), date(1940, 5, 5), date(1940, 5, 12),
        date(1940, 3, 30), date(1940, 4, 1),
    ]  # fmt: skip

    def test_el_mes_mal_leido_en_varias_seguidas_se_delata_y_se_propone_el_parecido(self):
        from resolutions.domain.orden_de_las_fechas import juzgar_el_orden

        juicios = juzgar_el_orden(self.LEIDAS)
        assert [j.en_orden for j in juicios] == [False, True, True, False, False, True, True]
        # «mayo» por «marzo»: el orden del libro propone el mes parecido que cabe.
        assert [j.propuesta for j in juicios[3:5]] == [date(1940, 3, 5), date(1940, 3, 12)]
        # El año mal leído rompe el orden y no tiene un mes que lo arregle.
        assert juicios[0].propuesta is None

    def test_con_pocas_fechas_no_se_juzga(self):
        from resolutions.domain.orden_de_las_fechas import juzgar_el_orden

        assert all(j.en_orden for j in juzgar_el_orden([date(1940, 5, 5), None, date(1940, 3, 1)]) if j)

    def test_los_meses_que_se_escriben_parecido(self):
        from resolutions.domain.orden_de_las_fechas import meses_parecidos

        assert 5 in meses_parecidos(3) and 3 in meses_parecidos(5) and 7 in meses_parecidos(6)


class TestLaCertezaDeLaFecha:
    def _lecturas(self, ocr: str, vision: str):
        return {1: (_ocr(ocr), _vision(vision))}

    def test_lo_que_el_papel_contradice_no_se_confirma(self):
        from resolutions.application.certeza import certeza_del_acta

        texto = "Dada a los veinte (21) días del mes de febrero de mil novecientos cuarenta (1940)"
        decision = certeza_del_acta(
            nombre=None, fecha=date(1940, 2, 21), numero=None, examen=None, paginas=[1], indices={},
            lecturas=self._lecturas(texto, texto),
        )["fecha"]  # fmt: skip
        assert decision.estado is not Estado.CONFIRMADO
        assert {valor for valor, _ in decision.alternativas} | {decision.valor} >= {date(1940, 2, 20), date(1940, 2, 21)}

    def test_la_propuesta_del_orden_va_como_alternativa_y_nunca_como_valor(self):
        from resolutions.application.certeza import certeza_del_acta
        from resolutions.domain.orden_de_las_fechas import Juicio

        texto = "Dada en Cartagena a los doce días del mes de Mayo de mil novecientos cuarenta (1940)"
        decision = certeza_del_acta(
            nombre=None, fecha=date(1940, 5, 12), numero=None, examen=None, paginas=[1], indices={},
            lecturas=self._lecturas(texto, texto), orden=Juicio(en_orden=False, propuesta=date(1940, 3, 12)),
        )["fecha"]  # fmt: skip
        assert decision.valor == date(1940, 5, 12) and decision.estado is not Estado.CONFIRMADO
        assert (date(1940, 3, 12), 0.0) in decision.alternativas
        assert "orden del libro propone 12-03-1940" in decision.motivo

    def test_si_un_lector_leyo_el_mes_que_pide_el_orden_esa_lectura_gana(self):
        from resolutions.application.certeza import certeza_del_acta
        from resolutions.domain.orden_de_las_fechas import Juicio

        decision = certeza_del_acta(
            nombre=None, fecha=date(1940, 5, 12), numero=None, examen=None, paginas=[1], indices={},
            lecturas=self._lecturas(
                "a los doce días del mes de Mayo de mil novecientos cuarenta (1940)",
                "a los doce días del mes de Marzo de mil novecientos cuarenta (1940)",
            ),
            orden=Juicio(en_orden=False, propuesta=date(1940, 3, 12)),
        )["fecha"]  # fmt: skip
        assert decision.valor == date(1940, 3, 12)
        assert "Marzo" in decision.cita
