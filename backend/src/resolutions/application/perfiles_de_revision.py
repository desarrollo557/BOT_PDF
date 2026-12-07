"""Los patrones de cada habilidad, en un solo sitio: con ellos revisan el agente y la auditoría.

Lo pidió el operador el 2026-11-05: «centralizar el agente de revisión y el de
auditoría, estandarizarlos para todas las habilidades, ya que nos guiaremos del
margen de error, y cada habilidad tiene sus patrones: allí sabremos cómo crear
el margen de error».

Un **perfil** por habilidad dice lo que el agente necesita saber de su papel:

- sus **reglas**, dichas a la IA en pocas líneas, que mandan sobre lo que la IA
  crea ver;
- si va **una persona por PDF** -- dos cédulas en un PDF son dos personas --;
- si el agente **corrige** al procesar o sólo **señala**: corrige sólo la
  habilidad que sabe volver a nombrar y fechar lo que se mueve (la caja de
  correspondencia); en las demás el nombre y la fila del FUID salen de leer
  cada documento, y mover una hoja los dejaría mal. En todas, lo que sale del
  margen lo decide la IA si se eligió «OCR + IA»: donde no se corrige, lo que
  la IA confirma como error va a revisión con su cita, y lo que desmiente no;
- lo que **cruza por regla** -- la Habeas Data y las piezas del acuerdo de
  pago, lejos de su documento a propósito --;
- su **margen de error aceptable**, contra el que la auditoría juzga la muestra;
- los **datos que espera** de cada documento (2026-11-06): de una historia, el
  nombre, la cédula -- o la tarjeta, o la libreta militar --, el código y las
  fechas extremas (``integridad_de_los_datos``); de una nómina, el nombre, la
  cédula si su hoja la trae y las fechas extremas.

El revisor de cortes al procesar (``revisor_de_cortes``) y la auditoría de cierre
(``auditoria_de_la_entrega``) los leen de aquí: una habilidad nueva se revisa y
se audita con sólo añadir su perfil.
"""

from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from ..domain.auditoria import MARGEN_ACEPTABLE
from ..domain.datos_esperados import (
    CAMPOS_DE_UNA_HISTORIA,
    IDENTIFICACION,
    DatosDeUnaHistoria,
    Hallazgo,
    cifras,
    plano,
    revisar_entre_documentos,
    revisar_una_historia,
)
from ..domain.historia_academica import HISTORIA_ACADEMICA
from ..domain.revision_de_nombres import (
    A_MANO,
    A_MAQUINA,
    APELLIDOS_PRIMERO,
    MIXTA,
    NOMBRES_PRIMERO,
    ReglaDelNombre,
)
from .fuid import FuidRow
from .integridad_de_los_datos import (
    DE_UNA_HISTORIA,
    DE_UNA_NOMINA,
    DatosEsperados,
    historia_de_la_fila,
)
from .revisor_de_cortes import REGLAS_DE_LA_CORRESPONDENCIA, Patrones


@dataclass(frozen=True, slots=True)
class PerfilDeRevision:
    """Lo que el agente revisor y la auditoría saben del papel de una habilidad."""

    clave: str
    nombre: str
    reglas: str
    una_persona_por_pdf: bool = False
    #: Si el agente corrige al procesar; si no, señala y no le pregunta a la IA.
    corrige: bool = False
    #: Si las piezas del acuerdo de pago y la Habeas Data cruzan por regla.
    cruces_del_acuerdo: bool = False
    #: El error que se acepta en una corrida de esta habilidad.
    margen_aceptable: float = MARGEN_ACEPTABLE
    #: Cómo se la nombra en la constancia, el informe o la petición.
    alias: tuple[str, ...] = field(default=())
    #: Los datos que se esperan de cada documento -- el nombre, la cédula, las
    #: fechas extremas --, que el agente revisa al procesar y la auditoría
    #: contra el FUID entregado (2026-11-06). ``None``: sólo se revisan los cortes.
    datos: DatosEsperados | None = None
    #: Qué fecha del papel es la inicial y la final de un documento de esta
    #: habilidad (``domain/fechas_extremas.REGLAS``): la del revisor de fechas
    #: de los dos agentes (el operador, 2026-11-10: «estar muy seguro de cada
    #: fecha en cada documento, sin importar la habilidad»).
    regla_de_fechas: str = "extremos"
    #: Cómo es el nombre de la persona en su papel -- dónde está escrito, en qué
    #: orden, a mano o a máquina --: la del revisor de nombres, el gemelo del de
    #: fechas (el operador, 2026-11-17: «centralizarlas y conectarlas a todas las
    #: habilidades»). ``None``: la habilidad no tiene una persona por documento.
    regla_del_nombre: ReglaDelNombre | None = None

    @property
    def margen(self) -> float:
        """El margen aceptable, o el de ``BOTPDF_MARGEN_ACEPTABLE_<CLAVE>`` (en por ciento)."""
        variable = "BOTPDF_MARGEN_ACEPTABLE_" + self.clave.upper().replace("-", "_")
        for nombre in (variable, "BOTPDF_MARGEN_ACEPTABLE"):
            try:
                valor = float(os.environ.get(nombre, "").replace(",", ".")) / 100
            except ValueError:
                continue
            if 0 < valor < 1:
                return valor
        return self.margen_aceptable

    def patrones(self, textos: Mapping[int, str], **de_la_ruta) -> Patrones:
        """Los patrones de esta habilidad para un PDF, con lo que la ruta sepa además.

        ``de_la_ruta`` son los que sólo sabe quien procesa -- las hojas que
        abren por una regla, las fijas, los cruces que ya calculó -- y ganan
        sobre los del perfil. Sin ellos -- la auditoría, que no ve las reglas
        de la corrida -- los cruces salen del título de cada hoja.
        """
        valores: dict[str, object] = {
            "una_persona_por_pdf": self.una_persona_por_pdf,
            "puede_mover": self.corrige,
            "puede_partir": self.corrige,
            "reglas": self.reglas,
        }
        if self.cruces_del_acuerdo and "cruces" not in de_la_ruta:
            valores["cruces"] = _cruces_del_acuerdo(textos)
        valores.update(de_la_ruta)
        return Patrones(**valores)

    def as_dict(self) -> dict[str, object]:
        """Lo que el informe y la pantalla dicen del perfil con que se revisó."""
        return {
            "clave": self.clave,
            "nombre": self.nombre,
            "una_persona_por_pdf": self.una_persona_por_pdf,
            "corrige": self.corrige,
            "margen_aceptable": self.margen,
            "datos": list(self.datos.campos) if self.datos else [],
            "regla_de_fechas": self.regla_de_fechas,
            "nombre_de_persona": self.regla_del_nombre.escritura if self.regla_del_nombre else None,
        }


def _cruces_del_acuerdo(textos: Mapping[int, str]) -> frozenset[int]:
    """Las hojas que por su propio título son piezas del acuerdo de pago o su Habeas Data."""
    from ..domain.asunto_del_documento import (
        CONSTANCIA_DE_RECLAMACION,
        LEY_HABEAS_DATA,
        PIEZAS_DEL_ACUERDO,
        formulario_que_abre,
        titulo_del_documento,
    )
    from ..domain.tramites import es_cedula
    from .anexos_declarados import clase_de_soporte

    def soporte_tras_la_constancia(pagina: int, texto: str) -> bool:
        # La constancia va sola (el operador, 2026-11-20): la cédula o la
        # factura que la sigue pasa al documento siguiente del cliente, aunque
        # otra constancia quede de por medio (1000265, UPD3102729 pág. 4).
        return (clase_de_soporte(texto) is not None or es_cedula(texto)) and formulario_que_abre(
            textos.get(pagina - 1, "") or ""
        ) == CONSTANCIA_DE_RECLAMACION

    return frozenset(
        pagina
        for pagina, texto in textos.items()
        if titulo_del_documento(texto or "") in (*PIEZAS_DEL_ACUERDO, LEY_HABEAS_DATA)
        or soporte_tras_la_constancia(pagina, texto or "")
    )


# -- los datos de un libro de calificaciones (2026-11-27) ----------------------------------
#
# Un alumno por PDF, con su nombre, su código, el primer y el último año de sus
# notas y la cédula **si su hoja la trae**: el record académico de 1998 en
# adelante la imprime («C.C. # 73.141.230»); la constancia de 1995-1997 no. La
# lista de la promoción lleva su PDF y su fila, pero no es de nadie.

#: El asunto de la lista en el FUID y su PDF: «LISTA DE ALUMNOS X SEMESTRE…», «PROMOCION 20-12-1996».
_DE_LA_LISTA = ("LISTA-DE-ALUMNOS", "PROMOCION")


def _anio(valor: object) -> int | None:
    hallado = re.search(r"\b(1[89]\d\d|20\d\d)\b", str(valor or ""))
    return int(hallado.group(1)) if hallado else None


def calificaciones_de_la_fila(fila: Mapping[str, object]) -> DatosDeUnaHistoria | None:
    """Los datos de un alumno tal como salieron de leer su libro; ``None`` si la fila no es de un alumno."""
    from ..domain.calificaciones import CALIFICACIONES

    if fila.get("tipo") != CALIFICACIONES:
        return None
    # Los mismos campos que la fila de una historia: el nombre, la cédula, el
    # código y los años de sus notas.
    return historia_de_la_fila({**fila, "tipo": HISTORIA_ACADEMICA})


def calificaciones_del_fuid(fila: FuidRow) -> DatosDeUnaHistoria | None:
    """Los datos de un alumno tal como quedaron en el FUID, con el estándar de la Universidad.

    El asunto es «NOMBRE - ESPECIALIDAD»; el consecutivo inicial, el código del
    estudiante, y el final, la cédula o «N/A». La fila de la lista no es de nadie.
    """
    asunto = " ".join((fila.asunto or "").split())
    if not asunto or plano(asunto).startswith(_DE_LA_LISTA):
        return None
    nombre = asunto.rpartition(" - ")[0] or asunto
    return DatosDeUnaHistoria(
        nombre=nombre,
        identificacion=cifras(str(fila.consecutivo_final)) or None,
        codigo=cifras(str(fila.consecutivo_inicial)) or None,
        anio_inicial=_anio(fila.fecha_inicial),
        anio_final=_anio(fila.fecha_final),
    )


def _revisar_unas_calificaciones(datos: DatosDeUnaHistoria) -> list[Hallazgo]:
    """Lo de una historia, salvo que falte la cédula: la constancia de 1995-1997 no la trae."""
    hallazgos = revisar_una_historia(datos, este_anio=date.today().year)
    if not cifras(datos.identificacion):
        hallazgos = [hallazgo for hallazgo in hallazgos if hallazgo.campo != IDENTIFICACION]
    return hallazgos


def _sin_datos_de_calificaciones(pdf: str) -> bool:
    """El PDF de la lista de la promoción: lleva su fila pero no es de un alumno."""
    base = re.sub(r"^\d{1,4}_", "", pdf.replace("\\", "/").rsplit("/", 1)[-1])
    # «SIN-FICHA», con guiones o, desde el 2026-11-28, con espacios.
    return plano(base).startswith(_DE_LA_LISTA) or "SIN-FICHA" in plano(base)


#: Lo que se espera de un alumno de un libro de calificaciones: nombre, código,
#: años de sus notas y la cédula si su hoja la trae.
DE_UNAS_CALIFICACIONES = DatosEsperados(
    campos=CAMPOS_DE_UNA_HISTORIA,
    de_la_fila=calificaciones_de_la_fila,
    del_fuid=calificaciones_del_fuid,
    revisar=_revisar_unas_calificaciones,
    entre_documentos=revisar_entre_documentos,
    sin_datos=_sin_datos_de_calificaciones,
)


PERFILES: tuple[PerfilDeRevision, ...] = (
    PerfilDeRevision(
        clave="correspondencia",
        # La de su hoja principal, como la fecha el bot (2026-11-11).
        regla_de_fechas="estructura",
        nombre="Caja de correspondencia",
        reglas=REGLAS_DE_LA_CORRESPONDENCIA,
        corrige=True,
        cruces_del_acuerdo=True,
        alias=("caja de correspondencia", "correspondencia", "segment"),
    ),
    PerfilDeRevision(
        clave="diplomas",
        regla_de_fechas="extremos",
        nombre="Libro de diplomas",
        reglas=(
            "Libro de registro de diplomas: cada diploma es de un graduado. El encabezado impreso abre un diploma; "
            "la cara vacía o el reverso van con el de delante. Dos cédulas o dos nombres distintos son dos graduados."
        ),
        una_persona_por_pdf=True,
        alias=("libro de diplomas", "diploma", "diplomas", "registro de diplomas"),
        # «Atención a que el señor…»: a máquina o a mano, nombres primero, en la
        # mitad de arriba de la cara (el mosaico de nombres lo ancla ahí).
        regla_del_nombre=ReglaDelNombre(orden=NOMBRES_PRIMERO, escritura=MIXTA, zonas=((0.1, 0.7),)),
    ),
    PerfilDeRevision(
        clave="actas-de-grado",
        regla_de_fechas="grado",
        nombre="Actas de grado",
        # La auditoría de cierre sólo sabe la habilidad, no si el libro era de
        # actas colectivas: la regla dice la excepción para que la IA no la dé
        # por error (UPD3859802, 2026-11-12). Al procesar, el libro colectivo
        # se revisa con ``REGLAS_DEL_LIBRO_COLECTIVO`` y sin una persona por PDF.
        reglas=(
            "Libro de actas de grado: una por graduado, con su número de acta, su nombre, su título y su cédula. "
            "La hoja con el encabezado del acta abre; lo que sigue sin encabezado es de la misma. "
            "Dos graduados distintos nunca van en el mismo PDF, salvo el acta colectiva («Acta de Grado Nº A a B», "
            "o la que gradúa a una lista numerada de estudiantes), que lleva a todos sus graduados en un PDF."
        ),
        una_persona_por_pdf=True,
        alias=("actas de grado", "acta de grado", "acta"),
        # «Al estudiante … portador»: a máquina en las modernas y a mano en las
        # de 1988 a 2012, a media hoja (``_franja_del_nombre``, del 20 al 70 %).
        regla_del_nombre=ReglaDelNombre(orden=NOMBRES_PRIMERO, escritura=MIXTA, zonas=((0.2, 0.7),)),
    ),
    PerfilDeRevision(
        clave="actas-de-consejo",
        regla_de_fechas="sesion",
        nombre="Actas de consejo",
        reglas=(
            "Libro de actas de consejo: un PDF por sesión, con su portada separadora, su citación, su asistencia, "
            "su acta y sus anexos. La portada o la citación de otra sesión abre la siguiente; lo que sigue a un "
            "acta sin portada nueva es suyo."
        ),
        alias=("actas de consejo", "acta de consejo", "acta-consejo"),
    ),
    PerfilDeRevision(
        clave="historias",
        regla_de_fechas="anios",
        nombre="Historias académicas",
        reglas=(
            "Historias académicas: un expediente por estudiante. Su ficha abre; las notas, certificados y "
            "recibos que siguen son suyos hasta la ficha de otro estudiante. Dos estudiantes nunca van juntos."
        ),
        una_persona_por_pdf=True,
        alias=("historias academicas", "historia academica", "historia-academica", "historias"),
        datos=DE_UNA_HISTORIA,
        # Escrito a mano en el renglón «Nombre del estudiante», arriba de la
        # ficha, y otra vez al pie de la hoja de notas que la sigue.
        regla_del_nombre=ReglaDelNombre(
            orden=APELLIDOS_PRIMERO, escritura=A_MANO, zonas=((0.02, 0.26),), zonas_de_la_siguiente=((0.86, 1.0),)
        ),
    ),
    PerfilDeRevision(
        # 2026-11-27, «8. ACTA 9 FACULTAD DE ODONTOLOGIA CALIFICACIONES 3194 -
        # 3198»: lo parte la habilidad de las historias, y su informe dice
        # «Calificaciones» (``api/indices.habilidad_del_proceso``).
        clave="calificaciones",
        regla_de_fechas="anios",
        nombre="Calificaciones",
        reglas=(
            "Libro de calificaciones de una promoción: la lista de sus alumnos abre el libro y va en su PDF. "
            "Después, dos hojas por alumno en el orden de la lista: la constancia «HACE CONSTAR Que …» con su "
            "«Continuación calificaciones de …», o el record académico con su hoja de asignaturas. La constancia "
            "o el record abren un alumno; la continuación, las asignaturas y los anexos que lo nombran (su "
            "cédula, sus cartas) son suyos. Dos alumnos nunca van en el mismo PDF."
        ),
        una_persona_por_pdf=True,
        alias=("calificaciones", "libro de calificaciones", "libros de calificaciones"),
        datos=DE_UNAS_CALIFICACIONES,
        # Arriba de la hoja: a máquina en el record («Nombre del Estudiante») y
        # en la continuación; a mano sobre la raya de la constancia de 1995.
        regla_del_nombre=ReglaDelNombre(orden=NOMBRES_PRIMERO, escritura=MIXTA, zonas=((0.05, 0.4),)),
    ),
    PerfilDeRevision(
        clave="nominas",
        regla_de_fechas="anios",
        nombre="Nóminas",
        reglas=(
            "Libro de nómina de la Universidad: una tarjeta u hoja por persona, y la misma persona en hojas "
            "seguidas va junta (la segunda tarjeta repite el nombre sin la cédula); dos cédulas distintas son "
            "dos personas. Las relaciones de empleados van en un paquete mientras dicen la misma fecha, los "
            "comprobantes por mes de pago, y el hablador «LISTADO DE NOMINA PERSONAL AÑO …» abre su año."
        ),
        # Un listado trae cientos de empleados con su cédula: no es una persona por PDF.
        alias=("nominas", "nomina", "libros de nomina", "libro de nomina"),
        datos=DE_UNA_NOMINA,
        # Escrito a mano en la cabecera de cada tarjeta u hoja de la persona
        # (``BANDA_DE_LA_TARJETA``, ``BANDA_DE_LA_HOJA`` de ``api/worker/nominas.py``).
        regla_del_nombre=ReglaDelNombre(orden=APELLIDOS_PRIMERO, escritura=A_MANO, zonas=((0.0, 0.17),)),
    ),
    PerfilDeRevision(
        clave="certificados",
        regla_de_fechas="firma",
        nombre="Certificados de tiempo de servicio",
        reglas=(
            "Libro de certificados de tiempo de servicio: un PDF por certificado, que es su número. Su segunda "
            "hoja («VIENEN», «HOJA Nº 2») y sus borradores, con el mismo número, van con él; la carta con que se "
            "pidió, las hojas de cálculo a mano, los recibos y las copias que siguen son sus anexos. Un número "
            "nuevo abre otro certificado."
        ),
        # Sus anexos -- recibos, cartas, copias -- traen otros números, y la capa
        # del escáner es basura: la persona la vigila el agente de los datos.
        alias=("certificados de tiempo de servicio", "certificado de tiempo de servicio", "certificado-tiempo"),
        datos=DE_UNA_NOMINA,
        # A máquina, en el cuerpo del certificado: «certifica que el señor…».
        regla_del_nombre=ReglaDelNombre(orden=NOMBRES_PRIMERO, escritura=A_MAQUINA, zonas=((0.05, 0.6),)),
    ),
    PerfilDeRevision(
        clave="matriculas",
        regla_de_fechas="anios",
        nombre="Legajo de matrículas",
        reglas=(
            "Legajo de matrículas: un expediente por persona, abierto por su carátula. Lo que sigue sin "
            "carátula nueva es suyo. Dos cédulas o dos nombres distintos son dos personas."
        ),
        una_persona_por_pdf=True,
        alias=("legajo de matriculas", "matricula", "matriculas"),
        # Las casillas APELLIDOS y NOMBRES de la carátula, arriba.
        regla_del_nombre=ReglaDelNombre(orden=APELLIDOS_PRIMERO, escritura=A_MAQUINA, zonas=((0.05, 0.45),)),
    ),
    PerfilDeRevision(
        clave="resoluciones",
        regla_de_fechas="expedicion",
        nombre="Legajo de resoluciones",
        reglas=(
            "Legajo de resoluciones: un PDF por resolución. Su número impreso en el encabezado abre; sus "
            "considerandos y su RESUELVE siguen; la copia de otra resolución que trae va dentro de ella."
        ),
        alias=("legajo de resoluciones", "resolucion", "resoluciones"),
    ),
    PerfilDeRevision(
        clave="kingspan",
        regla_de_fechas="extremos",
        nombre="Kingspan",
        reglas=(
            "Inventario de Kingspan: un PDF por documento de la serie (001-XX-NNNNNNNN), con las facturas y "
            "causaciones grapadas detrás; lo que hay antes del primero, la portada, va con el primero."
        ),
        alias=("kingspan",),
    ),
    PerfilDeRevision(
        clave="archivos-separados",
        regla_de_fechas="extremos",
        nombre="Archivos ya separados",
        reglas="PDF que ya son un documento cada uno: no se dividen.",
        alias=("archivos ya separados", "inventory", "inventario"),
    ),
)

#: Las del libro de actas colectivas manuscrito (Odontología, UPD3859802,
#: 2026-11-12): un PDF por acta con toda su promoción. Las dice el revisor al
#: procesarlo, con una persona por PDF apagada.
REGLAS_DEL_LIBRO_COLECTIVO = (
    "Libro manuscrito de actas de grado colectivas: un PDF por acta, y cada acta gradúa a varios estudiantes "
    "(«Acta de Grado Nº 05408120 a 05408124», con su lista numerada de nombres y cédulas), así que varias "
    "cédulas en un PDF son su promoción y no un error. Un acta abre en su encabezado o en «En la ciudad de "
    "…», aunque sea a mitad de hoja; la hoja en que acaba una y empieza la siguiente va con la que empieza. La "
    "lista y las firmas que siguen son de la misma acta."
)

#: El de lo que no se reconoce: los patrones de cualquier papel.
GENERICO = PerfilDeRevision(clave="generico", nombre="Sin habilidad reconocida", reglas="")

#: Las habilidades del papel de la Universidad de Cartagena: las que nombran
#: cada PDF con lo que lo distingue y nunca con un nombre simple (el operador,
#: 2026-11-28). La correspondencia de Afinia, Kingspan y Magangué tiene sus
#: propias reglas de nombre, con su RE y su NIC, y no entra.
HABILIDADES_DE_LA_UNIVERSIDAD = frozenset(
    {"diplomas", "actas-de-grado", "actas-de-consejo", "historias", "calificaciones", "nominas", "certificados", "resoluciones",
     # Las matrículas también son papel de la Universidad (el estándar de nombres, 2026-12-07).
     "matriculas"}
)


def _plano(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode()
    return " ".join(sin_tildes.lower().replace("_", " ").split())


def es_de_la_universidad(habilidad: str | None) -> bool:
    """Si la habilidad es de la Universidad de Cartagena (``HABILIDADES_DE_LA_UNIVERSIDAD``)."""
    return perfil_de(habilidad).clave in HABILIDADES_DE_LA_UNIVERSIDAD


def perfil_de(habilidad: str | None) -> PerfilDeRevision:
    """El perfil de una habilidad, por como la nombre la constancia, el informe o la petición."""
    buscado = _plano(habilidad or "")
    if not buscado:
        return GENERICO
    for perfil in PERFILES:
        if buscado == perfil.clave or buscado in (_plano(alias) for alias in perfil.alias):
            return perfil
    for perfil in PERFILES:
        if any(_plano(alias) in buscado for alias in perfil.alias if len(alias) > 6):
            return perfil
    return GENERICO
