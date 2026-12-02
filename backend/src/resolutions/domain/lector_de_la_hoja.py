"""El lector de la hoja de pie a cabeza: sus instrucciones, su esquema y cómo se valida lo que contesta (2026-12-02).

El operador: «perfecciona el prompt, dale más alcance… que el bot pueda
entender un manuscrito completo de pie a cabeza». Hasta hoy el paleógrafo
devolvía texto plano, y los datos se sacaban después con expresiones
regulares o con una IA que ya no veía la imagen. Este lector ve la hoja
entera y sus franjas ampliadas en un solo mensaje y contesta **en JSON**:

* los renglones en orden, literales, cada uno con su región (membrete,
  encabezado, cuerpo, margen, firmas, sello, pie);
* las palabras dudosas con hasta tres alternativas que los trazos permitan
  -- entran al índice probabilístico como hipótesis, no como votos --;
* los datos (número, folio, fecha, alumnos, examen, cédula, lugar, órgano,
  personas con su papel), **cada uno con la cita exacta de su renglón**.

Lo que contesta no se cree a ciegas: ``validar_hoja`` descarta todo dato
cuya cita no esté en su renglón o cuyo valor no esté en su cita. Un dato sin
cita en el papel es un dato inventado, y aquí no se inventa.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher

#: Cambia cuando cambian las instrucciones o el esquema: entra en la clave de la caché.
VERSION_DEL_ESQUEMA = "hoja-2026-12-02b"

INSTRUCCIONES_DEL_LECTOR_DE_LA_HOJA = """Eres paleógrafo y archivista. Lees documentos universitarios colombianos antiguos, manuscritos y mecanografiados: actas de grado, actas de exámenes preparatorios y supletorios, resoluciones, actas de consejos y comités, historias académicas y formularios como la «Forma F3-19».

Recibes VARIAS IMÁGENES DE LA MISMA HOJA: la primera es la hoja completa; las siguientes son franjas ampliadas de esa hoja, de arriba abajo, que se solapan un poco. Usa la hoja completa para el orden y las franjas para leer cada trazo. Lo que se repite en el solape se escribe UNA sola vez.

LEE LA HOJA ENTERA, de arriba abajo y de izquierda a derecha, sin saltarte nada: membrete, número de folio de la esquina, encabezado, cuerpo, notas al margen, entrerrenglones, tachaduras (escribe lo tachado entre ~~ ~~ si se lee), sellos, firmas y el pie.

1. «renglones»: cada renglón en el orden del papel, con su «region» (membrete, encabezado, cuerpo, margen, firmas, sello o pie) y su «texto» LITERAL:
   - no corrijas la ortografía ni modernices nada;
   - conserva las abreviaturas de la época tal como están (Sr., Dr., Dn., Dña., Mª, Pbro., Gral., Ldo., Vto. Bno.) y las letras voladas;
   - los números como están escritos (en cifras o en letras); las fechas en letras, tal cual;
   - LOS AÑOS Y LAS CIFRAS SE COPIAN CIFRA POR CIFRA, como se ven: nunca los deduzcas, los corrijas ni los completes por lo que «debería» decir.
2. «dudas»: por cada palabra que no lees con seguridad, escribe en el texto tu mejor lectura y en «dudas» esa palabra con hasta 3 «alternativas» QUE LOS TRAZOS PERMITAN. Nunca cambies un apellido raro por uno común: un apellido se lee letra por letra, como esté escrito. Si en la hoja el mismo nombre aparece varias veces, compara las apariciones antes de decidir. Lo que no se puede leer de ninguna forma es [ilegible].
3. «campos»: SOLO lo que está escrito en esta hoja; cada dato con «cita» (copia EXACTA del pedazo del renglón donde está) y «renglon» (su número en «renglones»). Si un dato no está, va null. NUNCA lo inventes, lo completes ni lo deduzcas de otra hoja o del contexto.
   - «alumnos»: SOLO las personas examinadas, graduadas o a quienes se refiere el documento; NUNCA el presidente, el secretario, el rector, el decano, los jurados ni los firmantes (esos van en «personas» con su «rol»).
   - «fecha»: el «literal» como está escrito y «dia», «mes» y «anio» en números SOLO si el texto los dice.
   - «examen»: la «clase» (primer preparatorio, segundo preparatorio, supletorio, final, de grado…) y la materia o el título, si se dicen.
4. No resumas, no comentes, no expliques: contesta SOLO el JSON del esquema."""

_DATO = {
    "type": ["object", "null"],
    "properties": {
        "valor": {"type": ["string", "null"]},
        "cita": {"type": "string"},
        "renglon": {"type": ["integer", "null"]},
    },
    "required": ["valor", "cita", "renglon"],
}

ESQUEMA_DE_LA_HOJA: dict = {
    "type": "object",
    "properties": {
        "tipo": {"type": ["string", "null"]},
        "renglones": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "n": {"type": "integer"},
                    "region": {
                        "type": "string",
                        "enum": [
                            "membrete",
                            "encabezado",
                            "cuerpo",
                            "margen",
                            "firmas",
                            "sello",
                            "pie",
                        ],
                    },
                    "texto": {"type": "string"},
                    "dudas": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "palabra": {"type": "string"},
                                "alternativas": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                            },
                            "required": ["palabra", "alternativas"],
                        },
                    },
                },
                "required": ["n", "region", "texto", "dudas"],
            },
        },
        "campos": {
            "type": "object",
            "properties": {
                "numero": _DATO,
                "folio": _DATO,
                "cedula": _DATO,
                "lugar": _DATO,
                "organo": _DATO,
                "fecha": {
                    "type": ["object", "null"],
                    "properties": {
                        "literal": {"type": "string"},
                        "dia": {"type": ["integer", "null"]},
                        "mes": {"type": ["integer", "null"]},
                        "anio": {"type": ["integer", "null"]},
                        "cita": {"type": "string"},
                        "renglon": {"type": ["integer", "null"]},
                    },
                    "required": ["literal", "dia", "mes", "anio", "cita", "renglon"],
                },
                "alumnos": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "nombre": {"type": "string"},
                            "cita": {"type": "string"},
                            "renglon": {"type": ["integer", "null"]},
                        },
                        "required": ["nombre", "cita", "renglon"],
                    },
                },
                "examen": {
                    "type": ["object", "null"],
                    "properties": {
                        "clase": {"type": ["string", "null"]},
                        "materia_o_titulo": {"type": ["string", "null"]},
                        "cita": {"type": "string"},
                        "renglon": {"type": ["integer", "null"]},
                    },
                    "required": ["clase", "materia_o_titulo", "cita", "renglon"],
                },
                "personas": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "nombre": {"type": "string"},
                            "rol": {"type": "string"},
                            "cita": {"type": "string"},
                            "renglon": {"type": ["integer", "null"]},
                        },
                        "required": ["nombre", "rol", "cita", "renglon"],
                    },
                },
            },
            "required": [
                "numero",
                "folio",
                "cedula",
                "lugar",
                "organo",
                "fecha",
                "alumnos",
                "examen",
                "personas",
            ],
        },
    },
    "required": ["tipo", "renglones", "campos"],
}


@dataclass(frozen=True, slots=True)
class RenglonLeido:
    n: int
    region: str
    texto: str
    #: (palabra, (alternativas…)) de lo que el lector no leyó seguro.
    dudas: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True, slots=True)
class DatoLeido:
    """Un dato de la hoja con su cita del papel."""

    campo: str
    valor: str
    cita: str
    renglon: int | None
    #: Lo demás que trae: el rol de una persona, la clase del examen, el día de la fecha…
    extra: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class HojaLeida:
    tipo: str | None
    renglones: tuple[RenglonLeido, ...]
    datos: tuple[DatoLeido, ...]
    #: Lo que la validación descartó, y por qué.
    descartados: tuple[str, ...] = ()

    @property
    def texto(self) -> str:
        return "\n".join(renglon.texto for renglon in self.renglones)

    def de(self, campo: str) -> tuple[DatoLeido, ...]:
        return tuple(dato for dato in self.datos if dato.campo == campo)

    def alternativas(self, lector: str) -> list[tuple[str, str, tuple[str, ...]]]:
        """Las dudas con sus alternativas, como las recibe el índice probabilístico."""
        return [
            (lector, palabra, alternativas)
            for renglon in self.renglones
            for palabra, alternativas in renglon.dudas
        ]


def _plano(texto: object) -> str:
    plano = (
        unicodedata.normalize("NFD", str(texto or ""))
        .encode("ascii", "ignore")
        .decode()
        .upper()
    )
    return re.sub(r"[^A-Z0-9]+", " ", plano).strip()


def _entero(valor: object) -> int | None:
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return valor
    if isinstance(valor, str) and valor.strip().isdigit():
        return int(valor.strip())
    return None


def leer_la_respuesta(texto: str | None) -> HojaLeida | None:
    """La hoja leída de la respuesta del lector, o ``None`` si no es un JSON entero y válido.

    Un JSON a medias no se arregla ni se aprovecha: el que llama relee.
    """
    if not texto:
        return None
    limpio = texto.strip()
    if limpio.startswith("```"):
        limpio = re.sub(r"^```(?:json)?\s*|\s*```$", "", limpio)
    try:
        datos = json.loads(limpio)
    except (ValueError, TypeError):
        return None
    if not isinstance(datos, Mapping) or not isinstance(datos.get("renglones"), list):
        return None
    renglones: list[RenglonLeido] = []
    for k, renglon in enumerate(datos["renglones"], start=1):
        if not isinstance(renglon, Mapping):
            continue
        dudas = tuple(
            (
                str(d.get("palabra") or ""),
                tuple(str(a) for a in (d.get("alternativas") or []) if str(a).strip())[
                    :3
                ],
            )
            for d in (renglon.get("dudas") or [])
            if isinstance(d, Mapping) and str(d.get("palabra") or "").strip()
        )
        renglones.append(
            RenglonLeido(
                n=_entero(renglon.get("n")) or k,
                region=str(renglon.get("region") or "cuerpo"),
                texto=str(renglon.get("texto") or ""),
                dudas=dudas,
            )
        )
    campos = datos.get("campos") if isinstance(datos.get("campos"), Mapping) else {}
    leidos: list[DatoLeido] = []
    for campo in ("numero", "folio", "cedula", "lugar", "organo"):
        dato = campos.get(campo)
        if isinstance(dato, Mapping) and str(dato.get("valor") or "").strip():
            leidos.append(
                DatoLeido(
                    campo,
                    str(dato["valor"]).strip(),
                    str(dato.get("cita") or ""),
                    _entero(dato.get("renglon")),
                )
            )
    fecha = campos.get("fecha")
    if isinstance(fecha, Mapping) and str(fecha.get("literal") or "").strip():
        leidos.append(
            DatoLeido(
                "fecha",
                str(fecha["literal"]).strip(),
                str(fecha.get("cita") or ""),
                _entero(fecha.get("renglon")),
                {
                    "dia": _entero(fecha.get("dia")),
                    "mes": _entero(fecha.get("mes")),
                    "anio": _entero(fecha.get("anio")),
                },
            )
        )
    examen = campos.get("examen")
    if isinstance(examen, Mapping) and (
        examen.get("clase") or examen.get("materia_o_titulo")
    ):
        valor = " ".join(
            str(examen.get(k) or "").strip() for k in ("clase", "materia_o_titulo")
        ).strip()
        leidos.append(
            DatoLeido(
                "examen", valor, str(examen.get("cita") or ""), _entero(examen.get("renglon")),
                {"clase": examen.get("clase"), "materia_o_titulo": examen.get("materia_o_titulo")},
            )
        )  # fmt: skip
    for alumno in campos.get("alumnos") or []:
        if isinstance(alumno, Mapping) and str(alumno.get("nombre") or "").strip():
            leidos.append(
                DatoLeido(
                    "alumno",
                    str(alumno["nombre"]).strip(),
                    str(alumno.get("cita") or ""),
                    _entero(alumno.get("renglon")),
                )
            )
    for persona in campos.get("personas") or []:
        if isinstance(persona, Mapping) and str(persona.get("nombre") or "").strip():
            leidos.append(
                DatoLeido(
                    "persona", str(persona["nombre"]).strip(), str(persona.get("cita") or ""), _entero(persona.get("renglon")),
                    {"rol": str(persona.get("rol") or "")},
                )
            )  # fmt: skip
    tipo = datos.get("tipo")
    return HojaLeida(
        tipo=str(tipo) if tipo else None, renglones=tuple(renglones), datos=tuple(leidos)
    )


#: Cuánto se tiene que parecer la cita a un pedazo de su renglón.
PARECIDO_DE_LA_CITA = 0.85


def _esta_en(cita: str, texto: str) -> bool:
    """Si la cita está en el texto, tolerando alguna letra (la cita la copia el mismo lector)."""
    a, b = _plano(cita), _plano(texto)
    if not a:
        return False
    if a in b:
        return True
    largo = len(a)
    return any(
        SequenceMatcher(None, a, b[i : i + largo], autojunk=False).ratio()
        >= PARECIDO_DE_LA_CITA
        for i in range(0, max(1, len(b) - largo + 1))
    )


def _valor_en_la_cita(dato: DatoLeido) -> bool:
    """Si las palabras del valor están en la cita: un nombre que la cita no trae es inventado."""
    if dato.campo == "fecha":
        return True  # la fecha se escribe en letras: el literal es la cita
    palabras = [p for p in _plano(dato.valor).split() if len(p) > 1 or p.isdigit()]
    cita = _plano(dato.cita)
    presentes = sum(1 for p in palabras if _esta_en(p, cita))
    if dato.campo in ("alumno", "persona"):
        # Un nombre, entero: un apellido que la cita no trae es un apellido inventado.
        return bool(palabras) and presentes == len(palabras)
    return bool(palabras) and presentes * 2 > len(palabras)


def validar_hoja(hoja: HojaLeida) -> HojaLeida:
    """La hoja sin los datos cuya cita no está en su renglón ni en la hoja, o cuyo valor no está en su cita."""
    por_numero = {renglon.n: renglon.texto for renglon in hoja.renglones}
    todo = hoja.texto
    buenos: list[DatoLeido] = []
    descartados = list(hoja.descartados)
    for dato in hoja.datos:
        renglon = por_numero.get(dato.renglon) if dato.renglon is not None else None
        en_su_sitio = bool(renglon) and _esta_en(dato.cita, renglon or "")
        if not dato.cita.strip():
            descartados.append(f"{dato.campo} «{dato.valor}»: sin cita del papel")
        elif not en_su_sitio and not _esta_en(dato.cita, todo):
            descartados.append(
                f"{dato.campo} «{dato.valor}»: la cita «{dato.cita}» no está en la hoja"
            )
        elif not _valor_en_la_cita(dato):
            descartados.append(
                f"{dato.campo} «{dato.valor}»: no está en su cita «{dato.cita}»"
            )
        else:
            buenos.append(dato)
    return HojaLeida(
        tipo=hoja.tipo,
        renglones=hoja.renglones,
        datos=tuple(buenos),
        descartados=tuple(descartados),
    )


def contexto_del_libro(
    *,
    tipo: str | None = None,
    anios: tuple[int, int] | None = None,
    organo: str | None = None,
    nombres: Sequence[str] = (),
) -> str:
    """El encabezado del mensaje: lo que se sabe del libro, sólo como candidato («escríbelo sólo si lo ves»)."""
    partes = ["Hoja de un libro"]
    if tipo:
        partes.append(f"de {tipo}")
    if organo:
        partes.append(f"del {organo}")
    if anios:
        partes.append(f"de los años {anios[0]} a {anios[1]}")
    linea = " ".join(partes) + "."
    if nombres:
        lista = "; ".join(dict.fromkeys(n.strip() for n in nombres if n and n.strip()))
        linea += (
            f" Personas ya leídas en otras hojas de este libro (SOLO como ayuda: escribe un nombre SOLO si lo ves"
            f" escrito en ESTA hoja, letra por letra): {lista}."
        )
    return linea
