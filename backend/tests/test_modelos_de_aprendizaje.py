"""Los cuatro modelos del aprendizaje automático local: aprenden, predicen, son deterministas y van y vuelven de JSON (2026-11-28).

Datos inventados, en milisegundos: sin E/S ni IA.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from resolutions.domain.modelo_de_costuras import (
    CORTE,
    UNION,
    ModeloDeCosturas,
    rasgos_de_la_costura,
)
from resolutions.domain.modelo_de_formato import (
    ModeloDeFormato,
    rasgos_de_la_hoja,
    titulos_comunes,
)
from resolutions.domain.modelo_de_nombres import (
    ModeloDeNombres,
    ParLeidoConfirmado,
    pares_de_palabras,
)
from resolutions.domain.modelo_de_series import Entrada, ModeloDeSeries
from resolutions.domain.modelos_base import (
    Ejemplo,
    NaiveBayes,
    RegresionLogistica,
    es_de_prueba,
    partir_por_libro,
)
from resolutions.domain.revision_de_cortes import Costura, Decision, Prueba


def _ida_y_vuelta(datos: dict) -> dict:
    return json.loads(json.dumps(datos, ensure_ascii=False, sort_keys=True))


# -- las piezas -------------------------------------------------------------------------------


class TestPartirPorLibro:
    def test_cada_libro_entero_de_un_lado_y_siempre_el_mismo(self):
        casos = [(f"UPD{n % 9}", n) for n in range(90)]
        practica, prueba = partir_por_libro(casos, lambda c: c[0])
        assert practica and prueba
        # Sin fuga: ningún libro tiene casos en los dos lados.
        assert not {c[0] for c in practica} & {c[0] for c in prueba}
        assert len(practica) + len(prueba) == 90
        # Determinista: la misma partición otra vez, y la misma regla que es_de_prueba.
        assert partir_por_libro(casos, lambda c: c[0]) == (practica, prueba)
        assert all(es_de_prueba(c[0]) for c in prueba) or len({c[0] for c in prueba}) == 1

    def test_sin_libro_va_a_la_practica_y_con_dos_libros_uno_prueba(self):
        practica, prueba = partir_por_libro([(None, 1), (None, 2)], lambda c: c[0])
        assert (len(practica), prueba) == (2, [])
        practica, prueba = partir_por_libro([("A", 1), ("B", 2)], lambda c: c[0])
        assert len(practica) == 1 and len(prueba) == 1


class TestNaiveBayesYRegresion:
    def test_naive_bayes_aprende_y_vuelve_de_json(self):
        ejemplos = [Ejemplo({"p:RESOLUCION": 2, "p:RECTOR": 1}, "res")] * 3 + [Ejemplo({"p:ACTA": 2, "p:GRADO": 1}, "acta")] * 3
        modelo = NaiveBayes.entrenar(ejemplos)
        assert max(modelo.probabilidades({"p:RECTOR": 1}).items(), key=lambda par: par[1])[0] == "res"
        otro = NaiveBayes.de_dict(_ida_y_vuelta(modelo.como_dict()))
        assert otro.probabilidades({"p:ACTA": 1}) == modelo.probabilidades({"p:ACTA": 1})

    def test_regresion_determinista_con_semilla(self):
        ejemplos = [Ejemplo({"titulo": 1.0}, "1")] * 20 + [Ejemplo({"sigue": 1.0}, "0")] * 20
        a = RegresionLogistica.entrenar(ejemplos)
        b = RegresionLogistica.entrenar(ejemplos)
        assert a.como_dict() == b.como_dict()
        assert a.probabilidad({"titulo": 1.0}) > 0.8 > 0.2 > a.probabilidad({"sigue": 1.0})
        assert RegresionLogistica.de_dict(_ida_y_vuelta(a.como_dict())).como_dict() == a.como_dict()


# -- 1. nombres y cédulas -------------------------------------------------------------------------

VOCABULARIO = {"EUGENIA": 3, "CARRASQUILLA": 2, "MELENDEZ": 2, "MEJIA": 4, "MARIA": 5, "PEREZ": 4, "GOMEZ": 4}


def _pares():
    return [
        ParLeidoConfirmado("EUQENIA", "EUGENIA", 1.0, "UPD1"),
        ParLeidoConfirmado("MEJLA", "MEJIA", 1.0, "UPD1"),
        ParLeidoConfirmado("MELENOEZ", "MELENDEZ", 1.0, "UPD1"),
        ParLeidoConfirmado("MARIA", "MARIA", 1.0, "UPD1"),
        ParLeidoConfirmado("PEREZ", "PEREZ", 1.0, "UPD1"),
        ParLeidoConfirmado("4973", "4978", 1.0, "UPD1", "cedula"),
    ]


class TestElCorrectorDeNombres:
    def test_corrige_lo_mal_leido_y_deja_lo_conocido(self):
        modelo = ModeloDeNombres.entrenar(_pares(), VOCABULARIO)
        assert modelo.corregir("EUQENIA").palabra == "EUGENIA"
        assert modelo.corregir("MELENOEZ").palabra == "MELENDEZ"
        assert modelo.corregir("MARIA").palabra == "MARIA"
        # Lo que no se parece a nada no se toca.
        assert modelo.corregir("ZZZZZZ").palabra == "ZZZZZZ"

    def test_solo_cambia_lo_que_otra_lectura_sostiene(self):
        modelo = ModeloDeNombres.entrenar(_pares(), VOCABULARIO)
        modelo.umbral = 0.5
        assert modelo.corregir_nombre("EUQENIA CARHASQUILLA", ["EUQENIA CARHASQUILLA"]) is None
        corregido = modelo.corregir_nombre("EUQENIA CARHASQUILLA", ["EUGENIA CARHASQUILA"])
        assert corregido is not None and corregido.nombre == "EUGENIA CARHASQUILLA"
        assert corregido.cambios == (("EUQENIA", "EUGENIA"),)

    def test_la_cedula_por_su_canal_y_su_largo(self):
        modelo = ModeloDeNombres.entrenar(_pares() * 5, VOCABULARIO)
        propuesta = modelo.corregir_cedula("49731463", ["49731468", "4973146812345", "ABC"])
        assert propuesta is not None and propuesta.palabra in ("49731463", "49731468")
        # Una cédula de otro largo es otra persona: nunca se propone.
        assert modelo.corregir_cedula("49731463", ["4973146812345"]).palabra == "49731463"

    def test_determinista_y_de_ida_y_vuelta(self):
        a = ModeloDeNombres.entrenar(_pares(), VOCABULARIO)
        b = ModeloDeNombres.entrenar(_pares(), VOCABULARIO)
        assert a.como_dict() == b.como_dict()
        otro = ModeloDeNombres.de_dict(_ida_y_vuelta(a.como_dict()))
        assert otro.corregir("MELENOEZ") == a.corregir("MELENOEZ")

    def test_los_pares_de_palabras_dejan_fuera_la_basura(self):
        assert pares_de_palabras("SRELLA CUADRADO MARTINEZ NO OIIB", "STELLA CUADRADO MARTINEZ") == [
            ("SRELLA", "STELLA"), ("CUADRADO", "CUADRADO"), ("MARTINEZ", "MARTINEZ")
        ]
        assert pares_de_palabras("CMMENACANAENCACACZACAS", "EUGENIA") == []


# -- 2. dónde cortar ---------------------------------------------------------------------------------


def _costura(decision=Decision.CORTE, fuertes=0):
    pruebas = tuple(Prueba("la cláusula TERCERO sigue a la SEGUNDO", fuerte=True) for _ in range(fuertes))
    return Costura(1, 2, decision, pruebas)


class TestElClasificadorDeCosturas:
    def test_los_rasgos_dicen_lo_que_ve_el_revisor(self):
        rasgos = rasgos_de_la_costura(
            _costura(fuertes=1), "PRIMERO: algo.\nSEGUNDO: otra cosa", "RESOLUCION No. 12\nEl rector", folios=(3, 4)
        )
        assert {"decision:corte", "fuertes:1", "prueba:clausula:fuerte", "derecha:resolucion", "folio:sigue"} <= set(rasgos)

    def test_aprende_y_decide_seguro_solo_con_confianza(self):
        ejemplos = [
            Ejemplo({"decision:corte": 1, "derecha:titulo": 1}, CORTE, extra={"fuera_del_margen": True})
            for _ in range(30)
        ] + [
            Ejemplo({"decision:corte": 1, "prueba:clausula:fuerte": 1}, UNION, extra={"fuera_del_margen": True})
            for _ in range(30)
        ]
        modelo = ModeloDeCosturas.entrenar(ejemplos)
        assert modelo.dictamen({"decision:corte": 1, "derecha:titulo": 1}).decision == CORTE
        assert modelo.dictamen({"decision:corte": 1, "prueba:clausula:fuerte": 1}).decision == UNION
        # Sin nada que la distinga, no está segura.
        assert not modelo.dictamen({"decision:corte": 1}).seguro
        assert ModeloDeCosturas.de_dict(_ida_y_vuelta(modelo.como_dict())).como_dict() == modelo.como_dict()
        assert ModeloDeCosturas.entrenar(ejemplos).como_dict() == modelo.como_dict()


# -- 3. el formato ------------------------------------------------------------------------------------

RESOLUCION = "RESOLUCION No. 00{n} DE 2025\nEL RECTOR DE LA UNIVERSIDAD DE CARTAGENA\nCONSIDERANDO que el consejo academico resuelve"
ACTA = "ACTA DE GRADO No. {n}\nEn Cartagena se reunieron los jurados para otorgar el titulo de odontologo al graduando"
HISTORIA = "UNIVERSIDAD DE CARTAGENA ENFERMERIA\nREGISTRO DEL ESTUDIANTE {n}\nNombre del estudiante Direccion actual Fecha de nacimiento"
RECIBO = "RECIBO DE CAJA No {n}\nCIUDAD Y FECHA\nRecibimos de la suma de pesos por concepto de matricula valor"


#: Palabras de relleno: cada hoja de verdad trae lo suyo además de su plantilla.
RELLENO = ["sesion", "lunes", "martes", "asistentes", "decano", "estudiante", "programa", "semestre", "consejo", "facultad", "medicina", "enfermeria", "odontologia", "derecho", "cartagena", "bolivar", "firma", "secretario", "presidente", "aprobado", "articulo", "paragrafo", "comunicar", "cumplir", "dado", "oficina", "archivo", "registro", "libro", "folio", "tomo"]


def _pagina(plantilla, i, libro=0):
    extra = " ".join(RELLENO[(i * 7 + libro * 3 + k * 5) % len(RELLENO)] for k in range(8))
    return plantilla.format(n=i) + "\n" + extra


def _hojas(plantilla, libro, clase, n=6):
    return [Ejemplo(rasgos_de_la_hoja(_pagina(plantilla, i, int(libro[1:]))), clase, libro=libro) for i in range(n)]


class TestElModeloDelFormato:
    def _ejemplos(self):
        salida = []
        for libro in range(4):
            salida += _hojas(RESOLUCION, f"R{libro}", "Legajo de resoluciones")
            salida += _hojas(ACTA, f"A{libro}", "Actas de grado")
            salida += _hojas(HISTORIA, f"H{libro}", "Historias académicas")
        return salida

    def test_reconoce_la_habilidad_y_marca_lo_nuevo(self):
        modelo = ModeloDeFormato.entrenar(self._ejemplos())
        assert modelo.del_pdf([_pagina(ACTA, 2)] * 3).habilidad == "Actas de grado"
        conocido = modelo.del_pdf([_pagina(RESOLUCION, i, 3) for i in range(3)])
        assert conocido.habilidad == "Legajo de resoluciones"
        nuevo = modelo.del_pdf([_pagina(RECIBO, i) for i in range(3)])
        assert nuevo.nuevo
        # Lo conocido es más típico de su clase que lo que nunca se vio.
        assert conocido.tipicidad > nuevo.tipicidad
        # Sin capa no dice nada.
        assert modelo.del_pdf(["", "  "]).habilidad is None

    def test_determinista_y_de_ida_y_vuelta(self):
        a = ModeloDeFormato.entrenar(self._ejemplos())
        b = ModeloDeFormato.entrenar(self._ejemplos())
        assert a.como_dict() == b.como_dict()
        otro = ModeloDeFormato.de_dict(_ida_y_vuelta(a.como_dict()))
        antes, despues = a.del_pdf([RECIBO.format(n=1)]), otro.del_pdf([RECIBO.format(n=1)])
        # Lo guardado va redondeado a seis decimales: lo mismo, salvo el ruido.
        assert (despues.habilidad, despues.nuevo) == (antes.habilidad, antes.nuevo)
        assert abs(despues.confianza - antes.confianza) < 1e-6

    def test_un_formato_nuevo_se_nombra_por_sus_titulos_comunes(self):
        assert titulos_comunes([RECIBO.format(n=i) for i in range(3)])[:2] == ["RECIBO DE CAJA NO", "CIUDAD Y FECHA"]


# -- 4. fechas y números ----------------------------------------------------------------------------


def _serie(dias_entre=2, n=40, desde=date(1990, 3, 1)):
    return [Entrada(i, 100 + i, desde + timedelta(days=dias_entre * i)) for i in range(n)]


class TestElModeloDeSeries:
    def test_aprende_la_holgura_de_un_libro_en_orden(self):
        modelo = ModeloDeSeries.entrenar({"UPD1": _serie(), "UPD2": _serie(desde=date(1991, 1, 1))})
        # Libros en orden estricto: la holgura que más descubre es estrecha.
        assert modelo.holgura("UPD1") < 7
        anterior, siguiente = date(1990, 3, 1), date(1990, 3, 5)
        assert modelo.fecha_fuera(date(1990, 5, 3), anterior, siguiente, "UPD1")
        assert not modelo.fecha_fuera(date(1990, 3, 3), anterior, siguiente, "UPD1")
        assert modelo.paso_de_uno > 0.9

    def test_propone_el_numero_de_la_serie(self):
        modelo = ModeloDeSeries.entrenar({"UPD1": _serie()})
        numeros = [100, 101, 102, 183, 104, 105]
        assert modelo.numeros_corregidos(numeros, "UPD1")[3] == 103
        assert modelo.numeros_corregidos([100, 101, 102, 103], "UPD1") == [None] * 4

    def test_determinista_y_de_ida_y_vuelta(self):
        series = {"UPD1": _serie(), "UPD2": _serie(dias_entre=5)}
        a, b = ModeloDeSeries.entrenar(series), ModeloDeSeries.entrenar(series)
        assert a.como_dict() == b.como_dict()
        assert ModeloDeSeries.de_dict(_ida_y_vuelta(a.como_dict())).como_dict() == a.como_dict()
