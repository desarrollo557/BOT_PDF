"""El esqueleto único del nombre: «QUIÉN - QUÉ ES - DETALLE - DD-MM-AAAA» (el operador, 2026-12-10).

Las personas de estas pruebas son inventadas: ningún nombre ni cédula real va a git.
"""

from __future__ import annotations

from resolutions.domain.acta_grado import asunto_del_acta_de_grado, jurado_o_posesion
from resolutions.domain.esqueleto_de_nombres import (
    CARGO_ILEGIBLE,
    NOMBRE_ILEGIBLE,
    SIN_FECHA,
    asunto_de_la_posesion,
    cargo_corto,
    es_nombre_de_posesion,
    nombre_de_la_posesion,
)
from resolutions.domain.estandar_de_nombres import (
    GENERICO,
    SIN_ALUMNO,
    SIN_FECHA_EN_EL_NOMBRE,
    faltas_del_archivo,
    faltas_del_nombre,
    fuera_del_estandar,
)

_LIBRO = "UPD0000001 POSESIONES DE CARGOS 1921-1936.pdf"


def _fila(**campos: object) -> dict[str, object]:
    return {"archivo": _LIBRO, "acta": "", "pagina_inicial": 7, "pagina_final": 7, **campos}


class TestElCargoCorto:
    def test_sin_el_relleno_del_curso_ni_la_institucion(self) -> None:
        assert cargo_corto("POSESION DEL CARGO DE PROFESOR TITULAR DEL CURSO DE HISTOLOGIA") == "PROFESOR TITULAR DE HISTOLOGIA"
        assert cargo_corto("POSESION DEL CARGO DE SECRETARIO DE LA FACULTAD DE MEDICINA") == "SECRETARIO"
        assert cargo_corto("PROFESOR INTERINO DE LA CATEDRA DE CLINICA INFANTIL") == "PROFESOR INTERINO DE CLINICA INFANTIL"

    def test_nunca_cortado_a_mitad_ni_en_un_conector(self) -> None:
        largo = "PRACTICANTE INTERNO DEL SERVICIO DE CLINICA QUIRURGICA DEL HOSPITAL DE SANTA CLARA"
        corto = cargo_corto(largo)
        assert corto == "PRACTICANTE INTERNO DE CLINICA QUIRURGICA"
        assert len(corto) <= 50

    def test_lo_que_se_colo_de_la_frase_siguiente(self) -> None:
        assert cargo_corto("PREPARADOR DE QUIMICA Y BACTERIOLOGIA EL SENOR HUGO") == "PREPARADOR DE QUIMICA Y BACTERIOLOGIA"
        assert cargo_corto("JURADO DE CLINICA OBSTETRICA PARA EL CONCURSO DE PROFESORES") == "JURADO DE CLINICA OBSTETRICA"
        assert cargo_corto("PRACTICAN TE EXTERNO DEL HOSPITAL SANTA CLARA") == "PRACTICANTE EXTERNO DEL HOSPITAL SANTA CLARA"

    def test_sin_cargo_no_hay_nada(self) -> None:
        assert cargo_corto("DILIGENCIA DE POSESION") is None


class TestElNombreDeLaPosesion:
    def test_la_persona_el_numero_y_el_cargo_sin_la_fecha(self) -> None:
        # «quita la fecha de la cadena de parámetros» (el operador, 2026-12-11).
        nombre = nombre_de_la_posesion("HUGO PARDO RUIZ", "POSESION DEL CARGO DE PROFESOR DEL CURSO DE FISIOLOGIA")
        assert nombre == "HUGO PARDO RUIZ - POSESION SIN NUMERO - PROFESOR DE FISIOLOGIA"
        con_numero = nombre_de_la_posesion("HUGO PARDO RUIZ", "POSESION DEL CARGO DE PRACTICANTE EXTERNO", numero="168")
        assert con_numero == "HUGO PARDO RUIZ - POSESION No. 168 - PRACTICANTE EXTERNO"

    def test_cada_bloque_vacio_lo_dice(self) -> None:
        assert nombre_de_la_posesion(None, "DILIGENCIA DE POSESION") == f"{NOMBRE_ILEGIBLE} - POSESION SIN NUMERO - {CARGO_ILEGIBLE}"

    def test_la_diligencia_en_blanco_no_es_de_nadie(self) -> None:
        nombre = nombre_de_la_posesion(None, "POSESION DEL CARGO DE MIEMBRO DEL JURADO SIN DILIGENCIAR", numero="5", en_blanco=True)
        assert nombre == "SIN DILIGENCIAR - POSESION No. 5 - MIEMBRO DEL JURADO"

    def test_la_fila_del_fuid_y_el_pdf_salen_con_el_esqueleto(self) -> None:
        fila = _fila(nombre="HUGO PARDO RUIZ", titulo="POSESION DEL CARGO DE PORTERO DE LA FACULTAD", fecha="30-06-1928")
        assert asunto_del_acta_de_grado(fila) == "HUGO PARDO RUIZ - POSESION SIN NUMERO - PORTERO"

    def test_sin_persona_la_estructura_no_se_corre(self) -> None:
        fila = _fila(nombre=None, titulo="POSESION DEL CARGO DE PROFESOR", fecha="21-09-1925")
        assert asunto_del_acta_de_grado(fila) == f"{NOMBRE_ILEGIBLE} - POSESION SIN NUMERO - PROFESOR"

    def test_sin_titulo_en_un_libro_de_posesiones(self) -> None:
        fila = _fila(nombre="HUGO PARDO RUIZ", titulo=None, fecha="02-01-1929")
        assert asunto_del_acta_de_grado(fila) == f"HUGO PARDO RUIZ - POSESION SIN NUMERO - {CARGO_ILEGIBLE}"

    def test_se_reconoce_el_esqueleto(self) -> None:
        assert es_nombre_de_posesion("HUGO PARDO - POSESION - PROFESOR - 04-08-1921")
        assert es_nombre_de_posesion("SIN DILIGENCIAR - POSESION No. 5 - MIEMBRO DEL JURADO - SIN FECHA")
        assert es_nombre_de_posesion("HUGO PARDO - POSESION No. 168 - PRACTICANTE EXTERNO")
        assert not es_nombre_de_posesion("HUGO PARDO - POSESION DEL CARGO DE PROFESOR")


class TestElAsuntoDeLaPosesionEnElFuid:
    """El operador, 2026-12-11: «Asunto: POSESION <persona> CARGO <cargo>; desde: No. de diligencia; hasta: cédula»."""

    def test_el_asunto_sale_del_nombre_de_su_pdf(self) -> None:
        nombre = "PEDRO PEREZ - POSESION No. 1 - PREPARADOR DE BACTERIOLOGIA"
        assert asunto_de_la_posesion(nombre) == "POSESION PEDRO PEREZ CARGO PREPARADOR DE BACTERIOLOGIA"
        assert asunto_de_la_posesion(f"{NOMBRE_ILEGIBLE} - POSESION - {CARGO_ILEGIBLE}") == (
            # Sin «CARGO CARGO ILEGIBLE» desde el 2026-12-15.
            f"POSESION {NOMBRE_ILEGIBLE} CARGO ILEGIBLE"
        )
        assert asunto_de_la_posesion("SIN DILIGENCIAR - POSESION No. 5 - MIEMBRO DEL JURADO") == "POSESION SIN DILIGENCIAR"
        assert asunto_de_la_posesion("PEDRO PEREZ - POSESION No. 2 - PORTERO - ANULADA") == (
            "POSESION PEDRO PEREZ CARGO PORTERO ANULADA"
        )

    def test_la_fila_del_fuid_lleva_la_diligencia_y_la_cedula(self) -> None:
        from resolutions.adapters.fuid_actas_de_grado import fila_del_fuid

        # Persona y cédula inventadas.
        fila = _fila(
            nombre="PEDRO PEREZ",
            titulo="POSESION DEL CARGO DE PREPARADOR DE BACTERIOLOGIA",
            numero="1",
            cedula="1234567",
            fecha="22-04-1947",
            archivo_generado="01_PEDRO PEREZ - POSESION No. 1 - PREPARADOR DE BACTERIOLOGIA.pdf",
        )
        en_el_fuid = fila_del_fuid(fila)
        assert en_el_fuid.asunto == "POSESION PEDRO PEREZ CARGO PREPARADOR DE BACTERIOLOGIA"
        assert (en_el_fuid.consecutivo_inicial, en_el_fuid.consecutivo_final) == ("1", "1234567")
        assert en_el_fuid.fecha_inicial == en_el_fuid.fecha_final == "22/04/1947"
        # Lo que el papel no trae, vacío: ningún número inventado (la entrega lo escribe «N/A»).
        sin_datos = fila_del_fuid({**fila, "numero": None, "cedula": None})
        assert (sin_datos.consecutivo_inicial, sin_datos.consecutivo_final) == ("", "")
        # La entrega no le pone delante ni detrás nada: no es un nombre de PDF.
        from resolutions.adapters.fuid_de_la_entrega import filas_del_fuid

        (entregada,) = filas_del_fuid([{**fila, "tipo": "ACTA DE GRADO"}])
        assert entregada.asunto == "POSESION PEDRO PEREZ CARGO PREPARADOR DE BACTERIOLOGIA"


class TestElEstandarMideElEsqueleto:
    def test_cumple_con_todos_sus_bloques(self) -> None:
        nombre = "HUGO PARDO RUIZ - POSESION - PROFESOR TITULAR DE FISIOLOGIA - 04-08-1921"
        assert fuera_del_estandar(nombre, tipo="DILIGENCIA DE POSESION") is None
        assert faltas_del_nombre(nombre, de_grado=True, tipo="DILIGENCIA DE POSESION", anios=(1921, 1936)) == []
        assert faltas_del_archivo(f"01_{nombre}.pdf", de_la_universidad=True) == []

    def test_el_bloque_vacio_va_a_revision_con_su_motivo(self) -> None:
        reglas = {f.regla for f in faltas_del_nombre(f"{NOMBRE_ILEGIBLE} - POSESION - PROFESOR - 21-09-1925", de_grado=True)}
        assert reglas == {SIN_ALUMNO}
        reglas = {f.regla for f in faltas_del_nombre(f"HUGO PARDO - POSESION - PROFESOR - {SIN_FECHA}", de_grado=True)}
        assert reglas == {SIN_FECHA_EN_EL_NOMBRE}

    def test_sin_persona_ni_dia_nada_lo_distingue(self) -> None:
        nombre = f"{NOMBRE_ILEGIBLE} - POSESION - {CARGO_ILEGIBLE} - {SIN_FECHA}"
        assert GENERICO in {f.regla for f in faltas_del_nombre(nombre, de_grado=True)}

    def test_sin_fecha_la_distinguen_la_persona_o_el_numero(self) -> None:
        assert GENERICO in {f.regla for f in faltas_del_nombre(f"{NOMBRE_ILEGIBLE} - POSESION - PROFESOR", de_grado=True)}
        assert GENERICO not in {f.regla for f in faltas_del_nombre(f"{NOMBRE_ILEGIBLE} - POSESION No. 7 - PROFESOR", de_grado=True)}
        assert faltas_del_nombre("HUGO PARDO RUIZ - POSESION No. 7 - PROFESOR", de_grado=True) == []

    def test_la_fecha_fuera_de_los_anios_del_libro(self) -> None:
        reglas = {f.regla for f in faltas_del_nombre("HUGO PARDO - POSESION - PROFESOR - 21-05-1962", de_grado=True, anios=(1921, 1936))}
        assert "fecha fuera del libro" in reglas


class TestElRenglonDeQuienEnElManuscrito:
    """Lo que el OCR deja del renglón de quien toma posesión (UPD3859675, 2026-12-10)."""

    def _nombre(self, quien: str) -> str | None:
        texto = f"En Cartagena, a 3 de mayo de 1930, se presentó al Despacho de la Rectoría {quien} de tomar posesión del cargo de Profesor"
        return jurado_o_posesion(texto).nombre

    def test_los_tratamientos_abreviados_y_seguidos(self) -> None:
        assert self._nombre("el Pr. Dr. Hugo Pardo Ruiz, con el objeto") == "HUGO PARDO RUIZ"
        assert self._nombre("el Pbro. Sr. J. Hugo de Pardillo con el fin") == "HUGO DE PARDILLO"
        assert self._nombre("el señor profesor Dr. Hugo Pardo Ruiz, con el fin") == "HUGO PARDO RUIZ"

    def test_la_letra_suelta_y_el_al_del_lector(self) -> None:
        assert self._nombre("el S. Dr. Hugo Pardo Ruiz con el fin") == "HUGO PARDO RUIZ"
        assert self._nombre("al Sr. Hugo Pardo G. con el fin") == "HUGO PARDO"

    def test_las_frases_deformadas(self) -> None:
        assert self._nombre("el Dr Hugo Pardo Ruiz, con el oficio") == "HUGO PARDO RUIZ"
        assert self._nombre("el señor Hugo S. Pardillo por el fin") == "HUGO PARDILLO"

    def test_las_iniciales_del_segundo_apellido(self) -> None:
        assert self._nombre("el Sr Hugo Benito Pardo y D., con el fin") == "HUGO BENITO PARDO"

    def test_la_persona_despues_del_cargo(self) -> None:
        texto = (
            "se presentó al Despacho del Rectorado de la Facultad con el fin de tomar posesión del cargo de "
            "Preparador de Química el señor Hugo F. Pardo S., para el cual fue nombrado"
        )
        assert jurado_o_posesion(texto).nombre == "HUGO PARDO"

    def test_los_alumnos_que_toman_posesion(self) -> None:
        texto = (
            "se presentaron al Despacho de la Rectoría los tres alumnos Hugo E. Pardo A., Tomas A. Lara S. y "
            "Luis R. Pino, con el fin de tomar posesión de los cargos de Practicantes"
        )
        hallada = jurado_o_posesion(texto)
        assert hallada.nombre == "HUGO PARDO"
        assert hallada.otros == ("TOMAS LARA", "LUIS PINO")


class TestElCargoComoLoDiceElPapel:
    def _cargo(self, frase: str) -> str | None:
        texto = f"se presentó al Despacho el Sr. Hugo Pardo Ruiz, con el fin de {frase}. El Rector le recibió el juramento."
        return cargo_corto(jurado_o_posesion(texto).titulo)

    def test_las_variantes_de_la_frase(self) -> None:
        assert self._cargo("tomar posesión del cargo Profesor de Anatomía, para el cual") == "PROFESOR DE ANATOMIA"
        assert self._cargo("tomar posesión de Profesor interino de Patología, para el cual") == "PROFESOR INTERINO DE PATOLOGIA"
        assert self._cargo("tomar posesión del cargo, en propiedad, de Preparador de Química, para") == "PREPARADOR DE QUIMICA"
        assert self._cargo("tomar cargo, en interinidad, de Profesor de Botánica para que fue") == "PROFESOR DE BOTANICA"
        assert self._cargo("posesionarse en propiedad del curso de Ginecología para el que") == "CURSO DE GINECOLOGIA"

    def test_los_cargos_del_libro(self) -> None:
        for cargo in ("Pasante", "Anestesista", "Prosector", "Vigilante", "Sirviente", "Suplente"):
            assert self._cargo(f"tomar posesión del cargo de {cargo} del Anfiteatro, para el cual") == f"{cargo.upper()} DEL ANFITEATRO"

    def test_el_cargo_largo_con_cifras_y_abreviado(self) -> None:
        assert self._cargo("tomar posesión del cargo de Prosector de los cursos de Anatomía 1 y 2 (en propiedad)") == (
            "PROSECTOR DE ANATOMIA 1 Y 2"
        )
        assert self._cargo("tomar posesión del cargo de Practicante Externo del H. Santa Clara para el cual") == (
            "PRACTICANTE EXTERNO DEL HOSPITAL SANTA CLARA"
        )
