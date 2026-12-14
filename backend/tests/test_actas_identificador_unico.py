"""El identificador único de cada acta de grado (2026-11-28).

El operador, sobre la entrega de «ACTAS DE GRADO» de Odontología 3194-3198: «lo
importante es llevar siempre en el nombre del documento un parámetro
identificador único, no un nombre genérico como "ACTA DE GRADO" sola… cuando
logres a la primera el nombre, adelante; pero cuando no, coloca el número de
acta». Su corrida dejó «20_REPUBLICA-DE-COLOMBIA», «15_CEREMONIA DE GRADO» y,
en los dos libros manuscritos de 1952-1965, nombres como «BOLIVAR
UNIVERSIDAD», «NOTA NO» u «HONOR FRANCISCO ROMERO GUEVARA».

Los textos tienen la forma de lo que la IA leyó de cada página de esos libros;
los nombres son inventados.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date

from resolutions.adapters.fuid_actas_de_grado import fila_de_la_ceremonia, fila_del_fuid
from resolutions.application.acta_consejo import (
    GRADO,
    FilaDeActa,
    InventariarActa,
    _con_el_titulo_del_libro,
    nombre_de_la_sesion,
    nombres_conocidos,
)
from resolutions.application.ports import OcrResult
from resolutions.domain.acta_consejo import ActaDeConsejo
from resolutions.domain.acta_grado import (
    CEREMONIA,
    CONSTANCIA_DE_ESTUDIOS,
    DOCTOR_EN_ODONTOLOGIA,
    DOCUMENTO,
    FINAL,
    GRADUADO,
    SIGUE,
    actas_de_grado_del_pdf,
    anulada_por_su_nota,
    asunto_del_acta_de_grado,
    clase_de_hoja,
    completar_acta,
    documento_de_una_persona,
    encabezado_de_la_ceremonia,
    es_cabeza_de_examen,
    es_nombre_de_persona,
    examen_de_grado,
    lecturas_del_nombre,
    leer_acta_de_grado,
    nombre_a_la_perfeccion,
    nombre_de_lo_que_no_es_un_graduado,
    numero_del_examen,
    numeros_de_la_serie,
    parece_tratamiento,
    sin_tildes,
    sin_tratamiento,
    tipo_de_hoja,
)

MEMBRETE = (
    "República de Colombia - Departamento de Bo-\n"
    "brinos, Universidad de Cartagena, Facultad de\n"
    "Antología. -\n"
)


def examen(cabeza: str, alumno: str, *, membrete: str = MEMBRETE, cuerpo: str = "En la ciudad de Cartagena") -> str:
    """Una hoja de examen de Odontología de 1952-1965 como la lee la IA: la cabeza, el membrete y la frase."""
    return (
        f"{cabeza}\n{membrete}"
        f"{cuerpo} a los veinte días del mes de Mayo de mil novecientos cincuenta y tres (1953) se constituyó en el\n"
        "Paraninfo de la Universidad de Cartagena el Consejo Examinador integrado por los Profesores\n"
        f"con el fin de practicar el examen final de Grado del alumno {alumno} Este Consejo\n"
        "Examinador se constituyó en la siguiente forma: Dr. José D. Ordóñez, Decano de la Facultad.\n"
        "Por ministerio de la Ley le confirió el título de Doctor -"
    )


VUELTO = (
    "8\nEl Decano de la Facultad.\nEl Presidente de Tesis.\nLos Examinadores.\nEl Secretario de la Facultad.\n"
)
VUELTO_ANULADO = (
    "262\nEl Vice - Decano de la Facultad\nEl Presidente de Tesis\nEl Secretario:\n"
    "Nota: El presente acta fue anulada por no\najustarse a las normas legales. -\n"
    "Ver folio N° 7 del Libro de Actas de Grado N° 2.-\n"
)
CONSTANCIA = (
    "7\n# UNIVERSIDAD DE CARTAGENA\n# FACULTAD DE ODONTOLOGIA\n"
    "EL SUSCRITO SECRETARIO ACADEMICO DE LA FACULTAD DE ODONTOLOGIA DE LA UNIVERSIDAD DE CARTAGENA,\n"
    "HACE CONSTAR:\nQue el Señor (Srta.) ANSELMO QUINTANA BELTRAN es alumno (a) de esta Facultad, matriculado (a) "
    "bajo el Código No.825999 cursando el8o.Semestre de Odontología, y asiste a sus clases con regularidad.\n"
    "Para constancia se expide el presente en Cartagena, a los 30 dias del mes de marzo de 1987.\n"
)


class TestLoQueNoEsUnNombre:
    """El membrete, el número del acta y el tratamiento no son el alumno."""

    def test_el_membrete_y_el_acta_no_son_nombres(self):
        for leido in (
            "BOLIVAR UNIVERSIDAD", "LIVAR UNIVERSIDAD", "SIDAD DE CARTAGENA", "CULTAD ODONTOLOGIA", "NOTA NO",
            "OCHO NUMERO", "NOTA SUMERO", "LA CIUDAD", "DAD DE CARTAGENA", "INVERSIDAD DE CARTAGENA",
            "DE CARTAGENA FACULTAD DE OBNIOLOGIA", "IMPRENTA NACIONAL BOGOTA", "HONOR FRANCISCO ROMERO",
        ):
            assert not es_nombre_de_persona(leido), leido

    def test_un_apellido_que_se_parece_no_se_pierde(self):
        # JURADO, CARTAGENA y OLIVARES son apellidos; DEBORA y SARA, nombres.
        for nombre in (
            "ALVARO JURADO OLIVO", "MARIA CARTAGENA PEREZ", "JUAN GARLOS OLIVARES DIAGO", "DEBORA ESTHER GOMEZ",
            "SARA LEON PORTU", "WULFRAM MORON DAVILA",
        ):
            assert es_nombre_de_persona(nombre), nombre

    def test_el_senor_leido_mal(self):
        for leida in ("HONOR", "MENOR", "TENOR", "JENOR", "VENOR", "SENIOR", "MINOR", "SEURO", "ALTA", "ESTA", "SOTA", "Sr.", "Srta."):
            assert parece_tratamiento(leida), leida
        for nombre in ("DEBORA", "LEONOR", "SARA", "AMOS", "WULFRAM"):
            assert not parece_tratamiento(nombre), nombre

    def test_sin_el_tratamiento_delante(self):
        assert sin_tratamiento("Honor Francisco Romero Guevara.") == "Francisco Romero Guevara."
        assert sin_tratamiento("menor Jorge Herrera Sierra.") == "Jorge Herrera Sierra."
        assert sin_tratamiento("electo Luis Leone G.") == "Luis Leone G."
        assert sin_tratamiento("Henry: Antonio Lento.") == "Antonio Lento."
        assert sin_tratamiento("o tenor Juan B. Casado.") == "Juan B. Casado."
        assert sin_tratamiento("de Tros: Armando Alfaro Campo.") == "Armando Alfaro Campo."
        # Un nombre de verdad no se toca, aunque nadie lo conozca.
        assert sin_tratamiento("Wulfram Morón Dávila.") == "Wulfram Morón Dávila."
        assert sin_tratamiento("Debora Esther Gómez") == "Debora Esther Gómez"
        assert sin_tratamiento("provista Sara León Portu.", {"SARA"}) == "Sara León Portu."


class TestElNombreDelExaminado:
    def test_el_membrete_no_es_el_nombre_de_arriba_y_manda_el_del_alumno(self):
        texto = examen("4/V\n\n7\n\nNota No 4.", "Honor Pedro Pérez Gómez.")
        assert lecturas_del_nombre(texto) == (None, "PEDRO PEREZ GOMEZ")
        nombre, _titulo = leer_acta_de_grado([texto]).nombre, None
        assert nombre == "PEDRO PEREZ GOMEZ"

    def test_el_nombre_que_el_archivista_escribio_arriba(self):
        texto = examen("Marco Antonio Ruiz Vela.\n\n5/V\n\n9\n\n# Acta No 5.", "Sr. Marco A. Ruiz V.")
        assert lecturas_del_nombre(texto)[0] == "MARCO ANTONIO RUIZ VELA"
        # También pegado en el renglón del número.
        pegado = examen("Marco Antonio Ruiz Vela. 5/V 9 # Acta No 5.", "Sr. Marco A. Ruiz V.")
        assert lecturas_del_nombre(pegado)[0] == "MARCO ANTONIO RUIZ VELA"

    def test_el_nombre_de_arriba_de_la_3362_sigue(self):
        """La regla vino de la caja 3362 de Medicina, donde el nombre va arriba: no cambia."""
        medicina = (
            "# Luis Maria Merlano.\n\n1\n\n1/V\n\n"
            "En la ciudad de Cartagena a los cuatro dias del mes de Julio de 1924 se constituyó el Jurado de "
            "examinadores, con el fin de verificar el examen final de grado del alumno Luis Maria Merlano.\n"
        )
        assert lecturas_del_nombre(medicina) == ("LUIS MARIA MERLANO", "LUIS MARIA MERLANO")
        assert lecturas_del_nombre("2 Mario Fernández Mendoza\n(5º Preparatorio)\nEn la ciudad de Cartagena")[0] == (
            "MARIO FERNANDEZ MENDOZA"
        )

    def test_desde_1965_al_alumno_de_esta_facultad(self):
        texto = (
            "1965\nActa 1262\n267\n138/V\nRepublica de Colombia. Departamento de Bolivar.\n"
            "Universidad de Cartagena. Facultad de Odontolo-\ngia. En la ciudad de Cartagena a los 26 días\n"
            "al mes de Noviembre de 1965, se instaló en el Decanato de la Facultad con el fin de conferirse el grado de "
            "Doctor en Odontología y Cirugía al alumno de esta Facultad So. Gabriel Tinoco Ramos, debidamente autorizado"
        )
        assert clase_de_hoja(texto) == GRADUADO
        assert lecturas_del_nombre(texto)[1] == "GABRIEL TINOCO RAMOS"
        assert examen_de_grado(texto) == FINAL


class TestElNumeroDelExamen:
    def test_como_lo_lee_la_ia(self):
        for cabeza, numero in (
            ("Nota No 4.", "4"), ("Pcia Numero 19. -", "19"), ("- Acta número - 10 -", "10"), ("Ocho número 8.", "8"),
            ("Acta # 13-1.", "131"), ("Acto 70.127", "127"), ("Acta 4 130", "130"), ("# Acta No. 1520", "1520"),
            ("Teta N° 66.-", "66"), ("Acte # 142", "142"),
        ):
            assert numero_del_examen(examen(f"21\n\n121V\n\n{cabeza}", "Pedro Pérez Gómez.")) == numero, cabeza

    def test_la_serie_del_libro_corrige_lo_mal_leido(self):
        assert numeros_de_la_serie(["150", "151", "1520", "153", "154"]) == [None, None, "152", None, None]
        # La mano que escribe el 7 como un 4, varias seguidas (1952-1959): la
        # serie la fija el libro, que venía de uno en uno.
        antes = [str(numero) for numero in range(60, 70)]
        leidos = [*antes, "40", "71", "42", "43", "44", "45", "96", "77", "48", "49", "80", "81"]
        corregidos = numeros_de_la_serie(leidos)[len(antes) :]
        assert corregidos == ["70", None, "72", "73", "74", "75", "76", None, "78", "79", None, None]
        # El que no se leyó, si cabe justo; el repetido que no cabe, se queda.
        assert numeros_de_la_serie(["7", "8", None, "10", "11"]) == [None, None, "9", None, None]
        assert numeros_de_la_serie(["139", "140", "141", "141", "142", "143"]) == [None] * 6

    def test_la_cabeza_abre_el_examen_aunque_la_frase_no_se_lea(self):
        texto = examen("51\n# Acta N° 26.-\n27V", "Pedro Pérez Gómez.", cuerpo="tan la ciudad de Cartagena")
        assert es_cabeza_de_examen(texto)
        assert clase_de_hoja(texto) == GRADUADO
        assert examen_de_grado(texto) == FINAL
        # La copia del acta del Consejo Directivo de 1980 no es un examen.
        consejo = (
            "ACTA No. 807\nUNIVERSIDAD DE CARTAGENA\nFACULTAD DE ODONTOLOGIA\nEn la ciudad de Cartagena se reunieron "
            "los Honorables Miembros del Consejo Directivo ... se nombró una comisión de examinadores para que "
            "verificaran las calificaciones del alumno PEDRO PEREZ GOMEZ, la cual fue de (3,45) ... Diploma de Grado"
        )
        assert examen_de_grado(consejo) is None


class TestElTituloDeOdontologia:
    def test_doctor_en_odontologia_aunque_quede_al_dorso(self):
        acta = completar_acta(ActaDeConsejo(rotulo="ACTA DE GRADO"), examen("# Acta No 5.", "Pedro Pérez Gómez."))
        assert acta.titulo == DOCTOR_EN_ODONTOLOGIA
        assert acta.examen == FINAL and acta.numero == "5"

    def test_la_medicina_de_la_3362_no_cambia(self):
        medicina = (
            "# Luis Maria Merlano.\nEn la ciudad de Cartagena a los cuatro dias del mes de Julio de 1924 se constituyó el "
            "Jurado de examinadores con el fin de verificar el examen final de grado del alumno Luis Maria Merlano. "
            "La Presidencia confirió el título de Doctor en Medicina y Cirugia al Señor Luis Maria Merlano, y"
        )
        assert completar_acta(ActaDeConsejo(rotulo="ACTA DE GRADO"), medicina).titulo == "DOCTOR EN MEDICINA Y CIRUGIA"

    def test_odontologo_cirujano_del_consejo_se_queda(self):
        base = {"archivo": "L.pdf", "fecha": "12-12-1980", "folio_inicial": 1, "folio_final": 1, "folios": 1, "resumen": "N/A",
                "tipo": "ACTA DE GRADO"}
        filas = [FilaDeActa(acta=f"ACTA DE GRADO No. {n}", nombre=f"PEDRO PEREZ {n}", titulo="ODONTOLOGO", **base) for n in range(6)]
        filas.append(FilaDeActa(acta="ACTA DE GRADO No. 774", nombre="ANA RUIZ VELA", titulo="ODONTOLOGO CIRUJANO", **base))
        filas.append(FilaDeActa(acta="ACTA DE GRADO No. 3", nombre="LUIS ROA", titulo="ODONTOLOGO DE FECHA", **base))
        titulos = [fila.titulo for fila in _con_el_titulo_del_libro(filas)]
        assert titulos[-2:] == ["ODONTOLOGO CIRUJANO", "ODONTOLOGO"]

    def test_el_del_libro_con_la_frase_pegada_es_el_del_libro(self):
        """«DOCTOR EN MEDICINA Y CIRUGIA, SEIGIINLO DISPUESTO EN EL ACUERDO NO» (UPD3859700, 2026-12-07): con su nota."""
        base = {"archivo": "L.pdf", "fecha": "12-12-1965", "folio_inicial": 1, "folio_final": 1, "folios": 1, "resumen": "N/A",
                "tipo": "ACTA DE GRADO"}
        medicina = "DOCTOR EN MEDICINA Y CIRUGIA"
        filas = [FilaDeActa(acta=f"ACTA DE GRADO No. {n}", nombre=f"PEDRO PEREZ {n}", titulo=medicina, **base) for n in range(6)]
        filas.append(FilaDeActa(acta="ACTA DE GRADO No. 9", nombre="LUIS ROA", titulo=f"{medicina}, SEGUN LO DISPUESTO EN EL", **base))
        hecha = _con_el_titulo_del_libro(filas)[-1]
        assert hecha.titulo == medicina
        assert "es el de las demás actas del libro" in hecha.observaciones


class TestElActaColectiva:
    def test_sin_numero_ni_fecha_no_lleva_sus_paginas(self):
        """UPD3859802: el acta colectiva se llama por su número y su fecha; sin ellos, nunca por sus páginas (2026-12-11)."""
        base = {"archivo": "L.pdf", "folio_inicial": 1, "folio_final": 1, "folios": 1, "resumen": "N/A",
                "tipo": "ACTA DE GRADO", "pagina_inicial": 190, "pagina_final": 192}
        con_numero = FilaDeActa(acta="ACTA DE GRADO", acta_colectiva="ACTA DE GRADO 05412321 A 05412348", fecha="29-03-2012",
                                **base)
        # Con su tipo delante, el de toda acta de varios (2026-12-03).
        assert nombre_de_la_sesion(con_numero) == "ACTA DE GRADO COLECTIVA No. 05412321 A 05412348 - 29-03-2012"
        sin_nada = FilaDeActa(acta="ACTA DE GRADO", acta_colectiva="ACTA DE GRADO", fecha="N/A", **base)
        assert nombre_de_la_sesion(sin_nada) == "ACTA DE GRADO COLECTIVA"

    def test_el_examen_de_varios_sin_alumno_legible(self):
        """El examen de varios con el bloque estándar (2026-12-03): su tipo, VARIOS ESTUDIANTES y lo que lo identifica."""
        base = {"archivo": "UPD0000003 EXAMENES SUPLETORIOS 1926-1946.pdf", "folio_inicial": 1, "folio_final": 1,
                "folios": 1, "resumen": "N/A", "tipo": "ACTA DE GRADO", "pagina_inicial": 15, "pagina_final": 16,
                "titulo": "EXAMEN SUPLETORIO"}
        con_folio = FilaDeActa(acta="N/A", acta_colectiva="ACTA FOLIO 8 - EXAMEN SUPLETORIO", fecha="30-01-1943", **base)
        assert nombre_de_la_sesion(con_folio) == "EXAMEN SUPLETORIO VARIOS ESTUDIANTES - FOLIO 8 - 30-01-1943"
        con_numero = FilaDeActa(acta="N/A", acta_colectiva="ACTA No. 2 - EXAMEN SUPLETORIO", fecha="N/A", **base)
        assert nombre_de_la_sesion(con_numero) == "EXAMEN SUPLETORIO VARIOS ESTUDIANTES - No. 2"
        sin_nada = FilaDeActa(acta="N/A", acta_colectiva="EXAMEN SUPLETORIO", fecha="N/A", **base)
        # Sin nada del papel, nunca sus páginas (2026-12-11): a Revisión.
        assert nombre_de_la_sesion(sin_nada) == "EXAMEN SUPLETORIO VARIOS ESTUDIANTES"
        con_alumno = FilaDeActa(acta="N/A", acta_colectiva="EXAMEN SUPLETORIO", fecha="N/A", nombre="TOMAS LARA", **base)
        assert nombre_de_la_sesion(con_alumno) == "EXAMEN SUPLETORIO VARIOS ESTUDIANTES - TOMAS LARA"


class TestElIdentificador:
    BASE = {"tipo": "ACTA DE GRADO", "archivo": "ACTAS DE GRADO 1952 - 1959.pdf", "carpeta": "ACTAS DE GRADO",
            "pagina_inicial": 76, "pagina_final": 77, "folio_inicial": 75, "cedula": ""}

    def test_el_nombre_a_la_perfeccion_y_su_titulo(self):
        fila = {**self.BASE, "acta": "ACTA DE EXAMEN FINAL DE GRADO", "numero": "38", "nombre": "PEDRO PEREZ GOMEZ",
                "titulo": DOCTOR_EN_ODONTOLOGIA, "fecha": "06-12-1955"}
        assert asunto_del_acta_de_grado(fila) == "PEDRO PEREZ GOMEZ - DOCTOR EN ODONTOLOGIA"

    def test_sin_el_nombre_a_la_perfeccion_el_numero_el_titulo_y_la_fecha(self):
        fila = {**self.BASE, "acta": "ACTA DE EXAMEN FINAL DE GRADO", "numero": "38", "nombre": "SAGOBERTO JULIO",
                "nombre_seguro": False, "titulo": DOCTOR_EN_ODONTOLOGIA, "fecha": "06-12-1955"}
        assert asunto_del_acta_de_grado(fila) == "ACTA NO. 38 - DOCTOR EN ODONTOLOGIA - 06-12-1955"
        # Sin número, el folio del libro.
        sin_numero = {**fila, "numero": "", "nombre": ""}
        assert asunto_del_acta_de_grado(sin_numero) == "ACTA FOLIO 75 - DOCTOR EN ODONTOLOGIA - 06-12-1955"
        # El membrete leído como nombre tampoco nombra el PDF.
        assert asunto_del_acta_de_grado({**fila, "nombre": "BOLIVAR UNIVERSIDAD", "nombre_seguro": True}).startswith("ACTA NO. 38")

    def test_el_acta_a_maquina_con_su_cedula(self):
        """El número es el de la ceremonia, repetido en la hoja de cada graduado: la cédula la distingue."""
        fila = {**self.BASE, "acta": "ACTA DE GRADO No. 2", "numero": "2", "nombre": "", "titulo": "ODONTOLOGO",
                "cedula": "9111341", "fecha": "06-11-1984", "pagina_inicial": 32, "pagina_final": 32}
        assert asunto_del_acta_de_grado(fila) == "ACTA NO. 2 - ODONTOLOGO - 9111341 - 06-11-1984"
        sin_cedula = {**fila, "cedula": ""}
        # Con su fecha, sin páginas: el papel ya dice algo (el operador, 2026-12-07).
        assert asunto_del_acta_de_grado(sin_cedula) == "ACTA NO. 2 - ODONTOLOGO - 06-11-1984"
        assert asunto_del_acta_de_grado({**sin_cedula, "fecha": "N/A"}) == "ACTA NO. 2 - ODONTOLOGO - PAGINAS 32-32"
        # «ACTA DE GRADO SIN NUMERO - 50850614» pasa a la cédula y la fecha.
        sin_numero = {**fila, "acta": "N/A", "numero": "", "cedula": "50850614", "fecha": "10-12-1993"}
        assert asunto_del_acta_de_grado(sin_numero) == "ACTA DE GRADO - ODONTOLOGO - 50850614 - 10-12-1993"
        # Y sin nada, el libro y sus páginas.
        nada = {**sin_numero, "cedula": "", "fecha": "N/A", "titulo": ""}
        assert asunto_del_acta_de_grado(nada) == "ACTAS DE GRADO 1952 - 1959 - PAGINAS 32-32"

    def test_el_anulado_lo_dice_y_sin_tildes(self):
        fila = {**self.BASE, "acta": "ACTA DE EXAMEN FINAL DE GRADO ANULADA", "numero": "130", "nombre": "PEDRO PEREZ GOMEZ",
                "titulo": DOCTOR_EN_ODONTOLOGIA, "fecha": "16-03-1960"}
        assert asunto_del_acta_de_grado(fila) == "PEDRO PEREZ GOMEZ - DOCTOR EN ODONTOLOGIA - ANULADA"
        assert fila_del_fuid(fila).asunto == "ACTA DE GRADO NO. 130 PEDRO PEREZ GOMEZ - DOCTOR EN ODONTOLOGIA - ANULADA"
        con_tilde = {**self.BASE, "acta": "ACTA DE GRADO No. 3", "numero": "3", "nombre": "HERNÁN ALONSO PÓRTO DÍAZ",
                     "titulo": "ODONTÓLOGO", "fecha": "10-12-1997"}
        assert asunto_del_acta_de_grado(con_tilde) == "HERNAN ALONSO PORTO DIAZ - ODONTOLOGO"
        assert sin_tildes("PEÑARANDA ODONTÓLOGO") == "PEÑARANDA ODONTOLOGO"

    def test_lo_que_no_es_un_titulo_no_va_en_el_nombre(self):
        fila = {**self.BASE, "acta": "ACTA DE GRADO No. 2", "numero": "2", "nombre": "MARIA EUGENIA BLANCO",
                "titulo": "FECHA LO DE ABOSTO", "cedula": "33152160", "fecha": "14-08-1987"}
        # Sin título, nunca la persona sola: lo que es el papel (2026-12-09).
        assert asunto_del_acta_de_grado(fila) == "MARIA EUGENIA BLANCO - ACTA DE GRADO"

    def test_el_titulo_revuelto_no_deja_creer_el_nombre(self):
        """«CECIUA ERCE - POR MEDICO DE LA UNIVERSIDAD»: la hoja se leyó mal, el PDF va por su cédula."""
        fila = {**self.BASE, "acta": "ACTA DE GRADO", "numero": "", "nombre": "CECIUA ERCE",
                "titulo": "POR MEDICO DE LA UNIVERSIDAD", "cedula": "45000111", "fecha": "21-06-1985"}
        assert asunto_del_acta_de_grado(fila) == "ACTA DE GRADO - 45000111 - 21-06-1985"
        pegado = {**fila, "nombre": "OSSA RAMOS", "titulo": "FLODNEY ENRIODONTOLOGO", "cedula": "73000222"}
        assert asunto_del_acta_de_grado(pegado) == "ACTA DE GRADO - ODONTOLOGO - 73000222 - 21-06-1985"
        # Un título bien leído no se toca.
        assert asunto_del_acta_de_grado({**fila, "nombre": "MARIA EUGENIA BLANCO", "titulo": "DOCTOR EN ODONTOLOGIA"}) == (
            "MARIA EUGENIA BLANCO - DOCTOR EN ODONTOLOGIA"
        )

    def test_a_la_perfeccion(self):
        conocidas = nombres_conocidos()
        assert nombre_a_la_perfeccion("JORGE HERRERA SIERRA", conocidas, manuscrito=True)
        assert not nombre_a_la_perfeccion("SAGOBERTO JULIO", conocidas, manuscrito=True)
        assert not nombre_a_la_perfeccion("AMOS JOSE", conocidas, manuscrito=True)
        assert not nombre_a_la_perfeccion("JORGE HERRERA SIERRA", conocidas, manuscrito=True, dudoso=True)
        # Dos lecturas de la hoja que dicen lo mismo lo confirman aunque nadie lo conozca.
        assert nombre_a_la_perfeccion("WULFRAM MORON DAVILA", conocidas, manuscrito=True, lecturas=("WULFRAM MORON DAVILA",) * 2)
        # Una palabra a una letra de una conocida es ésa mal leída: «GUINTERO» por QUINTERO.
        assert "QUINTERO" in conocidas
        assert not nombre_a_la_perfeccion("LUIS ALFREDO GUINTERO BOTERO", conocidas, manuscrito=True)
        # Quien miró la hoja manda: la IA que lo confirma, o la que no lo confirma.
        assert nombre_a_la_perfeccion("WULFRAM MORON DAVILA", conocidas, manuscrito=True, mirado=True)
        assert not nombre_a_la_perfeccion("JORGE HERRERA SIERRA", conocidas, manuscrito=True, mirado=False)
        # A máquina basta con que sea un nombre: MERCY NAIZZIR no está en la lista.
        assert nombre_a_la_perfeccion("MERCY NAIZZIR DIAZ", conocidas)
        assert not nombre_a_la_perfeccion("IMPRENTA NACIONAL BOGOTA", conocidas)

    def test_a_maquina_la_capa_mal_leida_no_nombra(self):
        """La capa de texto del escáner (1980-1999): letras imposibles o una conocida con una letra cambiada."""
        conocidas = nombres_conocidos()
        for leido in ("TIEKTCA ROA FACHA", "LILIS ARMANDO VZU SIEFBA", "CECIUA MNPEZ", "MCNICA ESTHER",
                      "JISETH RAMIREZ GARCIA IMT", "JUAN CAHLOS TORFES", "PATRICIA BERMUOEZ GUERRERO", "AURICIO RAFAEL BARRIOS"):
            assert not nombre_a_la_perfeccion(leido, conocidas), leido
        # Los nombres buenos siguen: la terminación de género, una letra de más o de
        # menos y los apellidos extranjeros no cuentan.
        for bueno in ("DIANA BERNARDA IGLESIAS THEVENIN", "NICOLAS LUQUE OCAMPO", "HERNAN ALONSO DIAZ", "JHON SMITH WRIGHT",
                      "ISRAEL SCHMIDT MCCAUSLAND", "ISAAC SAAVEDRA PEÑARANDA", "ANA JULIETH OSPINA", "MERCY NAIZZIR DIAZ",
                      # Apellidos a una letra de uno conocido que el OCR nunca confunde (L/Z, Y/M):
                      # el operador, 2026-11-28, actas de Enfermería 2002 y 2004 con el nombre impreso.
                      # Nombres inventados con esos apellidos.
                      "MARTA LAMBRAÑO DIAZ", "ANA LUCIA ROYERO CASTRO"):
            assert nombre_a_la_perfeccion(bueno, conocidas), bueno


class TestLoQueNoEsUnGraduado:
    def test_el_vuelto_del_acta_anulada_va_con_ella(self):
        assert clase_de_hoja(VUELTO_ANULADO) == SIGUE
        assert anulada_por_su_nota([examen("Acta # 130", "Pedro Pérez."), VUELTO_ANULADO]).startswith("el acta dice que se anuló")
        assert anulada_por_su_nota([VUELTO]) is None

    def test_la_constancia_de_estudios_de_una_persona(self):
        assert tipo_de_hoja(CONSTANCIA) == DOCUMENTO
        documento = documento_de_una_persona(CONSTANCIA)
        assert (documento.clase, documento.nombre) == (CONSTANCIA_DE_ESTUDIOS, "ANSELMO QUINTANA BELTRAN")
        assert encabezado_de_la_ceremonia([CONSTANCIA]) == "CONSTANCIA DE ESTUDIOS - ANSELMO QUINTANA BELTRAN"

    def test_la_resolucion_de_cuatro_hojas_es_una(self):
        cabeza = "# UNIVERSIDAD DE CARTAGENA\n# Cartagena - Colombia\n"
        hojas = [
            f"1\n{cabeza}Resolución No. 052 Bis de 1.97\nMayo 31 -\nEl CONSEJO DIRECTIVO DE LA UNIVERSIDAD DE CARTAGENA\n"
            "CONSIDERANDO:\n1o. Que el Consejo Directivo de la Facultad de Odontología…",
            f"2\n{cabeza}Resolución No.\nde 1.97\n4o. Que se escuchó también a la Srta. ANA RUIZ VELA…",
            f"3\n{cabeza}Resolución No.\nde 1.97\nme permito ponerle de presente que la jurisprudencia…",
            f"{cabeza}Resolución No.\nde 1.97\n# RESUELVE:\nArt. 1o. Confírmase en todas sus partes la Resolución del "
            "Consejo Directivo de la Facultad de Odontología de fecha 5 de mayo de 1972.\nArt. 2o. Niégase…\n"
            "Dada en Cartagena a los 31 días del mes de Mayo de 1972.",
        ]
        assert all(clase_de_hoja(hoja) == CEREMONIA for hoja in hojas)
        reparto = actas_de_grado_del_pdf(hojas, foliadas=range(1, 5))
        assert [(t.desde, t.hasta) for t in reparto.tramos] == [(1, 4)]
        encabezado = encabezado_de_la_ceremonia(hojas)
        assert encabezado.startswith("RESOLUCION 052 BIS - CONFIRMASE EN TODAS SUS PARTES")
        fila = fila_de_la_ceremonia({"tipo": "CEREMONIA DE GRADO", "acta": encabezado, "fecha": "31-05-1972",
                                     "archivo": "L.pdf", "pagina_inicial": 1, "pagina_final": 4})
        assert fila.consecutivo_inicial == "052 BIS-1972"

    def test_la_portada_la_hoja_en_blanco_y_la_lista_sin_titulo(self):
        base = {"tipo": "CEREMONIA DE GRADO", "archivo": "ACTAS DECADA. 1980-1984 TOMO I.pdf", "fecha": "N/A",
                "pagina_inicial": 33, "pagina_final": 33}
        # El libro la distingue: sin páginas de relleno (el operador, 2026-12-07).
        assert nombre_de_lo_que_no_es_un_graduado({**base, "acta": "PORTADA"}) == (
            "PORTADA - ACTAS DECADA. 1980-1984 TOMO I"
        )
        assert nombre_de_lo_que_no_es_un_graduado({**base, "acta": "CEREMONIA DE GRADO"}) == (
            "ACTAS DECADA. 1980-1984 TOMO I - PAGINAS 33-33"
        )
        assert nombre_de_lo_que_no_es_un_graduado({**base, "acta": "CEREMONIA DE GRADO", "fecha": "18-11-1980"}) == (
            "CEREMONIA DE GRADO - 18-11-1980 - PAGINAS 33-33"
        )
        assert nombre_de_lo_que_no_es_un_graduado({**base, "acta": "LISTA DE ALUMNOS"}) == "LISTA DE ALUMNOS - PAGINAS 33-33"
        assert fila_de_la_ceremonia({**base, "acta": "LISTA DE ALUMNOS"}).asunto == "LISTA DE ALUMNOS - PAGINAS 33-33"
        # La lista que ya dice cuál es, como siempre.
        lista = "LISTA DE ALUMNOS IX SEMESTRE DE ODONTOLOGIA - 1 PERIODO 1984"
        assert nombre_de_lo_que_no_es_un_graduado({**base, "acta": lista}) == lista
        assert encabezado_de_la_ceremonia(["ACTAS\nUNIVERSIDAD DE CARTAGENA\n"]) == "PORTADA"


class _Libro:
    """Un libro escaneado sin capa: lo lee la IA, página por página."""

    def __init__(self, paginas: int) -> None:
        self.paginas = paginas

    @property
    def page_count(self) -> int:
        return self.paginas

    def text_of(self, numero: int) -> str:
        return "~~ ^^ ~~"

    def render(self, numero, band=None, dpi=200, formato=None, girar=False) -> bytes:
        return f"P{numero}".encode() if band is None else f"P{numero}@".encode()

    def ink_of(self, numero, band):
        return (0.02, 0.0)


class _Ia:
    def __init__(self, textos: dict[int, str]) -> None:
        self.textos = textos

    def read(self, imagen: bytes) -> OcrResult:
        clave = imagen.decode()
        return OcrResult(text="" if "@" in clave else self.textos.get(int(clave[1:]), ""))


class TestDePuntaAPunta:
    """Un libro manuscrito de Odontología con la IA: ningún PDF con un nombre genérico, el mismo texto en el FUID."""

    def test_el_libro(self):
        textos = {
            1: examen("1\n\n1\n\nActa No 1.", "Honor Pedro Pérez Gómez."),
            2: VUELTO,
            3: examen("3\n\n2/V\n\nNota No 2.", "Señor Zoilo Quembá Tuirán."),
            4: VUELTO,
            5: CONSTANCIA,
            6: examen("5\n\n3/V\n\nPcia Numero 3.", "menor Jorge Herrera Sierra."),
            7: VUELTO_ANULADO,
        }
        out = InventariarActa(perfil=GRADO, relector_de_pago=_Ia(textos)).execute(_Libro(7), document_name="LIBRO 1952.pdf")
        nombres = [nombre_de_la_sesion(fila) for fila in out.filas]
        assert nombres == [
            "PEDRO PEREZ GOMEZ - DOCTOR EN ODONTOLOGIA",
            # El acta de un solo alumno lleva su nombre en el PDF siempre (el
            # operador, 2026-12-01); el que no está confirmado va a Revisión.
            "ZOILO QUEMBA TUIRAN - DOCTOR EN ODONTOLOGIA",
            "CONSTANCIA DE ESTUDIOS - ANSELMO QUINTANA BELTRAN",
            "JORGE HERRERA SIERRA - DOCTOR EN ODONTOLOGIA - ANULADA",
        ]
        assert [(f.pagina_inicial, f.pagina_final) for f in out.filas] == [(1, 2), (3, 4), (5, 5), (6, 7)]
        segunda = out.filas[1]
        assert segunda.nombre == "ZOILO QUEMBA TUIRAN" and segunda.nombre_seguro
        assert segunda.revision_del_nombre["estado"] == "duda"
        assert "no está confirmado" in segunda.observaciones
        # El FUID: el acta de grado de cada persona, «ACTA DE GRADO NO. N NOMBRE -
        # TITULO» (el operador, 2026-12-14), con el número del acta en desde; lo
        # que no es un acta de grado, lo mismo que su PDF.
        asuntos = [
            (fila_del_fuid(asdict(f)) if f.tipo == "ACTA DE GRADO" else fila_de_la_ceremonia(asdict(f))).asunto
            for f in out.filas
        ]
        assert asuntos == [
            "ACTA DE GRADO NO. 1 PEDRO PEREZ GOMEZ - DOCTOR EN ODONTOLOGIA",
            "ACTA DE GRADO NO. 2 ZOILO QUEMBA TUIRAN - DOCTOR EN ODONTOLOGIA",
            "CONSTANCIA DE ESTUDIOS - ANSELMO QUINTANA BELTRAN",
            "ACTA DE GRADO NO. 3 JORGE HERRERA SIERRA - DOCTOR EN ODONTOLOGIA - ANULADA",
        ]
        assert fila_del_fuid(asdict(out.filas[1])).consecutivo_inicial == "2"
        assert out.filas[0].fecha == date(1953, 5, 20).strftime("%d-%m-%Y")
