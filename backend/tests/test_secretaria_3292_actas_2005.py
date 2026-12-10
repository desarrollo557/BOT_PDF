"""Los libros de actas de grado de 2005 de la Secretaría General (caja 00C003292, 2026-11-29).

El operador: «asegúrate que el bot pueda reconocer y procesar la carpeta de
secretaría…, que procese y divida cada documento, cada acta, cada página o
páginas de resoluciones». Seis libros, 872 páginas: un acta a máquina por
graduado, y entre ellas la resolución de rectoría que autoriza cada ceremonia,
la portada de la ceremonia y el separador de cada facultad. Medido contra el
FUID del operador (749 graduados), «Solo OCR»:

* la resolución de dos hojas salía partida y llamada «CEREMONIA DE GRADO»: la
  capa pone su número delante del rótulo («0590 RESOLUCIÓN No.») o con las
  cifras separadas («0 5 5 3»), y la segunda hoja dice «PAGINA 2»;
* su segunda hoja, «Hoja 2 Res. 017 1332 … Dado en la ciudad … graduación …
  juramento», era el acta de un graduado sin nombre;
* el separador «FACULTAD DE DERECHO… • ABOGADO • …» iba pegado al graduado de
  delante, y la nota a mano «Programas:» salía «LISTA DE ALUMNOS SEMESTRE DE
  ODONTOLOGIA», que nadie escribió;
* «INGENIERA DE ALIMENTOS» se volvía INGENIERO, y «… JENNIFER PAOLA
  SOLICITUD» nombraba el PDF.

Los textos tienen la forma de la capa del escáner de esos libros; los nombres
y las cédulas son inventados.
"""

from __future__ import annotations

from datetime import date

from resolutions.adapters.fuid_actas_de_grado import fila_de_la_ceremonia
from resolutions.application.acta_consejo import nombres_conocidos
from resolutions.domain.acta_grado import (
    CEREMONIA,
    GRADUADO,
    PORTADA,
    actas_de_grado_del_pdf,
    cabeza_del_separador,
    clase_de_hoja,
    dia_de_la_ceremonia,
    encabezado_de_la_ceremonia,
    es_hoja_de_resolucion,
    nombre_a_la_perfeccion,
    nombre_de_lo_que_no_es_un_graduado,
    numero_de_la_resolucion,
    tipo_de_hoja,
    titulo_de_la_lista,
)
from resolutions.domain.acta_grado import _resumen_legible as resumen_legible
from resolutions.domain.graduado import (
    es_el_otro_genero,
    nombre_limpio,
    titulos_unificados,
)

PORTADA_DE_LA_CEREMONIA = "ACTAS DE GRADO\nCEREMONIA DE\nGRADOS\n22 DE JULIO DE 2005"
SEPARADOR = (
    "FACULTAD DE DERECHO Y CIENCIAS\nPOLITICAS\n• ABOGADO\n• ESPECIALISTA EN CIENCIAS PENALES Y\n"
    "CRIMINOLOGICAS\n• ESPECIALISTA EN CONCILIACION, ARBITRAJE Y\nRESOLUCION DE CONFLICTOS"
)
RESOLUCION_HOJA_1 = (
    "UNIVERSIDAD DE CARTAGENA “Siempre a la altura de los tiempos” Fundada en 1827 0590 RESOLUCIÓN No. "
    "EL RECTOR DE LA UNIVERSIDAD DE CARTAGENA en uso de sus facultades legales, CONSIDERANDO: Que el Decano "
    "de la Facultad ha solicitado autorización para celebrar ceremonia de grado. RESUELVE: Artículo 1° "
    "Autorizar la ceremonia de graduación para otorgar título de Ingenieros Civiles, el día 15 de abril de "
    "2005, a la 9:00 a.m. en ceremonia pública."
)
RESOLUCION_HOJA_2 = (
    "UNIVERSIDAD DE CARTAGENA 05yo PAGINA 2 RESOLUCIÓN No. Artículo 3° Autorizar la ceremonia de "
    "graduación a los siguientes estudiantes: 1. ANA LUCIA PEREZ GOMEZ 2. CARLOS ALBERTO RUIZ DIAZ "
    "Artículo 5° Advertir a los graduandos acerca de los sagrados y perennes deberes. Dada en Cartagena "
    "de Indias, a los 05 días del mes de abril de 2005."
)
SEGUNDA_HOJA_DE_DERECHO = (
    "Universidad de Cartagena Facultad de Derecho y Ciencias Políticas Fundada en 1827 177 años Hoja 2 "
    "Res. 017 1332 Articulo Segundo: Advertir a los graduandos acerca de los sagrados y perennes deberes "
    "que hoy contrae bajo la gravedad del juramento. Articulo Tercero: Enviar copia de la presente "
    "Resolución al Decanato, y su lectura en la ceremonia de graduación. Dado en la ciudad de Cartagena, "
    "a los 12 JUL 2005. Rector"
)


def acta(numero: str, nombre: str, titulo: str, cedula: str) -> str:
    return (
        "LA UNIVERSIDAD DE CARTAGENA Cartagena de Indias - Colombia "
        f"ACTA DE GRADO No. {numero} En la ciudad de Cartagena a los QUINCE días del mes de ABRIL DE 2005, "
        "se llevo a cabo la graduación COLECTIVA en ceremonia PÚBLICA por solicitud DEL DECANO DE LA "
        "FACULTAD DE CIENCIAS E INGENIERÍA a la Rectoría quien autorizó el acto mediante Resolución No. 0590 "
        "de fecha 11 DE ABRIL DE 2005 por medio de la cual, otorga de acuerdo a la Ley y los estatutos de la "
        f"Universidad, el título de: {titulo} al ESTUDIANTE {nombre} ,portador de la cédula de ciudadanía "
        f"No. {cedula} expedida en CARTAGENA, a quien se le tomó el juramento de rigor y se le hizo entrega "
        f"del diploma que lo autoriza para el ejercicio profesional como: {titulo} Según las disposiciones "
        "legales vigentes."
    )


class TestElNumeroDeLaResolucion:
    def test_delante_del_rotulo(self):
        assert numero_de_la_resolucion(RESOLUCION_HOJA_1) == "0590"
        assert numero_de_la_resolucion("UNIVERSIDAD DE CARTAGENA Cartagena - Colombia 1897 de Resolución No. EL RECTOR") == "1897"
        assert numero_de_la_resolucion("Cartagena - Colombia 1383'ie Resolución No. EL RECTOR DE LA") == "1383"

    def test_con_las_cifras_separadas(self):
        assert numero_de_la_resolucion("Cartagena - Colombia RESOLUCION No. 0 5 5 3 de 2005 EL RECTOR") == "0553"
        assert numero_de_la_resolucion("RESOLUCIÓN No. 019 6 9 EL RECTOR DE LA UNIVERSIDAD") == "01969"
        # La lista de la segunda hoja no se pega al número.
        assert numero_de_la_resolucion("UNIVERSIDAD DE CARTAGENA Resolución No. 1385 23. ORTIZ PEREZ JUAN") == "1385"

    def test_tras_el_de_del_formulario_si_no_es_un_anio(self):
        assert numero_de_la_resolucion("Fundada en 1627 Resolución No. de 1749 EL RECTOR") == "1749"
        assert numero_de_la_resolucion("Cartagena - Colombia 1317 RESOLUCION No. de 2005 EL RECTOR") == "1317"

    def test_el_anio_de_la_fecha_no_es_el_numero_pero_un_numero_con_forma_de_anio_si(self):
        assert numero_de_la_resolucion("Cartagena - Colombia De 2005 Resolución No. 0548 EL RECTOR") == "0548"
        assert numero_de_la_resolucion("Universidad de Cartagena Fundada en 1827 1925 RESOLUCIÓN No. EL RECTOR") == "1925"

    def test_la_cita_del_considerando_no_gana_al_numero_de_la_cabeza(self):
        texto = "RESOLUCION No. 0 5 5 3 de 2005 EL RECTOR … mediante resolución No. 001 del día 01 de abril de 2005"
        assert numero_de_la_resolucion(texto) == "0553"


class TestLaHojaDeLaResolucion:
    def test_su_segunda_hoja_no_es_un_graduado(self):
        assert es_hoja_de_resolucion(SEGUNDA_HOJA_DE_DERECHO)
        assert clase_de_hoja(SEGUNDA_HOJA_DE_DERECHO) == CEREMONIA

    def test_sin_rotulo_legible_por_quien_la_dicta(self):
        texto = (
            "UNIVERSIDAD DE CARTAGENA Cartagena - Colombia EL RECTOR DE^LAUnVvÉRsÍdAD DE CARTAGENA en uso de sus "
            "facultades legales y estatutarias, y CONSIDERANDO: Que el Decano … RESUELVE: Autorizar la ceremonia"
        )
        assert es_hoja_de_resolucion(texto)

    def test_un_acta_no_es_una_resolucion(self):
        texto = acta("223", "ANA LUCIA PEREZ GOMEZ", "INGENIERA DE ALIMENTOS", "12.345.678")
        assert not es_hoja_de_resolucion(texto)
        assert clase_de_hoja(texto) == GRADUADO

    def test_el_separador_con_resolucion_de_conflictos_no_es_una_resolucion(self):
        assert not es_hoja_de_resolucion(SEPARADOR)


class TestElSeparadorDeLaFacultad:
    def test_su_cabeza(self):
        assert cabeza_del_separador(SEPARADOR) == "FACULTAD DE DERECHO Y CIENCIAS POLITICAS"
        assert cabeza_del_separador("POSTGRADO CIENCIAS ECONOMICAS • ESPECIALISTA EN GERENCIA EN SALUD") == (
            "POSTGRADO CIENCIAS ECONOMICAS"
        )
        assert tipo_de_hoja(SEPARADOR) == PORTADA

    def test_su_encabezado_y_su_nombre_con_sus_paginas(self):
        assert encabezado_de_la_ceremonia([SEPARADOR]) == "PORTADA - FACULTAD DE DERECHO Y CIENCIAS POLITICAS"
        fila = {"acta": "PORTADA - FACULTAD DE DERECHO Y CIENCIAS POLITICAS", "fecha": "22-07-2005",
                "pagina_inicial": 15, "pagina_final": 15, "archivo": "UPD0000001-ACTAS DE GRADO 2005.pdf"}
        assert nombre_de_lo_que_no_es_un_graduado(fila) == "PORTADA - FACULTAD DE DERECHO Y CIENCIAS POLITICAS - PAGINAS 15-15"
        # Su PDF, su fila (2026-12-10).
        assert fila_de_la_ceremonia(fila).asunto == "PORTADA - FACULTAD DE DERECHO Y CIENCIAS POLITICAS - PAGINAS 15-15"

    def test_un_acta_que_empieza_por_su_facultad_no_es_un_separador(self):
        texto = "FACULTAD DE DERECHO Y CIENCIAS POLITICAS " + acta("342", "LUIS FELIPE MORA DIAZ", "ABOGADO", "1.234.567")
        assert cabeza_del_separador(texto) is None
        assert tipo_de_hoja(texto) == GRADUADO

    def test_la_nota_a_mano_no_es_una_lista_de_odontologia(self):
        basura = "F RO6'NS>R CU4HS: AC(/I -X ?\"06 NAUAS - C L U:[ X KAAL S TN6EDE-RA AMNADO Y LAP ESTUDORE-"
        assert titulo_de_la_lista(basura) is None


class TestElLibroHojaPorHoja:
    def paginas(self) -> list[str]:
        return [
            PORTADA_DE_LA_CEREMONIA,
            SEPARADOR,
            RESOLUCION_HOJA_1,
            RESOLUCION_HOJA_2,
            acta("223", "ANA LUCIA PEREZ GOMEZ", "INGENIERA DE ALIMENTOS", "12.345.678"),
            acta("223", "CARLOS ALBERTO RUIZ DIAZ", "INGENIERO CIVIL", "87.654.321"),
            SEGUNDA_HOJA_DE_DERECHO,
        ]

    def test_cada_documento_en_su_tramo_con_los_folios_medidos(self):
        # Todas con su folio en la esquina: la hoja 2 de la resolución sigue
        # igual a la 1; los dos graduados del mismo número, cada uno el suyo.
        reparto = actas_de_grado_del_pdf(self.paginas(), foliadas=range(1, 8))
        assert [(t.desde, t.hasta, t.ceremonia) for t in reparto.tramos] == [
            (1, 2, True), (3, 4, True), (5, 5, False), (6, 6, False), (7, 7, True),
        ]

    def test_la_resolucion_sin_folio_no_se_pega_a_la_portada(self):
        # La 1383 de UPD3859824 no tenía la tinta del folio.
        reparto = actas_de_grado_del_pdf(self.paginas(), foliadas=[1, 2, 5, 6, 7])
        assert [(t.desde, t.hasta) for t in reparto.tramos][:2] == [(1, 2), (3, 4)]

    def test_sin_folios_medidos_cada_resolucion_la_suya(self):
        otra = RESOLUCION_HOJA_1.replace("0590", "0498")
        reparto = actas_de_grado_del_pdf([RESOLUCION_HOJA_1, RESOLUCION_HOJA_2, otra], foliadas=None)
        assert [(t.desde, t.hasta) for t in reparto.tramos] == [(1, 2), (3, 3)]

    def test_la_resolucion_se_llama_por_su_numero_y_lo_que_resuelve(self):
        encabezado = encabezado_de_la_ceremonia([RESOLUCION_HOJA_1, RESOLUCION_HOJA_2])
        assert encabezado is not None
        assert encabezado.startswith("RESOLUCION 0590 - AUTORIZAR LA CEREMONIA DE GRADUACION")


class TestLaResolucionSinNumero:
    TEXTO = (
        "UNIVERSIDAD DE CARTAGENA Cartagena - Colombia ^ \\J 'Ü Ü ^Í. Resolución No. de EL RECTOR DE LA "
        "UNIVERSIDAD DE CARTAGENA en uso de sus facultades legales y CONSIDERANDO … RESUELVE: Artículo 1° "
        "Autorizar la ceremonia solemne de graduación para otorgar el título de Contador Público el día "
        "viernes 15 de abril D S A las 9"
    )

    def test_es_una_resolucion_y_nunca_ceremonia_de_grado(self):
        encabezado = encabezado_de_la_ceremonia([self.TEXTO])
        assert encabezado is not None and encabezado.startswith("RESOLUCION - AUTORIZAR LA CEREMONIA")

    def test_su_nombre_lleva_sus_paginas_y_su_fila_no_inventa_el_numero(self):
        fila = {"acta": "RESOLUCION - AUTORIZAR LA CEREMONIA SOLEMNE DE GRADUACION", "fecha": "01-04-2005",
                "pagina_inicial": 81, "pagina_final": 82, "archivo": "UPD0000001-ACTAS DE GRADO 2005.pdf"}
        assert nombre_de_lo_que_no_es_un_graduado(fila).endswith("01-04-2005 - PAGINAS 81-82")
        convertida = fila_de_la_ceremonia(fila)
        assert convertida is not None and convertida.consecutivo_inicial == ""

    def test_la_de_numero_lleva_su_numero_con_el_anio(self):
        fila = {"acta": "RESOLUCION 0590 - AUTORIZAR LA CEREMONIA … 22 DE JULIO DE 2005", "fecha": "05-04-2005",
                "pagina_inicial": 2, "pagina_final": 3, "archivo": "UPD0000001-ACTAS DE GRADO 2005.pdf"}
        assert fila_de_la_ceremonia(fila).consecutivo_inicial == "0590-2005"

    def test_el_dia_que_autoriza_y_no_el_de_su_firma(self):
        assert dia_de_la_ceremonia(self.TEXTO, 2005) == date(2005, 4, 15)
        texto = "mediante resolución No. 001 del día 01 de abril de 2005 … RESUELVE: autorizar el día 22 de julio del año 2005"
        assert dia_de_la_ceremonia(texto) == date(2005, 7, 22)
        assert dia_de_la_ceremonia("Dada en Cartagena a los 05 días del mes de abril de 2005") is None


class TestLoQueResuelveLegible:
    def test_el_tramo_legible_del_principio(self):
        assert resumen_legible("CONFERIR EL TITULO DE ABOGADO (POSTUMO), POR H^ER CUMPLIDO TODAS") == (
            "CONFERIR EL TITULO DE ABOGADO (POSTUMO)"
        )
        assert resumen_legible("I^^LP.L: AUTORIZAR LA CEREMONIA SOLEMNE DE GRADUACION") == (
            "AUTORIZAR LA CEREMONIA SOLEMNE DE GRADUACION"
        )

    def test_lo_ilegible_no_nombra_nada(self):
        assert resumen_legible("TI F. J / ABNLDE 2005,A A . ^ CARTAGENA DE INDIAS") is None


class TestElTituloYElNombreDelPapel:
    def test_el_genero_del_titulo_no_se_cambia(self):
        assert es_el_otro_genero("INGENIERA", "INGENIERO")
        assert es_el_otro_genero("CONTADORA", "CONTADOR")
        assert not es_el_otro_genero("ESPECIALISTAS", "ESPECIALISTA")
        titulos = ["INGENIERO DE ALIMENTOS"] * 6 + ["INGENIERA DE ALIMENTOS", "CONTADORA PUBLICA"] + ["CONTADOR PUBLICO"] * 5
        unificados = titulos_unificados(titulos)
        assert unificados[6] == "INGENIERA DE ALIMENTOS"
        assert unificados[7] == "CONTADORA PUBLICA"

    def test_las_palabras_del_formulario_no_son_del_nombre(self):
        conocidas = nombres_conocidos()
        assert nombre_limpio("MORALES DIAZ SANDRA PAOLA SOLICITUD", "MEDICA", conocidas) == "MORALES DIAZ SANDRA PAOLA"
        assert nombre_limpio("PEREZ ROJAS IVAN RESUELVE", "ABOGADO", conocidas) == "PEREZ ROJAS IVAN"
        assert nombre_limpio("HISTORIA RUIZ GOMEZ MARIO JOSE", "HISTORIADOR", conocidas) == "RUIZ GOMEZ MARIO JOSE"

    def test_un_apellido_conocido_que_se_parece_al_titulo_se_queda(self):
        assert nombre_limpio("ANA LUCIA DIAZ MEDINA", "ESPECIALISTA EN GERENCIA", nombres_conocidos()) == "ANA LUCIA DIAZ MEDINA"

    def test_el_nombre_a_maquina_de_dos_palabras_no_nombra_el_pdf(self):
        conocidas = nombres_conocidos()
        assert not nombre_a_la_perfeccion("JUAN CARLOS", conocidas)
        assert not nombre_a_la_perfeccion("MILDRED DEL VALLE", conocidas)
        assert nombre_a_la_perfeccion("ANA LUCIA PEREZ GOMEZ", conocidas)


class TestLaFechaPorLaResolucion:
    def test_el_acta_sin_fecha_toma_el_dia_que_autoriza_la_resolucion_y_no_el_de_su_firma(self):
        """UPD3859821 págs. 81-83: la resolución se firmó el 01-04-2005 para la ceremonia del 15."""
        from resolutions.application.acta_consejo import (
            _Lectura,
            _por_la_resolucion_de_la_ceremonia,
        )
        from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa

        hoja_1 = (
            "-055Ü ae Resolución No. EL RECTOR DE LA UNIVERSIDAD DE CARTAGENA en uso de sus facultades legales, "
            "CONSIDERANDO: … RESUELVE: Artículo 1° Autorizar la ceremonia solemne de graduación para otorgar el "
            "título de Administrador de Empresas ( 21 GRADUANDOS), el día viernes 15 de abril del año 2005, a "
            "las 09:00 horas"
        )
        hoja_2 = "-Obüb Resolución No. de Hoja No. 2 Dada en Cartagena de Indias a los 01 días del mes de abril de 2005"
        resolucion = _Lectura(
            tramo=TramoDeActa(1, 2, ceremonia=True),
            acta=ActaDeConsejo(rotulo="CEREMONIA DE GRADO", sesion="RESOLUCION", fecha=date(2005, 4, 1)),
            foliadas=[1],
        )
        graduado = _Lectura(tramo=TramoDeActa(3, 3), acta=ActaDeConsejo(rotulo="ACTA DE GRADO"), foliadas=[3])
        _por_la_resolucion_de_la_ceremonia([resolucion, graduado], [hoja_1, hoja_2, "acta sin fecha legible"])
        assert graduado.acta.fecha == date(2005, 4, 15)
        assert "(15-04-2005)" in graduado.razonado[0]
