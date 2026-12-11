"""Lo que toda habilidad arma igual antes de empezar.

Cuatro rutas parten un PDF de cuatro maneras, pero las cuatro necesitan lo
mismo para arrancar: saber de dónde viene el documento y a dónde va, por dónde
avisar del progreso, a quién preguntarle si debe seguir, un OCR, y -- las que
lo usan -- un modelo de visión o un oráculo de bordes. Cada ruta lo construía a
mano, con el bloque «si hay clave de Anthropic, Claude; si no, nada» escrito
tres veces y la elección del reportero de progreso, cuatro.

Los adaptadores se importan dentro de cada método y no arriba: el proceso de la
API no tiene por qué cargar MuPDF, Tesseract ni el SDK de Anthropic para
aceptar una subida.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...application.consumo import Consumo
from ...application.control import RunControl
from ...application.progress import ProgressEvent, ProgressReporter, Stage

logger = logging.getLogger(__name__)

#: En qué orden prueba la cascada cuando el operador no eligió. Es por costo, no
#: por calidad: Claude cachea las instrucciones, que en una caja se pagan una vez
#: por página; la capa gratuita de Gemini aguanta una caja preguntada de una sola
#: vez; Mistral no trae ninguna de las dos cosas, así que va último.
_CASCADE = ("claude", "gemini", "mistral")


@dataclass(frozen=True, slots=True)
class Taller:
    """El puesto de trabajo de una habilidad: de dónde, a dónde y con qué."""

    #: Los ajustes del servicio, tal como viajan al proceso worker.
    settings: dict
    job_id: str
    #: El PDF en el disco, bajo el nombre generado con que se guardó la subida.
    source: Path
    #: El nombre que le puso el operador, que es el que va a los informes.
    name: str
    #: La carpeta del trabajo, donde queda todo lo que se produzca.
    destination: Path
    progress: ProgressReporter
    control: RunControl
    #: Qué modelo pidió el operador para las costuras dudosas, si pidió alguno.
    oracle_choice: str | None
    #: Con qué se transcribe el papel: sólo Tesseract, o Tesseract y el OCR de
    #: Mistral donde el de casa no saque nada. Lo elige el operador al cargar el
    #: archivo, porque es él quien sabe si tiene delante un expediente
    #: mecanografiado -- donde el remoto no aportaría nada y se pagaría igual --
    #: o un libro donde todo lo que identifica al documento está escrito a mano.
    lectura_choice: str | None
    #: Con qué señal del papel se corta un libro de diplomas: por el folio de la
    #: esquina o por el número de cédula. Sólo lo mira esa habilidad; las demás
    #: cortan por lo suyo y este campo les da igual.
    corte_choice: str | None
    #: Qué se entrega como un archivo en una caja de correspondencia, una vez
    #: cortada: cada documento, o todos los de un mismo mes juntos. Sólo lo
    #: mira esa habilidad.
    agrupar_choice: str | None
    #: A dónde acabará la copia en una corrida sobre carpeta local.
    delivered_to: str | None
    operator: str | None
    #: Dónde se anota lo que este trabajo le pide a los proveedores de pago.
    #: Uno por trabajo y compartido por todos los adaptadores que el taller
    #: construya, para que el informe pueda decir cuánto costó el documento y
    #: no cuánto costó cada llamada por separado.
    consumo: Consumo = field(default_factory=Consumo)
    #: El tope común de llamadas a la IA de todo el servicio: un semáforo del
    #: Manager que comparten los procesos del pool. ``None`` fuera del servicio.
    turnos_de_ia: Any = None
    #: Las páginas que hay que leer, cuando no es el documento entero: al
    #: retomar una entrega a medias, las que faltan en el destino. Sólo la
    #: habilidad de libros de diplomas sabe leer así.
    paginas: tuple[int, ...] | None = None

    @classmethod
    def desde(cls, payload: dict) -> Taller:
        settings = payload["settings"]
        source = Path(payload["source"])
        return cls(
            settings=settings,
            job_id=payload["job_id"],
            source=source,
            name=payload.get("filename") or source.name,
            destination=Path(settings["output_dir"]) / payload["job_id"],
            progress=_reportero(payload),
            control=_control(payload),
            oracle_choice=payload.get("oracle"),
            lectura_choice=payload.get("lectura"),
            corte_choice=payload.get("corte"),
            agrupar_choice=payload.get("agrupar"),
            delivered_to=payload.get("destination"),
            operator=payload.get("operator"),
            turnos_de_ia=payload.get("turnos_de_ia"),
            paginas=tuple(int(n) for n in payload["paginas"]) if payload.get("paginas") else None,
            # El despachador lo crea antes de elegir ruta y lo deja en el
            # payload, para poder adjuntarlo al informe cuando la ruta vuelva.
            consumo=(
                payload["consumo"]
                if isinstance(payload.get("consumo"), Consumo)
                else Consumo(
                    precio_por_pagina=settings.get("precio_ocr_por_pagina"),
                    tope_de_paginas=settings.get("tope_paginas_ocr"),
                    tope_de_tokens_de_chat=settings.get("tope_tokens_de_chat"),
                )
            ),
        )


    def ocr(self):
        """El motor de lectura de este trabajo, que es el mismo para todas.

        Las cuatro habilidades piden su OCR aquí y ninguna sabe cuál le tocó:
        la de resoluciones le pedirá el número del encabezado, la de registros
        el folio de la esquina, la de correspondencia el texto con que decide
        las costuras y la de inventario la portada del archivo. Por eso activar
        el motor de pago las alcanza a las cuatro sin tocar ninguna.

        Sin llave se devuelve el local y no se avisa aquí: pedir un motor que no
        se puede pedir ya se rechazó en la API, antes de recibir el archivo.
        """
        from ...adapters.tesseract_ocr import HeaderAndPageOcr

        local = HeaderAndPageOcr(language=self.settings["ocr_language"])
        if not self._con_ia():
            return local

        llave = self.settings.get("mistral_api_key")
        if not llave:
            logger.warning(
                "se pidió leer con Mistral y no hay llave; se lee sólo con Tesseract"
            )
            return local

        from ...adapters.mistral_ocr import MistralOcr
        from ...adapters.ocr_cascada import OcrEnCascada

        ocr = MistralOcr(api_key=llave, consumo=self.consumo, turnos=self.turnos_de_ia, antes_de_pedir=self.control.check)
        return OcrEnCascada(local=local, remoto=self.lector_de_manuscritos(ocr, llave), consumo=self.consumo)

    def lector_de_manuscritos(self, ocr, llave: str):
        """El lector de pago de la hoja escrita a mano: OCR, paleógrafo y conciliador (2026-11-30).

        Ver ``adapters.lector_de_manuscritos``: la hoja manuscrita entera se lee
        dos veces -- el OCR de documentos y la transcripción literal con visión
        -- y la conciliación decide cada diferencia mirando la imagen. Una franja
        o una esquina siguen con el OCR sólo.
        """
        from ...adapters.lector_de_manuscritos import (
            DISYUNTOR_DEL_CHAT,
            ENCABEZADO_DEL_CONCILIADOR,
            ENCABEZADO_DEL_PALEOGRAFO,
            INSTRUCCIONES_DEL_CONCILIADOR,
            INSTRUCCIONES_DEL_PALEOGRAFO,
            PLAZO_DE_UNA_CONSULTA,
            LectorDeManuscritos,
        )
        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor

        def chat(instrucciones: str, encabezado: str, proveedor: str) -> MistralResumidor:
            return MistralResumidor(
                llave,
                config=MistralResumenConfig(
                    model="mistral-medium-latest",
                    max_tokens=2200,
                    temperatura=0.0,
                    # En streaming: el plazo es el silencio que se le aguanta, no
                    # lo que tarda la hoja entera (2026-12-09).
                    timeout_seconds=PLAZO_DE_UNA_CONSULTA,
                    streaming=True,
                    # La repetición de lo que calló la decide el lector, con
                    # el disyuntor: sólo si Mistral viene contestando (2026-12-09).
                    repetir_tras_enviar=False,
                ),
                consumo=self.consumo,
                turnos=self.turnos_de_ia,
                instrucciones=instrucciones,
                encabezado=encabezado,
                antes_de_pedir=self.control.check,
                proveedor=proveedor,
            )

        return LectorDeManuscritos(
            ocr,
            paleografo=chat(INSTRUCCIONES_DEL_PALEOGRAFO, ENCABEZADO_DEL_PALEOGRAFO, "mistral-paleografo"),
            conciliador=chat(INSTRUCCIONES_DEL_CONCILIADOR, ENCABEZADO_DEL_CONCILIADOR, "mistral-conciliador"),
            disyuntor=DISYUNTOR_DEL_CHAT,
        )

    def vision(self):
        """El modelo de visión para el último peldaño de la cascada, o nadie.

        Con «Solo OCR», nadie: es una IA de pago, y esa elección existe para
        no gastar en lo que no se pidió.
        """
        from ...adapters.claude_vision import (
            ClaudeVisionConfig,
            ClaudeVisionOracle,
            NullVisionOracle,
        )

        api_key = self.settings.get("anthropic_api_key")
        if not api_key or not self._con_ia():
            return NullVisionOracle()
        from anthropic import Anthropic

        from ...adapters.claude_vision import REINTENTOS, SEGUNDOS_POR_PETICION

        return ClaudeVisionOracle(
            client=Anthropic(api_key=api_key, timeout=SEGUNDOS_POR_PETICION, max_retries=REINTENTOS),
            config=ClaudeVisionConfig(model=self.settings["vision_model"]),
            consumo=self.consumo,
        )

    def pipeline(self, ocr):
        """La cascada de lectura, con el OCR que se le dé y la visión que haya."""
        from ...application.pipeline import ClassificationPipeline, PipelineConfig

        return ClassificationPipeline(
            ocr=ocr,
            vision=self.vision(),
            config=PipelineConfig(
                max_workers=self.settings["page_workers"],
                mosaic_size=self.settings["mosaic_size"],
            ),
            progress=self.progress,
            control=self.control,
        )

    def oraculo_de_bordes(self):
        """Quién juzga las costuras que la estructura no decidió.

        Con «Solo OCR», nadie: las costuras dudosas se unen y van a revisión
        (ante la duda se une). Lo decidió el operador: «cuando sea solo OCR,
        sea solo OCR». Antes el oráculo en «auto» consultaba al modelo que
        tuviera llave aunque se hubiera elegido no gastar.
        """
        if not self._con_ia():
            from ...adapters.boundary_prompt import NullBoundaryOracle

            return NullBoundaryOracle()
        return _boundary_oracle(self.settings, self.oracle_choice, consumo=self.consumo)

    def juez_de_costuras(self):
        """Quién decide lo que el revisor de cortes dejó fuera del margen, o nadie.

        Mistral, la llave que eligió el operador el 2026-11-05. Con «Solo OCR»,
        nadie: el revisor corrige sólo lo seguro y el resto va a revisión.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None
        from ...adapters.mistral_revisor import MistralJuezDeCosturas

        return MistralJuezDeCosturas(api_key=llave, consumo=self.consumo, turnos=self.turnos_de_ia, antes_de_pedir=self.control.check)

    def juez_de_datos(self):
        """Quién busca en el papel, citándolo, los datos dudosos -- las fechas -- de cada documento, o nadie.

        El del revisor de fechas al procesar (el operador, 2026-11-10). Con
        «Solo OCR», nadie: lo dudoso va a Revisión con su motivo.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None
        from ...adapters.mistral_juez_de_datos import MistralJuezDeDatos

        return MistralJuezDeDatos(
            api_key=llave, consumo=self.consumo, turnos=self.turnos_de_ia, antes_de_pedir=self.control.check
        )

    def con_ia(self) -> bool:
        """Si el operador pidió la ayuda de pago para este trabajo."""
        return self._con_ia()

    def _con_ia(self) -> bool:
        """Si este trabajo puede pedirle páginas al motor de pago."""
        from ...application.lectura import LecturaChoice

        return LecturaChoice.parse(self.lectura_choice) in (
            LecturaChoice.MISTRAL,
            LecturaChoice.MISTRAL_NOMBRES,
        )

    def mosaico(self):
        """Quien lee los nombres de muchas caras pagando por unas pocas páginas.

        Con cualquiera de las dos lecturas de pago. En la de ahorro **sustituye**
        a la lectura entera: de esas caras se lee el nombre y nada más, que es la
        renuncia que el operador aceptó. En la completa **repesca** lo que la
        tanda dejó sin nombre: viajando en tanda, el motor de pago devuelve el
        renglón manuscrito como imagen en una de cada seis caras, y en la franja
        ampliada lo lee.
        """
        from ...adapters.mosaico_de_nombres import MosaicoDeNombres

        return self._mosaico(MosaicoDeNombres)

    def mosaico_de_cedulas(self):
        """Quien repesca la cédula en franjas ampliadas, con cualquier lectura de pago.

        A página entera el motor de pago se come dígitos de la cédula
        manuscrita; en la franja del renglón "C.C. No." los lee casi todos, y
        cuesta una página facturada por cada diez caras.
        """
        from ...adapters.mosaico_de_nombres import MosaicoDeCedulas

        return self._mosaico(MosaicoDeCedulas)

    def lectura_de_ahorro(self) -> bool:
        """Si el operador eligió pagar por la franja del nombre y no por la hoja."""
        from ...application.lectura import LecturaChoice

        return LecturaChoice.parse(self.lectura_choice) is LecturaChoice.MISTRAL_NOMBRES

    def _mosaico(self, clase):
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_ocr import MistralOcr

        motor = MistralOcr(api_key=llave, consumo=self.consumo, turnos=self.turnos_de_ia, antes_de_pedir=self.control.check)
        return clase(
            leer=lambda imagen: motor.read(imagen).text,
            # La mitad de los lectores de página: un mosaico son diez caras, y
            # cuatro en vuelo son cuarenta franjas en camino.
            lectores=max(1, int(self.settings.get("page_workers") or 8) // 2),
        )

    def mosaico_de_campo(self, franja, *, localizar=None, tamano: int = 3, dpi: int = 450, por_etiqueta: bool = True):
        """Quien relee un campo de muchas páginas en su renglón ampliado, con cualquier lectura de pago.

        La segunda lectura estándar de todas las habilidades (``domain/doble_lectura.py``):
        cada una describe su campo con una ``Franja``. Con «Solo OCR» no hay.
        ``localizar`` dice a qué altura está el rótulo; sin él lo busca Tesseract.
        Sin ``por_etiqueta`` se reparte sólo por el orden de los rótulos.
        """
        from ...adapters.mosaico_de_nombres import (
            MosaicoDeCampo,
            ubicar_con_tesseract,
            ubicar_encima_de,
        )

        if localizar is None:
            # El campo justo encima de su vecino de abajo, si la franja lo dice.
            localizar = ubicar_encima_de(franja.encima_de) if franja.encima_de else ubicar_con_tesseract
        # Tres renglones por imagen y a 450 ppp: con diez, el proveedor reducía
        # la imagen y la letra a mano dejaba de leerse (UPD3859718, 2026-10-30).
        # Lo escrito a máquina admite más: el nombre de Medicina, ocho a 300.
        return self._mosaico(
            lambda **opciones: MosaicoDeCampo(
                franja, localizar=localizar, tamano=tamano, dpi=dpi,
                por_etiqueta=por_etiqueta, **opciones,
            )
        )

    def mosaico_de_cabeceras(self, *, tamano: int = 10, dpi: int = 200):
        """Quien lee la cabecera de muchas hojas, cada una bajo su «PAGINA n», con cualquier lectura de pago.

        Lo usan las nóminas (2026-11-06): de una tarjeta, apellidos, nombre,
        cédula y año; de una hoja manuscrita, el renglón del nombre. Diez por
        página facturada. Con «Solo OCR», nadie.
        """
        from ...adapters.mosaico_de_cabeceras import MosaicoDeCabeceras

        return self._mosaico(lambda **opciones: MosaicoDeCabeceras(tamano=tamano, dpi=dpi, **opciones))

    def mosaico_de_fechas(self):
        """Quien repesca la fecha manuscrita en el pie del diploma, con cualquier lectura de pago.

        La fecha va escrita a mano en la fórmula "a los X días del mes de Y de mil
        novecientos Z". Tesseract no la lee; el motor de pago sí.
        En la franja del pie (12% de la hoja) agrupa 10 caras = 1 página facturada.
        """
        from ...adapters.mosaico_de_fechas import MosaicoDeFechas

        return self._mosaico(MosaicoDeFechas)

    def mistral_summary(self):
        """Adaptador para generar resúmenes de actas con Mistral (chat completions)."""
        from ...adapters.mistral_summary import (
            MistralSummaryAdapter,
            MistralSummaryConfig,
        )

        api_key = self.settings.get("mistral_api_key")
        if not api_key or not self._con_ia():
            return None
        return MistralSummaryAdapter(
            api_key=api_key,
            config=MistralSummaryConfig(),
            consumo=self.consumo,
        )

    def resumidor(self):
        """Quien escribe el resumen de un acta de consejo, si se pidió la IA.

        Lee el texto que ya sacó el OCR de casa, nunca la imagen: se paga por
        los tokens del resumen y no por página. Con «Solo OCR» no hay
        resumidor, porque gastar en lo que el operador no pidió es justo lo que
        esa elección existe para evitar.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import PROVEEDOR, MistralResumidor

        return MistralResumidor(
            api_key=llave,
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            antes_de_pedir=self.control.check,
            proveedor=PROVEEDOR,
        )

    def resumidor_del_resuelve(self):
        """Quien resume lo que resuelve una resolución para su asunto en el FUID, si se pidió la IA.

        El operador, 2026-12-02: las resoluciones manuscritas, «sacar el
        resuelve y un resumen, pero manteniendo el estándar ortográfico». Lee el
        texto del RESUELVE que ya se leyó de la hoja, nunca la imagen: se paga
        por tokens. Con «Solo OCR» no hay, y el asunto lleva el artículo primero.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.asunto_de_la_resolucion import (
            INSTRUCCIONES_PARA_RESUMIR_EL_RESUELVE,
        )

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(max_tokens=300, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_RESUMIR_EL_RESUELVE,
            encabezado="Lo que resuelve la resolución",
            antes_de_pedir=self.control.check,
            proveedor="mistral-resuelve",
        )

    def nombrador(self):
        """Quien nombra con la IA un documento que nada supo nombrar, si se pidió la IA.

        Lo pidió el operador el 2026-10-22: «que la IA, de acuerdo al cuerpo del
        PDF, le agregue el nombre; la idea es que no se vaya vacío». Es el chat
        pequeño, con el catálogo del cliente como contexto, y sólo para el
        documento que se iba a llamar por su caja y sus páginas. Con «Solo OCR»
        no hay nombrador.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.nombre_oficial import instrucciones_para_nombrar

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(max_tokens=40, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=instrucciones_para_nombrar(),
            encabezado="Texto del documento",
            proveedor="mistral-nombrador",
        )

    def lector_del_estudiante(self):
        """Quien saca con la IA el nombre de un estudiante del texto de su ficha, si se pidió la IA.

        Lo pidió el operador el 2026-10-30: «ningún PDF sin nombre; cuando vaya
        sin nombre, que sea la IA quien actúe». Lee el texto que el OCR de pago
        ya sacó de la ficha, no la imagen: se paga por tokens. Con «Solo OCR» no hay.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.historia_academica import INSTRUCCIONES_DEL_ESTUDIANTE

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(max_tokens=40, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_DEL_ESTUDIANTE,
            encabezado="Texto de la ficha",
            proveedor="mistral-lector-del-estudiante",
        )

    def corrector_de_nombres(self):
        """Quien corrige con la IA un nombre mal leído a la forma correcta más cercana, si se pidió la IA.

        Lo pidió el operador el 2026-11-03: «si el nombre está mal escrito, que
        la IA le coloque una aproximación correcta y muy cercana». Recibe las
        lecturas del nombre, no la imagen: se paga por tokens. Lo que contesta
        sólo vale si es una aproximación de lo leído
        (``domain/historia_medicina.py``, ``aproximacion_de_la_ia``).
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.historia_medicina import INSTRUCCIONES_PARA_CORREGIR_EL_NOMBRE

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(max_tokens=60, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_CORREGIR_EL_NOMBRE,
            encabezado="Lecturas del nombre",
            proveedor="mistral-corrector-de-nombres",
        )

    def juez_del_nombre(self, instrucciones: str | None = None):
        """Quien mira el renglón del nombre con las lecturas del OCR al lado y dice lo que está escrito, si se pidió la IA.

        Lo pidió el operador el 2026-11-17 para Enfermería: «que esté la IA
        para saber aproximar el nombre y acertar con el nombre comparando». Las
        lecturas del OCR se equivocan juntas en la misma letra; un modelo que
        ve la imagen las desempata. El mediano, con visión: el pequeño leyó
        SILVIA, ZANACHO y DOENAS donde el mediano leyó ETILVIA, CORTES y DUEÑAS
        (UPD3859718). Cobra por token, unas 1.600 por estudiante. Lo que
        contesta sólo vale si es una aproximación de lo leído
        (``domain/historia_medicina.py``, ``nombre_mirado``).
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.historia_medicina import INSTRUCCIONES_PARA_MIRAR_EL_NOMBRE

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(model="mistral-medium-latest", max_tokens=60, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            # Las de la ficha, o las de quien lo pide: el acta de grado escribe el
            # nombre de pila primero (2026-12-01).
            instrucciones=instrucciones or INSTRUCCIONES_PARA_MIRAR_EL_NOMBRE,
            encabezado="Lecturas del OCR",
            antes_de_pedir=self.control.check,
            proveedor="mistral-juez-del-nombre",
        )

    def transcriptor_de_sellos(self):
        """Quien transcribe con visión el sello de tinta que el OCR de pago devolvió como imagen, si se pidió la IA.

        El OCR de Mistral toma a veces el sello de tinta por una imagen y no lo
        transcribe -- «![img-0.jpeg]» donde va el recuadro --: el recurso de
        1005117 (UPD2973878 pág. 6, UPD2437857 pág. 4) salía sin su RE a mano
        (2026-11-18; el operador: «no ignores los sellos por tener poca tinta…
        capacidad de reconocimiento visual»). El modelo mediano, con visión, lo
        lee como lo ve; lo que dice pasa por la misma validación del agente que
        cualquier RE a mano (año y oficina).
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.sello import INSTRUCCIONES_PARA_TRANSCRIBIR_EL_SELLO

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(model="mistral-medium-latest", max_tokens=160, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_TRANSCRIBIR_EL_SELLO,
            encabezado="Lo que el OCR leyó de la cabecera",
            antes_de_pedir=self.control.check,
            proveedor="mistral-transcriptor-de-sellos",
        )

    def buscador_de_re(self):
        """Quien busca con visión cada RE de una hoja entera, para el documento que salió sin RE, si se pidió la IA.

        El barrido de la hoja (el operador, 2026-11-23: «cuando no exista el
        RE, que de verdad el bot se asegure muy bien»). Lo que dice es un
        lector más: se cree con otro lector o casado con un impreso de la caja.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.sello import INSTRUCCIONES_PARA_BUSCAR_EL_RE

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(model="mistral-medium-latest", max_tokens=320, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_BUSCAR_EL_RE,
            encabezado="Lo que el OCR leyó de la hoja",
            antes_de_pedir=self.control.check,
            proveedor="mistral-buscador-de-re",
        )

    def juez_de_candidatos_del_re(self):
        """El juez de la IA que mira el sello y elige uno de los RE leídos cuando no coinciden, si se pidió la IA.

        El operador, 2026-11-23: «implementa el juez de IA». Sólo elige entre lo
        leído (``domain.resolutor_del_re.eleccion_del_juez``): un RE que no
        está en la lista no vale.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.sello import INSTRUCCIONES_PARA_ELEGIR_EL_RE

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(model="mistral-medium-latest", max_tokens=40, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_ELEGIR_EL_RE,
            encabezado="Los RE leídos",
            antes_de_pedir=self.control.check,
            proveedor="mistral-juez-del-re",
        )

    def juez_de_anexos(self):
        """El juez de la IA que mira un anexo y elige a cuál documento de la caja pertenece, si se pidió la IA.

        El operador, 2026-11-23: «aproxima la unión de páginas por razonamiento
        también, con IA: hay veces que los PDF fuentes vienen con las páginas
        muy mal organizadas». Sólo cuando ni la secuencia ni la persona
        deciden, y sólo elige entre los documentos que se le dan
        (``domain.secuencia_de_anexos.eleccion_del_juez_de_anexos``).
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.secuencia_de_anexos import (
            ENCABEZADO_DE_LAS_OPCIONES,
            INSTRUCCIONES_PARA_UBICAR_EL_ANEXO,
        )

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(model="mistral-medium-latest", max_tokens=20, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_UBICAR_EL_ANEXO,
            encabezado=ENCABEZADO_DE_LAS_OPCIONES,
            antes_de_pedir=self.control.check,
            proveedor="mistral-juez-de-anexos",
        )

    def lector_de_fechas_a_la_vista(self):
        """Quien copia con visión las fechas de la hoja principal de un documento sin fecha, si se pidió la IA.

        El último recurso del agente de fechas (2026-11-18): cuando ni la capa,
        ni Tesseract, ni el OCR de pago dejan la fecha -- el OCR leyó
        «16/05/10-11-2021» donde el papel dice «Agosto-11-2021» (4100975 pág.
        15), o pegó el día del comprobante al ID de cobros (4100877) --.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.fecha_por_estructura import INSTRUCCIONES_PARA_LA_FECHA_A_LA_VISTA

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(model="mistral-medium-latest", max_tokens=120, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_LA_FECHA_A_LA_VISTA,
            encabezado="Pedido",
            antes_de_pedir=self.control.check,
            proveedor="mistral-fechas-a-la-vista",
        )

    def lector_del_acta_de_grado(self):
        """Quien saca con la IA, del texto de un acta de grado, sus cinco datos, si se pidió la IA.

        Número, fecha, título, nombre y cédula, entendidos como los lee una
        persona aunque la máquina de escribir los dejara corridos de sus
        renglones (UPD3859808, 2026-10-31). Lee el texto que el OCR de pago ya
        sacó, no la imagen: se paga por tokens. Con «Solo OCR» no hay.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.acta_grado import INSTRUCCIONES_DEL_ACTA_DE_GRADO

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(max_tokens=160, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_DEL_ACTA_DE_GRADO,
            encabezado="Texto del acta de grado",
            proveedor="mistral-acta-de-grado",
        )

    def lector_del_papel(self):
        """Quien copia con visión cada renglón de la diligencia de posesión, para comprobarla contra el papel, si se pidió la IA.

        El operador, 2026-12-10: «cada parámetro extraído … comprobado … con el
        papel como fuente principal». La IA del acta lee el texto del OCR y de lo
        deformado sacaba «PRACTICANTE DENTISTA» donde la hoja dice «Practicante
        Interno» (UPD3859677). Éste mira la imagen, a ciegas -- sin lo extraído
        --, y ``domain/diligencia_en_el_papel`` decide campo por campo. El
        mediano: el pequeño lee peor la letra a mano (Enfermería, 2026-11-17).
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.diligencia_en_el_papel import INSTRUCCIONES_PARA_LEER_LA_DILIGENCIA

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(model="mistral-medium-latest", max_tokens=300, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_LEER_LA_DILIGENCIA,
            encabezado="Pedido",
            antes_de_pedir=self.control.check,
            proveedor="mistral-verificador-del-papel",
        )

    def paleografo_de_cifras(self):
        """La IA que lee la cédula difícil en la tira de sus trazos separados, si se pidió la IA (2026-12-11).

        El mediano, como paleógrafo de cifras y sin la diligencia delante: con
        las instrucciones del lector de la diligencia leía peor la misma tira.
        Medido en 15 cédulas difíciles de UPD3859677: acierta 6 en la tira.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.diligencia_en_el_papel import INSTRUCCIONES_DEL_PALEOGRAFO

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(model="mistral-medium-latest", max_tokens=300, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_DEL_PALEOGRAFO,
            encabezado="Pedido",
            antes_de_pedir=self.control.check,
            proveedor="mistral-paleografo-de-cifras",
        )

    def lector_de_actas_colectivas(self):
        """Quien saca con la IA, del texto de un acta colectiva, su número, su fecha y la lista de sus graduados.

        El libro manuscrito de Odontología (UPD3859802, 2026-11-12): cada acta
        gradúa a una promoción -- treinta y tantos renglones «1. Castillo
        Castilla Freddy C.C. 45.761.728 de Cartagena» --, y la respuesta es una
        línea por graduado: de ahí el tope de tokens, muy por encima del de un
        graduado. Lee el texto que el OCR de pago ya sacó, no la imagen: se
        paga por tokens. Con «Solo OCR» no hay, y la lista se lee por regla.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.acta_grado import INSTRUCCIONES_DEL_ACTA_COLECTIVA

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(max_tokens=2500, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_DEL_ACTA_COLECTIVA,
            encabezado="Texto del acta de grado colectiva",
            proveedor="mistral-acta-colectiva",
        )

    def verificador_de_fichas(self):
        """Quien mira otra vez, con la IA, las casillas que le faltan a la ficha de un estudiante.

        Lo pidió el operador el 2026-11-06: «haz que los agentes se aseguren
        cuando en realidad no encuentren algo». Lee el texto que el OCR ya sacó
        de la ficha -- se paga por tokens, no por página -- y dice de cada
        casilla si trae un número, si está en blanco o si no se entiende. Con
        «Solo OCR» no hay: lo que falta se dice sin verificar.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.historia_academica import INSTRUCCIONES_PARA_VERIFICAR

        return MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(max_tokens=200, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_VERIFICAR,
            encabezado="Texto de la ficha del estudiante",
            proveedor="mistral-verificador-de-fichas",
        )

    def lector_de_folios(self):
        """Quien lee el folio manuscrito de un acta, si se pidió la IA.

        Lee sólo la esquina de la primera y la última hoja foliada, apiladas en
        una imagen: una página facturada por acta. Con «Solo OCR» no hay lector,
        y el acta sale con las hojas foliadas contadas por la tinta.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.esquinas_del_folio import LectorDeFolios
        from ...adapters.mistral_ocr import MistralOcr

        motor = MistralOcr(api_key=llave, consumo=self.consumo, turnos=self.turnos_de_ia, antes_de_pedir=self.control.check)
        return LectorDeFolios(leer=lambda imagen: motor.read(imagen).text)

    def lector_de_marcas(self):
        """Quien mira el número de acta escrito a mano en la esquina de cada hoja, si se pidió la IA (2026-12-03).

        El chat mediano con visión, una hoja por consulta: el OCR de pago no lee
        esa marca, y el modelo pequeño no la vio en ninguna hoja
        (``adapters/marcas_de_la_esquina.py``). Cobra por token. Con «Solo OCR», o
        sin llave, nadie: el razonamiento de las hojas sigue con lo que dice el texto.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.marcas_de_la_esquina import LectorDeMarcasConVision
        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.ficha_de_la_hoja import INSTRUCCIONES_PARA_LEER_LA_ESQUINA

        chat = MistralResumidor(
            api_key=llave,
            # El JSON de la hoja son unos cincuenta tokens; con margen para que no se corte.
            config=MistralResumenConfig(model="mistral-medium-latest", max_tokens=200, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_LEER_LA_ESQUINA,
            encabezado="Etiqueta de la hoja",
            antes_de_pedir=self.control.check,
            proveedor="mistral-marcas-de-la-esquina",
        )
        return LectorDeMarcasConVision(chat)

    def lector_de_anuladas(self):
        """Quien mira una hoja entera para ver si está anulada a mano, si se pidió la IA (2026-12-03).

        El mismo chat mediano con visión que mira la esquina, con otra pregunta
        (``adapters/marcas_de_la_esquina.py``). Sólo se le enseñan las hojas
        sospechosas de un libro de consejo: las que repiten número en su serie y
        la anterior a cada una. Con «Solo OCR», o sin llave, nadie.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.marcas_de_la_esquina import LectorDeAnuladasConVision
        from ...adapters.mistral_resumen import MistralResumenConfig, MistralResumidor
        from ...domain.ficha_de_la_hoja import INSTRUCCIONES_PARA_VER_SI_ESTA_ANULADA

        chat = MistralResumidor(
            api_key=llave,
            config=MistralResumenConfig(model="mistral-medium-latest", max_tokens=100, temperatura=0.0),
            consumo=self.consumo,
            turnos=self.turnos_de_ia,
            instrucciones=INSTRUCCIONES_PARA_VER_SI_ESTA_ANULADA,
            encabezado="Etiqueta de la hoja",
            antes_de_pedir=self.control.check,
            proveedor="mistral-acta-anulada",
        )
        return LectorDeAnuladasConVision(chat)

    def lector_de_pago(self):
        """Quien relee con la IA una hoja entera, si se pidió la IA.

        Lo usan las actas de grado para lo que Tesseract no supo leer del
        graduado: se paga sólo por esas hojas. Con «Solo OCR», o sin llave, no
        hay lector y el acta se queda con lo que leyó el de casa.
        """
        if not self._con_ia():
            return None
        llave = self.settings.get("mistral_api_key")
        if not llave:
            return None

        from ...adapters.mistral_ocr import MistralOcr

        return MistralOcr(api_key=llave, consumo=self.consumo, turnos=self.turnos_de_ia, antes_de_pedir=self.control.check)

    def lector_de_pago_de_manuscritos(self):
        """El lector de pago de los libros de actas: la hoja manuscrita entera con sus tres lecturas (2026-11-30).

        Las actas -- de consejo, de grado, los exámenes manuscritos -- releen
        con la IA la hoja que el de casa no supo leer; desde hoy esa hoja pasa
        por el lector de manuscritos (``adapters.lector_de_manuscritos``). Sus
        franjas -- el renglón del nombre, la esquina del folio -- siguen con el
        OCR sólo. Con «Solo OCR», o sin llave, nadie.
        """
        ocr = self.lector_de_pago()
        if ocr is None:
            return None
        return self.lector_de_manuscritos(ocr, self.settings["mistral_api_key"])

    def motor_de_lectura(self):
        """El motor de la lectura probabilística de los manuscritos (2026-12-02), o nadie.

        Arma el índice de cada hoja con lo que ya leyeron el OCR y la visión, y
        lo pesa con el modelo de palabra aprendido (el adoptado en
        ``modelos_dir`` si lo hay; si no, el que viene en ``assets``). No paga
        nada. Apagado con ``RESOLUTIONS_CERTEZA=apagada`` o con «Solo OCR».
        """
        if self.modo_certeza() == "apagada" or not self._con_ia():
            return None
        from ...application import modelos_en_uso
        from ...application.motor_de_lectura import MotorDeLectura
        from ...domain.indice_probabilistico import PesosDelIndice
        from ...domain.modelos_base import RegresionLogistica

        # El que el bot reentrenó solo y adoptó porque midió mejor (2026-12-02);
        # si no, el que viene con el bot.
        adoptado = modelos_en_uso.activo("palabra")
        if adoptado is not None and isinstance(adoptado.modelo, RegresionLogistica):
            return MotorDeLectura(pesos=PesosDelIndice(modelo=adoptado.modelo))
        datos = _modelo_de_palabra(self.settings.get("modelos_dir"))
        pesos = PesosDelIndice(modelo=RegresionLogistica.de_dict(datos["modelo"])) if datos else None
        return MotorDeLectura(pesos=pesos)

    def modo_certeza(self) -> str:
        return str(self.settings.get("certeza") or "sombra")

    def motivo_sin_resumidor(self) -> str:
        """Por qué este trabajo no tiene resumidor, dicho para la columna de notas."""
        if not self._con_ia():
            return "se leyó con «Solo OCR»"
        return "falta la llave de Mistral en el servicio"

    def rastreo(self):
        """Quién da la segunda mirada local a una cédula que no salió.

        Se construye siempre: es gratis en dinero y casi gratis en tiempo --
        sólo mira las caras que traen capa de texto y el rótulo impreso de la
        cédula --, y lo que recupera son páginas que iban camino del motor de
        pago. En un libro escaneado sin capa de texto no llega a mirar ninguna.
        """
        from ...adapters.rastreo_cedula import RastreoDeCedula

        return RastreoDeCedula(language=self.settings["ocr_language"])

    def criterio(self):
        """El criterio de corte que pidió el operador, o el de siempre.

        Lo desconocido no se adivina: la API lo rechaza antes de aceptar el
        archivo, así que llegar aquí con algo raro sólo pasa si alguien llama al
        worker por su cuenta, y entonces vale más fallar que cortar por un
        criterio que nadie pidió.
        """
        from ...domain.diploma import CriterioDeCorte

        return CriterioDeCorte.parse(self.corte_choice)

    def agrupacion(self):
        """Qué se entrega como un archivo: cada documento o cada mes.

        Como el criterio de corte, lo desconocido falla en vez de adivinarse: la
        API ya lo rechazó antes de aceptar el archivo.
        """
        from ...application.agrupacion import Agrupacion

        return Agrupacion.parse(self.agrupar_choice)

    def ubicacion(self):
        return _ubicacion(self.settings)


#: El modelo de palabra del índice probabilístico que viene con el bot (2026-12-02).
MODELO_DE_PALABRA = Path(__file__).resolve().parents[2] / "assets" / "modelo_de_palabra.json"


def _modelo_de_palabra(modelos_dir: object) -> dict | None:
    """El modelo de palabra: el adoptado en ``modelos_dir`` si lo hay; si no, el de ``assets``; o ``None``."""
    import json

    for ruta in ((Path(str(modelos_dir)) / "modelo_de_palabra.json") if modelos_dir else None, MODELO_DE_PALABRA):
        if ruta is None or not ruta.is_file():
            continue
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logger.warning("no se pudo leer el modelo de palabra %s", ruta, exc_info=True)
            continue
        if isinstance(datos, dict) and isinstance(datos.get("modelo"), dict):
            return datos
    return None


def _control(payload: dict) -> RunControl:
    """Lo que este trabajo consulta para saber si debe seguir.

    El diccionario viene de un Manager, así que leerlo cruza a otro proceso.
    Por eso se consulta una vez por página y no dentro del bucle de una: a esa
    cadencia el coste es invisible y la orden llega en un segundo.

    La clave por omisión es la del trabajo, porque lo normal es que procesar un
    documento sea la única cosa que corre bajo su identificador. No siempre: el
    FUID que se levanta a petición vuelve a leer un documento que ya terminó, y
    ese trabajo tiene que poder abandonarse sin que la orden se confunda con la
    del trabajo original -- que ya no existe, y cuya clave el registro reutiliza
    para decir en qué estado quedó. De ahí ``control_key``.
    """
    from ...application.control import FlagRunControl, NullRunControl

    controls = payload.get("controls")
    if controls is None:
        return NullRunControl()
    clave = payload.get("control_key") or payload["job_id"]
    return FlagRunControl(lambda: controls.get(clave))


def _reportero(payload: dict) -> ProgressReporter:
    """El canal por el que un adaptador informa de su avance.

    Devuelve un reportero nulo cuando no hay cola -- en las pruebas y en los
    scripts -- para que escribir PDF o planillas no dependa de que alguien esté
    mirando.
    """
    from ...adapters.queue_progress import QueueProgressReporter
    from ...application.progress import NullProgressReporter

    queue = payload.get("progress_queue")
    if queue is None:
        return NullProgressReporter()
    return QueueProgressReporter(queue, payload["job_id"])


def _anunciar(
    payload: dict,
    stage: Stage,
    page_count: int | None = None,
    *,
    detail: str | None = None,
    done: int | None = None,
    total: int | None = None,
    page_number: int | None = None,
    provenance: str | None = None,
) -> None:
    """Decir en qué va el trabajo, sin que un fallo del aviso lo interrumpa.

    Con ``page_number`` y ``provenance`` (en ``Stage.PAGE``) la pantalla pinta
    el cuadrito de esa página: sin ellos el monitor de las historias decía
    «0/?» y no pintaba ninguno (2026-11-03).

    El detalle y el contador no son adorno: una etapa que sólo dice su nombre
    dice lo mismo en el primer archivo que en el número 287, y desde la pantalla
    eso es indistinguible de estar colgado.
    """
    from ...adapters.queue_progress import QueueProgressReporter

    queue = payload.get("progress_queue")
    if queue is None:
        return
    # Y lo que lleva gastado hasta aquí, cuando algo se gastó: la pantalla lo
    # enseña en vivo y no sólo al final, que es cuando ya no hay nada que decidir.
    consumo = payload.get("consumo")
    cuentas = consumo.as_dict() if isinstance(consumo, Consumo) and not consumo.vacio else None
    try:
        QueueProgressReporter(queue, payload["job_id"]).emit(
            ProgressEvent(
                stage=stage, page_count=page_count, detail=detail, done=done, total=total,
                page_number=page_number, provenance=provenance, consumo=cuentas,
            )
        )
    except Exception:  # noqa: BLE001 - la telemetría nunca rompe el trabajo
        logger.debug("no se pudo anunciar la etapa %s", stage, exc_info=True)


def _ubicacion(settings: dict):
    """La ubicación física del lote, que el PDF no puede saber."""
    from ...application.fuid import Ubicacion

    return Ubicacion(
        caja=settings.get("fuid_caja") or "N/A",
        otro=settings.get("fuid_otro") or "N/A",
        codigo_trd=settings.get("fuid_codigo_trd") or "N/A",
    )


def _boundary_oracle(settings: dict, choice=None, consumo: Consumo | None = None):
    """Quién juzga las costuras que la estructura no pudo decidir.

    Con una elección explícita se respeta o no se contesta. Nunca se sustituye:
    si alguien pidió Mistral y el sistema contestara con Gemini, el informe
    mentiría sobre quién decidió los cortes, y un corte cuya autoría no se puede
    rastrear no sirve para decidir si el criterio funciona. Pedir un proveedor
    sin su llave devuelve el oráculo nulo -- la API contesta 422 antes de llegar
    acá, así que esto es la última defensa y no el camino previsto.

    Sin elección se recorre `_CASCADE`, que es el comportamiento que había antes
    de que la elección existiera.

    Y sin ninguna llave se devuelve el oráculo nulo en vez de fallar: la caja se
    separa por todo lo que la estructura decide sola y lo demás va a revisión.

    Eso no es un modo degradado aceptable, y conviene decirlo con el número
    medido en vez de con una impresión. Sobre el expediente de 125 páginas contra
    el que se construyó este camino, la estructura resolvió 32 de 124 costuras
    -- el 25%, no "la mayor parte" -- y las 92 restantes quedaron sin decidir. Al
    tratarse una costura dudosa como corte, la caja salió como 109 documentos, de
    los cuales 100 son de una sola página.

    Dicho de otro modo: en una caja de correspondencia sin paginación impresa el
    modelo no es una optimización, es la pieza que hace utilizable el resultado.
    Sin llave el operador recibe algo que tiene que rearmar a mano casi entero, y
    la cola de revisión se lo dice honestamente, pero se lo dice 92 veces.
    """
    from ...adapters.boundary_prompt import NullBoundaryOracle
    from ...application.oracle import OracleChoice

    eleccion = OracleChoice.AUTO if choice is None else OracleChoice(choice)

    if eleccion is not OracleChoice.AUTO:
        if not eleccion.is_available(settings):
            logger.warning(
                "se pidió %s y no hay %s; las costuras dudosas van a revisión",
                eleccion.value,
                eleccion.env_var,
            )
            return NullBoundaryOracle()
        return _oracle_named(eleccion.value, settings, consumo)

    for candidate in _CASCADE:
        if OracleChoice(candidate).is_available(settings):
            return _oracle_named(candidate, settings, consumo)

    return NullBoundaryOracle()


def _oracle_named(name: str, settings: dict, consumo: Consumo | None = None):
    """Construye un proveedor concreto, ya sabiendo que su llave está puesta."""
    if name == "claude":
        from anthropic import Anthropic

        from ...adapters.claude_boundary import ClaudeBoundaryOracle
        from ...adapters.claude_vision import REINTENTOS, SEGUNDOS_POR_PETICION

        return ClaudeBoundaryOracle(
            client=Anthropic(
                api_key=str(settings.get("anthropic_api_key")), timeout=SEGUNDOS_POR_PETICION, max_retries=REINTENTOS
            ),
            consumo=consumo,
        )

    if name == "gemini":
        from ...adapters.gemini_boundary import GeminiBoundaryOracle

        return GeminiBoundaryOracle(
            api_key=str(settings.get("gemini_api_key")), consumo=consumo
        )

    from ...adapters.mistral_boundary import MistralBoundaryOracle

    return MistralBoundaryOracle(
        api_key=str(settings.get("mistral_api_key")), consumo=consumo
    )
