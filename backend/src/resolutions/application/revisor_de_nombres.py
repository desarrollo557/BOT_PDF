"""El revisor de nombres: el nombre de la persona de cada documento, asegurado contra su papel.

El operador, 2026-11-17: «usar estas herramientas muy bien creadas para todas
las habilidades… centralizarlas y conectarlas a todas las habilidades». Es el
gemelo del revisor de fechas (``application/revisor_de_fechas.py``): una sola
pieza que usan todas las habilidades con persona, cada una con lo suyo -- de
dónde salen sus lecturas, cómo vuelve a mirar el renglón y qué imagen recorta
--, y la misma decisión para todas (``domain/revision_de_nombres.py``).

De lo barato a lo caro:

1. **Las lecturas votan** palabra por palabra; la lista de nombres conocidos y
   las palabras del padrón sólo desempatan (``nombre_por_consenso``).
2. **Lo dudoso se vuelve a mirar** con otro recorte y más zoom (``releer``, el
   de cada habilidad), y esa lectura vota también.
3. **La IA mira la imagen del renglón de cada persona** con todas sus lecturas
   y los candidatos del padrón al lado -- a todas, siempre, por decisión del
   operador (2026-11-17) --, y sólo se acepta una corrección de letras
   (``nombre_mirado``). Sin imagen, la IA de texto corrige comparando las
   lecturas lo que nada confirma.
4. **Lo que ni así se confirma** va a Revisión con todas sus lecturas, donde lo
   mira una persona con la imagen delante.

Entre la IA de texto y la Revisión, **el corrector de nombres** del
aprendizaje automático (2026-11-28, ``domain/modelo_de_nombres.py``), si hay
una versión adoptada: propone la palabra más probable para lo que se leyó, y
sólo se aplica si **otra lectura del mismo papel la trae tal cual** y con la
confianza por encima de su umbral. Nunca escribe lo que ningún lector vio, y
deja su rastro: «decidido por el modelo nombres v3 con confianza 0,93».

Antes que todo eso, **lo que el operador ya dio para esa cédula manda**, en
todas las habilidades (2026-11-28; hasta entonces sólo en las historias): la
persona del padrón que él corrigió o confirmó se reconoce por su cédula aunque
lo leído no se le parezca, y a esa persona no se le relee ni se le pregunta a
la IA -- no se paga lo que una persona ya miró --.

Medido en las fichas de Enfermería (UPD3859718, 29 contra el papel): de 16 a 25
nombres exactos.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Collection, Hashable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, replace

from ..domain.aprendizaje import libro_de
from ..domain.historia_medicina import NombreVotado, nombre_por_consenso
from ..domain.padron import CANDIDATOS_PARA_LA_IA, IndiceDelPadron, para_la_ia
from ..domain.revision_de_nombres import (
    A_REVISION,
    APELLIDO_REPARADO,
    CONFIRMADO,
    CORREGIDO,
    ESTADO_DE_LA_FILA,
    SIN_DATO,
    corregida_comparando,
    decidir_el_nombre,
    es_una_negativa,
)
from . import modelos_en_uso
from .control import Cancelled

logger = logging.getLogger(__name__)

#: La clave del informe donde queda lo que hizo el revisor de nombres en un trabajo.
CLAVE_DEL_INFORME = "revision_de_nombres"
#: Cuántas personas se le preguntan a la IA a la vez.
LECTORES = 4


@dataclass(frozen=True, slots=True)
class PorRevisar:
    """Una persona de un documento, con lo que se leyó de su nombre."""

    clave: Hashable
    lecturas: Sequence[str | None]
    cedula: str | None = None
    #: La imagen de donde está escrito su nombre, recortada al pedirla: sólo si hay IA.
    imagen: Callable[[], bytes | None] | None = None
    #: La página donde está escrito, para la cola de Revisión.
    pagina: int | None = None
    #: El nombre que ya votó la habilidad con su propio voto (las actas de
    #: grado, con ``consenso``): el revisor no lo vuelve a votar ni lo relee, y
    #: pone lo demás -- la IA que mira, el padrón, la decisión, la cola --.
    votado: NombreVotado | None = None
    #: De qué documento del padrón sale esta misma persona, si el padrón trae
    #: lo leído en su propio libro (el padrón por libro, 2026-11-28): su propia
    #: lectura no es candidata de sí misma.
    origen: str | None = None


@dataclass(frozen=True, slots=True)
class NombreRevisado:
    """Lo que el revisor decidió del nombre de una persona."""

    estado: str
    nombre: str | None
    #: Lo que se leyó antes de votar y corregir.
    leido: str | None
    lecturas: tuple[str, ...] = ()
    motivo: str | None = None
    #: Lo que contestó la IA mirando el renglón, tal cual.
    de_la_ia: str | None = None
    #: Las personas parecidas del padrón que se le mostraron a la IA.
    candidatos: tuple[str, ...] = ()
    pagina: int | None = None
    preguntado_a_la_ia: bool = False
    por_la_ia: bool = False
    #: El rastro del corrector de nombres, si fue él quien corrigió.
    por_el_modelo: str | None = None

    @property
    def cambio(self) -> bool:
        return bool(self.nombre and self.leido and self.nombre != self.leido)

    @property
    def detalle(self) -> dict:
        """Lo que la fila lleva para la pantalla de Revisión (``revision_del_nombre``)."""
        return {
            "estado": ESTADO_DE_LA_FILA.get(self.estado, self.estado),
            "pagina_de_la_ficha": self.pagina,
            "leido": self.leido,
            "lecturas": list(self.lecturas),
            **({"de_la_ia": self.de_la_ia} if self.de_la_ia is not None else {}),
            **({"padron": list(self.candidatos)} if self.candidatos else {}),
            **({"por_el_modelo": self.por_el_modelo} if self.por_el_modelo else {}),
            # La corrección de una regla, con cómo se hizo: la aprende sola la
            # memoria de lecturas al terminar el trabajo (2026-12-11).
            **({"regla": self.motivo} if self.motivo and self.motivo.startswith(APELLIDO_REPARADO) else {}),
        }


@dataclass
class _Estado:
    lecturas: list[str | None] = field(default_factory=list)


def revisar_los_nombres(
    personas: Sequence[PorRevisar],
    *,
    conocidas=(),
    padron: IndiceDelPadron | None = None,
    juez=None,
    corrector=None,
    releer: Callable[[list[Hashable]], Mapping[Hashable, Sequence[str]]] | None = None,
    a_revision: bool = True,
    control=None,
    lectores: int = LECTORES,
    documento: str = "",
    avance: Callable[[str, int, int], None] | None = None,
    por_los_apellidos: bool = False,
    vocabulario: Collection[str] | None = None,
) -> dict[Hashable, NombreRevisado]:
    """El nombre de cada persona, votado, vuelto a mirar si hace falta y mirado por la IA.

    Con ``por_los_apellidos`` los candidatos del padrón son los que traen sus
    apellidos (``IndiceDelPadron.con_sus_apellidos``), no el mismo estudiante:
    la segunda vuelta del libro, para el nombre de pila ilegible (2026-12-04).

    ``avance(que, hechos, total)`` dice por dónde va la IA que mira: con un
    libro colectivo de 2294 graduados son media hora de preguntas, y la
    pantalla mostraba «425 de 425» y parecía parada (2026-11-28). También la
    búsqueda de parecidos en el padrón («buscando parecidos en el padrón de»),
    que con 2281 graduados eran dos minutos callados.

    ``juez`` mira la imagen (``resumir(texto, imagen=)``); ``corrector`` compara
    lecturas en texto (``resumir(texto)``). ``releer`` es la otra mirada de la
    habilidad: de las claves dudosas, sus lecturas nuevas. Nada de esto tumba
    el trabajo: lo que falla queda votado. Cancelar sí corta.

    ``vocabulario``: los nombres y apellidos que existen, para reparar el
    apellido deformado en su «z» final -- «FERNANDER» --. Por omisión, la lista
    de nombres hispanos y las palabras del padrón; nunca lo leído en el propio
    libro, que se daría por bueno a sí mismo (2026-12-11).
    """
    if vocabulario is None:
        vocabulario = vocabulario_de_nombres(padron)
    lecturas = {persona.clave: list(persona.lecturas) for persona in personas}
    por_clave = {persona.clave: persona for persona in personas}
    votados = {
        clave: por_clave[clave].votado or nombre_por_consenso(lecturas[clave], conocidas) for clave in lecturas
    }
    # Lo que el operador ya dio para esa cédula: manda, y no se paga otra mirada.
    del_operador = _del_operador(personas, padron)

    # Lo que ya votó la habilidad no se vuelve a mirar aquí: lo hizo ella.
    dudosos = [
        clave
        for clave, votado in votados.items()
        if por_clave[clave].votado is None
        and (votado.sin_confirmar or not votado.nombre)
        and clave not in del_operador
    ]
    if dudosos and releer is not None:
        try:
            nuevas = releer(dudosos)
        except Cancelled:
            raise
        except Exception:  # noqa: BLE001 - sin la otra mirada queda lo votado
            logger.warning("no se pudo volver a mirar el nombre de %s", documento, exc_info=True)
            nuevas = {}
        for clave in dudosos:
            if suyas := [lectura for lectura in nuevas.get(clave, []) if lectura]:
                lecturas[clave].extend(suyas)
                votados[clave] = nombre_por_consenso(lecturas[clave], conocidas)

    candidatos: dict[Hashable, list] = {}
    if padron is not None and len(padron):
        # Con 2281 graduados de un libro colectivo esto eran unos 2 minutos sin
        # decir nada, y la pantalla pasaba a «parece bloqueado» (UPD3859802,
        # 2026-11-28): dice por dónde va, y atiende la cancelación al avisar.
        avisar = _Avisos(avance, documento)
        for hechos, (clave, votado) in enumerate(votados.items(), start=1):
            if avisar("buscando parecidos en el padrón de", hechos, len(votados)) and control is not None:
                control.check()
            persona = por_clave[clave]
            buscar = padron.con_sus_apellidos if por_los_apellidos else padron.parecidos
            suyos = [
                otra
                for otra in buscar(votado.nombre, CANDIDATOS_PARA_LA_IA + 1)
                if not (persona.origen and otra.documento == persona.origen)
            ][:CANDIDATOS_PARA_LA_IA]
            if (misma := padron.por_la_cedula(votado.nombre, persona.cedula)) is not None and misma not in suyos:
                suyos = [misma, *suyos]
            if suyos:
                candidatos[clave] = suyos

    a_mirar = [persona for persona in personas if persona.clave not in del_operador]
    respuestas = (
        _mirar(a_mirar, votados, lecturas, candidatos, juez, control, lectores, documento, avance=avance) if juez else {}
    )
    # La IA que dice no ver ningún nombre no opina sobre él: no lo confirma ni
    # lo desmiente (``es_una_negativa``, 2026-11-30). Su respuesta queda en el
    # detalle, para que se vea qué contestó.
    miradas = {clave: respuesta for clave, respuesta in respuestas.items() if not es_una_negativa(respuesta)}

    modelo = modelos_en_uso.activo("nombres")
    libro = libro_de(documento)
    revisados: dict[Hashable, NombreRevisado] = {}
    for clave, votado in votados.items():
        persona = por_clave[clave]
        suyas = lecturas[clave]
        corregida = None
        if (
            votado.nombre
            and clave not in miradas
            and clave not in del_operador
            and votado.sin_confirmar
            and corrector is not None
        ):
            todas = [votado.nombre, *[lectura for lectura in suyas if lectura != votado.nombre]]
            try:
                respuesta = corrector.resumir("\n".join(f"- {lectura}" for lectura in todas if lectura))
            except Cancelled:
                raise
            except Exception:  # noqa: BLE001 - sin la IA queda lo votado
                logger.warning("la IA no corrigió un nombre de %s", documento, exc_info=True)
            else:
                corregida = corregida_comparando(votado, respuesta, todas)
        nombres_de_candidatos = [persona_del_padron.nombre for persona_del_padron in candidatos.get(clave, [])]
        rastro = None
        if (
            modelo is not None
            and corregida is None
            and votado.nombre
            and votado.sin_confirmar
            and clave not in miradas
            and clave not in del_operador
        ):
            corregida, rastro = _corregido_por_el_modelo(modelo, votado.nombre, suyas, libro)
        decision = decidir_el_nombre(
            votado,
            suyas,
            mirada=miradas.get(clave),
            candidatos=nombres_de_candidatos,
            corregida=corregida,
            del_operador=del_operador.get(clave),
            a_revision=a_revision,
            vocabulario=vocabulario,
        )
        revisados[clave] = NombreRevisado(
            estado=decision.estado,
            nombre=decision.nombre,
            leido=votado.leido,
            lecturas=tuple(dict.fromkeys(lectura for lectura in suyas if lectura)),
            motivo=decision.motivo or rastro,
            de_la_ia=respuestas.get(clave),
            candidatos=tuple(nombres_de_candidatos),
            pagina=persona.pagina,
            preguntado_a_la_ia=clave in miradas or (corregida is not None and rastro is None),
            por_la_ia=decision.por_la_ia and rastro is None,
            por_el_modelo=rastro,
        )
    return revisados


def vocabulario_de_nombres(padron: IndiceDelPadron | None = None) -> frozenset[str]:
    """Los nombres y apellidos que existen: la lista de nombres hispanos y las palabras del padrón."""
    from .acta_consejo import nombres_conocidos

    palabras = set(nombres_conocidos())
    try:
        palabras |= set(getattr(padron, "palabras", None) or ())
    except Exception:  # noqa: BLE001 - sin padrón, la lista sola
        logger.debug("el padrón no dio sus palabras", exc_info=True)
    return frozenset(palabras)


def _corregido_por_el_modelo(
    modelo: modelos_en_uso.ModeloActivo, nombre: str, lecturas: Sequence[str | None], libro: str | None
) -> tuple[str | None, str | None]:
    """El nombre con las palabras que el corrector cambió y otra lectura sostiene, y su rastro; o ``(None, None)``."""
    try:
        corregido = modelo.modelo.corregir_nombre(nombre, [lectura for lectura in lecturas if lectura], libro)
    except Exception:  # noqa: BLE001 - un modelo que falla no corrige: queda lo votado
        logger.warning("el corrector de nombres falló; queda lo votado", exc_info=True)
        return None, None
    modelos_en_uso.contar_uso(modelo, decidio=corregido is not None)
    if corregido is None:
        return None, None
    cambios = ", ".join(f"«{leida}» → «{buena}»" for leida, buena in corregido.cambios)
    return corregido.nombre, f"{modelos_en_uso.rastro(modelo, corregido.confianza)} ({cambios}, sostenido por otra lectura)"


def _del_operador(personas: Sequence[PorRevisar], padron: IndiceDelPadron | None) -> dict[Hashable, str]:
    """El nombre que el operador corrigió o confirmó para la cédula de cada persona, por su clave.

    Por la cédula sola (``IndiceDelPadron.del_operador``): lo que una persona
    miró en el papel manda aunque lo leído no se le parezca. Lo decide
    ``decidir_el_nombre``, que lo deja a la vista si no se parece en nada.
    """
    if padron is None or not len(padron) or not hasattr(padron, "del_operador"):
        return {}
    suyos: dict[Hashable, str] = {}
    for persona in personas:
        if persona.cedula and (del_operador := padron.del_operador(persona.cedula)) is not None:
            suyos[persona.clave] = del_operador.nombre
    return suyos


def zona_para_mirar(source, pagina: int, regla, *, dpi: int = 200) -> bytes | None:
    """La primera zona de la regla del nombre en la hoja ``pagina``, en JPEG, para la IA que mira el nombre.

    Para los lectores de la aplicación (libros de diplomas, legajos de
    matrículas), que no ubican su renglón: la regla de su perfil dice en qué
    parte de la hoja escribe su papel el nombre.
    """
    from .ports import Band

    if regla is None or not regla.zonas:
        return None
    arriba, abajo = regla.zonas[0]
    try:
        return source.render(pagina, Band(0.0, arriba, 1.0, abajo), dpi, formato="jpeg")
    except TypeError:
        # Una fuente que no sabe de formatos: el PNG de siempre.
        return source.render(pagina, Band(0.0, arriba, 1.0, abajo), dpi)
    except Exception:  # noqa: BLE001 - sin imagen, el nombre queda como se leyó
        logger.debug("no se pudo recortar el nombre de la página %s", pagina, exc_info=True)
        return None


def de_la_habilidad(habilidad: str):
    """La regla del nombre del perfil de la habilidad; ``None`` si no tiene una persona por documento."""
    from .perfiles_de_revision import perfil_de

    try:
        return perfil_de(habilidad).regla_del_nombre
    except Exception:  # noqa: BLE001 - sin perfil, sin regla
        return None



def en_las_filas(filas: Sequence, revisados: Mapping[int, NombreRevisado]) -> list:
    """Las filas del FUID, cada una con el nombre revisado de la persona cuya página la abre.

    Para los lectores que escriben sus filas en el formato (``FuidRow``):
    libros de diplomas y legajos de matrículas. El nombre ya va en el asunto;
    esto deja además de quién es la fila y cómo se revisó su nombre, que es lo
    que la Revisión de nombres enseña y corrige (2026-11-17). ``revisados`` va
    por la página que abre a cada persona, como ``pagina_inicial``.
    """
    salida = []
    for fila in filas:
        revisado = revisados.get(getattr(fila, "pagina_inicial", None))
        salida.append(
            replace(fila, nombre=revisado.nombre, revision_del_nombre=revisado.detalle)
            if revisado is not None and revisado.nombre
            else fila
        )
    return salida

#: Cada cuántos segundos se dice por dónde va el revisor: la búsqueda en el
#: padrón y la IA que mira los nombres.
SEGUNDOS_ENTRE_AVISOS = 2.0


class _Avisos:
    """Dice por dónde va un paso del revisor, como mucho cada ``SEGUNDOS_ENTRE_AVISOS`` y siempre al terminar.

    Se llama desde el hilo que recorre: ``avance(que, hechos, total)`` llega
    desde ahí. Devuelve si tocaba avisar -- aunque no haya ``avance`` --, para
    que quien recorre aproveche ese momento para consultar el control.
    """

    def __init__(self, avance: Callable[[str, int, int], None] | None, documento: str) -> None:
        self._avance = avance
        self._documento = documento
        self._ultimo: float | None = None

    def __call__(self, que: str, hechos: int, total: int) -> bool:
        ahora = time.monotonic()
        if hechos < total and self._ultimo is not None and ahora - self._ultimo < SEGUNDOS_ENTRE_AVISOS:
            return False
        self._ultimo = ahora
        if self._avance is not None:
            try:
                self._avance(que, hechos, total)
            except Exception:  # noqa: BLE001 - el aviso nunca rompe la revisión
                logger.debug("no se pudo avisar del avance de los nombres de %s", self._documento, exc_info=True)
        return True


def _mirar(
    personas, votados, lecturas, candidatos, juez, control, lectores, documento, *, avance=None
) -> dict[Hashable, str]:
    """Lo que contesta la IA de cada persona, mirando su renglón con sus lecturas y sus candidatos al lado.

    Las imágenes se recortan de a una, en este hilo: el documento no se lee
    desde dos. Las preguntas van de a ``lectores``. Cada pocos segundos,
    ``avance`` dice cuántas lleva de cuántas, desde este hilo.
    """
    avisar = _Avisos(avance, documento)

    imagenes: dict[Hashable, bytes] = {}
    con_imagen = [persona for persona in personas if votados[persona.clave].nombre and persona.imagen is not None]
    for hechas, persona in enumerate(con_imagen, start=1):
        avisar("recortando el renglón de", hechas, len(con_imagen))
        if control is not None:
            control.check()
        try:
            imagen = persona.imagen()
        except Cancelled:
            raise
        except Exception:  # noqa: BLE001 - sin imagen, su nombre queda votado
            logger.debug("no se pudo recortar el nombre de %s en %s", persona.clave, documento, exc_info=True)
            imagen = None
        if imagen:
            imagenes[persona.clave] = imagen

    def preguntar(clave: Hashable) -> tuple[Hashable, str | None]:
        suyas = list(dict.fromkeys(lectura for lectura in [votados[clave].nombre, *lecturas[clave]] if lectura))
        texto = "\n".join(f"- {lectura}" for lectura in suyas)
        if pista := para_la_ia(candidatos.get(clave, []), next((p.cedula for p in personas if p.clave == clave), None)):
            texto = f"{texto}\n\n{pista}"
        try:
            return clave, juez.resumir(texto, imagen=imagenes[clave])
        except Cancelled:
            raise
        except Exception:  # noqa: BLE001 - sin el juez queda lo votado
            logger.warning("la IA no miró el nombre de %s en %s", clave, documento, exc_info=True)
            return clave, None

    if not imagenes:
        return {}
    respuestas: dict[Hashable, str | None] = {}
    with ThreadPoolExecutor(max_workers=max(1, lectores)) as pool:
        pendientes = [pool.submit(preguntar, clave) for clave in imagenes]
        for hechas, futuro in enumerate(as_completed(pendientes), start=1):
            clave, respuesta = futuro.result()
            respuestas[clave] = respuesta
            avisar("la IA mira el nombre de", hechas, len(pendientes))
    return {clave: respuesta for clave, respuesta in respuestas.items() if respuesta}


#: Cómo empieza en la cola de Revisión la duda que deja el revisor de nombres:
#: con esto la Revisión de nombres la saca al confirmar o corregir el nombre.
EN_LA_COLA = "revisor de nombres"

def anotar_en_el_informe(
    report: dict, revisados: Mapping[Hashable, NombreRevisado], documento: str, *, a_la_cola: bool = True
) -> None:
    """Lo que el revisor decidió de los nombres de un trabajo, en su informe: la misma forma en todas las habilidades.

    - las cuentas, en ``report["revision_de_nombres"]`` (la pantalla en vivo, el
      Excel de procesos y la auditoría);
    - un aviso con lo corregido y lo que va a Revisión, en ``notices``;
    - con ``a_la_cola``, lo que va a Revisión en ``review_queue`` con su página
      y su motivo (la habilidad que ya lleva sus dudas a la cola no lo pide).
    """
    resumen = report.setdefault(
        CLAVE_DEL_INFORME,
        {"revisados": 0, CONFIRMADO: 0, CORREGIDO: 0, A_REVISION: 0, SIN_DATO: 0, "preguntadas_a_la_ia": 0, "detalle": []},
    )
    corregidos = a_revision = 0
    for revisado in revisados.values():
        resumen["revisados"] += 1
        resumen[revisado.estado] = resumen.get(revisado.estado, 0) + 1
        resumen["preguntadas_a_la_ia"] += int(revisado.preguntado_a_la_ia)
        if revisado.estado in (CORREGIDO, A_REVISION):
            resumen["detalle"].append(
                {
                    "documento": documento,
                    "pagina": revisado.pagina,
                    "estado": revisado.estado,
                    "nombre": revisado.nombre,
                    "leido": revisado.leido,
                    **({"motivo": revisado.motivo} if revisado.motivo else {}),
                }
            )
        if revisado.estado == CORREGIDO:
            corregidos += 1
        if revisado.estado == A_REVISION:
            a_revision += 1
            if a_la_cola:
                report.setdefault("review_queue", []).append(
                    {"page": revisado.pagina or 1, "reason": f"{EN_LA_COLA}, {documento}: {revisado.motivo}"}
                )
    if corregidos or a_revision:
        partes = [
            *([f"{corregidos} corregidos"] if corregidos else []),
            *([f"{a_revision} a Revisión"] if a_revision else []),
        ]
        report.setdefault("notices", []).append(f"Nombres de {documento}: {', '.join(partes)}.")
