"""La fecha tal como la escribe el papel: en letra y en cifra, con su cita, y si las dos dicen lo mismo (2026-12-02).

Las fechas son el dato más flojo de los manuscritos (72-83 % en las 32 hojas
con verdad de la carpeta 13). Pero los libros de la Universidad suelen
escribir la fecha **dos veces**: «a los veinte y un (21) días del mes de
febrero de mil novecientos cuarenta (1940)». La palabra y la cifra entre
paréntesis las escribió la misma mano y las lee el mismo lector, pero un
error de lectura casi nunca cae igual en las dos: si dicen lo mismo, la fecha
se confirma por dentro; si no, hay que mirarla. Hasta hoy se tomaba la cifra
y se tiraba la palabra sin compararlas (``fechas._DIA_CON_CIFRA``).

``fechas_del_papel(texto)`` devuelve cada fecha **anclada al papel**: su cita
exacta, dónde está, el día y el año en letra y en cifra por separado, y
``coherente`` -- ``True`` si las dos formas dicen lo mismo, ``False`` si no,
``None`` si el papel escribe sólo una --. Cuando no coinciden, ``candidatas``
trae las dos fechas posibles: no se elige a ciegas.

El mes no se escribe dos veces: su lectura dudosa la decide el orden del
libro y el acuerdo entre lectores (``certeza_de_campos``), no este módulo.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from .fechas import MESES

_UNIDADES = {
    "UN": 1, "UNO": 1, "UNA": 1, "PRIMERO": 1, "PRIMER": 1, "DOS": 2, "TRES": 3, "CUATRO": 4, "CINCO": 5,
    "SEIS": 6, "SIETE": 7, "OCHO": 8, "NUEVE": 9, "DIEZ": 10, "ONCE": 11, "DOCE": 12, "TRECE": 13,
    "CATORCE": 14, "QUINCE": 15, "DIECISEIS": 16, "DIEZ Y SEIS": 16, "DIECISIETE": 17, "DIECIOCHO": 18,
    "DIECINUEVE": 19, "VEINTE": 20, "VEINTIUNO": 21, "VEINTIUN": 21, "VEINTIDOS": 22, "VEINTITRES": 23,
    "VEINTICUATRO": 24, "VEINTICINCO": 25, "VEINTISEIS": 26, "VEINTISIETE": 27, "VEINTIOCHO": 28,
    "VEINTINUEVE": 29, "TREINTA": 30, "CUARENTA": 40, "CINCUENTA": 50, "SESENTA": 60, "SETENTA": 70,
    "OCHENTA": 80, "NOVENTA": 90,
}  # fmt: skip

_NUMERO = r"(?:y|un[oa]?|primer[o]?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|diecis[eé]is|diecisiete|dieciocho|diecinueve|veinte|veinti\w+|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa)"
_MES = "|".join(sorted(MESES, key=len, reverse=True))

#: «a los veinte y un (21) días del mes de febrero de(l año de) mil novecientos cuarenta (1940)»,
#: «a 6 de diciembre de 1958», «el día 3 de enero de 1939»: la fórmula de la fecha, con sus dos formas.
_FECHA = re.compile(
    rf"(?P<dia_l>\b{_NUMERO}(?:\s+{_NUMERO}){{0,2}})?\s*(?:\(\s*(?P<dia_c>\d{{1,2}})\s*\))?"
    rf"(?(dia_l)|(?(dia_c)|\b(?P<dia_s>\d{{1,2}})[º°]?))"
    rf"\s*(?:d[ií]as?\s+)?(?:del\s+mes\s+)?de\s+(?P<mes>{_MES})\b"
    rf"\s*(?:,\s*)?(?:del?\s+)?(?:a[ñn]o\s+)?(?:de\s+)?"
    rf"(?P<anio_l>(?:mil\s+novecientos|mil\s+ochocientos|dos\s+mil)(?:\s+{_NUMERO})*)?"
    rf"\s*(?:\(\s*(?P<anio_c>[12]\.?\d{{3}})\s*\))?"
    rf"(?(anio_l)|(?(anio_c)|(?P<anio_s>\b[12]\.?\d{{3}}\b)))",
    re.IGNORECASE,
)


def _plano(texto: str) -> str:
    return unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().upper()


def _numero(palabras: str | None) -> int | None:
    """«veinte y un» → 21, «treinta» → 30, «diez y seis» → 16; ``None`` si no es un número."""
    if not palabras:
        return None
    plano = " ".join(_plano(palabras).split())
    if plano in _UNIDADES:
        return _UNIDADES[plano]
    total = 0
    for palabra in plano.split():
        if palabra == "Y":
            continue
        valor = _UNIDADES.get(palabra)
        if valor is None:
            return None
        total += valor
    return total or None


def _anio_en_letra(palabras: str | None) -> int | None:
    if not palabras:
        return None
    plano = " ".join(_plano(palabras).split())
    for base, prefijo in ((1900, "MIL NOVECIENTOS"), (1800, "MIL OCHOCIENTOS"), (2000, "DOS MIL")):
        if plano.startswith(prefijo):
            resto = plano[len(prefijo) :].strip()
            if not resto:
                return base
            numero = _numero(resto)
            return base + numero if numero is not None and numero < 100 else None
    return None


def _cifra(texto: str | None) -> int | None:
    if not texto:
        return None
    limpio = texto.replace(".", "")
    return int(limpio) if limpio.isdigit() else None


def _valida(dia: int | None, mes: int, anio: int | None) -> date | None:
    if dia is None or anio is None:
        return None
    try:
        return date(anio, mes, dia)
    except ValueError:
        return None


def _juntar_renglones(texto: str) -> str:
    """El texto sin los cortes de palabra al final del renglón: «mil no-\\nvecientos» es «mil novecientos»."""
    return re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", texto or "")


@dataclass(frozen=True, slots=True)
class FechaDelPapel:
    """Una fecha como la escribió el papel, con sus dos formas si las tiene."""

    fecha: date
    cita: str
    inicio: int
    fin: int
    mes: int
    dia_en_letra: int | None = None
    dia_en_cifra: int | None = None
    anio_en_letra: int | None = None
    anio_en_cifra: int | None = None
    #: Las fechas posibles cuando la letra y la cifra no coinciden: la de la letra y la de la cifra.
    candidatas: tuple[date, ...] = ()

    @property
    def coherente(self) -> bool | None:
        """``True`` si las dos formas del día y del año dicen lo mismo; ``False`` si alguna no; ``None`` si no hay dos."""
        pares = [
            (a, b)
            for a, b in ((self.dia_en_letra, self.dia_en_cifra), (self.anio_en_letra, self.anio_en_cifra))
            if a is not None and b is not None
        ]
        if not pares:
            return None
        return all(a == b for a, b in pares)


def fechas_del_papel(texto: str) -> list[FechaDelPapel]:
    """Cada fecha del texto anclada al papel, en el orden en que aparece."""
    plano = _juntar_renglones(texto)
    salida: list[FechaDelPapel] = []
    for hallado in _FECHA.finditer(plano):
        mes = MESES.get(_plano(hallado.group("mes")).lower())
        if mes is None:
            continue
        dia_l = _numero(hallado.group("dia_l"))
        dia_l = dia_l if dia_l is not None and 1 <= dia_l <= 31 else None
        dia_c = _cifra(hallado.group("dia_c")) or _cifra(hallado.group("dia_s"))
        anio_l = _anio_en_letra(hallado.group("anio_l"))
        anio_c = _cifra(hallado.group("anio_c")) or _cifra(hallado.group("anio_s"))
        de_la_letra = _valida(dia_l if dia_l is not None else dia_c, mes, anio_l if anio_l is not None else anio_c)
        de_la_cifra = _valida(dia_c if dia_c is not None else dia_l, mes, anio_c if anio_c is not None else anio_l)
        fecha = de_la_letra or de_la_cifra
        if fecha is None:
            continue
        candidatas = tuple(dict.fromkeys(f for f in (de_la_letra, de_la_cifra) if f is not None))
        salida.append(
            FechaDelPapel(
                fecha=fecha,
                cita=" ".join(hallado.group(0).split()),
                inicio=hallado.start(),
                fin=hallado.end(),
                mes=mes,
                dia_en_letra=dia_l,
                dia_en_cifra=dia_c if hallado.group("dia_c") else None,
                anio_en_letra=anio_l,
                anio_en_cifra=anio_c if hallado.group("anio_c") else None,
                candidatas=candidatas if len(candidatas) > 1 else (),
            )
        )
    return salida
