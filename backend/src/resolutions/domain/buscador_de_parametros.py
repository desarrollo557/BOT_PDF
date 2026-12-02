"""Buscar los parámetros de cualquier manuscrito en su índice probabilístico, sin importar el tipo (2026-12-02).

El operador: «que el bot tenga la capacidad de buscar las etiquetas, los
parámetros, en medio de los manuscritos, sin importar el tipo de documento».
Un acta de grado, un examen, una resolución, una historia o una carta dicen sus
datos con los mismos rótulos -- «del alumno …», «el Sr. …», «cédula …»,
«Resolución No …», «folio …» --, y el índice probabilístico de la hoja
(``indice_probabilistico``) sabe dónde puede decir cada palabra aunque esté
mal leída. Este módulo junta las dos cosas:

1. Un **catálogo de rótulos** por parámetro (``CATALOGO``), que crece sin
   tocar nada más: cada rótulo dice qué parámetro anuncia y cómo se toma su
   valor (un nombre, unas cifras, una fecha, unas palabras).
2. **Buscar el rótulo** en el índice con la probabilidad de relevancia: la de
   que en esos sitios diga esas palabras, tolerando letras (``parecido``).
3. **Tomar el valor que sigue**, sitio a sitio, con la forma más probable de
   cada uno: la probabilidad del parámetro es la del rótulo por la de su
   valor, sus familias son las que leyeron todo el valor, y sus alternativas,
   el valor con la segunda lectura del sitio más dudoso.

Nunca inventa: todo valor sale de formas que algún lector leyó.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from .consenso_de_lectores import plano
from .fechas import fecha_de_expedicion, fechas_de
from .indice_probabilistico import IndiceDeHoja, Posicion
from .nombres import _CARGOS, _TRAS_EL_ALUMNO, parece_palabra_de_nombre


class Parametro(StrEnum):
    NOMBRE = "nombre"
    CEDULA = "cedula"
    FECHA = "fecha"
    NUMERO = "numero"
    FOLIO = "folio"
    RADICADO = "radicado"
    TITULO = "titulo"


class Toma(StrEnum):
    """Cómo se toma el valor que sigue al rótulo."""

    NOMBRE = "nombre"
    CIFRAS = "cifras"
    FECHA = "fecha"
    PALABRAS = "palabras"


@dataclass(frozen=True, slots=True)
class Rotulo:
    parametro: Parametro
    #: Las palabras del rótulo, en forma plana: («RESOLUCION», «NO»).
    palabras: tuple[str, ...]
    toma: Toma
    #: Hasta cuántos sitios se mira detrás del rótulo.
    alcance: int = 6


def _r(parametro: Parametro, texto: str, toma: Toma, alcance: int = 6) -> Rotulo:
    return Rotulo(parametro, tuple(plano(texto).split()), toma, alcance)


#: Los rótulos que anuncian cada parámetro en los manuscritos del archivo.
#: Medidos en las actas, exámenes y resoluciones de la UdeC y en las cartas de
#: Afinia; para un papel nuevo, se añade aquí su rótulo.
CATALOGO: tuple[Rotulo, ...] = (
    _r(Parametro.NOMBRE, "alumno", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "alumna", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "estudiante", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "graduando", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "egresado", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "señor", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "señora", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "señorita", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "Sr", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "Sra", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "Srta", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "a favor de", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "nombre", Toma.NOMBRE),
    # Las resoluciones nombran a la persona tras lo que se le hace (2026-12-02):
    # «Nómbrase al Dr. …», «Concédese a …», «Acéptase la renuncia de …».
    _r(Parametro.NOMBRE, "nómbrase", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "nómbrase a", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "nombrar a", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "concédese a", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "renuncia de", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "Dr", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "doctor", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "doctora", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "don", Toma.NOMBRE),
    _r(Parametro.NOMBRE, "doña", Toma.NOMBRE),
    _r(Parametro.CEDULA, "cédula", Toma.CIFRAS, 8),
    _r(Parametro.CEDULA, "C C", Toma.CIFRAS),
    _r(Parametro.CEDULA, "CC", Toma.CIFRAS),
    _r(Parametro.NUMERO, "resolución número", Toma.CIFRAS, 3),
    _r(Parametro.NUMERO, "resolución No", Toma.CIFRAS, 3),
    _r(Parametro.NUMERO, "resolución", Toma.CIFRAS, 3),
    _r(Parametro.NUMERO, "acta número", Toma.CIFRAS, 3),
    _r(Parametro.NUMERO, "acta No", Toma.CIFRAS, 3),
    _r(Parametro.NUMERO, "acta", Toma.CIFRAS, 2),
    _r(Parametro.FOLIO, "folio", Toma.CIFRAS, 3),
    _r(Parametro.RADICADO, "radicado", Toma.CIFRAS, 4),
    _r(Parametro.RADICADO, "radicación", Toma.CIFRAS, 4),
    _r(Parametro.FECHA, "a los", Toma.FECHA, 20),
    _r(Parametro.FECHA, "fecha", Toma.FECHA, 12),
    _r(Parametro.FECHA, "Cartagena", Toma.FECHA, 22),
    _r(Parametro.FECHA, "dada en", Toma.FECHA, 22),
    _r(Parametro.TITULO, "título de", Toma.PALABRAS, 5),
    _r(Parametro.TITULO, "examen", Toma.PALABRAS, 3),
)

#: Lo que nunca es parte de un nombre tras su rótulo: el cargo o el papel que
#: sigue al nombre -- «Rafael X. O., Practicante Interno», «Catedrático
#: Externo», «Tesorero» (las resoluciones de Medicina, 2026-12-02) --.
_FUERA_DEL_NOMBRE = (
    _TRAS_EL_ALUMNO
    | _CARGOS
    | {
        "PROFESOR", "PRACTICANTE", "PRACTICANTES",
        "CATEDRATICO", "CATEDRATICA", "INTERNO", "INTERNA", "EXTERNO", "EXTERNA", "TESORERO", "TESORERA",
        "AUXILIAR", "AYUDANTE", "JEFE", "MEDICO", "ABOGADO", "INGENIERO", "RESUELVE", "RESUELVO", "NOMBRASE",
        "NOMBRAR", "CONSIDERANDO", "ARTICULO", "FACULTAD", "UNIVERSIDAD", "HOSPITAL", "CLINICA", "CARTAGENA",
    }
)  # fmt: skip
#: Lo que va entre las palabras de un nombre: «de la Hoz», «del Castillo».
_CONECTORES = {"DE", "DEL", "LA", "LAS", "LOS", "Y", "MA"}
#: Lo que puede ir entre el rótulo y el nombre: «el Sr. Don …», «del alumno señor …».
_ANTES_DEL_NOMBRE = {
    "SR", "SRA", "SRTA", "SENOR", "SENORA", "SENORITA", "DON", "DONA", "D", "EL", "LA", "DEL", "AL", "A", "DR", "DRA",
    "DOCTOR", "DOCTORA", "LOS", "LAS",
}  # fmt: skip
def _fechas(texto: str) -> list:
    """Las fechas del texto, en cifras y en letras («a los veinte días del mes de marzo de mil novecientos…»)."""
    from .acta_consejo import fechas_del_texto
    from .acta_grado import fecha_de_grado

    halladas = list(fechas_de(texto))
    for fecha in (fecha_de_expedicion([texto]), fecha_de_grado(texto), *fechas_del_texto(texto)):
        if fecha and fecha not in halladas:
            halladas.append(fecha)
    return halladas


#: Desde qué probabilidad de relevancia se cree el rótulo.
P_MINIMA_DEL_ROTULO = 0.3


@dataclass(frozen=True, slots=True)
class ParametroHallado:
    parametro: Parametro
    valor: str
    #: P del rótulo × P de cada sitio del valor.
    probabilidad: float
    rotulo: str
    renglon: int
    cita: str
    familias: tuple[str, ...]
    alternativas: tuple[tuple[str, float], ...] = ()

    def como_dict(self) -> dict:
        return {
            "parametro": str(self.parametro),
            "valor": self.valor,
            "probabilidad": round(self.probabilidad, 4),
            "rotulo": self.rotulo,
            "renglon": self.renglon,
            "cita": self.cita,
            "familias": list(self.familias),
            "alternativas": [{"valor": v, "probabilidad": round(p, 4)} for v, p in self.alternativas],
        }


def _p_del_rotulo(posiciones: Sequence[Posicion], inicio: int, rotulo: Rotulo, parecido: float) -> float:
    p = 1.0
    for k, palabra in enumerate(rotulo.palabras):
        if inicio + k >= len(posiciones):
            return 0.0
        p *= posiciones[inicio + k].p_de(palabra, parecido if len(palabra) > 3 else 1.0)
    return p


def _mejor(posicion: Posicion) -> str:
    return posicion.mejor.forma if posicion.mejor else ""


def _corta(base: str, anterior: Posicion, siguiente: Posicion) -> bool:
    """Si entre dos sitios hay una coma, un punto y coma, dos puntos o un salto: ahí acaba el nombre."""
    return any(signo in base[anterior.fin : siguiente.inicio] for signo in (",", ";", ":", "\n", "("))


def _tomar_nombre(posiciones: Sequence[Posicion], desde: int, alcance: int, base: str = "") -> list[Posicion]:
    """Los sitios del nombre tras el rótulo: palabras con mayúscula y sus conectores, hasta lo que no es nombre.

    Para en la coma -- la lista «Rafael X., Roberto Y.» son dos nombres -- y en
    el cargo que lo sigue.
    """
    i = desde
    while i < len(posiciones) and plano(_mejor(posiciones[i])) in _ANTES_DEL_NOMBRE and i - desde < 3:
        i += 1
    tomados: list[Posicion] = []
    while i < len(posiciones) and len(tomados) < alcance:
        forma = _mejor(posiciones[i])
        llana = plano(forma)
        if tomados and base and _corta(base, tomados[-1], posiciones[i]):
            break
        if not forma or llana.isdigit() or llana in _FUERA_DEL_NOMBRE or not parece_palabra_de_nombre(llana):
            break
        if llana in _CONECTORES and tomados or forma[:1].isupper():
            tomados.append(posiciones[i])
        else:
            break
        i += 1
    while tomados and plano(_mejor(tomados[-1])) in _CONECTORES:
        tomados.pop()
    return tomados if len([t for t in tomados if plano(_mejor(t)) not in _CONECTORES]) >= 2 else []


def _tomar_cifras(posiciones: Sequence[Posicion], desde: int, alcance: int) -> list[Posicion]:
    """Las cifras tras el rótulo, juntas: «45 466 499» son una cédula; se saltan los signos («No», «:»)."""
    tomadas: list[Posicion] = []
    for i in range(desde, min(len(posiciones), desde + alcance)):
        llana = plano(_mejor(posiciones[i]))
        if llana.isdigit():
            tomadas.append(posiciones[i])
        elif tomadas:
            break
        elif llana in {"NO", "NUMERO", "N", "DE", "C", "CC"}:
            continue
        else:
            break
    return tomadas


def _tomar_palabras(posiciones: Sequence[Posicion], desde: int, alcance: int) -> list[Posicion]:
    return list(posiciones[desde : desde + alcance])


def _valor(sitios: Sequence[Posicion], parametro: Parametro) -> str:
    separador = "" if parametro in (Parametro.CEDULA, Parametro.RADICADO) else " "
    return separador.join(_mejor(sitio) for sitio in sitios)


def _alternativas(sitios: Sequence[Posicion], parametro: Parametro, p_rotulo: float) -> tuple[tuple[str, float], ...]:
    """El valor con la segunda lectura del sitio más dudoso, con su probabilidad."""
    dudosos = [k for k, sitio in enumerate(sitios) if len(sitio.hipotesis) > 1]
    if not dudosos:
        return ()
    k = min(dudosos, key=lambda j: sitios[j].probabilidad)
    otra = sitios[k].hipotesis[1]
    formas = [_mejor(s) if j != k else otra.forma for j, s in enumerate(sitios)]
    p = p_rotulo * otra.p
    for j, sitio in enumerate(sitios):
        if j != k:
            p *= sitio.probabilidad
    separador = "" if parametro in (Parametro.CEDULA, Parametro.RADICADO) else " "
    return ((separador.join(formas), p),)


def _familias(sitios: Sequence[Posicion]) -> tuple[str, ...]:
    comunes: set[str] | None = None
    for sitio in sitios:
        suyas = set(sitio.mejor.familias) if sitio.mejor else set()
        comunes = suyas if comunes is None else comunes & suyas
    return tuple(sorted(comunes or ()))


def buscar_parametros(
    indice: IndiceDeHoja, catalogo: Sequence[Rotulo] = CATALOGO, *, parecido: float = 0.8
) -> list[ParametroHallado]:
    """Cada parámetro que la hoja anuncia con un rótulo del catálogo, con su valor, su probabilidad y su cita.

    Un mismo valor de un parámetro sale una vez, con su mejor probabilidad.
    """
    posiciones = indice.posiciones
    renglones = indice.base.splitlines()
    hallados: dict[tuple[Parametro, str], ParametroHallado] = {}
    for rotulo in catalogo:
        for inicio in range(len(posiciones)):
            p_rotulo = _p_del_rotulo(posiciones, inicio, rotulo, parecido)
            if p_rotulo < P_MINIMA_DEL_ROTULO:
                continue
            desde = inicio + len(rotulo.palabras)
            if rotulo.toma is Toma.FECHA:
                ventana = posiciones[desde : desde + rotulo.alcance]
                if not ventana:
                    continue
                # La ventana con la forma más probable de cada sitio: las fechas en
                # letras -- «veinte días del mes de marzo de mil novecientos… --.
                texto = " ".join([*rotulo.palabras, *(_mejor(sitio) for sitio in ventana)])
                fechas = _fechas(texto)
                if not fechas:
                    continue
                valor, sitios = fechas[0].strftime("%d-%m-%Y"), ventana
            else:
                if rotulo.toma is Toma.NOMBRE:
                    sitios = _tomar_nombre(posiciones, desde, rotulo.alcance, indice.base)
                else:
                    tomar = {Toma.CIFRAS: _tomar_cifras, Toma.PALABRAS: _tomar_palabras}
                    sitios = tomar[rotulo.toma](posiciones, desde, rotulo.alcance)
                if not sitios:
                    continue
                valor = _valor(sitios, rotulo.parametro)
            p = p_rotulo
            if rotulo.toma is not Toma.FECHA:
                for sitio in sitios:
                    p *= sitio.probabilidad
            primero = posiciones[inicio]
            cita = renglones[primero.renglon].strip() if primero.renglon < len(renglones) else ""
            hallado = ParametroHallado(
                parametro=rotulo.parametro,
                valor=valor,
                probabilidad=p,
                rotulo=" ".join(rotulo.palabras),
                renglon=primero.renglon,
                cita=cita,
                familias=_familias(sitios),
                alternativas=_alternativas(sitios, rotulo.parametro, p_rotulo) if rotulo.toma is not Toma.FECHA else (),
            )
            clave = (rotulo.parametro, plano(valor))
            if clave not in hallados or hallado.probabilidad > hallados[clave].probabilidad:
                hallados[clave] = hallado
    return sorted(hallados.values(), key=lambda h: (str(h.parametro), -h.probabilidad))
