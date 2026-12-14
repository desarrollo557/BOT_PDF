"""Cada parámetro de la diligencia de posesión, comprobado contra el papel (2026-12-10).

El libro de formularios de 1947-1951 (UPD3859677): el cargo va a mano y el OCR
no lo ve; la IA del acta lee el texto deformado y saca un cargo que no está en la
hoja. La IA con visión copia la hoja a ciegas y cada campo se decide contra ella.
Nombres inventados.
"""

from __future__ import annotations

import json
from datetime import date

from resolutions.application.acta_consejo import InventariarActa, _Lectura
from resolutions.domain.acta_consejo import ActaDeConsejo, TramoDeActa
from resolutions.domain.diligencia_en_el_papel import (
    DatosDeLaDiligencia,
    LoVistoEnElPapel,
    cargo_del_papel,
    cedulas_que_no_casan,
    comprobar_la_diligencia,
    decidir,
    decidir_la_cifra,
    le_falta_una_cifra,
    leer_lo_visto,
)
from resolutions.domain.esqueleto_de_nombres import (
    cargo_con_sentido,
    cargo_corto,
    es_cargo_con_sentido,
    nombre_de_la_posesion,
)


def _respuesta(**datos) -> str:
    base = {"numero": "", "dia": "", "mes": "", "anio": "", "nombre": "", "cargo": "", "nombrado_en": "", "cedula": ""}
    return json.dumps({**base, **datos, "en_blanco": datos.get("en_blanco", False)})


def _lleno(**cambios) -> LoVistoEnElPapel:
    return leer_lo_visto(
        _respuesta(
            **{
                "numero": "85",
                "dia": "26",
                "mes": "Diciembre",
                "anio": "1947",
                "nombre": "Hugo Pardo Ruiz",
                "cargo": "Practicante Interno",
                "nombrado_en": "interinidad - noventa (90) días",
                "cedula": "1234567",
                **cambios,
            }
        )
    )


def _leido(**cambios) -> DatosDeLaDiligencia:
    datos = {
        "titulo": "POSESION DEL CARGO DE PRACTICANTE INTERNO",
        "nombre": "HUGO PARDO RUIZ",
        "numero": "85",
        "fecha": date(1947, 12, 26),
        "cedula": "1234567",
        **cambios,
    }
    return DatosDeLaDiligencia(**datos)


class TestLoQueCopiaLaIA:
    def test_la_respuesta_con_la_fecha_en_letras(self):
        visto = leer_lo_visto("Aquí está: " + _respuesta(dia="dos", mes="Diciembre", anio="1947", nombre="Hugo Pardo"))
        assert visto.fecha == date(1947, 12, 2)
        assert visto.fecha_escrita == "dos de Diciembre de 1947"

    def test_sin_json_no_hay_lectura(self):
        assert leer_lo_visto("no veo nada") is None
        assert leer_lo_visto(None) is None

    def test_en_blanco_solo_sin_tinta(self):
        assert leer_lo_visto(_respuesta(en_blanco=True)).en_blanco
        # La IA dice «en blanco» pero copió un nombre: no lo está.
        assert not leer_lo_visto(_respuesta(en_blanco=True, nombre="Hugo Pardo")).en_blanco


class TestElCargoDelPapel:
    def test_la_asignatura_entre_comillas_lleva_su_de(self):
        assert cargo_del_papel('Preparador "Cirugía Experimental"') == "PREPARADOR DE CIRUGIA EXPERIMENTAL"

    def test_como_fue_nombrado_no_es_el_cargo(self):
        assert cargo_del_papel("Preparador por concurso") == "PREPARADOR"
        assert cargo_del_papel("Preparador por cancuso") == "PREPARADOR"
        assert cargo_del_papel("Preparador por concurso de Histología") == "PREPARADOR DE HISTOLOGIA"
        assert cargo_del_papel("Practicante Interno con sueldo mensual de $ 40") == "PRACTICANTE INTERNO"

    def test_lo_deformado_no_es_un_cargo(self):
        assert es_cargo_con_sentido("PRACTICANTE INTERNO")
        assert es_cargo_con_sentido("BIBLIOTECARIA")
        for roto in ("PRACTICARTO INTERNA", "PREPARADO", "JEFE DE FR", "LECCIONES Y PRINCIPIOS"):
            assert not es_cargo_con_sentido(roto), roto


class TestElCargoRealEnElNombre:
    """La puerta final del nombre: nunca un cargo que no exista (sin IA también)."""

    def test_el_oficio_deformado_se_repara_si_es_uno_solo_y_muy_cerca(self):
        assert cargo_corto("PRACTICARTO INTERNA") == "PRACTICANTE INTERNA"
        assert cargo_corto("PRACTICARTE ELTERNO") == "PRACTICANTE EXTERNO"
        assert cargo_corto("PRACTICARLO INTERNO") == "PRACTICANTE INTERNO"
        assert cargo_corto("PREPARADOS") == "PREPARADOR"

    def test_lo_que_sigue_deformado_se_corta(self):
        assert cargo_corto("PRACTICANTE SOTURNO") == "PRACTICANTE"
        assert cargo_corto("PRACTICANTE EL TENO") == "PRACTICANTE"
        assert cargo_corto("PRACTICANTE INTERNO EN UN") == "PRACTICANTE INTERNO"
        assert cargo_corto("PRACTICANTE INTENUO DEL HOSPITAL SANTA CLARA") == "PRACTICANTE INTERNO DEL HOSPITAL SANTA CLARA"

    def test_la_materia_tras_el_oficio_se_queda(self):
        assert cargo_corto("PREPARADOR ANATOMIA PATOLOGICA") == "PREPARADOR DE ANATOMIA PATOLOGICA"  # con su «de» (2026-12-14)
        assert cargo_corto("PREPARADOR POR CONCURSO DE HISTOLOGIA") == "PREPARADOR DE HISTOLOGIA"
        assert cargo_corto("PROFESOR TITULAR DEL CURSO DE HISTOLOGIA") == "PROFESOR TITULAR DE HISTOLOGIA"

    def test_sin_oficio_es_cargo_ilegible(self):
        assert cargo_con_sentido("LECCIONES Y PRINCIPIOS") is None
        assert nombre_de_la_posesion("HUGO PARDO", "LECCIONES Y PRINCIPIOS") == "HUGO PARDO - POSESION SIN NUMERO - CARGO ILEGIBLE"
        assert nombre_de_la_posesion("HUGO PARDO", "PREPARADOR POR CANCUSO") == "HUGO PARDO - POSESION SIN NUMERO - PREPARADOR"


class TestCadaCampoContraElPapel:
    def test_lo_que_dicen_igual_queda_confirmado(self):
        hecho = comprobar_la_diligencia(_leido(), _lleno())
        assert hecho.datos == _leido()
        assert {"el nombre", "el cargo", "el número", "la cédula", "la fecha"} <= hecho.confirmados
        assert not hecho.dudas

    def test_el_cargo_que_invento_la_ia_del_texto_lo_corrigen_dos_miradas(self):
        # «PRACTICANTE DENTISTA» donde la hoja dice «Practicante Interno».
        leido = _leido(titulo="POSESION DEL CARGO DE PRACTICANTE DENTISTA")
        hecho = comprobar_la_diligencia(leido, _lleno(), segunda=_lleno())
        assert hecho.datos.titulo == "POSESION DEL CARGO DE PRACTICANTE INTERNO"
        assert "el cargo" in hecho.confirmados

    def test_una_sola_mirada_no_cambia_lo_que_tiene_sentido(self):
        # Una mirada de la IA lee «PARDA» por «PARDO»: queda lo leído, a Revisión.
        leido = _leido(titulo="POSESION DEL CARGO DE PRACTICANTE DENTISTA")
        hecho = comprobar_la_diligencia(leido, _lleno())
        assert hecho.datos.titulo == leido.titulo
        assert any("una sola vez" in d for d in hecho.dudas)
        # Y si la segunda mirada dice lo leído, lo leído queda confirmado.
        otra = comprobar_la_diligencia(leido, _lleno(), segunda=_lleno(cargo="Practicante Dentista"))
        assert otra.datos.titulo == leido.titulo and "el cargo" in otra.confirmados

    def test_el_cargo_respaldado_por_otra_lectura_queda_confirmado(self):
        hecho = comprobar_la_diligencia(
            _leido(titulo="POSESION DEL CARGO DE PRACTICANTE DENTISTA"),
            _lleno(),
            textos=["con el objeto de tomar posesión del cargo de Practicante Interno con sueldo"],
        )
        assert hecho.datos.titulo == "POSESION DEL CARGO DE PRACTICANTE INTERNO"
        assert "el cargo" in hecho.confirmados
        assert not any("el cargo" in d for d in hecho.dudas)

    def test_el_cargo_deformado_o_que_faltaba(self):
        deformado = comprobar_la_diligencia(_leido(titulo="POSESION DEL CARGO DE PRACTICARTO INTERNA"), _lleno())
        assert deformado.datos.titulo == "POSESION DEL CARGO DE PRACTICANTE INTERNO"
        sin_cargo = comprobar_la_diligencia(_leido(titulo="DILIGENCIA DE POSESION"), _lleno(cargo="Practicante Externo"))
        assert sin_cargo.datos.titulo == "POSESION DEL CARGO DE PRACTICANTE EXTERNO"

    def test_lleno_nunca_sale_sin_diligenciar(self):
        # Tres lecturas del OCR no ven la letra a mano y votan «sin diligenciar».
        hecho = comprobar_la_diligencia(
            _leido(titulo="DILIGENCIA DE POSESION SIN DILIGENCIAR", nombre="HUGO PARDO RUIZ"), _lleno()
        )
        assert hecho.datos.titulo == "POSESION DEL CARGO DE PRACTICANTE INTERNO"

    def test_en_blanco_de_verdad(self):
        hecho = comprobar_la_diligencia(
            _leido(titulo="DILIGENCIA DE POSESION", nombre=None, cedula=None), leer_lo_visto(_respuesta(en_blanco=True))
        )
        assert hecho.datos.titulo == "DILIGENCIA DE POSESION SIN DILIGENCIAR"
        assert hecho.datos.nombre is None

    def test_sin_nada_leido_y_dos_miradas_distintas_vale_la_ampliada(self):
        # «PREPARADO» no es un cargo; la hoja entera lee «Química», la ampliada «Cirugía».
        hecho = comprobar_la_diligencia(
            _leido(titulo="POSESION DEL CARGO DE PREPARADO"),
            _lleno(cargo='Preparador "Química Experimental"'),
            segunda=_lleno(cargo='Preparador "Cirugía Experimental"'),
        )
        assert hecho.datos.titulo == "POSESION DEL CARGO DE PREPARADOR DE CIRUGIA EXPERIMENTAL"
        assert any("de cerca" in d for d in hecho.dudas)
        # La primera no leyó un cargo y la ampliada sí.
        otra = comprobar_la_diligencia(
            _leido(titulo="DILIGENCIA DE POSESION"), _lleno(cargo="Eximo"), segunda=_lleno(cargo="Practicante Externo")
        )
        assert otra.datos.titulo == "POSESION DEL CARGO DE PRACTICANTE EXTERNO"

    def test_ilegible_en_el_papel_no_borra_lo_leido(self):
        hecho = comprobar_la_diligencia(_leido(), _lleno(cargo="?"))
        assert hecho.datos.titulo == "POSESION DEL CARGO DE PRACTICANTE INTERNO"
        assert any("no se entiende" in d for d in hecho.dudas)

    def test_un_nombre_muy_distinto_no_reemplaza_lo_leido(self):
        # La IA pudo mirar otro renglón (el del Decano): queda lo leído, para Revisión.
        hecho = comprobar_la_diligencia(_leido(), _lleno(nombre="Tomas Lara Pino"))
        assert hecho.datos.nombre == "HUGO PARDO RUIZ"
        assert any("muy distinto" in d for d in hecho.dudas)

    def test_el_nombre_mal_leido_lo_corrige_el_papel_dos_veces(self):
        assert comprobar_la_diligencia(_leido(nombre="HUGO PAEDO RUIZ"), _lleno(), segunda=_lleno()).datos.nombre == "HUGO PARDO RUIZ"
        # Las dos miradas no coinciden: queda lo leído.
        dispares = comprobar_la_diligencia(_leido(nombre="HUGO PAEDO RUIZ"), _lleno(), segunda=_lleno(nombre="Hugo Pando Ruiz"))
        assert dispares.datos.nombre == "HUGO PAEDO RUIZ"

    def test_la_fecha_y_la_cedula_del_papel(self):
        # El OCR leyó basura, no otra lectura del mismo número: valen las dos miradas de la IA.
        hecho = comprobar_la_diligencia(_leido(fecha=date(1947, 12, 2), cedula="22222"), _lleno(), segunda=_lleno())
        assert hecho.datos.fecha == date(1947, 12, 26)
        assert hecho.datos.cedula == "1234567"
        assert {"la fecha", "la cédula"} <= hecho.confirmados

    def test_una_cifra_en_disputa_deja_la_cedula_vacia(self):
        # «No quiero números equivocados» (el operador, 2026-12-11): una cifra
        # que el OCR lee de otra manera está en disputa; sin las tres clases, vacía.
        hecho = comprobar_la_diligencia(_leido(cedula="1234561"), _lleno(), segunda=_lleno())
        assert hecho.datos.cedula is None
        assert "la cédula" not in hecho.confirmados
        assert any("cifras en disputa" in duda and "«1234561»" in duda for duda in hecho.dudas)


class TestDecidir:
    def test_sin_lo_visto_queda_lo_leido_sin_confirmar(self):
        decision = decidir("el cargo", "PRACTICANTE", None)
        assert decision.valor == "PRACTICANTE" and not decision.confirmado and decision.nota is None

    def test_en_parte_ilegible_no_reemplaza_algo_con_sentido(self):
        decision = decidir("el cargo", "PRACTICANTE INTERNO", "PRACTICANTE ?", con_sentido=es_cargo_con_sentido)
        assert decision.valor == "PRACTICANTE INTERNO" and decision.en_duda


class _HojaFalsa:
    page_count = 1

    def render(self, pagina, franja, dpi, formato="png"):
        return b"jpeg"


class _IAQueCopia:
    def __init__(self, respuesta: str):
        self.respuesta = respuesta
        self.pedidos = []

    def resumir(self, texto, imagen=None):
        self.pedidos.append((texto, imagen))
        return self.respuesta


class TestElPasoDelInventario:
    def test_cada_diligencia_se_mira_en_el_papel_y_se_corrige(self):
        ia = _IAQueCopia(_respuesta(numero="85", dia="26", mes="Diciembre", anio="1947", nombre="Hugo Pardo Ruiz", cargo="Practicante Interno"))
        lectura = _Lectura(
            tramo=TramoDeActa(1, 1),
            acta=ActaDeConsejo(
                rotulo="ACTA DE GRADO", titulo="POSESION DEL CARGO DE PRACTICANTE DENTISTA", nombre="HUGO PARDO RUIZ", numero="85"
            ),
            foliadas=[1],
        )
        InventariarActa(lector_del_papel=ia)._comprobar_con_el_papel(_HojaFalsa(), [lectura])
        # Una mirada a la hoja y, como no coincidía con lo leído, otra al cuerpo ampliado.
        assert len(ia.pedidos) == 2 and ia.pedidos[0][1] == b"jpeg"
        assert lectura.acta.titulo == "POSESION DEL CARGO DE PRACTICANTE INTERNO"
        assert lectura.acta.fecha == date(1947, 12, 26)
        assert any("el cargo" in nota for nota in lectura.razonado)

    def test_sin_ia_no_se_toca_nada(self):
        lectura = _Lectura(
            tramo=TramoDeActa(1, 1), acta=ActaDeConsejo(rotulo="ACTA DE GRADO", titulo="DILIGENCIA DE POSESION"), foliadas=[1]
        )
        InventariarActa()._comprobar_con_el_papel(_HojaFalsa(), [lectura])
        assert lectura.acta.titulo == "DILIGENCIA DE POSESION"
        assert not lectura.razonado

    def test_lo_que_no_es_diligencia_no_se_mira(self):
        ia = _IAQueCopia(_respuesta())
        lectura = _Lectura(
            tramo=TramoDeActa(1, 1), acta=ActaDeConsejo(rotulo="ACTA DE GRADO", titulo="MEDICO Y CIRUJANO"), foliadas=[1]
        )
        InventariarActa(lector_del_papel=ia)._comprobar_con_el_papel(_HojaFalsa(), [lectura])
        assert not ia.pedidos


class TestLaCifraConEvidencia:
    """``decidir_la_cifra``: UPD3859677 pág. 174 (2026-12-11), con cifras inventadas del mismo patrón."""

    def test_tres_lecturas_tres_numeros_queda_vacia(self):
        # El OCR, la IA y otra lectura, tres números distintos: el papel decía otro.
        decision = decidir_la_cifra("la cédula", "5548310", "524831", ["5548310", "5248314"], otra="5248314")
        assert decision.valor is None and decision.en_duda
        assert "«5548310»" in decision.nota and "«5248314»" in decision.nota

    def test_un_parecido_no_es_evidencia(self):
        assert decidir_la_cifra("la cédula", "5568310", "5568314").valor is None

    def test_dos_clases_sin_disputa(self):
        decision = decidir_la_cifra("la cédula", "5568314", "5568314", ["5568314"])
        assert decision.valor == "5568314" and decision.confirmado and decision.nota is None

    def test_dos_lecturas_del_ocr_son_una_sola_clase(self):
        assert decidir_la_cifra("la cédula", "5568314", None, ["5568314", "5568314"]).valor is None

    def test_las_tres_clases_valen_aunque_otro_ocr_dispute(self):
        decision = decidir_la_cifra("el número", "171", "121", ["151", "121"], otra="121", sin_ceros=True)
        assert decision.valor == "121" and decision.confirmado
        assert "«171»" in decision.nota

    def test_dos_clases_con_disputa_queda_vacio(self):
        decision = decidir_la_cifra("el número", "171", "121", ["171"], otra="121", sin_ceros=True)
        assert decision.valor is None and "cifras en disputa" in decision.nota

    def test_renglon_en_blanco_sin_lectura(self):
        decision = decidir_la_cifra("la cédula", None, "")
        assert decision.valor is None and not decision.en_duda


class TestLaCedulaQueLeFaltaUnaCifra:
    """2026-12-11: dos lectores pueden perder la misma cifra tenue (cifras inventadas del mismo patrón)."""

    def test_le_falta_una_cifra(self):
        assert le_falta_una_cifra("581630", "5816302")
        assert le_falta_una_cifra("581632", "5816302")
        assert not le_falta_una_cifra("581630", "5816399")
        assert not le_falta_una_cifra("5816302", "581630")

    def test_en_la_hoja_la_corta_no_tumba_a_la_entera(self):
        assert decidir_la_cifra("la cédula", "581630", "5816302", ["581630"], otra="5816302").valor == "5816302"

    def test_en_la_hoja_la_de_una_cifra_mas_disputa_a_la_corta(self):
        assert decidir_la_cifra("la cédula", "581630", "581630", ["581630"], otra="5816302").valor is None


class TestLasCedulasDelLibro:
    """``cedulas_que_no_casan``: la segunda puerta, el libro entero (nombres inventados)."""

    def test_a_la_de_la_misma_persona_le_falta_una_cifra(self):
        (retirada,) = cedulas_que_no_casan([("TOMAS LARA", "581630", 13), ("TOMAS LARA", "5816302", 18)])
        assert retirada.indice == 0 and "le falta una cifra" in retirada.nota and "pág. 18" in retirada.nota

    def test_la_misma_persona_con_cifras_distintas_las_dos_fuera(self):
        retiradas = cedulas_que_no_casan([("HUGO PARDO", "2807048", 1), ("HUGO PARDO", "2851048", 2)])
        assert [r.indice for r in retiradas] == [0, 1]

    def test_dos_personas_con_la_misma_cedula_las_dos_fuera(self):
        retiradas = cedulas_que_no_casan([("ANA RIOS", "20517", 5), ("PEDRO GIL", "20517", 9)])
        assert [r.indice for r in retiradas] == [0, 1] and "no puede ser de los dos" in retiradas[0].nota

    def test_el_nombre_mal_leido_no_retira_la_cedula(self):
        assert cedulas_que_no_casan([("JORGE MILANO", "1312680", 3), ("JORGE ASILANO", "1312680", 4)]) == []

    def test_lo_que_casa_y_lo_que_no_se_parece_se_queda(self):
        registros = [("TOMAS LARA", "5816302", 1), ("TOMAS LARA", "5816302", 9), ("LUIS PARDO", "3454455", 2), ("LUIS PARDO", "5572", 3)]
        assert cedulas_que_no_casan(registros) == []
