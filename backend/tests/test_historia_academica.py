"""Las historias académicas: un expediente por estudiante y su fila en el FUID.

Lo pidió el operador el 2026-10-29 para «14. ENFERMERIA 3277-3283 P». Los textos
son los de la capa de texto real de las muestras (``Desktop\\pruebas_enfermeria``),
recortados: el manuscrito sale como sale, y la regla tiene que vivir con eso.
"""

from __future__ import annotations

import pytest

from resolutions.adapters.fuid_historias import fila_del_fuid
from resolutions.domain.historia_academica import (
    CERTIFICADO,
    FICHA,
    FICHA_CON_SEXO,
    HISTORIA_ACADEMICA,
    SIN_ESTUDIANTE,
    Ficha,
    abre_expediente,
    anios,
    anios_de_la_ficha,
    es_de_notas,
    es_ficha,
    expedientes,
    leer_ficha,
    plantilla_de_apertura,
    ventana_de_anios,
)

#: La ficha de los 90, con el nombre escrito a mano que el escáner no leyó (1993, pág. 1).
FICHA_1993 = (
    "1993 Diciembre 10/^\"^ ‘ 'A m. í UNIVERSIDAD DE CARTAGENA ENFERMERIA m V Cí^LOi. ej’TQ oLo "
    "Nombre del estudiante ^ | voirg a Tel.: 622^29 ^5 s Dirección Actual • 'Boscjue. "
    "Lugar de Nacimiento: ^ £ y¿7 7^ Estado Civil: Fecha de Nacimiento Nombre de los Padres 5 "
    "Dirección; Ciudad: Bachiller del colegio:^ / a,'. g > Cédula No. jk c/p» Fecha de Grado. rj£a "
    "Libreta Militar: Código. S-^'Ho loo 2S DBSFRVACIONES: PRUEBAS DEL ICFES Física A. Mat."
)
#: La misma ficha con el nombre a máquina y el código (1996, pág. 1).
FICHA_1996 = (
    "A ¿I -t UNIVERSIDAD DE CARTAliENA laI jf ENFERMERIA V V AGUAS GAREUIDO CLARENA LUCIA. V "
    "Nombre del estudiante T,|,: Dirección Actual . L f Lugar de Nacimiento: jy (S> ys^é> "
    "Estado Civil; Fecha de Nacimiento Nornbre de los Padres Dirección: Ciudad; Bachiller del "
    "colegio; Cédula No. Fecha de Grado. # 549310044 Libreta Militar; Código. OBSERVACIONES: "
    "PRUEBAS DEL ICFES Ptje. A. Mat. Electiva RECOR ACADEMICO PROMEDIO ARITMETICO"
)
#: La de alrededor del 2000: «ESTUDIANTE · SEXO · TELÉFONO» (retirados 2003, pág. 1).
TEXTO_FICHA_CON_SEXO = (
    "^c.krcxoíos ILFá JlDn3. UNIVERSIDAD DE CARTAGENA FACULTAD DE ENFERMERÍA wm ■» 7\"r "
    "t-lon cc^c, /Oq. rrt i iCs ESTUDIANTE V i SEXO mQ fQ teléfono ♦ —3 1 DIRECaÓN FECHA DE "
    "NACIMIENTO LUGAR 1 'VJ 'f' CÉOUU No. ESTADO CIVIL LIB. MILITAR"
)
#: La de 2003 en adelante (retirados 2003, pág. 11).
FICHA_2003 = (
    "i )¿/<5’/íyrc<e4o . 1PaJ2^ ^ UNIVERSIDAD DE CARTAGENA Facultad de Enfermería Ficha Historia "
    "Académica de Estudiante Q.0nc)<2. Apellidos; Nombres; Sexo; Femenino () Masculino ( ) Fecha "
    "de Nacimiento; Día Mes; Q ¿__Año; Edad;"
)
#: Sus hojas de notas: no abren nada.
NOTAS_1993 = (
    "1 ASIGNATURAS U L AS ASIGNATURAS U L A S -C SEM; I AÑO; 90 P.A.l n SEM: 3,^ fyP A/' A A B C "
    "Total u AÑO: B C Total u I y Humanidades I Química v/ 54 6 60 eo 36 72 18 50 140 AÑO: 93"
)
NOTAS_2003 = (
    "* ESTMPIANTE: Uonccíd^ HoCaíñ PROMEDIO GENERAL S MDICAOORES P E C R REPRE CURSA Ó HABILITA "
    "O M HASUTA 2a .^«Z la. VEZ HABIUTA M E D ? REQUISITOS F p p p p ASIGNATURA"
)


@pytest.mark.parametrize("ficha", [FICHA_1993, FICHA_1996, TEXTO_FICHA_CON_SEXO, FICHA_2003])
def test_cada_formato_de_ficha_abre_el_expediente(ficha):
    assert abre_expediente(ficha)


@pytest.mark.parametrize("notas", [NOTAS_1993, NOTAS_2003, ""])
def test_las_hojas_de_notas_no_abren_nada(notas):
    """La hoja de notas de 2003 dice «ESTUDIANTE:», pero sin el sexo ni el teléfono."""
    assert not abre_expediente(notas)


def test_de_la_ficha_se_lee_el_nombre_y_el_codigo():
    ficha = leer_ficha(FICHA_1996)
    assert ficha.nombre == "AGUAS GAREUIDO CLARENA LUCIA"
    assert ficha.codigo == "549310044"
    assert ficha.clave == "COD:549310044"


def test_lo_escrito_a_mano_no_se_inventa():
    ficha = leer_ficha(FICHA_1993)
    assert (ficha.nombre, ficha.cedula, ficha.codigo) == (None, None, None)
    assert ficha.clave is None


def test_la_cedula_con_puntos_sale_sin_ellos():
    ficha = leer_ficha("NOMBRE DEL ESTUDIANTE PEREZ GOMEZ ANA MARIA Cédula No. 45.755.189 Código. 5420011003")
    assert (ficha.nombre, ficha.cedula, ficha.codigo) == ("PEREZ GOMEZ ANA MARIA", "45755189", "5420011003")


def test_los_anios_de_las_notas_son_las_fechas_extremas():
    assert anios([NOTAS_1993]) == (1990, 1993)
    assert anios(["AÑO 1.993", "AÑO: 94", "1995-1996"]) == (1993, 1996)
    assert anios([NOTAS_2003]) == (None, None)


def test_un_anio_suelto_mal_leido_no_alarga_el_expediente():
    """El «AÑO 02» que era 92: se queda el grupo de años mejor apoyado."""
    assert anios(["AÑO: 90", "AÑO: 91", "AÑO: 92", "AÑO: 02"]) == (1990, 1992)


def test_con_la_ventana_del_pdf_el_siglo_es_el_que_toca():
    """El «AÑO 45» de un libro de los 40 es 1945, no 2045."""
    assert anios(["AÑO: 45", "AÑO: 46"], ventana=(1938, 1952)) == (1945, 1946)
    assert anios(["1923", "AÑO: 74", "AÑO: 75"], ventana=(1966, 1979)) == (1974, 1975)


def test_de_la_ficha_solo_cuentan_el_ingreso_y_el_grado():
    """IPA 2004: la capa dice «AÑO INGRESO 2-000»; la fecha de nacimiento no cuenta."""
    texto = "FECHA DE NACIMIENTO 12/05/1981 ANO INGRESO 2-000 PERIODO FECHA DE GRADUACION 24-VII-2004"
    assert anios_de_la_ficha(texto) == (2000, 2004)
    assert anios([], de_la_ficha=(2000, 2004)) == (2000, 2004)


def test_con_un_solo_anio_de_la_ficha_el_otro_extremo_queda_sin_fecha():
    """Sin notas con años, el ingreso es el primer año y el grado el último; no se repiten."""
    assert anios([], de_la_ficha=(2000, None)) == (2000, None)
    assert anios([], de_la_ficha=(None, 2004)) == (None, 2004)


def test_el_anio_del_plan_de_estudios_no_es_del_estudiante():
    flujograma = "FLUJOGRAMA PLAN DE ESTUDIOS FACULTAD DE ENFERMERIA UNIVERSIDAD DE CARTAGENA 1.998"
    assert anios([flujograma]) == (None, None)


def test_un_numero_de_nueve_cifras_junto_a_la_cedula_es_el_codigo():
    ficha = leer_ficha("NOMBRE DEL ESTUDIANTE Cédula No. 549310006 Libreta Militar")
    assert (ficha.cedula, ficha.codigo) == (None, "549310006")
    assert leer_ficha("Cédula No. 1.047.382.991").cedula == "1047382991"


def test_sin_anios_en_las_notas_la_ventana_la_da_el_nombre_del_pdf():
    assert ventana_de_anios([], nombre="UPD3859721-1HISTORIAS ACADEMICAS 1974-1977.pdf") == (1966, 1979)
    assert ventana_de_anios([], nombre="HISTORIAS SIN FECHA.pdf") is None


# -- las páginas de los PDF de 2002 en adelante (capa de texto real, IPA 2004) --

#: Su ficha: «ESTUDIANTE · SEXO · TELÉFONO…», con el nombre escrito a mano.
FICHA_2004 = (
    "% ¡J m UNIVERSIDAD DE CARTAOENA FACULTAD DE ENFERMERÍA VCq^I^ £ütcoc ] fCE3 teléfono o o ^ "
    "ESTUDIANTE SEXO M DlRECaÓN OCiCy^QS V-l. - L S - FECHA DE NACIMIENTO C^O^lo ¡Qt\\ LUGAR "
    "C(¿jí2nc, SD\\Wg> CÉDULA No. •S^'^ ACODENTE: NOMBRE '3CiUg>\\T^ ESTADO CIVIL LIB. MILITAR "
    "BACHILLER DEL COLEGIO JX3TÓU CkXC-^óu^^Lr^^ - P CÓDIGO ^4aO0D2.OO5G AÑO INGRESO 2-000"
)
#: Su certificado de matrícula, que va DETRÁS de sus notas (pág. 12).
CERTIFICADO_2004 = (
    "% í '-3 -- «!• UNIVERSIDAD DE CARTAGENA , / OFICINA DE ADMISIONES Y CONTABILIDAD ACADEMICA "
    "CERTIFICADO DE MATRICULA ACADEMICA . V,-' 1 SEM^ST. NOMBRE DEL ESTUDIANTE CODIGO ANO "
    "AÑO FECHA EXPEDICION PERIODO CODIGO CARRERA AÑO OIA MES INTENS, HORARIA OBSERVACIONES"
)
#: Un certificado cuya capa perdió el título (pág. 8): pasaba por una ficha.
CUERPO_DEL_CERTIFICADO = (
    "5 UNIVERSIDAD D£ CARTAÓENA '.lüfifi- “1 SEMEST. ANO NOMBRE DEL ESTUDIANTE J - - , CODIGO + V' "
    "FECHA EXPEDICION AÑO PERIODO CODIGO CARRERA -i'' AÑO h -• DIA MES INTENS. HORARIA OBSERVACIONES"
)
#: El recibo de pago de la matrícula (pág. 45): dice «Nombre del estudiante» y no abre nada.
RECIBO_2004 = (
    "UNIVERSIDAD DE CARTAGENA VICERECTORIA ADMINISTRATIVA DIVISION FINANCIERA RECIBO N° A 0011346 "
    "COMPROBANTE DE PAGO DERECHO DE MATRICULA PROGRAMA: ENFERMERIA FECHA EXPEDICION CODIGO "
    "ESTUDIANTE NOMBRE DEL ESTUDIANTE CORBACHO BUELUAS FARIÑA DEL C VALOR A PAGAR"
)
NOTAS_2004 = (
    "ESTUDIANTE: C)aíl63-ki OoS-Iyd ¿íiofic- PROlUEDíO GENERAL tNDICAOORES s p R E C REPITE CURSA "
    "REQUISITOS ASIGNATURA BIOLOGÍA 411 3.3 BIOQUÍMICA 412"
)
#: La ficha de «EGRESADOS 1996», pág. 29: «Nombre del estu'diante», con un
#: apóstrofo en medio. Con sólo esa leyenda no abría y juntaba a dos estudiantes.
FICHA_CON_APOSTROFO = (
    "UNIVERSIDAD DE CARTAGENA % V ENFERMERIA /“X Nombre del estu'diante GAIARCIO MORENO NEPKT.RYDA.- "
    "Dirección Actual . Daniel Lennaitre Cl.71 # 17-45 Tel.: 666903 Lugar de Nacimiento: Fecha de "
    "Nacimiento Estado Civil: Nombre de los Padres « Dirección; Bachiller del colegio; Ciudad; Cédula "
    "No. 4/^ de: Fecha de Grado. 7} Código. 549310019 Libreta Militar; OBSERVACIONES: PRUEBAS DEL ICFES "
    "RECOR ACADEMICO PROMEDIO ARITMETICO DE CALIFICACIONES"
)


def test_la_ficha_se_reconoce_por_sus_rotulos_aunque_se_rompa_el_suyo():
    assert plantilla_de_apertura(FICHA_CON_APOSTROFO) == FICHA
    assert leer_ficha(FICHA_CON_APOSTROFO).codigo == "549310019"
    assert plantilla_de_apertura(FICHA_2004) in (FICHA, FICHA_CON_SEXO)


def test_el_certificado_tambien_sin_su_titulo_y_el_recibo_no_abre():
    assert plantilla_de_apertura(CERTIFICADO_2004) == CERTIFICADO
    assert plantilla_de_apertura(CUERPO_DEL_CERTIFICADO) == CERTIFICADO
    assert plantilla_de_apertura(RECIBO_2004) is None
    assert es_de_notas(NOTAS_2004)
    assert not es_ficha(CERTIFICADO) and es_ficha(FICHA)


def test_la_hoja_de_notas_que_dice_promedio_no_se_toma_por_notas_si_es_ficha():
    """«PROMEDIO» lo trae también la ficha: no marca hoja de notas."""
    assert not es_de_notas(FICHA_CON_APOSTROFO)


def test_el_certificado_va_con_el_estudiante_de_antes():
    """Pág. 12 de IPA 2004: el certificado es de la estudiante de la ficha de la pág. 9."""
    paginas = [FICHA_2004, NOTAS_2004, NOTAS_2004, CERTIFICADO_2004, FICHA_2004, NOTAS_2004, RECIBO_2004]
    resultado = expedientes(paginas)
    assert [e.paginas for e in resultado] == [[1, 2, 3, 4], [5, 6, 7]]
    assert [e.pagina_de_la_ficha for e in resultado] == [1, 5]


def test_un_certificado_al_principio_abre_y_sin_ficha_no_se_le_paga_a_la_ia():
    resultado = expedientes([CERTIFICADO_2004, NOTAS_2004, FICHA_2004, NOTAS_2004])
    assert [e.paginas for e in resultado] == [[1, 2], [3, 4]]
    assert resultado[0].es_de_un_estudiante and resultado[0].pagina_de_la_ficha is None


def test_un_certificado_de_otro_codigo_es_otro_estudiante():
    """«BALSEIRO HERAZO XIARA», un certificado suelto tras el de otra estudiante."""
    resultado = expedientes(
        [FICHA_2004, NOTAS_2004, CERTIFICADO_2004],
        fichas={1: Ficha(codigo="5420020056"), 3: Ficha(codigo="5420020099")},
    )
    assert [e.paginas for e in resultado] == [[1, 2], [3]]


def test_el_certificado_trae_a_maquina_lo_que_la_ficha_no_deja_leer():
    resultado = expedientes(
        [FICHA_2004, NOTAS_2004, CERTIFICADO_2004],
        fichas={3: Ficha(nombre="BALLESTAS CASTRO NORLEY ELIANA", codigo="5420020056")},
    )
    assert resultado[0].ficha.nombre == "BALLESTAS CASTRO NORLEY ELIANA"
    assert resultado[0].ficha.codigo == "5420020056"


def test_cada_ficha_con_sus_hojas_es_un_estudiante():
    resultado = expedientes([FICHA_2004, NOTAS_2004, FICHA_CON_APOSTROFO, NOTAS_1993])
    assert [e.paginas for e in resultado] == [[1, 2], [3, 4]]


def test_una_ficha_sin_hojas_detras_va_con_la_siguiente_y_se_anota():
    """IPA 2004, págs. 39 y 40: un formulario en blanco delante de la ficha de verdad."""
    resultado = expedientes([FICHA_2004, NOTAS_2004, FICHA_2004, FICHA_CON_APOSTROFO, NOTAS_1993])
    assert [e.paginas for e in resultado] == [[1, 2], [3, 4, 5]]
    assert resultado[1].pagina_de_la_ficha == 4
    assert resultado[1].ficha.codigo == "549310019"
    assert resultado[1].dudas == ["la página 3 es una ficha sin hojas detrás, unida a la ficha siguiente"]


def test_la_ficha_vieja_y_la_nueva_del_mismo_codigo_son_un_expediente():
    """«VEGA CABALLERO MARIA EUGENIA», código 549710039: págs. 94 y 97 de «2002-2»."""
    resultado = expedientes(
        [FICHA_2004, NOTAS_2004, NOTAS_2004, FICHA_2003, NOTAS_2003],
        fichas={1: Ficha(codigo="549710039"), 4: Ficha(codigo="549710039")},
    )
    assert [e.paginas for e in resultado] == [[1, 2, 3, 4, 5]]


def test_un_nombre_leido_gratis_tiene_que_ser_un_nombre():
    conocidas = {"BALLESTAS", "CASTRO", "NORLEY", "ELIANA", "PEDRO", "HEREDIA"}
    assert leer_ficha("NOMBRE DEL ESTUDIANTE BALLESTAS CASTRO NORLEY ELIANA", conocidas).nombre == (
        "BALLESTAS CASTRO NORLEY ELIANA"
    )
    # El rótulo roto y la dirección no son nombres.
    assert leer_ficha("EGISTRO DEL TUDIANTE NOMBRE DEL ESTUDIANTE", conocidas).nombre is None
    assert leer_ficha("NOMBRE DEL ESTUDIANTE AV PEDRO DE HEREDIA ESCALLON", conocidas).nombre is None


def test_un_expediente_por_ficha_con_sus_hojas_detras():
    paginas = [FICHA_1996, NOTAS_1993, FICHA_2003, NOTAS_2003, NOTAS_2003]
    resultado = expedientes(paginas)
    assert [e.paginas for e in resultado] == [[1, 2], [3, 4, 5]]
    assert all(e.es_de_un_estudiante for e in resultado)


def test_lo_de_antes_de_la_primera_ficha_no_es_de_nadie():
    resultado = expedientes([NOTAS_2003, FICHA_1996, NOTAS_1993])
    assert [e.paginas for e in resultado] == [[1], [2, 3]]
    assert [e.es_de_un_estudiante for e in resultado] == [False, True]


def test_dos_paginas_seguidas_del_mismo_estudiante_son_un_expediente():
    """La ficha y, detrás, su certificado de matrícula: el mismo código, el mismo expediente."""
    certificado = "CERTIFICADO DE MATRICULA ACADEMICA AGUAS GARRIDO CLARENA Código 549310044"
    resultado = expedientes([FICHA_1996, certificado, NOTAS_1993])
    assert [e.paginas for e in resultado] == [[1, 2, 3]]


def test_dos_fichas_sin_leer_no_se_unen():
    """Sin nada con que reconocer al estudiante, cada ficha es un expediente."""
    resultado = expedientes([FICHA_1993, NOTAS_1993, FICHA_1993, NOTAS_1993])
    assert [e.paginas for e in resultado] == [[1, 2], [3, 4]]


def test_la_ficha_leida_con_la_ia_manda_sobre_la_del_texto():
    resultado = expedientes([FICHA_1993, NOTAS_1993], fichas={1: Ficha(nombre="ANA PEREZ", cedula="123")})
    assert resultado[0].ficha.nombre == "ANA PEREZ"


def _fila(**cambios):
    datos = {
        "tipo": HISTORIA_ACADEMICA,
        "nombre": "AGUAS GARRIDO CLARENA LUCIA",
        "cedula": "45755189",
        "codigo": "549310044",
        "anio_inicial": 1993,
        "anio_final": 1996,
        "folios": 2,
        "carpeta": "14. ENFERMERIA 3277-3283 P\\CAJA 00C003282",
        "archivo": "UPD3859753-1HISTORIAS ACDEMICAS EGRASADOS 1996.pdf",
        "pagina_inicial": 1,
        "observaciones": "",
    }
    return {**datos, **cambios}


def test_la_fila_del_fuid_de_un_estudiante():
    """El operador, 2026-11-06: «en el FUID esté el nombre solamente, luego la
    cédula o tarjeta o libreta militar, y el código»."""
    fila = fila_del_fuid(_fila())
    assert fila.asunto == "AGUAS GARRIDO CLARENA LUCIA"
    assert (fila.consecutivo_inicial, fila.consecutivo_final) == ("45755189", "549310044")
    assert (fila.fecha_inicial, fila.fecha_final) == ("01/01/1993", "31/12/1996")
    assert (fila.caja, fila.carpeta) == ("00C003282", "UPD3859753")
    assert (fila.folios, fila.folios_siar) == (2, 2)


def test_lo_que_no_se_leyo_queda_na():
    fila = fila_del_fuid(_fila(nombre=None, cedula=None, codigo=None, anio_inicial=None, anio_final=None, folios=None))
    assert fila.asunto == "N/A"
    assert (fila.consecutivo_inicial, fila.consecutivo_final) == ("N/A", "N/A")
    assert (fila.fecha_inicial, fila.fecha_final, fila.folios) == ("N/A", "N/A", "N/A")


def test_las_paginas_sin_estudiante_llevan_su_fila():
    """Una fila por PDF (el operador, 2026-12-10): lo de antes de la primera ficha sale en su PDF y con su fila."""
    from resolutions.adapters.fuid_de_la_entrega import (
        fila_del_fuid as fila_de_la_entrega,
    )
    from resolutions.adapters.fuid_de_la_entrega import (
        filas_del_fuid as filas_de_la_entrega,
    )

    sin_ficha = fila_de_la_entrega(_fila(tipo=SIN_ESTUDIANTE, asunto="SIN FICHA DE ESTUDIANTE - PAGINAS 1-1"))
    assert sin_ficha.asunto == "SIN FICHA DE ESTUDIANTE - PAGINAS 1-1"
    assert (sin_ficha.consecutivo_inicial, sin_ficha.consecutivo_final) == ("", "")
    filas = filas_de_la_entrega([_fila(tipo=SIN_ESTUDIANTE), _fila(), _fila(nombre="OTRA PERSONA")])
    assert [f.orden for f in filas] == [1, 2, 3]


# -- la caja 00C003277, leída por el OCR de pago (2026-10-30) ------------------------
#
# Textos recortados de lo que devolvió el OCR de pago sobre las fichas reales:
# el nombre estaba y el bot lo perdía por una coma, un guion o un punto; la
# cédula salía de la tarjeta de identidad; y los años de la ficha no se leían.


@pytest.mark.parametrize(
    ("texto", "nombre"),
    [
        ("Nombre del estudiante. Judith Castillo, Solorzano. Dirección actual San Pedro", "JUDITH CASTILLO SOLORZANO"),
        ("Nombre del estudiante: Bertel Barboza-Luey Dirección actual Cllc Del Porvenir", "BERTEL BARBOZA LUEY"),
        ("Nombre del estudiante. Celmira. Flórez de Cuesta Dirección actual", "CELMIRA FLOREZ DE CUESTA"),
    ],
)
def test_la_puntuacion_del_ocr_no_borra_el_nombre(texto, nombre):
    assert leer_ficha(texto).nombre == nombre


def test_la_tarjeta_de_identidad_no_es_la_cedula():
    con_las_dos = leer_ficha(
        "Nombre del estudiante: Grima del Carmen Guenas Suárez. Cédula o tarjeta No. 650609-03314 "
        "Libreta Militar No. C.C 45.474.260 c/pena Nombre del acudiente (s)"
    )
    assert (con_las_dos.cedula, con_las_dos.tarjeta) == ("45474260", "650609-03314")

    solo_tarjeta = leer_ficha("Cédula o tarjeta No. 621122-01497 de Cartagena Libreta Militar No.")
    assert (solo_tarjeta.cedula, solo_tarjeta.tarjeta) == (None, "621122-01497")

    # La cédula de siempre sigue leyéndose.
    assert leer_ficha("Cédula o tarjeta No. 33.116.012 de España y libreta Militar No.").cedula == "33116012"


@pytest.mark.parametrize(
    ("texto", "extremos"),
    [
        (
            "Observaciones ALVAREZ LONDOÑO OLGA 1965-1968 PRUEBAS DE ADMISION | Grado en | | Fecha Marzo 31 "
            "de 1970 | | Promedio oral de Calificaciones",
            (1965, 1970),
        ),
        ("Observaciones | 8303 03 1.983-86 | Grado en | | Fecha Dic 18/87 | | Promedio oral", (1983, 1987)),
        ("Observaciones Barrio Rivera Pelida 1978 - 1981 | Grado en Nov. 25 83 | | Fecha | | Promedio oral", (1978, 1983)),
    ],
)
def test_los_anios_que_anota_la_ficha_vieja(texto, extremos):
    assert anios_de_la_ficha(texto) == extremos


def test_la_ia_solo_nombra_con_palabras_del_papel():
    from resolutions.domain.historia_academica import nombre_de_la_ia

    texto = "Nombre del estudiante.\n\nREGISTRO DEL ESTUDIANTE\n\nBarrios Rivera Nelida\n\nDirección actual"
    assert nombre_de_la_ia("BARRIOS RIVERA NÉLIDA", texto) == "BARRIOS RIVERA NELIDA"
    assert nombre_de_la_ia("BARRERA RIVERA MELIDA", texto) is None
    assert nombre_de_la_ia("NINGUNO", texto) is None


def test_ningun_pdf_se_llama_sin_nombre():
    from resolutions.api.worker.historias import _nombre_del_pdf

    # Sin nombre, sus páginas en el lugar del nombre y la especialidad detrás:
    # el formato del operador (2026-11-28), como las calificaciones.
    assert _nombre_del_pdf(2, Ficha(), paginas=(3, 4), especialidad="ENFERMERIA") == "02_PAGINAS 3-4 - ENFERMERIA.pdf"
    assert "SIN-NOMBRE" not in _nombre_del_pdf(7, Ficha(cedula="33116012"), paginas=(13, 14))


def test_la_ficha_que_dice_los_dos_extremos_manda_sobre_el_grupo_de_las_notas():
    from resolutions.api.worker.historias import _con_los_extremos_de_la_ficha

    assert _con_los_extremos_de_la_ficha((1961, 1961), (1961, 1974)) == (1961, 1974)
    assert _con_los_extremos_de_la_ficha((1983, 1986), (1983, None)) == (1983, 1986)


def test_un_trabajo_cancelado_dice_la_habilidad_que_se_pidio():
    from types import SimpleNamespace

    from resolutions.api.indices import habilidad_del_proceso

    cancelado = SimpleNamespace(report=None, tipo="historia-academica", task="both")
    assert habilidad_del_proceso(cancelado) == "Historias académicas"


def test_la_cedula_con_la_sigla_a_mano_y_la_tarjeta_sin_guion():
    """UPD3859718: «CC 9'132.107» (Acuña Meza, pág. 1) y «61120803173» (Cabarcas Pardo, pág. 17)."""
    assert leer_ficha("Cédula o tarjeta No. Ce 9'132.107 Magangué Libreta Militar No.").cedula == "9132107"
    con_tarjeta = leer_ficha("Código. 800642 9/V Cédula o tarjeta No. 61120803173 C/gena Libreta Militar No.")
    assert (con_tarjeta.cedula, con_tarjeta.tarjeta, con_tarjeta.codigo) == (None, "611208-03173", "800642")


def test_sin_cedula_la_fila_lleva_la_tarjeta_y_el_asunto_es_solo_el_nombre():
    fila = fila_del_fuid(_fila(cedula=None, tarjeta="650409-01935"))
    assert fila.consecutivo_inicial == "65040901935"
    assert fila.asunto == "AGUAS GARRIDO CLARENA LUCIA"


def test_sin_cedula_ni_tarjeta_la_fila_lleva_la_libreta_militar():
    """El operador, 2026-11-06: «cédula, o TI, o libreta militar»."""
    fila = fila_del_fuid(_fila(cedula=None, tarjeta=None, libreta="7341226"))
    assert fila.consecutivo_inicial == "7341226"
    # La cédula manda sobre la libreta.
    assert fila_del_fuid(_fila(libreta="7341226")).consecutivo_inicial == "45755189"


def test_la_libreta_militar_se_lee_de_su_casilla():
    ficha = leer_ficha("Nombre del estudiante PEREZ GOMEZ LUIS Cédula No. Libreta Militar No. 7.341.226 Código.")
    assert (ficha.cedula, ficha.tarjeta, ficha.libreta) == (None, None, "7341226")
    assert ficha.identificacion == ("libreta militar", "7341226")
    # Con cédula, la libreta no la reemplaza; y la cédula escrita en su casilla no es una libreta.
    con_cedula = leer_ficha("Cédula No. 45.755.189 Libreta Militar No. 45755189")
    assert con_cedula.identificacion == ("cédula", "45755189") and con_cedula.libreta is None


def test_la_tarjeta_mal_leida_se_corrige_con_la_fecha_de_nacimiento():
    """Cabarcas Pardo (UPD3859718, pág. 17): el OCR leyó «61720803173» y la ficha dice que nació el «Dic 8 1.961»."""
    texto = "Fecha de nacimiento Dic 8 1.961 Estado civil Soltera Cédula o tarjeta No. 61720803173 C/jean Libreta Militar No."
    assert leer_ficha(texto).tarjeta == "611208-03173"
    # Sin fecha que la confirme, la tarjeta queda como se leyó.
    assert leer_ficha("Cédula o tarjeta No. 61720803173 Libreta Militar No.").tarjeta == "617208-03173"


#: Lo que leyó la IA (Mistral OCR) en las fichas de UPD3859725 (2026-11-17).
_ACOSTA_TRONCOSO = (
    "|  Nombre del estudiante. JERESA. ACOSTA TRONCOSO  |\n|  Lugar de nacimiento SANTA MARTHA  |\n"
    "|  Fecha de nacimiento 20 - Mayo / 57.  |\n|  Estado civil Soltera  |\n"
    "Cédula o tarjeta No. 57 052 0 074 71 Libreta Oscar Santa Martha.\nNombre del acudiente (s)"
)
_CASTILLO_GARCIA = (
    "Nombre del estudiante. MARIA LOURDES CASTILLO GARCIA.\nLugar de nacimiento Soplaviento (Pol)\n"
    "Fecha de nacimiento Feb 11/56.\nEstado civil Soltera\nCédula o tarjeta No. 570 21102670\n"
    "Nombre del acudiente (s)"
)


def test_la_tarjeta_a_mano_leida_en_grupos_sueltos():
    """UPD3859725, págs. 3 y 23 (2026-11-17): el FUID las llevó N/A.

    La IA devuelve la tarjeta escrita a mano en grupos sueltos -- «57 052 0 074
    71», «570 21102670» -- y sólo se reconocía junta o con guion.
    """
    assert (leer_ficha(_ACOSTA_TRONCOSO).cedula, leer_ficha(_ACOSTA_TRONCOSO).tarjeta) == (None, "570520-07471")
    # Nacida el «Feb 11/56» y la tarjeta dice 570211: va como está escrita,
    # una fecha bien formada no es una mala lectura.
    assert (leer_ficha(_CASTILLO_GARCIA).cedula, leer_ficha(_CASTILLO_GARCIA).tarjeta) == (None, "570211-02670")
    # Con el lugar de expedición detrás, y su comienzo no es una cédula de siete cifras.
    ficha = leer_ficha("Fecha de nacimiento Feb 11/56\nCédula o tarjeta No. 5702110 2670 de Soplaviento (Bol)\nNombre del acudiente")
    assert (ficha.cedula, ficha.tarjeta) == (None, "570211-02670")
    tabla = "| Cédula o tarjeta No. | 57 05 20 07471 | Libreta Militar No. | de Santa Marta |\n| Nombre del acudiente (s) |"
    assert leer_ficha(tabla).tarjeta == "570520-07471"


def test_la_tarjeta_a_mano_con_guiones():
    """UPD3859725, págs. 39, 45 y 49 (2026-11-17), como las leyó la IA y como dice el papel."""
    assert leer_ficha("Cédula o tarjeta No. 5-8-01-11-00277 Libro de Mimio Fundacion (Hag).").tarjeta == "580111-00277"
    assert leer_ficha("Cédula o tarjeta No. 5-61223-00272 Sistema Militar No.").tarjeta == "561223-00272"
    # La fecha de nacimiento mal leída («25-1/30/58», 1930) no tumba una tarjeta
    # separada como tal, con la fecha aparte.
    granger = (
        "| FECHA DE NACIMIENTO | 25-1/30/58. | | ESTADO CIVIL | SOLTERA. |\n"
        "| Cédula o tarjeta No. | 58-0325-03770 Lic. M. 45.438.461 0/geria |\n| Nombre del acudiente (s) |"
    )
    assert leer_ficha(granger).tarjeta == "580325-03770"


def test_la_tarjeta_escrita_fuera_de_su_renglon():
    """Blanco Lozano (UPD3859725, pág. 13, 2026-11-17): «560314-02935» dos renglones por encima del de la cédula."""
    ficha = (
        "FECHA DE NACIMIENTO 14 MARZO/56 | ESTADO CIVIL SOLTERO | BACHILLER DEL COLEGIO NUESTRA S.A. DEL CARMEN "
        "(DPT) DEL | TEJEDOR 560314-02935 EMPRESA DE BACHILLER REGISTRADO FECHA 1/26. | | BAJO EL FOLIO DEL LIBRO "
        "| | CEDULA O TARJETA NO. LIBRETA MILITAR NO. | | NOMBRE DEL ACUDIENTE (S) | | DIRECCION: TEL."
    )
    assert leer_ficha(ficha).tarjeta == "560314-02935"
    # Sin la fecha de nacimiento que la confirme, o con otra, no: puede ser de otra persona.
    assert leer_ficha(ficha.replace("14 MARZO/56", "")).tarjeta is None
    assert leer_ficha(ficha.replace("14 MARZO/56", "2 JULIO/49")).tarjeta is None
    # Ni la del acudiente.
    acudiente = ficha.replace("TEJEDOR 560314-02935", "TEJEDOR") + " 560314-02935"
    assert leer_ficha(acudiente).tarjeta is None


def test_la_cedula_con_su_sigla_manda_sobre_la_tarjeta():
    """La ficha trae las dos -- la tarjeta y, después, la cédula con su «C.C» --: la cédula manda (2026-11-17)."""
    # «C.C = 26.925.528», con el signo entre la sigla y el número (pág. 15).
    buelvas = "Cédula o tarjeta No. 258.470 de Ref. Miter No. C.C. = 26.925.528\nNombre del acudiente (s)"
    assert leer_ficha(buelvas).cedula == "26925528"
    # «C.I.C», la C.C que la IA leyó con una I en medio (págs. 67 y 81).
    orozco = "Fecha de nacimiento 10-Mayo/58. Cédula o tarjeta No. 58 0510-00410 de C/gnn. C.I.C 45.443.342 C/gnn. Nombre del acudiente (s)"
    ficha = leer_ficha(orozco)
    assert (ficha.cedula, ficha.tarjeta, ficha.identificacion) == ("45443342", "580510-00410", ("cédula", "45443342"))
    roncaldo = "Cédula o tarjeta No. (55030601458) Librería al final de la (Mag) .CIC 45.442.621\nNombre del acudiente (s)"
    assert leer_ficha(roncaldo).identificacion == ("cédula", "45442621")


def test_unos_grupos_sueltos_que_no_son_tarjeta():
    nacida = "Fecha de nacimiento 20 - Mayo / 57. "
    # Contra la fecha de nacimiento en más de un dígito, y sin la fecha aparte: no es la suya.
    assert leer_ficha(nacida + "Cédula o tarjeta No. 64 03 230 1234 Libreta Militar No.").tarjeta is None
    # Ni sin el rótulo de la cédula.
    assert leer_ficha(nacida + "Teléfono 57 052 0 074 71").tarjeta is None
    # La cédula escrita con espacios de miles sigue siendo cédula.
    assert leer_ficha("Cédula o tarjeta No. 45 466 499 Libreta Militar No.").cedula == "45466499"


def test_la_fecha_de_nacimiento_es_la_que_sigue_al_dia():
    """El año es el número que sigue al día: «Feb 11/56 … 5702110 2670» daba 1970 (2026-11-17)."""
    from resolutions.domain.historia_academica import _nacimiento

    assert _nacimiento("FECHA DE NACIMIENTO FEB 11/56 CEDULA O TARJETA NO. 5702110 2670") == "560211"
    assert _nacimiento("FECHA DE NACIMIENTO MAYO 20 DE 1957 TEL 64321") == "570520"
    assert _nacimiento("FECHA DE NACIMIENTO 20-05-57") == "570520"
    assert _nacimiento("FECHA DE NACIMIENTO DIC 8 1961") == "611208"


def test_la_ia_pone_la_tarjeta_en_la_cedula():
    """El rótulo dice «Cédula o tarjeta No.» y la IA dio la tarjeta como cédula: con once cifras se descartaba."""
    from resolutions.domain.historia_academica import LEIDO, leer_la_verificacion

    verificacion = leer_la_verificacion('{"cedula": "57052007471", "tarjeta": ""}', _ACOSTA_TRONCOSO)
    assert verificacion.numeros == {"tarjeta": "57052007471"}
    assert verificacion.estados["tarjeta"] == LEIDO
    # Una cédula de verdad se queda en su clave.
    con_cedula = "Cédula o tarjeta No. 45.466.499 de C/gena Libreta Militar No."
    assert leer_la_verificacion('{"cedula": "45466499", "tarjeta": ""}', con_cedula).numeros == {"cedula": "45466499"}
    # Y si la IA ya dio la tarjeta, la cédula de once cifras no la pisa.
    otra = leer_la_verificacion('{"cedula": "57052007471", "tarjeta": "57052007471"}', _ACOSTA_TRONCOSO)
    assert otra.numeros == {"tarjeta": "57052007471"}


def test_el_lugar_de_expedicion_leido_como_cifras_no_vuelve_tarjeta_a_la_cedula():
    """Tovar Orozco (UPD3859727, pág. 89, 2026-11-09): en el papel «45.466.499 de C/gena», de Cartagena.

    La «de C» cursiva se leyó «000»: once cifras, que pasaban por la tarjeta de
    identidad «454664-99000», y el FUID llevó 45466499000. La cédula es 45466499.
    """
    nacida = "Fecha de nacimiento Marzo 23 - 1964 Estado civil Soltera "
    for renglon in (
        "Cédula o tarjeta No. 45.466.499 000 Libreta Militar No.",
        "Cédula o tarjeta No. 45 466.499 000 Libreta Militar No.",
        "| Cédula o tarjeta No. 45.466.499 000 | Libreta Militar No. |",
        # Como la leyó la IA en su renglón ampliado: ésta ya salía bien.
        "Cédula o tarjeta No. 45 466.499 de 6/que Libreta Militar No.",
        # La ficha de 2003, por su «N°».
        "Documento de Identificación: C. C. ( ) T.I. ( ) Pasaporte ( ) N° 45.466.499 000 ",
    ):
        for texto in (renglon, nacida + renglon):
            ficha = leer_ficha(texto)
            assert (ficha.cedula, ficha.tarjeta) == ("45466499", None), texto
    # Nuñez Jezama (UPD3859745, pág. 38): «73.788.799 C/gena», leída «737887-99000».
    assert leer_ficha("CÉDULA No. 73.788.799 000 LIB. MILITAR").cedula == "73788799"
    # Sin el espacio no se sabe dónde acaba la cédula: no se inventa ni se trunca.
    # Pero con puntos de miles, o contra la fecha de nacimiento, tampoco es tarjeta.
    for dudoso in ("45.466.499.000", "45466499000"):
        ficha = leer_ficha(nacida + f"Cédula o tarjeta No. {dudoso} Libreta Militar No.")
        assert (ficha.cedula, ficha.tarjeta) == (None, None), dudoso
    assert leer_ficha("Cédula o tarjeta No. 45.466.499.000 Libreta Militar No.").tarjeta is None
    # Diez cifras con puntos hasta el final no se truncan (revisión, 2026-11-09).
    assert leer_ficha("Cédula o tarjeta No. 7.047.382.991 Libreta Militar No.").cedula is None
    # La tarjeta de verdad sigue siéndolo: con o sin guion, aunque la fecha de
    # nacimiento se lea mal (el teléfono tomado por el año), y con puntos si
    # empieza por una fecha.
    assert leer_ficha(nacida + "Cédula o tarjeta No. 64032301234 C/gena Libreta Militar No.").tarjeta == "640323-01234"
    assert leer_ficha("Cédula o tarjeta No. 640323-01234 de C/gena Libreta Militar No.").tarjeta == "640323-01234"
    telefono = "FECHA DE NACIMIENTO 9 Junio 1965\nTELEFONO 64321\nCédula o tarjeta No. 65060903314\nNOMBRE DEL ACUDIENTE"
    assert leer_ficha(telefono).tarjeta == "650609-03314"
    assert leer_ficha("Cédula o tarjeta No. 65.060.903 314 Libreta Militar No.").cedula is None
    # Y la cédula de diez cifras, con sus puntos, sigue siendo cédula.
    assert leer_ficha("Cédula o tarjeta No. 1.047.382.991 de C/gena Libreta Militar No.").cedula == "1047382991"


def test_la_cedula_del_acudiente_no_es_la_del_estudiante():
    texto = "Cédula o tarjeta No. Libreta Militar No. Nombre del acudiente (s) Luis Pérez C.C. 3.456.789 Dirección"
    assert leer_ficha(texto).cedula is None


def test_lo_que_los_revisores_encontraron_en_el_papel():
    """UPD3859718, revisado página por página (2026-10-30)."""
    # Pág. 13: el «#» es de la cédula, no un código.
    barreto = leer_ficha("Cédula o tarjeta No. CC # 78106659 de Ayapel Libreta Militar No. 78.106.659")
    assert (barreto.cedula, barreto.codigo) == ("78106659", None)
    # Pág. 37: la tarjeta rotulada, aunque sea corta.
    assert leer_ficha("Cédula o tarjeta No. TI 66263 en trámite Libreta Militar No.").tarjeta == "66263"
    # Pág. 144: la cédula al pie de la hoja de notas.
    assert leer_ficha("SARYS Auxiliadora Salon Salcedo CC 45444285 C/gena").cedula == "45444285"


def test_el_codigo_sin_rotulo_empieza_por_el_anio_de_ingreso():
    from resolutions.domain.historia_academica import codigo_sin_rotulo

    assert codigo_sin_rotulo("840222\n\nUNIVERSIDAD DE CARTAGENA ENFERMERIA", 1984) == "840222"
    assert codigo_sin_rotulo("ENFERMERIA C-800656. REGISTRO DEL ESTUDIANTE", 1980) == "800656"
    # La tarjeta empieza por la fecha de nacimiento, no por el ingreso.
    assert codigo_sin_rotulo("Cédula o tarjeta No. 650609-03314 Observaciones 830303", 1983) == "830303"
    assert codigo_sin_rotulo("Tel: 22309 Cédula o tarjeta No. 621122-01497", 1981) is None
    assert codigo_sin_rotulo("840222", None) is None


def test_el_pdf_se_llama_orden_nombre_y_especialidad():
    """El formato que dictó el operador el 2026-11-28 para toda la Universidad: «NN_NOMBRE - ESPECIALIDAD».

    Antes, «04_BARRIOS-RIVERA-HELIDA-45427277.pdf» (2026-10-30). El nombre, tal
    cual lo escribe la ficha; la cédula, la tarjeta o la libreta van en su
    columna del FUID, no en el nombre.
    """
    from resolutions.api.worker.historias import _nombre_del_pdf

    assert (
        _nombre_del_pdf(4, Ficha(nombre="BARRIOS RIVERA HELIDA", cedula="45427277"), especialidad="ENFERMERIA")
        == "04_BARRIOS RIVERA HELIDA - ENFERMERIA.pdf"
    )
    # En el orden del papel: no se reordena.
    assert _nombre_del_pdf(8, Ficha(nombre="GLORIA BERDUGO FIGUEROA"), especialidad="MEDICINA") == (
        "08_GLORIA BERDUGO FIGUEROA - MEDICINA.pdf"
    )
    # Sin programa que lo diga, el tipo documental.
    assert _nombre_del_pdf(9, Ficha(nombre="CABARCAS PARDO CONCEPCION", tarjeta="611208-03173")) == (
        "09_CABARCAS PARDO CONCEPCION - HISTORIA ACADEMICA.pdf"
    )
    # Recortado por el nombre: la especialidad queda entera.
    largo = _nombre_del_pdf(1, Ficha(nombre="A" * 120, cedula="1047382991"), especialidad="ENFERMERIA")
    assert largo.endswith(" - ENFERMERIA.pdf") and len(largo) <= 100 + len(".pdf")


def test_la_cedula_de_la_ficha_de_los_90_sólo_con_su_rotulo():
    """Pájaro Martínez y Guerra Arocha (2026-10-30): el «4» leído «A», y el número bajo el renglón.

    Desde el 2026-11-03 sólo es cédula lo que trae su rótulo justo a la
    izquierda (el operador: «que al lado izquierdo del primer número diga
    cédula, TI o CC»). El de Guerra va renglones más abajo, sin rótulo: no se
    toma, y la fila dice que falta para revisarla en el papel.
    """
    pajaro = leer_ficha("Fecha de Grado. Dic 4 de 1986 Cédula No. A5.467.824 de: C/gena. Código. 549010014 Libreta Militar:")
    assert (pajaro.cedula, pajaro.codigo) == ("45467824", "549010014")
    guerra = leer_ficha("Cédula No. | de: Fundación | x 57.446.637 de Fundación | Código. 549010026 | Libreta Militar:")
    assert (guerra.cedula, guerra.codigo) == (None, "549010026")


def test_la_ficha_de_alrededor_del_2000_con_la_tarjeta_sobre_el_renglon():
    """Matos Agudelo (2026-10-30): «ESTUDIANTE … SEXO» y «T.I. 81090409336» escrita encima de «CÉDULA No.»."""
    ficha = leer_ficha(
        "FACULTAD DE ENFERMERÍA ESTUDIANTE Matos Agudelo Johana Margarita SEXO M F X TELÉFONO 6634729 "
        "FECHA DE NACIMIENTO Sept. 4/81 LUGAR C/gena T.I. 81090409336 ESTADO CIVIL Soltera CÉDULA No. "
        "LIB. MILITAR ACUDIENTE: NOMBRE Eduardo CÓDIGO 549910006 AÑO INGRESO 1999"
    )
    assert (ficha.nombre, ficha.tarjeta, ficha.codigo) == ("MATOS AGUDELO JOHANA MARGARITA", "810904-09336", "549910006")


class TestElAgenteRevisaLasHistorias:
    """2026-11-05: el agente revisor y la comprobación del disco, también en las historias."""

    def test_cada_costura_y_cada_pdf_escrito(self, tmp_path):
        import fitz

        from resolutions.api.worker.historias import historias_academicas_job

        origen = tmp_path / "historias.pdf"
        with fitz.open() as doc:
            for texto in (FICHA_1996, NOTAS_1993, FICHA_2003, NOTAS_2003):
                doc.new_page().insert_textbox(fitz.Rect(30, 30, 560, 800), texto, fontsize=9)
            doc.save(origen)
        payload = {
            "job_id": "t",
            "source": str(origen),
            "filename": "historias.pdf",
            "task": "both",
            "settings": {"ocr_language": "spa", "output_dir": str(tmp_path / "salida")},
        }

        informe = historias_academicas_job(payload)

        assert len(informe["outputs"]) == 2
        revision = informe["revision_de_cortes"]
        assert revision["perfil"]["clave"] == "historias"
        assert revision["costuras"] == 3
        comprobacion = informe["comprobacion_de_la_entrega"]
        assert comprobacion["comprobada"] and comprobacion["problemas"] == [], comprobacion
        assert comprobacion["hojas"] == 4
        # Y los datos de cada estudiante (2026-11-06), con su perfil.
        datos = informe["integridad_de_los_datos"]
        assert datos["documentos"] == 2
        assert set(datos["por_campo"]) == {"nombre", "identificacion", "codigo", "fechas"}
        assert revision["perfil"]["datos"] == ["nombre", "identificacion", "codigo", "fechas"]
        # El asunto del FUID es sólo el nombre.
        assert all(" - " not in (fila.get("nombre") or "") for fila in informe["inventario_actas"])


#: El pie de la hoja de notas de CAMPO TORREGROZA (UPD3859718, pág. 24), leído por la IA.
_NOTAS_DE_CAMPO = (
    "|  Admin general | 3 |  | 0 | 37 |  | X | 4.06 |\n|   |  |  | X: 3.8 |\n\n"
    "Observaciones:\n\nX General de la Carrera: 3.57\n\nCampo Torregroza Silvia.\n\n1.982-85."
)


def test_el_nombre_al_pie_de_las_notas():
    """La hoja de notas repite el nombre a mano al pie: otra lectura que vota (2026-11-17)."""
    from resolutions.domain.historia_academica import nombre_al_pie_de_las_notas

    conocidas = {"CAMPO", "SILVIA", "TORREGROZA"}
    assert nombre_al_pie_de_las_notas(_NOTAS_DE_CAMPO, conocidas) == "CAMPO TORREGROZA SILVIA"
    # La de 1968 sólo trae el promedio bajo «Observaciones».
    assert nombre_al_pie_de_las_notas("Observaciones:\n\nX gl = 3.67", conocidas) is None
    assert nombre_al_pie_de_las_notas("REGISTRO ACADEMICO 1982", conocidas) is None


def test_el_codigo_con_su_rotulo_mal_leido():
    """«Observaciones: códico = 820414» (CAMPO TORREGROZA, pág. 23): el FUID lo llevó N/A."""
    from resolutions.domain.historia_academica import junto_a_su_rotulo

    texto = "|  Dirección: la mume Tel.  |\n|  Observaciones: códico = 820414  |"
    assert leer_ficha(texto).codigo == "820414"
    assert junto_a_su_rotulo("820414", texto, "codigo")


def test_un_grado_antes_de_las_notas_es_una_mala_lectura():
    """La IA leyó «Dic 18/81» en el recuadro del grado de CAMPO TORREGROZA, que dice 18/87: salía de 1981."""
    notas = ["1.982 MATERIAS II Sem 2 P. ocd 1.983 III Sem 1984 VI Sem 1.986 VII Sem 1987 1.982-85"]
    assert anios(notas, de_la_ficha=(None, 1981)) == (1982, 1987)
    # Un grado que cuadra con las notas sí cuenta.
    assert anios(notas, de_la_ficha=(None, 1988)) == (1982, 1988)
    # Y un ingreso después de la última nota tampoco.
    assert anios(notas, de_la_ficha=(1990, None)) == (1982, 1987)


def test_la_ia_mira_el_renglon_de_cada_estudiante_de_enfermeria():
    """El operador (2026-11-17): «que esté la IA para saber aproximar el nombre y acertar con el nombre comparando».

    Cada estudiante de la ficha de Enfermería, también el confirmado, se le
    muestra a la IA con su renglón y sus lecturas; lo que contesta vale si es
    una aproximación de lo leído, y lo que no se confirma va a revisión.
    """
    from types import SimpleNamespace

    from resolutions.api.worker.historias import _corregir_los_nombres
    from resolutions.domain.historia_academica import FRANJA_DEL_NOMBRE, Expediente

    respuestas = {
        "CAMPO": "CAMPO TORREGROZA ETILVIA LEONOR",
        "CORTEZ": "CORTES RIVERA ESPERANZA",
        # Otra persona: no es una lectura de lo que dice el papel.
        "LOPEZ": "PEREZ GOMEZ ANA",
    }
    pedidos = []

    class Juez:
        def resumir(self, texto, imagen=None):
            pedidos.append(imagen)
            return next(respuesta for clave, respuesta in respuestas.items() if clave in texto)

    taller = SimpleNamespace(
        control=SimpleNamespace(check=lambda: None),
        juez_del_nombre=lambda: Juez(),
        corrector_de_nombres=lambda: None,
    )
    unidades = [
        Expediente(paginas=[1, 2], ficha=Ficha(nombre="CAMPO TERNEGROZA ETDRIA LEONOR"), pagina_de_la_ficha=1),
        Expediente(paginas=[3, 4], ficha=Ficha(nombre="CORTEZ RIVERA ESPERANZA"), pagina_de_la_ficha=3),
        Expediente(paginas=[5, 6], ficha=Ficha(nombre="LOPEZ GOMEZ ANA"), pagina_de_la_ficha=5),
    ]
    lecturas = {
        1: ["CAMPO TERNEGROZA ETDRIA LEONOR", "CAMPO TORREGROZA SILVIA", "SAMPO TORREGROZA ETDIVIA LEONOR"],
        3: ["CORTEZ RIVERA ESPERANZA", "ESPERANZA CORTEZ RIVERA"],
        5: ["LOPEZ GOMEZ ANA", "LOPES GOMEZ ANA"],
    }
    renglones = {clave: [(FRANJA_DEL_NOMBRE, clave)] for clave in lecturas}
    notas: dict[int, str] = {}
    _corregir_los_nombres(
        {}, taller, None, object(), unidades, lecturas, renglones, {}, set(), "UPD3859718.pdf", notas,
        releer=lambda franja, paginas: {}, a_revision=True, mirar=lambda unidad: b"renglon",
    )
    assert [unidad.ficha.nombre for unidad in unidades] == [
        "CAMPO TORREGROZA ETILVIA LEONOR", "CORTES RIVERA ESPERANZA", "LOPEZ GOMEZ ANA",
    ]
    # Los tres, con su imagen: también CORTEZ, que dos lecturas confirmaban.
    assert pedidos == [b"renglon"] * 3
    assert notas[1] == "nombre corregido; se leyó «CAMPO TERNEGROZA ETDRIA LEONOR»"
    # Lo que la IA no pudo aproximar se queda como se leyó, a revisión con sus lecturas.
    assert any("LOPES GOMEZ ANA" in duda for duda in unidades[2].dudas)
    assert not unidades[0].dudas and not unidades[1].dudas
