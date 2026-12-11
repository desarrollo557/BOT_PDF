"""Los cuatro modelos del aprendizaje automático local: con qué datos aprende cada uno y cómo se mide (2026-11-28).

El operador: «necesito que el bot aprenda totalmente de manera automatizada con
machine learning». Eligió que aprenda **las cuatro cosas** -- leer nombres y
cédulas, dónde cortar, reconocer el formato, y fechas y números --, **al cerrar
cada corrida**, **sólo con modelos locales** y que un modelo nuevo se adopte
**solo si mejora**.

Aquí está, para cada modelo, su ``Especificacion``:

* **armar** los datos de sus fuentes (``FuentesParaAprender``), partidos por
  libro en práctica y prueba -- sin fuga: todo lo de un libro cae de un lado --
  y contando cuántos son de oro (lo que miró el operador) y cuántos débiles
  (consenso, la IA que confirmó, lo que la auditoría dio por bueno, el padrón);
* **entrenar** el modelo del dominio con la práctica;
* **medir** sobre la prueba la métrica principal -- y la de la **línea base**,
  que es lo que hace hoy el código sin modelo, con ``modelo=None`` --;
* guardarlo y **construirlo** desde su JSON.

**Hay pocas etiquetas de oro** (22 verdades del operador el día que se
escribió): casi todo sale de etiquetas débiles, con menos peso, y se mide
sobre lo confirmado cuando lo hay. La pantalla «Aprendizaje» lo dice tal cual:
el margen mejora a medida que hay datos.

Quién entrena, con qué tope y qué se adopta es de ``application/entrenador.py``.

Desde el 2026-12-02 son seis: la lectura probabilística suma **«palabra»** (la
probabilidad de cada palabra del manuscrito) y **«certeza»** (la de cada dato,
y en cuáles el bot ya decide solo). Ver más abajo.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

from ..domain.aprendizaje import (
    CEDULA,
    DEL_BOT,
    FECHA,
    FOLIO,
    NOMBRE,
    NUMERO,
    Verdad,
    auditar_el_consenso,
    libro_de,
    vigentes,
)
from ..domain.calibracion import wilson_inferior
from ..domain.modelo_de_costuras import CORTE, ModeloDeCosturas
from ..domain.modelo_de_formato import ModeloDeFormato, rasgos_de_la_hoja
from ..domain.modelo_de_nombres import (
    ModeloDeNombres,
    ParLeidoConfirmado,
    palabras_del_nombre,
    pares_de_palabras,
)
from ..domain.modelo_de_series import (
    HOLGURA_DE_HOY,
    Entrada,
    ModeloDeSeries,
    azar_de,
    fecha_mal_leida,
    numero_mal_leido,
)
from ..domain.modelos_base import Comprobar, Ejemplo, cubeta, exactitud, partir_por_libro
from ..domain.padron import Persona

# -- de dónde salen los datos -------------------------------------------------------------------


class FuentesParaAprender(Protocol):
    """Lo que el servicio ya guarda, leído para aprender. Cada método devuelve vacío si no hay nada."""

    def verdades(self) -> list[Verdad]: ...

    def personas(self) -> list[Persona]: ...

    def vocabulario_base(self) -> list[str]: ...

    def muestras_de_formato(self) -> list[dict]: ...

    def muestras_de_costuras(self) -> list[dict]: ...

    def filas_del_inventario(self) -> list[dict]: ...


@dataclass(frozen=True)
class Medicion:
    """La métrica principal de un modelo -- o de la línea base -- sobre una prueba."""

    metrica: float
    casos: int
    detalle: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Datos:
    """Los casos de un modelo, ya partidos, con lo que hay que saber de ellos."""

    practica: list
    prueba: list
    #: Cuántos casos de oro (lo miró una persona) y cuántos débiles.
    oro: int
    debiles: int
    resumen: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Especificacion:
    nombre: str
    titulo: str
    #: La métrica principal, en palabras del operador.
    metrica: str
    armar: Callable[[FuentesParaAprender, Comprobar], Datos]
    entrenar: Callable[[list, Comprobar], object]
    #: ``medir(None, prueba)`` es la línea base: lo que hace hoy el código sin modelo.
    medir: Callable[[object | None, list], Medicion]
    como_dict: Callable[[object], dict]
    de_dict: Callable[[Mapping], object]
    #: La fecha ISO de un caso, para medir en vivo lo que llegó después de adoptar.
    fecha_de: Callable[[object], str]
    #: Lo que se mide además tras entrenar (la detección de lo desconocido…).
    medir_aparte: Callable[[list, list, Comprobar], Mapping[str, object]] | None = None


#: Lo que pesa cada fuente débil, frente a la verdad del operador (``Verdad.peso``).
PESO_DEL_PADRON = 0.5
PESO_DE_LA_IA_QUE_CONFIRMO = 0.5
PESO_DE_LO_AUDITADO = 0.5
#: Lo más que puede equivocarse el consenso del bot -- medido contra lo que el
#: operador dijo después de esos mismos datos (``auditar_el_consenso``) -- para
#: seguir enseñando. Va por la cota inferior de Wilson: en cuanto hay pruebas de
#: que se equivoca más, no se usa (el operador, 2026-12-04: «el bot debe
#: asegurarse de que lo que está aprendiendo sí está bien»).
ERROR_MAXIMO_DEL_CONSENSO = 0.02
#: Topes de casos por modelo: el tope de memoria del entrenamiento.
TOPE_DE_PALABRAS = 50_000
TOPE_DE_HOJAS = 40_000
TOPE_DE_COSTURAS = 100_000
TOPE_DE_SERIES = 2_000


def _ahora_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


# -- 1. nombres y cédulas ----------------------------------------------------------------------------


@dataclass(frozen=True)
class CasoDePalabra:
    """Una palabra leída de un nombre confirmado por el operador, con la buena."""

    leida: str
    buena: str
    libro: str | None
    fecha: str = ""
    campo: str = NOMBRE


@dataclass(frozen=True)
class DatosDeNombres:
    pares: list[ParLeidoConfirmado]
    vocabulario: dict[str, float]


def _lecturas_de(verdad: Verdad) -> list[str]:
    return [lectura for lectura in [verdad.leido, *verdad.lecturas.values()] if lectura]


def verdades_para_aprender(fuentes: FuentesParaAprender, campos: Sequence[str]) -> tuple[list[Verdad], dict]:
    """Las verdades vigentes con que se aprende, y la auditoría del consenso del bot en esos campos.

    El consenso -- lo que el bot dejó confirmado con dos fuentes -- sólo
    enseña mientras no haya pruebas de que se equivoca más de
    ``ERROR_MAXIMO_DEL_CONSENSO`` en lo que el operador miró después. Si las
    hay, se aprende sólo de lo del operador, y la auditoría lo dice.
    """
    todas = list(fuentes.verdades())
    comparados, errores = auditar_el_consenso(todas, campos)
    en_uso = wilson_inferior(errores, comparados) <= ERROR_MAXIMO_DEL_CONSENSO
    validas = [verdad for verdad in vigentes(todas) if en_uso or verdad.fuente not in DEL_BOT]
    return validas, {"consenso_comparado": comparados, "consenso_errores": errores, "consenso_en_uso": en_uso}


def armar_nombres(fuentes: FuentesParaAprender, comprobar: Comprobar) -> Datos:
    """Los pares «leído → confirmado» para el canal, el vocabulario y las palabras de prueba.

    Prueba: las verdades **del operador** de los libros de prueba, palabra a
    palabra de cada lectura. Práctica: todas las verdades de los demás libros
    (las del operador con su peso, el consenso con el suyo) y lo leído del
    padrón. Del vocabulario sale todo nombre de una persona de prueba: si no,
    el modelo se examinaría con la respuesta delante.
    """
    verdades, auditoria = verdades_para_aprender(fuentes, (NOMBRE, CEDULA))
    personas = fuentes.personas()
    comprobar()
    de_nombre = [v for v in verdades if v.campo in (NOMBRE, CEDULA)]
    practica_v, prueba_v = partir_por_libro(de_nombre, lambda v: v.libro)
    prueba_v = [v for v in prueba_v if v.del_operador]
    excluidos = {" ".join(palabras_del_nombre(v.valor)) for v in prueba_v if v.campo == NOMBRE}
    libros_de_prueba = {v.libro for v in prueba_v}

    pares: list[ParLeidoConfirmado] = []
    oro = debiles = 0
    for verdad in practica_v:
        for lectura in _lecturas_de(verdad):
            if verdad.campo == CEDULA:
                cifras = re.sub(r"\D", "", lectura)
                if cifras:
                    pares.append(ParLeidoConfirmado(cifras, verdad.valor, verdad.peso, verdad.libro, CEDULA, verdad.del_operador))
                continue
            for leida, buena in pares_de_palabras(lectura, verdad.valor):
                pares.append(ParLeidoConfirmado(leida, buena, verdad.peso, verdad.libro, NOMBRE, verdad.del_operador))
        if verdad.del_operador:
            oro += 1
        else:
            debiles += 1
    for persona in personas:
        if persona.leido and libro_de(persona.documento) not in libros_de_prueba and persona.nombre not in excluidos:
            peso = 1.0 if persona.del_operador else PESO_DEL_PADRON
            for leida, buena in pares_de_palabras(persona.leido, persona.nombre):
                pares.append(ParLeidoConfirmado(leida, buena, peso, libro_de(persona.documento), NOMBRE, persona.del_operador))
            debiles += 0 if persona.del_operador else 1
    vocabulario: dict[str, float] = {}
    for palabra in fuentes.vocabulario_base():
        for suya in palabras_del_nombre(palabra):
            vocabulario[suya] = vocabulario.get(suya, 0.0) + 1.0
    for persona in personas:
        if persona.nombre in excluidos:
            continue
        for suya in palabras_del_nombre(persona.nombre):
            vocabulario[suya] = vocabulario.get(suya, 0.0) + 1.0
    for verdad in practica_v:
        if verdad.campo == NOMBRE:
            for suya in palabras_del_nombre(verdad.valor):
                vocabulario[suya] = vocabulario.get(suya, 0.0) + verdad.peso
    comprobar()

    casos: list[CasoDePalabra] = []
    for verdad in prueba_v:
        vistos = set()
        for lectura in _lecturas_de(verdad):
            if verdad.campo == CEDULA:
                cifras = re.sub(r"\D", "", lectura)
                if cifras and (cifras, verdad.valor) not in vistos:
                    vistos.add((cifras, verdad.valor))
                    casos.append(CasoDePalabra(cifras, verdad.valor, verdad.libro, verdad.fecha, CEDULA))
                continue
            for leida, buena in pares_de_palabras(lectura, verdad.valor):
                if len(buena) >= 4 and (leida, buena) not in vistos:
                    vistos.add((leida, buena))
                    casos.append(CasoDePalabra(leida, buena, verdad.libro, verdad.fecha))
        oro += 1
    # Lo que no es del operador sólo enseña una confusión del OCR si lo leído no
    # es otro nombre de verdad: en «ARIAS → ARIZA» o «LEON → LEAL»
    # no se sabe cuál de los dos es el bueno, y el corrector convertiría a los
    # Arias en Ariza (2026-12-04). El OCR que se equivoca escribe
    # palabras que no existen: «PEDNO → PEDRO», «IIERRERA → HERRERA».
    validas = set(vocabulario)
    dudosos = sum(1 for par in pares if _entre_dos_nombres(par, validas))
    pares = [par for par in pares if not _entre_dos_nombres(par, validas)]
    return Datos(
        practica=[DatosDeNombres(pares[:TOPE_DE_PALABRAS], vocabulario)],
        prueba=casos,
        oro=oro,
        debiles=debiles,
        resumen={
            **auditoria,
            "verdades": len(verdades),
            "personas_del_padron": len(personas),
            "pares_de_entrenamiento": len(pares),
            "pares_entre_dos_nombres": dudosos,
            "vocabulario": len(vocabulario),
            "palabras_de_prueba": sum(1 for c in casos if c.campo == NOMBRE),
            "cedulas_de_prueba": sum(1 for c in casos if c.campo == CEDULA),
        },
    )


def _entre_dos_nombres(par: ParLeidoConfirmado, validas: set[str]) -> bool:
    """Si el par, que no es del operador, cambia un nombre de verdad por otro: no se sabe cuál es el bueno."""
    return not par.oro and par.campo == NOMBRE and par.leido != par.confirmado and par.leido in validas


def entrenar_nombres(practica: list, comprobar: Comprobar) -> ModeloDeNombres:
    datos: DatosDeNombres = practica[0] if practica else DatosDeNombres([], {})
    return ModeloDeNombres.entrenar(datos.pares, datos.vocabulario, comprobar=comprobar)


def medir_nombres(modelo: object | None, casos: list) -> Medicion:
    """Acierto de palabra sobre lo confirmado por el operador; la línea base deja la palabra como se leyó."""
    palabras = [c for c in casos if c.campo == NOMBRE]
    cedulas = [c for c in casos if c.campo == CEDULA]
    aciertos, corregidas_bien, corregidas_mal = [], 0, 0
    for caso in palabras:
        if isinstance(modelo, ModeloDeNombres):
            propuesta = modelo.corregir(caso.leida, caso.libro)
            final = propuesta.palabra if propuesta.confianza >= modelo.umbral else propuesta.original
        else:
            final = caso.leida
        if final != caso.leida:
            corregidas_bien += final == caso.buena
            corregidas_mal += final != caso.buena
        aciertos.append(final == caso.buena)
    metrica, n = exactitud(aciertos)
    de_cedulas = []
    for caso in cedulas:
        final = caso.leida
        if isinstance(modelo, ModeloDeNombres):
            propuesta = modelo.corregir_cedula(caso.leida, [])
            final = propuesta.palabra if propuesta is not None else caso.leida
        de_cedulas.append(final == caso.buena)
    acierto_cedulas, n_cedulas = exactitud(de_cedulas)
    return Medicion(
        metrica,
        n,
        {
            "corregidas_bien": corregidas_bien,
            "corregidas_mal": corregidas_mal,
            "acierto_de_cedulas": round(acierto_cedulas, 4),
            "cedulas": n_cedulas,
        },
    )


# -- 2. dónde cortar ----------------------------------------------------------------------------------


def armar_costuras(fuentes: FuentesParaAprender, comprobar: Comprobar) -> Datos:
    """Cada costura anotada al procesar, con su corte final como etiqueta.

    Sólo las de corridas cuya auditoría de cierre salió dentro del margen
    (``buena``) o corregidas por el operador (``del_operador``): lo demás no se
    sabe si quedó bien.
    """
    filas = fuentes.muestras_de_costuras()[-TOPE_DE_COSTURAS:]
    comprobar()
    ejemplos: list[Ejemplo] = []
    for fila in filas:
        oro = bool(fila.get("del_operador"))
        if not (oro or fila.get("buena")):
            continue
        rasgos = fila.get("rasgos") or {}
        if not isinstance(rasgos, Mapping) or fila.get("final") not in (CORTE, "union"):
            continue
        ejemplos.append(
            Ejemplo(
                rasgos={str(k): float(v) for k, v in rasgos.items()},
                etiqueta=str(fila["final"]),
                peso=1.0 if oro else PESO_DE_LO_AUDITADO,
                libro=str(fila.get("libro") or fila.get("trabajo") or ""),
                oro=oro,
                extra={
                    "inicial": fila.get("inicial"),
                    "fuera_del_margen": bool(fila.get("fuera_del_margen")),
                    "decidido_por": fila.get("decidido_por"),
                    "fecha": str(fila.get("fecha") or ""),
                },
            )
        )
    practica, prueba = partir_por_libro(ejemplos, lambda e: e.libro)
    return Datos(
        practica=practica,
        prueba=prueba,
        oro=sum(1 for e in ejemplos if e.oro),
        debiles=sum(1 for e in ejemplos if not e.oro),
        resumen={
            "costuras_anotadas": len(filas),
            "costuras_con_etiqueta": len(ejemplos),
            "fuera_del_margen": sum(1 for e in ejemplos if e.extra.get("fuera_del_margen")),
        },
    )


def entrenar_costuras(practica: list, comprobar: Comprobar) -> ModeloDeCosturas:
    return ModeloDeCosturas.entrenar(practica, comprobar=comprobar)


def medir_costuras(modelo: object | None, casos: list) -> Medicion:
    """Acierto en las costuras fuera del margen sin preguntar a la IA; la línea base deja lo que decidieron las reglas."""
    dudosas = [e for e in casos if e.extra.get("fuera_del_margen")]
    aciertos, seguras, seguras_bien = [], 0, 0
    for ejemplo in dudosas:
        if isinstance(modelo, ModeloDeCosturas):
            dictamen = modelo.dictamen(ejemplo.rasgos)
            final = dictamen.decision
            if dictamen.seguro:
                seguras += 1
                seguras_bien += dictamen.decision == ejemplo.etiqueta
        else:
            final = ejemplo.extra.get("inicial")
        aciertos.append(final == ejemplo.etiqueta)
    metrica, n = exactitud(aciertos)
    todas = [
        (modelo.dictamen(e.rasgos).decision if isinstance(modelo, ModeloDeCosturas) else e.extra.get("inicial")) == e.etiqueta
        for e in casos
    ]
    general, _ = exactitud(todas)
    preguntadas = [e for e in dudosas if e.extra.get("decidido_por") == "ia"]
    evitadas = (
        sum(1 for e in preguntadas if modelo.dictamen(e.rasgos).seguro) if isinstance(modelo, ModeloDeCosturas) else 0
    )
    return Medicion(
        metrica,
        n,
        {
            "acierto_en_todas": round(general, 4),
            "costuras": len(casos),
            "seguras": seguras,
            "seguras_bien": seguras_bien,
            "preguntas_a_la_ia": len(preguntadas),
            "preguntas_evitadas": evitadas,
        },
    )


# -- 3. reconocer el formato ---------------------------------------------------------------------------

#: Las habilidades que se pueden reconocer, como las nombra ``api/indices.habilidad_del_proceso``.
HABILIDAD_DE_CADA_TIPO = {
    "resolucion": "Legajo de resoluciones",
    "diploma": "Libro de diplomas",
    "matricula": "Legajo de matrículas",
    "acta": "Actas de grado",
    "acta-consejo": "Actas de consejo",
}


def armar_formato(fuentes: FuentesParaAprender, comprobar: Comprobar) -> Datos:
    """Cada hoja con texto de los trabajos terminados sin fallo, con la habilidad que la procesó."""
    filas = fuentes.muestras_de_formato()[-TOPE_DE_HOJAS:]
    ejemplos = []
    for vuelta, fila in enumerate(filas):
        if vuelta % 500 == 0:
            comprobar()
        habilidad = str(fila.get("habilidad") or "")
        rasgos = rasgos_de_la_hoja(str(fila.get("texto") or ""))
        if not habilidad or not rasgos:
            continue
        ejemplos.append(
            Ejemplo(
                rasgos=rasgos,
                etiqueta=habilidad,
                libro=str(fila.get("libro") or fila.get("trabajo") or ""),
                oro=bool(fila.get("declarada")),
                extra={"texto": str(fila.get("texto") or ""), "fecha": str(fila.get("fecha") or "")},
            )
        )
    practica, prueba = partir_por_libro(ejemplos, lambda e: e.libro)
    return Datos(
        practica=practica,
        prueba=prueba,
        oro=sum(1 for e in ejemplos if e.oro),
        debiles=sum(1 for e in ejemplos if not e.oro),
        resumen={
            "hojas": len(ejemplos),
            "pdf": len({e.libro for e in ejemplos}),
            "habilidades": sorted({e.etiqueta for e in ejemplos}),
        },
    )


def habilidad_por_la_regla(texto: str) -> str | None:
    """La habilidad que dice la regla de hoy de una hoja sola: su núcleo (``patrones``) o la familia de las historias."""
    from ..domain.historia_medicina import familia_de_historias
    from ..domain.patrones import tipos_de_la_pagina

    tipos = {HABILIDAD_DE_CADA_TIPO.get(str(t)) for t in tipos_de_la_pagina(texto)} - {None}
    if len(tipos) == 1:
        return next(iter(tipos))
    if not tipos and familia_de_historias([texto], ""):
        return "Historias académicas"
    return None


def entrenar_formato(practica: list, comprobar: Comprobar) -> ModeloDeFormato:
    return ModeloDeFormato.entrenar(practica, comprobar=comprobar)


def medir_formato(modelo: object | None, casos: list) -> Medicion:
    """Exactitud por hoja (y por PDF); la línea base es el núcleo de la hoja según las reglas de hoy."""
    por_hoja, por_pdf = [], {}
    for ejemplo in casos:
        if isinstance(modelo, ModeloDeFormato):
            probabilidades = modelo.hoja(ejemplo.rasgos)
            elegida = max(sorted(probabilidades), key=lambda c: probabilidades[c]) if probabilidades else None
        else:
            elegida = habilidad_por_la_regla(str(ejemplo.extra.get("texto") or ""))
        por_hoja.append(elegida == ejemplo.etiqueta)
        por_pdf.setdefault(ejemplo.libro, []).append((elegida, ejemplo.etiqueta))
    metrica, n = exactitud(por_hoja)
    pdf_bien = []
    for votos in por_pdf.values():
        cuenta: dict[str, int] = {}
        for elegida, _ in votos:
            if elegida:
                cuenta[elegida] = cuenta.get(elegida, 0) + 1
        ganadora = max(sorted(cuenta), key=lambda c: cuenta[c]) if cuenta else None
        pdf_bien.append(ganadora == votos[0][1])
    acierto_pdf, n_pdf = exactitud(pdf_bien)
    falsos_nuevos = 0
    if isinstance(modelo, ModeloDeFormato):
        for libro in por_pdf:
            hojas = [e.rasgos for e in casos if e.libro == libro]
            falsos_nuevos += modelo.de_las_hojas(hojas).nuevo
    return Medicion(
        metrica,
        n,
        {"acierto_por_pdf": round(acierto_pdf, 4), "pdf": n_pdf, "conocidos_tomados_por_nuevos": falsos_nuevos},
    )


#: Cuántas clases se retienen, una a una, para medir la detección de lo desconocido.
CLASES_RETENIDAS = 4


def medir_lo_desconocido(practica: list, prueba: list, comprobar: Comprobar) -> Mapping[str, object]:
    """La detección de lo desconocido: se entrena sin una clase y se mira si sus PDF de prueba salen «nuevos»."""
    clases = sorted({e.etiqueta for e in prueba}, key=lambda c: -sum(1 for e in prueba if e.etiqueta == c))
    detectados = total = 0
    por_clase = {}
    for clase in clases[:CLASES_RETENIDAS]:
        comprobar()
        sin_ella = [e for e in practica if e.etiqueta != clase]
        if len({e.etiqueta for e in sin_ella}) < 2:
            continue
        parcial = ModeloDeFormato.entrenar(sin_ella, comprobar=comprobar)
        libros = sorted({e.libro for e in prueba if e.etiqueta == clase})
        suyos = sum(parcial.de_las_hojas([e.rasgos for e in prueba if e.libro == libro]).nuevo for libro in libros)
        por_clase[clase] = f"{suyos} de {len(libros)}"
        detectados += suyos
        total += len(libros)
    return {"nuevos_detectados": detectados, "nuevos_retenidos": total, "por_clase": por_clase}


# -- 4. fechas y números -----------------------------------------------------------------------------------

#: Los tipos del inventario que van en serie dentro de su libro.
TIPOS_EN_SERIE = frozenset({"ACTA DE GRADO", "ACTA DE CONSEJO", "RESOLUCION"})
#: Cuántas entradas como mínimo hacen una serie.
ENTRADAS_DE_UNA_SERIE = 3
#: Cuántas entradas de cada serie se miden, como mucho.
ENTRADAS_MEDIDAS = 200


@dataclass(frozen=True)
class SerieDeUnLibro:
    libro: str
    entradas: tuple[Entrada, ...]
    fecha: str = ""


def _fecha(texto: object) -> date | None:
    crudo = str(texto or "").strip()
    for patron, orden in ((r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$", (0, 1, 2)), (r"^(\d{4})-(\d{1,2})-(\d{1,2})", (2, 1, 0))):
        if hallado := re.match(patron, crudo):
            partes = [int(p) for p in hallado.groups()]
            dia, mes, anio = (partes[i] for i in orden)
            try:
                return date(anio, mes, dia)
            except ValueError:
                return None
    return None


def _numero(codigo: object) -> int | None:
    crudo = str(codigo or "").strip()
    if re.fullmatch(r"\d{1,6}", crudo):
        return int(crudo)
    hallado = re.search(r"\b(?:N[O°º]?\.?|ACTA)\s*(\d{1,6})\b", crudo.upper())
    return int(hallado.group(1)) if hallado else None


def _orden_natural(texto: str) -> list:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", texto)]


def series_del_inventario(filas: Sequence[Mapping]) -> list[SerieDeUnLibro]:
    """Las series de cada libro: las actas de un mismo PDF por su página, o las de una carpeta por su nombre.

    El inventario repite una fila cada vez que se procesa el mismo PDF: vale la
    última de cada documento.
    """
    ultimas: dict[tuple[str, object], Mapping] = {}
    for fila in filas:
        if fila.get("type") not in TIPOS_EN_SERIE:
            continue
        ultimas[(str(fila.get("source_document") or ""), fila.get("first_page"))] = fila
    por_pdf: dict[str, list[Mapping]] = {}
    for (fuente, _), fila in ultimas.items():
        por_pdf.setdefault(fuente, []).append(fila)
    series: list[SerieDeUnLibro] = []
    sueltas: dict[tuple[str, str], list[Mapping]] = {}
    for fuente, suyas in por_pdf.items():
        if len(suyas) >= ENTRADAS_DE_UNA_SERIE:
            suyas.sort(key=lambda f: int(f.get("first_page") or 0))
            series.append(_serie(libro_de(fuente) or fuente, suyas))
        else:
            carpeta = fuente.replace("\\", "/").rsplit("/", 1)[0] if "/" in fuente.replace("\\", "/") else ""
            sueltas.setdefault((carpeta, str(suyas[0].get("type"))), []).append(suyas[0])
    for (carpeta, tipo), suyas in sueltas.items():
        if len(suyas) >= ENTRADAS_DE_UNA_SERIE:
            suyas.sort(key=lambda f: _orden_natural(str(f.get("source_document") or "")))
            series.append(_serie(f"{carpeta or '.'}::{tipo}", suyas))
    return [s for s in series if sum(1 for e in s.entradas if e.numero is not None or e.fecha is not None) >= ENTRADAS_DE_UNA_SERIE]


def _serie(libro: str, filas: Sequence[Mapping]) -> SerieDeUnLibro:
    entradas = tuple(
        Entrada(orden=i, numero=_numero(f.get("code")), fecha=_fecha(f.get("fecha"))) for i, f in enumerate(filas)
    )
    return SerieDeUnLibro(libro, entradas, max(str(f.get("recorded_at") or "") for f in filas))


def armar_series(fuentes: FuentesParaAprender, comprobar: Comprobar) -> Datos:
    """Las series entregadas de cada libro y las confusiones de cifras de lo confirmado."""
    series = series_del_inventario(fuentes.filas_del_inventario())[:TOPE_DE_SERIES]
    comprobar()
    pares = []
    del_operador = 0
    verdades, auditoria = verdades_para_aprender(fuentes, (NUMERO, FOLIO, FECHA, CEDULA))
    for verdad in verdades:
        if verdad.campo in (NUMERO, FOLIO, FECHA, CEDULA) and verdad.leido:
            leido, real = re.sub(r"\D", "", verdad.leido), re.sub(r"\D", "", verdad.valor)
            if leido and real:
                pares.append((leido, real, verdad.peso))
                del_operador += verdad.del_operador
    practica, prueba = partir_por_libro(series, lambda s: s.libro)
    return Datos(
        practica=[(practica, pares)],
        prueba=prueba,
        # De oro, sólo lo que miró el operador: el consenso del bot es débil.
        oro=del_operador,
        debiles=sum(len(s.entradas) for s in series) + len(pares) - del_operador,
        resumen={
            **auditoria,
            "series": len(series),
            "entradas": sum(len(s.entradas) for s in series),
            "pares_de_cifras": len(pares),
        },
    )


def entrenar_series(practica: list, comprobar: Comprobar) -> ModeloDeSeries:
    series, pares = practica[0] if practica else ([], [])
    return ModeloDeSeries.entrenar({s.libro: s.entradas for s in series}, pares, comprobar=comprobar)


def medir_series(modelo: object | None, casos: list) -> Medicion:
    """Se cambia una cifra de cada entrada (con semilla) y se cuenta si se descubre, y si la buena se deja en paz.

    Fechas: acierto equilibrado -- la mitad, descubrir la cambiada; la otra
    mitad, no marcar la buena --. Números: proponer el bueno a la cambiada y
    nada a la buena. La línea base son las dos reglas de hoy: la holgura de
    siete días y ``numeros_de_la_serie``.
    """
    from datetime import timedelta

    from ..domain.acta_grado import fecha_fuera_del_orden, numeros_de_la_serie

    fechas_bien, numeros_bien = [], []
    for serie in casos:
        azar = azar_de(int(cubeta(serie.libro) * 1_000_000))
        entradas = list(serie.entradas)[:ENTRADAS_MEDIDAS]
        fechas = [e.fecha for e in entradas]
        numeros = [e.numero for e in entradas]

        def fuera(f, a, s, serie=serie) -> bool:
            if isinstance(modelo, ModeloDeSeries):
                return modelo.fecha_fuera(f, a, s, serie.libro)
            return fecha_fuera_del_orden(f, a, s, timedelta(days=HOLGURA_DE_HOY))

        def corregidos(nums: list[int | None], serie=serie) -> list[int | None]:
            if isinstance(modelo, ModeloDeSeries):
                return modelo.numeros_corregidos(nums, serie.libro)
            return [int(c) if c else None for c in numeros_de_la_serie([str(n) if n is not None else None for n in nums])]

        limpios = corregidos(numeros)
        for i in range(1, len(entradas) - 1):
            if fechas[i] is not None:
                anterior = next((fechas[j] for j in range(i - 1, -1, -1) if fechas[j] is not None), None)
                siguiente = next((fechas[j] for j in range(i + 1, len(fechas)) if fechas[j] is not None), None)
                if anterior is not None and siguiente is not None and anterior <= siguiente:
                    fechas_bien.append(not fuera(fechas[i], anterior, siguiente))
                    mala = fecha_mal_leida(fechas[i], azar)
                    fechas_bien.append(fuera(mala, anterior, siguiente))
            if numeros[i] is not None:
                numeros_bien.append(limpios[i] is None)
                cambiados = list(numeros)
                cambiados[i] = numero_mal_leido(numeros[i], azar)
                numeros_bien.append(corregidos(cambiados)[i] == numeros[i])
    acierto_fechas, n_fechas = exactitud(fechas_bien)
    acierto_numeros, n_numeros = exactitud(numeros_bien)
    partes = [(acierto_fechas, n_fechas), (acierto_numeros, n_numeros)]
    con_casos = [(a, n) for a, n in partes if n]
    metrica = sum(a for a, _ in con_casos) / len(con_casos) if con_casos else 0.0
    return Medicion(
        metrica,
        n_fechas + n_numeros,
        {
            "acierto_de_fechas": round(acierto_fechas, 4),
            "fechas": n_fechas,
            "acierto_de_numeros": round(acierto_numeros, 4),
            "numeros": n_numeros,
            "holgura_global": modelo.holgura_global if isinstance(modelo, ModeloDeSeries) else HOLGURA_DE_HOY,
        },
    )


# -- la lectura probabilística: el modelo de palabra y la certeza de cada dato (2026-12-02) -------------------
#
# El operador: «necesito que el bot tenga la autonomía y la habilidad de
# entrenarse, en lo que decide, con seguridad dentro de todas las
# probabilidades». Los dos aprenden de lo que el bot decide y de lo que el
# operador confirma, y los frenos son los de siempre y uno más:
#
# * lo que el bot confirmó con muchísima seguridad entra a practicar, débil, y
#   **nunca a medir**: la prueba es sólo de oro (la semilla y la Revisión);
# * un modelo nuevo se adopta sólo si mejora con margen sobre libros apartados
#   (``decidir_la_adopcion``) y retrocede solo si cae en vivo;
# * la métrica es la **cobertura segura**: cuánto se confirma *si* el error
#   entre lo confirmado queda, por su cota de Wilson, bajo el objetivo; si no,
#   vale 0. Confirmar mucho y equivocarse no puede ganar nunca.

#: La palabra: desde qué probabilidad se da por segura y con qué error máximo.
UMBRAL_DE_LA_PALABRA = 0.8
OBJETIVO_DE_LA_PALABRA = 0.02
#: Con cuántos datos confirmados y medidos de un campo, como mínimo, se le
#: puede dar la autonomía (además de que su cota de Wilson quede bajo el objetivo).
MINIMO_PARA_LA_AUTONOMIA = 30


def armar_palabra(fuentes: FuentesParaAprender, comprobar: Comprobar) -> Datos:
    """La semilla de oro, lo que el operador miró (oro) y lo que el bot confirmó seguro (débil), por libro."""
    from .motor_de_lectura import semilla_de_palabra

    propios = getattr(fuentes, "ejemplos_de_palabra", lambda: [])()
    casos: list[Ejemplo] = []
    for dato in [*semilla_de_palabra(), *propios]:
        if not isinstance(dato, Mapping) or not isinstance(dato.get("rasgos"), Mapping):
            continue
        sitio = str(dato.get("sitio") or "")
        casos.append(
            Ejemplo(
                rasgos={str(k): float(v) for k, v in dato["rasgos"].items()},
                etiqueta="1" if dato.get("etiqueta") else "0",
                peso=float(dato.get("peso") if dato.get("peso") is not None else 1.0),
                libro=str(dato.get("libro") or sitio.split("-", 1)[0] or "") or None,
                oro=bool(dato.get("oro", True)),
                extra={"sitio": sitio, "fecha": str(dato.get("fecha") or "")},
            )
        )
        if len(casos) % 5000 == 0:
            comprobar()
    practica, prueba = partir_por_libro(casos, lambda caso: caso.libro)
    oro = sum(1 for caso in casos if caso.oro)
    return Datos(
        practica=practica,
        prueba=[caso for caso in prueba if caso.oro],
        oro=oro,
        debiles=len(casos) - oro,
        resumen={"ejemplos": len(casos), "de_la_revision": sum(1 for d in propios if d.get("oro"))},
    )


def entrenar_palabra(practica: list, comprobar: Comprobar):
    from ..domain.modelos_base import RegresionLogistica

    return RegresionLogistica.entrenar(practica, epocas=30, tasa=0.3, comprobar=comprobar)


def _cobertura_segura(seguros: list[bool], total: int, objetivo: float) -> tuple[float, int, float]:
    from ..domain.calibracion import wilson_superior

    errores = sum(1 for ok in seguros if not ok)
    cota = wilson_superior(errores, len(seguros)) if seguros else 1.0
    cobertura = len(seguros) / total if total else 0.0
    return (cobertura if seguros and cota <= objetivo else 0.0), errores, cota


def medir_palabra(modelo: object | None, casos: list) -> Medicion:
    """La cobertura segura por sitio: la parte de sitios cuya mejor forma pasa de 0,8 sin pasarse del error."""
    from ..domain.indice_probabilistico import PesosDelIndice
    from ..domain.modelos_base import RegresionLogistica
    from .motor_de_lectura import modelo_de_partida

    pesos = PesosDelIndice(modelo=modelo if isinstance(modelo, RegresionLogistica) else modelo_de_partida())
    por_sitio: dict[str, list[tuple[float, bool]]] = {}
    for caso in casos:
        por_sitio.setdefault(str(caso.extra.get("sitio")), []).append(
            (pesos.probabilidad(caso.rasgos), caso.etiqueta == "1")
        )
    mejores: list[tuple[float, bool]] = []
    for lista in por_sitio.values():
        razones = [p / max(1e-9, 1.0 - p) for p, _ in lista]
        k = max(range(len(lista)), key=razones.__getitem__)
        mejores.append((razones[k] / (1.0 + sum(razones)), lista[k][1]))
    seguros = [ok for p, ok in mejores if p >= UMBRAL_DE_LA_PALABRA]
    metrica, errores, cota = _cobertura_segura(seguros, len(mejores), OBJETIVO_DE_LA_PALABRA)
    acierto, _ = exactitud(ok for _, ok in mejores)
    return Medicion(
        metrica,
        len(mejores),
        {
            "acierto_de_la_mejor": round(acierto, 4),
            "seguros": len(seguros),
            "errores_entre_los_seguros": errores,
            "cota_de_wilson": round(cota, 4),
        },
    )


def armar_certeza(fuentes: FuentesParaAprender, comprobar: Comprobar) -> Datos:
    """La probabilidad que el bot dio a cada dato que el operador miró, y si acertó: todo de oro."""
    certezas = getattr(fuentes, "certezas", lambda: [])()
    casos = [
        Ejemplo(
            rasgos={"probabilidad": float(c.get("probabilidad") or 0.0)},
            etiqueta="1" if c.get("acierto") else "0",
            libro=str(c.get("libro") or "") or None,
            oro=True,
            extra={
                "campo": str(c.get("campo") or ""),
                "estado": str(c.get("estado") or ""),
                "control": bool(c.get("control")),
                "fecha": str(c.get("fecha") or ""),
            },
        )
        for c in certezas
        if isinstance(c, Mapping) and c.get("campo") and c.get("probabilidad") is not None
    ]
    practica, prueba = partir_por_libro(casos, lambda caso: caso.libro)
    return Datos(
        practica=practica,
        prueba=prueba,
        oro=len(casos),
        debiles=0,
        resumen={"datos_medidos": len(casos), "de_control": sum(1 for c in casos if c.extra.get("control"))},
    )


def entrenar_certeza(practica: list, comprobar: Comprobar):
    """El Platt y el umbral de cada dato, y los datos que ganan la autonomía."""
    from ..domain.calibracion import Platt, logit, umbral_para
    from ..domain.certeza_de_campos import CalibracionDeCampos
    from .certeza import OBJETIVO_DE_ERROR

    por_campo: dict[str, list] = {}
    for caso in practica:
        por_campo.setdefault(str(caso.extra.get("campo")), []).append(caso)
    platt, umbral, autonomos = {}, {}, []
    for campo, lista in por_campo.items():
        comprobar()
        aciertos = [caso.etiqueta == "1" for caso in lista]
        if len(lista) < MINIMO_PARA_LA_AUTONOMIA:
            continue
        ajuste = Platt.ajustar([logit(caso.rasgos["probabilidad"]) for caso in lista], aciertos)
        platt[campo] = ajuste
        calibradas = [ajuste.probabilidad(logit(caso.rasgos["probabilidad"])) for caso in lista]
        tau = umbral_para(calibradas, aciertos, OBJETIVO_DE_ERROR, minimo_de_casos=MINIMO_PARA_LA_AUTONOMIA)
        if tau is not None:
            umbral[campo] = tau
            autonomos.append(campo)
    return CalibracionDeCampos(platt=platt, umbral=umbral, autonomos=tuple(sorted(autonomos)))


def medir_certeza(modelo: object | None, casos: list) -> Medicion:
    """La cobertura segura de los datos: cuántos se confirman sin que su error pase del objetivo.

    La línea base es lo que el bot confirma hoy (su estado al decidir).
    """
    from ..domain.calibracion import logit
    from ..domain.certeza_de_campos import CalibracionDeCampos
    from .certeza import OBJETIVO_DE_ERROR

    confirmados: list[bool] = []
    for caso in casos:
        campo = str(caso.extra.get("campo"))
        if isinstance(modelo, CalibracionDeCampos):
            ajuste = modelo.platt.get(campo)
            if ajuste is None or campo not in modelo.umbral:
                continue
            p = ajuste.probabilidad(logit(caso.rasgos["probabilidad"]))
            confirmado = p >= modelo.umbral[campo]
        else:
            confirmado = caso.extra.get("estado") == "confirmado"
        if confirmado:
            confirmados.append(caso.etiqueta == "1")
    metrica, errores, cota = _cobertura_segura(confirmados, len(casos), OBJETIVO_DE_ERROR)
    return Medicion(
        metrica,
        len(casos),
        {"confirmados": len(confirmados), "errores": errores, "cota_de_wilson": round(cota, 4)},
    )


# -- los cuatro ---------------------------------------------------------------------------------------------


def _fecha_del_caso(caso: object) -> str:
    if isinstance(caso, Ejemplo):
        return str(caso.extra.get("fecha") or "")
    return str(getattr(caso, "fecha", "") or "")


ESPECIFICACIONES: tuple[Especificacion, ...] = (
    Especificacion(
        nombre="formato",
        titulo="Reconocer el formato",
        metrica="exactitud de la habilidad por hoja",
        armar=armar_formato,
        entrenar=entrenar_formato,
        medir=medir_formato,
        como_dict=lambda m: m.como_dict(),
        de_dict=ModeloDeFormato.de_dict,
        fecha_de=_fecha_del_caso,
        medir_aparte=medir_lo_desconocido,
    ),
    Especificacion(
        nombre="nombres",
        titulo="Leer nombres y cédulas",
        metrica="acierto de palabra sobre lo confirmado por el operador",
        armar=armar_nombres,
        entrenar=entrenar_nombres,
        medir=medir_nombres,
        como_dict=lambda m: m.como_dict(),
        de_dict=ModeloDeNombres.de_dict,
        fecha_de=_fecha_del_caso,
    ),
    Especificacion(
        nombre="series",
        titulo="Fechas y números",
        metrica="acierto al descubrir una cifra cambiada sin marcar la buena",
        armar=armar_series,
        entrenar=entrenar_series,
        medir=medir_series,
        como_dict=lambda m: m.como_dict(),
        de_dict=ModeloDeSeries.de_dict,
        fecha_de=_fecha_del_caso,
    ),
    Especificacion(
        nombre="costuras",
        titulo="Dónde cortar",
        metrica="acierto en las costuras fuera del margen sin preguntar a la IA",
        armar=armar_costuras,
        entrenar=entrenar_costuras,
        medir=medir_costuras,
        como_dict=lambda m: m.como_dict(),
        de_dict=ModeloDeCosturas.de_dict,
        fecha_de=_fecha_del_caso,
    ),
    Especificacion(
        nombre="palabra",
        titulo="La probabilidad de cada palabra del manuscrito",
        metrica="cobertura segura: sitios con P ≥ 0,8 sin pasar del 2 % de error (cota de Wilson)",
        armar=armar_palabra,
        entrenar=entrenar_palabra,
        medir=medir_palabra,
        como_dict=lambda m: m.como_dict(),
        de_dict=lambda d: _de_dict_palabra(d),
        fecha_de=_fecha_del_caso,
    ),
    Especificacion(
        nombre="certeza",
        titulo="La certeza de cada dato y su autonomía",
        metrica="cobertura segura: datos confirmados sin pasar del 1 % de error (cota de Wilson)",
        armar=armar_certeza,
        entrenar=entrenar_certeza,
        medir=medir_certeza,
        como_dict=lambda m: m.como_dict(),
        de_dict=lambda d: _de_dict_certeza(d),
        fecha_de=_fecha_del_caso,
    ),
)


def _de_dict_palabra(datos: Mapping):
    from ..domain.modelos_base import RegresionLogistica

    return RegresionLogistica.de_dict(datos)


def _de_dict_certeza(datos: Mapping):
    from ..domain.certeza_de_campos import CalibracionDeCampos

    return CalibracionDeCampos.de_dict(datos)

POR_NOMBRE = {especificacion.nombre: especificacion for especificacion in ESPECIFICACIONES}


def construir(nombre: str, parametros: Mapping) -> object | None:
    """El modelo del dominio desde su JSON guardado; ``None`` si el nombre no es de ninguno."""
    especificacion = POR_NOMBRE.get(nombre)
    return especificacion.de_dict(parametros) if especificacion is not None else None
