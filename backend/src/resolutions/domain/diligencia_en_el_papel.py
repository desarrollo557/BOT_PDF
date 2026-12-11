"""Cada parámetro de la diligencia de posesión, comprobado contra el papel.

El operador, 2026-12-10, con el libro de formularios de 1947-1951 (UPD3859677)
delante: «necesito que cada parámetro, absolutamente cada parámetro extraído
del papel, sea comprobado y el bot se asegure de que está correcto comparando
siempre con el papel como fuente principal». 174 de sus 431 PDF salían «CARGO
ILEGIBLE», otros «PRACTICARTO INTERNA», «PREPARADOR POR CANCUSO» o «PRACTICANTE
DENTISTA» donde el papel dice «Practicante Interno», y uno lleno «SIN
DILIGENCIAR».

Por qué: en el formulario los datos van a mano y Tesseract no ve la tinta; la
IA del acta lee el *texto* del OCR, no la imagen, y de lo deformado saca un
cargo que no está en la hoja. Nadie miraba el papel.

Aquí, la regla:

* la IA con visión **transcribe a ciegas** cada renglón de la hoja -- sin ver
  lo que se extrajo, para que no lo confirme por complacencia --
  (``INSTRUCCIONES_PARA_LEER_LA_DILIGENCIA``);
* ``comprobar_la_diligencia`` compara campo por campo: lo que dicen igual queda
  **confirmado**; lo que difiere se cambia por lo del papel si otra lectura de
  la hoja lo respalda, y si no, el agente deja lo más probable entre lo leído
  -- el papel, salvo que sea otra cosa del todo -- y lo dice para la Revisión.

Nunca se inventa: sólo se elige entre valores leídos ([[no-inventar-evidencia]]).
"""

from __future__ import annotations

import difflib
import json
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from .acta_grado import (
    DILIGENCIA_DE_POSESION,
    POSESION_DEL_CARGO,
    SIN_DILIGENCIAR,
    _plano,
    es_nombre_de_persona,
    fecha_en_toda_la_hoja,
    jurado_o_posesion,
)
from .esqueleto_de_nombres import es_cargo_con_sentido, quitar_como_fue_nombrado
from .etiquetas_del_formato import (
    CEDULA,
    FECHA_DE_LA_DILIGENCIA,
    NUMERO_DE_LA_DILIGENCIA,
    cedula_del_renglon,
    numero_del_renglon,
)

#: Lo que se le pide junto a la imagen: siempre lo mismo, para que la caché sirva.
PEDIDO_DE_LA_DILIGENCIA = "Transcribe los renglones de la diligencia de posesión de esta hoja."

INSTRUCCIONES_PARA_LEER_LA_DILIGENCIA = """Eres paleógrafo del archivo de la Universidad de Cartagena. Ves UNA hoja: una diligencia de posesión de un cargo. Puede ser un formulario impreso con los datos escritos a mano o a máquina en los renglones, o un acta escrita toda a mano.

Tu trabajo es COPIAR lo que está escrito en ESTA hoja, renglón por renglón, letra por letra. No interpretes, no completes, no corrijas la ortografía del papel y no adivines por el contexto: un dato que no está escrito en esta hoja no existe.

- Renglón en blanco (formulario sin llenar): "".
- Hay tinta pero no se entiende: "?". Si sólo se entiende una parte, copia esa parte y pon "?" en lugar de cada palabra que no se entiende.

Los datos:
- "numero": el número tras «Diligencia de Posesión No.» (o el del acta). Sólo las cifras.
- "dia", "mes", "anio": la fecha de la diligencia como está escrita («dos», «Diciembre», «1947»). En el formulario el año impreso «194_» se completa con la cifra escrita a mano.
- "nombre": quien toma posesión, el escrito tras «el Señor», «la Señorita» o «compareció», completo, con sus iniciales. NUNCA el Decano, el Rector ni el Secretario.
- "cargo": lo escrito tras «tomar posesión del cargo de» y antes de «con sueldo» o de «para que fue nombrado». Es un oficio: copia cada palabra como está escrita. Si lleva la asignatura entre comillas o tras un guion («Preparador "Cirugía Experimental"»), cópiala también.
- "nombrado_en": CÓMO fue nombrado, lo escrito tras «que fue nombrado en» («propiedad por concurso», «interinidad por 90 días», «ad honorem»). Esto NUNCA va en el cargo.
- "cedula": el número tras «Cédula de Ciudadanía No.», sólo las cifras.
- "en_blanco": true SOLO si el formulario está sin llenar: ningún renglón tiene nada escrito.

Responde SOLO con JSON, sin comentarios:
{"numero":"","dia":"","mes":"","anio":"","nombre":"","cargo":"","nombrado_en":"","cedula":"","en_blanco":false}"""

#: La tercera mirada, sólo al renglón del cargo y ampliado, donde el OCR
#: contradice a la IA (2026-12-11). Siempre el mismo, para que la caché sirva.
PEDIDO_DEL_RENGLON_DEL_CARGO = (
    "En esta franja de la diligencia, copia en \"cargo\" letra por letra lo escrito a mano en el renglón que "
    "sigue a «tomar posesión del cargo de», antes de «con sueldo». Deja vacíos los demás datos."
)

#: Y el renglón de la etiqueta de cada parámetro, recortado (``etiquetas_del_formato``):
#: el dato se busca donde el formato dice que está (el operador, 2026-12-11).
PEDIDO_DEL_RENGLON_DE_LA_CEDULA = (
    "En esta franja de la diligencia, copia en \"cedula\" cifra por cifra el número escrito a mano tras "
    "«Cédula de Ciudadanía No.», antes de «Expedida en». Deja vacíos los demás datos."
)
PEDIDO_DEL_RENGLON_DEL_NUMERO = (
    "En esta franja de la diligencia, copia en \"numero\" cifra por cifra el número escrito tras "
    "«Diligencia de Posesión No.». Deja vacíos los demás datos."
)

#: La respuesta del renglón de una etiqueta, en JSON obligado por el esquema:
#: el modelo no puede contestar en prosa ni inventar otras llaves (Mistral,
#: ``response_format`` con ``json_schema``). Cadena vacía: no hay nada escrito.
ESQUEMA_DEL_RENGLON = {
    "type": "object",
    "properties": {"cedula": {"type": "string"}, "numero": {"type": "string"}},
    "required": ["cedula", "numero"],
    "additionalProperties": False,
}


def es_respuesta_del_renglon(texto: str) -> bool:
    """Si la respuesta es el objeto que pide ``ESQUEMA_DEL_RENGLON``: lo demás no se guarda en la caché."""
    try:
        datos = json.loads(texto)
    except (TypeError, ValueError):
        return False
    return isinstance(datos, dict) and all(isinstance(datos.get(llave), str) for llave in ("cedula", "numero"))


#: El renglón de la fecha de la diligencia, «En Cartagena, a los __ días del mes
#: de __ de 19__»: no la de la resolución que lo nombró («de fecha …»), que va
#: más abajo y es la que el OCR leía (UPD3859677, la 603, 2026-12-11).
PEDIDO_DEL_RENGLON_DE_LA_FECHA = (
    "En esta franja de la diligencia, copia la fecha escrita tras «En Cartagena, a los»: en \"dia\" el día "
    "como está escrito, en \"mes\" el mes y en \"anio\" el año entero (el «19» impreso con las cifras a mano). "
    "No copies la fecha de la resolución («de fecha»)."
)
ESQUEMA_DE_LA_FECHA = {
    "type": "object",
    "properties": {"dia": {"type": "string"}, "mes": {"type": "string"}, "anio": {"type": "string"}},
    "required": ["dia", "mes", "anio"],
    "additionalProperties": False,
}


def _del_tipo(valor: object, tipo: str) -> bool:
    """Si ``valor`` es del ``tipo`` del esquema JSON; un entero también vale escrito en cifras, como lo devuelve a veces la IA."""
    if tipo == "array":
        return isinstance(valor, list)
    if tipo == "integer":
        return (isinstance(valor, int) and not isinstance(valor, bool)) or (isinstance(valor, str) and valor.strip().isdigit())
    return isinstance(valor, str)


def responde_al_esquema(esquema: Mapping) -> Callable[[str], bool]:
    """Si la respuesta es un objeto con cada llave que ``esquema`` exige, del tipo que dice: lo demás no va a la caché."""
    requeridas = tuple(esquema.get("required", ()))
    propiedades = esquema.get("properties", {})

    def valida(texto: str) -> bool:
        try:
            datos = json.loads(texto)
        except (TypeError, ValueError):
            return False
        return isinstance(datos, dict) and all(
            _del_tipo(datos.get(llave), propiedades.get(llave, {}).get("type", "string")) for llave in requeridas
        )

    return valida


#: «por Resolución No. 8 de fecha 18 de junio de 1951»: la fecha que sigue.
_DE_FECHA = re.compile(r"DE\W{1,3}FECHA\W+(.{4,60})")


def fechas_de_la_resolucion(textos: Sequence[str]) -> list[date]:
    """La fecha de la resolución que nombró al posesionado, en cada lectura de la hoja que la trae."""
    halladas: list[date] = []
    for texto in textos:
        for encontrado in _DE_FECHA.finditer(_plano(texto or "")):
            fecha = fecha_en_toda_la_hoja(encontrado.group(1))
            if fecha is not None:
                halladas.append(fecha[0])
    return halladas


#: Las clases de lector que son la IA: la hoja, el cuerpo de cerca y el renglón de la etiqueta.
_LA_IA = frozenset({"la IA", "la IA de cerca", "la IA en su renglón"})

#: Lo que la IA dice cuando hay tinta pero no se entiende.
ILEGIBLE = "?"
#: Desde qué parecido lo del papel es otra lectura de lo mismo y no otra cosa.
PARECIDO_DE_LO_MISMO = 0.6
#: Desde qué parecido un trozo de otra lectura respalda lo del papel.
PARECIDO_QUE_RESPALDA = 0.85

def _norma(texto: str | None) -> str:
    """Mayúsculas sin tildes, sólo letras, cifras y espacios: para comparar."""
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", _plano(texto or ""))).strip()


def parecido(uno: str | None, otro: str | None) -> float:
    """Cuánto se parecen dos lecturas de lo mismo, de 0 a 1, sin tildes ni signos."""
    a, b = _norma(uno), _norma(otro)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def respaldado(visto: str, textos: Sequence[str], umbral: float = PARECIDO_QUE_RESPALDA) -> bool:
    """Si alguna otra lectura de la hoja trae lo visto en el papel, palabra por palabra o casi."""
    buscado = _norma(visto)
    if not buscado:
        return False
    largo = len(buscado.split())
    for texto in textos:
        palabras = _norma(texto).split()
        for tamano in {max(1, largo - 1), largo, largo + 1}:
            for inicio in range(0, max(1, len(palabras) - tamano + 1)):
                trozo = " ".join(palabras[inicio : inicio + tamano])
                if trozo and difflib.SequenceMatcher(None, buscado, trozo).ratio() >= umbral:
                    return True
    return False


def cargo_del_papel(cargo: str | None) -> str | None:
    """El cargo como lo escribe el nombre del PDF: sin cómo fue nombrado, con la asignatura.

    «Preparador "Cirugía Experimental"» es «PREPARADOR DE CIRUGIA EXPERIMENTAL»;
    «Preparador por concurso», «PREPARADOR».
    """
    if not cargo or not cargo.strip():
        return None
    plano = _plano(cargo)
    # La asignatura entre comillas o tras un guion, pegada al oficio: lleva su «de».
    plano = re.sub(r"^(\w+(?:\s+\w+)?)\s*(?:[\"'“”«»]|-\s)\s*(?!DE\b)", r"\1 DE ", plano)
    return quitar_como_fue_nombrado(_norma(plano)) or None


#: Desde qué parecido una palabra del renglón del cargo, leída por el OCR, no
#: contradice el cargo que leyó la IA: «ANTENA» es «INTERNO» deformado (0,62),
#: «ANTENNO» no es «PROFESOR» (0,13). UPD3859677, 2026-12-11.
PARECIDO_QUE_NO_DISPUTA = 0.5
#: Cuántas palabras del renglón cuentan: el oficio y lo que lo califica.
PALABRAS_DEL_RENGLON = 2
#: Cuántas letras de más o de menos admite la palabra que acaba igual.
LETRAS_DE_HOLGURA = 3
_RENGLON_DEL_CARGO = re.compile(
    r"POSESION\s+(?:DEL?\s+)?CARGO\s+DE\b(.*?)(?=\bCON\s+SUELDO\b|\bPARA\s+(?:QUE|EL|LA)\b|\bEN\s+REEMPLAZO\b|$)"
)
#: Lo que sigue al oficio y ya no es él: «en Prophiedad», «por concurso», «pro concurso».
_TRAS_EL_OFICIO = re.compile(r"\s(?:EN|POR|PRO|FOR|AD)\s.*$")


def _se_parecen(suya: str, leida: str) -> bool:
    """Si la palabra que leyó el OCR puede ser la del cargo, deformada.

    Se parecen (0,5) o acaban igual con un largo parecido: el OCR deforma la
    letra a mano de «Externo» en «ESLANO» u «OCEANO» y conserva la terminación
    (UPD3859677, las 28 y 19, 2026-12-11).
    """
    if difflib.SequenceMatcher(None, suya, leida).ratio() >= PARECIDO_QUE_NO_DISPUTA:
        return True
    return suya[-2:] == leida[-2:] and abs(len(suya) - len(leida)) <= LETRAS_DE_HOLGURA


def renglon_del_cargo(texto: str | None) -> str | None:
    """Las palabras que el OCR leyó en el renglón del cargo: lo de tras «posesión del cargo de».

    Sin cómo fue nombrado ni el sueldo, y sólo el oficio y lo que lo califica:
    «Intestinio en Prophiedad con sueldo…» es «INTESTINIO». ``None`` si la hoja
    no trae el renglón o lo trae en blanco.
    """
    hallado = _RENGLON_DEL_CARGO.search(_plano(texto or ""))
    if hallado is None:
        return None
    limpio = _TRAS_EL_OFICIO.sub("", " " + quitar_como_fue_nombrado(_norma(hallado.group(1))))
    palabras = [p for p in limpio.split() if len(p) >= 4 and not p.isdigit()][:PALABRAS_DEL_RENGLON]
    return " ".join(palabras) or None


def renglon_que_disputa(cargo: str | None, textos: Sequence[str]) -> str | None:
    """El renglón del cargo que lee el OCR y que contradice el ``cargo``; ``None`` si ninguno lo contradice.

    Lo contradice si ninguna lectura del OCR trae en ese renglón una palabra que
    se parezca a las del cargo. Sin renglón leído no hay disputa: el OCR no dijo
    nada. Dos miradas de la IA leen «Profesor» donde la mano escribe «Interno»
    (UPD3859677, la No. 61 y las 401, 405, 418, 2026-12-11).
    """
    del_cargo = [p for p in _norma(cargo).split() if len(p) >= 4][:PALABRAS_DEL_RENGLON]
    renglones = [renglon for renglon in (renglon_del_cargo(texto) for texto in textos) if renglon]
    if not del_cargo or not renglones:
        return None
    for renglon in renglones:
        if any(_se_parecen(suya, leida) for suya in del_cargo for leida in renglon.split()):
            return None
    return renglones[0]


def cargo_por_el_renglon(de_cerca: str | None, renglon: str, disputado: str | None) -> str | None:
    """El cargo que la tercera mirada lee en el renglón y el OCR respalda; ``None`` si no lo respalda.

    Mirado sólo el renglón, la IA tampoco distingue siempre «Interno» de
    «Externo» a mano: vale lo suyo sólo hasta la última palabra que se parece
    (0,6) a una del ``renglon`` del OCR -- «Interno en Neuropsiquiatría» frente a
    «INTESTINIO» es «INTERNO» --, si es un cargo y no es otra vez el ``disputado``
    (UPD3859677, 2026-12-11).
    """
    limpio = cargo_del_papel(_sin_lo_ilegible(de_cerca)[0])
    if not limpio:
        return None
    palabras = limpio.split()
    leidas = renglon.split()
    respaldadas = [
        indice
        for indice, palabra in enumerate(palabras)
        if len(palabra) >= 4
        and any(difflib.SequenceMatcher(None, palabra, leida).ratio() >= PARECIDO_DE_LO_MISMO for leida in leidas)
    ]
    if not respaldadas:
        return None
    cargo = " ".join(palabras[: respaldadas[-1] + 1])
    if not es_cargo_con_sentido(cargo) or (disputado and _norma(cargo) == _norma(disputado)):
        return None
    return cargo


def _sin_lo_ilegible(valor: str | None) -> tuple[str | None, bool]:
    """Lo que se entendió de un dato y si algo no se entendió (los «?» de la IA)."""
    if valor is None:
        return None, False
    if ILEGIBLE not in valor:
        return valor.strip(), False
    entendido = re.sub(r"\s+", " ", valor.replace(ILEGIBLE, " ")).strip(" .,-")
    return entendido or None, True


@dataclass(frozen=True, slots=True)
class LoVistoEnElPapel:
    """Lo que la IA copió de la hoja. ``None``: no lo dijo; ``""``: renglón en blanco; ``"?"``: no se entiende."""

    numero: str | None = None
    fecha: date | None = None
    #: La fecha como la copió, para decirla en la nota: «dos de Diciembre de 1947».
    fecha_escrita: str | None = None
    nombre: str | None = None
    cargo: str | None = None
    nombrado_en: str | None = None
    cedula: str | None = None
    en_blanco: bool = False

    @property
    def tiene_tinta(self) -> bool:
        """Si algún renglón trae algo escrito, aunque no se entienda."""
        return any(v for v in (self.numero, self.fecha_escrita, self.nombre, self.cargo, self.nombrado_en, self.cedula))


def leer_lo_visto(respuesta: str | None) -> LoVistoEnElPapel | None:
    """La respuesta de la IA como ``LoVistoEnElPapel``; ``None`` si no trae el JSON pedido."""
    if not respuesta:
        return None
    hallado = re.search(r"\{.*\}", respuesta, re.DOTALL)
    if hallado is None:
        return None
    try:
        datos = json.loads(hallado.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(datos, dict):
        return None

    def texto(clave: str) -> str | None:
        valor = datos.get(clave)
        if valor is None:
            return None
        return str(valor).strip()

    dia, mes, anio = texto("dia") or "", texto("mes") or "", texto("anio") or ""
    escrita = " de ".join(p for p in (dia, mes, anio) if p) or None
    fecha = None
    if dia and mes and anio and ILEGIBLE not in f"{dia}{mes}{anio}":
        hallada = fecha_en_toda_la_hoja(_plano(f"a los {dia} dias del mes de {mes} de {anio}"))
        fecha = hallada[0] if hallada else None
    cifras = {clave: re.sub(r"[^0-9?]", "", texto(clave) or "") or texto(clave) for clave in ("numero", "cedula")}
    return LoVistoEnElPapel(
        numero=cifras["numero"],
        fecha=fecha,
        fecha_escrita=escrita,
        nombre=texto("nombre"),
        cargo=texto("cargo"),
        nombrado_en=texto("nombrado_en"),
        cedula=cifras["cedula"],
        en_blanco=bool(datos.get("en_blanco")) and not any(texto(c) for c in ("nombre", "cargo", "cedula")),
    )


@dataclass(frozen=True, slots=True)
class Decision:
    """Qué valor queda en un campo, si el papel lo confirma, y lo que hay que decir de él."""

    valor: str | None
    confirmado: bool
    nota: str | None = None
    #: Si la nota pide mirarlo en el papel: va a Revisión.
    en_duda: bool = False
    #: Las cifras que dijo cada lector, sin repetir: con ellas la serie del libro
    #: decide el número que ninguna segunda lectura confirmó (2026-12-11).
    leidos: tuple[str, ...] = ()


def decidir(
    campo: str,
    extraido: str | None,
    visto: str | None,
    textos: Sequence[str] = (),
    *,
    otra: str | None = None,
    con_sentido=lambda valor: True,
    mismo=None,
) -> Decision:
    """El valor de un ``campo`` entre lo ``extraido``, lo ``visto`` en el papel y ``otra`` mirada al papel.

    1. Lo extraído y el papel dicen igual (sin tildes ni signos): confirmado.
    2. El papel en blanco o ilegible: queda lo extraído, a Revisión si lo hay.
    3. Lo del papel lo dicen dos fuentes -- las dos miradas, u otra lectura de
       la hoja --: lo del papel, confirmado.
    4. Lo extraído falta o no tiene sentido -- «PRACTICARTO INTERNA», «CARGO
       ILEGIBLE» --: lo del papel, a Revisión.
    5. Lo extraído tiene sentido y el papel, mirado una sola vez, dice otra
       cosa: queda lo extraído, a Revisión. Una mirada sola de la IA lee
       «PARDA» por «PARDO» (UPD3859677 hoja 210, 2026-12-10): no basta para
       cambiar lo que ya tiene sentido ([[margen-de-error-minimo]]).
    """
    mismo = mismo or (lambda a, b: _norma(a) == _norma(b))
    entendido, con_huecos = _sin_lo_ilegible(visto)
    otra_entendida, _ = _sin_lo_ilegible(otra)
    if visto is None:
        return Decision(extraido, False)
    if not entendido:
        if visto.strip() == "":
            if extraido:
                return Decision(
                    extraido, False, f"{campo}: el papel trae el renglón en blanco y se leyó «{extraido}»: revíselo en el papel", True
                )
            return Decision(None, True)
        return Decision(
            extraido, False, f"{campo}: en el papel no se entiende; queda «{extraido or 'sin dato'}»: revíselo en el papel", True
        )
    if extraido and mismo(extraido, entendido):
        return Decision(extraido, True)
    if con_huecos:
        # Lo del papel con palabras que no se entienden no reemplaza nada entero.
        if extraido and con_sentido(extraido):
            return Decision(
                extraido, False, f"{campo}: el papel dice «{visto}» y se leyó «{extraido}»: revíselo en el papel", True
            )
        return Decision(
            entendido if con_sentido(entendido) else extraido,
            False,
            f"{campo}: el papel dice «{visto}», en parte ilegible: revíselo en el papel",
            True,
        )
    ampliada = otra_entendida if otra_entendida and con_sentido(otra_entendida) else None
    if not con_sentido(entendido):
        if ampliada is None:
            return Decision(
                extraido, False, f"{campo}: el papel parece decir «{entendido}», que no es un {campo}: revíselo en el papel", True
            )
        # La primera mirada no leyó un cargo y la ampliada sí: vale la ampliada, sola.
        entendido, otra_entendida, ampliada = ampliada, None, None
    antes = f"se leyó «{extraido}» y " if extraido else ""
    if (not extraido or not con_sentido(extraido)) and ampliada and not mismo(entendido, ampliada):
        # Lo leído no sirve y las dos miradas no coinciden: la ampliada ve mejor
        # la letra a mano -- «Cirugía Experimental» donde la hoja entera leyó
        # «Química» (UPD3859677 hoja 123, 2026-12-10) --.
        return Decision(
            ampliada,
            False,
            f"{campo}: {antes}el papel dice «{ampliada}» de cerca y «{entendido}» de lejos; se dejó lo de cerca: revíselo en el papel",
            True,
        )
    if (otra_entendida and mismo(entendido, otra_entendida)) or respaldado(entendido, textos):
        return Decision(entendido, True, f"{campo}: {antes}el papel dice «{entendido}», dos veces" if extraido else None)
    if extraido and otra_entendida and mismo(extraido, otra_entendida):
        # La otra mirada dice lo extraído: dos fuentes contra una.
        return Decision(extraido, True)
    if not extraido or not con_sentido(extraido):
        return Decision(
            entendido, False, f"{campo}: {antes}el papel dice «{entendido}»; se dejó lo del papel: revíselo en el papel", True
        )
    distinto = "muy distinto" if parecido(extraido, entendido) < PARECIDO_DE_LO_MISMO else "una sola vez"
    return Decision(
        extraido,
        False,
        f"{campo}: se leyó «{extraido}» y el papel parece decir «{entendido}» ({distinto}): queda lo leído, revíselo en el papel",
        True,
    )


#: Cuántas cifras distintas tiene, a lo sumo, otra lectura del mismo número:
#: más, es otra cosa leída (basura del OCR), no una cifra en disputa.
CIFRAS_EN_DISPUTA = 2


def le_falta_una_cifra(corto: str, largo: str) -> bool:
    """Si ``corto`` es ``largo`` con una cifra perdida: «581630» de «5816302» (UPD3859677, 2026-12-11)."""
    if len(largo) != len(corto) + 1:
        return False
    return any(largo[:i] + largo[i + 1 :] == corto for i in range(len(largo)))


def _en_disputa(uno: str, otro: str) -> bool:
    """Si ``otro`` es otra lectura del mismo número: con una o dos cifras distintas, o con una cifra de más o de menos."""
    if uno == otro:
        return False
    if len(uno) != len(otro):
        return le_falta_una_cifra(uno, otro) or le_falta_una_cifra(otro, uno)
    return sum(a != b for a, b in zip(uno, otro, strict=True)) <= CIFRAS_EN_DISPUTA


#: Desde qué parecido dos nombres del libro son la misma persona mal leída
#: («JORGE MILANO» y «JORGE ASILANO»), y no dos personas.
PARECIDO_DE_LA_MISMA_PERSONA = 0.75


@dataclass(frozen=True, slots=True)
class CedulaQueNoCasa:
    """Una cédula del libro que otra diligencia contradice: va «N/A» con su razón."""

    indice: int
    nota: str


def _el_mismo_nombre_de_pila(una: str, otra: str) -> bool:
    """Si las dos personas tienen el mismo nombre de pila: con la misma cédula, es la misma con el apellido mal leído.

    En UPD3859677 (2026-12-11) dos diligencias con el mismo nombre de pila y
    los apellidos leídos distinto llevaban la misma cédula: el mismo
    practicante, posesionado dos veces, con el apellido a mano mal leído en
    una. Retirarle la
    cédula a las dos era perder un dato que dos lectores confirmaron.
    """
    nombres_de_una, nombres_de_otra = una.split(), otra.split()
    return bool(nombres_de_una and nombres_de_otra) and nombres_de_una[0] == nombres_de_otra[0] and len(nombres_de_una[0]) > 2


def _difieren_en_una_cifra(una: str, otra: str) -> bool:
    """Si dos cédulas son la misma con una cifra cambiada, perdida o de más."""
    if len(una) == len(otra):
        return sum(a != b for a, b in zip(una, otra, strict=True)) == 1
    return le_falta_una_cifra(una, otra) or le_falta_una_cifra(otra, una)


def cedulas_por_la_misma_persona(
    registros: Sequence[tuple[str | None, str | None, int, bool]],
) -> list[tuple[int, str, str]]:
    """La cédula leída con esfuerzo que el libro repara: la misma persona la tiene confirmada en otra hoja (2026-12-11).

    El operador: «piensa en un mejor método para que siempre extraigamos la
    cédula por más difícil e ilegible que esté». El libro es un testigo: el
    mismo practicante se posesiona varias veces. ``registros``: (persona,
    cédula, página, forzada) de cada diligencia. Si la cédula **forzada** de
    una hoja difiere en una sola cifra de la **confirmada** por dos lectores de
    la misma persona en otra, es esa: la lectura de esta hoja la respalda salvo
    en una cifra. Nunca se toma la de otra persona ni la que difiere en más.
    """
    confirmadas = [
        (_norma(persona), _cifras(cedula), pagina)
        for persona, cedula, pagina, forzada in registros
        if persona and _cifras(cedula) and not forzada
    ]
    reparadas: list[tuple[int, str, str]] = []
    for indice, (persona, cedula, _pagina, forzada) in enumerate(registros):
        leida = _cifras(cedula)
        if not forzada or not persona or not leida:
            continue
        nombre = _norma(persona)
        testigos = {
            (otra, donde)
            for suya, otra, donde in confirmadas
            if (suya == nombre or parecido(suya, nombre) >= PARECIDO_DE_LA_MISMA_PERSONA)
            and otra != leida
            and _difieren_en_una_cifra(leida, otra)
        }
        if len({otra for otra, _ in testigos}) == 1:
            otra, donde = min(testigos, key=lambda t: t[1])
            reparadas.append(
                (
                    indice,
                    otra,
                    f"la cédula: se leyó con esfuerzo «{leida}» y la misma persona la tiene confirmada en la pág. "
                    f"{donde}, «{otra}», que difiere en una sola cifra: queda «{otra}», revísela en el papel",
                )
            )
    return reparadas


def cedulas_votadas_por_la_persona(
    registros: Sequence[tuple[str | None, str | None, int, bool, Sequence[str]]],
) -> list[tuple[int, str, str]]:
    """La misma persona con su cédula leída distinto en varias hojas: queda la que más lecturas respaldan (2026-12-11).

    En la prueba de 45 hojas de UPD3859677 la misma persona se posesionó tres
    veces y su cédula quedó en «N/A» en las tres: una hoja decía «1234561» y
    otra «1234567» (cifras de ejemplo), y ``cedulas_que_no_casan`` retiraba las
    dos. El operador aceptó que quede la de más respaldo, con nota. ``registros``:
    (persona, cédula decidida, página, forzada, lecturas de la hoja). Cada
    cédula decidida suma 2 votos (1 si se leyó con esfuerzo) y cada hoja de la
    persona que la leyó, 1. Gana la de más votos si ninguna empata con ella, y
    pasa a cada hoja de la persona cuya cédula es otra lectura de esa misma
    (``_en_disputa``). En un empate no se toca nada: la puerta del libro la
    retira, como antes.
    """
    personas = [_norma(persona) if persona else "" for persona, *_ in registros]
    cedulas = [_cifras(cedula) for _, cedula, *_ in registros]
    raices = list(range(len(registros)))

    def raiz(indice: int) -> int:
        while raices[indice] != indice:
            raices[indice] = raices[raices[indice]]
            indice = raices[indice]
        return indice

    for i in range(len(registros)):
        for j in range(i + 1, len(registros)):
            if (
                cedulas[i]
                and cedulas[j]
                and personas[i]
                and personas[j]
                and _en_disputa(cedulas[i], cedulas[j])
                and (personas[i] == personas[j] or parecido(personas[i], personas[j]) >= PARECIDO_DE_LA_MISMA_PERSONA)
            ):
                raices[raiz(j)] = raiz(i)
    grupos: dict[int, list[int]] = {}
    for indice in range(len(registros)):
        if cedulas[indice]:
            grupos.setdefault(raiz(indice), []).append(indice)
    votadas: list[tuple[int, str, str]] = []
    for miembros in grupos.values():
        if len(miembros) < 2:
            continue
        votos: Counter[str] = Counter()
        for indice in miembros:
            _, _, _, forzada, leidas = registros[indice]
            votos[cedulas[indice]] += 1 if forzada else 2
            for leida in {_cifras(lectura) for lectura in leidas}:
                if leida in {cedulas[m] for m in miembros}:
                    votos[leida] += 1
        (ganadora, mas), *resto = votos.most_common()
        if resto and resto[0][1] == mas:
            continue
        paginas = ", ".join(str(registros[m][2]) for m in miembros)
        dichas = ", ".join(f"«{valor}» ({veces})" for valor, veces in votos.most_common())
        for indice in miembros:
            if cedulas[indice] != ganadora and _en_disputa(cedulas[indice], ganadora):
                votadas.append(
                    (
                        indice,
                        ganadora,
                        f"la cédula: la misma persona (págs. {paginas}) se leyó {dichas} votos: queda «{ganadora}», "
                        "la de más lecturas en sus hojas, revísela en el papel",
                    )
                )
    return sorted(votadas)


def cedulas_que_no_casan(registros: Sequence[tuple]) -> list[CedulaQueNoCasa]:
    """Las cédulas del libro que no pueden ser verdad a la vez (el operador, 2026-12-11: «asegúrate que la evidencia sea verdad»).

    ``registros``: (persona, cédula, página) de cada diligencia, en el orden del
    libro. Cada hoja ya decidió su cédula con dos lectores; esta es la segunda
    puerta, el libro entero, porque dos lectores pueden perder la misma cifra
    tenue (UPD3859677: seis cifras en la pág. 13 y siete en la 18, la misma
    persona). Nunca se copia la cédula de otra hoja: sólo se retira la que no
    casa.

    * **La misma persona, la misma cédula mal leída** -- a una le falta una
      cifra, o difieren en una o dos --: la que perdió una cifra va «N/A»; si
      tienen el mismo largo, las dos, porque no se sabe cuál es la buena.
    * **Personas distintas con la misma cédula**: no puede ser de las dos; van
      «N/A» ambas. Si los nombres son casi iguales es la misma persona con el
      nombre mal leído, y la cédula se queda.
    """
    # Un cuarto dato opcional dice si la cédula se leyó con esfuerzo
    # (``_a_la_fuerza``): en un choque con una confirmada se retira sólo ella.
    forzadas = {i for i, registro in enumerate(registros) if len(registro) > 3 and registro[3]}
    vistos = [
        (i, _norma(persona), _cifras(cedula), pagina)
        for i, (persona, cedula, pagina, *_) in enumerate(registros)
        if persona and _cifras(cedula)
    ]
    retiradas: dict[int, str] = {}
    for a, (i, persona, cedula, pagina) in enumerate(vistos):
        for j, otra_persona, otra_cedula, otra_pagina in vistos[a + 1 :]:
            if (
                (i in forzadas) != (j in forzadas)
                and persona == otra_persona
                and cedula != otra_cedula
                and _en_disputa(cedula, otra_cedula)
            ):
                forzada, buena, donde = (i, otra_cedula, otra_pagina) if i in forzadas else (j, cedula, pagina)
                retiradas.setdefault(
                    forzada,
                    f"la cédula leída con esfuerzo no casa con «{buena}», la confirmada de la misma persona en la "
                    f"pág. {donde}: queda en N/A, revísela en el papel",
                )
                continue
            if (
                (i in forzadas) != (j in forzadas)
                and cedula == otra_cedula
                and persona != otra_persona
                and parecido(persona, otra_persona) < PARECIDO_DE_LA_MISMA_PERSONA
                and not _el_mismo_nombre_de_pila(persona, otra_persona)
            ):
                forzada = i if i in forzadas else j
                retiradas.setdefault(
                    forzada,
                    f"la cédula leída con esfuerzo «{cedula}» es la confirmada de otra persona: queda en N/A, revísela en el papel",
                )
                continue
            if persona == otra_persona and cedula != otra_cedula and _en_disputa(cedula, otra_cedula):
                if le_falta_una_cifra(cedula, otra_cedula):
                    retiradas.setdefault(i, f"la cédula: «{cedula}» le falta una cifra frente a «{otra_cedula}», la de la misma persona en la pág. {otra_pagina}: queda en N/A, revísela en el papel")
                elif le_falta_una_cifra(otra_cedula, cedula):
                    retiradas.setdefault(j, f"la cédula: «{otra_cedula}» le falta una cifra frente a «{cedula}», la de la misma persona en la pág. {pagina}: queda en N/A, revísela en el papel")
                else:
                    for k, suya, ajena, donde in ((i, cedula, otra_cedula, otra_pagina), (j, otra_cedula, cedula, pagina)):
                        retiradas.setdefault(k, f"la cédula: «{suya}» y «{ajena}» (la misma persona, pág. {donde}) difieren en alguna cifra: queda en N/A, revísela en el papel")
            elif (
                cedula == otra_cedula
                and persona != otra_persona
                and parecido(persona, otra_persona) < PARECIDO_DE_LA_MISMA_PERSONA
                and not _el_mismo_nombre_de_pila(persona, otra_persona)
            ):
                for k, otro, donde in ((i, otra_persona, otra_pagina), (j, persona, pagina)):
                    retiradas.setdefault(k, f"la cédula «{cedula}» la lleva también {otro} en la pág. {donde}: no puede ser de los dos; queda en N/A, revísela en el papel")
    return [CedulaQueNoCasa(indice, nota) for indice, nota in sorted(retiradas.items())]


def decidir_la_cifra(
    campo: str,
    extraido: str | None,
    visto: str | None,
    de_los_textos: Sequence[str | None] = (),
    *,
    otra: str | None = None,
    en_su_renglon: str | None = None,
    del_juez: Sequence[str] = (),
    forzar: tuple[int, int] | None = None,
    sin_ceros: bool = False,
    largo_del_libro: int | None = None,
    de_las_opciones: Sequence[str] = (),
    en_la_tira: str | None = None,
    ocr_de_cerca: str | None = None,
) -> Decision:
    """Un número -- el de la diligencia, la cédula -- sólo con evidencia que sea verdad (el operador, 2026-12-11).

    «No quiero números equivocados: busca una evidencia antes de tomar una
    decisión, y asegúrate de que la evidencia sea verdad.» Hay tres clases de
    lector: el OCR (``extraido`` y lo que cada lectura de la hoja dice tras
    «Posesión No.» o «Cédula … No.», ``de_los_textos``), la IA mirando la hoja
    entera (``visto``) y la IA mirándola de cerca (``otra``). Un número queda
    sólo si:

    * lo dicen, cifra por cifra, **dos clases** de lector -- dos lecturas del
      OCR son la misma clase: comparten los mismos errores --; y
    * **ninguna** otra lectura dice un número del mismo largo con una o dos
      cifras distintas -- esa cifra está en disputa en el papel --, salvo que
      lo digan **las tres** clases: «121» del OCR, de la IA y de la IA de cerca
      vale aunque otra lectura del OCR diga «151».

    Si no, el campo queda **vacío** y la nota dice todo lo que se leyó, para
    mirarlo en el papel. Nada de parecidos: una cédula no respalda a otra que
    difiere en una cifra (UPD3859677 pág. 174: el OCR, la IA y otra lectura
    dieron tres números distintos, y ninguno era el del papel).

    ``largo_del_libro``: cuántas cifras llevan las cédulas del libro
    (``largo_de_las_cedulas_del_libro``). Ni el juez ni el esfuerzo dejan una
    lectura con una cifra de menos si otra la trae entera.

    ``de_las_opciones``: lo que eligió el juez de opciones cerradas
    (``opciones_de_la_cifra``); va antes del voto a la fuerza.

    ``en_la_tira`` y ``ocr_de_cerca``: **lecturas de apoyo**. La de la IA en
    la tira de los trazos de la cifra (``PEDIDO_DE_LA_TIRA``) y la del OCR de
    Mistral en su recorte exacto (``cedula_del_texto_de_cerca``). Se dicen en
    la nota, para quien revise, y votan en el último esfuerzo; **no
    confirman, no hacen mayoría, no respaldan lo que elige el juez ni van
    entre las opciones**. En
    la prueba de 45 hojas del 2026-12-11, contadas como clases, confirmaron
    dos cédulas falsas: se equivocan juntas -- el «3» cursivo leído «8», la
    cifra tenue perdida -- y el OCR de cerca repite el error del OCR.

    Una cédula con una cifra menos que las del libro (``largo_del_libro``)
    no queda confirmada si otra lectura la trae entera: pasa al juez y al
    esfuerzo (UPD3859677, hoja 329: cuatro lectores perdieron el mismo «0»).
    """

    def cifras(valor: str | None) -> str:
        if valor is None or ILEGIBLE in valor:
            return ""
        limpio = _cifras(valor)
        return limpio.lstrip("0") if sin_ceros else limpio

    del_ocr = {c for c in (cifras(extraido), *(cifras(t) for t in de_los_textos)) if c}
    clases: dict[str, set[str]] = {}
    for valor in del_ocr:
        clases.setdefault(valor, set()).add("el OCR")
    for clase, valor in (
        ("la IA", cifras(visto)),
        ("la IA de cerca", cifras(otra)),
        # La IA mirando sólo el renglón de la etiqueta (2026-12-11).
        ("la IA en su renglón", cifras(en_su_renglon)),
    ):
        if valor:
            clases.setdefault(valor, set()).add(clase)
    # Las lecturas de apoyo: en la nota, en el juez y en el esfuerzo; no en la
    # evidencia (``clases``).
    todas = {valor: set(quienes) for valor, quienes in clases.items()}
    for clase, valor in (("la IA en la tira", cifras(en_la_tira)), ("el OCR de cerca", cifras(ocr_de_cerca))):
        if valor:
            todas.setdefault(valor, set()).add(clase)
    leido = cifras(extraido)
    # Lo leído que viaja a las opciones del juez y a los testigos del libro: sin
    # las de apoyo, que en la sexta prueba (2026-12-11) llevaron al juez de
    # opciones al «8» que era un «3» cursivo (hojas 373 y 380).
    leidos = tuple(sorted(clases)) or tuple(sorted(todas))
    if not todas:
        if visto is not None and visto.strip() == "" and not extraido:
            return Decision(None, True)
        return Decision(None, False, f"{campo}: no se leyó en el papel: queda en N/A, revíselo en el papel", True)
    con_evidencia = [valor for valor, quienes in clases.items() if len(quienes) >= 2]
    dicho = "; ".join(f"{' y '.join(sorted(quienes))} «{valor}»" for valor, quienes in sorted(todas.items()))
    if len(con_evidencia) == 2:
        # Dos pares de lectores, y uno perdió una cifra de la del otro: «234567»
        # del OCR y la IA frente a «1234567» del OCR y la IA de cerca (cifras de
        # ejemplo; UPD3859677, 2026-12-11). Es la misma cédula: queda la entera.
        corta, larga = sorted(con_evidencia, key=len)
        if le_falta_una_cifra(corta, larga):
            con_evidencia = [larga]
    if len(con_evidencia) == 1 and _le_falta_al_largo_del_libro(con_evidencia[0], clases, largo_del_libro):
        dicho = f"{dicho} (a «{con_evidencia[0]}» le falta una cifra al largo de las cédulas del libro)"
        con_evidencia = []
    if len(con_evidencia) == 1:
        valor = con_evidencia[0]
        # La lectura que perdió una cifra no disputa a la entera; la que trae una
        # de más, sí: a lo confirmado le puede faltar la cifra tenue.
        disputa = [otro for otro in clases if _en_disputa(valor, otro) and not le_falta_una_cifra(otro, valor)]
        # Gana la mayoría (el operador, 2026-12-11: «la mayoría aquí tiene
        # cédula y no extrajiste el parámetro»): dos clases de lector que dicen
        # lo mismo no las anula una sola lectura en contra. Pero sólo si detrás
        # están el OCR y la IA -- la IA sola no confirma lo que el OCR
        # contradice --, contando nada más los lectores que no dicen también lo
        # que disputa (el OCR que lee las dos no es evidencia de ninguna), y si
        # la que disputa no trae una cifra más: a la mayoría le puede faltar la
        # tenue. Queda, con la nota, a Revisión.
        en_contra = set().union(*(clases[otro] for otro in disputa))
        limpias = clases[valor] - en_contra
        if (
            disputa
            and "el OCR" in limpias
            and limpias & _LA_IA
            and all(len(clases[otro]) < len(clases[valor]) for otro in disputa)
            and not any(le_falta_una_cifra(valor, otro) for otro in disputa)
        ):
            original = next((v for v in (extraido, visto, otra, en_su_renglon) if v and cifras(v) == valor), valor)
            quienes = " y ".join(sorted(clases[valor]))
            contra = "; ".join(f"{' y '.join(sorted(clases[otro]))} «{otro}»" for otro in sorted(disputa))
            return Decision(
                _cifras(original),
                True,
                f"{campo}: {quienes} leen «{valor}» y {contra} discrepa: queda la de la mayoría, revísela en el papel",
                True,
                leidos,
            )
        # Tres clases o más que coinciden, con el OCR entre ellas: las tres
        # miradas de la IA solas no le ganan al OCR.
        if not disputa or (len(clases[valor]) >= 3 and "el OCR" in clases[valor]):
            original = next(
                (v for v in (extraido, visto, otra, en_su_renglon) if v and cifras(v) == valor), valor
            )
            quienes = " y ".join(sorted(clases[valor]))
            nota = None if leido == valor else f"{campo}: se leyó «{extraido or 'nada'}» y el papel dice «{valor}» ({quienes})"
            return Decision(_cifras(original), True, nota, leidos=leidos)
        return (
            _por_el_juez(campo, clases, [cifras(v) for v in del_juez], dicho, leidos, largo_del_libro)
            or _por_las_opciones(campo, [cifras(v) for v in de_las_opciones], dicho, leidos)
            or _a_la_fuerza(campo, todas, [cifras(v) for v in del_juez], dicho, leidos, forzar, largo_del_libro)
            or Decision(
                None,
                False,
                f"{campo}: {dicho}: hay cifras en disputa y ninguna evidencia es segura: queda en N/A, revíselo en el papel",
                True,
                leidos,
            )
        )
    return (
        _por_el_juez(campo, clases, [cifras(v) for v in del_juez], dicho, leidos, largo_del_libro)
        or _por_las_opciones(campo, [cifras(v) for v in de_las_opciones], dicho, leidos)
        or _a_la_fuerza(campo, todas, [cifras(v) for v in del_juez], dicho, leidos, forzar, largo_del_libro)
    ) or Decision(
        None,
        False,
        f"{campo}: {dicho}: ninguna lectura la confirma otra: queda en N/A, revíselo en el papel",
        True,
        leidos,
    )


def _le_falta_al_largo_del_libro(valor: str, clases: Mapping[str, set[str]], largo_del_libro: int | None) -> bool:
    """``valor`` tiene una cifra menos que las cédulas del libro y otra lectura lo trae entero."""
    return bool(largo_del_libro) and len(valor) == largo_del_libro - 1 and any(
        len(otro) == largo_del_libro and le_falta_una_cifra(valor, otro) for otro in clases
    )


#: Cuántas veces mira el juez de la cifra, y cuántas tiene que elegir lo mismo.
MIRADAS_DEL_JUEZ = 3
ELECCIONES_IGUALES_DEL_JUEZ = 2


def _por_el_juez(
    campo: str,
    clases: dict[str, set[str]],
    elegidas: Sequence[str],
    dicho: str,
    leidos: tuple[str, ...],
    largo_del_libro: int | None = None,
) -> Decision | None:
    """La cifra que el juez eligió, mirando su renglón ampliado, entre lo que leyeron los lectores (2026-12-11).

    El operador: «pon al bot a que se esfuerce… si el documento tiene cédula,
    el bot esté obligado a extraerla». En el papel, la buena casi siempre está
    entre las lecturas y difieren en una cifra -- «1234565» (el OCR), «1234561»
    (la IA) y «123456» (la IA de cerca), cifras de ejemplo --. Nadie desempataba. El juez
    mira el renglón de la etiqueta ampliado y elige entre ellas, varias veces.
    Queda sólo si eligió **lo mismo al menos ``ELECCIONES_IGUALES_DEL_JUEZ``
    veces** y lo elegido lo **leyó además otro lector**: el juez solo no
    inventa una cifra. Va a Revisión con la nota.
    """
    validas = [e for e in elegidas if e]
    if not validas:
        return None
    (elegida, veces), *_ = Counter(validas).most_common(1)
    if veces < ELECCIONES_IGUALES_DEL_JUEZ or elegida not in clases:
        return None
    # La que perdió una cifra no gana si otra lectura la trae entera: en la
    # prueba de 45 hojas (2026-12-11) las 14 cédulas equivocadas eran de seis
    # cifras en un libro de siete, y el juez las repetía dos veces.
    if largo_del_libro and len(elegida) == largo_del_libro - 1 and any(len(v) == largo_del_libro for v in (*clases, *validas)):
        return None
    quienes = " y ".join(sorted(clases[elegida]))
    return Decision(
        elegida,
        True,
        f"{campo}: {dicho}: el juez de la cifra, mirando su renglón ampliado, eligió «{elegida}» "
        f"{veces} de {len(validas)} veces, como {quienes}: revísela en el papel",
        True,
        leidos,
    )


#: Cuántas cifras tiene cada número, para no forzar una lectura imposible: una
#: cédula de 1947-1951 lleva de 5 a 11; el número de la diligencia, de 1 a 4.
LARGO_DE_LA_CEDULA = (5, 11)
LARGO_DEL_NUMERO = (1, 4)


def _a_la_fuerza(
    campo: str,
    clases: dict[str, set[str]],
    elegidas: Sequence[str],
    dicho: str,
    leidos: tuple[str, ...],
    largos: tuple[int, int] | None,
    largo_del_libro: int | None = None,
) -> Decision | None:
    """La cifra que dejan todas las lecturas votadas cifra por cifra, cuando ni la mayoría ni el juez la confirman.

    El operador, 2026-12-11: «el bot está obligado a procesar una cédula por
    más difícil que sea»; «si el documento tiene cédula, el bot esté obligado a
    extraerla, al igual que todos los parámetros». El último escalón: cada
    lector vota con su lectura -- con tantos votos como clases la leyeron -- y
    cada mirada del juez con uno. Gana el largo con más votos y, en cada
    posición, la cifra con más votos; si empatan, la que dijo el juez, y si no
    la dijo, la de la lectura con más votos. **Nunca confirmado**: va a
    Revisión con lo que dijo cada lector. Sin ninguna lectura del largo de un
    número así (``largos``), no se fuerza nada: un renglón sin tinta no tiene
    cédula.

    La lectura con una cifra de menos vota también, en las posiciones donde su
    hueco no tiene duda (``_posiciones_de_la_corta``); y si el libro lleva
    cédulas de ``largo_del_libro`` cifras y alguna lectura lo trae, la de una
    cifra de menos no decide el largo (2026-12-11). El empate de una cifra lo
    rompe el juez y después la lectura entera que más casa con todas.
    """
    if largos is None:
        return None
    menor, mayor = largos
    votos: list[tuple[str, int, bool]] = [(valor, len(quienes), False) for valor, quienes in clases.items()]
    votos += [(elegida, 1, True) for elegida in elegidas if elegida]
    votos = [(valor, peso, del_juez) for valor, peso, del_juez in votos if menor <= len(valor) <= mayor]
    if not votos:
        return None
    por_largo: Counter[int] = Counter()
    for valor, peso, _ in votos:
        por_largo[len(valor)] += peso
    largo = max(por_largo, key=lambda n: (por_largo[n], n))
    if largo_del_libro and largo == largo_del_libro - 1 and largo_del_libro in por_largo:
        largo = largo_del_libro
    del_largo = [v for v in votos if len(v[0]) == largo]
    enteras = [valor for valor, _, _ in del_largo]
    alineadas = [(_posiciones_de_la_corta(valor, enteras), peso) for valor, peso, _ in votos if len(valor) == largo - 1]
    cuentas: list[Counter[str]] = []
    for posicion in range(largo):
        cuenta: Counter[str] = Counter()
        for valor, peso, _ in del_largo:
            cuenta[valor[posicion]] += peso
        for posiciones, peso in alineadas:
            if posicion in posiciones:
                cuenta[posiciones[posicion]] += peso
        cuentas.append(cuenta)
    # El empate lo rompe la primera lectura que lo dijo: el juez, luego la de
    # más votos, luego la entera que más casa con todas las demás.
    del_largo.sort(key=lambda v: (-v[2], -v[1], -sum(cuentas[p][v[0][p]] for p in range(largo))))
    cifras: list[str] = []
    for cuenta in cuentas:
        mejor = max(cuenta.values())
        posicion = len(cifras)
        cifras.append(
            next((valor[posicion] for valor, _, _ in del_largo if cuenta[valor[posicion]] == mejor), None)
            or max(cuenta, key=lambda c: cuenta[c])
        )
    elegida = "".join(cifras)
    return Decision(
        elegida,
        False,
        f"{campo}: {dicho}: ninguna lectura se confirmó; se leyó con esfuerzo, cifra por cifra entre todas las "
        f"lecturas{' y el juez' if elegidas else ''}: queda «{elegida}», revísela en el papel",
        True,
        leidos,
    )


def _posiciones_de_la_corta(corta: str, enteras: Sequence[str]) -> dict[int, str]:
    """Dónde va cada cifra de la lectura que perdió una, frente a las ``enteras``: sólo las posiciones sin duda.

    El hueco va donde menos discrepa con alguna entera; si hay varios huecos
    igual de buenos, la cifra vota sólo en las posiciones en que todos la ponen
    igual: «386124» frente a «3556124» (cifras de ejemplo) vota las cinco de
    los extremos y no las dos del medio, que pueden ser «5·8» o «8·5».
    """
    largo = len(corta) + 1
    if not enteras:
        return {}
    con_hueco = [corta[:g] + "_" + corta[g:] for g in range(largo)]
    costes = [min(sum(a != b for a, b in zip(hueco, entera, strict=True) if a != "_") for entera in enteras) for hueco in con_hueco]
    mejores = [hueco for hueco, coste in zip(con_hueco, costes, strict=True) if coste == min(costes)]
    primera = mejores[0]
    return {p: primera[p] for p in range(largo) if primera[p] != "_" and all(h[p] == primera[p] for h in mejores)}


#: El largo de las cédulas del libro sólo si lo dicen al menos tantas hojas, y esta parte de las que tienen lecturas.
HOJAS_DEL_LARGO_DEL_LIBRO = 5
PARTE_DEL_LARGO_DEL_LIBRO = 0.6


def largo_de_las_cedulas_del_libro(
    leidas_por_hoja: Sequence[Sequence[str]], largos: tuple[int, int] = LARGO_DE_LA_CEDULA
) -> int | None:
    """Cuántas cifras llevan las cédulas del libro, por lo que leyeron sus hojas (2026-12-11).

    En UPD3859677 casi todas las cédulas son de siete cifras y la IA, ante un
    número manuscrito, se come una de dos trazos parecidos: lee seis. Cada hoja
    cuenta una vez por cada largo que alguno de sus lectores leyó; el largo que
    está en más hojas -- al menos ``HOJAS_DEL_LARGO_DEL_LIBRO`` y la
    ``PARTE_DEL_LARGO_DEL_LIBRO`` de ellas -- es el del libro. Si no, ``None``.
    """
    menor, mayor = largos
    por_largo: Counter[int] = Counter()
    hojas = 0
    for leidas in leidas_por_hoja:
        de_la_hoja = {len(c) for c in (_cifras(lectura) for lectura in leidas) if menor <= len(c) <= mayor}
        if de_la_hoja:
            hojas += 1
            por_largo.update(de_la_hoja)
    if not por_largo:
        return None
    largo, veces = max(por_largo.items(), key=lambda par: (par[1], par[0]))
    return largo if veces >= HOJAS_DEL_LARGO_DEL_LIBRO and veces >= PARTE_DEL_LARGO_DEL_LIBRO * hojas else None


def pedido_del_juez_de_la_cifra(etiqueta: str, candidatas: Sequence[str], vuelta: int = 0) -> str:
    """Lo que se le pide al juez: leer la cifra una por una, con las lecturas en otro orden en cada vuelta para no sesgarlo.

    Cifra por cifra en una lista y con su cuenta (2026-12-11): pedida como una
    sola cadena, la IA se comía una de dos trazos parecidos y lo repetía igual
    en cada mirada.
    """
    lista = list(candidatas)
    if lista:
        corrida = vuelta % len(lista)
        lista = lista[corrida:] + lista[:corrida]
    opciones = "; ".join(f"«{c}»" for c in lista)
    return (
        f"Esta franja ampliada es el renglón de «{etiqueta}» de un formulario. El número va escrito a mano tras "
        f"la etiqueta, a veces por encima de la raya. Otros lectores leyeron: {opciones}; alguno pudo perder o "
        "añadir una cifra. Recorre lo escrito de izquierda a derecha y pon en la lista \"cifras\" cada cifra que "
        "ves, una por elemento y en su orden; en \"cuantas\", cuántas cifras hay escritas. Fíjate en las cifras "
        "que se repiten o se parecen (1 y 7, 4 y 9, 3 y 8, 5 y 6): no te saltes ninguna. Si no se entiende, deja "
        "\"cifras\" vacía y \"cuantas\" en 0. No inventes cifras."
    )


ESQUEMA_DEL_JUEZ = {
    "type": "object",
    "properties": {"cifras": {"type": "array", "items": {"type": "string"}}, "cuantas": {"type": "integer"}},
    "required": ["cifras", "cuantas"],
    "additionalProperties": False,
}


#: Cuántas opciones enteras ve, como mucho, el juez de opciones.
OPCIONES_DEL_JUEZ = 6
#: La llave con que viajan, junto a lo que dijo el juez, sus elecciones entre opciones.
OPCIONES_DE_LA_CEDULA = "opciones de la cédula"


def opciones_de_la_cifra(lecturas: Sequence[str], largo: int, maximo: int = OPCIONES_DEL_JUEZ) -> list[str]:
    """Las lecturas enteras que pueden estar escritas, a partir de lo que leyó cada lector (2026-12-11).

    En la prueba de 45 hojas de UPD3859677 cada lector perdía una cifra
    distinta de «24·76…» (cifras de ejemplo): unos el 4, otros el 7, y la
    votación no sabía cuál iba primero. Las opciones son las lecturas de
    ``largo`` cifras y cada lectura de una cifra menos completada con una
    cifra, si así explica al menos dos lecturas -- dos que perdieron cifras
    distintas, o una entera y una corta --. Primero las que más lecturas
    explican.
    """
    limpias = {c for c in (_cifras(lectura) for lectura in lecturas) if c}
    enteras = {c for c in limpias if len(c) == largo}
    cortas = {c for c in limpias if len(c) == largo - 1}

    def apoyo(candidata: str) -> int:
        return (2 if candidata in enteras else 0) + sum(1 for corta in cortas if le_falta_una_cifra(corta, candidata))

    candidatas = set(enteras)
    for corta in cortas:
        for posicion in range(largo):
            for cifra in "0123456789":
                completa = corta[:posicion] + cifra + corta[posicion:]
                if completa not in candidatas and apoyo(completa) >= 2:
                    candidatas.add(completa)
    return sorted(candidatas, key=lambda c: (-apoyo(c), c))[:maximo]


def pedido_del_juez_de_las_opciones(etiqueta: str, opciones: Sequence[str], vuelta: int = 0) -> str:
    """Lo que se le pide al juez de opciones: cuál de estas lecturas enteras es la escrita, en otro orden cada vuelta."""
    lista = list(opciones)
    if lista:
        corrida = vuelta % len(lista)
        lista = lista[corrida:] + lista[:corrida]
    return (
        f"Esta franja ampliada -- a veces ensanchada a lo ancho para separar las cifras -- es el renglón de "
        f"«{etiqueta}» de un formulario, con el número escrito a mano tras la etiqueta. Exactamente una de estas "
        f"lecturas puede ser la escrita: {'; '.join(f'«{o}»' for o in lista)}. Compáralas cifra por cifra con la "
        "imagen, sobre todo el orden de las cifras y cuántas hay. Escribe en \"eleccion\" la que está escrita, "
        "tal cual; si ninguna lo está, deja \"eleccion\" vacío."
    )


ESQUEMA_DE_LAS_OPCIONES = {
    "type": "object",
    "properties": {"eleccion": {"type": "string"}},
    "required": ["eleccion"],
    "additionalProperties": False,
}


def eleccion_de_las_opciones(respuesta: str, opciones: Sequence[str]) -> str:
    """La opción que eligió el juez; vacío si no eligió ninguna de las que se le dieron."""
    try:
        datos = json.loads(respuesta)
    except (TypeError, ValueError):
        return ""
    elegida = _cifras(str(datos.get("eleccion") or "")) if isinstance(datos, dict) else ""
    return elegida if elegida in set(opciones) else ""


def _por_las_opciones(
    campo: str, elegidas: Sequence[str], dicho: str, leidos: tuple[str, ...]
) -> Decision | None:
    """La lectura entera que el juez eligió entre las opciones, si la eligió al menos dos veces (2026-12-11).

    Elegir entre lecturas enteras que dejan los lectores es más seguro que
    transcribir: la IA no tiene que adivinar el orden de dos cifras parecidas,
    sólo ver cuál está escrita. Nunca confirmada: va a Revisión.
    """
    validas = [e for e in elegidas if e]
    if not validas:
        return None
    (elegida, veces), *_ = Counter(validas).most_common(1)
    if veces < ELECCIONES_IGUALES_DEL_JUEZ:
        return None
    return Decision(
        elegida,
        False,
        f"{campo}: {dicho}: ninguna lectura se confirmó; entre las lecturas enteras posibles, el juez eligió "
        f"«{elegida}» {veces} de {len(validas)} veces mirando la cifra ensanchada: revísela en el papel",
        True,
        leidos,
    )


#: Las llaves con que viajan, junto a lo que dijo el juez, las dos lecturas
#: independientes de la cédula: la de la IA en la tira y la del OCR de cerca.
EN_LA_TIRA_DE_LA_CEDULA = "la cédula en la tira"
DEL_OCR_DE_CERCA_DE_LA_CEDULA = "la cédula del OCR de cerca"

#: Quién es la IA que lee la tira: un paleógrafo, sin el resto de la diligencia
#: delante. Con las instrucciones del lector de la diligencia leía peor (2026-12-11).
INSTRUCCIONES_DEL_PALEOGRAFO = (
    "Eres un paleógrafo experto en cifras manuscritas de formularios colombianos de 1947. "
    "Contestas sólo con el JSON pedido."
)

#: Lo que se le pide a la IA con la tira de los trazos de la cifra, sin decirle lo
#: que leyeron los demás: una lectura independiente.
PEDIDO_DE_LA_TIRA = (
    "Esta imagen es un número de cédula escrito a mano, con sus trazos separados por espacios blancos para que se "
    "distingan (un trazo puede tener una o dos cifras; una raya, un punto o una letra impresa no son cifras). Lee el "
    "número de izquierda a derecha: pon cada cifra en la lista \"cifras\", una por elemento, y en \"cuantas\" "
    "cuántas son. No inventes cifras."
)

_FECHA_EN_EL_TEXTO = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b")
_GRUPO_DE_CIFRAS = re.compile(r"\d{1,3}(?:[ .,]\d{3})+(?!\d)|\d+")


def cedula_del_texto_de_cerca(texto: str | None) -> str:
    """La cédula en lo que el OCR leyó del recorte exacto de la cifra; vacío si no hay una sola.

    El recorte trae, además del número, restos de la fecha de arriba («21.4.2016»
    en una cédula de 1947 es la fecha mal leída) y cifras sueltas de la raya o de
    la ciudad. Se quitan las fechas, se toman los grupos de cifras -- un número
    con sus puntos de miles es uno solo --, y queda el más largo de 5 a 11
    cifras. Dos distintos igual de largos: ninguno.
    """
    if not texto:
        return ""
    sin_fechas = _FECHA_EN_EL_TEXTO.sub(" ", texto)
    grupos = {_cifras(g) for g in _GRUPO_DE_CIFRAS.findall(sin_fechas)}
    candidatos = [g for g in grupos if 5 <= len(g) <= 11]
    if not candidatos:
        return ""
    largo = max(len(g) for g in candidatos)
    mas_largos = [g for g in candidatos if len(g) == largo]
    return mas_largos[0] if len(mas_largos) == 1 else ""


def cifras_del_juez(respuesta: str) -> str:
    """Lo que el juez leyó, cifra por cifra; vacío si su cuenta no casa con las cifras que escribió."""
    try:
        datos = json.loads(respuesta)
    except (TypeError, ValueError):
        return ""
    if not isinstance(datos, dict):
        return ""
    cifras = datos.get("cifras")
    leidas = "".join(_cifras(str(c)) for c in cifras) if isinstance(cifras, list) else _cifras(str(cifras or ""))
    cuantas = datos.get("cuantas")
    if isinstance(cuantas, str) and cuantas.strip().isdigit():
        cuantas = int(cuantas)
    if isinstance(cuantas, int) and not isinstance(cuantas, bool) and cuantas != len(leidas):
        return ""
    return leidas


def _nombre_del_papel(nombre: str | None) -> str | None:
    """El nombre como lo lleva el acta: sin las iniciales sueltas si quedan dos palabras."""
    if nombre is None:
        return None
    if ILEGIBLE in nombre or not nombre.strip():
        return nombre
    palabras = _norma(nombre).split()
    largas = [p for p in palabras if len(p) > 1]
    return " ".join(largas if len(largas) >= 2 else palabras) or None


def _cifras(valor: str | None) -> str:
    return re.sub(r"\D", "", valor or "")


@dataclass(frozen=True, slots=True)
class DatosDeLaDiligencia:
    """Los parámetros de una diligencia, como los dejó la lectura o como quedan comprobados."""

    titulo: str | None
    nombre: str | None
    numero: str | None
    fecha: date | None
    cedula: str | None


@dataclass(frozen=True, slots=True)
class Comprobacion:
    """Lo que queda de cada parámetro tras mirarlo en el papel."""

    datos: DatosDeLaDiligencia
    #: Los campos que el papel confirma.
    confirmados: frozenset[str]
    #: Lo que se dice de cada decisión, para observaciones.
    notas: tuple[str, ...] = ()
    #: Lo que hay que mirar en el papel: va a Revisión.
    dudas: tuple[str, ...] = field(default_factory=tuple)
    #: Las cifras que cada lector dijo del número de la diligencia (``Decision.leidos``).
    numeros_leidos: tuple[str, ...] = ()
    #: Y las de la cédula: con ellas juzga el juez de la cifra (2026-12-11).
    cedulas_leidas: tuple[str, ...] = ()
    #: El renglón del cargo que leyó el OCR, si contradice el cargo de la IA:
    #: entonces se mira sólo ese renglón, ampliado (``cargo_por_el_renglon``).
    cargo_en_disputa: str | None = None


def numeros_por_la_serie(numeros: Sequence[str | None], leidos: Sequence[Sequence[str]]) -> list[tuple[int, str, str]]:
    """El número de la diligencia que ningún segundo lector confirmó, por la serie del libro (2026-12-11).

    El operador, con la «Diligencia de Posesión No. 82» y la «No. 61» de
    UPD3859677, impresas en el papel y «N/A» en el FUID: las diligencias del
    libro van seguidas -- 80, 81, **82**, 83 --, así que la serie es otra fuente,
    independiente de los lectores, para el número de cada hoja.

    ``numeros`` es el número que quedó en cada diligencia, en el orden del libro
    (``None`` si no quedó); ``leidos``, las cifras que dijo cada lector de cada
    una (``Decision.leidos``). Para cada hueco -- una o varias seguidas sin
    número --, entre dos diligencias numeradas ``a`` y ``b`` con ``b - a`` igual
    al hueco más uno, la serie dice cuál toca a cada una: ``a + 1``, ``a + 2``…
    Queda sólo si **algún lector leyó exactamente ese número**: la serie sola no
    pone un número que nadie vio en el papel, y un lector solo no basta, como
    siempre (``decidir_la_cifra``). Al principio o al final del libro, con una
    sola vecina, igual: la vecina y el lector.

    Devuelve (índice, número, nota) de cada una que se resuelve.
    """

    def entero(valor: str | None) -> int | None:
        cifras = _cifras(valor)
        return int(cifras) if cifras else None

    valores = [entero(numero) for numero in numeros]
    resueltos: list[tuple[int, str, str]] = []
    indice = 0
    while indice < len(valores):
        if valores[indice] is not None:
            indice += 1
            continue
        fin = indice
        while fin < len(valores) and valores[fin] is None:
            fin += 1
        antes = valores[indice - 1] if indice > 0 else None
        despues = valores[fin] if fin < len(valores) else None
        hueco = fin - indice
        if antes is not None and despues is not None:
            cabe = despues - antes == hueco + 1
            vecinas = f"la {antes} antes y la {despues} después"
        elif antes is not None or despues is not None:
            # Al principio o al final del libro: una sola vecina.
            cabe = True
            vecinas = f"la {antes} antes" if antes is not None else f"la {despues} después"
        else:
            cabe = False
            vecinas = ""
        if cabe:
            for paso, posicion in enumerate(range(indice, fin), start=1):
                esperado = antes + paso if antes is not None else despues - (hueco - paso + 1)
                dichos = {cifras.lstrip("0") for cifras in leidos[posicion] if cifras}
                if esperado > 0 and str(esperado) in dichos:
                    otros = sorted(d for d in dichos if d != str(esperado))
                    resueltos.append(
                        (
                            posicion,
                            str(esperado),
                            f"el número: un lector leyó «{esperado}»"
                            + (f" (otros: {', '.join(f'«{o}»' for o in otros)})" if otros else "")
                            + f" y la serie del libro lo confirma ({vecinas}): queda {esperado}",
                        )
                    )
        indice = fin
    return resueltos


def es_diligencia(titulo: str | None) -> bool:
    """Si el título es el de una diligencia de posesión, con cargo o sin él."""
    return bool(titulo) and titulo.startswith((POSESION_DEL_CARGO, DILIGENCIA_DE_POSESION))


def cargo_del_titulo(titulo: str | None) -> str | None:
    """«POSESION DEL CARGO DE PRACTICANTE INTERNO» → «PRACTICANTE INTERNO»; ``None`` sin cargo."""
    if not titulo or not titulo.startswith(f"{POSESION_DEL_CARGO} DE "):
        return None
    return titulo.removeprefix(f"{POSESION_DEL_CARGO} DE ").removesuffix(f" {SIN_DILIGENCIAR}").strip() or None


def _cargo_visto(cargo: str | None) -> str | None:
    """El cargo que copió la IA, limpio; el blanco y el «?» tal cual, que dicen algo."""
    if cargo is None or cargo.strip() in ("", ILEGIBLE):
        return cargo
    return cargo_del_papel(cargo)


def hace_falta_otra_mirada(comprobacion: Comprobacion) -> bool:
    """Si algún campo quedó sin una segunda fuente: entonces se mira el papel otra vez, ampliado."""
    return any("no se entiende" not in duda and "en blanco" not in duda for duda in comprobacion.dudas)


def comprobar_la_diligencia(
    leido: DatosDeLaDiligencia,
    visto: LoVistoEnElPapel,
    textos: Sequence[str] = (),
    segunda: LoVistoEnElPapel | None = None,
    renglon: LoVistoEnElPapel | None = None,
    por_etiqueta: Mapping[str, LoVistoEnElPapel] | None = None,
    ocr_por_etiqueta: Mapping[str, Sequence[str]] | None = None,
    del_juez: Mapping[str, Sequence[str]] | None = None,
    forzar: bool = False,
    largo_del_libro: int | None = None,
) -> Comprobacion:
    """Cada parámetro de la diligencia contra lo que la IA copió del papel, y contra la ``segunda`` mirada si la hubo.

    ``renglon``: la tercera mirada, sólo al renglón del cargo, cuando el OCR
    contradice el cargo de la IA (``Comprobacion.cargo_en_disputa``).
    ``por_etiqueta`` y ``ocr_por_etiqueta``: lo que la IA y el OCR leyeron en
    el renglón recortado de la etiqueta de cada parámetro --«Cédula de
    Ciudadanía No.», «Diligencia de Posesión No.»-- (``etiquetas_del_formato``),
    cuando la hoja entera no lo dejó con evidencia (el operador, 2026-12-11).
    """
    por_etiqueta = por_etiqueta or {}
    ocr_por_etiqueta = ocr_por_etiqueta or {}
    del_juez = del_juez or {}
    de_la_cedula = por_etiqueta.get(CEDULA)
    del_numero_en_su_renglon = por_etiqueta.get(NUMERO_DE_LA_DILIGENCIA)
    otra = segunda or LoVistoEnElPapel()
    notas: list[str] = []
    dudas: list[str] = []
    confirmados: set[str] = set()

    def anotar(campo: str, decision: Decision) -> str | None:
        if decision.confirmado:
            confirmados.add(campo)
        if decision.nota:
            (dudas if decision.en_duda else notas).append(decision.nota)
        return decision.valor

    estaba_en_blanco = bool(leido.titulo) and leido.titulo.endswith(SIN_DILIGENCIAR)
    if visto.en_blanco and not visto.tiene_tinta:
        if not estaba_en_blanco and (leido.nombre or cargo_del_titulo(leido.titulo)):
            dudas.append("la diligencia: el papel parece sin llenar y se leyeron datos: revíselo en el papel")
            return Comprobacion(leido, frozenset(), tuple(notas), tuple(dudas))
        titulo = f"{DILIGENCIA_DE_POSESION} {SIN_DILIGENCIAR}"
        return Comprobacion(
            DatosDeLaDiligencia(titulo, None, leido.numero, leido.fecha, None), frozenset({"en_blanco"}), tuple(notas)
        )

    nombre = anotar(
        "el nombre",
        decidir(
            "el nombre",
            leido.nombre,
            _nombre_del_papel(visto.nombre),
            textos,
            otra=_nombre_del_papel(otra.nombre),
            con_sentido=es_nombre_de_persona,
        ),
    )
    cargo_leido = cargo_del_titulo(leido.titulo)
    del_cargo = decidir(
        "el cargo",
        cargo_del_papel(cargo_leido) if cargo_leido else None,
        _cargo_visto(visto.cargo),
        textos,
        otra=_cargo_visto(otra.cargo),
        con_sentido=es_cargo_con_sentido,
    )
    # Dos miradas de la IA no confirman un cargo que el OCR, otra clase de
    # lector, contradice en su renglón: el cargo no se inventa (2026-12-11).
    disputa = renglon_que_disputa(del_cargo.valor, textos)
    if disputa:
        disputado = del_cargo.valor
        antes = f"el cargo: la IA lee «{disputado}» y el OCR, en el renglón del cargo, «{disputa}», que no se le parece"
        de_cerca = renglon.cargo if renglon is not None else None
        por_el_renglon = cargo_por_el_renglon(de_cerca, disputa, disputado)
        if por_el_renglon:
            # Dos lectores distintos -- la IA mirando sólo el renglón y el OCR --
            # dicen lo mismo; parecido no es igual: a Revisión.
            del_cargo = Decision(
                por_el_renglon,
                False,
                f"{antes}; mirado sólo el renglón, ampliado, dice «{de_cerca}» y el OCR lo respalda: "
                f"queda «{por_el_renglon}», revíselo en el papel",
                True,
            )
        else:
            visto_de_cerca = f"; mirado sólo el renglón, «{de_cerca}»" if de_cerca else ""
            del_cargo = Decision(
                None, False, f"{antes}{visto_de_cerca}: el nombre va sin cargo, revíselo en el papel", True
            )
    cargo = anotar("el cargo", del_cargo)
    # Los números, sólo con evidencia que sea verdad (2026-12-11): ver ``decidir_la_cifra``.
    anclados = [jurado_o_posesion(texto) for texto in textos]
    del_numero = decidir_la_cifra(
        "el número",
        leido.numero,
        visto.numero,
        [
            *(a.numero for a in anclados if a is not None),
            *(n for n in (numero_del_renglon(t) for t in ocr_por_etiqueta.get(NUMERO_DE_LA_DILIGENCIA, ())) if n),
        ],
        otra=otra.numero,
        en_su_renglon=del_numero_en_su_renglon.numero if del_numero_en_su_renglon is not None else None,
        del_juez=del_juez.get(NUMERO_DE_LA_DILIGENCIA, ()),
        # El número no se fuerza aquí: lo que queda sin evidencia lo repara la
        # serie del libro (``numeros_por_la_serie``), que va después.
        sin_ceros=True,
    )
    numero = anotar("el número", del_numero)
    de_la_cedula_decidida = decidir_la_cifra(
        "la cédula",
        leido.cedula,
        visto.cedula,
        [
            *(a.cedula for a in anclados if a is not None),
            *(c for c in (cedula_del_renglon(t) for t in ocr_por_etiqueta.get(CEDULA, ())) if c),
        ],
        otra=otra.cedula,
        en_su_renglon=de_la_cedula.cedula if de_la_cedula is not None else None,
        del_juez=del_juez.get(CEDULA, ()),
        forzar=LARGO_DE_LA_CEDULA if forzar else None,
        largo_del_libro=largo_del_libro,
        de_las_opciones=del_juez.get(OPCIONES_DE_LA_CEDULA, ()),
        en_la_tira=next(iter(del_juez.get(EN_LA_TIRA_DE_LA_CEDULA, ())), None),
        ocr_de_cerca=next(iter(del_juez.get(DEL_OCR_DE_CERCA_DE_LA_CEDULA, ())), None),
    )
    cedula = anotar("la cédula", de_la_cedula_decidida)
    fecha = leido.fecha
    # Las miradas al renglón de su etiqueta, «En Cartagena, a los …»: la IA y el OCR.
    de_la_fecha = por_etiqueta.get(FECHA_DE_LA_DILIGENCIA)
    del_renglon = de_la_fecha.fecha if de_la_fecha is not None else None
    del_ocr_del_renglon = [
        hallada[0]
        for texto in ocr_por_etiqueta.get(FECHA_DE_LA_DILIGENCIA, ())
        if (hallada := fecha_en_toda_la_hoja(_plano(texto))) is not None
    ]
    miradas = [f for f in (otra.fecha, del_renglon, *del_ocr_del_renglon) if f is not None]
    # Lo leído que es la fecha de la resolución que lo nombró, y que ninguna
    # mirada al papel repite, no es la fecha de la diligencia: el OCR toma la
    # primera fecha entera de la hoja y la de la diligencia va en letras a mano
    # (la 603: «a los veintiún días del mes de junio» y «de fecha 18 de junio»).
    def dia_y_mes(f: date) -> tuple[int, int]:
        return f.day, f.month

    base = leido.fecha
    de_la_resolucion = None
    if (
        base is not None
        and dia_y_mes(base) in {dia_y_mes(f) for f in fechas_de_la_resolucion(textos)}
        and all(dia_y_mes(f) != dia_y_mes(base) for f in (visto.fecha, *miradas) if f is not None)
    ):
        de_la_resolucion = (
            f"la fecha: se leyó {base:%d-%m-%Y}, que es la de la resolución que lo nombró y no la de la diligencia"
        )
        base = None
    escrita = visto.fecha_escrita or (de_la_fecha.fecha_escrita if de_la_fecha is not None else None)
    antes = f"se leyó {leido.fecha:%d-%m-%Y} y " if leido.fecha else ""
    repetida = next((f for i, f in enumerate(miradas) if f in miradas[i + 1 :]), None)
    if base is not None and (base == visto.fecha or base in miradas):
        confirmados.add("la fecha")
    elif visto.fecha is not None and visto.fecha in miradas:
        confirmados.add("la fecha")
        notas.append(f"la fecha: {antes}el papel dice «{escrita}», dos veces")
        fecha = visto.fecha
    elif repetida is not None:
        confirmados.add("la fecha")
        notas.append(f"la fecha: {antes}el renglón de la fecha dice {repetida:%d-%m-%Y}, dos veces")
        fecha = repetida
    elif visto.fecha is not None:
        if base is None:
            dudas.append(f"la fecha: el papel dice «{visto.fecha_escrita}»; se dejó lo del papel: revíselo en el papel")
            fecha = visto.fecha
        else:
            dudas.append(
                f"la fecha: {antes}el papel parece decir «{visto.fecha_escrita}» (una sola vez): queda lo leído, revíselo en el papel"
            )
    elif base is None and del_renglon is not None:
        dudas.append(f"la fecha: el renglón de la fecha dice «{escrita}»; se dejó lo del papel: revíselo en el papel")
        fecha = del_renglon
    elif visto.fecha_escrita and ILEGIBLE in visto.fecha_escrita:
        dudas.append(f"la fecha: en el papel no se entiende entera («{visto.fecha_escrita}»): revíselo en el papel")
    if de_la_resolucion is not None:
        # Con la del papel confirmada basta decirlo; sin ella, a Revisión.
        if "la fecha" in confirmados:
            notas.append(de_la_resolucion)
        else:
            dudas.append(f"{de_la_resolucion}: revísela en el papel")

    # Un formulario con tinta nunca está «sin diligenciar» (UPD3859677, el 189:
    # tres lecturas del OCR ganaron a la IA porque ninguna ve la letra a mano).
    if cargo:
        titulo = f"{POSESION_DEL_CARGO} DE {cargo}"
    elif estaba_en_blanco and visto.tiene_tinta:
        titulo = DILIGENCIA_DE_POSESION
        notas.append("la diligencia: el OCR la leyó sin llenar y el papel trae los datos escritos a mano")
    else:
        titulo = leido.titulo if not estaba_en_blanco or not visto.tiene_tinta else DILIGENCIA_DE_POSESION
        if titulo and titulo.startswith(f"{POSESION_DEL_CARGO} DE ") and cargo is None:
            titulo = DILIGENCIA_DE_POSESION
    return Comprobacion(
        DatosDeLaDiligencia(titulo, nombre, numero, fecha, cedula),
        frozenset(confirmados),
        tuple(notas),
        tuple(dudas),
        numeros_leidos=del_numero.leidos,
        cedulas_leidas=de_la_cedula_decidida.leidos,
        cargo_en_disputa=disputa or None,
    )
