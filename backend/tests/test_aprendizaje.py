"""El agente que aprende, en el dominio: las verdades, sus campos, sus confusiones y sus ejemplos (2026-11-28).

El operador: «implementar un agente que se entrene solo y vaya aprendiendo,
para tener un margen de errores pequeño». Aprende de lo que una persona miró
en el papel: cada campo se normaliza igual en todas partes, las confusiones de
cada mano salen de alinear lo leído con lo bueno, los ejemplos se eligen de la
misma mano y lo del operador manda sobre el consenso.
"""

from __future__ import annotations

from resolutions.domain.aprendizaje import (
    CEDULA,
    CONSENSO,
    FECHA,
    FOLIO,
    NOMBRE,
    NUMERO,
    OPERADOR_CONFIRMO,
    OPERADOR_CORRIGIO,
    RE,
    Verdad,
    alinear,
    con_el_dato_cambiado,
    confusiones,
    confusiones_de,
    ejemplos_para,
    libro_de,
    normalizar,
    validar,
    vigentes,
)
from resolutions.domain.text_distance import damerau_levenshtein


def _verdad(valor="PEREZ GOMEZ ANA", *, campo=NOMBRE, fuente=OPERADOR_CORRIGIO, libro="UPD1111111", habilidad="actas-de-grado", pagina=1, fila="1", fecha="2026-11-28T10:00:00", leido=None):
    return Verdad(
        campo=campo, valor=valor, fuente=fuente, leido=leido, habilidad=habilidad, libro=libro,
        pagina=pagina, fila=fila, fecha=fecha,
    )


# -- normalizar y validar ------------------------------------------------------------


def test_cada_campo_se_normaliza_con_las_reglas_de_siempre():
    assert normalizar(NOMBRE, "  Peña  Ruíz, José ") == "PEÑA RUIZ JOSE"
    assert normalizar(CEDULA, "49.731.465") == "49731465"
    assert normalizar(FECHA, "3-3-2005") == "03/03/2005"
    assert normalizar(FECHA, "2005-03-03") == "03/03/2005"
    assert normalizar(FOLIO, "140 - 141") == "140-141"
    assert normalizar(NUMERO, " acta  01/05 ") == "ACTA 01/05"
    assert normalizar(RE, "re 2310-2024-02908.99") == "RE231020240290899"
    assert normalizar(CEDULA, None) == ""


def test_lo_que_escribe_el_operador_se_valida_por_campo():
    assert validar(NOMBRE, "perez gomez ana") == "PEREZ GOMEZ ANA"
    assert validar(NOMBRE, "Ana") is None
    assert validar(CEDULA, "49.731.465") == "49731465"
    assert validar(CEDULA, "49731465 de Cartagena") is None and validar(CEDULA, "12") is None
    assert validar(FECHA, "3/3/2005") == "03/03/2005"
    assert validar(FECHA, "31/02/2005") is None and validar(FECHA, "marzo de 2005") is None
    assert validar(FOLIO, "140") == "140" and validar(FOLIO, "140-141") == "140-141"
    assert validar(FOLIO, "141-140") is None and validar(FOLIO, "0") is None and validar(FOLIO, "ciento") is None
    assert validar(NUMERO, "01/05") == "01/05" and validar(NUMERO, "BIS") is None
    assert validar(RE, "RE 2310202402908") == "RE2310202402908" and validar(RE, "RE231020240290") is None


def test_el_libro_es_la_upd_o_la_ruta():
    assert libro_de("CAJA 1\\UPD 3859802-ACTAS DE GRADO.pdf") == "UPD3859802"
    assert libro_de("CAJA 1/LIBRO SUELTO.pdf") == "CAJA 1/LIBRO SUELTO.pdf"
    assert libro_de("") is None


# -- las confusiones -----------------------------------------------------------------


def test_alinear_letra_con_letra():
    assert alinear("49731", "47731") == [("4", "4"), ("9", "7"), ("7", "7"), ("3", "3"), ("1", "1")]
    # Lo que falta y lo que sobra, con su hueco.
    assert ("", "R") in alinear("TOREGROZA", "TORREGROZA")
    assert ("X", "") in alinear("PEREXZ", "PEREZ")
    # Tantos cambios como su distancia (sin transposiciones, la de Levenshtein).
    pares = alinear("ESPIULLA", "ESPRIELLA")
    assert sum(1 for a, b in pares if a != b) >= damerau_levenshtein("ESPIULLA", "ESPRIELLA")


def test_la_matriz_dice_que_se_leyo_por_que():
    matriz = confusiones([("49931465", "49731465"), ("1975", "1977"), ("19", "19"), ("CARMEN SOFIA", "RAUL")], CEDULA)
    # Un 7 leído 9, dos veces; lo igual no enseña y lo que es otro dato no cuenta.
    assert matriz == {"9": {"7": 1}, "5": {"7": 1}}
    assert confusiones([("CARMFN SOFIA", "Carmen Sofía"), ("XXXXXXXX", "CARMEN")], NOMBRE) == {"F": {"E": 1}}


def test_las_confusiones_salen_de_las_verdades_vigentes():
    verdades = [
        _verdad("49731465", campo=CEDULA, leido="49931465"),
        _verdad("49731465", campo=CEDULA, leido="49931465", fila="2"),
        _verdad("PEREZ GOMEZ ANA", leido="PEREZ GOMEZ ANN"),
    ]
    assert confusiones_de(verdades, CEDULA) == {"9": {"7": 2}}


# -- cuál vale y cuáles enseñan --------------------------------------------------------


def test_la_ultima_del_operador_manda_y_el_consenso_no_la_pisa():
    primera = _verdad("PEREZ GOMEZ ANA", fecha="2026-11-28T10:00:00")
    segunda = _verdad("PERES GOMEZ ANA", fecha="2026-11-28T11:00:00")
    consenso = _verdad("PEREZ GOMES ANA", fuente=CONSENSO, fecha="2026-11-28T12:00:00")
    otra_fila = _verdad("RUIZ DIAZ PEDRO", fila="2")
    assert vigentes([primera, segunda, consenso, otra_fila]) == [segunda, otra_fila]
    # Sin nada del operador, el último consenso.
    otro = _verdad("PEREZ GOMEZ ANA", fuente=CONSENSO, fecha="2026-11-28T13:00:00")
    assert vigentes([consenso, otro]) == [otro]
    # Una verdad sin hoja ni fila no habla de ningún sitio: vale siempre.
    suelta = _verdad("LOPEZ ARIAS EVA", pagina=None, fila=None)
    assert vigentes([suelta, suelta]) == [suelta, suelta]


def test_los_ejemplos_salen_de_la_misma_mano_y_luego_de_la_habilidad():
    del_libro_consenso = _verdad("A", fuente=CONSENSO, fila="1", fecha="2026-11-28T09:00:00")
    del_libro_viejo = _verdad("B", fila="2", fecha="2026-11-27T09:00:00")
    del_libro_nuevo = _verdad("C", fila="3", fecha="2026-11-28T09:00:00", fuente=OPERADOR_CONFIRMO)
    de_la_habilidad = _verdad("D", libro="UPD2222222", fila="1")
    de_otra = _verdad("E", libro="UPD3333333", habilidad="historias", fila="1")
    de_otro_campo = _verdad("49731465", campo=CEDULA, fila="4")
    verdades = [del_libro_consenso, del_libro_viejo, del_libro_nuevo, de_la_habilidad, de_otra, de_otro_campo]
    ejemplos = ejemplos_para(NOMBRE, "UPD1111111", "actas-de-grado", verdades, k=10)
    # Mismo libro: el que corrigió el operador, el que confirmó, el consenso; luego la habilidad.
    assert [v.valor for v in ejemplos] == ["B", "C", "A", "D"]
    assert [v.valor for v in ejemplos_para(NOMBRE, "UPD1111111", "actas-de-grado", verdades, k=2)] == ["B", "C"]
    assert ejemplos_para(NOMBRE, "UPD9999999", None, verdades) == []
    assert ejemplos_para(NOMBRE, "UPD1111111", None, verdades, k=0) == []


def test_la_verdad_va_y_vuelve_de_un_diccionario():
    verdad = Verdad(campo=FECHA, valor="03/03/2005", fuente=OPERADOR_CORRIGIO, leido="08/03/2005", lecturas={"mistral-ocr": "8 de marzo"}, pagina=3)
    assert Verdad.de_dict(verdad.como_dict()) == verdad
    assert verdad.peso > _verdad(fuente=CONSENSO).peso and verdad.del_operador
    assert Verdad.de_dict({"campo": "edad", "valor": "3", "fuente": CONSENSO}) is None
    assert Verdad.de_dict("no") is None


# -- el dato dentro del nombre de un PDF ------------------------------------------------


def test_el_dato_se_cambia_donde_se_le_reconoce():
    pdf = "01_CAMPO-TORREGROZA-ETILVIA-LEONOR-49731465.pdf"
    assert con_el_dato_cambiado(pdf, CEDULA, "49731465", "49731466") == "01_CAMPO-TORREGROZA-ETILVIA-LEONOR-49731466.pdf"
    # Dentro de un número más largo no es la cédula.
    assert con_el_dato_cambiado("X-1497314650.pdf", CEDULA, "49731465", "1") is None
    acta = "03_ACTA DE GRADO NO. 01 - 27-11-1980.pdf"
    assert con_el_dato_cambiado(acta, FECHA, "27/11/1980", "28/11/1980") == "03_ACTA DE GRADO NO. 01 - 28-11-1980.pdf"
    assert con_el_dato_cambiado(acta, NUMERO, "01", "11") == "03_ACTA DE GRADO NO. 11 - 27-11-1980.pdf"
    # El número suelto puede ser el orden del PDF: sin su rótulo no se toca. El folio, nunca.
    assert con_el_dato_cambiado("03_ACTA 03.pdf", NUMERO, "03", "04") is None
    assert con_el_dato_cambiado(acta, FOLIO, "1", "2") is None
    assert con_el_dato_cambiado(acta, FECHA, "27/11/1980", "27/11/1980") is None
